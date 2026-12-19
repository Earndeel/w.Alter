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
from datetime import datetime, timedelta, timezone

POSTE = "memory_extraction"      # the poste of Memory's costly work (extraction, cards, Kardex, plans)
HOLD_KEY = "provider_hold"
SESSION_FULL = 98.0             # a background slice never starts in a spent short window (5 h)
RETRY_S = 900                    # a burst limit (or a limit without a known reset): ask again in 15 min
RESET_MARGIN_S = 300             # an exhausted subscription: resume 5 min after the reset its provider reports
SUBSCRIPTIONS = {"codex": "openai-plus",   # route provider -> Walter Router subscription, for the reset time
                 "antigravity": "google-ai-pro"}

_LIMIT = re.compile(r"(?i)(\bHTTP 429\b|rate.?limit|usage.?limit|insufficient_quota|quota (exceeded|exhausted)|"
                    r"too many requests)")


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


def _meter(sub: str) -> dict:
    import time
    hit = _METERS.get(sub)
    if hit and time.monotonic() - hit[0] < METER_TTL_S:
        return hit[1]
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
