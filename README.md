# Night Watch

Night Watch is a FastAPI decision service for the Byte City simulated bank. A client opens a night with account balances and English fraud rules, then sends one event per HTTP request. Night Watch orders events by sequence number, applies the rules and returns the decision and resulting available balance. The default compiler runs locally and needs no API key.

## Run locally

From the repository root, using Python 3.11 or later:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
LLM_MODE=local uvicorn app.main:app --host 127.0.0.1 --port 8139 --workers 1
```

In a second terminal, check health and replay the supplied seven-event night:

```sh
curl -fsS http://127.0.0.1:8139/health
.venv/bin/python -m scripts.replay_night0 http://127.0.0.1:8139
```

Health returns `{"status":"ok"}`. The replay sends sequence 4 before sequence 3. At sequence 6 the bank holds a 15,000 Taka transfer, leaving 65,000 available. To inspect or send individual requests, open [Swagger UI](http://127.0.0.1:8139/docs). The [OpenAPI schema](http://127.0.0.1:8139/openapi.json) describes all 15 event shapes.

## Request schema

Send one JSON object to `POST /decide` with `Content-Type: application/json`. Every event includes these five fields.

| Field | JSON type | Meaning |
|---|---|---|
| `session_id` | string | Identifies one isolated night. Use a fresh ID for a fresh run. |
| `seq` | integer ≥ 1 | Position in that night. Sequence 1 is `SESSION_START`. |
| `type` | string | Selects one of the event shapes below. |
| `ts` | string | Event time for feature windows and hold capacity, in `YYYY-MM-DDTHH:MM:SS+06:00` format. |
| `received_at` | string | Delivery time in the same format, equal to or later than `ts`. It can change on retry. |

### Start a session

This request opens an account with 1,000 Taka and installs a rule that holds payments of 100 Taka or more.

```sh
curl -sS http://127.0.0.1:8139/decide -H 'Content-Type: application/json' -d '{
  "session_id": "demo", "seq": 1, "type": "SESSION_START",
  "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
  "config": {
    "night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 2, "gap_timeout_ms": 1500,
    "accounts": [{"account_id": "A1", "customer_id": "C1", "balance": 1000}],
    "rules": {
      "version": "v1", "default": {"decision": "APPROVE", "reason": "NONE"},
      "rules": [{"id": "R1", "priority": 1, "enabled": true,
                 "text": "If the amount is at least 100, hold it as mule activity and keep checking the rest."}]
    }
  }
}'
```

### Send a payment

```sh
curl -sS http://127.0.0.1:8139/decide -H 'Content-Type: application/json' -d '{
  "session_id": "demo", "seq": 2, "type": "BILL_PAY",
  "ts": "2026-12-10T22:01:00+06:00", "received_at": "2026-12-10T22:01:00+06:00",
  "customer": {"id": "C1", "segment": "GENERAL", "age_band": "26-35",
               "account_age_days": 50, "last_active_days": 1, "avg_monthly_out": 400, "home_geo": "Dhaka"},
  "account_id": "A1", "amount": 100, "biller_category": "ELECTRICITY"
}'
```

### Event fields

Each row lists the fields required in addition to the envelope. **Money fields** means `customer`, `account_id`, and a positive integer `amount` in Taka. **Customer** has the seven fields in the payment example. Its three numeric fields are nonnegative integers. Integers use JSON integer tokens. Unknown fields are ignored.

| Event | Fields |
|---|---|
| `SESSION_START` | `config` as in the start example. Capacity and opening balances are nonnegative. Gap timeout is positive. |
| `RULES_UPDATE` | `rules`, a complete replacement object with `version`, `default`, and `rules[]` in the same shape as the start example |
| `SESSION_END` | Envelope only |
| `LOGIN` | `customer`, `device_id`, `geo`, boolean `success` |
| `DEVICE_CHANGE` | `customer`, `old_device_id`, `new_device_id` |
| `SIM_SWAP` | `customer` |
| `PASSWORD_RESET` | `customer`, `device_id`, `method` |
| `BENEFICIARY_ADD` | `customer`, `beneficiary` with `account_id`, `bank`, `name` |
| `TRANSFER` | Money fields, `rail` (NPSB, BEFTN, RTGS, INTERNAL), `device_id`, `geo`, `counterparty` with `account_id`, `bank`, `name`, `first_seen`. Optional `memo`. |
| `MFS_CASHOUT` | Money fields, `agent_id`, `geo`. Optional `memo`. |
| `CARD_TXN` | Money fields, `card_id`, `merchant` with `id`, `category`, `country`, and `entry_mode` (ONLINE or POS) |
| `BILL_PAY` | Money fields, `biller_category` |
| `SALARY_CREDIT` | Money fields, `source` |
| `REMITTANCE_IN` | Money fields, `source_country` |
| `ANALYST_VERDICT` | Positive integer `ref_seq` and `verdict` (FRAUD or LEGIT) |

`first_seen` is a required key containing a calendar date (`YYYY-MM-DD`) or `null`. A memo can be absent, null, or a string. For an INTERNAL transfer, both accounts must appear in the opening configuration. See the [field definitions and allowed customer values](app/validate.py).

## Response schema

A successful non-money event returns HTTP 200 with `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`. The example payment returns:

```json
{
  "decision": "HOLD",
  "reason_codes": ["MULE_ACTIVITY"],
  "matched_rules": ["R1"],
  "actions": [],
  "balance_after": 900,
  "explanation": "HOLD by R1 (MULE_ACTIVITY).",
  "facts": {}
}
```

Money decisions are `APPROVE`, `HOLD`, or `DECLINE`. `balance_after` is the source account’s available balance after processing. A freeze appears once in `actions` as `{"type":"FREEZE","account_id":"A1"}`. Outgoing decisions include a `facts` object for the built-ins and history features read by enabled rules, including rules beyond an earlier stop. Missing values are null. Direct event fields such as `event.amount` are omitted from that object, which explains the empty object above. Incoming credits bypass rule evaluation.

Errors have a single field, for example `{"error":"STALE_SEQ"}`.

| HTTP | Error codes | Effect |
|---|---|---|
| 400 | `MALFORMED_JSON`, `MISSING_FIELD`, `INVALID_FIELD`, `UNKNOWN_TYPE`, `UNKNOWN_SESSION`, `UNKNOWN_ACCOUNT` | Validation rejects the delivery before it takes a sequence slot. A corrected event can reuse the slot. |
| 409 | `PAYLOAD_MISMATCH`, `STALE_SEQ` | A known sequence has a different payload, or the session has advanced past an unseen sequence. |
| 422 | `COMPILATION_FAILED` | A start or rule update consumes its sequence. A failed start uses the supplied default with zero active rules. A failed update preserves the previous complete ruleset. |
| 500 | `INTERNAL_ERROR` | Processing failed internally. An uncertain commit stops further writes to the affected session. |

## Architecture

```mermaid
flowchart TD
    Client -->|POST /decide| HTTP[FastAPI handler]
    HTTP --> Validate[Decode and validate declared fields]
    Validate --> Session[Session registry and ordered queue]
    Session -->|Duplicate| Replay[Join pending response or replay stored bytes]
    Session -->|Start or rules update| Compiler[English parser and compiled rule cache]
    Compiler -->|Activate at its sequence| Engine[Decision and ledger engine]
    Session -->|Next sequence ready| Engine
    Engine --> Facts[Resolve facts from pre-event balance and history]
    Facts --> Rules[Evaluate enabled rules]
    Rules --> Commit[Apply effects and store response]
    Engine -->|Credit, early decline or non-money event| Commit
    Commit --> Client
    Replay --> Client
```

- **Ordering and retries.** Each session owns its sequence cursor, pending deliveries, gap timer, history and stored responses. When sequence 4 arrives before 3, its HTTP request waits. If 3 arrives within the gap, both commit in order. On expiry the session skips the absent prefix. A retry with identical declared fields can change `received_at` and still receive the original response bytes. This works after later payments, rule updates and session end. [Session implementation](app/session.py)
- **Rule compilation and evaluation.** The local parser turns spoken conditions into comparisons and nested `all`, `any`, and `not` groups. The engine visits enabled rules in ascending priority, breaking ties by rule ID. A matching stop rule ends evaluation. All matched IDs are returned. The strictest matched decision wins (`DECLINE > HOLD > APPROVE`). Only winning-decision matches contribute reasons, deduplicated in evaluation order. `NONE` appears alone when those matches supply no fraud reason. [English parser](app/parser.py) · [Rule evaluator](app/rules.py)
- **Historical facts.** Feature definitions specify contributing event types, grouping key, filter, time window and whether the current event counts. Scans include earlier declined attempts and history from before a rule update. Time windows include both endpoints. [Feature catalog](app/features.py)
- **Money and verdicts.** Incoming funds always credit the account. Outgoing payments check freeze status and funds before evaluating rules. A full hourly hold quota converts a provisional HOLD to APPROVE with `HOLD_CAPACITY_EXCEEDED`. A final HOLD reserves funds immediately. FRAUD refunds an open hold, while LEGIT captures it and credits an INTERNAL destination. A resolved hold cannot be charged or refunded twice. [Ledger and decision pipeline](app/engine.py)

## Verification

Run the first two commands from the activated virtual environment. The last three also need the local server running.

```sh
python -m pytest -q
LLM_MODE=local python -m scripts.smoke
python -m scripts.replay_night0 http://127.0.0.1:8139
python -m scripts.load http://127.0.0.1:8139
python -m scripts.fuzz http://127.0.0.1:8139
```

The compiler smoke test compares cold and cached translations with the expected Night 0 trees. The HTTP replay checks every scored field and byte-identical replay after session end. The load driver runs two concurrent 30-payment nights and a real gap timer. The fuzz driver checks exact validation codes and then sends corrected payments using the same sequence numbers.

Local verification included 41 passing tests. In a local-parser HTTP run, Night 0 completed in 77 ms, the real gap closed in 1.513 seconds, and the slowest rush request took 189 ms. The fuzz run produced 1,004 expected validation errors, accepted all 1,000 corrected requests and returned zero 5xx responses. Hidden rule phrasings and public deployment remain unverified.

## Deploy on Render

| Setting | Value |
|---|---|
| Service | Python Web Service, one always-on instance |
| Root directory | Repository root (leave blank) |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1` |
| Environment | `LLM_MODE=local` |
| Health check | `/health` |

Each process owns its in-memory sessions. Multiple workers or replicas can route later events away from the process holding the ledger. Restarting the service clears balances, history and replay records. To verify a deployment, pass its HTTPS base URL to the same replay and load commands.
