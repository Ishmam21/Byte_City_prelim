import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.parser import condition
from scripts.smoke import GOLD, leaf, rulesets
from scripts.load import events


@pytest.mark.parametrize("rule", [r for spec in rulesets() for r in spec["rules"]])
def test_fixture_text_without_cache(rule):
    assert condition(rule["text"]) == GOLD[rule["id"]]


@pytest.mark.parametrize(("words","expected"), [
    ('the memo contains any of these, ignoring case: "Gift or grocery", "বাংলা" and "decline it"',
     leaf("event.memo","contains_any",["Gift or grocery","বাংলা","decline it"])),
    ('the merchant category is none of these: " Cash "',leaf("event.merchant.category","not_in",[" Cash "])),
    ('the Dhaka hour is at least 22',leaf("txn.hour","gte",22)),
    ('the account balance is more than -5',leaf("account.balance","gt",-5)),
    ('the amount is the string "7000"',leaf("event.amount","eq","7000")),
    ('the memo is missing or null',leaf("event.memo","is_missing",None)),
    ('the customer has failed to log in 3 or more times in the 20 minutes before this event',
     leaf("f.failed_logins_20m","gte",3)),
    ('it is not the case that the number of outgoing payments in the last 12 minutes is at least 3',
     {"not":leaf("unsupported","gte",3)}),
    ('either both the amount is at least 60 and the amount is less than 80 or the memo equals "a and b"',
     {"any":[{"all":[leaf("event.amount","gte",60),leaf("event.amount","lt",80)]},leaf("event.memo","eq","a and b")]}),
    ('the number of different sender accounts to the same payee in the last 30 minutes including the current payment is at least 2',
     leaf("unsupported","gte",2)),  # No contributor event type supplied.
    ('the number of different sender accounts among transfers to the same payee in the last 30 minutes including the current payment is at least 2',
     leaf("f.cp_senders_30m","gte",2)),
])
def test_unseen_conditions(words, expected):
    assert condition("If "+words+", then hold it as mule activity and keep checking the rest.") == expected


def test_local_rules_through_http(monkeypatch):
    monkeypatch.setenv("LLM_MODE","local")
    start, payment = events(1)
    spec = start["config"]["rules"]
    spec["rules"] = [dict(id="custom",priority=0,enabled=True,
        text="If both the amount is at least 10 and the account balance equals 100, decline it as mule activity and don't check any further rules.")]
    with TestClient(app) as c:
        assert c.post("/decide",json=start).status_code == 200
        result = c.post("/decide",json=payment).json()
        assert result["decision"] == "DECLINE" and result["matched_rules"] == ["custom"]
        assert result["facts"] == {"account.balance":100}


@pytest.mark.parametrize(("words","fact","value"), [
    ("the total amount of transfers or logins for the same customer in the last 60 minutes is at least 900", "f.cust_amt_60m",900),
    ("the largest amount of card payments for the same card in the last 120 minutes including the current payment is at least 900", "f.card_max_120m",900),
    ("the number of different customers among logins or transfers from the same device in the last 60 minutes is at least 3", "f.dev_people_60m",3),
    ("the number of card payments of at most 100 Taka for the same card in the last 10 minutes is at least 2", "f.small_card_10m",2),
    ("the full minutes since the last successful login is at least 10","f.mins_since_login",10),
    ("the full minutes since this customer last added this payee as a beneficiary is at least 10","counterparty.mins_since_beneficiary_add",10),
])
def test_additional_catalog_meanings(words, fact, value):
    assert condition(f"Hold it as card testing when {words}, and keep checking the rest.") == leaf(fact,"gte",value)
