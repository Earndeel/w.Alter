"""Real provider limits for Memory's model work (owner, 2026-11-20: « aucune limitation artificielle de quota »).

There is no percentage gate any more (the A4 gate at 70 % of the Codex week, 2026-11-19, is gone). Memory's calls go
through Walter Router like every other module's: the Router uses each subscription up to its provider's real limit
and, when one refuses, fails over to another allowed route — paid routes within their explicit dollar limits only
(`walter_memory.llm` monthly budgets with hard stop, the paid-balance floor, the gateway's test budget).

Memory waits only when the Router itself could not answer because of a real limit: every route refused the call for
rate or usage limits (HTTP 429, « every route failed » with only rate-limit refusals, a provider's usage-limit text).
The first such refusal records one hold for that poste (extraction.state 'provider_hold'), until the reset the
Router reports for an exhausted subscription or a short retry for a burst limit. While it lasts every caller of the
poste waits without calling (`Waiting`: queue keys are parked at `until` with their attempts unchanged, extraction
threads stay dirty), so nothing is lost, nothing loops, and the work resumes by itself afterwards.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone

POSTE = "memory_extraction"      # the poste of Memory's costly work (extraction, cards, Kardex, plans)
HOLD_KEY = "provider_hold"
SESSION_FULL = 98.0             # a background slice never starts in a spent short window (5 h)
RETRY_S = 900                    # a burst limit (or a limit without a known reset): ask again in 15 min
RESET_MARGIN_S = 300             # an exhausted subscription: resume 5 min after the reset its provider reports
SUBSCRIPTIONS = {"codex": "openai-plus",   # route provider -> Walter Router subscription, for the reset time
                 "antigravity": "google-ai-pro"}

_LIMIT = re.compile(r"(?i)(\bHTTP 429\b|rate.?limit|usage.?limit|insufficient_quota|quota (exceeded|exhausted)|"
                    r"too many requests|subscriptions_busy)")


class Waiting(RuntimeError):
    """A real provider limit holds this poste. Not a failure: the caller parks its work until `until`."""

    def __init__(self, verdict: dict):
        self.verdict = verdict
        self.until = _dt(verdict.get("until")) or datetime.now(timezone.utc) + timedelta(seconds=RETRY_S)
        super().__init__(verdict.get("reason") or "provider limit")


def _dt(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def real_limit(exc: BaseException) -> bool:
    """True when the Router could not answer because of a provider's real limit, not for any other failure.
    « every route failed » counts only when every attempt was a rate-limit or spent-quota refusal."""
    text = str(exc)
    if "every route failed" in text:
        attempts = re.findall(r"[\w.-]+/[\w.:@-]+: (\w+)", text)
        return bool(attempts) and all(a in ("RateLimitError", "QuotaExhausted") for a in attempts)   # QuotaExhausted: Antigravity's spent window
    return bool(_LIMIT.search(text))


def _reset_of(text: str, now: datetime) -> datetime | None:
    """The reset of an exhausted subscription named in the refusal, from Walter Router's live meter."""
    for provider, sub in SUBSCRIPTIONS.items():
        if f"{provider}/" not in text:
            continue
        try:
            r = subprocess.run(["walter-router", "subscriptions", "show", sub], capture_output=True, text=True,
                               timeout=60)
            rows = json.loads(r.stdout or "[]")
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return None
        for s in rows if isinstance(rows, list) else []:
            if s.get("id") == sub:
                return _spent_until(s.get("meter") or {}, now)
    return None


def _spent_until(m: dict, now: datetime) -> datetime | None:
    """When a spent meter lifts: the week's reset when the week is spent, else the short window's (5 h) when that one
    is (04/12/2026: Antigravity's QuotaExhausted is its five-hour window; without it the hold retried every 15 min)."""
    reset = _dt(m.get("resets_at"))
    if float(m.get("used_percent") or 0) >= 100 and reset and reset > now:
        return reset
    ses = m.get("session") or {}
    s_reset = _dt(ses.get("resets_at"))
    if float(ses.get("used_percent") or 0) >= SESSION_FULL and s_reset and s_reset > now:
        return s_reset
    return None


def until_for(exc: BaseException, now: datetime | None = None, reset: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    if reset is None:
        m = re.search(r"['\"]until['\"]\s*:\s*['\"]([^'\"]+)['\"]", str(exc))
        if m:
            parsed = _dt(m.group(1))
            if parsed and parsed > now:
                return parsed
    reset = reset if reset is not None else _reset_of(str(exc), now)
    return reset + timedelta(seconds=RESET_MARGIN_S) if reset else now + timedelta(seconds=RETRY_S)


def _read(conn) -> dict:
    r = conn.execute("select value from extraction.state where key = %s", (HOLD_KEY,)).fetchone()
    return dict(r["value"]) if r and isinstance(r["value"], dict) else {}


def gate(poste: str = POSTE, now: datetime | None = None) -> dict:
    """{"ok": True} unless a real limit holds the poste: {"ok": False, "reason", "until", "since"}."""
    from .db import connection
    now = now or datetime.now(timezone.utc)
    try:
        with connection() as conn:
            h = _read(conn).get(poste)
    except Exception:  # noqa: BLE001 — no hold readable: the call itself will meet any real limit
        return {"ok": True}
    if h and (_dt(h.get("until")) or now) > now:
        return {"ok": False, **h}
    return {"ok": True}


def hold(poste: str, exc: BaseException, now: datetime | None = None) -> dict:
    """Record (or extend) the poste's hold after a real refusal; the verdict callers park on."""
    from .db import connection
    now = now or datetime.now(timezone.utc)
    until = until_for(exc, now)
    v = {"reason": f"limite réelle du fournisseur : {str(exc)[:200]}", "until": until.isoformat(),
         "since": now.isoformat()}
    with connection() as conn:
        cur = _read(conn).get(poste) or {}
        if cur and (_dt(cur.get("until")) or now) > now:
            v["since"] = cur.get("since") or v["since"]
        conn.execute("""insert into extraction.state (key, value, updated_at) values (%s, jsonb_build_object(%s::text, %s::jsonb), now())
                        on conflict (key) do update set value = extraction.state.value || excluded.value, updated_at = now()""",
                     (HOLD_KEY, poste, json.dumps(v)))
    return {"ok": False, **v}


def release(poste: str = POSTE) -> None:
    from .db import connection
    with connection() as conn:
        conn.execute("update extraction.state set value = value - %s::text, updated_at = now() where key = %s",
                     (poste, HOLD_KEY))


def require(poste: str = POSTE) -> dict:
    """Before a call of the poste: its verdict when free, else Waiting (no call is made while a real limit holds)."""
    v = gate(poste)
    if not v["ok"]:
        raise Waiting(v)
    return v


# ── background work (03/12/2026) ─────────────────────────────────────────────────────────────────────────────────────
# The owner's mission « Assimilation globale et compréhension cognitive personnelle »: the reading of his whole history
# is a background load that uses the subscriptions' unused capacity, preserves development and daily use, and can be
# slowed down, suspended and resumed. The real-limit hold above still governs every call; this gate only decides
# whether background work may START a slice: never above the subscription's linear pace of the week minus a margin
# (what is left is always at least the rest of the week's share plus the margin) nor above a ceiling. Tunables:
# organic.toml [history]; switch: [stages] history. Reads the Router's live meter (no meter of its own).
STALE_S = 3 * 3600               # a meter older than this is not trusted: background work waits for a fresh reading
WEEK = timedelta(days=7)


_METERS: dict[str, tuple[float, dict]] = {}
METER_TTL_S = 60                 # 07/12/2026: every block and every understanding asked the Router CLI (≈1 s of CPU and
                                 # three child processes each): the VM load it caused held the understanding width at 1


def _meter_from_db(sub: str) -> dict | None:
    """Fast direct read of the live subscription meter from PostgreSQL (models.latest_subscription_usage, < 5 ms),
    avoiding spawning a 1-second `walter-router` subprocess on every background check."""
    from .db import connection
    try:
        with connection() as conn:
            rows = conn.execute("""
                select window_name, used_percent, resets_at, read_at, detail
                from models.latest_subscription_usage
                where sub_id = %s
            """, (sub,)).fetchall()
    except Exception:  # noqa: BLE001 — fall back to CLI if models schema unreachable
        return None
    if not rows:
        return None
    now = datetime.now(timezone.utc)
    week = next((r for r in rows if r["window_name"] in ("week", "weekly")), None)
    ses = next((r for r in rows if r["window_name"] in ("session", "5h", "five_hour", "short")), None)
    if week is None:
        return None
    read_at = week["read_at"]
    age_s = (now - read_at).total_seconds() if isinstance(read_at, datetime) else 0.0
    out = {
        "used_percent": float(week["used_percent"]) if week["used_percent"] is not None else None,
        "resets_at": week["resets_at"].isoformat() if isinstance(week["resets_at"], datetime) else week["resets_at"],
        "age_s": max(0.0, age_s),
    }
    if ses is not None:
        out["session"] = {
            "used_percent": float(ses["used_percent"]) if ses["used_percent"] is not None else None,
            "resets_at": ses["resets_at"].isoformat() if isinstance(ses["resets_at"], datetime) else ses["resets_at"],
        }
    return out


def _meter(sub: str) -> dict:
    import time
    hit = _METERS.get(sub)
    if hit and time.monotonic() - hit[0] < METER_TTL_S:
        return hit[1]
    m = _meter_from_db(sub)
    if not m:
        try:
            r = subprocess.run(["walter-router", "subscriptions", "show", sub], capture_output=True, text=True, timeout=60)
            rows = json.loads(r.stdout or "[]")
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return {}
        m = next(((s.get("meter") or {}) for s in rows if isinstance(rows, list) and s.get("id") == sub), {})
    _METERS[sub] = (time.monotonic(), m)
    return m


def background(cfg: dict | None = None, now: datetime | None = None, meter: dict | None = None) -> dict:
    """{"ok": bool, "subscription", "used_percent", "allowed_percent", "reason"?} for a background slice."""
    now = now or datetime.now(timezone.utc)
    cfg = cfg or {}
    sub = str(cfg.get("subscription") or "openai-plus")
    ceiling, margin = float(cfg.get("ceiling", 75)), float(cfg.get("margin", 10))
    m = meter if meter is not None else _meter(sub)
    used, reset = m.get("used_percent"), _dt(m.get("resets_at"))
    if used is None or reset is None:
        return {"ok": False, "subscription": sub, "reason": "compteur de l'abonnement illisible"}
    if float(m.get("age_s") or 0) > STALE_S:
        return {"ok": False, "subscription": sub, "reason": "compteur de l'abonnement trop ancien"}
    elapsed = min(1.0, max(0.0, 1 - (reset - now) / WEEK))
    allowed = round(min(ceiling, 100 * elapsed - margin), 1)
    v = {"subscription": sub, "used_percent": float(used), "allowed_percent": allowed, "resets_at": reset.isoformat()}
    if float(used) >= allowed:
        return {"ok": False, **v, "reason": f"{sub} à {used:g} % (rythme de fond autorisé : {allowed:g} %)"}
    ses = m.get("session") or {}                 # the short window (5 h): spent = no slice until it resets
    s_reset = _dt(ses.get("resets_at"))
    if ses.get("used_percent") is not None and float(ses["used_percent"]) >= SESSION_FULL and s_reset and s_reset > now:
        return {"ok": False, **v, "session_resets_at": s_reset.isoformat(),
                "reason": f"{sub} : fenêtre courte épuisée ({float(ses['used_percent']):g} %) jusqu'à {s_reset:%H:%M} UTC"}
    return {"ok": True, **v}


# ── Memory's share of each week (owner, 23/12/2026) ──────────────────────────────────────────────────────────────
# A safety net on what Walter starts by itself: background work (llm.share_applies) waits once Memory has used its share
# of the week of the subscription the Router would run it on. Points come from `walter-router points` (the Router's own
# measurement), calls from system.model_calls. Shares: organic.toml [quota_share], subscription = points; a subscription
# left out has none. Reading and the owner's requests are never held.
SHARE_TTL_S = 600                # a measure serves 10 min
SHARE_KEEP_S = 6 * 3600          # a measure that cannot be renewed serves 6 h, then background work waits
SHARE_RECHECK_S = 3600           # waiting work looks again after an hour (a raised share takes effect without a reset)
_SHARES: dict[str, tuple[float, dict]] = {}
_SHARE_LOCK = threading.Lock()


def share_limits() -> dict[str, float]:
    from . import organic
    return {str(k): float(v) for k, v in (organic.settings().get("quota_share") or {}).items()}


def share_verdict(used: float | None, limit: float) -> dict:
    if used is None:
        return {"ok": False, "used": None, "limit": limit, "reason": "part de Memory impossible à mesurer"}
    ok = used < limit
    return {"ok": ok, "used": used, "limit": limit,
            "reason": "" if ok else f"part hebdomadaire de Memory utilisée ({used:g} points sur {limit:g})"}


def _week_calls(sub: str, start: datetime) -> list[dict]:
    """Memory's own calls on a subscription since `start`, summed per route. A Claude call booked without its account
    counts for both accounts (never less than the truth); other modules booking through this ledger are left out."""
    from .db import connection
    provider = next((p for p, s in SUBSCRIPTIONS.items() if s == sub), "claude-pro")
    with connection() as conn:
        return [dict(r) for r in conn.execute(
            """select provider, model as model_id, sum(coalesce(input_tokens, 0))::bigint as in,
                      sum(coalesce(cached_tokens, 0))::bigint as cached, sum(coalesce(output_tokens, 0))::bigint as out
               from system.model_calls where at >= %s and status = 'ok' and provider = any(%s)
                 and processor !~ '^(skills|bench|probe|validation|walter-context)' group by 1, 2""",
            (start, [provider, f"{provider}:{sub}"])).fetchall()]


def _router_points(calls: list[dict]) -> list[float | None] | None:
    if not calls:
        return []
    try:
        r = subprocess.run(["walter-router", "points", "--json"], input=json.dumps(calls), capture_output=True, text=True,
                           timeout=120)
        rows = json.loads(r.stdout)
        return [x["points"] for x in rows] if isinstance(rows, list) and len(rows) == len(calls) else None
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


def _measure_share(sub: str) -> float | None:
    now = datetime.now(timezone.utc)
    reset = _dt(_meter(sub).get("resets_at"))
    if reset is None:
        return None
    start = reset if reset <= now else reset - WEEK      # a reset just passed: the new week has begun
    try:
        points = _router_points(_week_calls(sub, start))
    except Exception:  # noqa: BLE001 — not measured now: the last measure serves for a while, then the work waits
        return None
    return None if points is None or any(p is None for p in points) else round(sum(points), 2)


def memory_share(sub: str) -> dict:
    """{"ok", "used", "limit", "reason"}: Memory's points on `sub` this week against its share."""
    limit = share_limits().get(sub)
    if limit is None:
        return {"ok": True, "used": None, "limit": None, "reason": ""}
    with _SHARE_LOCK:
        hit = _SHARES.get(sub)
        if hit and time.monotonic() - hit[0] < SHARE_TTL_S:
            return share_verdict(hit[1], limit)
        used = _measure_share(sub)
        if used is not None:
            _SHARES[sub] = (time.monotonic(), used)
        elif hit and time.monotonic() - hit[0] < SHARE_KEEP_S:
            used = hit[1]
    return share_verdict(used, limit)


def share_gate(poste: str | None = POSTE, priority: str | None = None) -> dict:
    """The verdict for background work: the subscription the Router would use now decides; a model named by the caller
    (no poste) needs every share, since its account is not known here."""
    limits = share_limits()
    if not limits:
        return {"ok": True}
    if poste:
        sel = (router_allocation(poste, priority=priority or "interactive") or {}).get("selected") or {}
        subs = [SUBSCRIPTIONS.get(sel.get("provider") or "") or sel.get("account")]
    else:
        subs = list(limits)
    for sub in subs:
        v = memory_share(sub) if sub else {"ok": True}
        if not v["ok"]:
            until = datetime.now(timezone.utc) + timedelta(seconds=SHARE_RECHECK_S)
            return {**v, "subscription": sub, "reason": f"{sub} : {v['reason']}", "until": until.isoformat()}
    return {"ok": True}


def require_share(poste: str | None = POSTE, priority: str | None = None) -> None:
    v = share_gate(poste, priority)
    if not v["ok"]:
        raise Waiting(v)


# ── centralized Router allocation client (17/12/2026) ────────────────────────────────────────────────────────────
# Router (`walter-llm` GET /v1/allocation + POST /v1/chat/completions with X-Walter-Priority & X-Walter-Access-Policy)
# is the SINGLE central authority on models, accounts, quotas, reset cycles, and surplus capacity.
# Memory expresses its cognitive poste (`memory_extraction`, `memory_understanding`, `memory_synthesis`) and priority
# (`background`, `subscription_only`) — zero hardcoded model IDs or subscription account lists live here.

_ALLOC_CACHE: dict[tuple[str, str, str], tuple[float, dict]] = {}
_ALLOC_TTL_S = 15.0


def router_allocation(
    task: str = POSTE,
    *,
    priority: str = "background",
    access_policy: str = "subscription_only",
    session_id: str = "",
) -> dict | None:
    """Query Router's live multi-account / multi-subscription allocation plan via warm walter-llm HTTP (:8894)."""
    import time
    import httpx
    from . import llm

    ck = (task, priority, access_policy)
    hit = _ALLOC_CACHE.get(ck)
    if hit and time.monotonic() - hit[0] < _ALLOC_TTL_S:
        return hit[1]
    try:
        r = httpx.get(
            llm.GATEWAY + "/v1/allocation",
            params={"task": task, "priority": priority, "access_policy": access_policy,
                    **({"session_id": session_id} if session_id else {})},
            headers={"Authorization": f"Bearer {llm._gateway_token()}"},
            timeout=5.0,
        )
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict):
                _ALLOC_CACHE[ck] = (time.monotonic(), data)
                return data
    except Exception:  # noqa: BLE001 — caller falls back cleanly
        return None
    return None


def cognitive_route(poste: str = POSTE, *, priority: str = "background",
                    access_policy: str = "subscription_only") -> dict:
    """Pure Router cognitive contract kwargs for `llm.chat()` — no model or account named by Memory."""
    return {"poste": poste, "priority": priority, "access_policy": access_policy}


def select_background_route(kind: str = "routine", *, now: datetime | None = None) -> dict:
    """Backwards-compatible facade over Router's centralized `GET /v1/allocation`.
    Returns Router's live selection metadata + pure `poste`/`priority`/`access_policy` contract.
    Raises `Waiting` when Router reports all eligible subscriptions are saturated (never spills to paid APIs)."""
    now = now or datetime.now(timezone.utc)
    poste = "memory_synthesis" if kind == "deep" else POSTE
    alloc = router_allocation(poste, priority="background", access_policy="subscription_only")
    if alloc is not None:
        sel = alloc.get("selected")
        if sel and sel.get("provider") and sel.get("model"):
            return {
                "poste": poste,
                "priority": "background",
                "access_policy": "subscription_only",
                "model": f"{sel['model']}@{sel['provider']}",
                "provider": sel["provider"],
                "account": sel.get("account"),
                "reasoning_effort": sel.get("reasoning"),
                "min_max_tokens": 8000 if kind == "deep" else 4500,
                "subscription": sel.get("account") or sel["provider"],
                "cadence_factor": alloc.get("cadence_factor", 1.0),
                "score": alloc.get("total_surplus_usd_h", 1.0),
                "why": f"router:{poste}->{sel['provider']}/{sel.get('account') or '-'}",
            }
        until = alloc.get("retry_until") or (now + timedelta(minutes=15)).isoformat()
        raise Waiting({"reason": f"Router: tous les abonnements éligibles pour {poste} sont en réserve ou saturés",
                       "until": until})
    # If walter-llm is temporarily unreachable during offline unit tests, return pure Router poste contract
    return {"poste": poste, "priority": "background", "access_policy": "subscription_only",
            "min_max_tokens": 8000 if kind == "deep" else 4500, "why": f"router:{poste}"}


def background_cadence_factor(now: datetime | None = None) -> float:
    """Adaptive concurrency/cadence multiplier in [0.0, 1.5] from Router's live aggregate subscription surplus."""
    alloc = router_allocation(POSTE, priority="background", access_policy="subscription_only")
    if alloc is not None and alloc.get("cadence_factor") is not None:
        return float(alloc["cadence_factor"])
    return 1.0
