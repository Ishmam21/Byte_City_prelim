import asyncio
from copy import deepcopy
import json

from fastapi.testclient import TestClient
import pytest

from app.compiler import CompilationError, validate_node, outcome
from app.main import app
from app.rules import test as evaluate
from scripts.load import events
from scripts.smoke import FIXTURE, GOLD, leaf


def test_http_errors_and_compilation_fallback(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "fake")
    start, payment, update, next_payment = events(3)
    spec = json.loads(FIXTURE.read_text())["deliveries"][0]["event"]["config"]["rules"]
    bad = deepcopy(spec)
    bad["rules"][0]["text"] += " An unseen phrasing."
    start["config"]["rules"] = bad
    with TestClient(app) as client:
        api = client.get("/openapi.json").json()
        assert set(api["paths"]) == {"/decide", "/health"}
        assert set(api["paths"]["/decide"]["post"]["responses"]) == {"200", "400", "409", "422"}
        def post(event):
            return client.post("/decide", json=event)
        for raw in (b"{", b"null", b"NaN", b"\xff"):
            assert client.post("/decide", content=raw).json() == {"error":"MALFORMED_JSON"}
        assert post(payment).json() == {"error":"UNKNOWN_SESSION"}
        response = post(start)
        assert response.status_code == 422 and response.json() == {"error":"COMPILATION_FAILED"}
        assert response.content == post(start).content
        invalid = dict(payment, amount=True)
        assert post(invalid).json() == {"error":"INVALID_FIELD"}
        assert post(payment).json()["balance_after"] == 90
        update = {key:update[key] for key in ("seq","session_id","received_at","ts")}
        assert post(dict(update,type="RULES_UPDATE",rules=bad)).status_code == 422
        assert post(next_payment).json()["balance_after"] == 80
        assert post(dict(payment, unused=1)).json()["balance_after"] == 90
        assert post(dict(payment, amount=9)).json() == {"error":"PAYLOAD_MISMATCH"}


def test_pending_and_gap():
    async def run():
        from app.compiler import Compiler
        from app.session import Service
        service = Service(Compiler(fake=True))
        loop = asyncio.get_running_loop()
        async def send(event):
            status, body = await service.handle(json.dumps(event).encode(), loop.time())
            return status, json.loads(body)
        try:
            start, second, third, fourth, fifth = events(4)
            start["config"]["gap_timeout_ms"] = 35
            assert (await send(start))[0] == 200
            first = asyncio.create_task(send(third))
            duplicate = asyncio.create_task(send(dict(third, received_at=fifth["received_at"])))
            await asyncio.sleep(.005)
            assert not first.done()
            assert (await send(dict(third,amount=3)))[1] == {"error":"PAYLOAD_MISMATCH"}
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)
            assert (await send(second))[1]["balance_after"] == 90
            assert (await duplicate)[1]["balance_after"] == 80
            assert (await send(fifth))[1]["balance_after"] == 70
            assert await send(fourth) == (409, {"error":"STALE_SEQ"})
        finally:
            await service.close()
    asyncio.run(run())


@pytest.mark.parametrize("fraud,source,dest", [(True,100,5),(False,90,15)])
def test_internal_hold_verdict(fraud, source, dest):
    from app.engine import State, plan
    _, payment = events(1)
    state = State({"A-113":100,"A-dest":5}, 1, {"decision":"HOLD","reason":"NONE"})
    payment.update(rail="INTERNAL",counterparty=dict(payment["counterparty"],account_id="A-dest"),_time=20)
    def process(event):
        result = plan(state,event)
        result.commit(state,event)
        return result.body
    assert process(payment)["balance_after"] == 90
    verdict = dict(type="ANALYST_VERDICT",seq=3,ref_seq=2,verdict="FRAUD" if fraud else "LEGIT",_time=25)
    process(verdict)
    process(dict(verdict,seq=4))
    assert state.balances == {"A-113":source,"A-dest":dest}
    assert ("A-dest" in state.fraud) == fraud
    approved = process(dict(payment,seq=5,_time=30))
    assert approved["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]


@pytest.mark.parametrize("op,value,fact,result", [
    ("neq",1,True,False), ("eq",1,True,False), ("neq","x",None,False),
    ("not_in",[],None,False), ("not_in",[],0,True), ("is_missing",None,"",False),
    ("contains_any",["é"],"E\u0301",True), ("gte",2**55,2**55,True),
])
def test_operators(op,value,fact,result):
    assert evaluate(leaf("x",op,value), {"x":fact}) is result


def test_rule_grouping_and_source_binding():
    condition = GOLD["R-ATO-02"]
    base = {"f.mins_since_sim_swap":60, "counterparty.is_new":True,
            "event.amount":49999, "f.out_count_10m":1}
    assert evaluate(condition,base)
    assert not evaluate(condition,base | {"f.mins_since_sim_swap":61})
    assert not evaluate(condition,base | {"f.out_count_10m":0})
    assert evaluate(condition,base | {"f.out_count_10m":0,"event.amount":50000})
    span = "at least 10 outgoing payments in the 12 minutes before this one"
    with pytest.raises(CompilationError, match="window"):
        validate_node(dict(fact="f.out_count_10m",op="gte",value=10,span=span),span)
    assert outcome('If memo equals "decline it", hold it as mule activity and keep checking the rest')["decision"] == "HOLD"


def test_feature_window_current_and_old_memo():
    from app.features import CATALOG, scan
    _, payment = events(1)
    payment["_time"] = 1800
    older = dict(payment,_time=1199,memo="older")
    edge = dict(payment,_time=1200,memo="edge")
    newest = dict(payment,_time=1799)
    del newest["memo"]
    history = [older,edge,newest]
    assert scan(CATALOG["f.out_count_10m"],payment,history) == 2
    assert scan(CATALOG["f.out_sum_30m_inc"],payment,history) == 40
    assert scan(CATALOG["f.last_memo"],payment,history) is None
    assert scan(CATALOG["f.card_count_10m"],payment,history) is None


def test_expired_payment_cannot_debit():
    async def run():
        from app.compiler import Compiler
        from app.session import Service
        service = Service(Compiler(fake=True))
        loop = asyncio.get_running_loop()
        start, payment = events(1)
        try:
            assert (await service.handle(json.dumps(start).encode(),loop.time()))[0] == 200
            raw = json.dumps(payment).encode()
            assert (await service.handle(raw,loop.time()-8))[0] == 500
            status, body = await service.handle(raw,loop.time())
            assert status == 200 and json.loads(body)["balance_after"] == 90
        finally:
            await service.close()
    asyncio.run(run())


def test_provider_protocol_retry_and_cache(monkeypatch):
    import httpx
    from app.compiler import Compiler
    monkeypatch.setenv("PUKU_BASE_URL", "https://provider.invalid")
    monkeypatch.setenv("LLM_API_KEY", "test-value")
    text = "If the amount is at least 900, hold it as mule activity and keep checking the rest."
    spec = {"version":"test","rules":[dict(id="T",priority=1,enabled=True,text=text)]}
    calls = []

    def reply(request):
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "test-value"
        calls.append(json.loads(request.content))
        node = dict(fact="event.amount",op="gte",value=900 if len(calls) > 1 else 899,
                    span="the amount is at least 900")
        return httpx.Response(200,json={"content":[{"type":"text","text":json.dumps(node)}]})

    async def run():
        compiler = Compiler()
        await compiler.client.aclose()
        compiler.client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
        try:
            loop = asyncio.get_running_loop()
            async def compile_spec():
                return await compiler.compile(spec,loop.time()+2)
            left, right = await asyncio.gather(compile_spec(),compile_spec())
            assert left == right == await compile_spec()
            assert left[0]["condition"] == leaf("event.amount","gte",900)
            assert len(calls) == 2 and "Previous attempt failed" in calls[1]["system"]
        finally:
            await compiler.close()
    asyncio.run(run())


def test_facts_include_enabled_rules_after_stop():
    from app.engine import State, plan
    _, payment = events(1)
    payment["_time"] = 20
    stop = dict(id="first",decision="DECLINE",reason="NONE",freeze=True,stop=True,condition={"all":[]})
    later = dict(stop,id="later",condition=leaf("f.out_count_10m","eq",1))
    state = State({"A-113":100},0,{},active=[stop,later])
    result = plan(state, payment)
    assert result.body["facts"] == {"f.out_count_10m":0}
    assert result.body["matched_rules"] == ["first"]
    assert result.body["actions"] == [{"type":"FREEZE","account_id":"A-113"}]
    state.active.pop()
    assert plan(state,payment).body["facts"] == {}


def test_failed_update_preserves_previous_default_and_rules(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "fake")
    rows = json.loads(FIXTURE.read_text())["deliveries"]
    start, login1, login2, swap, update, transfer, _ = [row["event"] for row in rows]
    start["config"]["rules"] = deepcopy(update["rules"])
    update["rules"]["default"] = {"decision":"DECLINE","reason":"NONE"}
    update["rules"]["rules"][0]["text"] += " Unseen phrasing."
    with TestClient(app) as client:
        for event in (start,login1,login2,swap):
            assert client.post("/decide",json=event).status_code == 200
        failed = client.post("/decide",json=update)
        assert failed.status_code == 422
        assert client.post("/decide",json=update).content == failed.content
        held = client.post("/decide",json=transfer)
        assert held.json()["decision"] == "HOLD"
        assert held.json()["matched_rules"] == ["R-ATO-03"]
        later = dict(transfer,seq=7,ts="2026-12-11T02:00:00+06:00",received_at="2026-12-11T02:00:00+06:00")
        assert client.post("/decide",json=later).json()["decision"] == "APPROVE"


@pytest.mark.parametrize("winning_reasons,expected", [
    (["with no fraud reason", "as card testing", "as mule activity", "as card testing"],
     ["CARD_TESTING", "MULE_ACTIVITY"]),
    (["with no fraud reason"], ["NONE"]),
])
def test_winning_reasons_and_duplicate_delivery(monkeypatch, winning_reasons, expected):
    monkeypatch.setenv("LLM_MODE", "local")
    start, first, later = events(2)
    outcomes = ["approve it as a dormant reactivation", "hold it as an account takeover"]
    outcomes.extend("decline it " + reason for reason in winning_reasons)
    rules = [dict(id=str(i), priority=i, enabled=True,
                  text=f"If the amount is at least 10, {outcome}, and keep checking the rest.")
             for i, outcome in enumerate(outcomes)]
    start["config"]["rules"]["rules"] = rules
    with TestClient(app) as client:
        assert client.post("/decide", json=start).status_code == 200
        original = client.post("/decide", json=first)
        assert original.status_code == 200
        body = original.json()
        assert body["decision"] == "DECLINE"
        assert body["reason_codes"] == expected
        assert body["matched_rules"] == [r["id"] for r in rules]
        retry = dict(first, received_at=later["received_at"])
        replay = client.post("/decide", json=retry)
        assert (replay.status_code, replay.content) == (200, original.content)
        conflict = client.post("/decide", json=dict(retry, amount=11))
        assert (conflict.status_code, conflict.json()) == (409, {"error":"PAYLOAD_MISMATCH"})
