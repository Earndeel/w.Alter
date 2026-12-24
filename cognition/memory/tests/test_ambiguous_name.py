"""Lot 2.4: a first name several people bear. The clearly closest one is served, as probable; two close ones are not."""
import random
import re
import string
from datetime import datetime, timedelta, timezone

import pytest

from test_certainty_sources import fact, shipped_vocabulary  # noqa: F401
from walter_memory import context, resolve, search
from walter_memory.db import connection

NOW = datetime.now(timezone.utc)


TAG = "".join(random.choices(string.ascii_lowercase, k=6))      # first names nobody else bears in the test database


def person(name):
    with connection() as c:
        return c.execute("""insert into core.entities (entity_type, canonical_name, attributes) values ('person', %s, '{}')
                            returning entity_id::text id""", (own(name),)).fetchone()["id"]


def own(text):
    return re.sub(r"\b(Tiphaine|Solveig|Maelys|Oriane|Ysaline|Bertille)\b", lambda m: m[1] + TAG, text)


def talked(eid, messages, days=2):
    with connection() as c, c.transaction():
        c.execute("""insert into kardex.relationship_baselines (entity_id, window_name, messages, from_me, from_them, last_contact, processor_version)
                     values (%s, 'all', %s, 0, 0, %s, 'pytest')""", (eid, messages, NOW - timedelta(days=days)))


def someone(name, messages, *facts, days=2):
    eid = person(name)
    talked(eid, messages, days)
    search.reindex_derived([str(fact(eid, eid, own(t))) for t in facts])
    return str(eid)


@pytest.fixture
def on(monkeypatch):
    from walter_memory import organic
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": {**base["kardex"], "drawers": "on"}})


def served(question):
    resolve.expire()
    context._PEOPLE_RX_CACHE.clear()
    return str(context.get_context(own(question))["sections"].get("people", "")).replace(TAG, "")


def test_close_person_is_served_as_probable(on):
    someone("Tiphaine Roux", 3000, "Tiphaine travaille comme fleuriste à Nantes")
    someone("Tiphaine Morel", 40, "Tiphaine travaille comme notaire à Lille", days=300)
    text = served("elle fait quoi comme travail Tiphaine ?")
    assert "fleuriste" in text and "notaire" not in text
    assert re.search(r"sans doute de Tiphaine Roux", text) and "Tiphaine Morel" in text      # the other one is named


def test_two_close_people_give_no_card(on):
    someone("Solveig Roux", 900, "Solveig travaille comme fleuriste à Nantes")
    someone("Solveig Morel", 700, "Solveig travaille comme notaire à Lille")
    text = served("elle fait quoi comme travail Solveig ?")
    assert "sans doute de" not in text and "Homonymie" in text and "Solveig Roux" in text and "Solveig Morel" in text


def test_probable_never_shows_a_sensitive_drawer(on):
    someone("Maelys Roux", 3000, "Maelys est soignée pour une dépression", "Maelys travaille comme fleuriste à Nantes")
    someone("Maelys Morel", 40, "Maelys travaille comme notaire à Lille", days=300)
    text = served("Maelys est malade ?")
    assert "sans doute de Maelys Roux" in text and "dépression" not in text


def test_the_full_name_still_wins(on):
    someone("Oriane Roux", 3000, "Oriane travaille comme fleuriste à Nantes")
    someone("Oriane Morel", 40, "Oriane travaille comme notaire à Lille", days=300)
    text = served("elle fait quoi comme travail Oriane Morel ?")
    assert "notaire" in text and "sans doute de" not in text


def test_the_conversation_door_ranks_the_same_way(on):
    a = someone("Ysaline Roux", 3000)
    someone("Ysaline Morel", 400, days=300)
    resolve.expire()
    r = resolve.resolve(own("où habite Ysaline ?"))[0]
    assert r["status"] == "probable" and r["candidates"][0]["entity_id"] == a


def test_off_only_lists_them(monkeypatch):
    from walter_memory import organic
    base = organic.settings()                       # the instance may have it on
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": organic.DEFAULTS["kardex"]})
    someone("Bertille Roux", 3000, "Bertille travaille comme fleuriste à Nantes")
    someone("Bertille Morel", 400, days=300)
    assert "sans doute de" not in served("elle fait quoi comme travail Bertille ?")
    assert resolve.resolve(own("où habite Bertille ?"))[0]["status"] == "ambiguous"


def test_kinship_counts(monkeypatch):
    now = {"last_contact": NOW, "type": "person"}
    a, b = {"id": "a", "messages": 300, **now}, {"id": "b", "messages": 600, **now}
    monkeypatch.setattr(resolve, "_kin", lambda: {"a": 2})
    assert resolve.leader([a, b])["id"] == "a"
    monkeypatch.setattr(resolve, "_kin", lambda: {})
    assert resolve.leader([a, b]) is None
    assert resolve.leader([{"id": "me", "is_owner": True, "messages": 0}, {**b, "messages": 9000}]) is None


def test_my_sister_is_the_one_of_the_family_tree(on, monkeypatch):
    sis, other = someone("Ysaline Roux", 30), someone("Solveig Morel", 5000, "Solveig est la sœur de Monsieur Untel, une sœur très proche")
    monkeypatch.setattr(resolve, "_family", lambda: [{"id": sis, "kin": "sœur"}, {"id": other, "kin": "sœur d'un arrière-grand-père"}])
    resolve.expire()
    r = resolve.resolve("c'est quand l'anniversaire de ma sœur ?")[0]
    assert r["status"] == "certain" and [c["entity_id"] for c in r["candidates"]] == [sis]
    assert context.people_in("c'est quand l'anniversaire de ma sœur ?") == [sis]
    r = resolve.resolve("le père de la mariée est arrivé")          # not his own
    assert all(x["status"] != "certain" for x in r)


def test_two_sisters_are_both_named(on, monkeypatch):
    a, b = someone("Ysaline Roux", 30), someone("Bertille Roux", 30)
    monkeypatch.setattr(resolve, "_family", lambda: [{"id": a, "kin": "sœur"}, {"id": b, "kin": "sœur"}])
    resolve.expire()
    r = resolve.resolve("où habite ma sœur ?")[0]
    assert r["status"] == "ambiguous" and {c["entity_id"] for c in r["candidates"]} == {a, b}
