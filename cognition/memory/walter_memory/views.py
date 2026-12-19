"""Memory views: what Memory keeps built (understandings, episodes, periods), read at the depth a caller needs.

Contract (walter-context MemoryViewQuery v1): read({"depth", "key" | "domain", "horizon", "max_tokens", "max_age_s",
"privacy"}) -> {key, version, depth, content, built_at, watermark, stale, sources, deeper, views?}.
A thread a message may belong to is the understanding of what it is about — a project, a component, a person, a followed
subject (03/12/2026: no longer projects alone) — or an owner's objective: its thread id is `subject:<entity id>`, the same
view as `entity:<entity id>`, from any session.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

SHORTLIST = 5
AWAKE = timedelta(days=30)          # what is idle longer is not a candidate (it wakes when named or searched for)
THREAD_KINDS = ("project", "service", "subject", "person", "organization", "group")      # a place is not a thread of work

NOISE = re.compile(r"^\s*(<system-reminder>|<cross-session-message|Another Claude session sent|<side-sessions-event>|"
                   r"<ci-monitor-event>|<task-notification>|# AGENTS\.md instructions|<environment_context>|"
                   r"\[Image:|<command-|<local-command|Caveat: The messages below|This session is being continued|"
                   r"The following is the Codex agent history|Base directory for this skill:|Task \(from the session|"
                   r"Background \(from the session|\[Cross-session idle notice\]|I hit my usage limit|Try again\s*$|"
                   r"\[SYSTEM NOTIFICATION|\[Subagent hand-back\])", re.S)
INJECTED = re.compile(r"<(memory-context|walter-context|system-reminder)>.*?</\1>|"
                      r"<external_codex_apps_open_page>.*?</external_codex_apps_open_page>", re.S)


def _now() -> datetime:
    return datetime.now(timezone.utc)


TEST_CWD = ("/tmp/walter-scenario-", "/tmp/walter-lab-", "/tmp/dsh-probe")


def is_test_session(session_id: str, cwd: str = "") -> bool:
    """Bench and Lab runs (walter-scenario, walter-lab, probes) are not the owner's activity: no subject from them
    (2026-10-28: the DSH context trials had created 17 subjects out of their own test questions)."""
    return "/scenario-" in session_id or any(cwd.startswith(p) for p in TEST_CWD)


def _current(conn, key: str, depth: str) -> dict | None:
    return conn.execute("""select * from views.version where view_key = %s and depth = %s
                           order by version desc limit 1""", (key, depth)).fetchone()


def key_of(key: str) -> str:
    """The view a key names: subject:<entity id> (a thread of work) is that entity's understanding."""
    k = (key or "").removeprefix("g1:").removesuffix(":local")
    return "entity:" + k.partition(":")[2] if re.fullmatch(r"subject:[0-9a-f]{8}-[0-9a-f-]{27}", k) else key


def candidates(conn, message: str, at: datetime, embed, limit: int = SHORTLIST) -> list[dict]:
    """What is understood and alive lately, closest to the message first (local embeddings)."""
    from .search import vec
    v = vec(embed([message[:1500]])[0])
    return [dict(r) for r in conn.execute("""
        select 'subject:' || v.entity_ids[1]::text view_key, v.title, v.last_at, 1 - (v.embedding <=> %s::vector) as sim
        from views.view v join core.entities e on e.entity_id = v.entity_ids[1]
        where v.status = 'active' and v.generation = 'g1' and v.kind = any(%s) and v.view_key like 'entity:%%'
          and v.embedding is not null and v.last_at >= %s and v.last_at <= %s + interval '1 day' and e.status = 'active'
          and coalesce(e.attributes->>'kind', '') <> 'umbrella'
        order by v.embedding <=> %s::vector limit %s""", (v, list(THREAD_KINDS), at - AWAKE, at, v, limit)).fetchall()]


def _card(conn, key: str) -> dict:
    """What a thread is about, in a few words (the understanding's first points)."""
    from . import understanding
    u = understanding.current(conn, key_of(key))
    if not u:
        return {}
    return {"title": u["title"], "state": " ".join(p["text"] for p in u["points"][:2])[:240],
            "last": next((p["text"] for p in u["points"] if p.get("change") in ("new", "revised")), "")[:160]}


DEPTHS = ("index", "overview", "synthesis", "details", "sources")
PRIVACY_RANK = {"cloud_allowed": 0, "redacted_cloud": 1, "local_only": 2}


def _tokens(text: str) -> int:
    return len(text) // 4 + 1


def read_derived(item_id: str, *, privacy: str = "cloud_allowed") -> dict:
    """One knowledge item by the `derived:<id>` reference memory_search returns (lot 3e: no read took it before):
    its text, kind, stage and status, validity, and the canonical evidence it is built from (event ids for
    memory_events, object ids for vault_get). A cloud reader gets it only if memory_search could have shown it: the
    same canonical check (privacy of the item AND of all its provenance, generation, quarantine, currency), with
    credentials masked; otherwise the answer is that there is no such item, nothing more."""
    import re as _re
    from .db import connection
    if not _re.fullmatch(r"[0-9a-fA-F-]{36}", str(item_id or "")):
        return {"error": "invalid_request", "message": "derived:<uuid> expected (the typed_ref of memory_search)"}
    with connection() as conn:
        d = conn.execute("""select item_id::text as ref_id, kind as label, content as text, status, stage, epistemic,
                                   confidence, valid_from, valid_to, created_at, generation, privacy_class,
                                   source_event_ids, source_object_ids, derived_by as source
                            from core.derived_items where item_id = %s::uuid""", (item_id,)).fetchone()
        if not d:
            return {"error": f"no knowledge item derived:{item_id}"}
        row = {**d, "kind": "derived"}
        if privacy != "local_only":
            from .read_policy import filter_cloud_rows
            kept = filter_cloud_rows(conn, [row])
            if not kept:
                return {"error": f"no knowledge item derived:{item_id}"}
            row = kept[0]
    return {"typed_ref": f"derived:{row['ref_id']}", "kind": row["label"], "text": row["text"], "status": row["status"],
            "stage": row.get("stage"), "epistemic": row.get("epistemic"), "confidence": row.get("confidence"),
            "valid_from": row.get("valid_from"), "valid_to": row.get("valid_to"), "generation": row.get("generation"),
            "derived_by": row.get("source"),
            "evidence": [f"event:{e}" for e in row.get("source_event_ids") or []]
                        + [f"object:{o}" for o in row.get("source_object_ids") or []]}


def read(q: dict) -> dict:
    from .db import connection
    depth = q.get("depth")
    from . import finances, inventory
    k = (q.get("key") or "").strip().lower()
    if k in (*finances.VIEW_KEYS, *inventory.KEYS, "questions", "questions:owner", "entretien", "interview") or k.startswith("tranche:"):
        depth = "state"                       # computed on read whatever the depth asked (04/12: the engine asked overview)
    if depth == "state":                      # current-state projection (PROJECTIONS.md, P1): a read, nothing stored
        from . import projection
        return projection.read(q) if q.get("key") else {"error": "depth state needs a key (project:…, owner, now, me or person:…)"}
    if depth not in DEPTHS or not (q.get("key") or q.get("domain")):
        return {"error": "depth in index|overview|synthesis|details|sources|state and a key or a domain"}
    max_tokens = int(q.get("max_tokens") or 800)
    from .privacy import cloud_ceiling
    asked = q.get("privacy") or "cloud_allowed"
    allowed = PRIVACY_RANK.get(cloud_ceiling() if asked == "cloud_allowed" else asked, 0)
    from .generations import read_set
    gens = read_set(bool(q.get("history")))      # memory generations (P1.0): None = no filter
    with connection() as conn:
        if q.get("key"):
            q = {**q, "key": key_of(q["key"])}
            view = conn.execute("select * from views.view where view_key = %s", (q["key"],)).fetchone()
            if view and view["status"] == "retired" and view["merged_into"]:   # a dimension folded into another (05/12)
                merged_from, q = q["key"], {**q, "key": view["merged_into"]}
                view = conn.execute("select * from views.view where view_key = %s", (q["key"],)).fetchone()
            else:
                merged_from = None
            if not view and q["key"].startswith("project:"):   # 13/12/2026: Dot asked depth details and got « no view »
                return {"error": f"{q['key']} is a project: read it with depth=\"state\" (at=YYYY-MM-DD for a past "
                                 "date); its sources: memory_search or memory_events"}
            if not view or PRIVACY_RANK[view["privacy_class"]] > allowed or (gens is not None and view["generation"] not in gens) \
                    or (view["status"] == "shadow" and not q.get("shadow")):
                return {"error": f"no view {q['key']}"}
            if depth == "sources" and view["generation"] == "g1":     # V1: what the view is built from (views.evidence)
                ev = conn.execute("""select x.ref_kind, x.ref_id, x.role, x.privacy_class, d.kind, d.content,
                                            coalesce(d.valid_from, d.created_at) at, d.source_event_ids
                                     from views.evidence x left join core.derived_items d
                                       on x.ref_kind = 'derived' and d.item_id::text = x.ref_id
                                     where x.view_key = %s order by at nulls last limit %s""",
                                  (q["key"], max(1, max_tokens // 40))).fetchall()
                srcs = []
                for r in ev:
                    if PRIVACY_RANK[r["privacy_class"]] > allowed:
                        continue
                    srcs.append({"kind": r["ref_kind"], "ref": r["ref_id"], "role": r["role"], "item_kind": r["kind"],
                                 "at": r["at"], "text": (r["content"] or "")[:300] or None,
                                 "events": [str(e) for e in (r["source_event_ids"] or [])[:5]]})
                return {"key": q["key"], "depth": "sources", "version": None, "content": None, "built_at": None,
                        "watermark": None, "stale": False, "sources": srcs, "deeper": [],
                        "note": "originals: memory_events (event ids) ; a sub-view: memory_view(ref)"}
            row = _current(conn, q["key"], depth)
            served = depth
            if row is None and depth in ("synthesis", "details"):
                row, served = _current(conn, q["key"], "overview"), "overview"
            if row is None:
                return {"error": f"{q['key']}: no {depth} yet"}
            stale = bool(row["stale_since"])
            if q.get("max_age_s") is not None and row["built_at"] < _now() - timedelta(seconds=int(q["max_age_s"])):
                stale = True
            content = row["content"]
            if _tokens(content) > max_tokens:
                content = content[: max_tokens * 4] + " …"
            return {"key": q["key"], "depth": served, "requested_depth": depth, "version": row["version"],
                    "content": content, "built_at": row["built_at"], "watermark": row["watermark"], "stale": stale,
                    "sources": row["source_refs"], "deeper": [d for d in DEPTHS[DEPTHS.index(served) + 1:]],
                    **({"merged_from": merged_from} if merged_from else {})}
        # by domain: the index lines of its active views, most recent first, within the token budget
        horizon_since = {"instant": timedelta(hours=6), "day": timedelta(days=1), "medium": timedelta(days=30),
                         "long": timedelta(days=365)}.get(q.get("horizon") or "", None)
        rows = conn.execute("""select case when v.kind = 'project' then replace(v.view_key, 'entity:', 'subject:')
                                           else v.view_key end view_key, v.last_at, v.privacy_class, x.content
                               from views.view v join lateral (select content from views.version
                                    where view_key = v.view_key and depth = 'index' order by version desc limit 1) x on true
                               where v.domain = %s and v.status = 'active' and (%s::timestamptz is null or v.last_at >= %s)
                                 and (%s::text[] is null or v.generation = any(%s::text[]))
                               order by v.last_at desc limit 200""",
                            (q["domain"], _now() - horizon_since if horizon_since else None,
                             _now() - horizon_since if horizon_since else None, gens, gens)).fetchall()
        lines, used = [], 0
        for r in rows:
            if PRIVACY_RANK[r["privacy_class"]] > allowed:
                continue
            line = f"- {r['view_key']} · {r['content']} · {r['last_at']:%d/%m %H:%M}"
            if used + _tokens(line) > max_tokens:
                break
            lines.append(line)
            used += _tokens(line)
        return {"domain": q["domain"], "horizon": q.get("horizon"), "depth": "index", "content": "\n".join(lines),
                "views": [r["view_key"] for r in rows[:len(lines)]], "stale": False,
                "deeper": ["overview", "synthesis", "details", "sources"]}


# ── candidates for a new message (walter-context preflight, step D) ─────────────────────────────────────────────────
def _named(conn, message: str, rows: list[dict]) -> list[dict]:
    """The projects and parts the message names come first, whatever the words around them."""
    if not (message or "").strip():
        return rows
    from . import entities
    ids = [x["entity_id"] for x in entities.anchors(message)]
    have = {r["view_key"]: r for r in rows}
    more = [dict(r) | {"sim": None} for r in conn.execute(
        """select 'subject:' || entity_ids[1]::text view_key, title, last_at from views.view where view_key = any(%s)
             and status = 'active' and generation = 'g1'""", ([f"entity:{i}" for i in ids],))]
    first = [have.get(r["view_key"], r) for r in more]
    return first + [r for r in rows if r["view_key"] not in {x["view_key"] for x in first}]


def subject_candidates(message: str, session_id: str | None = None, at: datetime | None = None,
                       limit: int = SHORTLIST, embed=None) -> dict:
    """The threads a new owner message may belong to, as cards: what is understood, closest first, then the owner's active
    objectives (`runs.objective_candidates`), plus the thread the session's last exchange went to ('waiting').
    Local embeddings only: nothing leaves the VM here."""
    from .db import connection
    if embed is None:
        from .search import embed
    at = at or _now()
    try:        # the owner's active objectives are threads too (Run Plane, A3): a task is found from any session
        from . import runs
        tasks = runs.objective_candidates(message, session_id, at, embed)
    except Exception:  # noqa: BLE001 — the subjects alone
        tasks = {"candidates": [], "waiting": None, "waiting_age_s": None}
    with connection() as conn:
        rows = candidates(conn, message, at, embed, limit) if message else []
        rows = _named(conn, message, rows)[:limit]
        # the thread the session's last exchange went to: the one the Run Plane recorded for its last run
        waiting, age = tasks["waiting"], tasks["waiting_age_s"]
        if waiting and all(r["view_key"] != waiting for r in rows):         # proposed even when not close in words
            row = conn.execute("select title, last_at from views.view where view_key = %s", (key_of(waiting),)).fetchone()
            if row:
                rows = [*rows[:max(0, limit - 1)], {**row, "view_key": waiting, "sim": None}]
        cards = [{"id": r["view_key"], "title": r["title"], **_card(conn, r["view_key"]),
                  "hours_since_last": round((at - r["last_at"]).total_seconds() / 3600, 1),
                  "similarity": round(float(r["sim"]), 3) if r.get("sim") is not None else None} for r in rows]
    seen = {c["id"] for c in cards}
    carried = {c["id"]: c for c in tasks["candidates"]}
    for c in cards:         # a subject that carries an open or suspended task says so on its card: the preflight can
        t = carried.get(c["id"])        # then tell a resumption from a new request, from any session or interface
        if t:
            c["task"] = f"{t['state']} — {t['objective']}"[:400]
    return {"candidates": [*cards, *(c for c in tasks["candidates"] if c["id"] not in seen)],
            "waiting": waiting, "waiting_age_s": age}
