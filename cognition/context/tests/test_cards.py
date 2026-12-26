"""The Router's card drives the cache rules (Router lot 2, 22/12/2026); without it, the decision of before."""
import json
import subprocess
import time

import pytest

from walter_context import cards, load
from walter_context.compress import live, window
from tests.test_window import MIN, NOW, REL, turn

CFG = load()
OPUS = {"model_id": "claude-opus-5-6", "provider": "claude-pro", "context": {"effective": 120000, "hard": 180000},
        "cache": {"mode": "breakpoints", "ttl_s": 290, "read_factor": 0.05, "write_factor": 1.25, "quota_read_factor": 0.04}}
SOL = {"model_id": "gpt-6-2-sol", "provider": "codex", "context": {"effective": 96000, "hard": 160000},
       "cache": {"mode": "prefix", "ttl_s": 480, "read_factor": 0.05, "write_factor": 1.25}}


@pytest.fixture
def router(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    state = {"asked": [], "say": {"--poste general/L2": SOL, "claude-opus-5-6@claude-pro": OPUS}, "slow": False}

    def run(cmd, **kw):
        state["asked"].append(" ".join(cmd[2:-1]))
        if state["slow"]:
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        out = state["say"].get(state["asked"][-1])
        return subprocess.CompletedProcess(cmd, 0 if out else 1, json.dumps(out), "")
    monkeypatch.setattr(cards.subprocess, "run", run)
    monkeypatch.setattr(cards.subprocess, "Popen", lambda *a, **k: state["asked"].append("refresh"))
    return state


def test_the_same_tier_reads_the_card_of_the_route_that_answered(router):
    p, name, same = cards.profile_for(CFG, "walter/auto", "general/L3", "claude-pro/claude-opus-5-6", "general/L3")
    assert (p.cache_ttl_s, p.cached_cost, p.write_cost, p.effective_budget) == (290, 0.04, 1.25, 120000)
    assert name == "claude-opus-5-6@claude-pro" and same


def test_another_tier_reads_its_own_card_and_the_cache_is_cold(router):
    msgs = turn(1, NOW - 2 * MIN, tool_chars=60_000)
    kw = dict(model="walter/auto", now_ms=NOW, cfg=CFG, rel=REL, route="claude-pro/claude-opus-5-6", route_poste="general/L3")
    kept = window.decide(msgs, poste="general/L3", **kw)
    moved = window.decide(msgs, poste="general/L2", **kw)
    assert (kept["card"], kept["warm"]) == ("claude-opus-5-6@claude-pro", True)
    assert (moved["card"], moved["warm"]) == ("gpt-6-2-sol@codex", False)


def test_a_router_absent_or_slow_changes_nothing_and_is_not_asked_at_every_message(router):
    msgs = turn(1, NOW - 2 * MIN, tool_chars=60_000)
    kw = dict(model="walter/auto", now_ms=NOW, cfg=CFG, rel=REL)
    before = window.decide(msgs, **kw)
    router["slow"] = True
    for _ in range(3):
        after = window.decide(msgs, poste="general/L3", route="claude-pro/claude-opus-5-6", route_poste="general/L3", **kw)
        assert after == before and after["card"] == "fallback:walter/*"
    assert len(router["asked"]) == 1


def test_an_old_card_serves_while_it_is_refreshed_and_outlives_an_outage(router):
    key = "route:claude-pro/claude-opus-5-6"
    cards._write(key, {"at": time.time() - 99_999, "card": OPUS})
    assert cards.get(key) == OPUS and router["asked"] == ["refresh"]
    router["slow"] = True
    assert cards.ask(key) == OPUS


def test_a_malformed_card_falls_back(router):
    router["say"]["claude-opus-5-6@claude-pro"] = {"cache": {"mode": "prefix"}}
    assert cards.profile_for(CFG, "walter/auto", route="claude-pro/claude-opus-5-6")[1] == "fallback:walter/*"


def test_the_live_observation_names_the_card_it_priced_with(router):
    call = {"id": "c1", "function": {"name": "read", "arguments": "{}"}}
    msgs = [{"role": "user", "content": "x"}, *[m for _ in range(6) for m in (
        {"role": "assistant", "content": "", "tool_calls": [call]}, {"role": "tool", "tool_call_id": "c1", "content": "y" * 9000})]]
    out = live.observe(msgs, model="walter/auto", step=6, route="claude-pro/claude-opus-5-6")
    assert out["card"] == "claude-opus-5-6@claude-pro"
