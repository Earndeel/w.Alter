"""What the skills were actually used for: (message, previous turn, skills opened, skills opened earlier in the session)
from walter_logs, every runtime that reports skill reads. This is the learner's raw material (learned triggers, usage
prior, fusion training). Same extraction as bench/build_dataset.py, without the benchmark split.
"""
from __future__ import annotations

import json
from datetime import datetime

from walter_memory.db import connect

from .registry import qid as _qid

HUMAN_PLATFORMS = ("desktop", "tui", "cli", "telegram", "voice-router")
SKILL_TOOLS = ("skill_view", "mcp__walter__skill_read", "walter_skill_read", "skill_read", "skills_read", "Skill")
SEARCH_TOOLS = ("mcp__walter__skills_search", "walter_skill_search", "skills_search", "skills_list",
                "mcp__walter__skills_index", "skills_index")
ERROR_MARKERS = ("Traceback", "Error:", "error:", "FAILED", "failed", "[exit code:", "Exception")


def cases(aliases: dict[str, str], since: str | None = None, negatives: bool = False) -> list[dict]:
    """aliases: any name a runtime may use (dir name, frontmatter name) -> store name."""
    conn = connect()
    rows = conn.execute(
        """select e.session_id, e.seq, e.type, e.occurred_at, e.tool, e.text, e.privacy_class
           from walter_logs.events e join walter_logs.sessions s using (session_id)
           where (s.runtime <> 'hermes' or s.platform = any(%s))
             and (%s::timestamptz is null or e.occurred_at >= %s::timestamptz)
             and (e.type in ('user/message', 'assistant/message') or (e.type = 'tool/call' and e.tool = any(%s)))
           order by e.session_id, e.seq""", (list(HUMAN_PLATFORMS), since, since, list(SKILL_TOOLS))).fetchall()
    out, cur = [], None
    prev_user, prev_assistant, prev_session, turn, opened = "", "", None, 0, {}
    for r in rows:
        if r["session_id"] != prev_session:
            prev_user, prev_assistant, prev_session, turn, opened = "", "", r["session_id"], 0, {}
        if r["type"] == "assistant/message":
            prev_assistant = (r["text"] or prev_assistant).strip()
            continue
        if r["type"] == "user/message":
            if cur is not None and cur["session_id"] == r["session_id"]:
                prev_user = cur["query"]
            cur = {"session_id": r["session_id"], "ts": r["occurred_at"].timestamp(), "id": f"{r['session_id']}#{r['seq']}",
                   "privacy_class": r["privacy_class"], "query": (r["text"] or "").strip()[:1500], "gold": [],
                   "ctx": f"{prev_user[-400:]}\n{prev_assistant[-300:]}".strip(),
                   "session_skills": {n: turn - t for n, t in opened.items()}}
            turn += 1
            prev_assistant = ""
            out.append(cur)
            continue
        if cur is None or cur["session_id"] != r["session_id"]:
            continue
        try:
            args = json.loads(r["text"] or "{}")
        except json.JSONDecodeError:
            continue
        if args.get("file_path"):
            continue
        name = aliases.get(str(args.get("name", "")).strip())
        if name:
            if name not in cur["gold"]:
                cur["gold"].append(name)
            opened[name] = turn
    keep, seen = [], set()
    for c in out:
        q = c["query"]
        if (not c["gold"] and not negatives) or q.startswith("/") or len(q.split()) < 3 \
                or q.startswith(("[System", "[SYSTEM", "<system")):
            continue
        key = _qid(q)  # same key as the benchmark and every label
        if key in seen:
            continue
        seen.add(key)
        c["qid"] = key
        keep.append(c)
    return keep


def session_history(session_id: str, aliases: dict[str, str]) -> dict[str, int]:
    """Skills read earlier in a live session (any runtime): name -> turns ago (0 = previous turn)."""
    from .registry import db
    with db() as conn:  # pooled + circuit breaker: called on every live request
        rows = conn.execute(
            """select e.type, e.text from walter_logs.events e
               where e.session_id = %s and (e.type = 'user/message' or (e.type = 'tool/call' and e.tool = any(%s)))
               order by e.seq""", (session_id, list(SKILL_TOOLS))).fetchall()
    turn, opened = 0, {}
    for r in rows:
        if r["type"] == "user/message":
            turn += 1
            continue
        try:
            name = aliases.get(str(json.loads(r["text"] or "{}").get("name", "")).strip())
        except json.JSONDecodeError:
            continue
        if name:
            opened[name] = turn
    return {n: max(0, turn - t) for n, t in opened.items()}


def now_ts() -> float:
    return datetime.now().timestamp()


def reads_after(session_id: str, since, until, aliases: dict[str, str]) -> tuple[list[str], list[str]]:
    """(skills opened, searches made) by the agent in a session between two instants — the implicit feedback."""
    from .registry import db
    opened, searched = [], []
    with db() as conn:
        rows = conn.execute(
            """select tool, text from walter_logs.events where session_id = %s and type = 'tool/call'
               and occurred_at >= %s and occurred_at < %s and tool = any(%s) order by seq""",
            (session_id, since, until, list(SKILL_TOOLS + SEARCH_TOOLS))).fetchall()
        direct = conn.execute(
            """select name from skills.reads where session_id = %s and at >= %s and at < %s order by at""",
            (session_id, since, until)).fetchall()
    for r in rows:
        try:
            a = json.loads(r["text"] or "{}")
        except json.JSONDecodeError:
            continue
        if r["tool"] in SEARCH_TOOLS:
            searched.append(str(a.get("query") or a.get("domain") or a.get("category") or ""))
        elif not a.get("file_path"):
            n = aliases.get(str(a.get("name") or a.get("skill") or "").strip())
            if n and n not in opened:
                opened.append(n)
    for r in direct:
        n = aliases.get(str(r["name"] or "").strip())
        if n and n not in opened:
            opened.append(n)
    return opened, searched


def _is_failed_result(row: dict) -> bool:
    status = row.get("status")
    if status not in (None, "ok"):
        return True
    txt = (row.get("text") or "")[:2000]
    return any(m in txt for m in ERROR_MARKERS)


def _compute_outcome(events: list[dict]) -> dict:
    """Summarize turn/run outcome around skill reads: errors before vs after first read and clean completion."""
    first_read_idx = next((i for i, e in enumerate(events) if e.get("type") == "tool/call"
                           and e.get("tool") in SKILL_TOOLS), None)
    errors_before = 0
    errors_after = 0
    tool_calls = 0
    last_assistant_idx = -1
    last_error_idx = -1
    for i, e in enumerate(events):
        typ = e.get("type")
        if typ == "tool/call":
            tool_calls += 1
        elif typ == "tool/result" and _is_failed_result(e):
            last_error_idx = i
            if first_read_idx is None or i < first_read_idx:
                errors_before += 1
            else:
                errors_after += 1
        elif typ == "assistant/message":
            last_assistant_idx = i
    completed = last_assistant_idx > (first_read_idx if first_read_idx is not None else -1) and last_assistant_idx > last_error_idx
    return {
        "errors_before": errors_before,
        "errors_after": errors_after,
        "error_reduced": bool(errors_before > 0 and errors_after < errors_before),
        "completed": completed,
        "tool_calls": tool_calls,
    }


def turn_outcome(session_id: str, since, until) -> dict:
    """Inspect walter_logs events in [since, until) for a session to correlate skill reads with error reduction."""
    from .registry import db
    try:
        with db() as conn:
            rows = conn.execute(
                """select type, tool, status, text from walter_logs.events
                   where session_id = %s and occurred_at >= %s and occurred_at < %s
                     and type in ('tool/call', 'tool/result', 'assistant/message')
                   order by seq""",
                (session_id, since, until)).fetchall()
        return _compute_outcome([dict(r) for r in rows])
    except Exception:
        return {}


def on_demand_turns(aliases: dict[str, str], since: str | None = None,
                    session_ids: list[str] | None = None) -> list[dict]:
    """Extract on-demand (user message -> skill discovery/reads -> turn outcome) turns directly from walter_logs.

    Captures sessions that call skills_search/skills_index/skill_read natively via MCP without hitting /v1/expose.
    """
    from .registry import db
    with db() as conn:
        if session_ids:
            sids = [r["session_id"] for r in conn.execute(
                """select distinct session_id from walter_logs.events
                   where type = 'tool/call' and tool = any(%s) and session_id = any(%s)""",
                (list(SKILL_TOOLS), list(session_ids))).fetchall()]
        else:
            sids = [r["session_id"] for r in conn.execute(
                """select distinct session_id from walter_logs.events
                   where type = 'tool/call' and tool = any(%s)
                     and occurred_at > %s and occurred_at < now() - interval '20 minutes'""",
                (list(SKILL_TOOLS), since)).fetchall()]
        if not sids:
            return []
        rows = conn.execute(
            """select e.session_id, s.runtime, e.seq, e.occurred_at, e.type, e.tool, e.status, e.text
               from walter_logs.events e join walter_logs.sessions s using (session_id)
               where e.session_id = any(%s)
                 and e.type in ('user/message', 'assistant/message', 'tool/call', 'tool/result')
                 and (%s::timestamptz is null or e.occurred_at >= %s::timestamptz - interval '1 hour')
               order by e.session_id, e.seq""",
            (sids, since, since)).fetchall()
    turns: list[dict] = []
    cur: dict | None = None
    cur_events: list[dict] = []

    since_dt = datetime.fromisoformat(since) if since else None

    def flush():
        if not cur or not cur["opened"]:
            return
        q = cur["query"]
        if q.startswith("/") or len(q.split()) < 3 or q.startswith(("[System", "[SYSTEM", "<system", "[ASYNC DELEGATION", "<task-notification")):
            return
        if not session_ids and since_dt is not None and cur["at"] <= since_dt:
            return
        turns.append({
            "session_id": cur["session_id"],
            "runtime": cur["runtime"],
            "at": cur["at"],
            "query_sha": _qid(q),
            "opened": cur["opened"],
            "searched": cur["searched"],
            "outcome": _compute_outcome(cur_events),
        })

    for r in rows:
        if r["type"] == "user/message":
            flush()
            cur = {"session_id": r["session_id"], "runtime": r["runtime"], "at": r["occurred_at"],
                   "query": (r["text"] or "").strip()[:1500], "opened": [], "searched": []}
            cur_events = []
            continue
        if cur is None or cur["session_id"] != r["session_id"]:
            continue
        cur_events.append(dict(r))
        if r["type"] == "tool/call" and r["tool"] in (SKILL_TOOLS + SEARCH_TOOLS):
            try:
                a = json.loads(r["text"] or "{}")
            except json.JSONDecodeError:
                continue
            if r["tool"] in SEARCH_TOOLS:
                cur["searched"].append(str(a.get("query") or a.get("domain") or a.get("category") or ""))
            elif not a.get("file_path"):
                n = aliases.get(str(a.get("name") or a.get("skill") or "").strip())
                if n and n not in cur["opened"]:
                    cur["opened"].append(n)
    flush()
    return turns


def edit_evidence(skill: str, max_messages: int = 4) -> dict:
    """The most recent agent session that changed a skill (skill_manage / write door): its id and Monsieur's last
    requests in that session (masked) — the evidence that a change was asked for."""
    from walter_memory.logs import mask
    from .registry import db
    with db() as conn:
        row = conn.execute(
            """select session_id, seq from walter_logs.events where type = 'tool/call' and tool = 'skill_manage'
               and text like %s order by occurred_at desc limit 1""", (f'%"{skill}"%',)).fetchone()
        if not row:
            return {}
        msgs = conn.execute("""select text from walter_logs.events where session_id = %s and type = 'user/message'
                               and seq < %s order by seq desc limit %s""",
                            (row["session_id"], row["seq"], max_messages)).fetchall()
    return {"session_id": row["session_id"],
            "requests": [mask(m["text"] or "")[:800] for m in reversed(msgs)]}
