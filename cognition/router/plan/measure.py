"""Our own quota measurement per subscription x model (owner, 2026-12-22: it replaces ModelDial's published figures).

Method: meter rises are summed per day; a day whose tokens went at least DOMINANT to one model gives that model's API
value per meter point. Cache reads are not counted (the meters barely count them, and an AA task cannot reuse one).
A model with fewer than MIN_POINTS takes the plan-wide figure, marked `plan`. Use outside the VM moves a meter without
tokens here: such days (rate under POLLUTED x the median day) are left out, and every figure stays a floor. A
controlled measurement (models.quota_runs) wins over this passive one. Read-only."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from walter_router.analysis import identity
from walter_router.plan import promotions, spend, subscriptions as S
from walter_router import instance

DOMINANT = 0.85
POLLUTED = 0.5
DAYS = 28
CONTROLLED_DAYS = 60


def _day(at: datetime) -> str:
    return at.astimezone(timezone.utc).date().isoformat()


def points_by_day(readings: list[dict]) -> dict[str, float]:
    """Meter points moved per day (rises inside a window; the new level after a reset)."""
    out: dict[str, float] = defaultdict(float)
    prev = None
    for r in readings:
        if prev is not None:
            same = not (r["resets_at"] and prev["resets_at"]) or \
                abs((r["resets_at"] - prev["resets_at"]).total_seconds()) < 3600
            rise = float(r["used_percent"]) - (float(prev["used_percent"]) if same else 0.0)
            if rise > 0:
                out[_day(r["read_at"])] += rise
        prev = r
    return dict(out)


def _claude_tokens(start: datetime) -> dict[str, dict]:
    days: dict[str, dict] = defaultdict(dict)
    seen: set = set()
    for path in S.CLAUDE_PROJECTS.glob("**/*.jsonl"):
        if path.stat().st_mtime < start.timestamp() - 3600:
            continue
        with path.open(errors="ignore") as fh:
            for line in fh:
                if '"usage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                    m = d["message"]
                    if d.get("type") != "assistant" or not str(m.get("model", "")).startswith("claude"):
                        continue
                    at = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00"))
                    u, key = m["usage"], (m.get("id"), d.get("requestId"))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                if key in seen or at < start:
                    continue
                seen.add(key)
                one_h = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
                S._add(days[_day(at)], m["model"], input=u.get("input_tokens"), cache_write_1h=one_h,
                       cache_write=(u.get("cache_creation_input_tokens") or 0) - one_h, output=u.get("output_tokens"))
    from walter_router.research.prices.claude_pro import settings
    log = settings().get("usage_log")
    path = instance._expand(log) if log else None
    if path and path.exists():
        for line in path.read_text().splitlines():
            try:
                row = json.loads(line)
                at = datetime.fromisoformat(row["at"])
                if row.get("id") in seen or at < start:
                    continue
                seen.add(row.get("id"))
                S._add(days[_day(at)], row["model"], **{k: v for k, v in row["tokens"].items() if k != "cache_read"})
            except (ValueError, KeyError, TypeError):
                continue
    return days


def _journal_tokens(start: datetime, provider: str) -> dict[str, dict]:
    days: dict[str, dict] = defaultdict(dict)
    calls, _ = spend.read(instance.gateway_journal(), start)
    for c in calls:
        u = c.get("usage")
        if not (c["ok"] and u) or c["provider"].split(":", 1)[0] != provider:
            continue
        model = c.get("observed_model") or c.get("model") or c.get("model_id") or "unknown"
        cached = min(int(u.get("in") or 0), int(u.get("cached") or 0))
        S._add(days[_day(c["_t"])], identity.normalize(provider, model)[0],
               input=int(u.get("in") or 0) - cached, output=int(u.get("out") or 0))
    return days


def _codex_tokens(start: datetime, now: datetime) -> dict[str, dict]:
    days = _journal_tokens(start, "codex")
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < now:
        end = day + timedelta(days=1)
        for model, r in S.codex_cli_usage(day, S.CODEX_SESSIONS, end).items():
            S._add(days[_day(day)], model, input=r["input"], output=r["output"])
        day = end
    return days


def _median(rates_: list[tuple[float, float]]) -> float:
    """Median of (rate, weight) pairs, by weight."""
    half, run = sum(w for _, w in rates_) / 2, 0.0
    for rate, w in sorted(rates_):
        run += w
        if run >= half:
            return rate
    return 0.0


def rates(points: dict[str, float], tokens: dict[str, dict], prices: dict) -> dict:
    """{'plan': figure|None, 'models': {model: figure}} from points per day and tokens per day x model."""
    per: dict = defaultdict(lambda: [0.0, 0.0])
    total_v = total_p = 0.0
    days = []
    for day, pts in points.items():
        value = {m: S.priced({m: r}, prices)["api_value_usd"] for m, r in (tokens.get(day) or {}).items()}
        if pts > 0:
            days.append((sum(value.values()) / pts, pts, value))
    median = _median([(r, p) for r, p, _ in days])
    for rate, pts, value in days:
        whole = sum(value.values())
        if whole <= 0 or rate < POLLUTED * median:
            continue
        total_v, total_p = total_v + whole, total_p + pts
        model, v = max(value.items(), key=lambda kv: kv[1])
        if v / whole >= DOMINANT:
            per[model][0] += v
            per[model][1] += pts

    def figure(v, p):
        if p < S.MIN_POINTS or v <= 0:
            return None
        return {"usd_per_point": round(v / p, 3), "month_usd": round(100 * v / p * S.MONTH_WEEKS), "points": round(p, 1)}

    return {"plan": figure(total_v, total_p),
            "models": {m: f for m, (v, p) in per.items() if (f := figure(v, p))}}


def recent(conn, max_age_s: float = 3600) -> dict:
    """measure() at most an hour old, for a report read often: the whole reading takes ~25 s (28 days of transcripts) and
    a month's median does not move in an hour. Tiers and proposals always use measure()."""
    import os
    import time
    path = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "walter-router" / "measure.json"
    try:
        if 0 <= time.time() - path.stat().st_mtime < max_age_s:
            return json.loads(path.read_text())
    except (OSError, ValueError):
        pass
    out = measure(conn)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(out, default=str))
        tmp.replace(path)
    except (OSError, TypeError):
        pass
    return out


def measure(conn, days: int = DAYS, now: datetime | None = None) -> dict:
    """sub_id -> rates(). Accounts of the same Claude plan are pooled (transcripts do not name the account)."""
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    prices = S.list_prices(conn)
    subs = [s for s in S.load() if not s.get("retired")]
    offers = promotions.load()
    groups: dict[str, list] = defaultdict(list)
    for s in subs:
        groups[s["route_provider"]].append(s)
    out: dict = {}
    for provider, members in groups.items():
        points: dict[str, float] = defaultdict(float)
        for s in members:
            readings = conn.execute(
                """select used_percent, resets_at, read_at from models.subscription_usage where sub_id = %s
                   and window_name = 'weekly' and source <> 'calibration' and not estimated and read_at >= %s
                   order by read_at""", (s["id"], start)).fetchall()
            for d, p in points_by_day(readings).items():
                day = datetime.fromisoformat(d).replace(tzinfo=timezone.utc)
                if not promotions.raised_between(s["id"], day, day + timedelta(days=1), offers):
                    points[d] += p       # a day under a vendor's temporary limits says nothing of a normal month
        if provider == "claude-pro":
            tokens = _claude_tokens(start)
        elif provider == "codex":
            tokens = _codex_tokens(start, now)
        else:
            tokens = _journal_tokens(start, provider)
        result = rates(points, tokens, prices)
        for r in conn.execute("""select model_id, sum(points) p, sum(api_value_usd) v from models.quota_runs
                                 where provider = %s and measured_at >= %s group by 1""",
                              (provider, now - timedelta(days=CONTROLLED_DAYS))):
            p, v = float(r["p"]), float(r["v"])
            if p > 0:   # no MIN_POINTS here: that guards whole-percent weekly readings, a controlled run is judged when recorded
                result["models"][r["model_id"]] = {"usd_per_point": round(v / p, 3), "points": round(p, 1),
                                                   "month_usd": round(100 * v / p * S.MONTH_WEEKS), "controlled": True}
        for s in members:
            out[s["id"]] = {**result, "provider": provider,
                            "price_usd": float(s.get("price_usd_month") or s.get("list_price_usd_month") or 0),
                            "list_price_usd": float(s.get("list_price_usd_month") or s.get("price_usd_month") or 0)}
    return out
