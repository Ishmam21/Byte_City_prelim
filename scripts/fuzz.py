"""Deterministic mutation checks against the running HTTP service."""
import asyncio
from copy import deepcopy
import random
import sys

import httpx

from .load import events


async def fuzz(base, seed=143, count=1000):
    randomizer = random.Random(seed)
    start, *payments = events(count)
    start["config"]["accounts"][0]["balance"] = count * 10
    checks = [
        ("amount", None, "MISSING_FIELD"), ("amount", False, "INVALID_FIELD"),
        ("amount", 1.0, "INVALID_FIELD"), ("amount", -1, "INVALID_FIELD"),
        ("amount", "10", "INVALID_FIELD"), ("ts", "2026-02-30T00:00:00+06:00", "INVALID_FIELD"),
        ("type", "BOGUS", "UNKNOWN_TYPE"), ("rail", "bogus", "INVALID_FIELD"),
        ("account_id", "missing", "UNKNOWN_ACCOUNT"), ("session_id", "missing", "UNKNOWN_SESSION"),
        ("counterparty", None, "MISSING_FIELD"), ("seq", 0, "INVALID_FIELD"),
    ]
    async with httpx.AsyncClient(base_url=base,timeout=8) as client:
        assert (await client.post("/decide",json=start)).status_code == 200
        for raw in (b"",b"null",b"NaN",b"[" * 10000 + b"]" * 10000):
            response = await client.post("/decide",content=raw)
            assert (response.status_code,response.json()) == (400,{"error":"MALFORMED_JSON"})
        for index, event in enumerate(payments,1):
            bad = deepcopy(event)
            key, value, error = randomizer.choice(checks)
            bad[key] = value
            response = await client.post("/decide",json=bad)
            assert (response.status_code,response.json()) == (400,{"error":error}), (seed,index,bad,response.text)
            if index % 5 == 0:
                event.pop("memo",None)
            response = await client.post("/decide",json=event)
            assert response.status_code == 200 and response.json()["balance_after"] == (count-index)*10, (seed,index)
        print(f"Seed {seed}: {count+4} exact validation errors, {count} successful corrected requests, zero 5xx.")


if __name__ == "__main__":
    asyncio.run(fuzz(sys.argv[1]))
