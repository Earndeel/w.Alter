"""The deterministic dedupe never drops a meaningful difference (Monsieur 06/12/2026): value, date, author, negation,
condition, temporality — those go to the reconciliation, as before the rule."""
from walter_memory import knowledge


def _c(text, **k):
    return {"item_id": "c1", "kind": "fact", "content": text, "events": ["e1"], **k}


def _st(text, **k):
    return {"kind": "fact", "text": text, "cited": [{"event_id": "e1"}], **k}


def test_same_claim_from_the_same_message_is_confirmed():
    assert knowledge.deterministic(_st("Irene travaille dans une agence de voyage à Taipei"),
                                   [_c("Irene travaille dans une agence de voyage a Taipei aussi")])[2] in ("same_text", "same_message")


def test_meaningful_differences_are_never_the_same():
    base = "Irene part à Bali avec sa sœur pour les vacances de fin d'année"
    for other in ("Irene ne part pas à Bali avec sa sœur pour les vacances de fin d'année",
                  "Irene part à Bali avec sa sœur pour les vacances de fin d'année si elle a ses congés",
                  "Irene part à Bali avec sa sœur pour les vacances de fin d'année 2027",
                  "Irene part à Bali avec sa sœur demain pour les vacances de fin d'année",
                  "Irene était partie à Bali avec sa sœur pour les vacances de fin d'année"):
        assert knowledge.deterministic(_st(other), [_c(base)]) is None, other


def test_another_author_is_not_a_confirmation_of_the_same_words():
    t = "Le dîner est prévu chez Annie samedi"
    assert knowledge.deterministic(_st(t, epistemic_v="contact_said"), [_c(t, epistemic="owner_said")]) is None
    assert knowledge.deterministic(_st(t, epistemic_v="owner_said"), [_c(t, epistemic="owner_said")])[0] == "confirms"
