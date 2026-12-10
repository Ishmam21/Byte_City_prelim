import json
import re
from datetime import date, datetime


class Invalid(ValueError):
    pass


def reject(_):
    raise ValueError("invalid JSON constant")


def decode(raw):
    try:
        event = json.loads(raw.decode("utf-8"), parse_constant=reject)
        if not isinstance(event, dict):
            raise ValueError
        return event
    except (ValueError, RecursionError):
        raise Invalid("MALFORMED_JSON") from None


def words(values):
    return frozenset(values.split())


OUT = words("TRANSFER MFS_CASHOUT CARD_TXN BILL_PAY")
IN = words("SALARY_CREDIT REMITTANCE_IN")
REASONS = words("NONE ACCOUNT_TAKEOVER MULE_ACTIVITY SOCIAL_ENGINEERING_SCAM CARD_TESTING DORMANT_REACTIVATION")
DEFAULT = dict(decision=words("APPROVE DECLINE HOLD"), reason=REASONS)
RULES = dict(version=str, default=DEFAULT, rules=[dict(id=str, priority=int, enabled=bool, text=str)])
CONFIG = dict(night_start="ts", night_end="ts", hold_capacity_per_hour="natural", gap_timeout_ms="positive",
              accounts=[dict(account_id=str, customer_id=str, balance="natural")], rules=RULES)
CUSTOMER = dict(id=str, segment=words("STUDENT SALARIED BUSINESS ELDERLY EXPAT_FAMILY GENERAL"),
                age_band=words("18-25 26-35 36-45 46-59 60+"), account_age_days="natural",
                last_active_days="natural", avg_monthly_out="natural", home_geo=str)
PAYEE = dict(account_id=str, bank=str, name=str)
MONEY = dict(customer=CUSTOMER, account_id=str, amount="positive")
FIELDS = {
    "SESSION_START": dict(config=CONFIG), "SESSION_END": {}, "RULES_UPDATE": dict(rules=RULES),
    "LOGIN": dict(customer=CUSTOMER, device_id=str, geo=str, success=bool),
    "SIM_SWAP": dict(customer=CUSTOMER),
    "DEVICE_CHANGE": dict(customer=CUSTOMER, old_device_id=str, new_device_id=str),
    "PASSWORD_RESET": dict(customer=CUSTOMER, device_id=str, method=str),
    "BENEFICIARY_ADD": dict(customer=CUSTOMER, beneficiary=PAYEE),
    "ANALYST_VERDICT": dict(ref_seq="positive", verdict=words("FRAUD LEGIT")),
    "TRANSFER": dict(**MONEY, rail=words("NPSB BEFTN RTGS INTERNAL"), device_id=str, geo=str,
                     counterparty=dict(**PAYEE, first_seen="date"), memo="memo"),
    "MFS_CASHOUT": dict(**MONEY, agent_id=str, geo=str, memo="memo"),
    "CARD_TXN": dict(**MONEY, card_id=str, merchant=dict(id=str, category=str, country=str),
                     entry_mode=words("ONLINE POS")),
    "BILL_PAY": dict(**MONEY, biller_category=str),
    "SALARY_CREDIT": dict(**MONEY, source=str), "REMITTANCE_IN": dict(**MONEY, source_country=str),
}
ENVELOPE = dict(session_id=str, seq="positive", type=str, ts="ts", received_at="ts")


def check(value, schema):
    if value is None:
        if schema in ("date", "memo"):
            return None
        raise Invalid("MISSING_FIELD")
    if isinstance(schema, dict) and isinstance(value, dict):
        result = {}
        for name, spec in schema.items():
            if name not in value:
                if spec == "memo":
                    continue
                raise Invalid("MISSING_FIELD")
            result[name] = check(value[name], spec)
        return result
    if isinstance(schema, list) and isinstance(value, list):
        return [check(item, schema[0]) for item in value]
    if type(value) is schema:
        return value
    if type(value) is int and ((schema == "positive" and value > 0) or (schema == "natural" and value >= 0)):
        return value
    if isinstance(value, str):
        if schema == "memo" or isinstance(schema, frozenset) and value in schema:
            return value
        try:
            if schema == "ts" and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+06:00", value):
                datetime.fromisoformat(value)
                return value
            if schema == "date" and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                date.fromisoformat(value)
                return value
        except ValueError:
            pass
    raise Invalid("INVALID_FIELD")


def validate(raw):
    data = decode(raw)
    event = check(data, ENVELOPE)
    kind = event["type"]
    if kind not in FIELDS:
        raise Invalid("UNKNOWN_TYPE")
    event.update(check(data, FIELDS[kind]))
    if event["received_at"] < event["ts"] or kind == "SESSION_START" and event["seq"] != 1:
        raise Invalid("INVALID_FIELD")
    return event
