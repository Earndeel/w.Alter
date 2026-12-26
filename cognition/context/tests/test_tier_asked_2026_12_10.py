"""The tier the owner asks for himself (2026-12-10: « passe en L3 » ran on the L1 model, judged « everyday »)."""
from walter_context import preflight as pf


def _fake(monkeypatch, answers):
    import walter_memory.llm as llm
    monkeypatch.setattr(pf, "router_tasks", lambda: {})
    monkeypatch.setattr(pf, "decision_chain", lambda: None)
    monkeypatch.setattr(pf, "SIGNALS", "questions")
    monkeypatch.setattr(llm, "decide", lambda *a, **k: {"answers": answers, "model": "fake"})


def test_named_tier_reads_requests_not_mentions():
    assert pf.named_tier("Oula alors passe en L3 est fait en sorte que On puisse lire les video") == "L3"
    assert pf.named_tier("L2") == "L2"
    assert pf.named_tier("mets le niveau 2") == "L2"
    assert pf.named_tier("repasse en auto") == "auto"
    assert pf.named_tier("pourquoi le L3 coûte cher") is None
    assert pf.named_tier("ouvre /tmp/L3.txt") is None
    assert pf.named_tier("en 2 minutes") is None


def test_asked_tier_is_relative_to_the_current_one():
    assert pf.asked_tier("higher", "L1") == "L2"
    assert pf.asked_tier("higher", "L2") == "L3"
    assert pf.asked_tier("higher", "L3") == "L3"
    assert pf.asked_tier("higher", None) == "L2"
    assert pf.asked_tier("highest", "L1") == "L3"
    assert pf.asked_tier("normal", "L3") == "auto"
    assert pf.asked_tier("none", "L1") is None


def test_a_named_tier_beats_the_judged_one(monkeypatch):
    _fake(monkeypatch, {"act": {"choice": "continue"}, "plan": {"choice": "thread"}, "model_level": {"choice": "L1"}})
    p = pf.run(pf.Request(turn_id="t", message="passe en L3 et fais en sorte qu'on puisse lire les vidéos dans le portal"))
    assert p.model_profile.level == "L3"
    assert p.decision["tier_asked"] == "L3" and p.decision["tier_by"] == "named" and p.decision["tier_judged"] == "L1"


def test_the_decision_reads_a_wish_for_a_better_model(monkeypatch):
    _fake(monkeypatch, {"act": {"choice": "continue"}, "plan": {"choice": "thread"}, "model_level": {"choice": "L1"},
                        "tier_asked": {"choice": "higher"}})
    prev = pf.Exchange(message="fais la vidéo", answer="c'est fait", age_s=30, thread_id="task:x", model_level="L2")
    p = pf.run(pf.Request(turn_id="t", message="prends une gamme supérieure pour corriger ça", previous=prev))
    assert p.model_profile.level == "L3" and p.decision["tier_by"] == "asked"


def test_an_asked_tier_never_lowers_the_judged_one(monkeypatch):
    _fake(monkeypatch, {"act": {"choice": "continue"}, "plan": {"choice": "thread"}, "model_level": {"choice": "L3"},
                        "tier_asked": {"choice": "higher"}})
    p = pf.run(pf.Request(turn_id="t", message="un meilleur modèle pour cette synthèse"))
    assert p.model_profile.level == "L3"


def test_no_wish_keeps_the_judged_tier(monkeypatch):
    _fake(monkeypatch, {"act": {"choice": "new"}, "plan": {"choice": "none"}, "model_level": {"choice": "L2"},
                        "tier_asked": {"choice": "none"}})
    p = pf.run(pf.Request(turn_id="t", message="compare ces deux offres"))
    assert p.model_profile.level == "L2" and p.decision["tier_by"] == "decision" and "tier_asked" not in p.decision


def test_a_short_reply_carries_on_at_the_previous_tier():
    prev = pf.Exchange(message="lance le rendu ?", answer="60 crédits, je lance ?", age_s=20, thread_id="task:x",
                       model_level="L3")
    p = pf.run(pf.Request(turn_id="t", message="oui", previous=prev))
    q = pf.run(pf.Request(turn_id="t", message="et le prix ?", previous=prev))
    assert q.fast_path == "short_reply" and q.model_profile.level == "L1" and q.decision["tier_by"] == "rule"
    assert p.fast_path == "short_reply" and p.model_profile.level == "L3" and p.decision["tier_by"] == "inherited"


def test_a_short_reply_naming_a_tier_pins_it():
    prev = pf.Exchange(message="x", answer="y", age_s=20, thread_id="task:x", model_level="L1")
    p = pf.run(pf.Request(turn_id="t", message="passe en L3", previous=prev))
    assert p.model_profile.level == "L3" and p.decision["tier_asked"] == "L3" and p.decision["tier_by"] == "named"


def test_back_to_auto_in_a_short_reply_unpins_at_the_everyday_tier():
    prev = pf.Exchange(message="x", answer="y", age_s=20, thread_id="task:x", model_level="L3")
    p = pf.run(pf.Request(turn_id="t", message="repasse en auto", previous=prev))
    assert p.model_profile.level == "L1" and p.decision["tier_asked"] == "auto" and p.decision["tier_by"] == "named"


def test_an_agreement_read_by_the_decision_keeps_the_tier_it_approves(monkeypatch):
    _fake(monkeypatch, {"act": {"choice": "approve"}, "plan": {"choice": "thread"}, "model_level": {"choice": "L1"},
                        "tier_asked": {"choice": "none"}})
    prev = pf.Exchange(message="lance ?", answer="60 crédits, je lance ?", age_s=900, model_level="L3")
    p = pf.run(pf.Request(turn_id="t", message="ok c'est bon tu peux lancer le rendu maintenant", previous=prev))
    assert p.model_profile.level == "L3" and p.decision["tier_by"] == "inherited"
