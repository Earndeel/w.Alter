"""What each subscription is worth, and what the next one should be (owner, 2026-12-22: « jouer avec les abonnements »).

For each plan: the tasks one more month of it would buy at every level (route_plan's rule, on the price of a NEW
subscription: a student offer cannot be bought twice), how full its weeks were, its next renewal. A PROPOSAL only: buying
and cancelling stay the owner's. Temporary vendor bonuses are not counted (plan/measure.py). Read-only.

verdict: `add` = first at a level and its weeks are full; `add_if_still_full` = the same, but those weeks were filled
by other models than the ones proposed now: switch first, look again after full weeks; `keep` = first somewhere, or well used; `reserve` = never first
but close enough to be a fallback; `stop` = far behind at every level and mostly unused."""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone

from walter_router.analysis import route_plan

FULL = 95.0            # a week used this far was exhausted
WELL_USED = 60.0
CLOSE = 0.6            # share of the best yield under which a plan is not even a good fallback
WEEKS = 4
SETTLED = timedelta(days=14)   # full weeks say nothing of the tiers' models until those have run this long


def next_renewal(since: str | None, today: date) -> str | None:
    """The next monthly anniversary of the subscription (the last day of a shorter month)."""
    if not since:
        return None
    day, y, m = date.fromisoformat(since).day, today.year, today.month
    while True:
        due = date(y, m, min(day, calendar.monthrange(y, m)[1]))
        if due >= today:
            return due.isoformat()
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def peaks(readings: list[dict], now: datetime, raised=lambda start, end: False) -> list[float]:
    """Highest use of each weekly window that ran to its end, oldest first (one the vendor or the owner reset early says
    nothing about a full week, nor does one under a temporary offer: `raised`)."""
    windows: list[dict] = []
    for r in readings:
        if windows and abs((r["resets_at"] - windows[-1]["end"]).total_seconds()) < 3600:
            windows[-1]["peak"] = max(windows[-1]["peak"], float(r["used_percent"]))
            windows[-1]["last"] = r["read_at"]
        else:
            windows.append({"end": r["resets_at"], "peak": float(r["used_percent"]), "last": r["read_at"]})
    return [w["peak"] for w in windows if w["end"] <= now and w["end"] - w["last"] < timedelta(hours=24)
            and not raised(w["end"] - timedelta(days=7), w["end"])][-WEEKS:]


def advise(points: list[dict], conf: dict, plans: dict[str, dict], pinned: dict[str, str] | None = None,
           settled: bool = True) -> dict:
    """pinned: level -> "model_id/variant" routed today. plans: provider -> {price, buy_price, weeks: [[peaks per account]], accounts}; -> provider -> levels + verdict"""
    levels: dict[str, dict] = {}
    for level, floor in conf["levels"].items():
        pool = [{**p, "per_dollar": round(p["tasks_month"] / plans[p["provider"]]["buy_price"], 1)}
                for p in route_plan.eligible(points, conf, level) if p["provider"] in plans]
        first = route_plan.choose([p for p in pool if p["score"] >= floor["first"]])
        levels[level] = {"first": first, "own": {
            o: first if first and first["provider"] == o else route_plan.choose([p for p in pool if p["provider"] == o])
            for o in plans}}
    out = {}
    for o, plan in plans.items():
        first = [lv for lv, v in levels.items() if v["first"] and v["first"]["provider"] == o]
        close = [lv for lv, v in levels.items() if v["first"] and v["own"][o]
                 and v["own"][o]["per_dollar"] >= CLOSE * v["first"]["per_dollar"]]
        weeks = [w for account in plan["weeks"] for w in account]
        use = sum(weeks) / len(weeks) if weeks else None
        full = sum(w >= FULL for w in weeks)
        verdict = ("add" if first and weeks and full * 2 >= len(weeks) else
                   "keep" if first or (use or 0) >= WELL_USED else "reserve" if close else "stop")
        if verdict == "add" and pinned and (not settled or any(
                pinned.get(lv) != f'{levels[lv]["first"]["model_id"]}/{levels[lv]["first"]["variant"]}' for lv in first)):
            verdict = "add_if_still_full"
        out[o] = {**{k: plan[k] for k in ("accounts", "price", "buy_price")}, "renewals": plan.get("renewals"),
                  "weeks_full": f"{full}/{len(weeks)}", "average_use": None if use is None else round(use),
                  "first_at": first, "verdict": verdict,
                  "tasks_per_new_subscription": {lv: (f'{b["tasks_month"]} · {b["model_id"]}/{b["variant"]} · AA {b["score"]}'
                                                      f' · {b["per_dollar"]} t/$') if (b := v["own"][o]) else None
                                                 for lv, v in levels.items()}}
    return out


def propose(conn, now: datetime | None = None) -> dict:
    from walter_router.analysis import yield_pareto
    from walter_router.plan import promotions, subscriptions
    offers = promotions.load()
    now = now or datetime.now(timezone.utc)
    plans: dict[str, dict] = {}
    for s in subscriptions.load():
        if s.get("retired") or not s.get("route_provider"):
            continue
        p = plans.setdefault(s["route_provider"], {"accounts": [], "weeks": [], "renewals": {}, "price": 0.0,
                                                   "buy_price": float(s.get("list_price_usd_month") or s["price_usd_month"])})
        p["accounts"].append(s["id"])
        p["price"] += float(s["price_usd_month"])
        p["renewals"][s["id"]] = next_renewal(s.get("since"), now.date())
        p["weeks"].append(peaks(conn.execute(
            """select used_percent, resets_at, read_at from models.subscription_usage where sub_id = %s
               and window_name = 'weekly' and source <> 'calibration' and not estimated and resets_at is not null
               and read_at > now() - interval '45 days' order by read_at""", (s["id"],)).fetchall(), now,
            lambda start, end, sub=s["id"]: promotions.raised_between(sub, start, end, offers)))
    pinned = {r["role"]: f'{r["pinned_model_id"]}/{r["pinned_variant"]}' for r in conn.execute(
        "select role, pinned_model_id, pinned_variant from models.preferences where task = 'general'")}
    from walter_router.analysis import knowledge
    moved = max((c["at"] for c in knowledge.load().get("changes") or [] if str(c.get("level", "")).startswith("general/")),
                default=None)
    settled = moved is None or now - datetime.fromisoformat(moved) >= SETTLED
    return {"proposal_only": True, "tiers_changed": moved,
            "plans": advise(yield_pareto.points(conn), route_plan.rules(), plans, pinned, settled)}
