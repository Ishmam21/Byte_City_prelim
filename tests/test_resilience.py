import asyncio
import json

import httpx

from app.compiler import Compiler

GOOD = "If the amount is at least 900, hold it as mule activity and keep checking the rest."


def test_unreadable_rule_degrades_without_sinking_ruleset(monkeypatch):
    monkeypatch.delenv("PUKU_BASE_URL", raising=False)
    spec = {"version": "v", "rules": [
        dict(id="good", priority=1, enabled=True, text=GOOD),
        dict(id="bad", priority=2, enabled=True, text="Gibberish with no outcome at all."),
        dict(id="noif", priority=3, enabled=True, text="For elderly customers, hold it as mule activity and keep checking the rest."),
    ]}

    async def run():
        compiler = Compiler(local=True)
        try:
            return await compiler.compile(spec, asyncio.get_running_loop().time() + 5)
        finally:
            await compiler.close()
    rules = {r["id"]: r for r in asyncio.run(run())}
    assert rules["good"]["condition"] == dict(fact="event.amount", op="gte", value=900)
    assert rules["bad"]["condition"] == rules["noif"]["condition"] == {"any": []}


def test_provider_rate_limit_backoff(monkeypatch):
    monkeypatch.setenv("PUKU_BASE_URL", "https://provider.invalid")
    monkeypatch.setenv("LLM_API_KEY", "k")
    calls = []

    def reply(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "0.05"})
        if len(calls) == 2:
            return httpx.Response(503)
        node = dict(fact="event.amount", op="gte", value=900, span="the amount is at least 900")
        return httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps(node)}]})

    async def run():
        compiler = Compiler()
        await compiler.client.aclose()
        compiler.client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
        try:
            spec = {"version": "v", "rules": [dict(id="T", priority=1, enabled=True, text=GOOD)]}
            return await compiler.compile(spec, asyncio.get_running_loop().time() + 5)
        finally:
            await compiler.close()
    assert asyncio.run(run())[0]["condition"] == dict(fact="event.amount", op="gte", value=900)
    assert len(calls) == 3
