"""The course trigger ACTIVE (06/12/2026, Monsieur: « Activer le déclencheur, basé sur les signaux … un mécanisme permanent »):
every queued understanding is weighed — wait (nothing), refresh (routine model, subscription only, never over an Opus
reading), investigate (one deep reading of the element; his history slices first); people and relations apart; W.Alter's
software out of the routine; Monsieur's order of priorities."""
from __future__ import annotations

import json
import uuid

import pytest

from walter_memory import investigate, organic, quota, understanding
from walter_memory.db import connection

from test_understanding import Model, item, point, thing
from test_understanding_course import changed, course, never


def understood(e, n=8):
    """A first understanding by the routine model (force: the trigger is not asked for this setup)."""
    for i in range(n):
        item([e], f"Fait de base {i}")
    key = f"entity:{e}"
    understanding.understand(key, chat=Model(lambda text: {"points": [point("Une chose comprise.", ["K1", "K2"])],
                                                          "open_questions": []}), force=True)
    return key
from test_investigate import META


@pytest.fixture
def active(monkeypatch, tmp_path):
    cur = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**cur, "investigation": {**(cur.get("investigation") or {}), "course": "active"}})
    monkeypatch.setattr(investigate, "_course_dir", lambda: tmp_path)
    monkeypatch.setattr(investigate, "owner_slices_left", lambda: [])
    return tmp_path


def forbidden(*a, **k):
    raise AssertionError("the routine model was asked")


def test_a_wait_asks_no_model_and_is_remembered(active):
    key = understood(thing("person"))
    item([key.split(":")[1]], "Un petit détail")
    r = understanding.understand(key, chat=forbidden, decide=never)
    assert r["status"] == "waiting" and r["by"] == "code"
    assert json.loads((active / "state.json").read_text())[key]["course"] == "wait"


def test_a_refresh_goes_to_the_routine_model_without_a_second_decision(active):
    e = thing("place")
    key = understood(e)
    x = item([e], "Le lieu a fermé")
    changed(x, "supersede", "replaces")
    m = Model(lambda text: {"points": [point("Le lieu a fermé.", ["K1"])], "open_questions": []})
    d = course("refresh")
    r = understanding.understand(key, chat=m, decide=d)
    assert r["status"] == "stored" and len(d.asked) == 1 and len(m.seen) == 1      # one Decision (the course), no _worth


def test_an_opus_reading_is_never_refreshed_by_the_routine_model(active):
    e = thing("person")
    key = understood(e)
    with connection() as c:
        c.execute("update views.version set source_refs = source_refs || %s::jsonb where view_key = %s",
                  (json.dumps({"investigated": {"at": "2026-12-05"}}), key))
    x = item([e], "Elle a changé de ville")
    changed(x, "supersede", "replaces")
    r = understanding.understand(key, chat=forbidden, decide=course("refresh"))
    assert r["status"] in ("awaits_deep_reading", "waiting")


def test_investigate_queues_one_deep_reading_of_the_element_and_the_owner_waits_for_his_history(active, monkeypatch):
    e = thing("person")
    key = understood(e)
    x = item([e], "Il a quitté son travail")
    changed(x, "supersede", "replaces")
    r = understanding.understand(key, chat=forbidden, decide=course("investigate"))
    assert r["status"] == "to_deep" and r["element"] == f"entity:{e}"
    with connection() as c:
        assert c.execute("select 1 from processing.queue where processor = %s and key = %s",
                         (investigate.PROCESSOR, f"entity:{e}")).fetchone()
    monkeypatch.setattr(investigate, "owner_slices_left", lambda: ["T56", "T57"])
    assert investigate.queue_deep("preference:owner")["status"] == "to_history"           # his slices are his deep reading
    assert investigate.queue_deep(f"bond:{e}")["element"] == f"entity:{e}"               # the relation goes with the person


def test_software_is_never_queued_and_a_bond_is_only_for_a_person():
    comp, agent, person, place = thing("component"), thing("agent"), thing("person"), thing("place")
    with connection() as c:
        understanding.mark(c, [f"entity:{comp}", f"entity:{agent}", f"bond:{place}", f"bond:{person}", f"entity:{person}"])
        got = {r["key"] for r in c.execute("select key from processing.queue where processor = %s and key = any(%s)",
                                           (understanding.PROCESSOR, [f"entity:{comp}", f"entity:{agent}", f"bond:{place}",
                                                                      f"bond:{person}", f"entity:{person}"]))}
    assert got == {f"bond:{person}", f"entity:{person}"}


def test_a_tool_waits_unless_monsieur_decided_something_about_it():
    t = thing("tool")
    key = understood(t)
    for i in range(12):
        item([t], f"Le service a envoyé un e-mail {i}", epistemic="stated_third_party")
    r = investigate.weigh(key, decide=never)
    assert r["course"] == "wait" and "outil" in r["why"]


def test_the_person_and_the_relation_are_two_understandings(active):
    p = thing("person", "Camille Test")
    for i in range(6):
        item([p], f"Camille vit à Lyon et travaille dans l'édition {i}", epistemic="stated_third_party")
    for i in range(4):
        item([p], f"Monsieur a promis à Camille de l'aider {i}", kind="commitment")
    m = Model(lambda text: {"points": [point("Une lecture.", ["K1"])], "open_questions": []})
    understanding.understand(f"entity:{p}", chat=m, force=True)
    understanding.understand(f"bond:{p}", chat=m, force=True)
    with connection() as c:
        b = understanding.current(c, f"bond:{p}")
        v = c.execute("select kind, title from views.view where view_key = %s", (f"bond:{p}",)).fetchone()
    assert b and v["kind"] == "relation" and v["title"].startswith("Monsieur ↔ Camille")
    assert "bond" not in understanding.OWNER_USES


def test_one_opus_reading_of_a_person_writes_the_person_and_the_relation(active):
    p = thing("person", "Dominique Test")
    with connection() as c:
        c.execute("update core.entities set privacy_class = 'cloud_allowed' where entity_id = %s", (p,))
    ids = [item([p], f"Dominique est architecte, et a voyagé avec Monsieur en {2015 + i}") for i in range(4)]
    b = investigate.brief(f"entity:{p}")
    assert b["pair"] == f"bond:{p}" and "about" in b["text"]
    answer = {"points": [
        {"from": None, "about": "personne", "aspect": "métier", "text": "Dominique est architecte.", "kind": "fait", "refs": [f"derived:{ids[0]}"]},
        {"from": None, "about": "relation", "aspect": "voyages", "text": "Ils ont voyagé ensemble plusieurs fois.", "kind": "régularité",
         "refs": [f"derived:{ids[1]}", f"derived:{ids[2]}"], "connects": [{"to": "point:1", "nature": "association", "why": "w",
                                                                          "basis": "partielle", "refs": [f"derived:{ids[3]}"]}]}],
        "open_questions": [{"text": "Depuis quand se connaissent-ils ?", "about": "relation", "refs": [f"derived:{ids[1]}"]}],
        "method": "lu"}
    r = investigate.store_pair(f"entity:{p}", answer, b, META, [])
    assert set(r["stored"]) == {f"entity:{p}", f"bond:{p}"}
    with connection() as c:
        person, bond = understanding.current(c, f"entity:{p}"), understanding.current(c, f"bond:{p}")
    assert [x["text"] for x in person["points"]] == ["Dominique est architecte."]
    assert [x["text"] for x in bond["points"]] == ["Ils ont voyagé ensemble plusieurs fois."]
    assert bond.get("investigated") and person.get("investigated")
    assert any("Depuis quand" in q for q in bond["open_questions"])


def test_the_queue_follows_monsieurs_order():
    person, project, tool, place = thing("person"), thing("project"), thing("tool"), thing("place")
    rows = [{"key": f"entity:{tool}"}, {"key": f"entity:{place}"}, {"key": f"entity:{project}"}, {"key": f"bond:{person}"},
            {"key": "preference:owner"}]
    assert [r["key"] for r in understanding.ordered(rows)] == ["preference:owner", f"bond:{person}", f"entity:{project}",
                                                               f"entity:{place}", f"entity:{tool}"]


def test_the_routine_model_is_its_subscription_route_only_and_paced(monkeypatch):
    class R:
        stdout = json.dumps({"model_id": "sol-x", "execution": [{"provider": "kie", "access": "paid", "reasoning": "low"},
                                                                {"provider": "codex", "access": "subscription", "reasoning": "low"}]})
    import subprocess
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R())
    understanding._ROUTE.clear()
    monkeypatch.setattr(quota, "background", lambda cfg, **k: {"ok": True})
    assert understanding.routine_route() == {"model": "sol-x@codex", "reasoning_effort": "low"}   # never kie
    monkeypatch.setattr(quota, "background", lambda cfg, **k: {"ok": False, "reason": "rythme"})
    with pytest.raises(quota.Waiting):
        understanding.routine_route()
    R.stdout = json.dumps({"model_id": "sol-x", "execution": [{"provider": "kie", "access": "paid"}]})
    understanding._ROUTE.clear()
    monkeypatch.setattr(quota, "background", lambda cfg, **k: {"ok": True})
    with pytest.raises(quota.Waiting):                                    # no subscription route: wait, never pay
        understanding.routine_route()
    understanding._ROUTE.clear()
