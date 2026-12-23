"""Weekly quota points of calls another module lists (Walter Memory's share of a subscription, owner 23/12/2026).

Interface: `walter-router points --json`, calls on stdin `[{"provider","model_id","in","cached","out"}]` (tokens may be
sums over many calls), the same rows with `points` on stdout; None = this model has no measured quota or no list price.
The figures are the Router's own measurement (plan/measure.py), at most MAX_AGE_S old: a month's median does not move
in a day and the whole reading takes ~25 s. No model call, no write."""
from __future__ import annotations

from walter_router.analysis import identity
from walter_router.analysis.real_usage import call_points

MAX_AGE_S = 86400


def of(calls: list[dict], measured: dict, prices: dict) -> list[dict]:
    out = []
    for c in calls:
        provider = str(c.get("provider") or "").split(":", 1)[0]
        model = identity.normalize(provider, str(c.get("model_id") or ""))[0]
        p = call_points({"provider": provider, "model_id": model,
                         "usage": {"in": c.get("in"), "cached": c.get("cached"), "out": c.get("out")}}, measured, prices)
        out.append({"provider": c.get("provider"), "model_id": c.get("model_id"), "points": p})
    return out


def answer(conn, calls: list[dict]) -> list[dict]:
    from walter_router.plan import measure, subscriptions
    return of(calls, measure.recent(conn, MAX_AGE_S), subscriptions.list_prices(conn))
