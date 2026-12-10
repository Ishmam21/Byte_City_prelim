from dataclasses import dataclass
from datetime import date

from .validate import FIELDS, OUT


def lookup(event, path):
    for part in path.split("."):
        if not isinstance(event, dict):
            return None
        event = event.get(part)
    return event


def paths(schema, prefix="event."):
    for name, value in schema.items():
        if isinstance(value, dict):
            yield from paths(value, prefix + name + ".")
        else:
            yield prefix + name


EVENT = {"event.type"}
for kind, schema in FIELDS.items():
    if kind not in ("SESSION_START", "RULES_UPDATE"):
        EVENT.update(paths(schema))

A, C, D, K, P = "account_id", "customer.id", "device_id", "card_id", "counterparty.account_id"
BUILTIN = {
    "account.balance": "available source balance before this payment",
    "txn.hour": "Dhaka hour", "txn.geo_is_home": "geo equals home_geo",
    "txn.amount_pct_of_monthly_avg": "floor(amount * 100 / max(1, monthly average))",
    "counterparty.is_new": "transfer to a payee this customer never paid before",
    "counterparty.first_seen_days": "calendar days since first payment to payee",
    "counterparty.confirmed_fraud": "payee confirmed fraudulent by analysts",
    "counterparty.mins_since_beneficiary_add": "whole minutes since customer last added this payee",
}


@dataclass(frozen=True)
class Feature:
    types: tuple
    key: str
    op: str
    window: int
    field: str
    current: bool
    where: str


CATALOG = {}


def add(name, types, key, op="count", windows=(0,), field="amount", current=False, where=""):
    for window in windows:
        CATALOG["f." + name.format(window)] = Feature(tuple(sorted(types.split())), key, op, window, field, current, where)


card, cash, transfer, login = "CARD_TXN", "MFS_CASHOUT", "TRANSFER", "LOGIN"
out = " ".join(sorted(OUT))
add("agents_90m", cash, A, "distinct", [90], "agent_id", True)
add("bills_20m", "BILL_PAY", A, windows=[20])
for name, w in [("card_30m",30), ("card_cnt_5m",5), ("card_count_10m",10), ("card_txn_15m",15)]:
    add(name, card, K, windows=[w])
add("card_max_120m", card, K, "max", [120], current=True)
add("card_max_30m", card, K, "max", [30])
add("cash_count_60m", cash, C, windows=[60])
add("cash_max_45m", cash, A, "max", [45])
add("cashouts_10m", cash, A, windows=[10])
for name, w, inc in [("cp_senders_30m",30,True), ("payers_60m",60,False),
                     ("senders_15m",15,True), ("senders_to_cp_60m",60,True)]:
    add(name, transfer, P, "distinct", [w], A, inc)
add("cust_amt_60m", "TRANSFER LOGIN", C, "sum", [60])
add("dev_big_60m", "TRANSFER MFS_CASHOUT", D, windows=[60], where="amount>=10000")
add("dev_fail_30m", login, D, windows=[30], where="failed")
add("dev_people_60m", "LOGIN TRANSFER", D, "distinct", [60], C)
add("devices_60m", login, C, "distinct", [60], D)
add("failed_25m", login, C, windows=[25], where="failed")
add("failed_logins_{}m", login, C, windows=[20,30,45,60], where="failed")
add("out_cnt_60m", out, A, windows=[60])
add("out_count_{}m", out, A, windows=[10,15,20,25,30])
add("out_new_sum_90m", transfer, A, "sum", [90], where="new payee")
add("out_sum_30m_inc", out, A, "sum", [30], current=True)
add("out_sum_{}m", out, A, "sum", [15,30,60,90])
add("small_card_10m", card, K, windows=[10], where="amount<=100")
add("tr_max_60m", transfer, A, "max", [60])
add("last_memo", transfer, A, "latest", field="memo")
add("last_out_memo", "TRANSFER MFS_CASHOUT", A, "latest", field="memo")
add("last_reset_method", "PASSWORD_RESET", C, "latest", field="method")
add("new_device", "DEVICE_CHANGE", C, "latest", field="new_device_id")
for suffix, types, key, where in [("device_change","DEVICE_CHANGE",C,""), ("fail",login,C,"failed"),
                                  ("login",login,C,"successful"), ("out",out,A,""),
                                  ("reset","PASSWORD_RESET",C,""), ("sim_swap","SIM_SWAP",C,"")]:
    add("mins_since_" + suffix, types, key, "minutes", where=where)


def qualifies(row, where):
    if where == "failed":
        return row["success"] is False
    if where == "successful":
        return row["success"] is True
    if where == "amount>=10000":
        return row["amount"] >= 10000
    if where == "amount<=100":
        return row["amount"] <= 100
    if where == "new payee":
        return row["counterparty"]["first_seen"] is None
    return True


def scan(spec, event, history):
    from itertools import chain
    key = lookup(event, spec.key)
    if key is None:
        return None
    rows = chain((event,) if spec.current else (), reversed(history))
    values = []
    for row in rows:
        age = event["_time"] - row["_time"]
        if spec.window and age > 60 * spec.window:
            break
        if row["type"] not in spec.types or lookup(row, spec.key) != key or not qualifies(row, spec.where):
            continue
        if spec.op == "minutes":
            return age // 60
        value = lookup(row, spec.field)
        if spec.op == "latest":
            return value
        if spec.op == "count" or value is not None:
            values.append(value)
    if spec.op == "count":
        return len(values)
    if spec.op == "distinct":
        return len(set(values))
    if spec.op == "sum":
        return sum(values)
    return max(values, default=None)


def resolve(name, e, state):
    if name in EVENT:
        return lookup(e, name[6:])
    if name in CATALOG:
        return scan(CATALOG[name], e, state.history)
    if name == "account.balance":
        return state.balances[e[A]]
    if name == "txn.hour":
        return int(e["ts"][11:13])
    if name == "txn.geo_is_home" and "geo" in e:
        return e["geo"] == e["customer"]["home_geo"]
    if name == "txn.amount_pct_of_monthly_avg":
        return e["amount"] * 100 // max(1, e["customer"]["avg_monthly_out"])
    if e["type"] == transfer:
        cp = e["counterparty"]
        if name == "counterparty.is_new":
            return cp["first_seen"] is None
        if name == "counterparty.first_seen_days" and cp["first_seen"]:
            return (date.fromisoformat(e["ts"][:10]) - date.fromisoformat(cp["first_seen"])).days
        if name == "counterparty.confirmed_fraud":
            return cp[A] in state.fraud
        if name == "counterparty.mins_since_beneficiary_add":
            for row in reversed(state.history):
                if row["type"] == "BENEFICIARY_ADD" and row["beneficiary"][A] == cp[A] and lookup(row,C) == lookup(e,C):
                    return (e["_time"] - row["_time"]) // 60
    return None
