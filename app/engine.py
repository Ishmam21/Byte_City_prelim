import json
from dataclasses import dataclass, field

from . import features, rules
from .validate import IN, OUT


def encode(body):
    return json.dumps(body, separators=(",", ":")).encode()


ACK = dict(decision="ACK", reason_codes=["NONE"], matched_rules=[], actions=[])


@dataclass
class State:
    balances: dict
    capacity: int
    default: dict
    active: list = field(default_factory=list)
    history: list = field(default_factory=list)
    holds: dict = field(default_factory=dict)
    payees: dict = field(default_factory=dict)
    fraud: set = field(default_factory=set)
    frozen: set = field(default_factory=set)
    used: dict = field(default_factory=dict)


@dataclass
class Plan:
    body: dict = field(default_factory=lambda: ACK)
    status: int = 200
    balances: dict = field(default_factory=dict)
    freeze: str | None = None
    quota: str | None = None
    open_hold: tuple | None = None
    close_hold: int | None = None
    confirmed: str | None = None
    replacement: tuple | None = None

    def commit(self, state, event):
        seq = event["seq"]
        state.balances.update(self.balances)
        if self.freeze is not None:
            state.frozen.add(self.freeze)
        if self.quota is not None:
            state.used[self.quota] = state.used.get(self.quota, 0) + 1
        if self.open_hold:
            state.holds[seq] = self.open_hold
        if self.close_hold is not None:
            del state.holds[self.close_hold]
        if self.confirmed is not None:
            state.fraud.add(self.confirmed)
        if event["type"] == "TRANSFER":
            state.payees[seq] = event["counterparty"]["account_id"]
        if self.replacement:
            state.active, state.default = self.replacement
        state.history.append(event)


def plan(state, event):
    result = Plan()
    kind = event["type"]
    if kind == "ANALYST_VERDICT":
        ref = event["ref_seq"]
        fraud = event["verdict"] == "FRAUD"
        if fraud:
            result.confirmed = state.payees.get(ref)
        if ref in state.holds:
            source, amount, dest = state.holds[ref]
            credit = source if fraud else dest
            if credit is not None:
                result.balances[credit] = state.balances[credit] + amount
            result.close_hold = ref
        return result
    if kind not in IN | OUT:
        return result

    source, amount = event["account_id"], event["amount"]
    balance = state.balances[source]
    facts, matches, actions = {}, [], []
    if kind in IN:
        decision, reasons = "APPROVE", ["NONE"]
        result.balances[source] = balance + amount
    elif source in state.frozen:
        decision, reasons = "DECLINE", ["ACCOUNT_FROZEN"]
    elif amount > balance:
        decision, reasons = "DECLINE", ["INSUFFICIENT_FUNDS"]
    else:
        for rule in state.active:
            for leaf in rules.leaves(rule["condition"]):
                name = leaf["fact"]
                if name not in facts:
                    facts[name] = features.resolve(name, event, state)
        for rule in state.active:
            if rules.test(rule["condition"], facts):
                matches.append(rule)
                if rule["stop"]:
                    break
        decision, reasons = rules.resolve_matches(matches, state.default)
        hour = event["ts"][:13]
        if decision == "HOLD" and state.used.get(hour, 0) >= state.capacity:
            decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
        if decision == "DECLINE" and any(r["freeze"] and r["decision"] == "DECLINE" for r in matches):
            result.freeze = source
            actions = [dict(type="FREEZE", account_id=source)]
        if decision in ("HOLD", "APPROVE"):
            dest = event["counterparty"]["account_id"] if event.get("rail") == "INTERNAL" else None
            result.balances[source] = balance - amount
            if decision == "HOLD":
                result.open_hold = source, amount, dest
                result.quota = hour
            elif dest is not None:
                result.balances[dest] = result.balances.get(dest, state.balances[dest]) + amount

    ids = [r["id"] for r in matches]
    result.body = dict(decision=decision, reason_codes=reasons, matched_rules=ids, actions=actions,
                       balance_after=result.balances.get(source, balance))
    evidence = ", ".join(ids) or ("incoming credit" if kind in IN else "account checks or ruleset default")
    result.body["explanation"] = f"{decision} by {evidence} ({', '.join(reasons)})."
    if kind in OUT:
        result.body["facts"] = {k:v for k,v in facts.items() if k in features.CATALOG or k in features.BUILTIN}
    return result
