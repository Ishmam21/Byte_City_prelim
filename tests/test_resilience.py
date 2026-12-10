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


def test_multiple_matches_resolve_to_strongest_decision():
    # Problem Statement 10.2 step 6 ("the final decision is DECLINE and any matched DECLINE rule has
    # freeze") implies mixed decisions can match together and DECLINE outranks HOLD and APPROVE.
    from app.rules import resolve_matches
    hold = dict(decision="HOLD", reason="MULE_ACTIVITY")
    decline = dict(decision="DECLINE", reason="ACCOUNT_TAKEOVER")
    approve = dict(decision="APPROVE", reason="NONE")
    default = dict(decision="APPROVE", reason="NONE")
    assert resolve_matches([approve, hold, decline], default) == ("DECLINE", ["ACCOUNT_TAKEOVER"])
    assert resolve_matches([approve, hold], default) == ("HOLD", ["MULE_ACTIVITY"])
    assert resolve_matches([approve], default) == ("APPROVE", ["NONE"])
    assert resolve_matches([], dict(decision="HOLD", reason="CARD_TESTING")) == ("HOLD", ["CARD_TESTING"])
