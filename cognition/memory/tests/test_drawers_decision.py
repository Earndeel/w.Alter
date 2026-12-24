"""La petite décision choisit les tiroirs, une fois par message ; sinon les mots."""
import time

import pytest

from walter_memory import drawers, llm, organic


@pytest.fixture()
def asked(monkeypatch):
    cur = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**cur, "kardex": {**(cur.get("kardex") or {}), "drawers_decision": "on"}})
    drawers._asked.clear()
    seen, box = [], {"p": {}}

    def decide(state, questions, **kw):
        seen.append(state["message"])
        if isinstance(box["p"], Exception):
            raise box["p"]
        time.sleep(box.get("wait", 0))
        return {"answers": {"case": {"choice": "x", "probabilities": box["p"]}}}
    monkeypatch.setattr(llm, "decide", decide)
    yield seen, box
    drawers._asked.clear()


def test_a_rule_that_agrees_completes_the_decision(asked):
    asked[1]["p"] = {"identite.naissance": 0.9, "identite.langues": 0.05}
    c = drawers.choose("c'est quand l'anniversaire d'Alma")
    assert c.keys[0] == "identite.naissance" and c.size == "ligne"


def test_a_rule_set_off_by_another_word_is_left_out(asked):
    asked[1]["p"] = {"famille_et_entourage.animaux": 0.9}
    q = "comment il s'appelle le chat de Nora, il était malade je crois"
    assert "sante.problemes_de_sante" in drawers.for_question(q, names=["Nora"]).keys
    assert drawers.choose(q, names=["Nora"]).keys == ("famille_et_entourage.animaux",)


def test_the_decision_opens_the_likely_drawers_only(asked):
    asked[1]["p"] = {"famille_et_entourage.enfants": 0.8, "famille_et_entourage.couple_actuel": 0.1, "identite.langues": 0.01, "invente": 0.09}
    c = drawers.choose("Karim il a combien de gosses", names=["Karim"])
    assert c.keys == ("famille_et_entourage.enfants", "famille_et_entourage.couple_actuel") and c.by == "decision"
    drawers.choose("Karim il a combien de gosses", names=["Mina"])
    assert len(asked[0]) == 1


def test_nothing_precise_keeps_the_usual_card(asked):
    asked[1]["p"] = {"=defaut": 0.6, "travail_et_competences.talents": 0.3}
    assert drawers.choose("j'ai croisé Karim au marché", names=["Karim"]).keys == ()


def test_without_an_answer_the_words_choose(asked, monkeypatch):
    q = "Karim a trouvé un boulot dans le nettoyage"
    asked[1]["p"] = RuntimeError("no route")
    assert drawers.choose(q, names=["Karim"]) == drawers.for_question(q, names=["Karim"])
    asked[1].update(p={"identite.langues": 1.0}, wait=0.3)
    monkeypatch.setattr(drawers, "ASK_WAIT_S", 0.05)
    assert drawers.choose(q, names=["Karim"]) == drawers.for_question(q, names=["Karim"])
