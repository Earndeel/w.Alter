"""HTTP API of the development board + the live stream (SSE relaying pg_notify 'devboard') + the web page (web/dist).
Reads everywhere; the owner's two buttons (POST /api/actions/abandon|resume, actions.py) are answered only on the
loopback listener (`actions_port`), the one Walter Web's sign-in panel relays to: the tailnet page shows no button."""
from __future__ import annotations

import asyncio
import json
import subprocess
import time
from contextlib import asynccontextmanager, suppress
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import threading

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from . import actions, cards, config, correct, db, projects

DIST = Path(__file__).resolve().parent.parent / "web" / "dist"
COMPONENTS = [("core", "Core"), ("cognition", "Cognition"), ("capabilities", "Capabilities"), ("ops", "Ops"),
              ("lab", "Lab")]
GROUPS = [("waiting_owner", "Attend ton accord"), ("in_progress", "En cours"), ("late_or_stale", "Oublié · en retard"),
          ("paused", "En pause"), ("done", "Fini cette semaine"), ("abandoned", "Abandonné")]
ORDER = {k: i for i, (k, _) in enumerate(GROUPS)}
CARD_COLS = """c.id, c.ref, c.title, c.project, c.steps, c.module, c.status, c.owner, c.change, c.deadline, c.waiting_since, c.created_at,
               c.updated_at, c.last_activity_at,
               coalesce((select array_agg(distinct field) from devboard.corrections k where k.card_id = c.id), '{}')
                 as corrected"""
PING_S = 25.0

class _NotifyHub:
    """Single shared PostgreSQL LISTEN 'devboard' connection fanning out to all SSE subscriber queues."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._dsn: str | None = None
        self._ready: asyncio.Event | None = None
        self._subscribers: set[asyncio.Queue[str]] = set()

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        current_dsn = db.dsn()
        if self._task is not None and not self._task.done() and self._loop is loop and self._dsn == current_dsn:
            return
        if self._task is not None and not self._task.done() and self._loop is loop:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        if self._loop is not loop:
            self._subscribers = set()
        self._loop = loop
        self._dsn = current_dsn
        self._ready = asyncio.Event()
        self._task = asyncio.create_task(self._run(current_dsn, self._ready), name="devboard-listen")

    async def _run(self, current_dsn: str, ready: asyncio.Event) -> None:
        backoff = 0.5
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(
                    current_dsn, autocommit=True, application_name="walter-devboard-stream"
                ) as c:
                    await c.execute("listen devboard")
                    ready.set()
                    backoff = 0.5
                    async for n in c.notifies():
                        payload = n.payload
                        for q in list(self._subscribers):
                            if q.full():
                                with suppress(asyncio.QueueEmpty):
                                    q.get_nowait()
                            with suppress(asyncio.QueueFull):
                                q.put_nowait(payload)
            except asyncio.CancelledError:
                raise
            except Exception:
                ready.clear()
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 10.0)

    @asynccontextmanager
    async def subscribe(self):
        await self.start()
        if self._ready is not None:
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._ready.wait(), timeout=5.0)
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=128)
        self._subscribers.add(q)
        try:
            yield q
        finally:
            self._subscribers.discard(q)

    async def stop(self) -> None:
        if self._task is not None and self._loop is asyncio.get_running_loop():
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        self._task = None
        self._loop = None
        self._dsn = None
        self._ready = None


_hub = _NotifyHub()


@asynccontextmanager
async def _lifespan(_app):
    _start_follower()
    await _hub.start()
    try:
        yield
    finally:
        await _hub.stop()


app = FastAPI(title="walter-devboard", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)
_cache: dict[str, tuple[float, dict]] = {}
_owner: list[str] = []
_cfg: list = []
LOOPBACK = ("127.0.0.1", "::1")


def _config():
    if not _cfg:
        _cfg.append(config.load())
    return _cfg[0]


def _actions_here(request: Request) -> bool:
    """The buttons exist only on the loopback listener (reached through Walter Web's signed-in panel)."""
    server = request.scope.get("server") or ("", 0)
    cfg = _config()
    return bool(cfg.actions_port) and server[0] in LOOPBACK and server[1] == cfg.actions_port


def _engine() -> actions.Engine:
    cfg = _config()
    if not cfg.engine_token_file:
        raise HTTPException(503, "moteur non configuré (engine_token_file)")
    return actions.Engine(cfg.engine_url, cfg.engine_token_file)


def _follow() -> None:
    cfg = _config()
    while True:
        actions.follow_once(cfg, _engine())
        time.sleep(max(5, cfg.follow_seconds))


def _start_follower() -> None:
    """Follows the running resumes until their turn ends (one thread per process, whatever the listeners)."""
    cfg = _config()
    if cfg.actions_port and cfg.engine_token_file and not any(t.name == "devboard-follow" for t in threading.enumerate()):
        threading.Thread(target=_follow, name="devboard-follow", daemon=True).start()


def _owner_name() -> str:
    if not _owner:
        try:
            _owner.append(config.load().owner_name)
        except Exception:
            _owner.append(config.Config.owner_name)
    return _owner[0]


def _q(sql: str, args=(), *, conn=None) -> list[dict]:
    if conn is not None:
        return conn.execute(sql, args).fetchall()
    with db.pooled() as c:
        return c.execute(sql, args).fetchall()


def _cached(key: str, cmd: list[str]) -> dict:
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < 60:
        return hit[1]
    try:
        out = json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True).stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        out = hit[1] if hit else {"modules": []}
    _cache[key] = (time.monotonic(), out)
    return out


def _layout() -> dict:
    return _cached("layout", ["walter", "layout", "show"])


def _status() -> dict:
    return _cached("status", ["walter", "status"])


def _component(module: str | None) -> str | None:
    layout = _layout()
    root = layout.get("walter_root", "/walter").rstrip("/") + "/"
    for m in layout.get("modules", []):
        if m["id"] == module:
            rest = str(m.get("vision_target") or "").removeprefix(root)
            return rest.split("/", 1)[0] or None
    return None


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _card(row: dict) -> dict:
    out = {k: v for k, v in row.items() if k != "id"}
    out["flags"] = cards.flags(None, row, _today())
    out["component"] = _component(row["module"])
    out["corrected"] = list(row.get("corrected") or [])
    return out


def _cards(where: str = "true", args=(), *, conn=None) -> list[dict]:
    return [_card(r) for r in _q(f"select {CARD_COLS} from devboard.cards c where {where} "
                                  "order by c.last_activity_at desc", args, conn=conn)]


def _group_key(c: dict) -> str | None:
    if c["status"] in ("in_progress", "paused") and (c["flags"]["late"] or c["flags"]["stale"]):
        return "late_or_stale"
    if c["status"] == "done" and c["last_activity_at"].date() < _today() - timedelta(days=7):
        return None
    return c["status"]


@app.get("/api/summary")
def summary(request: Request) -> dict:
    all_ = _cards()
    pause = _q("select value from devboard.state where key = 'pause'")
    return {"inbox": sum(c["status"] == "waiting_owner" for c in all_),
            "open": sum(c["status"] in ("waiting_owner", "in_progress", "paused") for c in all_),
            "late_or_stale": sum(_group_key(c) == "late_or_stale" for c in all_),
            "decisions": _q("select count(*) n from devboard.decisions where removed_at is null")[0]["n"],
            "replaced": _q("select count(distinct older_id) n from devboard.decision_links")[0]["n"],
            "live": _q("select count(*) n from devboard.live")[0]["n"],
            "pause": pause[0]["value"] if pause else None, "owner_name": _owner_name(),
            "actions": _actions_here(request)}


@app.get("/api/inbox")
def inbox() -> list[dict]:
    out = _cards("c.status = 'waiting_owner'")
    return sorted(out, key=lambda c: c["waiting_since"] or c["created_at"])


@app.get("/api/cards")
def list_cards(group: str = "status", q: str = "", project: str = "") -> list[dict]:
    where, args = "true", ()
    if q.strip():
        where, args = "(c.title ilike %s or c.ref ilike %s or c.change ilike %s or c.module ilike %s)", (f"%{q}%",) * 4
    if project:
        where, args = f"({where}) and c.project = %s", (*args, project)
    items = _cards(where, args)
    if group == "module":
        mods: dict[str, list] = {}
        for c in items:
            if _group_key(c):
                mods.setdefault(c["module"] or "—", []).append(c)
        return [{"key": k, "label": k, "component": _component(k),
                 "cards": sorted(v, key=lambda c: ORDER.get(_group_key(c), 9))} for k, v in sorted(mods.items())]
    groups = {k: [] for k, _ in GROUPS}
    for c in items:
        k = _group_key(c)
        if k:
            groups[k].append(c)
    return [{"key": k, "label": label, "cards": groups[k]} for k, label in GROUPS]


def _decision_refs(anchors: list[str], *, conn=None) -> dict[str, dict]:
    if not anchors:
        return {}
    rows = _q("select id, anchor, date, title, doc_path, removed_at from devboard.decisions where anchor = any(%s)",
              (anchors,), conn=conn)
    links = _links([r["id"] for r in rows], conn=conn)
    return {r["anchor"]: {**_dec(r), **links.get(r["id"], {"replaces": [], "replaced_by": []})} for r in rows}


def _dec(r: dict) -> dict:
    return {"anchor": r["anchor"], "date": r["date"], "title": r["title"], "doc_path": r["doc_path"],
            "removed": r.get("removed_at") is not None}


def _links(ids: list[int] | None = None, *, conn=None) -> dict[int, dict]:
    rows = _q("""select l.newer_id, l.older_id, l.quote, n.anchor n_anchor, n.date n_date, n.title n_title,
                        o.anchor o_anchor, o.date o_date, o.title o_title
                 from devboard.decision_links l join devboard.decisions n on n.id = l.newer_id
                 join devboard.decisions o on o.id = l.older_id
                 where %s::int[] is null or l.newer_id = any(%s) or l.older_id = any(%s)""", (ids, ids, ids), conn=conn)
    out: dict[int, dict] = {}
    for r in rows:
        out.setdefault(r["newer_id"], {"replaces": [], "replaced_by": []})["replaces"].append(
            {"anchor": r["o_anchor"], "date": r["o_date"], "title": r["o_title"], "quote": r["quote"]})
        out.setdefault(r["older_id"], {"replaces": [], "replaced_by": []})["replaced_by"].append(
            {"anchor": r["n_anchor"], "date": r["n_date"], "title": r["n_title"], "quote": r["quote"]})
    return out


@app.get("/api/cards/{ref}")
def card_detail(ref: str) -> dict:
    with db.pooled() as conn:
        rows = _q(f"select {CARD_COLS} from devboard.cards c where c.ref = %s", (ref,), conn=conn)
        if not rows:
            raise HTTPException(404, "carte inconnue")
        cid = rows[0]["id"]
        c = _card(rows[0])
        links = _q("select kind, target from devboard.card_links where card_id = %s order by kind, target", (cid,), conn=conn)
        dec = _decision_refs([l["target"] for l in links if l["kind"] == "decision"], conn=conn)
        c["decisions"] = [dec[l["target"]] for l in links if l["kind"] == "decision" and l["target"] in dec]
        c["files"] = [l["target"] for l in links if l["kind"] == "file"]
        blocks = [l["target"] for l in links if l["kind"] == "blocks"]
        c["blocks"] = _q("select ref, title, status from devboard.cards where ref = any(%s)", (blocks,), conn=conn) if blocks else []
        c["blocked_by"] = _q("""select c.ref, c.title, c.status from devboard.card_links l join devboard.cards c
                                on c.id = l.card_id where l.kind = 'blocks' and l.target = %s""", (ref,), conn=conn)
        c["evidence"] = _q("""select kind, source_ref, seq, quote, at from devboard.card_evidence where card_id = %s
                              order by at desc, id desc limit 50""", (cid,), conn=conn)
        c["activity"] = _q("""select at, kind, source_ref, text from devboard.activity where card_id = %s
                              order by at desc, id desc limit 100""", (cid,), conn=conn)
        c["corrections"] = _q("""select field, value, reason, by, at from devboard.corrections where card_id = %s
                                 order by at desc""", (cid,), conn=conn)
        c["resumes"] = _q("""select id, walter_session, note, status_before, status, outcome, summary, started_at, ended_at
                             from devboard.resumes where card_id = %s order by started_at desc limit 5""", (cid,), conn=conn)
        return c


def _guard(request: Request) -> None:
    if not _actions_here(request):
        raise HTTPException(403, "actions seulement depuis Walter Web")
    # A browser can only send this header same-origin (anything else is preflighted, and nothing here answers CORS).
    if request.headers.get("x-walter-action") != "1" or \
            not request.headers.get("content-type", "").startswith("application/json"):
        raise HTTPException(400, "requête d'action invalide")


async def _body(request: Request) -> dict:
    raw = await request.body()
    if len(raw) > 16_384:
        raise HTTPException(413, "trop long")
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(400, "JSON invalide") from None
    if not isinstance(data, dict) or not isinstance(data.get("ref"), str):
        raise HTTPException(400, "ref manquant")
    return data


def _act_sync(fn):
    try:
        with db.pooled() as conn:
            with conn.transaction():
                return fn(conn)
    except actions.ActionError as e:
        raise HTTPException(e.status, str(e)) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


async def _act(fn):
    return await run_in_threadpool(_act_sync, fn)       # the engine call may take seconds: off the event loop


@app.post("/api/actions/abandon")
async def act_abandon(request: Request) -> dict:
    _guard(request)
    data = await _body(request)
    engine = _engine() if _config().engine_token_file else None
    return await _act(lambda conn: actions.abandon(conn, engine, data["ref"], str(data.get("reason") or "")))


@app.post("/api/actions/resume")
async def act_resume(request: Request) -> dict:
    _guard(request)
    data = await _body(request)
    cfg, engine = _config(), _engine()
    return await _act(lambda conn: actions.resume(conn, cfg, engine, data["ref"], str(data.get("note") or "")))


@app.get("/api/today")
def today() -> list[dict]:
    return _q("""select a.at, a.kind, a.source_ref, a.text, c.ref, c.title, c.module
                 from devboard.activity a left join devboard.cards c on c.id = a.card_id
                 where a.at >= date_trunc('day', now()) order by a.at desc, a.id desc limit 300""")


@app.get("/api/decisions")
def decisions(replaced: int = 0) -> list[dict]:
    rows = _q("""select id, anchor, date, title, doc_path, removed_at from devboard.decisions
                 order by date desc, id desc""")
    links = _links()
    out = []
    for r in rows:
        d = {**_dec(r), **links.get(r["id"], {"replaces": [], "replaced_by": []})}
        if not replaced or d["replaces"] or d["replaced_by"]:
            out.append(d)
    return out


def _colour(module_cards: list[dict]) -> str:
    if any(c["flags"]["late"] or c["flags"]["stale"] for c in module_cards):
        return "red"
    if any(c["status"] == "waiting_owner" for c in module_cards):
        return "amber"
    recent = [c for c in module_cards if _group_key(c)]
    if recent and all(c["status"] == "done" for c in recent):
        return "green"
    return "blue"


@app.get("/api/vision")
def vision() -> list[dict]:
    layout, status = _layout(), _status()
    health = {m["id"]: m.get("runtime_health") for m in status.get("modules", [])}
    by_module: dict[str, list] = {}
    for c in _cards():
        by_module.setdefault(c["module"], []).append(c)
    comps = {k: {"key": k, "label": label, "modules": []} for k, label in COMPONENTS}
    for m in layout.get("modules", []):
        comp = _component(m["id"])
        if comp not in comps:
            continue
        mc = by_module.get(m["id"], [])
        comps[comp]["modules"].append({
            "id": m["id"], "path": m.get("vision_target"), "health": health.get(m["id"]), "color": _colour(mc),
            "counts": {k: sum(_group_key(c) == k for c in mc) for k, _ in GROUPS}})
    return list(comps.values())


@app.get("/api/live")
def live() -> list[dict]:
    return _q("""select l.session_id, l.runtime, l.at, c.ref, c.title card_title, c.module
                 from devboard.live l left join devboard.cards c on c.id = l.card_id order by l.at desc""")


@app.get("/api/docs")
def docs_list() -> list[dict]:
    docs = _q("select path, title, kind, mtime from devboard.documents where removed_at is null order by kind, path")
    secs = _q("""select doc_path, anchor, heading, level, line from devboard.sections where removed_at is null
                 order by doc_path, line""")
    by: dict[str, list] = {}
    for s in secs:
        by.setdefault(s["doc_path"], []).append({k: s[k] for k in ("anchor", "heading", "level", "line")})
    return [{**d, "sections": by.get(d["path"], [])} for d in docs]


@app.get("/api/docs/{path:path}")
def doc(path: str, anchor: str = "") -> dict:
    full = "/" + path.lstrip("/")
    row = _q("select path, title, kind from devboard.documents where path = %s", (full,))
    if not row:
        raise HTTPException(404, "document inconnu")
    if anchor:
        sec = _q("""select anchor, heading, body from devboard.sections where doc_path = %s and anchor = %s""",
                 (full, anchor))
        if not sec:
            raise HTTPException(404, "section inconnue")
        return {**row[0], "anchor": anchor, "markdown": sec[0]["body"]}
    try:
        text = Path(full).read_text(errors="replace")
    except OSError:
        raise HTTPException(404, "document illisible")
    return {**row[0], "anchor": None, "markdown": text}


@app.get("/api/stream")
async def stream():
    async def events():
        async with _hub.subscribe() as q:
            yield ": ok\n\n"
            while True:
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=PING_S)
                    yield f"event: change\ndata: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def _json(request: Request) -> dict:
    raw = await request.body()
    if len(raw) > 16_384:
        raise HTTPException(413, "trop long")
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(400, "JSON invalide") from None
    if not isinstance(data, dict):
        raise HTTPException(400, "objet JSON attendu")
    return data


@app.post("/api/actions/status")
async def act_status(request: Request) -> dict:
    """Kanban: the owner moves a mission to another column = his correction of its state (a reading never undoes it)."""
    _guard(request)
    data = await _body(request)
    status = str(data.get("status") or "")
    return await _act(lambda conn: correct.correct(conn, {"ref": data["ref"], "field": "status", "value": status,
                                                          "reason": "déplacée dans le tableau", "by": "owner"}))


@app.post("/api/actions/project")
async def act_project(request: Request) -> dict:
    """Move a mission to another project (owner correction)."""
    _guard(request)
    data = await _body(request)
    return await _act(lambda conn: correct.correct(conn, {"ref": data["ref"], "field": "project",
                                                          "value": data.get("project") or None,
                                                          "reason": "rangée par le propriétaire", "by": "owner"}))


@app.post("/api/actions/create")
async def act_create(request: Request) -> dict:
    """A mission the owner writes himself (« Nouvelle mission »): to launch (paused), or started at once with Walter."""
    _guard(request)
    data = await _json(request)
    title = " ".join(str(data.get("title") or "").split())[:200]
    project = str(data.get("project") or "") or None
    start = bool(data.get("start"))
    note = str(data.get("note") or "")[:4000]
    if not title:
        raise HTTPException(400, "titre vide")

    def create(conn):
        if project and project not in projects.known(conn):
            raise ValueError(f"projet inconnu {project}")
        row = conn.execute("""insert into devboard.cards (title, project, status, owner, change)
                              values (%s, %s, 'paused', 'owner', %s) returning id, ref""",
                           (title, project, note or None)).fetchone()
        conn.execute("""insert into devboard.corrections (card_id, field, value, reason, by)
                        values (%s, 'title', %s, 'mission créée par le propriétaire', 'owner')""",
                     (row["id"], json.dumps(title)))
        conn.execute("""insert into devboard.activity (kind, source_ref, card_id, text)
                        values ('correction', %s, %s, %s)""", (f"create:{row['ref']}", row["id"],
                                                               f"{row['ref']} créée par {_owner_name()}"))
        db.notify(conn, "cards", refs=[row["ref"]])
        out = {"ok": True, "ref": row["ref"]}
        if start:
            out["resume"] = actions.resume(conn, _config(), _engine(), row["ref"], note)
        return out
    return await _act(create)


@app.post("/api/actions/new-project")
async def act_new_project(request: Request) -> dict:
    _guard(request)
    data = await _json(request)
    return await _act(lambda conn: projects.create(conn, str(data.get("name") or ""), str(data.get("client") or "")))


from . import center  # noqa: E402 — after the API above, before the page's catch-all route

app.include_router(center.router)


@app.get("/{rest:path}", include_in_schema=False)
def page(rest: str = ""):
    if rest.startswith("api/"):
        raise HTTPException(404)
    f = (DIST / rest).resolve()
    if rest and f.is_file() and DIST.resolve() in f.parents:
        return FileResponse(f)
    index = DIST / "index.html"
    if not index.is_file():
        raise HTTPException(503, "interface pas encore construite (web/: npm run build)")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
