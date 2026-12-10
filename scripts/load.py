import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
import json
import math
import random
import sys
from time import monotonic
from uuid import uuid4

import httpx
from .smoke import FIXTURE


def events(n=30):
    rows = json.loads(FIXTURE.read_text())["deliveries"]
    start = deepcopy(rows[0]["event"])
    start["session_id"] = str(uuid4())
    start["config"]["accounts"][0]["balance"] = 100
    start["config"]["rules"]["rules"] = []
    result = [start]
    for seq in range(2,n+2):
        e = dict(rows[5]["event"], session_id=start["session_id"], seq=seq, amount=10)
        e["ts"] = e["received_at"] = (datetime.fromisoformat(start["ts"])+timedelta(seconds=seq)).isoformat()
        result.append(e)
    return result


async def load(base, n=30):
    async with httpx.AsyncClient(base_url=base, timeout=8,limits=httpx.Limits(max_connections=2*n+5)) as client:
        times = []
        async def post(event):
            start = monotonic()
            reply = await client.post("/decide",json=event)
            times.append(monotonic()-start)
            return reply
        async def night():
            start, *payments = events(n)
            assert (await post(start)).status_code == 200
            random.Random(143).shuffle(payments)
            async def check(e):
                r = await post(e)
                expected = max(0,100-(e["seq"]-1)*10)
                body = r.json()
                assert (r.status_code,body["balance_after"],body["reason_codes"],body["decision"]) == (
                    200,expected,["NONE" if e["seq"] <= 11 else "INSUFFICIENT_FUNDS"],
                    "APPROVE" if e["seq"] <= 11 else "DECLINE"), (e["seq"],body)
                return r.content
            originals = await asyncio.gather(*(check(e) for e in payments))
            assert await check(payments[0]) == originals[0]
            mismatch = await post(dict(payments[0],amount=1))
            assert mismatch.status_code == 409 and mismatch.json() == {"error":"PAYLOAD_MISMATCH"}
        await asyncio.gather(night(),night())
        rush_times = times.copy()
        start, missing, later = events(2)
        assert (await post(start)).status_code == 200
        gap_start = monotonic()
        pending = asyncio.create_task(post(later))
        await asyncio.sleep(.06)
        duplicate = asyncio.create_task(post(later))
        first, repeated = await asyncio.gather(pending, duplicate)
        gap_wait = monotonic() - gap_start
        assert 1.45 <= gap_wait < 8
        assert first.status_code == 200 and first.json()["balance_after"] == 90
        assert first.content == repeated.content
        stale = await post(missing)
        assert (stale.status_code, stale.json()) == (409, {"error":"STALE_SEQ"})
        print(f"Real gap passed in {gap_wait:.3f}s with byte-identical pending duplicate and stale late copy.")
        times = sorted(rush_times)
        print(f"Two {n}-payment nights passed. p50/p95/p99/max ms:",
              [round(1000*times[math.ceil(p*len(times))-1],1) for p in (.5,.95,.99,1)],
              "requests >=8s:",sum(t>=8 for t in times))


if __name__ == "__main__":
    asyncio.run(load(sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else 30))
