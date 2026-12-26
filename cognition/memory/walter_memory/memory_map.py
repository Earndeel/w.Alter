"""The map of Walter Memory (13/12/2026, documentation lot 2): what the memory holds right now, so an agent — the
engine or an external one (Dot/Astra, Claude Code, Codex) — knows what it can ask before asking.

`module_index("memory", section)` runs `walter-memory map [--section S] --offset N --limit M`. Deterministic: SQL
counts and names, no model, nothing stored. Every entry says how to open it (`open`). Rows are filtered by the
cloud reader's ceiling (`privacy.allowed_classes("cloud_allowed")`), the same rule as memory_view.

Sections: owner, dimensions, people, projects, organizations, places, services, episodes, periods, sources.
Without a section: the list of sections with their size and what to call next."""
from __future__ import annotations

from datetime import datetime, timezone

from .db import connection

SECTIONS = {
    "owner": "views about the owner himself and the computed views (me, now, finances…)",
    "dimensions": "areas of his life (base dimensions, their sub-dimensions)",
    "people": "people Memory understands, most recent first",
    "projects": "projects with current knowledge, largest first (memory_view depth state)",
    "organizations": "organisations (companies, institutions…)",
    "places": "places",
    "services": "services, apps and accounts he uses",
    "episodes": "episodes (a trip, an event…), most recent first",
    "periods": "day / week / month views: available range and key format",
    "sources": "where memories come from: events per source, last event, sync state",
}
ENTITY_KINDS = {"people": "person", "organizations": "organization", "places": "place", "services": "service",
                "episodes": "episode"}
OWNER_COMPUTED = [
    ("me", "who he is and where things stand now (owner + now)"),
    ("now", "place, agenda, open work, freshness of each source"),
    ("owner", "his rules, preferences, goals, decisions in force"),
    ("finances", "money overview, computed on the VM"),
    ("inventaire", "his possessions"),
    ("questions", "open questions about his life"),
]
MAX_LIMIT = 50


def _page(entries: list, offset: int, limit: int) -> dict:
    offset, limit = max(0, int(offset)), max(1, min(int(limit), MAX_LIMIT))
    end = offset + limit
    return {"entries": entries[offset:end], "total": len(entries), "offset": offset,
            "next_offset": end if end < len(entries) else None}


def _short(text: str | None, n: int = 120) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


def _day(x) -> str | None:
    return x.astimezone(timezone.utc).date().isoformat() if isinstance(x, datetime) else (str(x) if x else None)


def _allowed() -> list[str]:
    from .privacy import allowed_classes
    return allowed_classes("cloud_allowed")


# ── sections ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _owner(conn, allowed) -> list[dict]:
    out = [{"key": k, "what": w, "open": f'memory_view(key="{k}")'} for k, w in OWNER_COMPUTED]
    for r in _owner_views(conn, allowed):
        what = "his portrait (who he is, by aspect)" if r["view_key"] == "entity:owner" else f"his {r['kind']}s, consolidated"
        out.append({"key": r["view_key"], "what": what, "updated": _day(r["last_at"]),
                    "open": f'memory_view(key="{r["view_key"]}")'})
    return out


def _owner_views(conn, allowed) -> list[dict]:
    return conn.execute("""select view_key, kind, last_at from views.view where status = 'active'
                           and view_key like '%%:owner' and kind <> 'period' and privacy_class = any(%s)
                           order by view_key""", (allowed,)).fetchall()


def _dimensions(conn) -> list[dict]:
    from . import dimensions as d
    g = d.graph(conn)
    kids: dict[str, list] = {}
    for n, r in g.items():
        if not r["same_as"]:
            for p in r["parents"] or []:
                kids.setdefault(d.resolve(g, p), []).append(n)
    roots = sorted(n for n, r in g.items() if not r["same_as"] and not r["parents"] and r["origin"] == "base")
    out = []
    for n in roots:
        below = d.descendants(g, n) - {n}
        out.append({"dimension": n, "children": sorted(kids.get(n, []))[:12], "below": len(below),
                    "open": f'memory_view(dimension="{n}", entity="owner")'})
    return out


def _entities(conn, kind: str, allowed) -> list[dict]:
    rows = conn.execute("""select view_key, title, last_at from views.view
                           where status = 'active' and generation = 'g1' and kind = %s and privacy_class = any(%s)
                           order by last_at desc nulls last, view_key""", (kind, allowed)).fetchall()
    return [{"name": _short(r["title"]), "key": r["view_key"], "updated": _day(r["last_at"]),
             "open": f'memory_view(key="{r["view_key"]}")'} for r in rows]


def _evidence_counts(conn, entries: list[dict]) -> None:
    """Size of each entry of the page only (counting every view takes over a second)."""
    keys = [e["key"] for e in entries if e.get("key", "").startswith(("entity:", "episode:"))]
    if not keys:
        return
    n = {r["view_key"]: r["n"] for r in conn.execute(
        "select view_key, count(*) n from views.evidence where view_key = any(%s) group by 1", (keys,))}
    for e in entries:
        if e.get("key") in n:
            e["evidence"] = n[e["key"]]


def _projects(conn) -> list[dict]:
    from . import projection
    cat = projection.catalog(conn)
    out = []
    for k, e in sorted(cat.items(), key=lambda kv: (-kv[1]["count"], kv[0])):
        item = {"name": e["name"], "key": k, "items": e["count"],
                "open": f'memory_view(key="{k}", depth="state")'}
        if e.get("parent"):
            item["part_of"] = e["parent"]
        if e.get("children"):
            item["parts"] = e["children"][:8]
        out.append(item)
    return out


def _periods(conn, allowed) -> list[dict]:
    rows = conn.execute("""select split_part(view_key, ':', 2) g, count(*) n,
                                  min(split_part(view_key, ':', 3)) first, max(split_part(view_key, ':', 3)) last
                           from views.view where kind = 'period' and status = 'active' and privacy_class = any(%s)
                           group by 1""", (allowed,)).fetchall()
    fmt = {"day": "period:day:YYYY-MM-DD", "week": "period:week:YYYY-Www", "month": "period:month:YYYY-MM"}
    order = {"day": 0, "week": 1, "month": 2}
    return [{"granularity": r["g"], "views": r["n"], "first": r["first"], "last": r["last"],
             "key_format": fmt.get(r["g"]), "open": f'memory_view(key="{fmt.get(r["g"], "period:…")}")'}
            for r in sorted(rows, key=lambda r: order.get(r["g"], 9))]


def _sources(conn, allowed) -> list[dict]:
    from .ingestion import freshness
    rows = conn.execute("""select source, count(*) n, max(occurred_at) filter (where occurred_at <= now()) last
                           from core.events where privacy_class = any(%s) group by 1 order by 2 desc""",
                        (allowed,)).fetchall()
    fresh = freshness([r["source"] for r in rows], conn=conn)
    out = []
    for r in rows:
        f = fresh.get(r["source"]) or {}
        out.append({"source": r["source"], "events": r["n"], "last_event": _day(r["last"]),
                    "sync": f.get("state", "unknown"), **({"reason": f["reason"]} if f.get("reason") else {}),
                    "open": f'memory_events(source="{r["source"]}")'})
    return out


def section(name: str, *, offset: int = 0, limit: int = 20) -> dict:
    name = (name or "").strip().lower()
    if name not in SECTIONS:
        return {"error": f"unknown section: {name}", "sections": list(SECTIONS)}
    allowed = _allowed()
    with connection() as conn:
        if name == "owner":
            entries = _owner(conn, allowed)
        elif name == "dimensions":
            entries = _dimensions(conn)
        elif name == "projects":
            entries = _projects(conn)
        elif name == "periods":
            entries = _periods(conn, allowed)
        elif name == "sources":
            entries = _sources(conn, allowed)
        else:
            entries = _entities(conn, ENTITY_KINDS[name], allowed)
        page = _page(entries, offset, limit)
        if name in ENTITY_KINDS:
            _evidence_counts(conn, page["entries"])
    return {"section": name, "about": SECTIONS[name], **page}


def overview() -> dict:
    """The sections with their size: one cheap query each, so the first call of an agent costs nothing."""
    allowed = _allowed()
    with connection() as conn:
        kinds = {r["kind"]: r["n"] for r in conn.execute(
            """select kind, count(*) n from views.view where status = 'active' and generation = 'g1'
               and privacy_class = any(%s) group by 1""", (allowed,))}
        from . import dimensions as d, projection
        g = d.graph(conn)
        base = sum(1 for r in g.values() if not r["same_as"] and not r["parents"] and r["origin"] == "base")
        projects = len(projection.catalog(conn))
        sources = conn.execute("select count(distinct source) n from core.events").fetchone()["n"]
        owner = len(OWNER_COMPUTED) + len(_owner_views(conn, allowed))
    size = {"owner": owner,
            "dimensions": base, "projects": projects, "periods": kinds.get("period", 0), "sources": sources,
            **{s: kinds.get(k, 0) for s, k in ENTITY_KINDS.items()}}
    return {"module": "memory", "sections": [{"section": s, "about": a, "size": size.get(s, 0),
                                              "open": f'module_index("memory", "{s}")'} for s, a in SECTIONS.items()],
            "then": "each entry gives its `open` call; recipes per kind of question: module_guide(\"memory\", depth=\"D3\")"}
