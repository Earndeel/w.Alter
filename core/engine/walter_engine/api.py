"""Walter Engine API v1 — the canonical door of the native engine (2026-11-17; contract engine-api.v1.json, unchanged).

The same contract the DSH-hosted door served since lot E4 (Telegram, the web, Walter modules, tests use it as is):
POST /v1 {version: 1, op, …}, GET /v1/health, GET /v1/events?session_id=&since_seq= (SSE), loopback only, an agent
token in a header compared in constant time. It owns no loop: it maps a door's conversation `<door>/<account>/<conv>`
to ONE engine session (bindings.json, the table the DSH door kept — imported sessions keep their ids) and asks the
engine to submit, follow, interrupt, answer.

Identity (Core, 2026-11-17): who speaks is resolved by the engine from the instance's account registry, never from
what a client claims — a test account (`e2e`) is a `test` principal on every door, its conversations are filed on the
Run Plane's `test` channel (never the owner's objectives), an `owner` claim for an account the instance does not list
is refused. Rows written before this rule are re-resolved when they are read.

Additions for the native web interface (same door, owner only): `session.history` (a page of client events),
`session.rename`.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import contextlib
import time
import uuid
from pathlib import Path

from . import config, identity, journal

DOORS = ["web", "telegram", "api", "mcp", "command", "schedule", "webhook", "lab"]
SESSION_ID = re.compile(r"^(web|telegram|api|mcp|command|schedule|webhook|lab)/[A-Za-z0-9._:@/-]{1,200}$")
PART = re.compile(r"^[A-Za-z0-9._:@-]{1,100}$")
MODEL_ID = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")
LEVELS = ("L1", "L2", "L3")
PRESET_OF = {"web": "web-owner", "telegram": "telegram-owner", "api": "api", "command": "command", "mcp": "api",
             "schedule": "api", "webhook": "api", "lab": "api"}
KEY_PREFIXES = ("dsh/vm/", "walter/vm/")
VIAS = ("voice",)                       # a medium an owner message came through inside its door (a call, 2026-11-29)
RELAYS = ("gpt-web", "dot")            # a message relayed as is to another service instead of Walter (GPT web 2026-11-29, Dot 2026-12-14)
ROUTES = (*RELAYS, "opus")             # opus (2026-12-16): Walter answers, on the model the owner picked (engine.OWNER_PICKS)


def reply_ref(msg: dict) -> dict | None:
    """`message.reply_to` (2026-12-01, a door's native reply): the earlier exchange the owner points at — the request
    id or the turn it belongs to, the passage he quoted, the text his door showed (for a reference the engine no
    longer has). Validated and bounded here; it is a signal for Context's decision, never an instruction."""
    r = msg.get("reply_to")
    if r is None:
        return None
    if not isinstance(r, dict):
        raise ApiError(400, "invalid_reply_to", "reply_to: {request_id?, turn?, role?, quote?, excerpt?}")
    out: dict = {}
    if isinstance(r.get("request_id"), str) and 8 <= len(r["request_id"]) <= 200:
        out["request_id"] = r["request_id"]
    if isinstance(r.get("turn"), int) and not isinstance(r.get("turn"), bool) and r["turn"] > 0:
        out["turn"] = r["turn"]
    if r.get("role") in ("owner", "assistant"):
        out["role"] = r["role"]
    for k, n in (("quote", 1024), ("excerpt", 1500)):
        if isinstance(r.get(k), str) and r[k].strip():
            out[k] = r[k].strip()[:n]
    if not out.get("request_id") and not out.get("turn") and not out.get("excerpt"):
        raise ApiError(400, "invalid_reply_to", "reply_to needs request_id, turn or excerpt")
    return out


RECORD_MAX_LINES, RECORD_MAX_CHARS = 200, 60_000
MAX_WAIT_MS = 30 * 60_000


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.status, self.code, self.detail = status, code, detail or code


def ensure_token(path: Path) -> str:
    """The token clients present; created once (0600), never logged, never in a URL."""
    try:
        t = path.read_text().strip()
        if len(t) >= 32:
            return t
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    t = secrets.token_hex(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(t + "\n")
    return t


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(str(a).encode(), str(b).encode())


def mission(d: dict) -> str:
    parts = ["[Délégation Walter] Tu exécutes une sous-tâche pour un autre agent. Tu ne vois pas sa conversation : "
             "tout ce qu'il faut est ci-dessous. Réponds par le résultat lui-même, vérifiable, sans préambule.", "",
             f"Objectif : {d['goal'].strip()}"]
    if d.get("context"):
        parts += ["", f"Contexte fourni : {str(d['context']).strip()}"]
    if d.get("constraints"):
        parts += ["", f"Contraintes : {json.dumps(d['constraints'], ensure_ascii=False)}"]
    if d.get("output_contract"):
        parts += ["", f"Forme de la réponse (JSON conforme à ce schéma) : {json.dumps(d['output_contract'], ensure_ascii=False)}"]
    return "\n".join(parts)


def session_id_of(door: str, account: str, conversation: str) -> str:
    if door not in DOORS:
        raise ValueError(f"unknown interface {door}")
    if not PART.match(str(account or "")):
        raise ValueError("principal id must match [A-Za-z0-9._:@-]{1,100}")
    if not PART.match(str(conversation or "")):
        raise ValueError("conversation must match [A-Za-z0-9._:@-]{1,100}")
    sid = f"{door}/{account}/{conversation}"
    if not SESSION_ID.match(sid):
        raise ValueError("invalid session id")
    return sid


def effective_door(iface: str, mode: str) -> str:
    return "command" if mode == "command" else iface


# ── what a client sees of a session (pure functions over the journal, live and after a restart alike) ──
def turn_status(reason) -> str:
    kind = reason if isinstance(reason, str) else (reason or {}).get("kind")
    return {"completed": "ok", "forked": "ok", "max-tokens": "ok", "aborted": "cancelled", "blocked": "budget_exhausted",
            "error": "error", "interrupted": "interrupted"}.get(kind, "unknown_outcome" if kind else "ok")


def reason_of(reason):
    return reason if isinstance(reason, str) else (reason or {}).get("kind")


def error_of(reason):
    if isinstance(reason, dict) and reason.get("kind") == "error" and (reason.get("error") or {}).get("code"):
        return str(reason["error"]["code"])[:60]
    return None


def _preview(v, n: int) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    s = " ".join((s or "").split())
    return s[:n] + "…" if len(s) > n else s


PROGRESS_ARGS = ("task", "model")      # the poste a nested call names (walter_run task=image, subagent model=…)


def _progress_call(base: dict, d: dict) -> dict:
    """A capability called inside a cell, for a door that shows progress (`progress=1`): its name and, when its
    arguments name one, the Router poste it runs on — never its arguments."""
    out = {**base, "type": "tool.called", "turn": d.get("turn"), "name": d.get("name"), "call_id": d.get("callId"),
           "nested": True}
    try:
        args = json.loads(d.get("arguments") or "{}")
    except ValueError:
        args = {}
    for k in PROGRESS_ARGS:
        v = args.get(k) if isinstance(args, dict) else None
        if isinstance(v, str) and re.fullmatch(r"[a-z0-9_./-]{1,40}", v):
            out["task"] = v
            break
    return out


def to_client_event(ev: dict, *, rich: bool = False, progress: bool = False) -> dict | None:
    """One journal event → one client event (or None). `rich` adds what the web interface shows (previews, notices,
    deliverables, titles); the API stream keeps the contract's vocabulary."""
    d = ev.get("data") or {}
    base = {"seq": ev.get("seq"), "at": ev.get("time")}
    t = ev.get("type")
    if t == "turn/start":
        return {**base, "type": "turn.started", "turn": d.get("turn"),
                # 2026-12-01: the request the turn answers, or for a wake-up turn the owner request its job served
                # (`origin_request_id`): a door answers that message natively (a reply), not the last one
                **({"request_id": d["request_id"]} if d.get("request_id") else {}),
                **({"origin_request_id": d["origin"]} if d.get("origin") else {}),
                **({"recorded": True, "via": d.get("via")} if d.get("trigger") == "record" else {})}
    if t == "turn/end":
        return {**base, "type": "turn.ended", "turn": d.get("turn"), "status": turn_status(d.get("reason")),
                "reason": reason_of(d.get("reason")), **({"recorded": True} if d.get("recorded") else {}),
                # under the reply on hover (owner 2026-12-10): tier used, model, effort, duration
                **({k: d[k] for k in ("level", "tier_by", "model", "effort") if d.get(k)} if rich else {}),
                **({"ms": d["ms"]} if rich and d.get("ms") else {})}
    if t == "turn/superseded":
        return {**base, "type": "turn.superseded", "turn": d.get("turn")} if rich else None
    if t == "user/message":
        src = d.get("source") or {}
        if src.get("kind") != "user":
            if rich and src.get("kind") in ("tool-jobs", "subagent-settled", "engine-restart", "gpt-web-error", "dot-error"):
                return {**base, "type": "notice", "text": (d.get("text") or "")[:600]}
            return None
        if src.get("via") == "dot-app" and (d.get("text") or "").strip() == "Summarizing your call…":
            return None                      # ChatGPT's waiting text, copied as his words before 18/12 (dot.call_text)
        return {**base, "type": "message.user", "request_id": src.get("rpcId"), "text": d.get("text") or "",
                **({"source": "steer"} if rich and src.get("steer") else {}),
                **({"route": src["route"]} if rich and src.get("route") else {}),
                **({"reply": d["reply"]} if rich and d.get("reply") else {}),     # Dot: the message it answers (16/12)
                **({"via": src["via"]} if src.get("via") else {})}
    if t == "assistant/message":
        text = d.get("text") or ""
        reasoning = (d.get("reasoning") or "") if rich else ""     # the web interface shows the model's reasoning
        if not text and not reasoning:
            return None
        return {**base, "type": "message.assistant", "turn": d.get("turn"), "step": d.get("step"), "text": text,
                **({"model": d.get("model")} if rich and d.get("model") else {}),
                **({"reasoning": reasoning} if reasoning else {}),
                **({"via": d["via"]} if d.get("via") else {}),
                **({"choices": d["choices"]} if rich and d.get("choices") else {}),   # Dot's numbered choices (16/12)
                **({"dot_id": d["dot_id"]} if rich and d.get("dot_id") else {}),
                **({"reply": d["reply"]} if rich and d.get("reply") else {}),
                **({"rich_url": d["rich"]} if rich and d.get("rich") else {})}
    if t == "tool/call":
        if d.get("nested") and not rich:
            return _progress_call(base, d) if progress else None
        return {**base, "type": "tool.called", "turn": d.get("turn"), "name": d.get("name"), "call_id": d.get("callId"),
                **({"args_preview": _preview(d.get("arguments") or "", 300), "step": d.get("step"),
                    **({"nested": True} if d.get("nested") else {})} if rich else {})}
    if t == "tool/result":
        if d.get("nested") and not rich:
            return None
        return {**base, "type": "tool.result", "turn": d.get("turn"), "ok": not d.get("isError"), "call_id": d.get("callId"),
                **({"preview": _preview(d.get("content") or "", 2000)} if rich else {})}
    if rich and t == "deliverable":
        return {**base, "type": "deliverable", "url": d.get("url"), "title": d.get("title")}
    if rich and t == "session/title":
        return {**base, "type": "session.title", "title": d.get("title")}
    return None


class TurnWatch:
    """Follows one request through the journal: the turn that received the message carrying `request_id` (its rpcId),
    its last answer, its tools, its end. Feed events in seq order; `done` once that turn has ended."""

    def __init__(self, request_id: str):
        self.request_id = request_id
        self.turn = self.current = None
        self.pending_start = False
        self.text, self.tools, self.done, self.reason, self.end_seq, self.error = "", [], False, None, None, None
        self.last = 0

    def feed(self, ev: dict) -> "TurnWatch":
        if self.done or not ev or ev.get("seq", 0) <= self.last:
            return self
        self.last = ev.get("seq", 0)
        d, t = ev.get("data") or {}, ev.get("type")
        if t == "turn/start":
            self.current = d.get("turn")
            if self.pending_start:
                self.turn, self.pending_start = d.get("turn"), False
        elif t == "turn/end" and self.current == d.get("turn"):
            if self.turn == d.get("turn"):
                self.done, self.reason, self.end_seq = True, reason_of(d.get("reason")), ev.get("seq")
                self.error = error_of(d.get("reason"))
            self.current = None
        elif t == "user/message" and self.turn is None and (d.get("source") or {}).get("rpcId") == self.request_id:
            if self.current is not None:
                self.turn = self.current
            else:
                self.pending_start = True
        elif self.turn is not None and d.get("turn") == self.turn:
            if t == "assistant/message" and d.get("text"):
                self.text = d["text"]
            elif t == "tool/call" and not d.get("nested"):
                self.tools.append(d.get("name"))
        return self

    def result(self) -> dict:
        return {"done": self.done, "turn": self.turn, "status": turn_status(self.reason) if self.done else "running",
                "reason": self.reason, **({"error": self.error} if self.error else {}), "text": self.text,
                "tools": self.tools, "seq": self.end_seq}


class Bindings:
    """`<door>/<account>/<conversation>` → engine session (the DSH door's table, same file format)."""

    def __init__(self, path: Path):
        self.path = path
        self.rows: dict[str, dict] = {}

    def load(self) -> "Bindings":
        try:
            self.rows = json.loads(self.path.read_text()).get("sessions") or {}
        except FileNotFoundError:
            self.rows = {}
        self._kernels = {r.get("kernel"): r for r in self.rows.values()}
        return self

    def get(self, sid: str) -> dict | None:
        return self.rows.get(sid)

    def by_kernel(self, kernel: str) -> dict | None:
        return self._kernels.get(kernel)

    def list(self, iface: str | None = None, account: str | None = None) -> list[dict]:
        return [r for r in self.rows.values() if (not iface or r.get("interface") == iface)
                and (not account or (r.get("principal") or {}).get("id") == account)]

    def set(self, row: dict) -> dict:
        self.rows[row["session_id"]] = row
        self._kernels[row["kernel"]] = row
        self.save()
        return row

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_name(f"{self.path.name}.tmp-{os.getpid()}")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(json.dumps({"version": 1, "sessions": self.rows}, indent=1, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)


def principal_of(row: dict) -> dict:
    """A row's principal as the instance knows it now (rows written before the identity rule are re-resolved)."""
    p = row.get("principal") or {}
    try:
        return identity.resolve(p)
    except identity.IdentityError:
        # an owner claim for an account the instance does not list: never the owner (fail towards machine)
        return {"kind": "machine", "id": str(p.get("id") or "unknown"), "claimed": p.get("kind")}


class EngineApi:
    def __init__(self, engine, settings: config.Settings):
        self.e = engine
        self.s = settings
        self.bindings = Bindings(settings.api_state / "bindings.json").load()
        self.accepted: dict[str, float] = {}
        self.listeners: set = set()          # callables(engine_session_id, event) for SSE approval notices
        engine.binder = self._bind
        engine.level_pinner = self._pin_level
        engine.approval_listeners.add(lambda sid, ev: self._emit(sid, ev))

    # ── the doors' word on a session ──
    def _bind(self, agent) -> None:
        row = self.bindings.by_kernel(agent.sid)
        if row is None:
            return
        p = principal_of(row)
        parent = row.get("parent") or {}
        agent.meta.update({
            "door": row.get("door") or "web", "principal": p, "unattended": bool(row.get("unattended")),
            "parent_run_id": parent.get("run_id"), "model": row.get("model"), "level": row.get("level"),
            "interface": row.get("door"), "engine_session": row["session_id"],
            "delegation_depth": (int(parent.get("depth") or 0) + 1) if row.get("unattended") and parent else 0})

    def _pin_level(self, agent, level: str | None) -> None:
        """A tier the owner asked for in his own words (the decision read it, 2026-12-10): kept on the binding like
        the one session.open or the Portal's « Décisions » zone sets, so it holds for the next turns and restarts."""
        row = self.bindings.by_kernel(agent.sid)
        if row is None:
            agent.meta["level"] = level
            return
        row = self._set({**row, "level": level} if level else {k: v for k, v in row.items() if k != "level"})
        self.journal("session.level", {"session_id": row["session_id"], "level": level, "by": "decision"})

    def _set(self, row: dict) -> dict:
        row = self.bindings.set(row)
        a = self.e.agents.get(row["kernel"])
        if a is not None:
            self._bind(a)
        return row

    def journal(self, kind: str, row: dict) -> None:
        try:
            self.s.api_state.mkdir(parents=True, exist_ok=True, mode=0o700)
            p = self.s.api_state / f"api-{time.strftime('%Y-%m-%d', time.gmtime())}.jsonl"
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a") as fh:
                fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kind": kind,
                                     "runtime": config.RUNTIME, **row}, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def row(self, sid) -> dict:
        if not SESSION_ID.match(str(sid or "")):
            raise ApiError(400, "invalid_session_id")
        r = self.bindings.get(sid)
        if not r:
            raise ApiError(404, "unknown_session", "session.open first")
        return r

    def agent(self, row: dict):
        a = self.e.load(row["kernel"])
        if a is None:
            raise ApiError(404, "unknown_walter_session", f"the engine has no session {row['kernel']}")
        return a

    def view(self, row: dict, *, title: bool = False) -> dict:
        a = self.e.agents.get(row["kernel"])
        key = a.key if a is not None else self._key_of(row["kernel"])
        out = {"session_id": row["session_id"], "interface": row.get("interface"), "door": row.get("door"),
               "mode": row.get("mode"), "principal": row.get("principal"), "walter_session": key,
               "created_at": row.get("created_at"), **({"level": row["level"]} if row.get("level") else {}),
               **({"pinned": True} if row.get("pinned") else {})}
        if title:
            a = a or self.e.load(row["kernel"])
            out["title"] = (a.session.title() if a else None) or ""
            out["busy"] = bool(a and a.busy)
        return out

    def _key_of(self, kernel: str) -> str:
        try:
            with open(self.e.store.path(kernel), encoding="utf-8") as fh:
                return json.loads(fh.readline()).get("walter_key") or config.KEY_PREFIX + kernel
        except (OSError, ValueError):
            return config.KEY_PREFIX + kernel

    # ── ops ──
    async def op(self, body: dict, *, web: bool = False) -> dict:
        if not isinstance(body, dict) or body.get("version") != 1:
            raise ApiError(400, "version", "version must be 1")
        op = body.get("op")
        if op == "health":
            return self.health()
        if op == "session.open":
            return await self.open(body)
        if op == "session.list":
            rows = self.bindings.list(body.get("interface"), body.get("account"))
            if web:   # a conversation « supprimée » from the Portal is archived, never erased (owner 2026-12-01)
                rows = [r for r in rows if not r.get("archived")]
            views = [self.view(r, title=web) for r in rows]
            if web:
                views.sort(key=lambda v: v.get("created_at") or "", reverse=True)
                views.sort(key=lambda v: not v.get("pinned"))          # pinned first, each group newest first
            return {"sessions": views}
        if op == "turn.submit":
            return await self.submit(body, "queue", keyed=True)
        if op == "turn.queue":
            return await self.submit(body, "queue")
        if op == "turn.steer":
            return await self.submit(body, "steer")
        if op == "turn.result":
            return await self.result(body)
        if op == "turn.regenerate":
            return await self.regenerate(body)
        if op == "turn.record":
            return self.record(body)
        if op == "turn.cancel":
            return self.cancel(body)
        if op == "approval.list":
            return {"approvals": [p["view"] for p in self.e.approvals.values()
                                  if not body.get("session_id") or p["view"]["session_id"] == body["session_id"]]}
        if op == "approval.answer":
            if str(body.get("request_id") or "").startswith("dot:"):
                return await self.dot_answer(body)
            return self.answer(body)
        if op == "dot.session":
            return self.dot_session(body)
        if op == "dot.status":                 # the Dot tab's badge (owner 2026-12-16)
            return {**self.dot_session(body), **self.e.dot.status()}
        if op == "dot.seen":
            self.e.dot.seen_now()
            return {"ok": True}
        if op == "dot.older":
            return await self.dot_older(body)
        if op == "dot.rebuild":                # a new, complete Dot tab (owner 2026-12-16); the old copy keeps its place
            return await self.dot_rebuild(body)
        if op == "dot.choices":                # choices of recent Dot messages copied before 16/12 (read from the room)
            out = await self.e.dot.recent_choices()
            if not out.get("ok"):
                raise ApiError(502, "dot_unreachable", str(out.get("error") or "")[:200])
            return {"choices": out["choices"]}
        if op == "delegate":
            return await self.delegate(body)
        if op == "session.history":
            return self.history(body)
        if op == "session.rename":
            return self.rename(body)
        if op == "session.pin":
            return self.pin(body)
        if op == "session.delete":
            return self.archive(body)
        if op == "session.fork":
            return self.fork(body)
        if op == "session.context":
            return self.context(body)
        if op == "session.tasks":
            return self.tasks(body)
        if op == "session.decisions":
            return self.decisions(body)
        if op == "session.level":
            return self.level(body)
        if op == "gpt.entity":
            return await self.entity(body)
        raise ApiError(400, "unknown_op")

    def health(self) -> dict:
        return {"ok": True, "version": 1, "sessions": len(self.bindings.rows), "pending_approvals": len(self.e.approvals),
                "engine": "walter", "mcp_tools": len(self.e.mcp.tools),
                "resumes_interrupted": bool(self.e.s.resume_interrupted)}   # a door says « je reprends », not « redis-moi »

    async def open(self, body: dict) -> dict:
        iface, conversation, principal = body.get("interface"), body.get("conversation"), body.get("principal")
        mode, permissions, cont, level = body.get("mode") or "interactive", body.get("permissions"), \
            body.get("continue_session"), body.get("level")
        if iface not in DOORS:
            raise ApiError(400, "invalid_interface")
        if not isinstance(principal, dict) or principal.get("kind") not in identity.KINDS:
            raise ApiError(400, "invalid_principal")
        if mode not in ("interactive", "command"):
            raise ApiError(400, "invalid_mode")
        try:
            resolved = identity.resolve(principal)
        except identity.IdentityError as e:
            raise ApiError(403 if e.code == "unknown_owner_account" else 400, e.code, str(e)) from None
        try:
            sid = session_id_of(iface, principal.get("id"), conversation)
        except ValueError as e:
            raise ApiError(400, "invalid_session_id", str(e)) from None
        door = effective_door(iface, mode)
        if permissions and permissions != PRESET_OF[door] and permissions != "command":
            raise ApiError(403, "permissions_wider_than_door", f"door {door} allows at most {PRESET_OF[door]}")
        final_door = "command" if permissions == "command" else door
        if level is not None and level not in LEVELS:
            raise ApiError(400, "invalid_level", "level L1|L2|L3")
        if level is not None and resolved["kind"] not in ("owner", "test"):
            raise ApiError(403, "owner_only")
        known = self.bindings.get(sid)
        if known:
            if known.get("door") != final_door:
                raise ApiError(409, "door_mismatch", f"session {sid} runs as {known.get('door')}")
            if known.get("principal") != resolved:
                known = self._set({**known, "principal": resolved})
            if level and known.get("level") != level:
                known = self._set({**known, "level": level})
            return {**self.view(known), "resumed": True}
        if cont:
            kernel = str(cont)
            for p in KEY_PREFIXES:
                kernel = kernel.removeprefix(p)
            target = self.e.load(kernel) if self.e.store.exists(kernel) else None
            if resolved["kind"] != "owner" and not (resolved["kind"] == "test" and target is not None and
                                                    (target.principal or {}).get("kind") == "test"):
                raise ApiError(403, "owner_only")
            if self.bindings.by_kernel(kernel):
                raise ApiError(409, "already_bound")
            if target is None:
                raise ApiError(404, "unknown_walter_session")
        else:
            kernel = self.e.create(cwd=str(self.s.workspace), door=final_door, principal=resolved,
                                   extra={"interface": iface, "engine_session": sid}).sid
        row = self._set({"session_id": sid, "kernel": kernel, "interface": iface, "door": final_door, "mode": mode,
                         "principal": resolved, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
                         **({"level": level} if level else {})})
        self.journal("session.open", {"session_id": sid, "door": final_door, "continued": bool(cont),
                                      "principal_kind": resolved["kind"], **({"level": level} if level else {})})
        return {**self.view(row), "resumed": False}

    async def submit(self, body: dict, mode: str, keyed: bool = False) -> dict:
        row = self.row(body.get("session_id"))
        msg = body.get("message")
        text = msg.get("text") if isinstance(msg, dict) and isinstance(msg.get("text"), str) else ""
        if not text.strip():
            raise ApiError(400, "empty_message")
        if (body.get("channel") or "owner") not in ("owner", "machine", "test"):
            raise ApiError(400, "invalid_channel")
        key = body.get("idempotency_key")
        if keyed and not key:
            raise ApiError(400, "idempotency_key_required", "turn.submit needs the message id of its door (never run twice)")
        request_id = str(key) if key else str(uuid.uuid4())
        if not 8 <= len(request_id) <= 200:
            raise ApiError(400, "invalid_idempotency_key")
        via = body.get("via")
        if via is not None and via not in VIAS:
            raise ApiError(400, "invalid_via", "via: " + "|".join(VIAS))
        route = body.get("route")              # GPT web (owner 2026-11-29): his words relayed verbatim to ChatGPT
        if route is not None:
            if route not in ROUTES:
                raise ApiError(400, "invalid_route", "route: " + "|".join(ROUTES))
            if (row.get("principal") or {}).get("kind") not in ("owner", "test"):
                raise ApiError(403, "owner_only")
            if route in RELAYS:
                mode = "queue"                 # a relayed message never steers a running turn
        ref = reply_ref(msg)                   # validated before the key is marked as accepted
        a = self.agent(row)
        now = time.time()
        for k in [k for k, t in self.accepted.items() if now - t > 3600]:
            del self.accepted[k]
        seen = f"{row['kernel']} {request_id}"
        replay = bool(key) and seen in self.accepted
        if not replay:
            if key:
                self.accepted[seen] = now
            # a request a door relays for the owner (the voice model asking Walter during a call): his own words
            # are the recorded lines (turn.record), this text is the relay's wording — marked so, never his quote
            src = {"kind": "user", **({"via": via, "relay": True} if via else {}), **({"route": route} if route else {}),
                   **({"reply_to": ref} if ref else {})}
            r = self.e.submit(a, text, request_id=request_id, mode=mode, source=src)
            replay = bool(r.get("replayed"))
        out = {"accepted": True, "session_id": row["session_id"], "request_id": request_id, "walter_session": a.key,
               "mode": mode, **({"replayed": True} if replay else {})}
        wait = body.get("wait_ms")
        if not wait:
            return out
        return {**out, "result": await self.watch(a, request_id, min(int(wait or 0), MAX_WAIT_MS))}

    async def regenerate(self, body: dict) -> dict:
        """« Régénérer » under the last reply (owner 2026-12-10): the last turn is marked superseded (it leaves the
        model's history and the thread; the journal keeps it) and his words of that turn are asked again as a new
        turn. Only the last turn, only when idle, only a turn of his own words answered by Walter (a GPT web reply
        lives in ChatGPT's own conversation: re-asking there would duplicate it)."""
        row = self.row(body.get("session_id"))
        if (row.get("principal") or {}).get("kind") not in ("owner", "test"):
            raise ApiError(403, "owner_only")
        a = self.agent(row)
        if a.session.open_turn():               # the task may linger a moment after turn/end (its wrap-up): only an
            raise ApiError(409, "busy", "attendez la fin de la réponse en cours")   # open turn refuses
        events = list(a.session.events)
        end = next((e for e in reversed(events) if e["type"] == "turn/end"), None)
        if end is None or any(e["type"] == "turn/superseded" and e["seq"] > end["seq"] for e in events):
            raise ApiError(409, "nothing_to_regenerate", "aucune réponse à régénérer")
        turn = end["data"].get("turn")
        if body.get("turn") is not None and body["turn"] != turn:
            raise ApiError(409, "not_last", "seule la dernière réponse peut être régénérée")
        if end["data"].get("recorded"):
            raise ApiError(409, "recorded", "un échange enregistré (appel) ne se régénère pas")
        words = [e["data"] for e in events if e["type"] == "user/message" and e["data"].get("turn") == turn
                 and (e["data"].get("source") or {}).get("kind") == "user" and (e["data"].get("text") or "").strip()]
        if not words:
            raise ApiError(409, "nothing_to_regenerate", "cette réponse ne suit pas un message de Monsieur")
        routes = {(w.get("source") or {}).get("route") for w in words}
        if routes & set(RELAYS):
            raise ApiError(409, "gpt_web", "une réponse GPT web se régénère dans ChatGPT")
        a.session.append("turn/superseded", {"turn": turn, "by": "owner"}, sync=True)
        request_id = str(body.get("idempotency_key") or uuid.uuid4())
        picked = next(iter(routes)) if len(routes) == 1 and None not in routes else None   # asked again on his pick
        src = {"kind": "user", "regenerated": turn, **({"route": picked} if picked else {})}
        self.e.submit(a, "\n\n".join(w["text"] for w in words), request_id=request_id, mode="queue", source=src)
        self.journal("turn.regenerate", {"session_id": row["session_id"], "turn": turn})
        return {"accepted": True, "session_id": row["session_id"], "request_id": request_id, "superseded": turn}

    def record(self, body: dict) -> dict:
        """Exchanges already spoken through the door (a call): journaled in the session as a recorded turn, no model
        called (engine.record). Owner conversations only; idempotent by `idempotency_key`."""
        row = self.row(body.get("session_id"))
        if (row.get("principal") or {}).get("kind") not in ("owner", "test"):
            raise ApiError(403, "owner_only")
        via = body.get("via")
        if via not in VIAS:
            raise ApiError(400, "invalid_via", "via: " + "|".join(VIAS))
        key = str(body.get("idempotency_key") or "")
        if not 8 <= len(key) <= 200:
            raise ApiError(400, "idempotency_key_required")
        raw = body.get("lines")
        if not isinstance(raw, list) or not 1 <= len(raw) <= RECORD_MAX_LINES:
            raise ApiError(400, "invalid_lines", f"lines: 1..{RECORD_MAX_LINES} {{role: user|assistant, text}}")
        lines, total = [], 0
        for ln in raw:
            if not isinstance(ln, dict) or ln.get("role") not in ("user", "assistant") or not isinstance(ln.get("text"), str):
                raise ApiError(400, "invalid_lines", "each line {role: user|assistant, text}")
            text = ln["text"].strip()
            if text:
                total += len(text)
                lines.append({"role": ln["role"], "text": text,
                              **({"at": int(ln["at"])} if isinstance(ln.get("at"), int) else {})})
        if not lines:
            raise ApiError(400, "empty_message")
        if total > RECORD_MAX_CHARS:
            raise ApiError(413, "record_too_long", f"at most {RECORD_MAX_CHARS} characters per record")
        model = body.get("model")
        if model is not None and not MODEL_ID.match(str(model)):
            raise ApiError(400, "invalid_model")
        a = self.agent(row)
        r = self.e.record(a, lines, key=key, via=via, model=model)
        self.journal("turn.record", {"session_id": row["session_id"], "via": via, "lines": len(lines),
                                     **({"replayed": True} if r.get("replayed") else {})})
        return {"accepted": True, "session_id": row["session_id"], "request_id": key, "lines": len(lines),
                **({"replayed": True} if r.get("replayed") else {}), **({"deferred": True} if r.get("deferred") else {})}

    async def result(self, body: dict) -> dict:
        row = self.row(body.get("session_id"))
        rid = body.get("request_id")
        if not rid:
            raise ApiError(400, "request_id_required")
        a = self.agent(row)
        return {"session_id": row["session_id"], "request_id": rid,
                "result": await self.watch(a, str(rid), min(int(body.get("wait_ms") or 0), MAX_WAIT_MS))}

    async def watch(self, a, request_id: str, wait_ms: int) -> dict:
        tw = TurnWatch(request_id)
        q: asyncio.Queue = asyncio.Queue()
        a.session.listeners.add(q.put_nowait)
        try:
            for ev in list(a.session.events):
                tw.feed(ev)
                if tw.done:
                    break
            deadline = time.monotonic() + wait_ms / 1000
            while not tw.done and wait_ms:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                try:
                    tw.feed(await asyncio.wait_for(q.get(), left))
                except asyncio.TimeoutError:
                    break
        finally:
            a.session.listeners.discard(q.put_nowait)
        return tw.result()

    def cancel(self, body: dict) -> dict:
        row = self.row(body.get("session_id"))
        if not body.get("reason"):
            raise ApiError(400, "reason_required")
        a = self.e.agents.get(row["kernel"])
        if a is None or not self.e.interrupt(a, str(body["reason"])[:200]):
            raise ApiError(409, "not_running", "the session has no turn running")
        self.journal("turn.cancel", {"session_id": row["session_id"]})
        return {"accepted": True, "session_id": row["session_id"]}

    def answer(self, body: dict) -> dict:
        rid, decision, principal = body.get("request_id"), body.get("decision"), body.get("principal")
        p = self.e.approvals.get(rid)
        if not p:
            raise ApiError(404, "unknown_request", "already answered, withdrawn or expired")
        if decision not in ("allow_once", "deny"):
            raise ApiError(400, "invalid_decision")
        try:
            who = identity.resolve(principal)
        except identity.IdentityError:
            raise ApiError(403, "not_the_owner") from None
        if not identity.acts_as_owner(who, p["principal"]) or who.get("id") != (p["principal"] or {}).get("id"):
            raise ApiError(403, "not_the_owner")
        self.e.answer(rid, decision)
        return {"accepted": True, "request_id": rid, "outcome": decision}

    def _parent_agent(self, key):
        """The conversation a delegation comes from (its Walter key, walter/vm/<id>), or None."""
        key = str(key or "")
        if not key.startswith(config.KEY_PREFIX):
            return None
        return self.e.load(key[len(config.KEY_PREFIX):])

    async def delegate(self, body: dict) -> dict:
        d, caller = body.get("delegation"), body.get("caller") or "mcp"
        if not isinstance(d, dict) or d.get("version") != 1 or not isinstance(d.get("goal"), str) or not d["goal"].strip():
            raise ApiError(400, "invalid_delegation", "delegation.v1 with a goal")
        key = str(d.get("idempotency_key") or "")
        if not 8 <= len(key) <= 200:
            raise ApiError(400, "idempotency_key_required")
        model = None
        if d.get("model") is not None:
            m = d["model"]
            mid = m if isinstance(m, str) else (m or {}).get("id")
            prov = (m or {}).get("provider") if isinstance(m, dict) else None
            if not MODEL_ID.match(str(mid or "")) or (prov is not None and not MODEL_ID.match(str(prov))):
                raise ApiError(400, "invalid_model", "model {id, provider?}")
            model = {"id": mid, **({"provider": prov} if prov else {})}
            v = await self.e.doors.validate_model(model)
            if not v.get("ok"):
                raise ApiError(422, "model_unavailable", v.get("error") or "refused by Walter Router")
        parent = d.get("parent") or {}
        try:
            depth = int(parent.get("depth", 0) or 0)
        except (TypeError, ValueError):
            raise ApiError(400, "invalid_depth") from None
        if depth < 0:
            raise ApiError(400, "invalid_depth")
        if depth >= self.s.max_depth:
            raise ApiError(403, "max_depth", f"delegation depth {depth} reaches the limit {self.s.max_depth}")
        if not PART.match(str(caller)):
            raise ApiError(400, "invalid_principal")
        level = d.get("level")
        if level is not None and level not in ("L1", "L2", "L3"):
            raise ApiError(400, "invalid_level", "level L1, L2 or L3")
        machine = {"kind": "machine", "id": caller}
        # choosing the level is the owner's (session.open); a delegation may pin it for a machine caller the policy
        # declares (`machine_interfaces`: the module guardians, 2026-11-20), or when it is launched from one of his
        # conversations (2026-12-10: a review asked in L3 from his Portal conversation ran on L1 — the level was
        # dropped). Without a level, the job takes the level pinned on the conversation it comes from.
        up = self._parent_agent(parent.get("session_id"))
        root = up.root() if up else None
        pinned = (root.meta.get("level") if root else None) or None
        from_owner = bool(root) and (root.principal or {}).get("kind") in ("owner", "test")
        if level is None and pinned in ("L1", "L2", "L3"):
            level = pinned
        elif level and not (from_owner or level == pinned
                            or self.e.policy.machine_interface(self.e.policy._load(), "mcp", machine)):
            raise ApiError(403, "owner_only", "level is pinned only for a declared machine caller or from the owner's conversation")
        conversation = "task-" + hashlib.sha256(key.encode()).hexdigest()[:24]
        opened = await self.open({"interface": "mcp", "conversation": conversation, "principal": machine,
                                  "mode": "interactive"})
        row = self.bindings.get(opened["session_id"])
        if level and row.get("level") != level:
            row = self._set({**row, "level": level})
        if not row.get("unattended"):
            row = self._set({**row, "unattended": True,
                             "parent": {"run_id": parent.get("run_id"), "session_id": parent.get("session_id"),
                                        "task_id": parent.get("task_id"), "depth": depth},
                             "goal_sha": hashlib.sha256(d["goal"].encode()).hexdigest()[:16], **({"model": model} if model else {})})
        a = self.agent(row)
        if not opened["resumed"] and not model and d.get("task") and d["task"] != "auto":
            # any poste the gateway serves (22/12/2026: a fixed list of four refused medical, legal, frontend… in silence)
            if d["task"] in self.s.models or d["task"] in (await self.e.llm.postes() or ()):
                self.e.set_model(a, d["task"])
        budget_ms = max(60, min(int(d.get("budget_seconds") or 900), 3600)) * 1000
        # told to conclude (tools removed) early enough to write the answer before the cancel below (2026-11-20)
        a.conclude_ms = max(budget_ms * 0.5, budget_ms - max(90_000, budget_ms * 0.2))
        r = await self.submit({"session_id": opened["session_id"], "message": {"text": mission(d)}, "channel": "machine",
                               "idempotency_key": key, "wait_ms": budget_ms}, "queue", keyed=True)
        res = r["result"]
        if not res["done"]:
            self.e.interrupt(a, "budget_seconds")
            res = {**res, "status": "cancelled", "reason": "budget_seconds"}
        self.journal("delegate", {"session_id": opened["session_id"], "caller": caller, "depth": depth,
                                  "status": res["status"], "tools": len(res["tools"])})
        return {"ok": res["status"] == "ok" and bool(res["text"]), "output": res["text"], "status": res["status"],
                "reason": res["reason"], **({"error": res["error"]} if res.get("error") else {}), "tools": res["tools"],
                "session_id": opened["session_id"], "walter_session": opened["walter_session"], "request_id": key,
                "resumed": opened["resumed"], **({"model": model} if model else {})}

    # ── web additions ──
    def history(self, body: dict) -> dict:
        row = self.row(body.get("session_id"))
        a = self.agent(row)
        self.e.dot.watch(a)                    # the Dot conversation opened: its room is followed again (dot.py)
        limit = max(1, min(int(body.get("limit") or 200), 1000))
        before = body.get("before_seq")
        gone = journal.superseded(a.session.events)    # regenerated turns leave the thread (owner 2026-12-10)
        raw = [e for e in a.session.events if (before is None or e["seq"] < int(before))
               and not (gone and any(lo <= e["seq"] <= hi for lo, hi in gone))]
        out, first = [], None
        for e in reversed(raw):
            ce = to_client_event(e, rich=True)
            if ce is None:
                continue
            out.append(ce)
            first = e["seq"]
            if len(out) >= limit:
                break
        out.reverse()
        if len(out) < limit:
            first = 0
        return {"events": out, "first_seq": first or 0, "last_seq": a.session.seq, "busy": a.busy,
                "title": a.session.title() or ""}

    def dot_session(self, body: dict) -> dict:
        """Dot (owner 2026-12-14): the Portal conversation that mirrors his Dot room, if there is one yet."""
        sid = self.e.dot.session_id()
        row = next((r for r in self.bindings.rows.values() if r.get("kernel") == sid), None) if sid else None
        if row is None or row.get("archived") or row.get("interface") != body.get("interface", row.get("interface")):
            return {"session_id": None}
        return {"session_id": row["session_id"]}

    async def dot_rebuild(self, body: dict) -> dict:
        principal = {"kind": "owner", "id": "owner"}
        old = self.dot_session({})
        opened = await self.open({"interface": "web", "principal": principal,
                                  "conversation": "dot-" + time.strftime("%Y%m%d-%H%M%S", time.gmtime())})
        row = self.row(opened["session_id"])
        a = self.agent(row)
        self.e.dot.rebind(a)
        a.session.append("session/title", {"title": "Dot", "by": "owner"})
        if old.get("session_id"):
            with contextlib.suppress(ApiError):
                self.rename({"session_id": old["session_id"], "title": str(body.get("old_title") or "Dot — ancienne copie")})
        return {"session_id": opened["session_id"], "previous": old.get("session_id")}

    async def dot_older(self, body: dict) -> dict:
        """The room before the Dot conversation, one page at a time (owner 2026-12-16, « tout l'historique »)."""
        row = self.row(body.get("session_id"))
        a = self.agent(row)
        if a.sid != self.e.dot.session_id():
            raise ApiError(400, "not_the_dot_conversation")
        cursor = body.get("cursor")
        out = await self.e.dot.older(a, cursor[:300] if isinstance(cursor, str) and cursor else None)
        if not out.get("ok"):
            raise ApiError(502, "dot_unreachable", str(out.get("error") or "")[:200])
        return {"events": out["events"], "cursor": out["cursor"]}

    async def dot_answer(self, body: dict) -> dict:
        """One of Dot's approvals, answered from the Portal's card: done in the Dot page itself (dot.py)."""
        rid, decision, principal = body.get("request_id"), body.get("decision"), body.get("principal")
        p = self.e.approvals.get(rid)
        if not p:
            raise ApiError(404, "unknown_request", "already answered, withdrawn or expired")
        if decision not in ("allow_once", "allow_session", "always_allow", "deny"):
            raise ApiError(400, "invalid_decision")
        try:
            who = identity.resolve(principal)
        except identity.IdentityError:
            raise ApiError(403, "not_the_owner") from None
        if not identity.acts_as_owner(who, p["principal"]) or who.get("id") != (p["principal"] or {}).get("id"):
            raise ApiError(403, "not_the_owner")
        out = await self.e.dot.answer(rid, decision)
        if not out.get("accepted"):
            raise ApiError(502, "dot_unreachable", str(out.get("error") or "")[:200])
        return out

    async def entity(self, body: dict) -> dict:
        """GPT web: ChatGPT's side panel for an underlined element of this conversation's replies (2026-11-30)."""
        row = self.row(body.get("session_id"))
        name = " ".join(str(body.get("name") or "").split())
        if not name or len(name) > 300:
            raise ApiError(400, "invalid_name")
        opt = lambda k: (str(body[k])[:80] if isinstance(body.get(k), str) and body[k] else None)  # noqa: E731
        extra = body.get("extra") if isinstance(body.get("extra"), dict) else None
        a = self.agent(row)
        return await self.e.web_entity(a, name, opt("category"), opt("message_id"),
                                       {str(k)[:40]: str(v)[:200] for k, v in list(extra.items())[:4]} if extra else None)

    def rename(self, body: dict) -> dict:
        row = self.row(body.get("session_id"))
        title = " ".join(str(body.get("title") or "").split())[:120]
        if not title:
            raise ApiError(400, "invalid_title")
        a = self.agent(row)
        a.session.append("session/title", {"title": title, "by": "owner"})
        return {"ok": True, "session_id": row["session_id"], "title": title}

    # ── Portal session menu (owner 2026-12-01): pin, delete (= archive), fork ──
    def pin(self, body: dict) -> dict:
        row = self.row(body.get("session_id"))
        on = bool(body.get("pinned"))
        row = self._set({**row, "pinned": True} if on else {k: v for k, v in row.items() if k != "pinned"})
        return {"ok": True, "session_id": row["session_id"], "pinned": on}

    def archive(self, body: dict) -> dict:
        """« Supprimer » in the Portal: the conversation leaves the list; its journal and binding are kept (quarantine,
        not deletion — undo = remove `archived` from the row in bindings.json)."""
        row = self.row(body.get("session_id"))
        row = self._set({**row, "archived": True, "archived_at": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())})
        self.journal("session.archive", {"session_id": row["session_id"], "kernel": row["kernel"]})
        return {"ok": True, "session_id": row["session_id"], "archived": True}

    def fork(self, body: dict) -> dict:
        """A new conversation that starts from this one's history (finished turns only). The copied events sit under
        `seq_base`, so Memory and walter_logs do not ingest them twice; only what follows the fork is new."""
        row = self.row(body.get("session_id"))
        src = self.agent(row)
        if src.session.open_turn() and body.get("until_turn") is None:   # from an earlier reply: allowed meanwhile
            raise ApiError(409, "busy", "attendez la fin de la réponse en cours pour bifurquer")
        with src.session.lock:
            events = json.loads(json.dumps(src.session.events, ensure_ascii=False))
            last = src.session.seq
        open_ = src.session.open_turn()
        if open_:                                 # a turn cut by a crash: the fork starts before it
            events = [e for e in events if e["seq"] < open_["seq"]]
        until = body.get("until_turn")
        if until is not None:                     # Fork under a reply (owner 2026-12-10): up to that reply's turn
            end = next((e["seq"] for e in events if e["type"] == "turn/end" and e["data"].get("turn") == until), None)
            if end is None:
                raise ApiError(404, "unknown_turn", f"no finished turn {until} in this conversation")
            events = [e for e in events if e["seq"] <= end]
        account = row["session_id"].split("/")[1]
        sid = session_id_of(row["interface"], account, f"f-{time.strftime('%Y%m%d', time.gmtime())}-{secrets.token_hex(4)}")
        kernel = journal.new_id()
        principal = principal_of(row)
        h = src.session.header
        self.e.store.create(cwd=h.get("cwd") or str(self.s.workspace), door=row.get("door"), origin=principal.get("kind", "owner"),
                            sid=kernel, events=events, seq_base=last,
                            extra={"walter_key": config.KEY_PREFIX + kernel, "principal": principal,
                                   "interface": row["interface"], "engine_session": sid, "forked_from": row["kernel"]})
        new = self._set({"session_id": sid, "kernel": kernel, "interface": row["interface"], "door": row.get("door"),
                         "mode": row.get("mode") or "interactive", "principal": principal,
                         "created_at": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
                         "forked_from": row["session_id"], **({"level": row["level"]} if row.get("level") else {})})
        a = self.agent(new)
        title = " ".join(str(body.get("title") or "").split())[:120] or f"{src.session.title() or 'Conversation'} (copie)"
        a.session.append("session/title", {"title": title, "by": "owner"})
        self.journal("session.fork", {"session_id": sid, "from": row["session_id"], "events": len(events)})
        return {**self.view(new, title=True), "forked_from": row["session_id"]}

    # ── Portal side panel (owner 2026-12-01): « Contexte » and « Sous-tâches », read-only ──
    def context(self, body: dict) -> dict:
        """What the next model call of this conversation would carry, as Claude Code's /context shows it: an estimate
        per part (the engine's own char→token ratio, calibrated on the provider's usage) and the last measured call."""
        from .engine import OUTPUT_RESERVE
        row = self.row(body.get("session_id"))
        a = self.agent(row)
        tok = self.e._tokens

        def size(m: dict) -> int:
            c = m.get("content")
            if isinstance(c, list):      # images count as a flat 1 500 tokens, never their base64 text
                n = sum(tok(p.get("text") or "") for p in c if isinstance(p, dict) and p.get("type") == "text")
                n += 1500 * sum(1 for p in c if isinstance(p, dict) and p.get("type") == "image_url")
            else:
                n = tok(c or "")
            return n + (tok(json.dumps(m["tool_calls"], ensure_ascii=False)) if m.get("tool_calls") else 0) + 4

        msgs = self.e._messages(a)
        parts = {"system": 0, "tools": 0, "user": 0, "assistant": 0, "tool": 0}
        for m in msgs:
            parts[m["role"] if m.get("role") in parts else "user"] += size(m)
        try:
            parts["tools"] = tok(json.dumps(self.e._tool_schemas(a), ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass
        sys_parts = [{"name": k, "tokens": tok(t)} for k, t in (getattr(a, "_sys_parts", None) or []) if t]
        win = a.session.last_window()
        last = None
        for e in reversed(a.session.events):
            u = e["type"] == "assistant/message" and (e["data"].get("usage") or {})
            if u and u.get("prompt_tokens"):
                d = u.get("prompt_tokens_details") or {}
                last = {"prompt_tokens": u["prompt_tokens"], "completion_tokens": u.get("completion_tokens") or 0,
                        "cached_tokens": d.get("cached_tokens") or 0, "model": e["data"].get("model"),
                        "at": e.get("time")}
                break
        # exchanges answered outside Walter (GPT web, owner 2026-12-01): recorded here so a Walter model keeps them,
        # but their own context is held by that service and is not measurable from the engine
        ext = {"messages": 0, "tokens": 0, "via": None, "model": None}
        for e in a.session.events:
            d = e["data"]
            via = d.get("via") if e["type"] == "assistant/message" else ((d.get("source") or {}).get("via") if e["type"] == "user/message" else None)
            if via and via != "walter":
                ext["messages"] += 1
                ext["tokens"] += tok(d.get("text") or "")
                ext["via"] = via
                if e["type"] == "assistant/message" and d.get("model"):
                    ext["model"] = d["model"]
        window = int(self.e.s.context_window)
        return {"session_id": row["session_id"], "window": window, "reserve": OUTPUT_RESERVE,
                **({"external": ext} if ext["messages"] else {}),
                "compact_at": int(0.85 * max(0, window - OUTPUT_RESERVE)), "estimate": sum(parts.values()),
                "parts": parts, "system_parts": sys_parts, "messages": len(msgs) - 1, "last": last,
                "compacted": bool(win), "busy": a.busy, "model": a.model or self.e.s.model}

    def level(self, body: dict) -> dict:
        """The Portal's « Décisions » zone: pin a tier on this conversation (L1/L2/L3) or give it back to the decision
        (null). Owner only, like session.open's level."""
        row = self.row(body.get("session_id"))
        lv = body.get("level") or None
        if lv not in (None, *LEVELS):
            raise ApiError(400, "invalid_level", "level L1|L2|L3 or null")
        if (row.get("principal") or {}).get("kind") not in ("owner", "test"):
            raise ApiError(403, "owner_only")
        row = self._set({**row, "level": lv} if lv else {k: v for k, v in row.items() if k != "level"})
        self.journal("session.level", {"session_id": row["session_id"], "level": lv, "by": "owner"})
        return {"ok": True, "session_id": row["session_id"], "level": lv}

    def decisions(self, body: dict) -> dict:
        """What was decided for each turn of this conversation (2026-12-10, owner: « sur la droite je veux voir quelles
        sont les Décisions, quel modèle tourne ») — from its journal: the intake's plan (act, context level, tier and
        how it was set, effort, decision model), the model calls grouped by route / Router poste / effort, the budget
        checkpoint if one was given, duration and status. Newest turn first."""
        row = self.row(body.get("session_id"))
        a = self.agent(row)
        with a.session.lock:
            events = list(a.session.events)
        turns: dict = {}
        cur = None
        for e in events:
            d, t = e["data"], e["type"]
            if t == "turn/start":
                cur = d.get("turn")
                turns[cur] = {"turn": cur, "started": (e.get("time") or 0) / 1000, "calls": {}}
                continue
            x = turns.get(cur)
            if x is None:
                continue
            if t == "user/message":
                src = d.get("source") or {}
                kind = src.get("kind")
                text = " ".join(str(d.get("text") or "").split())
                if kind == "user":
                    x.setdefault("message", text[:200])
                elif kind == "walter-intake":
                    x["decision"] = {k: v for k, v in src.items() if k not in ("kind", "thread")}
                elif kind == "walter-budget":
                    x["checkpoint"] = text[:400]
                elif kind and "message" not in x:
                    x.setdefault("trigger", kind)
                    x.setdefault("notice", text[:200])
            elif t == "assistant/message":
                key = f"{d.get('route') or d.get('model') or '?'}|{d.get('poste') or ''}|{d.get('reasoning_effort') or ''}"
                u = d.get("usage") or {}
                c = x["calls"].setdefault(key, {"route": d.get("route") or d.get("model"), "poste": d.get("poste"),
                                                "effort": d.get("reasoning_effort"), "calls": 0, "ms": 0,
                                                "tokens_in": 0, "tokens_out": 0, "reasoning_tokens": 0})
                c["calls"] += 1
                c["ms"] += int(d.get("ms") or 0)
                c["tokens_in"] += int(u.get("prompt_tokens") or 0)
                c["tokens_out"] += int(u.get("completion_tokens") or 0)
                c["reasoning_tokens"] += int((u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
            elif t == "model/raised":          # the tier rose while working (Router lot 4)
                x.setdefault("raises", []).append({k: d.get(k) for k in ("step", "from", "to", "why", "reason") if d.get(k)})
            elif t == "turn/end":
                x["ended"] = (e.get("time") or 0) / 1000
                x["status"] = turn_status(d.get("reason"))
        out = []
        for x in sorted(turns.values(), key=lambda v: v["started"], reverse=True)[:int(body.get("limit") or 30)]:
            x["calls"] = sorted(x["calls"].values(), key=lambda c: -c["calls"])
            out.append(x)
        return {"session_id": row["session_id"], "level": row.get("level"), "busy": bool(a.busy), "turns": out}

    def tasks(self, body: dict) -> dict:
        """This conversation's sub-agents (from its journal: each `subagent` call and its result) and background jobs."""
        row = self.row(body.get("session_id"))
        a = self.agent(row)
        with a.session.lock:
            events = list(a.session.events)
        sid_re = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
        calls: dict[str, dict] = {}
        for e in events:
            d, t = e["data"], e["type"]
            if t == "tool/call" and d.get("name") == "subagent":
                try:
                    args = json.loads(d.get("arguments") or "{}")
                except ValueError:
                    args = {}
                label = str(args.get("description") or " ".join(str(args.get("prompt") or "").split()[:6]))[:120]
                calls[d["callId"]] = {"kind": "subagent", "label": label or "sous-agent", "background": bool(args.get("run_in_background")),
                                      "started": (e.get("time") or 0) / 1000, "status": "running", "turn": d.get("turn")}
            elif t == "tool/result" and d.get("callId") in calls:
                c, content = calls[d["callId"]], str(d.get("content") or "")
                m, jm = sid_re.search(content[:300]), re.search(r"job (job-[0-9a-f]+)", content[:300])
                c["ended"] = (e.get("time") or 0) / 1000
                if m:
                    c["agent_id"] = m.group(0)
                if c["background"] and jm:
                    c["job_id"] = jm.group(1)
                    c.pop("ended")
                    continue
                st = re.match(r"\[sub-agent [^·\]]+· (\w+)", content)
                c["status"] = ("completed" if st.group(1) == "ok" else "failed") if st else ("failed" if d.get("isError") else "completed")
                body_ = content.split("\n", 1)[1] if st and "\n" in content else content
                c["preview"] = " ".join(body_.split())[:240]
        jobs = {j["id"]: j for j in self.e.jobs.list(owner=a.sid)}
        children = [x for x in self.e.agents.values() if x.parent_sid == a.sid]
        out = []
        for c in calls.values():
            j = jobs.pop(c.get("job_id"), None) if c.get("job_id") else None
            if j:
                c["status"], c["ended"] = j["status"], j.get("ended")
                if j.get("result") and j["status"] != "running":
                    c["preview"] = " ".join(str(j["result"]).split())[:240]
            if c["status"] == "running" and not c.get("agent_id"):      # a sync sub-agent at work: find it live
                for x in children:
                    if x.busy and (x.description or "") == c["label"]:
                        c["agent_id"] = x.sid
                        break
            child = self.e.agents.get(c.get("agent_id") or "")
            if c["status"] == "running" and not (child and child.busy) and not a.busy:
                c["status"] = "lost"                                   # its turn ended without an answer
            if child and child.busy:
                for ev in reversed(child.session.events):
                    if ev["type"] == "tool/call":
                        c["activity"] = ev["data"].get("name")
                        break
            out.append(c)
        for j in jobs.values():
            out.append({"kind": j["kind"], "label": j["label"], "status": j["status"], "started": j["started"],
                        "ended": j.get("ended"), "job_id": j["id"], "background": True,
                        **({"preview": " ".join(str(j["result"]).split())[:240]} if j.get("result") else {})})
        out.sort(key=lambda c: c.get("started") or 0, reverse=True)
        return {"session_id": row["session_id"], "tasks": out[:40],
                "running": sum(1 for c in out if c["status"] == "running")}

    # ── live ──
    def _emit(self, engine_session: str, event: dict) -> None:
        for fn in list(self.listeners):
            try:
                fn(engine_session, {**event, "at": int(time.time() * 1000)})
            except Exception:  # noqa: BLE001
                pass

    async def events(self, sid: str, since_seq: int | None, stop: asyncio.Event, *, rich: bool = False,
                     progress: bool = False):
        """Client events of one session: journal events after `since_seq` (live only when absent), the live-only
        events of a running turn (web: text deltas), approval notices. `progress` (a door that shows progress, e.g.
        Telegram, 2026-11-27): also the capabilities called inside a cell (name + poste) and the answer's text deltas."""
        row = self.row(sid)
        a = self.agent(row)
        q: asyncio.Queue = asyncio.Queue()
        on_journal = lambda ev: q.put_nowait(("j", ev))                      # noqa: E731
        on_live = lambda ev: q.put_nowait(("l", ev))                         # noqa: E731
        on_notice = lambda s, ev: q.put_nowait(("n", ev)) if s == sid else None  # noqa: E731
        a.session.listeners.add(on_journal)
        if rich:
            a.live.add(on_live)
        elif progress:
            on_live = lambda ev: q.put_nowait(("l", ev)) if ev.get("type") == "message.delta" else None  # noqa: E731
            a.live.add(on_live)
        self.listeners.add(on_notice)
        last = a.session.seq if since_seq is None else int(since_seq)
        try:
            if since_seq is not None:
                for ev in a.session.since(last):
                    ce = to_client_event(ev, rich=rich, progress=progress)
                    last = ev["seq"]
                    if ce:
                        yield ce
            for p in list(self.e.approvals.values()):
                if p["view"]["session_id"] == sid:
                    yield {"type": "approval.requested", **p["view"]}
            while not stop.is_set():
                getter = asyncio.ensure_future(q.get())
                stopper = asyncio.ensure_future(stop.wait())
                done, _ = await asyncio.wait({getter, stopper}, return_when=asyncio.FIRST_COMPLETED)
                stopper.cancel()
                if getter not in done:
                    getter.cancel()
                    return
                kind, ev = getter.result()
                if kind == "j":
                    if ev["seq"] <= last:
                        continue
                    last = ev["seq"]
                    ce = to_client_event(ev, rich=rich, progress=progress)
                    if ce:
                        yield ce
                else:
                    yield ev
        finally:
            a.session.listeners.discard(on_journal)
            a.live.discard(on_live)
            self.listeners.discard(on_notice)
