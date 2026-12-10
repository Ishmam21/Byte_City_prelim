"""Cold provider test, with an independent oracle for both P-03 rulesets."""
import asyncio
import json
import os
from pathlib import Path
from time import monotonic

from dotenv import load_dotenv

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/Night_Watch_Night_0.json"


def leaf(fact, op, value):
    return dict(fact=fact, op=op, value=value)


SWAP = leaf("f.mins_since_sim_swap", "lte", 60)
GOLD = {
    "R-ATO-02": {"all": [SWAP, leaf("counterparty.is_new", "eq", True), {"any": [
        leaf("event.amount", "gte", 50000), leaf("f.out_count_10m", "gte", 1)]}]},
    "R-ATO-03": {"all": [leaf("f.failed_logins_45m", "gte", 2), SWAP]},
}


def rulesets():
    events = [row["event"] for row in json.loads(FIXTURE.read_text())["deliveries"]]
    return [events[0]["config"]["rules"], events[4]["rules"]]


async def main():
    load_dotenv()
    local = os.getenv("LLM_MODE", "local") != "live"
    if not local and not os.getenv("PUKU_BASE_URL"):
        raise SystemExit("Cold test blocked: PUKU_BASE_URL is missing")
    from app.compiler import Compiler
    compiler = Compiler(local=local)
    try:
        for spec in rulesets() * 2:
            start = monotonic()
            compiled = await compiler.compile(spec, start + 5)
            for rule in compiled:
                assert rule["condition"] == GOLD[rule["id"]]
                assert rule["decision"] == ("DECLINE" if rule["id"].endswith("02") else "HOLD")
                assert rule["reason"] == "ACCOUNT_TAKEOVER"
                assert rule["freeze"] == rule["stop"] == rule["id"].endswith("02")
            print(spec["version"], round(monotonic() - start, 3), "seconds")
    finally:
        await compiler.close()


if __name__ == "__main__":
    asyncio.run(main())
