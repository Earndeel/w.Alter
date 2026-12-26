"""Memory's background work keeps to its share of each subscription's week (owner, 23/12/2026: « 15 % de la semaine »).
Reading (search, decisions, voice notes, a request of the owner) is never held."""
from datetime import datetime, timedelta, timezone

import pytest

from walter_memory import llm, organic, quota

NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    quota._SHARES.clear()
    monkeypatch.setattr(quota, "share_limits", lambda: {"openai-plus": 15.0, "anthropic-pro": 15.0})
    monkeypatch.setattr(quota, "_meter", lambda sub: {"used_percent": 40, "resets_at": (NOW + timedelta(days=3)).isoformat()})


def test_below_the_share_runs():
    assert quota.share_verdict(14.9, 15)["ok"] is True


def test_share_spent_waits():
    assert quota.share_verdict(15.0, 15)["ok"] is False


def test_unknown_measure_holds_the_background():
    assert quota.share_verdict(None, 15)["ok"] is False


def test_reading_is_never_gated():
    for processor in ("search.rerank", "context.understanding_rerank", "walter-context-preflight", "media.stt",
                      "agent_memory.reflect", "skills.judge.auto"):
        assert llm.share_applies(processor) is False


def test_background_work_is_gated():
    for processor in ("l3.extract", "memory.understanding", "memory.dimensions", "memory.retype", "episodic.plans"):
        assert llm.share_applies(processor) is True
    assert llm.share_applies("anything", priority="background") is True


def test_a_subscription_without_a_share_is_free():
    assert quota.memory_share("google-ai-pro")["ok"] is True


def test_the_share_sums_the_points_of_the_week(monkeypatch):
    monkeypatch.setattr(quota, "_week_calls", lambda sub, start: [{"provider": "codex", "model_id": "m", "in": 1, "cached": 0, "out": 1}])
    monkeypatch.setattr(quota, "_router_points", lambda calls: [9.0, 7.5])
    v = quota.memory_share("openai-plus")
    assert v["ok"] is False and v["used"] == 16.5 and v["limit"] == 15


def test_a_model_the_router_cannot_measure_holds(monkeypatch):
    monkeypatch.setattr(quota, "_week_calls", lambda sub, start: [{"provider": "codex", "model_id": "m", "in": 1, "cached": 0, "out": 1}])
    monkeypatch.setattr(quota, "_router_points", lambda calls: [1.0, None])
    assert quota.memory_share("openai-plus")["ok"] is False


def test_a_lost_measure_keeps_the_last_one(monkeypatch):
    import time
    monkeypatch.setattr(quota, "_week_calls", lambda sub, start: [{"x": 1}])
    monkeypatch.setattr(quota, "_router_points", lambda calls: [2.0])
    assert quota.memory_share("openai-plus")["ok"] is True
    t, v = quota._SHARES["openai-plus"]
    quota._SHARES["openai-plus"] = (t - quota.SHARE_TTL_S - 1, v)
    monkeypatch.setattr(quota, "_router_points", lambda calls: None)
    assert quota.memory_share("openai-plus")["ok"] is True
    quota._SHARES["openai-plus"] = (time.monotonic() - quota.SHARE_KEEP_S - 1, v)
    assert quota.memory_share("openai-plus")["ok"] is False


def test_the_subscription_the_router_would_use_decides(monkeypatch):
    picked = {"provider": "claude-pro", "model": "m", "account": "anthropic-pro"}
    monkeypatch.setattr(quota, "router_allocation", lambda *a, **k: {"selected": picked})
    monkeypatch.setattr(quota, "memory_share", lambda sub: quota.share_verdict(20.0 if sub == "anthropic-pro" else 0.0, 15))
    with pytest.raises(quota.Waiting) as e:
        quota.require_share("memory_extraction", "background")
    assert NOW < e.value.until <= datetime.now(timezone.utc) + timedelta(seconds=quota.SHARE_RECHECK_S)
    picked.update(provider="codex", account=None)
    quota.require_share("memory_extraction", "background")


def test_a_named_model_needs_every_share(monkeypatch):
    monkeypatch.setattr(quota, "memory_share", lambda sub: quota.share_verdict(20.0 if sub == "anthropic-pro" else 0.0, 15))
    with pytest.raises(quota.Waiting):
        quota.require_share(None)


def test_chat_waits_before_any_call(monkeypatch):
    def spent(poste, priority=None):
        raise quota.Waiting({"reason": "part", "until": (NOW + timedelta(hours=1)).isoformat()})
    monkeypatch.setattr(quota, "require_share", spent)
    monkeypatch.setattr(quota, "require", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(llm, "budget_status", lambda b: None)
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: pytest.fail("a call was made"))
    with pytest.raises(quota.Waiting):
        llm.chat([{"role": "user", "content": "x"}], poste="memory_extraction", processor="l3.extract", privacy_class="cloud_allowed")


def test_the_live_extraction_claims_nothing_when_the_share_is_spent(monkeypatch):
    from walter_memory import extract2
    seen = []
    monkeypatch.setattr(organic, "extraction_paused", lambda: False)
    monkeypatch.setattr(quota, "gate", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(quota, "share_gate", lambda *a, **k: {"ok": False, "reason": "part", "until": NOW.isoformat()})
    monkeypatch.setattr(extract2, "note_gate", lambda state, q=None: seen.append(state))
    monkeypatch.setattr(extract2, "claim", lambda *a, **k: pytest.fail("a thread was claimed"))
    assert extract2.tick(1)["quota"]["ok"] is False and seen == ["share"]


def test_background_work_is_announced_as_such_to_the_router(monkeypatch):
    """Without it the Router places dated plans and dimensions on the interactive route, whose share may be used up."""
    seen = {}
    monkeypatch.setattr(quota, "require", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(quota, "require_share", lambda poste, priority=None: seen.update(share=priority))
    monkeypatch.setattr(llm, "budget_status", lambda b: None)
    monkeypatch.setattr(llm, "_gateway_token", lambda: "t")
    monkeypatch.setattr(llm, "_log", lambda **k: None)

    def post(url, headers=None, **k):
        seen["header"] = headers.get("X-Walter-Priority")
        raise RuntimeError("stop")
    monkeypatch.setattr(llm.httpx, "post", post)
    for processor, want in (("episodic.plans", "background"), ("agent_memory.reflect", None)):
        seen.clear()
        with pytest.raises(RuntimeError):
            llm.chat([{"role": "user", "content": "x"}], poste="memory_extraction", processor=processor, privacy_class="cloud_allowed")
        assert seen.get("header") == want and seen.get("share") == want


def test_a_paused_stage_is_not_reported_late(monkeypatch):
    from walter_memory import health
    rows = [{"processor": p, "due": 3, "failing": 2, "oldest_due_s": 9000} for p in ("memory.understanding", "memory.investigation", "episodic.plans")]
    base = organic.settings()
    stages = lambda **k: monkeypatch.setattr(organic, "settings", lambda: {**base, "stages": k})   # noqa: E731
    stages(understanding="paused")                  # the deep investigations follow the cards
    late = health.queue_problems(rows)
    assert len(late) == 2 and all("episodic.plans" in p for p in late)
    stages(understanding="active", investigation="paused")
    assert len(health.queue_problems(rows)) == 4
    stages(understanding="active")
    assert len(health.queue_problems(rows)) == 6
