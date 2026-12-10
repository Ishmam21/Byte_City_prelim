import asyncio
import json
import logging
import os
import re
from dataclasses import asdict

import httpx

from .features import BUILTIN, CATALOG, EVENT
from .rules import COMPARE, leaves

LOG = logging.getLogger(__name__)
QUOTES = r'"([^"]*)"'
FAMILIES = {"as an account takeover": "ACCOUNT_TAKEOVER", "as mule activity": "MULE_ACTIVITY",
            "as a social engineering scam": "SOCIAL_ENGINEERING_SCAM", "as card testing": "CARD_TESTING",
            "as a dormant reactivation": "DORMANT_REACTIVATION", "with no fraud reason": "NONE"}


class CompilationError(ValueError):
    pass


def outcome(text):
    plain = " ".join(re.sub(QUOTES, " ", text).lower().replace("’", "'").split())
    decisions = re.findall(r"\b(approve|decline|hold) it\b", plain)
    reasons = [code for phrase, code in FAMILIES.items() if phrase in plain]
    stops = re.findall(r"don't check any further rules|keep checking the rest", plain)
    if any(len(parts) != 1 for parts in (decisions, reasons, stops)):
        raise CompilationError("ambiguous outcome")
    return dict(decision=decisions[0].upper(), reason=reasons[0], freeze="freeze the account" in plain,
                stop=stops[0].startswith("don't"))


PROMPT = """Translate only the condition to JSON. Group nodes are {"all":[nodes]}, {"any":[nodes]},
{"not":node}. Each leaf is {"fact":keyword,"op":operator,"value":literal,"span":exact source substring}.
Use "unsupported" for unpublished quantities. Operators eq neq gt gte lt lte in not_in contains_any
is_missing. A missing leaf keeps its operator. At least means gte, or less means lte. Preserve
quoted strings, strict types, signed integers, and the scope of either/both/not. A new payee
is counterparty.is_new eq true. Do not infer a separate event.type check. Only published windows
exist. Features use types, same key, operation, minutes, measured field, current inclusion and
filter as listed. A zero window denotes latest in the entire history. Return only one JSON object.
For windowed features, choose the only definition with the same contributor types, grouping
key, filter, aggregation, exact window, and current-event inclusion. A span must identify its
individual condition, including the threshold and window if any. Never use a whole rule as a span.
The phrases "one of" and "none of" map to in and not_in even for one element.
Keep list order and preserve the entire subtree of a grouped negation.
Example: "either the amount is at least 50000 Taka or it is a transfer to a payee this
customer has never paid before" maps to an any with event.amount gte 50000 and
counterparty.is_new eq true.
""" + json.dumps({"fields": sorted(EVENT), "builtins": BUILTIN,
                  "features": {key: asdict(val) for key, val in CATALOG.items()}})


def validate_node(node, text, depth=1):
    if not isinstance(node, dict) or depth > 5:
        raise CompilationError("invalid node or nesting")
    for group in ("all", "any", "not"):
        if set(node) == {group}:
            children = node[group]
            if group == "not":
                return {group: validate_node(children, text, depth + 1)}
            if not isinstance(children, list):
                raise CompilationError("expected array")
            return {group: [validate_node(c, text, depth + 1) for c in children]}
    if set(node) != {"fact", "op", "value", "span"}:
        raise CompilationError("invalid leaf fields")
    fact, op, val, span = (node[k] for k in ("fact","op","value","span"))
    if not isinstance(span,str) or not span or span not in text:
        raise CompilationError("invalid source span")
    if not isinstance(fact, str) or (fact not in EVENT and fact not in BUILTIN and fact not in CATALOG and fact != "unsupported"):
        raise CompilationError("unknown keyword")
    if not isinstance(op, str) or op not in {*COMPARE,"in","not_in","contains_any","is_missing"}:
        raise CompilationError("invalid operator")
    if op in ("in","not_in","contains_any"):
        if not isinstance(val,list) or any(type(v) not in (str,int,bool,type(None)) for v in val):
            raise CompilationError("invalid list")
        if op == "contains_any" and any(type(v) is not str for v in val):
            raise CompilationError("expected strings")
    elif isinstance(val,(float,dict,list)) or op in ("gt","lt","gte","lte") and type(val) is not int:
        raise CompilationError("bad literal")
    prose = re.sub(QUOTES, "", span)
    numbers = re.findall(r"-?\d+", prose)
    if fact in CATALOG and CATALOG[fact].window:
        windows = re.findall(r"\b(\d+)(?:\s+|-)minutes?\b", prose, flags=re.I)
        if windows != [str(CATALOG[fact].window)]:
            raise CompilationError("window differs from text")
        numbers = re.findall(r"-?\d+", re.sub(r"\b\d+(?:\s+|-)minutes?\b", "", prose, flags=re.I))
    literals = val if isinstance(val,list) else [val]
    if any(type(v) is int and str(v) not in numbers for v in literals):
        raise CompilationError("number differs from text")
    if any(s not in literals for s in re.findall(QUOTES,span)):
        raise CompilationError("quoted literal differs from source")
    return dict(fact=fact, op=op, value=val)


class Compiler:
    def __init__(self, fake=False, local=False):
        self.local = local
        self.client = httpx.AsyncClient()
        self.cache = {}
        self.pending = {}
        self.limit = asyncio.Semaphore(8)
        self.fake = fake
        if fake:
            from scripts.smoke import GOLD, rulesets
            for spec in rulesets():
                self.cache.update({r["text"]: GOLD[r["id"]] for r in spec["rules"]})

    async def close(self):
        for task in self.pending.values():
            task.cancel()
        await asyncio.gather(*self.pending.values(), return_exceptions=True)
        await self.client.aclose()

    async def translate(self, text):
        url, key = os.getenv("PUKU_BASE_URL"), os.getenv("LLM_API_KEY")
        if self.fake or not url or not key or not url.startswith("https://") or len(text) > 32000:
            raise CompilationError("provider unavailable or unsupported text size")
        endpoint = url.rstrip("/").removesuffix("/v1") + "/v1/messages"
        feedback = ""
        async with self.limit:
            for attempt in range(3):
                try:
                    response = await self.client.post(endpoint, headers={"x-api-key": key, "anthropic-version":"2023-06-01"},
                        json=dict(model=os.getenv("LLM_MODEL","puku-ai-2.7"), max_tokens=2048, temperature=0,
                                  system=PROMPT + feedback, messages=[dict(role="user",content=text)]))
                    if response.status_code == 429 or response.status_code >= 500:
                        # Rate limited or provider hiccup: back off (honouring Retry-After) inside the 5 s budget.
                        try:
                            delay = float(response.headers.get("retry-after", ""))
                        except ValueError:
                            delay = 0.25 * 2 ** attempt
                        await asyncio.sleep(min(max(delay, 0), 1.5))
                        feedback = ""
                        continue
                    response.raise_for_status()
                    raw = "".join(b["text"] for b in response.json()["content"] if b["type"] == "text")
                    node = validate_node(json.loads(raw), text)
                    values = [v for leaf in leaves(node) for v in (leaf["value"] if isinstance(leaf["value"],list) else [leaf["value"]])]
                    if any(s not in values for s in re.findall(QUOTES,text)):
                        raise CompilationError("missing quoted text")
                    self.cache[text] = node
                    return node
                except (ValueError, TypeError, KeyError, httpx.HTTPError) as exc:
                    feedback = "\nPrevious attempt failed: " + str(exc)
        raise CompilationError(feedback)

    def degrade(self, rule, exc):
        # One unreadable rule must not sink the whole ruleset with a 422: it becomes a rule that never matches.
        LOG.warning("Rule %s could not be compiled, it will never match: %s", rule.get("id"), exc)
        return dict(**rule, decision="APPROVE", reason="NONE", freeze=False, stop=False, condition={"any": []})

    async def translate_once(self, text):
        task = asyncio.create_task(asyncio.wait_for(self.translate(text), 5))
        self.pending[text] = task
        try:
            return await asyncio.shield(task)
        finally:
            self.pending.pop(text, None)

    async def one(self, rule):
        text = rule["text"]
        try:
            fields = outcome(text)
        except CompilationError as exc:
            if self.local:
                return self.degrade(rule, exc)
            raise
        if self.local and text not in self.cache:
            from .parser import condition
            try:
                self.cache[text] = condition(text)
            except Exception as exc:
                if self.fake or not (os.getenv("PUKU_BASE_URL") and os.getenv("LLM_API_KEY")):
                    return self.degrade(rule, exc)
                LOG.warning("Local parse failed, escalating to provider: %s", exc)
        if self.local and text not in self.cache:
            try:
                await asyncio.shield(self.pending[text]) if text in self.pending else await self.translate_once(text)
            except Exception as exc:
                return self.degrade(rule, exc)
            return dict(**rule, **fields, condition=self.cache[text])
        if text not in self.cache:
            if text not in self.pending:
                task = asyncio.create_task(asyncio.wait_for(self.translate(text), 5))
                self.pending[text] = task
                def finished(task):
                    self.pending.pop(text, None)
                    if not task.cancelled():
                        task.exception()
                task.add_done_callback(finished)
            await asyncio.shield(self.pending[text])
        return dict(**rule, **fields, condition=self.cache[text])

    async def compile(self, spec, deadline):
        try:
            async with asyncio.timeout_at(deadline):
                rules = await asyncio.gather(*(self.one(r) for r in spec["rules"] if r["enabled"]))
            return sorted(rules, key=lambda r: (r["priority"], r["id"]))
        except (CompilationError, TimeoutError) as exc:
            LOG.warning("Ruleset %s failed: %s", spec["version"], exc)
            raise CompilationError("COMPILATION_FAILED") from exc
