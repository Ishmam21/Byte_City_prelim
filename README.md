# Night Watch

Night Watch is a FastAPI decision service for the Byte City simulated bank (RUET Byte City, preliminary round). A client opens a night with account balances and fraud rules written in plain English, then sends one event per HTTP request to `POST /decide`. Night Watch puts each event in sequence order, compiles the rules into condition trees, runs the bank's seven-step money pipeline, and returns the decision and the resulting available balance in the HTTP response. Retries get the original response back byte for byte. The default compiler runs locally and needs no API key.

## Architecture

```
POST /decide (raw bytes)
   |
   v
validate.py ---- 400 MALFORMED_JSON / MISSING_FIELD / INVALID_FIELD / UNKNOWN_* (no seq slot taken)
   |
   v
session.py: per-session ordering buffer
   |-- duplicate seq, same payload --> stored response bytes, or await the pending future
   |-- duplicate seq, other payload -> 409 PAYLOAD_MISMATCH
   |-- seq already skipped ----------> 409 STALE_SEQ
   |-- gap before this seq ----------> wait; gap timer (gap_timeout_ms) skips the missing prefix
   |-- 7.5 s request deadline -------> 500 INTERNAL_ERROR instead of an 8 s timeout
   v
compiler.py (SESSION_START / RULES_UPDATE only)
   |-- text cache hit --------------> cached condition tree
   |-- local deterministic parser --> parser.py
   |-- parse fails, provider set ---> LLM escalation: 3 attempts, 429/5xx backoff, 5 s budget
   |-- still unreadable ------------> that one rule never matches (rest of ruleset stays live)
   v
engine.py: money pipeline
   1 money in: credit, APPROVE      5 hold capacity: HOLD -> APPROVE if hour is full
   2 frozen account: DECLINE        6 freeze: DECLINE + freeze rule -> FREEZE action
   3 insufficient funds: DECLINE    7 apply effects, set balance_after, store response
   4 rules: features.py facts -> rules.py evaluation
   |
   v
stored response bytes (keyed by seq) --> HTTP 200; replayed verbatim on every retry
```

| Module | Responsibility |
|---|---|
| `app/main.py` | FastAPI app, `/health`, `/decide`, OpenAPI schema for all 15 event shapes |
| `app/validate.py` | Strict decoding and type checks for the envelope and every event shape |
| `app/session.py` | Session registry, sequence cursor, pending futures, gap timer, request deadline, replay store |
| `app/compiler.py` | Outcome extraction, rule cache, LLM escalation with retry and backoff, per-rule degradation |
| `app/parser.py` | Deterministic grammar from spoken conditions to `all` / `any` / `not` trees |
| `app/features.py` | Catalog of built-ins and windowed history features, fact resolution |
| `app/rules.py` | Strictly typed comparison operators, match resolution |
| `app/engine.py` | Ledger state, holds, freezes, analyst verdicts, pipeline steps 1-7 |

## Design decisions

- **Single process, single worker, in-memory state.** Each night's ledger, ordering buffer and replay store must live where its next event lands, and one worker guarantees that without a database.
- **Async ordering per session.** An out-of-order request waits on the event loop instead of being rejected, so seq 4 before seq 3 still commits in order and both callers get answers.
- **Futures for pending duplicates.** A retry of a seq that is still waiting joins the same future, so it gets the same result rather than being processed twice.
- **Byte-identical replay.** Responses are stored as encoded bytes, so a retry (even with a changed `received_at`, after later events or after session end) gets exactly the original body.
- **8 s deadline guard.** Every request answers by 7.5 s after arrival, because a response after the 8 s limit counts as a failure regardless of content.
- **Unreadable rule degrades to never-match.** A 422 fails the whole start or update event and drops every rule in it, so one rule the compiler cannot read becomes a rule that never matches and the other rules keep working.
- **Strongest decision wins on multiple matches.** With several matching rules the result is `DECLINE > HOLD > APPROVE`, with reasons taken only from the winning-decision rules. This is our interpretation of the rule language, not a rule spelled out in the published spec.
- **Strict types.** Comparisons require matching JSON types (`1` never equals `"1"` or `true`), and validation rejects floats where integers are expected, so a mistyped event cannot silently match a rule.

## Reliability

- **Deadlines.** 7.5 s per request in the session layer; 5 s per provider translation; ruleset compilation is bounded by the request deadline.
- **Fallbacks.** Local parser first, provider second, never-match rule last. A failed start or update never takes down rules that did compile.
- **Escalation.** Only runs when the local parser fails and `PUKU_BASE_URL` (HTTPS) and `LLM_API_KEY` are set. Provider output is checked before use: every leaf must cite a source span, numbers, quoted literals and feature windows must appear in the rule text, and nesting is capped at depth 5. Validation errors are fed back into the next attempt.
- **Rate limiting.** On 429 or 5xx the compiler backs off, honouring `Retry-After` (capped at 1.5 s per wait, exponential 0.25 s base otherwise), always inside the 5 s compile budget. A semaphore caps concurrent provider calls at 8. Identical rule texts in flight share one call.
- **Validation.** Bad input is rejected with an exact error code before it consumes a sequence slot, so a corrected event can reuse it. An uncertain commit stops further writes to that session rather than risk a wrong ledger.

## Testing

```sh
python -m pytest -q                                   # unit, parser, corpus and resilience tests
python -m scripts.corpus                              # spoken-rule corpus
python -m scripts.replay_night0 http://127.0.0.1:8139 # supplied Night 0, needs a running server
python -m scripts.load http://127.0.0.1:8139          # concurrent nights and a real gap timer
python -m scripts.fuzz http://127.0.0.1:8139          # validation fuzzing, then corrected requests
```

| Check | Result |
|---|---|
| pytest | 137 tests pass |
| Spoken-rule corpus | 81/81 phrases, 120/120 adversarial full rules (three tester rounds) |
| Night 0 replay | All scored fields match, byte-identical replay after session end, about 0.11 s |
| Load: two concurrent 30-payment nights | p99 344 ms, zero requests over 8 s |
| Real 1.5 s gap | Closes in about 1.53 s; pending duplicate byte-identical; late copy gets `STALE_SEQ` |
| Fuzz (seed 143) | 1,004 exact validation errors, 1,000 corrected requests accepted, zero 5xx |

## Run locally

Python 3.11 or later, from the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
LLM_MODE=local uvicorn app.main:app --port 8139 --workers 1
```

`curl http://127.0.0.1:8139/health` returns `{"status":"ok"}`. Interactive API docs are at `http://127.0.0.1:8139/docs`, the schema at `/openapi.json`.

Errors are a single field, e.g. `{"error":"STALE_SEQ"}`:

| HTTP | Codes |
|---|---|
| 400 | `MALFORMED_JSON`, `MISSING_FIELD`, `INVALID_FIELD`, `UNKNOWN_TYPE`, `UNKNOWN_SESSION`, `UNKNOWN_ACCOUNT` |
| 409 | `PAYLOAD_MISMATCH`, `STALE_SEQ` |
| 422 | `COMPILATION_FAILED` (ruleset-level failure, e.g. compile deadline exceeded) |
| 500 | `INTERNAL_ERROR` |

## Deploy at zero cost

Always run exactly one instance with one worker; a second worker or replica would split a night's state.

**Option A: Hugging Face Spaces.** Create a Space with the Docker SDK on the free CPU tier and push this repository. The included `Dockerfile` sets `LLM_MODE=local` and serves on port 7860 with `--workers 1`.

**Option B: Render.** Create a free web service from this repository; `render.yaml` configures the Docker runtime, `LLM_MODE=local` and the `/health` check. Render free instances sleep after 15 minutes idle, and a cold start could miss the 8 s `/decide` limit, so add a free UptimeRobot HTTP monitor that requests `/health` every 5 minutes.

Verify a deployment by passing its HTTPS base URL to `scripts.replay_night0` and `scripts.load`.

## Limitations

- State is in memory. A restart or redeploy loses every open night, its balances, history and replay records.
- The parser is a deterministic grammar for the published rule conventions. Wording outside them may still mis-link a condition; without a configured provider such a rule degrades to never-match rather than failing loudly.
