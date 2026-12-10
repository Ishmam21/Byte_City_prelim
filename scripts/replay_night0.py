import asyncio
import json
import sys
from time import monotonic
from uuid import uuid4

import httpx
from .smoke import FIXTURE


async def replay(base):
    rows = json.loads(FIXTURE.read_text())["deliveries"]
    sid = str(uuid4())
    async with httpx.AsyncClient(base_url=base, timeout=8) as client:
        assert (await client.get("/health")).json() == {"status":"ok"}
        async def send(seq):
            row = rows[seq-1]
            response = await client.post("/decide", json=dict(row["event"],session_id=sid))
            assert response.status_code == row["status"], (seq, response.text)
            actual, expected = response.json(), row["body"].copy()
            if "explanation" in expected:
                assert actual.pop("explanation").strip()
                expected.pop("explanation")
            assert actual == expected, (seq,actual,expected)
            return response.content
        start = monotonic()
        await send(1)
        await send(2)
        fourth = asyncio.create_task(send(4))
        await asyncio.sleep(.06)
        assert not fourth.done(), "seq 4 returned before seq 3 was sent"
        await send(3)
        await fourth
        await send(5)
        original = await send(6)
        await send(7)
        assert await send(6) == original
        print(f"Night 0 passed in {monotonic()-start:.3f}s. Seq 4 pending at 60ms; seq 6 replay identical after END.")


if __name__ == "__main__":
    asyncio.run(replay(sys.argv[1]))
