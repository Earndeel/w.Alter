"""When a statement is true — one rule for every writer and reader (audit Memory § 5, 06/12/2026).

Extraction used to put the date the model gave (`until`) in valid_to, whatever the statement was: « Irene's birthday is
14 November » said on 14/11 got valid_to = 14/11 00:00, before its own valid_from, and left current memory at once
(3 166 facts and preferences ended before they started). A date in a statement is not always the end of its truth:

  a state            « elle est à Da Nang », « Monsieur est malade »     → valid_to = the end of the state (its last day),
                                                                         no end known → the state TTL; a state that had
                                                                         already ended when it was said ends then
  a limited rule     « jusqu'au 10/12, ne pas … » (kind constraint)     → valid_to = the end of the rule
  a commitment, plan, decision, goal (lifecycle)                        → attributes.due: a deadline is not the end of
                                                                         the knowledge that describes it (the lifecycle
                                                                         and its follow-up say whether it was kept)
  anything else      an event, a fact, a result, an opinion, a preference → attributes.on: the date the statement is
                                                                         about; it stays true (« elle a eu 36 ans le
                                                                         14/11/2026 » is true forever)

valid_to keeps one meaning: the statement stopped being true (a state over, a rule ended, knowledge replaced).

phase(item, now) is how a reader presents one: "current", "upcoming" (its date is ahead), "past" (an event or a plan
whose date is behind it: true, consultable, never presented as the present situation), "due_passed" (an open
commitment whose deadline passed lately: a follow-up, not an expiry) or "ended" (valid_to reached).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

LIFECYCLE_KINDS = {"goal", "decision", "commitment"}
LIFECYCLE_ACTS = {"goal", "decision", "proposal", "action", "cancel", "plan"}
STATE_ACTS = {"state"}
LIMITED_KINDS = {"constraint"}
CLOSED_STAGES = {"executed", "verified", "done", "cancelled", "abandoned"}
GRACE = timedelta(days=1)          # an event of today is still today's
FOLLOW_UP = timedelta(days=30)     # an open commitment whose deadline passed less than this ago asks « tenu ? »


def _day(v) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.fromisoformat(str(v)[:10]).date()
    except ValueError:
        return None


def _end_of(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc) + timedelta(days=1)


def is_lifecycle(kind: str | None, act: str | None) -> bool:
    return (kind or "") in LIFECYCLE_KINDS or (act or "") in LIFECYCLE_ACTS


def place(*, kind: str | None, act: str | None, at: datetime, until, ttl_days: float | None = None) -> tuple:
    """(valid_to, attributes to add) for a statement said at `at` whose model gave the date `until` (or None)."""
    d = _day(until)
    said = at.date()
    if (act or "") in STATE_ACTS:
        if d is None:
            return (at + timedelta(days=float(ttl_days)) if ttl_days else None), {}
        if d < said:                      # « elle était à Da Nang jusqu'au 10 » said on the 14th: over when said
            return at, {"ended_on": d.isoformat()}
        return _end_of(d), {}
    if d is None:
        return None, {}
    if (kind or "") in LIMITED_KINDS and d >= said:
        return _end_of(d), {}
    if is_lifecycle(kind, act):
        return None, {"due": d.isoformat()}
    return None, {"on": d.isoformat()}


def phase(*, kind: str | None, act: str | None, stage: str | None, attributes: dict | None, valid_to,
          now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    if valid_to is not None and valid_to <= now:
        return "ended"
    a = attributes or {}
    today = now.date()
    due, on = _day(a.get("due")), _day(a.get("on"))
    if due is not None:
        if due >= today:
            return "upcoming" if due > today else "current"
        if (stage or "") not in CLOSED_STAGES and today - due <= FOLLOW_UP:
            return "due_passed"
        return "past"
    if on is not None:
        if on > today:
            return "upcoming"
        return "past" if on < today - GRACE else "current"
    return "current"


def date_of(attributes: dict | None) -> str | None:
    """The date a reader prints in front of a dated statement (« le 14/11/2026 »)."""
    a = attributes or {}
    d = _day(a.get("on") or a.get("due") or a.get("ended_on"))
    return d.strftime("%d/%m/%Y") if d else None


def requalify(*, apply: bool = False, tag: str = "temporal-2026-12-06", limit: int | None = None) -> dict:
    """Existing knowledge put through place(): the items whose valid_to came from the model's `until` (scope until).
    Through the write gate (core.derived_changes, op qualify, tag) → revert(tag) restores every value exactly.
    Dry run by default: counts what would change, by nature."""
    from collections import Counter
    from . import knowledge
    from .db import connection
    out = {"apply": apply, "tag": tag, "by": Counter(), "changed": 0, "unchanged": 0}
    with connection() as conn:
        rows = conn.execute("""select item_id::text, kind, attributes->>'act' act, stage, valid_from, valid_to,
                                      attributes from core.derived_items d
                               where generation = 'g1' and status in ('derived', 'verified') and scope = 'until'
                                 and valid_to is not null and derived_by = 'l3.extract'
                                 and not exists (select 1 from core.derived_changes c where c.item_id = d.item_id
                                                 and c.op = 'qualify' and c.decided_by = 'deterministic:temporal.place')
                               order by valid_from""" + (f" limit {int(limit)}" if limit else "")).fetchall()
        gate = knowledge.Gate(conn, generation="g1", tag=tag, segment=None)
        for r in rows:
            at = r["valid_from"]
            if at is None:
                continue
            # the model's date: the old valid_to (states that were cut at their day's start keep that day)
            vt, extra = place(kind=r["kind"], act=r["act"], at=at, until=r["valid_to"], ttl_days=None)
            a = dict(r["attributes"] or {})
            fields = {}
            if vt != r["valid_to"]:
                fields["valid_to"] = vt
            if extra and any(a.get(k) != v for k, v in extra.items()):
                fields["attributes"] = {**a, **extra, "temporal_fix": "2026-12-06"}
            label = ("state" if r["act"] in STATE_ACTS else "lifecycle" if is_lifecycle(r["kind"], r["act"])
                     else "limited" if r["kind"] in LIMITED_KINDS else "dated")
            if not fields:
                out["unchanged"] += 1
                continue
            out["by"][label] += 1
            if apply:
                res = gate.change(r["item_id"], fields, op="qualify", key=f"{tag}:{r['item_id']}", verdict="enriches",
                                  decided_by="deterministic:temporal.place",
                                  reason="date du modèle requalifiée selon la nature (événement, échéance, état)")
                out["changed"] += res == "applied"
    out["by"] = dict(out["by"])
    return out
