"""Ingestion Gateway (HTTP, 127.0.0.1:8890): the single write door for remote/agent connectors.

Local connectors may import the library directly; anything outside this process tree (Mac agents, phone
shortcuts, other harnesses) goes through here. Bearer token from /walter/cognition/memory/.env (0600).
"""
from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel

from . import events, ingestion, objects, types
from .db import connection

TOKEN = os.environ.get("WALTER_MEMORY_GATEWAY_TOKEN", "")
app = FastAPI(title="walter-memory gateway", version="1")


def auth(authorization: str = Header(default="")) -> None:
    if not TOKEN or not secrets.compare_digest(authorization, f"Bearer {TOKEN}"):
        raise HTTPException(401, "unauthorized")


class EventsIn(BaseModel):
    events: list[dict]
    connector: str | None = None
    checkpoint: dict | None = None        # {"stream": "...", "cursor": {...}} advanced atomically with the batch


@app.get("/v1/health")
def health():
    with connection() as conn:
        conn.execute("select 1")
    return {"status": "ok"}


@app.post("/v1/events", dependencies=[Depends(auth)])
def post_events(body: EventsIn):
    try:
        with connection() as conn:
            res = events.record_events(body.events, conn=conn)
            if body.connector and body.checkpoint:
                ingestion.set_checkpoint(body.connector, body.checkpoint.get("stream", ""),
                                         body.checkpoint.get("cursor") or {}, conn=conn)
    except (types.UnknownEventType, types.InvalidPayload, KeyError, ValueError) as e:
        raise HTTPException(422, str(e))
    if body.connector:
        ingestion.mark_success(body.connector)
    return {"inserted": res["inserted"], "duplicates": res["duplicates"]}


@app.get("/v1/events", dependencies=[Depends(auth)])
def list_events(source: str | None = None, event_type: str | None = None, thread_id: str | None = None,
                since: str | None = None, text: str | None = None, limit: int = 50):
    try:
        return events.get_events(source=source, event_types=[event_type] if event_type else None,
                                 thread_id=thread_id, since=since, text=text, limit=min(limit, 500))
    except events.UnknownFilter as e:            # said with the valid names, never an empty list (27/11)
        raise HTTPException(422, {"message": str(e), "valid": e.valid})


@app.post("/v1/objects", dependencies=[Depends(auth)])
def post_object(file: UploadFile = File(...), source: str = Form(...), captured_at: str | None = Form(None),
                privacy_class: str | None = Form(None)):
    from datetime import datetime
    with tempfile.TemporaryDirectory(dir="/var/tmp") as d:
        path = Path(d) / objects.safe_name(file.filename or "upload")
        with path.open("wb") as f:
            while chunk := file.file.read(1 << 20):
                f.write(chunk)
        row = objects.put_object(path, source, original_name=file.filename,
                                 captured_at=datetime.fromisoformat(captured_at) if captured_at else None,
                                 privacy_class=privacy_class)
    return {k: str(row[k]) for k in ("id", "created", "kind", "storage_zone", "privacy_class")}


@app.get("/v1/checkpoints/{connector}", dependencies=[Depends(auth)])
def get_checkpoint(connector: str, stream: str = ""):
    return ingestion.get_checkpoint(connector, stream)


class ContextIn(BaseModel):
    query: str
    budget: dict | None = None
    include_profile: bool = True
    caller: str = "unknown"
    mode: str = "on"
    session_id: str | None = None
    cloud_safe: bool = False     # E2: drop any line that looks like a secret (the engine's context goes to the cloud)
    thread_id: str | None = None  # socle A3/A4: the preflight's thread, for the tasks / experience layers


class AgentMemoryIn(BaseModel):
    version: int = 1
    method: str
    args: dict
    caller: str = 'http-port'


@app.post('/v1/agent-memory', dependencies=[Depends(auth)])
def post_agent_memory(body: AgentMemoryIn):
    """Same module contract as MCP/CLI, including canonical privacy checks."""
    from . import agent_memory
    try:
        return agent_memory.dispatch(body.model_dump())
    except (ValueError, TypeError, KeyError):
        raise HTTPException(422, 'invalid agent memory request') from None
    except Exception:
        raise HTTPException(503, 'agent memory temporarily unavailable') from None


@app.post("/v1/views/read", dependencies=[Depends(auth)])
def post_views_read(body: dict):
    """Memory Views (lot 3): the MemoryViewQuery v1 contract of walter-context (depth, key | domain, horizon,
    max_tokens, max_age_s, privacy)."""
    from . import views
    res = views.read(body)
    if "error" in res:
        raise HTTPException(404 if res["error"].startswith("no view") else 422, res["error"])
    return res


@app.post("/v1/views/candidates", dependencies=[Depends(auth)])
def post_views_candidates(body: dict):
    """The subjects a new owner message may belong to (walter-context preflight): {message, session_id, limit}."""
    from . import views
    return views.subject_candidates(str(body.get("message") or "")[:4000], body.get("session_id"),
                                    limit=max(1, min(int(body.get("limit") or 5), 10)))


# The hooks' callers and the runtime (core.events source) whose thread their session_id names (P1.1 working state)
RUNTIME_OF_CALLER = {"claude-code-hook": "claude_code", "codex-hook": "codex", "dsh-hook": "dsh", "walter-engine": "walter"}


@app.post("/v1/context", dependencies=[Depends(auth)])
def post_context(body: ContextIn):
    import hashlib
    import json as _json
    from . import context
    source = RUNTIME_OF_CALLER.get(body.caller)
    session = (source, body.session_id.rsplit("/", 1)[-1]) if source and body.session_id else None
    res = context.get_context(body.query, budget=body.budget, include_profile=body.include_profile, session=session,
                              thread_id=body.thread_id)
    with connection() as conn:
        conn.execute("""insert into system.context_requests (caller, mode, session_id, query_sha, total_tokens, sections, latency_ms)
                        values (%s,%s,%s,%s,%s,%s,%s)""",
                     (body.caller, body.mode, body.session_id, hashlib.sha256(body.query.encode()).hexdigest(),
                      res["trace"].get("total_tokens"),
                      _json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "refs"} for k, v in res["trace"]["sections"].items()}),
                      res["trace"].get("latency_ms")))
    if body.cloud_safe and res.get("text"):
        from . import privacy
        res["text"] = "\n".join(l for l in res["text"].splitlines()
                                 if not any(cat == "secret" for cat, _ in privacy.detect(l)))
    return res


@app.post("/v1/owner-rules", dependencies=[Depends(auth)])
def post_owner_rules():
    """The owner's universal consignes in force (owner 2026-11-26, stable block): the engine puts them in its cached
    socle at every level. Read from Memory at each call; nothing is stored by the caller."""
    from . import working
    return working.universal_consignes("cloud_model")


# ── Engine lot E2 (2026-11-10): the engine's intake and events speak HTTP to Walter's single sources ──────────────
# The Run Plane stays the only source of runs and the bus the only source of events; these routes only transport the
# same writes the hook makes through the library (walter_hook.run_start / run_end / emit), so a native engine plugin
# needs no Python. Never a second registry.

ENGINE_BUS_TYPES = {"turn.started", "turn.ended", "session.ended", "context.degraded"}
# context.degraded (socle A2): the engine's intake when the preflight did not answer — metadata only, never the
# owner's text: any other payload key is refused
BUS_PAYLOAD_KEYS = {"context.degraded": {"run_id", "stage", "reason"}}
RUN_CHANNELS = {"owner", "machine", "test"}
ORIGIN_EXTRA = ("interface", "engine_session", "request_id", "trigger")   # trigger: wake:<notice> (engine wake-up turns)


def _test_accounts() -> frozenset:
    """The engine's test accounts (Core identity: @instance/config/core/principals.json `test`, read through
    `walter instance config`), cached one minute. A run whose engine conversation belongs to one is a test run
    whatever channel its engine claims (17/11: the `e2e` account had opened its objectives on the owner's channel)."""
    import json
    import shutil
    import subprocess
    import time
    now = time.monotonic()
    if now - _TEST_ACCOUNTS[0] < 60:
        return _TEST_ACCOUNTS[1]
    accounts = frozenset({"e2e"})        # the scenarios' account when Core cannot be asked: fail towards `test`
    try:
        if shutil.which("walter"):
            path = subprocess.run(["walter", "instance", "config", "core", "principals.json"], capture_output=True,
                                  text=True, timeout=10).stdout.strip()
            if path:
                accounts = frozenset(str(a) for a in json.loads(Path(path).read_text()).get("test") or ()) | {"e2e"}
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    _TEST_ACCOUNTS[:] = [now, accounts]
    return accounts


_TEST_ACCOUNTS: list = [-1e9, frozenset()]


def run_channel(origin: dict) -> str:
    """The channel a run is filed under: `test` for an owner-channel run of a test account's conversation
    (`engine_session` = `<door>/<account>/<conversation>`), else the channel the engine gave (a sub-agent stays
    `machine`: it opens nothing and inherits its parent's objective)."""
    parts = str(origin.get("engine_session") or "").split("/")
    if origin.get("channel", "owner") == "owner" and len(parts) >= 3 and parts[1] in _test_accounts():
        return "test"
    return origin.get("channel", "owner")


class RunStartIn(BaseModel):
    origin: dict                       # {"channel", "runtime", "session_id"}
    goal: str | None = None
    dedupe_key: str | None = None      # one run per turn: a replayed turn returns the same run
    cancel_run_id: str | None = None   # this session's previous run that never got its end
    routing: dict | None = None
    parent_run_id: str | None = None   # a delegation's run (lot E5): the run that delegated it, when it exists


class RunEndIn(BaseModel):
    run_id: str | None = None
    session_id: str | None = None
    status: str = "ended"
    outcome: dict | None = None        # A4: {status, error: {kind, message}, steps, tool_calls, tool_errors}


class BusEmitIn(BaseModel):
    type: str
    source: str
    subject: str | None = None
    payload: dict | None = None
    dedupe_key: str | None = None


def _run_of(run_id: str) -> dict | None:
    """The session that opened a run and its idempotency key (None for an unknown or malformed id)."""
    try:
        with connection() as conn:
            return conn.execute("select origin->>'session_id' session, dedupe_key from runs.runs where run_id::text = %s",
                                (run_id,)).fetchone()
    except Exception:  # noqa: BLE001 — a malformed id is simply unknown
        return None


def _run_session(run_id: str) -> str | None:
    row = _run_of(run_id)
    return row["session"] if row else None


def _episode_later(run_id: str) -> None:
    """Build the run's episode once its transcript is journaled (non-shell timer thread; `episodes pending` repairs)."""
    import shutil
    import subprocess
    import threading
    if os.environ.get("WALTER_EPISODES", "on") == "off" or not shutil.which("walter-memory"):
        return
    rid = str(run_id)

    def _fire() -> None:
        try:
            subprocess.Popen(["walter-memory", "episodes", "build", rid], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass

    t = threading.Timer(30.0, _fire)
    t.daemon = True
    t.start()


@app.post("/v1/runs/start", dependencies=[Depends(auth)])
def post_runs_start(body: RunStartIn):
    from . import privacy, runs
    o = body.origin or {}
    if not o.get("runtime") or not o.get("session_id") or o.get("channel", "owner") not in RUN_CHANNELS:
        raise HTTPException(422, "origin needs runtime, session_id and a known channel")
    origin = {"channel": o.get("channel", "owner"), "runtime": str(o["runtime"]), "session_id": str(o["session_id"])}
    for key in ORIGIN_EXTRA:            # A8 traceability: which interface, engine session and request opened the run
        if o.get(key) not in (None, ""):
            if not isinstance(o[key], (str, int)):
                raise HTTPException(422, f"origin.{key} must be a string")
            origin[key] = str(o[key])[:200]
    claimed, origin["channel"] = origin["channel"], run_channel(origin)
    if claimed != origin["channel"]:
        origin["claimed_channel"] = claimed     # the engine said owner; the account says test (identity wins)
    if body.cancel_run_id:              # only a run of the same session is ever interrupted
        prev = _run_of(body.cancel_run_id)       # a replay of the same turn never cancels the run it gets back
        if prev and prev["session"] == origin["session_id"] and (not body.dedupe_key or prev["dedupe_key"] != body.dedupe_key):
            runs.safe(runs.end, body.cancel_run_id, "cancelled")
    secret = any(cat == "secret" for cat, _ in privacy.detect(body.goal or ""))
    privacy_class = "local_only" if secret else "cloud_allowed"
    parent = body.parent_run_id if body.parent_run_id and _run_of(body.parent_run_id) else None
    run_id = runs.start(origin=origin, goal=body.goal, privacy_class=privacy_class, dedupe_key=body.dedupe_key,
                        parent_run_id=parent)
    # cancel_run_id is the engine's memory of its last run, lost when the engine restarts mid-turn: the session's
    # older open run is closed here too, or the new run's model calls are refused as ambiguous (lot E8)
    runs.safe(runs.supersede, origin["session_id"], run_id)
    if body.routing:
        runs.safe(runs.routing, run_id, body.routing)
    return {"run_id": run_id, "privacy_class": privacy_class}


@app.post("/v1/runs/end", dependencies=[Depends(auth)])
def post_runs_end(body: RunEndIn):
    from . import runs
    if body.status not in ("ended", "cancelled", "failed"):
        raise HTTPException(422, "unknown status")
    run_id = None
    if body.run_id:
        owner = _run_session(body.run_id)
        if owner is not None and (not body.session_id or owner == body.session_id):
            runs.end(body.run_id, body.status, outcome=body.outcome)
            run_id = body.run_id
    if run_id is None and body.session_id:
        run_id = runs.end_open(body.session_id, body.status, outcome=body.outcome)
    if run_id:
        _episode_later(run_id)
    return {"run_id": run_id}


# ── Socle A3 / A4 (2026-11-11): the owner's durable tasks and the execution experience (contracts between lots) ──

class TasksListIn(BaseModel):
    thread_id: str | None = None
    session_id: str | None = None
    status: str | list[str] | None = None     # one status, a list, "all"; default the active ones (open, suspended)
    limit: int = 10
    channels: str | list[str] | None = None   # default: the owner's, unless narrowed to a thread or a session
    asking_session: str | None = None         # the session the list is for: its channel's objectives only (27/11)


class TaskUpdateIn(BaseModel):
    task_id: str
    status: str | None = None
    progress: dict | None = None
    result: dict | None = None
    note: str | None = None


class ExperienceIn(BaseModel):
    thread_id: str | None = None
    query: str | None = None
    limit: int = 5


@app.post("/v1/tasks/list", dependencies=[Depends(auth)])
def post_tasks_list(body: TasksListIn):
    from . import runs
    channels = runs.listed_channels(body.channels, body.thread_id, body.session_id)
    if body.asking_session and body.channels is None and channels is not None:
        channels = [runs.session_channel(body.asking_session)]
    return {"tasks": runs.tasks_list(thread_id=body.thread_id, session_id=body.session_id, status=body.status,
                                     limit=max(1, min(body.limit, 50)), channels=channels)}


@app.post("/v1/tasks/update", dependencies=[Depends(auth)])
def post_tasks_update(body: TaskUpdateIn):
    from . import runs
    res = runs.task_update(body.task_id, status=body.status, progress=body.progress, result=body.result,
                           note=body.note, by="gateway")
    if res.get("error"):
        raise HTTPException(404 if res["error"] == "unknown task" else 422, res["error"])
    return res


@app.post("/v1/experience", dependencies=[Depends(auth)])
def post_experience(body: ExperienceIn):
    from . import episodes
    return {"items": episodes.experience(thread_id=body.thread_id, query=(body.query or "")[:2000] or None,
                                         limit=max(1, min(body.limit, 20)))}


@app.post("/v1/bus/emit", dependencies=[Depends(auth)])
def post_bus_emit(body: BusEmitIn):
    """Lifecycle events of an agent runtime (turn.started, turn.ended, session.ended). An observation (shadow) never
    reaches the production bus: `payload.observation` is refused here, whatever the caller believes."""
    from . import bus
    # Refusals are authorisation decisions (403, a stable `refused` code), never confused with a malformed request
    # (422) or a transmission failure (5xx / no answer): the caller counts them apart.
    if body.type not in ENGINE_BUS_TYPES:
        raise HTTPException(403, {"refused": "type_not_open", "type": body.type})
    if (body.payload or {}).get("observation"):
        raise HTTPException(403, {"refused": "observation_not_on_production_bus"})
    allowed = BUS_PAYLOAD_KEYS.get(body.type)
    if allowed is not None and (set(body.payload or {}) - allowed
                                or any(not isinstance(v, (str, int, float, bool, type(None))) or len(str(v)) > 200
                                       for v in (body.payload or {}).values())):
        raise HTTPException(422, f"{body.type} payload: only {sorted(allowed)}, short scalar values")
    with connection() as conn:
        event_id = bus.emit(body.type, body.source, body.subject, body.payload, body.dedupe_key, conn=conn)
    return {"id": event_id, "duplicate": event_id is None}


class DisclosureIn(BaseModel):
    tool: str
    args: dict = {}


@app.post("/v1/disclosure/check", dependencies=[Depends(auth)])
def post_disclosure_check(body: DisclosureIn):
    """Memory's disclosure check where a message leaves, for a runtime's policy (lot E3): allow | ask | block with
    the reason to show. A failure of the check is the caller's to fail closed (ask)."""
    from . import disclosure
    return disclosure.outgoing_check(body.tool, body.args)


@app.post("/v1/privacy/classify", dependencies=[Depends(auth)])
def post_privacy_classify(body: dict):
    """The privacy class a text would get (no write): a runtime that cannot run the detectors asks before any cloud
    call. Returns the categories found, never the matched text."""
    from . import privacy
    found = sorted({cat for cat, _ in privacy.detect(str(body.get("text") or "")[:20000])})
    return {"privacy_class": "local_only" if "secret" in found else "cloud_allowed", "categories": found}


# ── Warm read/run endpoints (eliminating subprocess cold-start on gateway, preflight and MCP) ────────────────────

@app.get("/v1/runs/find", dependencies=[Depends(auth)])
def get_runs_find(run_id: str | None = None, session: str | None = None, open_only: bool = False):
    from . import runs
    return runs.find(run_id=run_id, session=session, open_only=open_only)


@app.get("/v1/runs/{run_id}", dependencies=[Depends(auth)])
def get_run_show(run_id: str):
    from . import runs
    return runs.show(run_id) or {"error": "unknown run"}


class RunUpdateIn(BaseModel):
    run_id: str
    thread_id: str | None = None
    level: str | None = None
    act: str | None = None
    requested: dict | None = None
    thread_choice: dict | None = None


@app.post("/v1/runs/update", dependencies=[Depends(auth)])
def post_runs_update(body: RunUpdateIn):
    from . import runs
    return {"ok": True, **runs.update(body.run_id, thread_id=body.thread_id, level=body.level, act=body.act,
                                      requested=body.requested, thread_choice=body.thread_choice)}


class SearchIn(BaseModel):
    query: str
    limit: int = 10
    sources: list[str] | None = None
    labels: list[str] | None = None
    since: str | None = None
    until: str | None = None
    include_derived: bool = True
    rerank: bool = True
    history: bool = False
    cloud_safe: bool = True


@app.post("/v1/search", dependencies=[Depends(auth)])
def post_search(body: SearchIn):
    """Warm unified search reusing the gateway's in-process embedding model + DB pool."""
    from . import search
    res = search.search(
        body.query,
        limit=max(1, min(int(body.limit), 50)),
        sources=body.sources,
        labels=body.labels,
        since=body.since,
        until=body.until,
        include_derived=body.include_derived,
        rerank=body.rerank,
        history=body.history,
        max_privacy="cloud_allowed" if body.cloud_safe else "local_only",
    )
    return [
        {
            **{k: (r[k][:300] if k == "text" and isinstance(r.get(k), str) else r.get(k))
               for k in ("occurred_at", "source", "label", "actor", "text", "kind", "ref_id", "generation", "latency_ms")},
            **({"typed_ref": f"{r['kind']}:{r['ref_id']}"} if r.get("kind") in ("event", "derived", "object") else {}),
        }
        for r in res
    ]
