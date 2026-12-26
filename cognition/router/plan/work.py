"""What became of each work of Walter Engine (docs/PLAN.md, lot 1, 2026-12-22): the bus event `turn.ended` → one row
per work in models.work_results. A work = an owner's turn, its sub-agents, and the wake turns that continue it.

Read by event id, so a burst, a replay or a stopped consumer loses and doubles nothing. Events written before the
engine named the work (`root_run_id`) are left out: nothing is guessed.
"""
from __future__ import annotations

UNSERVED = ("http", "transport")      # no model answered: says nothing of the model that was asked
OVERLAP = 500                         # event ids read again: one written late may carry a lower id (counted once anyway)


def record(conn, event: dict) -> bool:
    """One `turn.ended` event {id, at, payload}; True when it counted."""
    p = event.get("payload") or {}
    run, root = p.get("run_id"), p.get("root_run_id")
    if not run or not root:
        return False
    for key, column in (("redoes", "redone"), ("corrects", "corrected")):     # said of an earlier work
        if p.get(key):
            conn.execute(f"update models.work_results set {column} = true where root_run_id = %s", (p[key],))
    if p.get("depth"):
        return False                  # a sub-agent's turn: its calls carry the work's id, its result is its parent's
    lv = [v if v in ("L1", "L2", "L3") else None for v in (p.get("level_first"), p.get("level_last"))]
    n = [int(p.get(k) or 0) for k in ("raises", "subagents", "steps", "tool_calls", "tool_errors")]
    done = conn.execute(
        """insert into models.work_results as w (root_run_id, last_event_id, ended_at, channel, level_first, level_last,
               chosen, raises, subagents, steps, tool_calls, tool_errors, outcome, why)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           on conflict (root_run_id) do update set last_event_id = excluded.last_event_id, ended_at = excluded.ended_at,
               level_last = coalesce(excluded.level_last, w.level_last), raises = w.raises + excluded.raises,
               subagents = w.subagents + excluded.subagents, steps = w.steps + excluded.steps,
               tool_calls = w.tool_calls + excluded.tool_calls, tool_errors = w.tool_errors + excluded.tool_errors,
               outcome = excluded.outcome, why = excluded.why
           where w.last_event_id < excluded.last_event_id
           returning 1""",
        (root, event["id"], event["at"], p.get("channel"), *lv, p.get("tier_by") == "chosen", *n,
         str(p.get("outcome") or "unknown"), p.get("why"))).fetchone()
    return bool(done)


def sync(conn, limit: int = 5000) -> int:
    """Every `turn.ended` of the engine not read yet, in order."""
    last = conn.execute("select coalesce(max(last_event_id), 0) n from models.work_results").fetchone()["n"]
    rows = conn.execute("""select id, at, payload from bus.events where type = 'turn.ended' and id > %s
                           and payload ? 'root_run_id' order by id limit %s""", (last - OVERLAP, limit)).fetchall()
    return sum(record(conn, r) for r in rows)


def verdict(row: dict) -> str:
    """ok | failed | unserved (no model answered) | open (cancelled by the owner, or unknown)."""
    if row["redone"] or row["corrected"]:
        return "failed"
    if row["outcome"] == "ok":
        return "ok"
    if row["outcome"] == "failed":
        return "unserved" if row["why"] in UNSERVED else "failed"
    return "open"
