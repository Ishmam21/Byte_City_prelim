import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, Request, Response
from pydantic import BaseModel

from .compiler import Compiler
from .session import Service
from .validate import ENVELOPE, FIELDS
from scripts.smoke import FIXTURE


@asynccontextmanager
async def lifespan(app):
    load_dotenv()
    app.state.service = Service(Compiler(fake=os.getenv("LLM_MODE") == "fake", local=os.getenv("LLM_MODE", "local") == "local"))
    try:
        yield
    finally:
        await app.state.service.close()


DESCRIPTION = """
Real-time fraud rule engine for the Byte City simulated banking nights.

Every event of a night is posted to `POST /decide`. The service puts events back into `seq` order,
keeps each night's ledger, holds and freezes, compiles the risk desk's spoken English rules into exact
conditions, and returns the one correct decision synchronously.

* **Ordering**: out-of-order events wait for missing sequences up to `gap_timeout_ms`, then the gap is skipped.
* **Idempotency**: a duplicate `seq` returns the exact bytes of the first response; a different payload is `409 PAYLOAD_MISMATCH`.
* **Rules**: compiled by a local deterministic parser, cached per text, with optional LLM escalation.
* **State**: in memory, one process, one worker. Nights are fully isolated by `session_id`.
"""
TAGS = [
    {"name": "Decisions", "description": "The single event endpoint the grader streams every night through."},
    {"name": "Operations", "description": "Liveness for the platform and the grader."},
]

app = FastAPI(title="Night Watch", version="2.0.0", description=DESCRIPTION, openapi_tags=TAGS,
              lifespan=lifespan)


class Health(BaseModel):
    status: Literal["ok"]


class Ack(BaseModel):
    decision: Literal["ACK"]
    reason_codes: list[Literal["NONE"]]
    matched_rules: list[str]
    actions: list[dict]


class Money(BaseModel):
    decision: Literal["APPROVE","DECLINE","HOLD"]
    reason_codes: list[str]
    matched_rules: list[str]
    actions: list[dict]
    facts: dict | None = None
    balance_after: int
    explanation: str


@app.get("/health", tags=["Operations"], summary="Liveness check")
async def health() -> Health:
    return Health(status="ok")


def schema(spec):
    if isinstance(spec,dict):
        return dict(type="object",properties={k:schema(v) for k,v in spec.items()},required=[k for k in spec if k != "memo"])
    if isinstance(spec,list):
        return dict(type="array", items=schema(spec[0]))
    if isinstance(spec,frozenset):
        return dict(type="string",enum=sorted(spec))
    if spec in ("date","memo"):
        return dict(anyOf=[dict(type="string"), dict(type="null")])
    return dict(type="boolean" if spec is bool else "integer" if spec in (int,"natural","positive") else "string")


rows = json.loads(FIXTURE.read_text())["deliveries"]
variants = []
for kind, fields in FIELDS.items():
    variant = schema(ENVELOPE | fields)
    variant["properties"]["type"]["const"] = kind
    variants.append(variant)
body_doc = {"required":True,"content":{"application/json":{
    "schema":{"oneOf":variants}, "examples":{
        "start":{"value":rows[0]["event"]},
        "transfer":{"summary":"Submit sequences 1 through 5 first","value":rows[5]["event"]}}}}}
errors = {status: {"description":" / ".join(codes),"content":{"application/json":{"schema":{
    "type":"object","required":["error"],"properties":{"error":{"type":"string","enum":codes}}}}}}
          for status,codes in [(400,["MALFORMED_JSON","MISSING_FIELD","INVALID_FIELD","UNKNOWN_TYPE","UNKNOWN_ACCOUNT","UNKNOWN_SESSION"]),
                               (409,["STALE_SEQ","PAYLOAD_MISMATCH"]), (422,["COMPILATION_FAILED"])]}


@app.post("/decide", tags=["Decisions"], summary="Decide one event of a night",
           description="Accepts any event type from the request schema and returns ACK, APPROVE, HOLD or DECLINE, "
                       "or a 400/409/422 error body.",
           response_model=Ack | Money, responses=errors, openapi_extra={"requestBody":body_doc})
async def decide(request: Request):
    arrived = asyncio.get_running_loop().time()
    status, body = await request.app.state.service.handle(await request.body(), arrived)
    return Response(body, status_code=status, media_type="application/json")
