"""Discretion ≠ confidentiality (Monsieur 05/12/2026): intimate points are understood but shown only when the message
touches that sphere; an outgoing message that touches it asks the owner first."""
from walter_memory import privacy, understanding


def test_discreet_vocabulary():
    assert privacy.discreet("Sa vie sentimentale reste discrète")
    assert privacy.discreet("relation amoureuse en 2022")
    assert privacy.discreet("il gère ses émotions par le sport")
    assert not privacy.discreet("rupture de stock chez le fournisseur")
    assert not privacy.discreet("parcours professionnel : data analyst à Bangkok")
    assert not privacy.discreet(None, "")


def test_gate_holds_intimate_points_unless_the_message_touches_them():
    pts = [{"aspect": "parcours", "text": "data analyst"}, {"aspect": "vie sentimentale", "text": "en couple depuis 2024"}]
    keep, held = understanding._discreet_gate(pts, "quel est mon métier ?")
    assert [p["aspect"] for p in keep] == ["parcours"] and held == 1
    keep, held = understanding._discreet_gate(pts, "parle-moi de ma vie sentimentale")
    assert len(keep) == 2 and held == 0
    assert understanding._held(1, "memory_view(entity:owner)") and not understanding._held(0, "x")


def test_disclosure_names_the_intimate_rule():
    res = {"action": "ask", "reasons": [{"rule": "intimate", "action": "ask"}]}
    from walter_memory import disclosure
    assert "vie intime" in disclosure.explain(res)
