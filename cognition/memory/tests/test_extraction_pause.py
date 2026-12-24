"""Owner's pause of the extraction chain (2026-11-14): no model call, nothing claimed, health not alarmed."""
from walter_memory import extract2, organic


def _paused(monkeypatch, stages=None):
    cur = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**cur, "extraction": {"mode": "paused"}, "stages": stages or {}})


def test_default_is_active_and_the_switch_reads_paused(monkeypatch):
    cur = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**cur, "extraction": {"mode": "active"}, "stages": {}})
    assert organic.extraction_paused() is False
    _paused(monkeypatch)
    assert organic.extraction_paused() is True


def test_paused_chain_claims_nothing_and_calls_no_model(monkeypatch):
    _paused(monkeypatch)
    monkeypatch.setattr(extract2, "claim", lambda *a, **k: (_ for _ in ()).throw(AssertionError("claimed")))
    no_model = lambda *a, **k: (_ for _ in ()).throw(AssertionError("model called"))   # noqa: E731
    r = extract2.tick(chat=no_model)
    assert r["paused"] is True and r["segments"] == 0


def test_each_stage_has_its_own_switch_and_an_absent_one_follows_extraction(monkeypatch):
    """A2 (2026-11-19): extraction, understanding, episode summaries switch apart; an older config with
    only [extraction] mode keeps its meaning for all."""
    _paused(monkeypatch, {"understanding": "active"})
    assert organic.stage("understanding") == {"mode": "active", "from": "stages"}
    assert organic.stage("episode_summaries") == {"mode": "paused", "from": "extraction"}
    assert organic.paused("extraction") and organic.extraction_paused()
    assert set(organic.stages()) == {"extraction", "catchup", "reconcile_existing", "retype", "episode_summaries",
                                     "reconsolidation_universal", "understanding", "investigation", "history"}
    cur = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**cur, "extraction": {"mode": "active"},
                                                      "stages": {"extraction": "paused"}})
    assert organic.extraction_paused() and not organic.paused("understanding")


def test_deep_investigations_have_their_own_switch_and_follow_understanding_without_one(monkeypatch):
    """24/12/2026: the cards come back, the deep investigations (a hundred times dearer) stay paused."""
    from walter_memory import investigate
    _paused(monkeypatch, {"understanding": "active", "investigation": "paused"})
    assert organic.paused("investigation") and not organic.paused("understanding")
    assert investigate.run_due() == {"status": "paused"} and investigate.consider("entity:x") == {"status": "paused"}
    _paused(monkeypatch, {"understanding": "active"})
    assert not organic.paused("investigation")
    _paused(monkeypatch, {"understanding": "paused"})
    assert organic.paused("investigation")
