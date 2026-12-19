"""The owner corrects his memory from a conversation (05/12/2026), on the test database: his words are the guard; a
piece of knowledge gets a new version (the old one kept, superseded); a misread event's knowledge is contested; an
understanding point is amended (its former text kept); what rests on it is marked, never rebuilt whole; readers show
the correction next to a point whose evidence it replaced."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from walter_memory import correction, events, knowledge, understanding
from walter_memory.db import connection

NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(correction, "WAIT_S", 0)
    from walter_memory import search
    monkeypatch.setattr(search, "reindex_derived", lambda ids: {})


def say(text, who="owner"):
    return events.record_events([{
        "event_type": "message.sent" if who == "owner" else "message.received", "source": "walter",
        "source_account": "pytest", "source_id": uuid.uuid4().hex, "thread_id": f"t-{uuid.uuid4().hex[:6]}",
        "occurred_at": NOW - timedelta(minutes=5), "content": text, "privacy_class": "cloud_allowed",
        "payload": {"role": "user" if who == "owner" else "assistant"}}])["event_ids"][0]


def item(text, kind="preference"):
    ev = say(f"contexte {uuid.uuid4().hex[:6]}", who="agent")
    with connection() as conn:
        g = knowledge.Gate(conn, generation="g1", tag=None, segment=None)
        return g.create({"kind": kind, "content": text, "status": "derived", "derived_by": "pytest",
                         "source_event_ids": [ev], "source_refs": {"ref": uuid.uuid4().hex}, "attributes": {},
                         "valid_from": NOW - timedelta(days=30), "privacy_class": "cloud_allowed", "generation": "g1",
                         "epistemic": "inferred"}, key=uuid.uuid4().hex, verdict="new", decided_by="pytest"), ev


def view_with(key, points):
    from walter_memory.entities import gate
    with connection() as c:
        gate(c).understand(key, {"kind": "person", "domain": "profile", "horizon": "long", "title": "Banc correction",
                                 "entity_ids": [], "privacy_class": "cloud_allowed", "last_at": NOW,
                                 "attributes": {"use": "entity"}},
                           {"index": "Banc", "overview": "# Banc"}, refs={"points": points}, watermark=NOW, model=None,
                           builder=understanding.BUILDER, evidence=[("derived", i) for p in points for i in p["items"]],
                           decided_by="pytest")


def row(item_id):
    with connection() as conn:
        return conn.execute("select status, content, attributes, epistemic from core.derived_items where item_id = %s",
                            (item_id,)).fetchone()


def test_only_his_own_words_correct_his_memory():
    r = correction.correct("des mots que Monsieur n'a jamais écrits nulle part", "Il préfère le thé.")
    assert r["status"] == "refused"


def test_a_preference_corrected_gets_a_new_version_and_the_old_one_stays():
    old, _ = item("Il préfère le café le matin.")
    key = f"entity:banc-{uuid.uuid4().hex[:6]}"
    view_with(key, [{"text": "Le matin il boit du café.", "kind": "habitude", "items": [old], "events": []}])
    said = f"non, je ne bois plus de café depuis l'an dernier {uuid.uuid4().hex[:4]}"
    say(said)
    r = correction.correct(said, "Il ne boit plus de café depuis 2025 ; il prend du thé le matin.", target=f"item:{old}")
    assert r["status"] == "applied" and r["op"] == "corrected" and r["replaced"] == old
    assert row(old)["status"] == "superseded" and row(old)["attributes"]["superseded_by"] == r["item"]
    new = row(r["item"])
    assert new["epistemic"] == "stated_owner" and "thé" in new["content"]
    assert key in r["dependents"]                                  # what rests on it is found and marked, not rebuilt
    with connection() as conn:
        assert conn.execute("select 1 from processing.queue where processor = %s and key = %s",
                            (understanding.PROCESSOR, key)).fetchone()
        corr = understanding._corrections(conn, understanding.current(conn, key)["points"])
    assert "thé" in understanding._flag({"items": [old]}, corr)     # shown next to the point meanwhile


def test_a_point_of_understanding_is_amended_with_its_former_text_kept():
    it, _ = item("Il a étudié à Lyon.", kind="fact")
    key = f"entity:banc-{uuid.uuid4().hex[:6]}"
    view_with(key, [{"text": "Il a fait ses études à Lyon, en médecine.", "kind": "interprétation", "items": [it], "events": []},
                    {"text": "Il aime la montagne.", "kind": "fait", "items": [it], "events": []}])
    said = f"je n'ai jamais étudié à Lyon, c'était à Grenoble {uuid.uuid4().hex[:4]}"
    say(said)
    r = correction.correct(said, "Il a fait ses études à Grenoble, pas à Lyon.", target=f"{key}#P1")
    assert r["status"] == "applied" and r["op"] == "amended"
    with connection() as conn:
        u = understanding.current(conn, key)
    p = u["points"][0]
    assert "Grenoble" in p["text"] and p["corrected"][-1]["before"].startswith("Il a fait ses études à Lyon")
    assert u["points"][1]["text"] == "Il aime la montagne."         # the rest is untouched


def test_a_misread_event_has_its_knowledge_contested_not_erased():
    it, ev = item("Il a rendez-vous chez le dentiste vendredi.", kind="fact")
    said = f"ce message ne parlait pas de moi mais de mon frère {uuid.uuid4().hex[:4]}"
    say(said)
    r = correction.correct(said, "Le rendez-vous chez le dentiste de vendredi était celui de son frère.", target=f"event:{ev}")
    assert r["status"] == "applied" and it in r["contested"]
    old = row(it)
    assert old["status"] == "derived" and old["attributes"]["contested"] and old["attributes"]["contested_by"] == r["item"]
