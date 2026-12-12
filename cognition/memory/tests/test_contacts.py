"""Address books read deterministically (2026-12-04): a shared number never ties two people, the card's statements."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import contacts  # noqa: E402


def card(name, phones=(), emails=(), book="mac", **kw):
    base = {"book": book, "id": f"{book}:{name}", "name": name, "nickname": None, "phones": list(phones),
            "emails": list(emails), "birthday": None, "organization": None, "job": None, "relations": [], "city": None,
            "country": None, "modified": None}
    return base | kw


def test_a_number_on_two_peoples_cards_is_not_used_to_tie_them():
    a, b = card("Anne Durand", ["+33 6 12 34 56 78"]), card("Paul Martin", ["0033612345678", "+33 7 00 00 00 01"])
    assert contacts.unshare([a, b]) == 1
    assert contacts.phones(a) == [] and contacts.phones(b) == ["+33700000001"] and a["shared"] == 1


def test_the_same_person_in_both_books_keeps_the_key():
    a, b = card("Anne Durand", emails=["a@x.fr"], book="google"), card("Anne D", emails=["a@x.fr"])
    assert contacts.unshare([a, b]) == 0 and b["emails"] == ["a@x.fr"]


def test_facts_keep_what_the_card_states_and_the_record_never_copies_numbers():
    c = card("Anne Durand", ["+33612345678"], ["a@x.fr"], birthday={"month": 9, "day": 29},
             relations=[{"name": "Paul", "label": "frère"}], city="Lyon")
    f = contacts.facts(c)
    assert f["birthday"] == {"month": 9, "day": 29} and f["relations"][0]["label"] == "frère" and f["books"] == ["mac"]
    md = contacts.record([c])
    assert "Anniversaire : 29 septembre" in md and "612345678" not in md and "a@x.fr" not in md
    assert contacts.RAW_NAME.match("+33 6 12 34 56 78") and contacts.RAW_NAME.match("a@x.fr")
    assert not contacts.RAW_NAME.match("Anne Durand")
