import operator
import unicodedata

COMPARE = {"eq": operator.eq, "neq": operator.ne, "gt": operator.gt, "gte": operator.ge,
           "lt": operator.lt, "lte": operator.le}


def leaves(node):
    if "fact" in node:
        yield node
    elif "not" in node:
        yield from leaves(node["not"])
    else:
        for child in next(iter(node.values())):
            yield from leaves(child)


def test(node, facts):
    if "all" in node:
        return all(test(child, facts) for child in node["all"])
    if "any" in node:
        return any(test(child, facts) for child in node["any"])
    if "not" in node:
        return not test(node["not"], facts)
    fact, op, value = facts.get(node["fact"]), node["op"], node["value"]
    if op == "is_missing":
        return fact is None
    if fact is None:
        return False
    if op in COMPARE:
        return (type(fact) is type(value) and (op in ("eq", "neq") or type(fact) is int)
                and COMPARE[op](fact, value))
    if op in ("in", "not_in"):
        member = any(type(item) is type(fact) and item == fact for item in value)
        return member if op == "in" else not member
    if op == "contains_any" and isinstance(fact, str):
        norm = lambda s: unicodedata.normalize("NFC", s).lower()
        return any(norm(item) in norm(fact) for item in value)
    return False


def resolve_matches(matches, default):
    if not matches:
        return default["decision"], [default["reason"]]
    strength = ["APPROVE", "HOLD", "DECLINE"]
    decision = max((r["decision"] for r in matches), key=strength.index)
    winning_reasons = dict.fromkeys(
        rule["reason"] for rule in matches
        if rule["decision"] == decision and rule["reason"] != "NONE"
    )
    return decision, list(winning_reasons) or ["NONE"]
