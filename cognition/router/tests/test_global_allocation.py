"""Tests for centralized dynamic multi-subscription & multi-account allocation in Walter Router."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from walter_router.serve import allocation, execution
from tests.test_gateway_telemetry import gateway, post

NOW = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)


def _route(provider: str, model: str, *, account: str | None = None, weekly: float = 10.0,
           session: float = 10.0, reset_hours: float = 72.0, session_reset_h: float = 3.0,
           cap_month: float | None = None, access: str = "subscription", substitute_for: str | None = None) -> dict:
    r = {"provider": provider, "model": model, "access": access}
    if account:
        r["account"] = account
    if substitute_for:
        r["substitute_for"] = substitute_for
    if access == "subscription":
        r["subscription"] = {
            "quota_used_percent": weekly,
            "session_used_percent": session,
            "resets_at": (NOW + timedelta(hours=reset_hours)).isoformat(),
            "session_resets_at": (NOW + timedelta(hours=session_reset_h)).isoformat(),
            **({"capacity_usd_month": cap_month} if cap_month is not None else {}),
        }
    return r


RESERVED = {
    "anthropic-pro": {
        "agents": ["engine"],
        "channels": ["owner"],
        "background_surplus": {"max_weekly_percent": 75, "max_session_percent": 55,
                               "expiry_hours": 24, "expiry_max_weekly_percent": 92, "weight": 1.0},
    },
    "anthropic-pro-2": {
        "agents": ["devboard", "engine"],
        "channels": ["owner"],
        "background_surplus": {"max_weekly_percent": 70, "max_session_percent": 50,
                               "expiry_hours": 24, "expiry_max_weekly_percent": 90, "weight": 0.7},
    },
}


def setup_function():
    allocation.reset_runtime_state()


def test_same_model_accounts_prefer_cooler_5h_and_higher_surplus():
    # account_order dampens a hot 5h window (>= 80%) so the cooler account leads
    a1 = {"sub_id": "anthropic-pro", "used_percent": 20, "weekly_resets_at": NOW + timedelta(hours=80),
          "session_used_percent": 92}
    a2 = {"sub_id": "anthropic-pro-2", "used_percent": 20, "weekly_resets_at": NOW + timedelta(hours=80),
          "session_used_percent": 15}
    assert [c["sub_id"] for c in execution.account_order([a1, a2], NOW)] == ["anthropic-pro-2", "anthropic-pro"]


def test_background_follows_the_router_order_of_models():
    # Live-like snapshot: openai-plus at 80% weekly ($190/mo), google-ai-pro at 64% (5h 55%),
    # anthropic-pro at 20% (5h 18%, resets 83h), anthropic-pro-2 at 3% (5h 31%, resets 163h)
    plan = [
        _route("codex", "gpt-6.2-sol", weekly=80, session=4, reset_hours=46, cap_month=190),
        _route("antigravity", "gemini-4-neon", weekly=64, session=55, reset_hours=115, cap_month=2157, substitute_for="gpt-6-2-sol/low"),
        _route("claude-pro", "claude-sonnet-5-5", account="anthropic-pro", weekly=20, session=18, reset_hours=83, cap_month=1265, substitute_for="gpt-6-2-sol/low"),
        _route("claude-pro", "claude-sonnet-5-5", account="anthropic-pro-2", weekly=3, session=31, reset_hours=163, cap_month=1265, substitute_for="gpt-6-2-sol/low"),
        _route("openrouter", "openai/gpt-6.2-sol", access="paid"),
    ]
    ordered, diag, meta = allocation.order_routes(
        plan, priority="background", access_policy="subscription_only",
        agent="walter-memory", reserved_rules=RESERVED, now=NOW,
    )
    # Paid route must be excluded; openai-plus at 80% stays usable in background (Monsieur 08/12: up to 85%, 17/12)
    keys = [(r["provider"], r.get("account")) for r in ordered]
    assert ("openrouter", None) not in keys
    # the Router's order of models, whatever each plan's surplus (Monsieur 17/12: only the Router picks the model);
    # surplus only orders the two Claude accounts (anthropic-pro expires first)
    assert keys == [("codex", None), ("antigravity", None), ("claude-pro", "anthropic-pro"), ("claude-pro", "anthropic-pro-2")]
    assert meta["cadence_factor"] >= 1.0


def test_background_yields_to_interactive_when_5h_session_rises():
    # anthropic-pro 5h jumps to 60% (>= 55% soft reserve) -> yields cleanly to google-ai-pro / anthropic-pro-2!
    plan = [
        _route("claude-pro", "claude-sonnet-5-5", account="anthropic-pro", weekly=20, session=60, reset_hours=83, cap_month=1265),
        _route("antigravity", "gemini-4-neon", weekly=50, session=40, reset_hours=100, cap_month=2157, substitute_for="x"),
    ]
    ordered, diag, _ = allocation.order_routes(
        plan, priority="background", access_policy="subscription_only",
        agent="walter-memory", reserved_rules=RESERVED, now=NOW,
    )
    assert [(r["provider"], r.get("account")) for r in ordered] == [("antigravity", None)]
    assert diag[0]["reason"] == "interactive_reserve:session"


def test_expiring_quota_is_not_wasted_in_final_24h():
    # anthropic-pro at 82% weekly (>75% normal limit) BUT resetting in 10h (<24h) and cool 5h (20%) -> allowed!
    plan = [
        _route("claude-pro", "claude-sonnet-5-5", account="anthropic-pro", weekly=82, session=20, reset_hours=10, cap_month=1265),
    ]
    ordered, _, _ = allocation.order_routes(
        plan, priority="background", access_policy="subscription_only",
        agent="walter-memory", reserved_rules=RESERVED, now=NOW,
    )
    assert len(ordered) == 1 and ordered[0]["account"] == "anthropic-pro"


def test_prompt_cache_stickiness_preserves_warm_account_until_hot():
    r1 = _route("claude-pro", "claude-opus-5-5", account="anthropic-pro", weekly=40, session=20, reset_hours=80, cap_month=1265)
    r2 = _route("claude-pro", "claude-opus-5-5", account="anthropic-pro-2", weekly=35, session=20, reset_hours=80, cap_month=1265)
    allocation.record_success("sess-42", r1, now_ts=1000.0)
    ordered, _, meta = allocation.order_routes(
        [r2, r1], priority="interactive", access_policy="any",
        agent="engine", reserved_rules=RESERVED, session_key="sess-42", now=NOW, now_ts=1100.0,
    )
    assert ordered[0]["account"] == "anthropic-pro"
    assert meta["cache_sticky_route"] == "claude-pro/anthropic-pro"


def test_gateway_subscription_only_blocks_paid_spill_with_429(tmp_path, monkeypatch):
    ns = gateway(tmp_path, monkeypatch)
    ns["decision"] = lambda task: {
        "model_id": "gpt-6-2-sol",
        "execution": [
            _route("codex", "gpt-6.2-sol", weekly=99, session=99, reset_hours=48, cap_month=190),
            _route("openrouter", "openai/gpt-6.2-sol", access="paid"),
        ],
    }
    called = []
    async def fake_start(route, kwargs, stream, waits=None):
        called.append(route["provider"])
        raise AssertionError("paid route must never be invoked under subscription_only")
    ns["start_completion"] = fake_start
    app = ns["build_app"]()
    r = post(app, {"model": "memory_extraction", "messages": [{"role": "user", "content": "hi"}]},
             headers={"X-Walter-Priority": "background", "X-Walter-Access-Policy": "subscription_only"})
    assert r.status_code == 429
    body = r.json()
    assert body["error"]["message"] == "subscriptions_busy"
    assert body["error"]["until"] is not None
    assert called == []


def test_gateway_allocation_endpoint_returns_live_selection(tmp_path, monkeypatch):
    ns = gateway(tmp_path, monkeypatch)
    ns["reserved_accounts"] = lambda: RESERVED
    ns["decision"] = lambda task: {
        "model_id": "gpt-6-2-sol",
        "execution": [
            _route("codex", "gpt-6.2-sol", weekly=80, session=5, reset_hours=40, cap_month=190),
            _route("claude-pro", "claude-sonnet-5-5", account="anthropic-pro", weekly=15, session=10, reset_hours=70, cap_month=1265, substitute_for="gpt-6-2-sol/low"),
            _route("openrouter", "openai/gpt-6.2-sol", access="paid"),
        ],
    }
    app = ns["build_app"]()

    async def call():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            return await c.get("/v1/allocation",
                               params={"task": "memory_extraction", "priority": "background", "access_policy": "subscription_only"},
                               headers={"Authorization": "Bearer fixture-token"})
    r = asyncio.run(call())
    assert r.status_code == 200
    d = r.json()
    assert d["selected"]["provider"] == "codex"   # the tier's own model while its quota lasts
    assert d["cadence_factor"] > 0


def test_antigravity_oauth_enforces_thinking_token_floor(monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "llm"))
    import antigravity_oauth
    monkeypatch.setattr(antigravity_oauth, "bridge", lambda cfg: ("http://127.0.0.1:1", "k"))
    cfg = {"verified_models": ["gemini-4-neon-low", "gemini-4-neon-medium", "gemini-4-neon-high"]}
    out_low = antigravity_oauth.litellm_kwargs({"model": "gemini-4-neon", "reasoning": "low"},
                                               {"messages": [], "max_tokens": 1200}, cfg)
    assert out_low["max_tokens"] == 6000
    out_high = antigravity_oauth.litellm_kwargs({"model": "gemini-4-neon", "reasoning": "high"},
                                                {"messages": [], "max_tokens": 2000}, cfg)
    assert out_high["max_tokens"] == 12000
    out_big = antigravity_oauth.litellm_kwargs({"model": "gemini-4-neon", "reasoning": "low"},
                                               {"messages": [], "max_tokens": 16000}, cfg)
    assert out_big["max_tokens"] == 16000


def test_marginal_cost_favors_warm_claude_prefix_and_expires_after_ttl():
    r_warm = _route("claude-pro", "claude-sonnet-5-5", account="anthropic-pro", weekly=35, session=25, reset_hours=100, cap_month=1265)
    r_cold = _route("claude-pro", "claude-sonnet-5-5", account="anthropic-pro-2", weekly=20, session=20, reset_hours=80, cap_month=1265)
    # Record 3,200 cached prefix tokens on anthropic-pro at t=1000
    allocation.record_success("extract2:human:abc", r_warm, now_ts=1000.0, prefix_tokens=3200)
    # 60s later (inside 290s 5m TTL) with a 5,000-token call: warm anthropic-pro marginal_cost_factor ~0.39 vs cold 1.125 (~2.88x gap!)
    ordered, diag, meta = allocation.order_routes(
        [r_cold, r_warm], priority="background", access_policy="subscription_only",
        agent="walter-memory", reserved_rules=RESERVED, session_key="extract2:human:abc",
        est_input_tokens=5000, now=NOW, now_ts=1060.0,
    )
    assert ordered[0]["account"] == "anthropic-pro"
    assert meta["cache_sticky_route"] == "claude-pro/anthropic-pro"
    assert meta["cache_prefix_tokens"] == 3200
    assert meta["cache_ttl_remaining_s"] == 230.0
    warm_diag = next(d for d in diag if d["account"] == "anthropic-pro")
    cold_diag = next(d for d in diag if d["account"] == "anthropic-pro-2")
    assert warm_diag["marginal_cost_factor"] < 0.45
    assert cold_diag["marginal_cost_factor"] > 1.05

    # 310s later (past Claude 290s 5m TTL): warm cache expired -> cooler/higher-surplus cold account wins cleanly!
    ordered_exp, _, meta_exp = allocation.order_routes(
        [r_cold, r_warm], priority="background", access_policy="subscription_only",
        agent="walter-memory", reserved_rules=RESERVED, session_key="extract2:human:abc",
        est_input_tokens=5000, now=NOW, now_ts=1310.0,
    )
    assert meta_exp["cache_sticky_route"] is None
    assert ordered_exp[0]["account"] == "anthropic-pro-2"


def test_non_caching_provider_gets_no_false_cache_bonus():
    r_agy = _route("antigravity", "gemini-4-neon", weekly=30, session=20, reset_hours=100, cap_month=2157)
    r_claude = _route("claude-pro", "claude-sonnet-5-5", account="anthropic-pro", weekly=25, session=20, reset_hours=80, cap_month=1265)
    # Antigravity has empirically 0s cache TTL: record_success must NOT grant it a fake warm bonus
    allocation.record_success("extract2:agent:xyz", r_agy, now_ts=1000.0, prefix_tokens=0)
    assert allocation.get_affinity_entry("extract2:agent:xyz", now_ts=1010.0) is None
    # A warm prefix on another model does not move the Router's order of models
    allocation.record_success("extract2:agent:xyz", r_claude, now_ts=1000.0, prefix_tokens=3200)
    ordered, diag, _ = allocation.order_routes(
        [r_agy, r_claude], priority="background", access_policy="subscription_only",
        agent="walter-memory", reserved_rules=RESERVED, session_key="extract2:agent:xyz",
        est_input_tokens=4500, now=NOW, now_ts=1040.0,
    )
    assert ordered[0]["provider"] == "antigravity"
    agy_d = next(d for d in diag if d["provider"] == "antigravity")
    assert agy_d["cache_sticky"] is False and agy_d["marginal_cost_factor"] == 1.0


def test_gateway_want_json_merges_into_single_system_block(tmp_path, monkeypatch):
    ns = gateway(tmp_path, monkeypatch)
    msgs = [{"role": "system", "content": "Tu es Walter."}, {"role": "user", "content": "Dis bonjour."}]
    merged = ns["_with_json_instruction"](msgs, {"type": "json_object"})
    assert len(merged) == 2
    assert merged[0]["role"] == "system"
    assert merged[0]["content"].startswith("Tu es Walter.")
    assert "JSON" in merged[0]["content"]
    # Without existing system message, prepends cleanly
    no_sys = ns["_with_json_instruction"]([{"role": "user", "content": "hi"}], {"type": "json_object"})
    assert len(no_sys) == 2 and no_sys[0]["role"] == "system"
