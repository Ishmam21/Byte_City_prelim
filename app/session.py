import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime

from .compiler import CompilationError
from .engine import Plan, State, encode, plan
from .validate import IN, OUT, Invalid, validate

LOG = logging.getLogger(__name__)


def error(status, code):
    return status, encode({"error":code})


@dataclass
class Entry:
    event: dict
    identity: str
    admitted: float
    deadline: float
    result: asyncio.Future
    compiler: asyncio.Task | None


class Session:
    def __init__(self, config, compiler):
        self.loop = asyncio.get_running_loop()
        self.compiler = compiler
        self.state = State({a["account_id"]: a["balance"] for a in config["accounts"]},
                           config["hold_capacity_per_hour"], config["rules"]["default"])
        try:
            self.gap = config["gap_timeout_ms"] / 1000
        except OverflowError:
            self.gap = float("inf")
        self.cursor = 1
        self.final = {}
        self.pending = {}
        self.timer = None
        self.scheduled = False
        self.closed = self.broken = False

    def admit(self, event, arrived):
        seq = event["seq"]
        payload = {key: value for key, value in event.items() if key != "received_at"}
        identity = json.dumps(payload, sort_keys=True, separators=(",",":"))
        if seq in self.final:
            previous, response = self.final[seq]
            return response if identity == previous else error(409, "PAYLOAD_MISMATCH")
        if seq in self.pending:
            previous = self.pending[seq]
            return previous.result if identity == previous.identity else error(409,"PAYLOAD_MISMATCH")
        if self.broken:
            return error(500,"INTERNAL_ERROR")
        if seq < self.cursor or self.closed:
            return error(409,"STALE_SEQ")
        event["_time"] = int(datetime.fromisoformat(event["ts"]).timestamp())
        task = None
        if event["type"] in ("RULES_UPDATE","SESSION_START"):
            spec = event.get("config",event)["rules"]
            task = self.loop.create_task(self.compiler.compile(spec, arrived + 5))
            task.add_done_callback(self.wake)
        entry = Entry(event, identity, self.loop.time(), arrived + 7.5, self.loop.create_future(), task)
        self.pending[seq] = entry
        self.wake()
        return entry.result

    def wake(self, *_):
        if not self.scheduled and not self.broken:
            self.scheduled = True
            self.loop.call_soon(self.drain)

    def drain(self):
        self.scheduled = False
        if self.broken:
            return
        if self.timer:
            self.timer.cancel()
            self.timer = None
        while self.pending:
            now = self.loop.time()
            for seq, expired in list(self.pending.items()):
                if now >= expired.deadline:
                    del self.pending[seq]
                    expired.result.set_result(error(500, "INTERNAL_ERROR"))
                    if expired.compiler and not expired.compiler.done():
                        expired.compiler.cancel()
            if not self.pending:
                return
            request_deadline = min(p.deadline for p in self.pending.values())
            if self.cursor not in self.pending:
                deadline = min(p.admitted for p in self.pending.values()) + self.gap
                if self.loop.time() < deadline:
                    self.timer = self.loop.call_at(min(deadline, request_deadline), self.wake)
                    return
                self.cursor = min(self.pending)
            entry = self.pending[self.cursor]
            if entry.compiler and not entry.compiler.done():
                self.timer = self.loop.call_at(request_deadline, self.wake)
                return
            try:
                transition = plan(self.state, entry.event)
                if entry.compiler:
                    try:
                        compiled = entry.compiler.result()
                        transition.replacement = compiled, entry.event.get("config",entry.event)["rules"]["default"]
                    except CompilationError:
                        transition = Plan(body={"error":"COMPILATION_FAILED"},status=422)
                response = transition.status, encode(transition.body)
                if self.loop.time() >= entry.deadline:
                    raise TimeoutError("request expired")
            except Exception:
                LOG.exception("Planning failed at seq %s", self.cursor)
                del self.pending[self.cursor]
                entry.result.set_result(error(500,"INTERNAL_ERROR"))
                continue
            try:
                transition.commit(self.state, entry.event)
                self.final[self.cursor] = entry.identity, response
                del self.pending[self.cursor]
                self.cursor += 1
                self.closed = entry.event["type"] == "SESSION_END"
                entry.result.set_result(response)
                if self.closed:
                    for waiting in self.pending.values():
                        waiting.result.set_result(error(409, "STALE_SEQ"))
                        if waiting.compiler:
                            waiting.compiler.cancel()
                    self.pending.clear()
            except Exception:
                LOG.exception("Commit failed at seq %s", self.cursor)
                self.broken = True
                for waiting in self.pending.values():
                    waiting.result.set_result(error(500,"INTERNAL_ERROR"))
                self.pending.clear()
                return


class Service:
    def __init__(self, compiler):
        self.compiler = compiler
        self.sessions = {}

    async def handle(self, raw, arrived):
        try:
            e = validate(raw)
            sid = e["session_id"]
            if sid not in self.sessions:
                if e["type"] != "SESSION_START":
                    raise Invalid("UNKNOWN_SESSION")
                self.sessions[sid] = Session(e["config"], self.compiler)
            session = self.sessions[sid]
            if e["type"] in IN | OUT:
                balances = session.state.balances
                if e["account_id"] not in balances or (e.get("rail") == "INTERNAL" and
                                                       e["counterparty"]["account_id"] not in balances):
                    raise Invalid("UNKNOWN_ACCOUNT")
            result = session.admit(e, arrived)
            if isinstance(result, asyncio.Future):
                return await asyncio.shield(result)
            return result
        except Invalid as exc:
            return error(400,str(exc))

    async def close(self):
        tasks = []
        for session in self.sessions.values():
            if session.timer:
                session.timer.cancel()
            session.broken = True
            for entry in session.pending.values():
                entry.result.cancel()
                if entry.compiler:
                    entry.compiler.cancel()
                    tasks.append(entry.compiler)
            session.pending.clear()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.compiler.close()
