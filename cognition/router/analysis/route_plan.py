"""Proposed order of subscription routes per level (owner, 2026-12-22). A PROPOSAL: nothing here changes a route.

The rule, in the owner's words: use the best model first and to the end, then fall back.
- Each level has a floor for its first model (a level must be clearly above the one below) and one for its fallbacks.
- Among the models above the floor: the cheapest; a smarter one whose yield is within SAME_PRICE of it wins (that gap is
  the error of our quota measurement), and a gain under SAME_SCORE is no gain.
- Each fallback is another subscription's best model by the same rule: a fallback on the same quota would stop with it.
- A quota about to be lost (`surplus`) goes first, for background work only. Paid routes stay last (serve/execution.py).
- A model never judged by our benchmark is not proposed but listed in `to_test`; one clearly weaker there is left out.
Floors and the owner's own vetoes: instance file router/route_rules.json."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from walter_router import instance

RULES = {"levels": {"L1": {"first": 35.0, "fallback": 35.0}, "L2": {"first": 50.0, "fallback": 50.0},
                    "L3": {"first": 60.0, "fallback": 56.0}},   # AA index v5.1; to be rescaled at an AA version change
         "avoid": []}    # [{"level", "model_id", "variant", "why"}]: a blind test of the owner outranks the figures
SAME_PRICE = 0.8         # yields within 20 % of each other are the same price
SAME_SCORE = 1.0
SURPLUS_HOURS = 36       # a weekly window ending within this ...
SURPLUS_LEFT = 25.0      # ... with at least this share unused is about to be lost
SESSION_MAX = 80.0       # a full five-hour window cannot absorb it
BENCH_MIN = 10           # answers before our benchmark can qualify or exclude a model
BENCH_GAP = 0.2          # share of questions below the best of the level


def rules() -> dict:
    path = instance.config_path("route_rules.json")
    return {**RULES, **(json.loads(path.read_text()) if path.exists() else {})}


def choose(pool: list[dict]) -> dict | None:
    """The cheapest, or the smartest of those that cost the same."""
    if not pool:
        return None
    limit = SAME_PRICE * max(p["per_dollar"] for p in pool)
    same = [p for p in pool if p["per_dollar"] >= limit]
    top = max(p["score"] for p in same)
    return max((p for p in same if p["score"] >= top - SAME_SCORE), key=lambda p: p["per_dollar"])


def surplus(sub: dict, now: datetime | None = None) -> bool:
    """sub: {weekly_used, session_used, resets_at}"""
    now = now or datetime.now(timezone.utc)
    if sub.get("resets_at") is None or sub.get("weekly_used") is None:
        return False
    hours = (sub["resets_at"] - now).total_seconds() / 3600
    return 0 < hours <= SURPLUS_HOURS and 100 - float(sub["weekly_used"]) >= SURPLUS_LEFT \
        and float(sub.get("session_used") or 0) < SESSION_MAX


def eligible(points: list[dict], conf: dict, level: str) -> list[dict]:
    """Points above the fallback floor and not vetoed. Inside one subscription an estimated quota never competes with a
    measured one (2026-12-22: Gemini Helium looked cheaper than Neon only because it was given Neon's own rate)."""
    vetoed = {(a["model_id"], a["variant"]) for a in conf["avoid"] if a["level"] == level}
    pool = [p for p in points if p["score"] >= conf["levels"][level]["fallback"]
            and (p["model_id"], p["variant"]) not in vetoed]
    measured = {p["provider"] for p in pool if p.get("basis") == "measured"}
    return [p for p in pool if p.get("basis") == "measured" or p["provider"] not in measured]


def order(points: list[dict], meters: dict, bench: dict | None = None, now: datetime | None = None,
          conf: dict | None = None) -> dict:
    """{level: {"live": [routes], "background": [routes]}} from yield_pareto.points and the live meters per provider."""
    conf, bench, out = conf or RULES, bench or {}, {}
    key = lambda p: (p["provider"], p["model_id"], p["variant"])  # noqa: E731
    judged = {k[:2] for k, b in bench.items() if b["answered"] >= BENCH_MIN}
    for level, floor in conf["levels"].items():
        pool = [p for p in eligible(points, conf, level)
                if p.get("status", "service") == "service" or key(p)[:2] in judged]
        share = {key(p): b["share"] for p in pool if (b := bench.get(key(p))) and b["answered"] >= BENCH_MIN}
        if share:
            top = max(share.values())
            pool = [p for p in pool if share.get(key(p), top) >= top - BENCH_GAP]
        first = choose([p for p in pool if p["score"] >= floor["first"]])
        others = {p["provider"] for p in pool} - ({first["provider"]} if first else set())
        live = ([first] if first else []) + sorted(
            (choose([p for p in pool if p["provider"] == o]) for o in others), key=lambda p: -p["per_dollar"])
        dying = {s for s, m in meters.items() if surplus(m, now)}
        out[level] = {"live": live, "background": sorted(live, key=lambda p: p["provider"] not in dying),
                      "surplus": sorted(dying)}
    return out


def meters(conn) -> dict:
    """provider -> the account whose week ends first among those with quota left."""
    from walter_router.plan import subscriptions
    subs = {s["id"]: s for s in subscriptions.load() if not s.get("retired")}
    rows: dict = {}
    for r in conn.execute("""select sub_id, window_name, used_percent, resets_at from models.latest_subscription_usage
                             where source <> 'calibration'"""):
        if r["sub_id"] in subs and r["window_name"] in ("weekly", "session"):
            row = rows.setdefault(r["sub_id"], {"provider": subs[r["sub_id"]]["route_provider"]})
            row[r["window_name"] + "_used"] = float(r["used_percent"])
            if r["window_name"] == "weekly":
                row["resets_at"] = r["resets_at"]
    out: dict = {}
    for row in sorted((r for r in rows.values() if r.get("resets_at")), key=lambda r: (not surplus(r), r["resets_at"])):
        out.setdefault(row["provider"], row)
    return out


def lost(conn, days: int = 28) -> dict:
    """sub_id -> quota points lost at each weekly reset seen in the readings (a plan that often loses many is a
    candidate to stop at its renewal)."""
    out: dict = {}
    prev: dict = {}
    for r in conn.execute("""select sub_id, used_percent, resets_at, read_at from models.subscription_usage
                             where window_name = 'weekly' and source <> 'calibration' and not estimated and resets_at is not null
                             and read_at > now() - make_interval(days => %s) order by sub_id, read_at""", (days,)):
        p = prev.get(r["sub_id"])
        if p and (r["resets_at"] - p["resets_at"]).total_seconds() > 3600 \
                and (p["resets_at"] - r["read_at"]).total_seconds() < 3600:   # the week ended; not a reset the owner used
            out.setdefault(r["sub_id"], []).append(round(100 - float(p["used_percent"])))
        prev[r["sub_id"]] = r
    return out


def propose(conn) -> dict:
    from walter_router.analysis import included, yield_pareto
    from walter_router.benchmark import run as bench
    brief = lambda p: f'{p["model_id"]}/{p["variant"]}@{p["provider"]} · AA {p["score"]} · {p["per_dollar"]} t/$ · {p["basis"]}'  # noqa: E731
    try:
        scores = bench.scores(conn)
    except FileNotFoundError:
        scores = {}
    points, conf = yield_pareto.points(conn), rules()
    plan = order(points, meters(conn), scores, conf=conf)
    floor = min(v["fallback"] for v in conf["levels"].values())
    return {"proposal_only": True, "lost_points_per_reset": lost(conn),
            "to_test": [brief(p) for p in included.to_test(points, scores, floor, BENCH_MIN)],
            "levels": {k: {"live": [brief(p) for p in v["live"]], "background": [brief(p) for p in v["background"]],
                           "surplus": v["surplus"]} for k, v in plan.items()}}
