"""Intelligence against what OUR subscriptions buy: AA tasks per month and per dollar (owner, 2026-12-22).

tasks/month = the measured API value of a month of the plan on the model / AA's list cost of one task. A model not yet
measured takes its family's measured figure, else the plan-wide one, and says so (`basis`). The price is the one the
owner pays (a student offer counts as is). Temporary vendor bonuses are not counted. Read-only."""
from __future__ import annotations

from walter_router.analysis import select as sel
from walter_router.plan import measure

NEAR_SCORE = 2.0      # within this of a frontier point's intelligence, or ...
NEAR_YIELD = 0.8      # ... this share of its yield: still worth testing


def quota_figure(info: dict, model_id: str) -> tuple[dict | None, str]:
    if model_id in info["models"]:
        return info["models"][model_id], "measured"
    line, version = sel._family(model_id)
    older = sorted((v, m) for m in info["models"] for ln, v in [sel._family(m)] if ln == line and v and v < version)
    if older:
        return info["models"][older[-1][1]], f"estimated:{older[-1][1]}"
    return info["plan"], "plan"


def pareto(rows: list[dict]) -> list[dict]:
    """Mark each row `frontier` (nothing at least as smart yields more) or `near`."""
    for r in rows:
        better = [o for o in rows if o is not r and o["score"] >= r["score"] and o["per_dollar"] >= r["per_dollar"]
                  and (o["score"], o["per_dollar"]) != (r["score"], r["per_dollar"])]
        r["frontier"] = not better
        r["near"] = bool(better) and not any(
            o["score"] - r["score"] > NEAR_SCORE and r["per_dollar"] < NEAR_YIELD * o["per_dollar"] for o in better)
    return rows


def points(conn, measured: dict | None = None, included_models: dict | None = None) -> list[dict]:
    """One row per model x level each subscription CONTAINS (analysis/included.py), served today or not (`status`)."""
    from walter_router.analysis import included
    measured = measured if measured is not None else measure.measure(conn)
    inside = included_models if included_models is not None else included.models(conn)
    snaps = sel.latest_snapshots(conn)
    bench = conn.execute("""select model_id, variant, score, cost from models.benchmarks
                            where snapshot_id = %s and benchmark = 'aa_intelligence' and cost > 0""",
                         (snaps["aa"],)).fetchall()
    rows, seen = [], set()
    for b in bench:
        for sub_id, info in measured.items():
            key = (info["provider"], b["model_id"], b["variant"])
            entry = inside.get(key[:2])
            if not entry or key in seen or not info["price_usd"] \
                    or (entry["levels"] and (b["variant"] or "") not in entry["levels"]):
                continue
            figure, basis = quota_figure(info, b["model_id"])
            if not figure:
                continue
            seen.add(key)
            tasks = figure["month_usd"] / float(b["cost"])
            rows.append({"model_id": b["model_id"], "variant": b["variant"] or "", "provider": info["provider"],
                         "sub_id": sub_id, "score": round(float(b["score"]), 1), "tasks_month": round(tasks),
                         "per_dollar": round(tasks / info["price_usd"], 1), "basis": basis, "status": entry["status"]})
    for provider in {r["provider"] for r in rows}:
        own = [dict(r) for r in rows if r["provider"] == provider]
        flags = {(r["model_id"], r["variant"]): r["frontier"] for r in pareto(own)}
        for r in rows:
            if r["provider"] == provider:
                r["own_frontier"] = flags[(r["model_id"], r["variant"])]
    return sorted(pareto(rows), key=lambda r: (r["score"], r["per_dollar"]))
