"""Real use of each model x reasoning level (docs/PLAN.md, lot 1, 2026-12-22): what a work costs in subscription quota,
sub-agents included, and how often it succeeds. Read-only; no test call is ever made for it.

Quota = weekly meter points: the API list value of the calls / the measured value of one point of that plan on that
model (plan/measure.py). As there, cache reads are left out: they are ~free on the meter. A work belongs to the model
its main agent ran on. Below ENOUGH finished works a line is shown but proves nothing (`enough: false`)."""
from __future__ import annotations

from collections import Counter, defaultdict

from walter_router.plan import measure, subscriptions, work
from walter_router.serve import cards

ENOUGH = 20
EXPECTED = 90      # percent of the previous request a healthy conversation re-reads (measured 76-95)
GAP = 20           # points under the card before it is called a conflict


def call_points(call: dict, measured: dict, prices: dict) -> float | None:
    """Weekly points of one call; None when its model has no measured quota or no list price."""
    from walter_router.analysis.yield_pareto import quota_figure
    info = next((i for i in measured.values() if i["provider"] == call["provider"]), None)
    figure = quota_figure(info, call["model_id"])[0] if info else None
    price, u = prices.get(call["model_id"]), call.get("usage") or {}
    if not figure or not price or not figure.get("usd_per_point"):
        return None
    total, cached, wrote = (int(u.get(k) or 0) for k in ("in", "cached", "cache_write"))
    value = (max(0, total - cached - wrote) * price["input"] + wrote * price["cache_write"]
             + int(u.get("out") or 0) * price["output"]) / 1e6
    return value / figure["usd_per_point"]


def summarise(works: list[dict], calls: list[dict], points) -> list[dict]:
    by_work = defaultdict(list)
    for c in calls:
        by_work[str(c["root_run_id"])].append(c)
    groups: dict[tuple, dict] = {}
    for w in works:
        mine = [c for c in by_work.get(str(w["root_run_id"]), ()) if c["ok"]]
        main = Counter((c["model_id"], c["reasoning"], c["provider"]) for c in mine
                       if str(c["run_id"]) == str(w["root_run_id"]) and not str(c["task"]).startswith("summarization"))
        if not main:
            continue
        key = main.most_common(1)[0][0]
        g = groups.setdefault(key, {"works": Counter(), "levels": Counter(), "points": 0.0, "unpriced": 0, "in": 0,
                                    "cached": 0, "seconds": 0.0, "raises": 0, "subagents": 0})
        v = work.verdict(w)
        g["works"][v] += 1
        g["levels"][w["level_first"] or ("choisi" if w["chosen"] else "?")] += 1
        g["raises"] += bool(w["raises"])
        g["subagents"] += w["subagents"]
        for c in mine:
            p, u = points(c), c.get("usage") or {}
            g["unpriced"] += p is None
            g["points"] += p or 0.0
            g["in"] += int(u.get("in") or 0)
            g["cached"] += int(u.get("cached") or 0)
            g["seconds"] += float(c.get("seconds") or 0)
    out = []
    for (model, reasoning, provider), g in groups.items():
        ok, failed = g["works"]["ok"], g["works"]["failed"]
        total = sum(g["works"].values())
        out.append({"model_id": model, "reasoning": reasoning, "provider": provider, "levels": dict(g["levels"]),
                    "works": total, "ok": ok, "failed": failed, "unserved": g["works"]["unserved"],
                    "open": g["works"]["open"], "success": round(ok / (ok + failed), 2) if ok + failed else None,
                    "points_per_success": round(g["points"] / ok, 3) if ok and not g["unpriced"] else None,
                    "unpriced_calls": g["unpriced"], "cache": round(g["cached"] / g["in"], 2) if g["in"] else None,
                    "seconds_per_work": round(g["seconds"] / total, 1), "raised": g["raises"],
                    "subagents": g["subagents"], "enough": ok + failed >= ENOUGH})
    return sorted(out, key=lambda r: -r["works"])


def table(conn, days: int = 30) -> list[dict]:
    work.sync(conn)
    works = conn.execute("""select * from models.work_results where channel is distinct from 'test'
                            and ended_at > now() - make_interval(days => %s)""", (days,)).fetchall()
    if not works:
        return []
    calls = conn.execute("""select root_run_id, run_id, task, model_id, provider, reasoning, ok, usage, seconds
                            from models.exec_log where root_run_id = any(%s) and skipped is null""",
                         ([w["root_run_id"] for w in works],)).fetchall()
    measured, prices = measure.recent(conn), subscriptions.list_prices(conn)
    return summarise(works, calls, lambda c: call_points(c, measured, prices))


def gaps(calls: list[dict], card=cards.card) -> list[dict]:
    """Per model x provider: share of the previous request re-read from cache in real conversations (one run, at least
    three calls), against what the model's card announces. Judged only while the card says the cache is alive and the
    request grew, so a compression or a pause is not a fault. `conflict` = GAP points under, on enough steps."""
    runs, seen = defaultdict(list), {}
    for c in calls:
        runs[(str(c["run_id"]), c["model_id"], c["provider"], c.get("reasoning"))].append(c)
    for (_, model, provider, _), rows in runs.items():
        if len(rows) < 3:
            continue
        rule = card(model, provider)["cache"]
        g = seen.setdefault((model, provider), {"steps": 0, "due": 0, "read": 0, "expected": rule["mode"] != "none"})
        rows.sort(key=lambda c: c["at"])
        for a, b in zip(rows, rows[1:]):
            before, now = a.get("usage") or {}, b.get("usage") or {}
            size = int(before.get("in") or 0)
            idle = (b["at"] - a["at"]).total_seconds()
            if size < max(4000, rule["min_tokens"]) or int(now.get("in") or 0) < size or idle >= (rule["ttl_s"] or 300):
                continue
            g["steps"] += 1
            g["due"] += size
            g["read"] += min(int(now.get("cached") or 0), size)
    out = []
    for (model, provider), g in seen.items():
        if not g["steps"]:
            continue
        expected, read = EXPECTED if g["expected"] else 0, round(100 * g["read"] / g["due"])
        out.append({"model_id": model, "provider": provider, "steps": g["steps"], "expected_percent": expected,
                    "read_percent": read, "conflict": g["steps"] >= ENOUGH and expected - read > GAP})
    return sorted(out, key=lambda r: -r["steps"])


def cache_gaps(conn, days: int = 7, since: str | None = None) -> list[dict]:
    """`since` = only the calls after a restart: a corrected gateway is not judged on what it did before."""
    return gaps(conn.execute("""select run_id, at, model_id, provider, reasoning, usage from models.exec_log
                                where ok and skipped is null and run_id is not null and usage is not null
                                  and at > greatest(now() - make_interval(days => %s), %s::timestamptz)""",
                             (days, since or None)).fetchall())


def text(rows: list[dict]) -> str:
    if not rows:
        return "Aucun travail enregistré sur la période."
    lines = ["modèle · réflexion · abonnement | travaux | réussite | points de quota par travail réussi | cache"]
    for r in rows:
        cost = r["points_per_success"] if r["points_per_success"] is not None else "non mesuré"
        lines.append(f"{r['model_id']} · {r['reasoning'] or '-'} · {r['provider']} | {r['works']} | "
                     f"{'-' if r['success'] is None else format(r['success'], '.0%')} | {cost} | "
                     f"{'-' if r['cache'] is None else format(r['cache'], '.0%')}{'' if r['enough'] else ' | trop peu'}")
    return "\n".join(lines)
