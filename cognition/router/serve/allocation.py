"""Centralized dynamic multi-subscription & multi-account resource allocation for Walter Router / walter-llm.

Single source of truth for:
  - Live surplus capacity scoring across ALL subscriptions & accounts (weekly quota, 5h session window,
    reset deadlines, measured API-equivalent weekly capacity).
  - Differentiated interactive vs background allocation (zero rigid artificial bans, zero wasted expiring
    quotas, smooth dynamic interactive headroom preservation, zero unauthorized paid spill).
  - Prompt-cache stickiness (per-session/prefix affinity so Anthropic & Codex caches stay warm).
  - Short-lived runtime rate-limit memory (429 / QUOTA_EXHAUSTED immediate detour to healthy accounts).
  - Aggregate background cadence multiplier for adaptive consumer concurrency.
"""
from __future__ import annotations

import importlib.util
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Default monthly API-equivalent capacity (USD) when a subscription has no cost calibration row yet.
DEFAULT_CAPACITY_USD_MONTH: dict[str, float] = {
    "antigravity": 2150.0,   # Google AI Pro (~$2,157/mo measured)
    "claude-pro": 1265.0,    # Claude Pro (~$1,265/mo per account measured)
    "codex": 190.0,          # ChatGPT Plus (~$190/mo measured)
}

# Default soft interactive-headroom ceilings for background priority when no explicit rule overrides them.
DEFAULT_BACKGROUND_POLICY: dict[str, dict] = {
    "antigravity": {
        "max_weekly_percent": 95.0,
        "max_session_percent": 88.0,
        "expiry_hours": 18.0,
        "expiry_max_weekly_percent": 98.0,
        "weight": 1.0,
    },
    "codex": {
        # 17/12/2026 (Monsieur): his 08/12 rule « Ne conserve pas artificiellement un quota » — background on ChatGPT up to
        # 85 % of the week (was 72 % / 60 % session, set by Neon on 17/12); the 5 h window stops it only when spent.
        "max_weekly_percent": 85.0,
        "max_session_percent": 100.0,
        "expiry_hours": 24.0,
        "expiry_max_weekly_percent": 90.0,
        "weight": 0.5,
    },
    "claude-pro": {
        "max_weekly_percent": 75.0,
        "max_session_percent": 55.0,
        "expiry_hours": 24.0,
        "expiry_max_weekly_percent": 92.0,
        "weight": 1.0,
    },
}

CACHE_AFFINITY_TTL_S = 900.0        # upper bound for eviction when custom TTLs are used
CACHE_AFFINITY_MAX_ENTRIES = 2048
CACHE_STICKY_MULTIPLIER = 1.65      # default warm-cache advantage when token count is unknown
BURST_COOLDOWN_S = 180.0            # 3 minutes detour after a 429 burst refusal
EXHAUSTED_COOLDOWN_S = 600.0        # 10 minutes detour after a 503 QUOTA_EXHAUSTED refusal
DEFAULT_RETRY_S = 900.0             # fallback Retry-After when no reset timestamp is available

# Cache rules live in config/model_cards.json (22/12/2026), read by serve/cards.py, loaded by path like this file.
def _cards():
    spec = importlib.util.spec_from_file_location("walter_router_cards", Path(__file__).resolve().parent / "cards.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CARDS = _cards()


class RuntimeState:
    """Per-gateway-instance runtime affinity & rate-limit cooldown state (isolated per FastAPI app)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.cache_affinity: dict[str, dict] = {}
        self.cooldowns: dict[tuple[str, str | None], float] = {}


_DEFAULT_STATE = RuntimeState()


def _dt(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _route_key(route: dict) -> tuple[str, str | None]:
    return (str(route.get("provider") or ""), route.get("account") or None)


def provider_cache_spec(provider: str) -> dict:
    """What a warm cache is worth in this subscription's quota; a provider without quota weights promises nothing."""
    c = CARDS.card("", provider)["cache"]
    if "quota_read_factor" not in c:
        return {"ttl_s": 0.0, "min_tokens": 1024, "read_factor": 1.0, "write_factor": 1.0}
    return {"ttl_s": float(c["ttl_s"]), **({"ttl_1h_s": float(c["ttl_1h_s"])} if "ttl_1h_s" in c else {}),
            "min_tokens": int(c["min_tokens"]), "read_factor": float(c["quota_read_factor"]),
            "write_factor": float(c["quota_write_factor"])}


def record_success(session_key: str | None, route: dict, now_ts: float | None = None,
                   *, prefix_tokens: int | None = None, cache_ttl_s: float | None = None,
                   state: RuntimeState | None = None) -> None:
    """Remember the provider/account & real cached prefix that served `session_key` within its provider cache TTL."""
    if not session_key or route.get("access") != "subscription":
        return
    st = state or _DEFAULT_STATE
    ts = time.time() if now_ts is None else now_ts
    provider = str(route.get("provider") or "")
    spec = provider_cache_spec(provider)
    ttl_s = float(cache_ttl_s) if cache_ttl_s is not None else float(spec.get("ttl_s", 0.0))
    with st.lock:
        st.cooldowns.pop(_route_key(route), None)
        if ttl_s <= 0.0:
            # Non-caching provider (e.g. antigravity): clear stale warm affinity rather than pretending cache is warm
            return
        if len(st.cache_affinity) >= CACHE_AFFINITY_MAX_ENTRIES:
            stale = [k for k, v in st.cache_affinity.items() if ts - float(v.get("ts", 0.0)) > float(v.get("ttl_s", CACHE_AFFINITY_TTL_S))]
            for k in stale:
                st.cache_affinity.pop(k, None)
            if len(st.cache_affinity) >= CACHE_AFFINITY_MAX_ENTRIES:
                oldest = sorted(st.cache_affinity.items(), key=lambda kv: float(kv[1].get("ts", 0.0)))[:256]
                for k, _ in oldest:
                    st.cache_affinity.pop(k, None)
        prev = st.cache_affinity.get(session_key)
        prev_prefix = (int(prev.get("prefix_tokens") or 0)
                       if prev and prev.get("provider") == provider and prev.get("account") == (route.get("account") or None)
                       else 0)
        new_prefix = int(prefix_tokens or 0)
        st.cache_affinity[session_key] = {
            "provider": provider,
            "account": route.get("account") or None,
            "model": str(route.get("model") or ""),
            "ts": ts,
            "ttl_s": ttl_s,
            "prefix_tokens": new_prefix if new_prefix > 0 else prev_prefix,
        }


def get_affinity_entry(session_key: str | None, now_ts: float | None = None,
                       *, state: RuntimeState | None = None) -> dict | None:
    if not session_key:
        return None
    st = state or _DEFAULT_STATE
    ts = time.time() if now_ts is None else now_ts
    with st.lock:
        hit = st.cache_affinity.get(session_key)
        if not hit:
            return None
        ttl_s = float(hit.get("ttl_s") or 0.0)
        age_s = ts - float(hit.get("ts") or 0.0)
        if ttl_s <= 0.0 or age_s > ttl_s or age_s < 0.0:
            if age_s > ttl_s or ttl_s <= 0.0:
                st.cache_affinity.pop(session_key, None)
            return None
        return {**hit, "age_s": age_s, "ttl_remaining_s": max(0.0, ttl_s - age_s)}


def get_affinity(session_key: str | None, now_ts: float | None = None,
                 *, state: RuntimeState | None = None) -> tuple[str, str | None, str] | None:
    hit = get_affinity_entry(session_key, now_ts=now_ts, state=state)
    if not hit:
        return None
    return hit["provider"], hit["account"], hit["model"]


def marginal_cost_factor(
    route: dict,
    *,
    est_input_tokens: int | None = None,
    affinity_entry: dict | None = None,
) -> tuple[float, bool, float | None, int]:
    """Compute effective marginal input-cost multiplier for the next call on `route`.

    Returns (cost_factor, cache_warm, cache_age_s, cache_prefix_tokens):
      - Warm cache hit (same provider/account inside provider TTL, >= min_tokens):
        factor in [0.25, 0.95], e.g. 0.39 on Claude with 3.2k cached prefix of a 5k prompt (~2.56x score boost).
      - Cold cacheable provider with write overhead (e.g. Claude 1.25x on prefix):
        factor ~1.125 so Router avoids unnecessarily breaking a warm cache for a marginal surplus difference.
      - Non-caching provider (e.g. antigravity) or tiny prompt (< min_tokens):
        factor = 1.0, cache_warm = False.
    """
    provider = str(route.get("provider") or "")
    account = route.get("account") or None
    spec = provider_cache_spec(provider)
    ttl_s = float(spec.get("ttl_s", 0.0))
    min_tok = int(spec.get("min_tokens", 1024))
    read_f = float(spec.get("read_factor", 1.0))
    write_f = float(spec.get("write_factor", 1.0))

    matches = bool(
        affinity_entry
        and ttl_s > 0.0
        and affinity_entry.get("provider") == provider
        and affinity_entry.get("account") == account
    )
    if matches:
        age_s = float(affinity_entry.get("age_s", 0.0))
        known_prefix = int(affinity_entry.get("prefix_tokens") or 0)
        if est_input_tokens is None or est_input_tokens <= 0:
            # Token count unknown (e.g. caller didn't supply messages): use calibrated default multiplier
            return round(1.0 / CACHE_STICKY_MULTIPLIER, 4), True, age_s, known_prefix
        if est_input_tokens < min_tok and known_prefix < min_tok:
            return 1.0, False, None, 0
        cached_est = min(float(est_input_tokens) * 0.85,
                         float(known_prefix) if known_prefix >= min_tok else float(est_input_tokens) * 0.55)
        if cached_est < min_tok:
            return 1.0, False, None, 0
        uncached = max(0.0, float(est_input_tokens) - cached_est)
        factor = (uncached + cached_est * read_f) / float(est_input_tokens)
        return round(max(0.25, min(0.95, factor)), 4), True, age_s, int(cached_est)

    # Cold on this route: account for cold cache-write overhead when prompt is large enough to trigger cache write
    if est_input_tokens is not None and est_input_tokens >= min_tok and ttl_s > 0.0 and write_f > 1.0:
        cold_factor = 1.0 + (write_f - 1.0) * 0.5
        return round(cold_factor, 4), False, None, 0
    return 1.0, False, None, 0


def record_rate_limit(route: dict, *, exhausted: bool = False, now_ts: float | None = None,
                      state: RuntimeState | None = None) -> None:
    """Temporarily steer subsequent calls away from a subscription account that just refused for rate/quota limits."""
    if route.get("access") != "subscription":
        return
    st = state or _DEFAULT_STATE
    ts = time.time() if now_ts is None else now_ts
    duration = EXHAUSTED_COOLDOWN_S if exhausted else BURST_COOLDOWN_S
    with st.lock:
        st.cooldowns[_route_key(route)] = ts + duration


def cooldown_until(route: dict, now_ts: float | None = None, *, state: RuntimeState | None = None) -> float | None:
    st = state or _DEFAULT_STATE
    ts = time.time() if now_ts is None else now_ts
    with st.lock:
        until = st.cooldowns.get(_route_key(route))
        if until is None:
            return None
        if until <= ts:
            st.cooldowns.pop(_route_key(route), None)
            return None
        return until


def reset_runtime_state(state: RuntimeState | None = None) -> None:
    """Clear in-RAM cache affinity & rate-limit cooldowns (for tests)."""
    st = state or _DEFAULT_STATE
    with st.lock:
        st.cache_affinity.clear()
        st.cooldowns.clear()


def _bg_policy(route: dict, reserved_rules: dict | None) -> dict | None:
    """Return effective background surplus policy for `route`, or None if strictly hard-reserved against background."""
    account = route.get("account") or ""
    rule = (reserved_rules or {}).get(account) if account else None
    if isinstance(rule, dict):
        surplus = rule.get("background_surplus")
        if surplus is False:
            return None
        if isinstance(surplus, dict):
            base = dict(DEFAULT_BACKGROUND_POLICY.get(str(route.get("provider") or ""), {}))
            base.update(surplus)
            return base
        # Legacy hard reservation (agents/channels only, no background_surplus declared) -> respect strict ban!
        if rule.get("agents") or rule.get("channels"):
            return None
    return dict(DEFAULT_BACKGROUND_POLICY.get(str(route.get("provider") or ""), {
        "max_weekly_percent": 80.0,
        "max_session_percent": 65.0,
        "expiry_hours": 24.0,
        "expiry_max_weekly_percent": 92.0,
        "weight": 0.8,
    }))


def raised_ceiling(percent: float, sub: dict) -> float:
    """A background limit while the vendor raises the plan's limits (`raised`: how many times further a point goes,
    plan/promotions.py): what is kept for the owner stays the same amount of work, so fewer points."""
    return round(100.0 - (100.0 - percent) / max(float(sub.get("raised") or 1.0), 1.0), 1)


def background_surplus_allowed(route: dict, rule: dict, now: datetime | None = None) -> tuple[bool, str | None]:
    """Check if a reserved account with `background_surplus` policy currently has safe surplus for background work."""
    surplus = rule.get("background_surplus")
    if not isinstance(surplus, dict):
        return False, "account_reserved"
    now = now or datetime.now(timezone.utc)
    sub = route.get("subscription") or {}
    weekly = sub.get("quota_used_percent")
    session = sub.get("session_used_percent")
    weekly_f = float(weekly) if weekly is not None else 0.0
    session_f = float(session) if session is not None else 0.0
    max_ses = float(surplus.get("max_session_percent", 55.0))
    max_wk = float(surplus.get("max_weekly_percent", 75.0))
    exp_h = float(surplus.get("expiry_hours", 24.0))
    exp_wk = float(surplus.get("expiry_max_weekly_percent", 92.0))
    w_reset = _dt(sub.get("resets_at"))
    hours_left = max((w_reset - now).total_seconds() / 3600.0, 1.0) if w_reset else 84.0
    eff_max_wk = raised_ceiling(exp_wk if hours_left <= exp_h else max_wk, sub)
    if session_f >= raised_ceiling(max_ses, sub):
        return False, "interactive_reserve:session"
    if weekly_f >= eff_max_wk:
        return False, "interactive_reserve:weekly"
    return True, None


def evaluate_subscription(
    route: dict,
    *,
    priority: str = "interactive",
    agent: str = "",
    correlation: dict | None = None,
    reserved_rules: dict | None = None,
    now: datetime | None = None,
    now_ts: float | None = None,
    state: RuntimeState | None = None,
) -> dict:
    """Evaluate one subscription route's live eligibility, surplus score, and next reset time."""
    now = now or datetime.now(timezone.utc)
    ts = time.time() if now_ts is None else now_ts
    sub = route.get("subscription") or {}
    provider = str(route.get("provider") or "")
    account = route.get("account") or None
    weekly = float(sub["quota_used_percent"]) if sub.get("quota_used_percent") is not None else 0.0
    session = float(sub["session_used_percent"]) if sub.get("session_used_percent") is not None else 0.0
    w_reset = _dt(sub.get("resets_at"))
    s_reset = _dt(sub.get("session_resets_at"))
    cap_month = float(sub.get("capacity_usd_month") or DEFAULT_CAPACITY_USD_MONTH.get(provider, 200.0))
    weekly_cap_usd = cap_month / 4.333

    base_info = {
        "provider": provider,
        "account": account,
        "model": route.get("model"),
        "reasoning": route.get("reasoning"),
        "weekly_used_percent": round(weekly, 2),
        "session_used_percent": round(session, 2),
        "resets_at": w_reset.isoformat() if w_reset else None,
        "session_resets_at": s_reset.isoformat() if s_reset else None,
        "capacity_usd_month": round(cap_month, 1),
    }

    # Check hard quota exhaustion first
    if weekly >= 100.0:
        return {**base_info, "eligible": False, "score": 0.0, "reason": "subscription_spent:weekly",
                "retry_until": w_reset.isoformat() if w_reset else None, "_retry_dt": w_reset}
    if session >= 100.0:
        return {**base_info, "eligible": False, "score": 0.0, "reason": "subscription_spent:session",
                "retry_until": s_reset.isoformat() if s_reset else None, "_retry_dt": s_reset}

    # Check live 429 / QuotaExhausted cooldown
    cd = cooldown_until(route, now_ts=ts, state=state)
    if cd is not None:
        cdt = datetime.fromtimestamp(cd, tz=timezone.utc)
        return {**base_info, "eligible": False, "score": 0.0, "reason": "rate_limit_cooldown",
                "retry_until": cdt.isoformat(), "_retry_dt": cdt}

    # Check reservation rules
    rule = (reserved_rules or {}).get(account or "") if account else None
    corr = correlation or {}
    explicitly_allowed = bool(
        isinstance(rule, dict)
        and (agent in (rule.get("agents") or ()) or (corr.get("channel") or "") in (rule.get("channels") or ()))
    )

    has_meter = sub.get("quota_used_percent") is not None and w_reset is not None
    hours_left = max((w_reset - now).total_seconds() / 3600.0, 1.0) if w_reset else 84.0
    expiring_usd_h = ((100.0 - weekly) / 100.0) * weekly_cap_usd / hours_left
    session_freshness = max(0.05, (100.0 - session) / 100.0)

    if priority != "background":
        if isinstance(rule, dict) and not explicitly_allowed:
            return {**base_info, "eligible": False, "score": 0.0, "reason": "account_reserved",
                    "retry_until": None, "_retry_dt": None, "has_meter": has_meter}
        # Interactive: dampen hot 5h accounts (>80%) so cooler accounts lead cleanly
        hot_factor = max(0.08, (100.0 - session) / 20.0) if session >= 80.0 else 1.0
        score = expiring_usd_h * (session_freshness ** 0.4) * hot_factor
        return {**base_info, "eligible": True, "score": round(score, 4), "reason": "available",
                "retry_until": None, "_retry_dt": None, "has_meter": has_meter}

    # Background priority: soft dynamic interactive headroom protection (unless explicitly allowed interactive caller)
    pol = _bg_policy(route, reserved_rules)
    if pol is None and not explicitly_allowed:
        return {**base_info, "eligible": False, "score": 0.0, "reason": "account_reserved",
                "retry_until": None, "_retry_dt": None, "has_meter": has_meter}
    pol = pol or DEFAULT_BACKGROUND_POLICY.get(provider, {
        "max_weekly_percent": 80.0, "max_session_percent": 65.0,
        "expiry_hours": 24.0, "expiry_max_weekly_percent": 92.0, "weight": 0.8,
    })
    max_ses = float(pol.get("max_session_percent", 65.0))
    max_wk = float(pol.get("max_weekly_percent", 80.0))
    exp_h = float(pol.get("expiry_hours", 24.0))
    exp_wk = float(pol.get("expiry_max_weekly_percent", 92.0))
    weight = float(pol.get("weight", 1.0))
    eff_max_wk = raised_ceiling(exp_wk if hours_left <= exp_h else max_wk, sub)
    max_ses = raised_ceiling(max_ses, sub)

    if session >= max_ses:
        rdt = s_reset or (now + timedelta(minutes=30))
        return {**base_info, "eligible": False, "score": 0.0, "reason": "interactive_reserve:session",
                "retry_until": rdt.isoformat(), "_retry_dt": rdt, "has_meter": has_meter}
    if weekly >= eff_max_wk:
        rdt = w_reset or (now + timedelta(hours=2))
        return {**base_info, "eligible": False, "score": 0.0, "reason": "interactive_reserve:weekly",
                "retry_until": rdt.isoformat(), "_retry_dt": rdt, "has_meter": has_meter}

    headroom_ratio = max(0.15, (eff_max_wk - weekly) / max(eff_max_wk, 1.0))
    score = expiring_usd_h * session_freshness * headroom_ratio * weight
    return {**base_info, "eligible": True, "score": round(score, 4), "reason": "surplus_available",
            "retry_until": None, "_retry_dt": None, "has_meter": has_meter}


def order_routes(
    plan: list[dict],
    *,
    priority: str = "interactive",
    access_policy: str = "any",
    agent: str = "",
    correlation: dict | None = None,
    reserved_rules: dict | None = None,
    session_key: str | None = None,
    est_input_tokens: int | None = None,
    paid_providers: set[str] | frozenset[str] = frozenset({"kie", "openrouter", "arnict"}),
    now: datetime | None = None,
    now_ts: float | None = None,
    state: RuntimeState | None = None,
) -> tuple[list[dict], list[dict], dict]:
    """Dynamically reorder `plan` according to priority, access_policy, live surplus, and cache-aware marginal cost.

    Returns (ordered_plan, pool_diagnostics, meta):
      - ordered_plan: routes to try in order (paid routes stripped when access_policy == 'subscription_only').
      - pool_diagnostics: per-route live evaluation (for /v1/allocation & telemetry).
      - meta: {"cadence_factor", "retry_until", "cache_sticky_route", "cache_age_s", "cache_prefix_tokens",
               "cache_ttl_remaining_s", "priority", "access_policy"}.
    """
    now = now or datetime.now(timezone.utc)
    ts = time.time() if now_ts is None else now_ts
    affinity_entry = get_affinity_entry(session_key, now_ts=ts, state=state)
    sticky_hit: tuple[str, str | None] | None = None
    sticky_age_s: float | None = None
    sticky_prefix_tok: int = 0
    sticky_ttl_rem_s: float | None = None

    subs_eval: list[tuple[int, dict, dict]] = []
    other_routes: list[tuple[int, dict]] = []
    pool_diag: list[dict] = []
    resets: list[datetime] = []

    for idx, route in enumerate(plan):
        if route.get("access") == "subscription":
            ev = evaluate_subscription(
                route,
                priority=priority,
                agent=agent,
                correlation=correlation,
                reserved_rules=reserved_rules,
                now=now,
                now_ts=ts,
                state=state,
            )
            eff_score = ev["score"]
            if ev["eligible"]:
                mcf, is_warm, age_s, pref_tok = marginal_cost_factor(
                    route, est_input_tokens=est_input_tokens, affinity_entry=affinity_entry,
                )
                eff_score = round(ev["score"] / max(mcf, 0.05), 4)
                ev["cache_sticky"] = is_warm
                ev["marginal_cost_factor"] = round(mcf, 3)
                ev["cache_age_s"] = round(age_s, 1) if age_s is not None else None
                ev["cache_prefix_tokens"] = pref_tok
                ev["effective_score"] = eff_score
                if is_warm and affinity_entry:
                    sticky_hit = (affinity_entry["provider"], affinity_entry["account"])
                    sticky_age_s = round(age_s, 1) if age_s is not None else None
                    sticky_prefix_tok = pref_tok
                    sticky_ttl_rem_s = round(float(affinity_entry.get("ttl_remaining_s") or 0.0), 1)
            else:
                ev["cache_sticky"] = False
                ev["marginal_cost_factor"] = 1.0
                ev["cache_age_s"] = None
                ev["cache_prefix_tokens"] = 0
                ev["effective_score"] = eff_score
            retry_dt = ev.pop("_retry_dt", None)
            if retry_dt:
                resets.append(retry_dt)
            subs_eval.append((idx, route, ev))
            pool_diag.append({k: v for k, v in ev.items() if not k.startswith("_")})
        else:
            is_paid = route.get("provider") in paid_providers or route.get("access") == "paid"
            if access_policy == "subscription_only" and is_paid:
                pool_diag.append({
                    "provider": route.get("provider"),
                    "account": route.get("account"),
                    "model": route.get("model"),
                    "eligible": False,
                    "score": 0.0,
                    "effective_score": 0.0,
                    "reason": "policy:subscription_only",
                })
                continue
            other_routes.append((idx, route))
            pool_diag.append({
                "provider": route.get("provider"),
                "account": route.get("account"),
                "model": route.get("model"),
                "eligible": True,
                "score": 0.0,
                "effective_score": 0.0,
                "reason": "paid_fallback" if is_paid else "available",
            })

    # The Router alone decides which model serves a level (Monsieur, 17/12/2026): its order is the tier's model, then
    # its substitutes. Surplus and cache only choose between accounts of the same model, never between models.
    model_rank: dict[str, int] = {}
    for _, route, _ in subs_eval:
        model_rank.setdefault(str(route.get("model") or ""), len(model_rank))

    def rank(x: tuple[int, dict, dict]) -> int:
        return model_rank[str(x[1].get("model") or "")]

    if priority == "background":
        # Background: the Router's first model with quota left for background work, on its best account.
        eligible_subs = [x for x in subs_eval if x[2]["eligible"]]
        ineligible_subs = [x for x in subs_eval if not x[2]["eligible"]]
        eligible_subs.sort(key=lambda x: (rank(x), -x[2]["effective_score"], x[0]))
        ordered_subs = [r for _, r, _ in eligible_subs]
        # Keep ineligible only if access_policy != subscription_only? Actually skip ineligible background subscriptions
        # so background NEVER violates interactive reserve; if access_policy == 'any', non-paid / paid fallbacks remain.
        if access_policy == "subscription_only":
            ordered_plan = ordered_subs
        else:
            ordered_plan = ordered_subs + [r for _, r in other_routes]
    else:
        # Interactive: keep primary model's eligible accounts first (ordered dynamically by cache-sticky + surplus),
        # then substitute models in the Router's order (accounts of one model by cache-sticky + surplus), then spent/other routes.
        # Note: if primary model has NO eligible/cool accounts, substitutes automatically lead!
        primary_ok = [x for x in subs_eval if x[2]["eligible"] and not x[1].get("substitute_for")]
        sub_ok = [x for x in subs_eval if x[2]["eligible"] and x[1].get("substitute_for")]
        spent_or_blocked = [x for x in subs_eval if not x[2]["eligible"]]

        # Within primary model's multiple accounts (e.g. anthropic-pro vs anthropic-pro-2):
        # cache-sticky wins if healthy; dynamically sort by live surplus only when all accounts carry real meters,
        # else preserve Router's declaration order.
        if all(x[2].get("has_meter") for x in primary_ok):
            primary_ok.sort(key=lambda x: (-int(x[2]["cache_sticky"]), -x[2]["effective_score"], x[0]))
        else:
            primary_ok.sort(key=lambda x: (-int(x[2]["cache_sticky"]), x[0]))
        if all(x[2].get("has_meter") for x in sub_ok):
            sub_ok.sort(key=lambda x: (rank(x), -int(x[2]["cache_sticky"]), -x[2]["effective_score"], x[0]))
        else:
            sub_ok.sort(key=lambda x: (rank(x), -int(x[2]["cache_sticky"]), x[0]))

        reserved_only = [x for x in spent_or_blocked if x[2]["reason"] == "account_reserved"]
        other_blocked = [x for x in spent_or_blocked if x[2]["reason"] != "account_reserved"]

        if access_policy == "subscription_only":
            ordered_plan = [r for _, r, _ in (primary_ok + sub_ok)]
        else:
            # Keep reserved accounts before paid routes (after eligible subscriptions) so gateway's account_reserved
            # audit log stays exact without ever stealing a turn from an eligible account.
            ordered_plan = (
                [r for _, r, _ in primary_ok]
                + [r for _, r, _ in sub_ok]
                + [r for _, r, _ in reserved_only]
                + [r for _, r in other_routes]
                + [r for _, r, _ in other_blocked]
            )

    # Compute aggregate background cadence factor from total eligible subscription surplus
    elig_scores = [ev["score"] for _, _, ev in subs_eval if ev["eligible"]]
    total_surplus = sum(elig_scores)
    if not elig_scores:
        cadence = 0.0
    elif total_surplus >= 2.5:
        cadence = 1.5
    elif total_surplus >= 1.2:
        cadence = 1.0
    elif total_surplus >= 0.4:
        cadence = 0.6
    else:
        cadence = 0.3

    retry_until = None
    if not ordered_plan and access_policy == "subscription_only":
        future = [r for r in resets if r and r > now]
        earliest = min(future) if future else (now + timedelta(seconds=DEFAULT_RETRY_S))
        retry_until = earliest.isoformat()

    meta = {
        "priority": priority,
        "access_policy": access_policy,
        "cadence_factor": cadence,
        "total_surplus_usd_h": round(total_surplus, 3),
        "eligible_subscriptions": len(elig_scores),
        "cache_sticky_route": f"{sticky_hit[0]}/{sticky_hit[1]}" if sticky_hit and sticky_hit[1] else (sticky_hit[0] if sticky_hit else None),
        "cache_age_s": sticky_age_s,
        "cache_prefix_tokens": sticky_prefix_tok,
        "cache_ttl_remaining_s": sticky_ttl_rem_s,
        "retry_until": retry_until,
    }
    return ordered_plan, pool_diag, meta
