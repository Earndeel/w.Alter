"""Command center (owner request, 2026-12-14): every project in development at a glance, a page per project, missions as
a Kanban, and the live feed of what the agents are doing right now. Read-only views over the board (cards = missions)
and walter-logs (read through its CLI, cloud-safe); nothing here writes."""
from __future__ import annotations

import json
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException

from . import cards, config, db, projects

router = APIRouter()
RECENT_DAYS = 60            # missions counted in a project's progress: active in the last two months
DONE_SHOWN_DAYS = 14        # « Terminé » column of the Kanban
LIVE_FOR = timedelta(minutes=10)
COLUMNS = [("paused", "À lancer · en pause"), ("in_progress", "En cours"), ("waiting_owner", "Attend ton accord"),
           ("done", "Terminé")]
_sync_at: list[float] = [0.0]
_feed_cache: dict[str, tuple[float, list]] = {}
_lock = threading.Lock()


def _q(sql: str, args=()) -> list[dict]:
    with db.pooled() as c:
        return c.execute(sql, args).fetchall()


def _sync_projects() -> None:
    """The project folders are read again at most every 5 minutes (cheap: a directory listing)."""
    with _lock:
        if time.monotonic() - _sync_at[0] < 300:
            return
        _sync_at[0] = time.monotonic()
    try:
        with db.pooled() as c:
            projects.sync(c, config.load().project_roots)
    except Exception:                                    # noqa: BLE001 — the page shows what is already known
        pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def mission_progress(c: dict) -> int | None:
    """Share of the announced steps that are done (a current step counts half); done = 100; no steps = None."""
    if c["status"] == "done":
        return 100
    steps = c.get("steps") or []
    if not steps:
        return None
    score = sum(1 if s.get("state") == "done" else 0.5 if s.get("state") == "current" else 0 for s in steps)
    return round(100 * score / len(steps))


def _cards(where: str, args=()) -> list[dict]:
    from .server import CARD_COLS, _card
    rows = _q(f"select {CARD_COLS} from devboard.cards c where {where} order by c.last_activity_at desc", args)
    out = []
    for r in rows:
        c = _card(r)
        c["progress"] = mission_progress(c)
        out.append(c)
    return out


def _live() -> list[dict]:
    return _q("""select l.session_id, l.runtime, l.at, c.ref, c.title card_title, c.project
                 from devboard.live l left join devboard.cards c on c.id = l.card_id
                 where l.at > now() - %s order by l.at desc""", (LIVE_FOR,))


def _state(cs: list[dict], live_refs: set[str]) -> str:
    if any(c["ref"] in live_refs for c in cs):
        return "live"
    if any(c["status"] == "waiting_owner" for c in cs):
        return "wait"
    if any(c["status"] == "in_progress" and c["last_activity_at"] > _now() - timedelta(days=3) for c in cs):
        return "active"
    return "idle"


def _summary(p: dict, cs: list[dict], live_refs: set[str]) -> dict:
    recent = [c for c in cs if c["status"] != "abandoned"
              and (c["status"] != "done" or c["last_activity_at"] > _now() - timedelta(days=RECENT_DAYS))]
    parts = [c["progress"] if c["progress"] is not None else (100 if c["status"] == "done" else 0) for c in recent]
    waiting = [c for c in cs if c["status"] == "waiting_owner"]
    running = [c for c in cs if c["status"] == "in_progress"]
    head = (waiting or running or [None])[0]
    return {**p, "state": _state(cs, live_refs),
            "progress": round(sum(parts) / len(parts)) if parts else None,
            "counts": {k: sum(c["status"] == k for c in cs) for k in cards.STATUSES},
            "live": sum(c["ref"] in live_refs for c in cs),
            "last_activity_at": max((c["last_activity_at"] for c in cs), default=None),
            "next": {"ref": head["ref"], "title": head["title"], "status": head["status"]} if head else None}


def _projects_with_cards() -> tuple[list[dict], dict[str, list[dict]], set[str]]:
    _sync_projects()
    ps = _q("""select slug, name, client, path, description, origin from devboard.projects
               where removed_at is null or exists (select 1 from devboard.cards c where c.project = slug)""")
    by: dict[str, list[dict]] = {}
    for c in _cards("true"):
        by.setdefault(c.get("project") or "", []).append(c)
    live_refs = {l["ref"] for l in _live() if l["ref"]}
    return ps, by, live_refs


ORDER = {"wait": 0, "live": 1, "active": 2, "idle": 3}


@router.get("/api/projects")
def list_projects() -> dict:
    ps, by, live_refs = _projects_with_cards()
    shown = [_summary(p, by.get(p["slug"], []), live_refs) for p in ps
             if by.get(p["slug"]) or p["origin"] == "owner"]
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    shown.sort(key=lambda s: (ORDER[s["state"]], -(s["last_activity_at"] or epoch).timestamp()))
    others = [{k: p[k] for k in ("slug", "name", "client")} for p in ps
              if not by.get(p["slug"]) and p["origin"] != "owner"]
    lost = by.get("", [])
    live = _live()
    return {"projects": shown, "others": sorted(others, key=lambda p: p["slug"]),
            "unassigned": len([c for c in lost if c["status"] not in ("done", "abandoned")]),
            "totals": {"active": sum(s["state"] != "idle" for s in shown),
                       "waiting": sum(s["counts"]["waiting_owner"] for s in shown),
                       "live": len(live), "open": sum(s["counts"]["in_progress"] + s["counts"]["waiting_owner"]
                                                      + s["counts"]["paused"] for s in shown)},
            "live": live}


@router.get("/api/projects/{slug:path}")
def project_detail(slug: str) -> dict:
    p = _q("select slug, name, client, path, description, origin, created_at from devboard.projects where slug = %s",
           (slug,))
    if not p:
        raise HTTPException(404, "projet inconnu")
    cs = _cards("c.project = %s", (slug,))
    live = [l for l in _live() if l["project"] == slug]
    out = _summary(p[0], cs, {l["ref"] for l in live if l["ref"]})
    out["github"] = projects.git_remote(p[0]["path"])
    out["missions"] = [c for c in cs if c["status"] != "abandoned"]
    out["abandoned"] = sum(c["status"] == "abandoned" for c in cs)
    ids = [r["id"] for r in _q("select id from devboard.cards where project = %s", (slug,))]
    out["activity"] = _q("""select a.at, a.kind, a.text, c.ref, c.title from devboard.activity a
                            join devboard.cards c on c.id = a.card_id where a.card_id = any(%s)
                            order by a.at desc, a.id desc limit 40""", (ids,)) if ids else []
    out["decisions"] = _q("""select distinct d.anchor, d.date, d.title, d.doc_path from devboard.card_links l
                             join devboard.decisions d on d.anchor = l.target
                             where l.kind = 'decision' and l.card_id = any(%s) and d.removed_at is null
                             order by d.date desc limit 12""", (ids,)) if ids else []
    out["live_sessions"] = live
    return out


@router.get("/api/board")
def board(project: str = "") -> list[dict]:
    where, args = "c.status <> 'abandoned'", ()
    if project:
        where, args = where + " and c.project = %s", (project,)
    cs = _cards(where, args)
    names = {r["slug"]: r["name"] for r in _q("select slug, name from devboard.projects")}
    live_refs = {l["ref"] for l in _live() if l["ref"]}
    cols = []
    for key, label in COLUMNS:
        items = [c for c in cs if c["status"] == key
                 and (key != "done" or c["last_activity_at"] > _now() - timedelta(days=DONE_SHOWN_DAYS))]
        for c in items:
            c["project_name"] = names.get(c.get("project") or "", None)
            c["live"] = c["ref"] in live_refs
        cols.append({"key": key, "label": label, "cards": items,
                     "total": sum(c["status"] == key for c in cs)})
    return cols


# ───────────── live feed: the last actions of the agents at work (walter-logs, cloud-safe) ─────────────

def _short_path(p: str) -> str:
    parts = [x for x in str(p).split("/") if x]
    return "/".join(parts[-2:]) if len(parts) > 1 else (parts[0] if parts else p)


def describe(e: dict) -> str | None:
    """One line, in plain French, for an action of an agent; None = not shown. Only what the agent DOES: never the
    words of a conversation (the owner's messages may be personal, like a session's raw title — never shown)."""
    t, tool, text = e.get("type"), e.get("tool") or "", e.get("text") or ""
    if t != "tool/call":
        return None
    try:
        args = json.loads(text) if text.strip().startswith("{") else {}
    except ValueError:
        args = {}
    if not isinstance(args, dict):
        args = {}
    path = args.get("file_path") or args.get("path") or args.get("notebook_path") or ""
    if tool == "Bash":
        return args.get("description") or "Lance une commande"
    if tool in ("Edit", "MultiEdit", "NotebookEdit"):
        return f"Modifie {_short_path(path)}" if path else "Modifie un fichier"
    if tool == "Write":
        return f"Écrit {_short_path(path)}" if path else "Écrit un fichier"
    if tool == "Read":
        return f"Lit {_short_path(path)}" if path else "Lit un fichier"
    if tool in ("Grep", "Glob"):
        return "Cherche dans les fichiers"
    if tool in ("WebSearch", "WebFetch"):
        return "Cherche sur le web"
    if tool in ("Agent", "Task"):
        return "Lance un sous-agent : " + str(args.get("description") or "")[:80]
    if tool.endswith("update_plan"):
        return "Met à jour son plan"
    if tool.endswith("wrap_up"):
        return "Fait le point"
    if tool.startswith("mcp__walter__"):
        return "Consulte Walter (" + tool.removeprefix("mcp__walter__").replace("_", " ") + ")"
    if tool.endswith("show_widget"):
        return "Te montre une maquette"
    if tool.startswith("mcp__"):
        return "Utilise " + tool.split("__")[-1].replace("_", " ")
    return "Utilise " + tool if tool else None


def _session_feed(session_id: str, n: int = 14) -> list[dict]:
    hit = _feed_cache.get(session_id)
    if hit and time.monotonic() - hit[0] < 5:
        return hit[1]
    try:
        out = subprocess.run(["walter-memory", "logs", "timeline", session_id, "--before", "40", "--after", "0",
                              "--cloud-safe", "--json", "--max-chars", "600"],
                             capture_output=True, text=True, timeout=20, check=True).stdout
        events = (json.loads(out) or {}).get("events") or []
    except (OSError, subprocess.SubprocessError, ValueError):
        events = hit[1] if hit else []
        return events
    lines = []
    for e in events:
        what = describe(e)
        if what:
            lines.append({"seq": e.get("seq"), "at": e.get("occurred_at"), "text": what})
    lines = lines[-n:][::-1]
    _feed_cache[session_id] = (time.monotonic(), lines)
    return lines


@router.get("/api/feed")
def feed(project: str = "", ref: str = "") -> list[dict]:
    """The live sessions (of a mission, of a project, or all) with their last actions, newest first."""
    live = _live()
    if ref:
        live = [l for l in live if l["ref"] == ref]
    elif project:
        live = [l for l in live if l["project"] == project]
    return [{"session_id": l["session_id"], "runtime": l["runtime"], "at": l["at"],
             "ref": l["ref"], "card_title": l["card_title"], "project": l["project"],
             "events": _session_feed(l["session_id"])} for l in live[:6]]
