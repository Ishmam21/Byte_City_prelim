# Night Watch

Night Watch is a FastAPI service for the Byte City simulated banking nights. It exposes `GET /health` and `POST /decide`, with API documentation at `/docs`. One process holds each session's ledger, history, gap timer, and response cache in memory.

## Run and test

Use Python 3.11 or later. Install dependencies into a virtual environment.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
LLM_MODE=fake uvicorn app.main:app --host 127.0.0.1 --port 8139 --workers 1
```

In a second shell with the same virtual environment active, run these against the local service.

```sh
python -m pytest -q
python -m scripts.replay_night0 http://127.0.0.1:8139
python -m scripts.load http://127.0.0.1:8139
python -m scripts.fuzz http://127.0.0.1:8139
```

The fixture driver opens seq 4, waits 60 ms, confirms its request is still pending, then sends seq 3. It compares every scored field and checks that a replay after SESSION_END returns the original bytes. The offline compiler only knows the fixture's three rule texts. A ruleset with zero enabled rules also works offline.

## Puku and deployment

Set `PUKU_BASE_URL` to the HTTPS gateway from the Puku account, `LLM_API_KEY` to its key, and `LLM_MODEL` to the model to test. The default is `puku-ai-2.7`. Use the existing ignored `.env` for local configuration and host secrets for deployment. Test live compilation with `python -m scripts.smoke`. It checks all three rule texts with an empty cache and repeats both rulesets with a warm cache.

For hosting, use one always-on instance and one Uvicorn worker. Use `uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1`, with `LLM_MODE=live`. A process restart clears session state. Use the same replay and load commands with the public HTTPS URL once deployed.

## Behavior choices

Continuing matches resolve to the strongest decision, with distinct fraud reasons in evaluation order. Declared payload fields determine identity, including `received_at` and whether `memo` was present. Extra fields are ignored. Whole-number fields require integer JSON tokens. Gap timing uses the first remaining buffered admission as evidence and skips only the absent prefix. Unsupported facts are missing. A failed compile consumes the sequence and replays its 422. A failed start retains the supplied default and an empty active ruleset. A failed update retains the previous ruleset. Finalized responses remain available after SESSION_END.

## Measured checks

- Night 0 passed over local HTTP in 73 ms with the seeded compiler.
- Two concurrent 30-payment nights each approved the first ten withdrawals and ended at zero balance. The slowest rush request took 218 ms in a run alongside fuzz traffic.
- The real gap closed in 1.521 s. A pending duplicate replayed identical bytes, and the late skipped sequence returned `STALE_SEQ`.
- Seed 143 returned 1,004 exact validation errors, processed all 1,000 corrected transfers, and returned zero 5xx responses.
- The cold Puku check stopped at missing `PUKU_BASE_URL`. The provider protocol was tested locally with a mock transport. Public HTTPS deployment and uptime checks remain pending.
