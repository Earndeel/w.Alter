"""The course of an understanding (investigate.weigh, OBSERVATION 06/12/2026): wait | refresh | investigate.
Monsieur: « une seule connaissance importante peut justifier une révision profonde, alors que plusieurs centaines de messages
peuvent ne rien apporter » — the code keeps Decision out when nothing significant arrived, groups the evidence by situation,
weighs a « wait » again only on significant new evidence; nothing is queued, revised or investigated."""
from __future__ import annotations

import json
import uuid

from walter_memory import investigate, understanding
from walter_memory.db import connection

from test_understanding import Model, item, point, thing


def course(choice, probs=None):
    def f(state, questions, **kw):
        f.asked.append(state)
        p = probs or {"wait": 0.1, "refresh": 0.1, "investigate": 0.1, choice: 0.8}
        return {"answers": {"course": {"choice": choice, "probabilities": p}}, "model": "scripted"}
    f.asked = []
    return f


def never(*a, **k):
    raise AssertionError("Decision asked")


def understood(e, n=8):
    """An entity with a first understanding written by the routine model."""
    for i in range(n):
        item([e], f"Fait de base {i}")
    key = f"entity:{e}"
    m = Model(lambda text: {"points": [point("Une chose comprise.", ["K1", "K2"])], "open_questions": []})
    understanding.understand(key, chat=m)
    with connection() as c:
        assert understanding.current(c, key)
    return key


def changed(item_id, op, verdict):
    with connection() as c:
        c.execute("insert into core.derived_changes (key, item_id, op, verdict, generation) values (%s, %s, %s, %s, 'g1')",
                  (f"test:{uuid.uuid4()}", item_id, op, verdict))


def test_nothing_new_or_too_little_is_settled_by_code_without_decision():
    key = understood(thing("person"))
    r = investigate.weigh(key, decide=never)
    assert r["course"] == "wait" and r["by"] == "code" and r["why"] == "rien de nouveau"
    item([key.split(":")[1]], "Un petit détail de plus")
    r = investigate.weigh(key, decide=never)
    assert r["course"] == "wait" and r["by"] == "code" and "aucun signal fort" in r["why"]


def test_one_contradiction_is_enough_to_ask_decision_and_it_is_asked_once():
    e = thing("person")
    key = understood(e)
    x = item([e], "Il a quitté Paris pour Lyon")
    changed(x, "create", "contradicts")
    d = course("investigate")
    r = investigate.weigh(key, decide=d)
    assert r["by"] == "decision" and r["course"] == "investigate" and "contradiction" in r["strong"] and len(d.asked) == 1
    st = d.asked[0]
    assert st["new_evidence"]["situations"][0]["flags"] == ["contradiction"] and st["understanding_now"]["exists"]
    assert "years_known" in st["importance"] and "messages" not in json.dumps(st["importance"])   # never how often they write
    assert investigate.weigh(key, decide=d)["reused"] and len(d.asked) == 1                    # same state, never asked twice
    with connection() as c:                                                                     # observation: nothing queued
        assert not c.execute("select 1 from processing.queue where processor = %s and key = %s", (investigate.PROCESSOR, key)).fetchone()


def test_many_statements_of_one_situation_are_one_situation_and_a_weak_deep_reading_is_not_one():
    e = thing("person")
    key = understood(e)

    def said(text, thread="fil-test", n=1):
        ev = str(uuid.uuid4())
        with connection() as c:
            c.execute("""insert into core.events (event_id, source, source_id, event_type, occurred_at, thread_id, payload, privacy_class)
                         values (%s, 'beeper', %s, 'message.received', now(), %s, '{}', 'cloud_allowed')""", (ev, f"test:{ev}", thread))
            for i in range(n):
                c.execute("""insert into core.derived_items (kind, content, status, derived_by, subject_entity_ids, generation, epistemic,
                               stage, privacy_class, source_event_ids) values ('fact', %s, 'derived', 'l3.extract', %s::uuid[], 'g1',
                               'stated_owner', 'stated', 'cloud_allowed', %s::uuid[])""", (f"{text} ({i})", [e], [ev]))
    said("Trente détails tirés d'un seul message", n=30)               # one message: one piece of evidence, whatever it yields
    assert investigate.weigh(key, decide=never)["course"] == "wait"
    for i in range(30):
        said(f"Détail {i} du même échange")                              # thirty messages of one conversation: one situation
    d = course("investigate", {"wait": 0.2, "refresh": 0.35, "investigate": 0.45})
    r = investigate.weigh(key, decide=d)
    sits = d.asked[0]["new_evidence"]["situations"]
    assert len(sits) == 1 and sits[0]["situation"] == "fil-test" and sits[0]["statements"] == "25-99" and len(sits[0]["examples"]) == 2
    assert r["course"] == "refresh"                    # Decision not clearly for a deep reading: the routine revision


def test_a_wait_is_weighed_again_only_when_significant_evidence_arrives():
    e = thing("person")
    key = understood(e)
    x = item([e], "Il change de travail")
    changed(x, "supersede", "replaces")
    d = course("wait")
    r = investigate.weigh(key, decide=d)
    assert r["course"] == "wait" and r["by"] == "decision"
    last = {"course": "wait", "seen": r["seen"]}
    item([e], "Un détail sans importance")
    r2 = investigate.weigh(key, decide=never, last=last)
    assert r2["course"] == "wait" and r2["by"] == "code" and r2["since_last"] == 1
    y = item([e], "Il dément avoir changé de travail")
    changed(y, "contest", "contradicts")
    d2 = course("refresh")
    r3 = investigate.weigh(key, decide=d2, last=last)
    assert r3["by"] == "decision" and r3["course"] == "refresh" and len(d2.asked) == 1
    assert {s.get("statements") for s in d2.asked[0]["new_evidence"]["situations"]} <= {"1", "2-3", None}   # only what came after the wait


def test_observation_writes_its_log_and_state_and_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("WALTER_MEMORY_STATE", str(tmp_path))
    monkeypatch.setattr(investigate, "_course_dir", lambda: tmp_path)
    e = thing("person")
    key = understood(e)
    x = item([e], "Il a déménagé")
    changed(x, "create", "contradicts")
    with connection() as c:
        before = c.execute("select count(*) n from views.version").fetchone()["n"]
        queued = c.execute("select count(*) n from processing.queue where processor = %s", (investigate.PROCESSOR,)).fetchone()["n"]
    out = investigate.observe_course([key, "entity:" + str(uuid.uuid4())], decide=course("investigate"))
    assert out["decision_calls"] == 1 and out["courses"] == {"investigate": 1, "skip": 1}
    lines = [json.loads(x) for x in open(out["log"])]
    assert lines[0]["key"] == key and lines[0]["course"] == "investigate"
    assert json.loads((tmp_path / "state.json").read_text())[key]["course"] == "investigate"
    with connection() as c:
        assert c.execute("select count(*) n from views.version").fetchone()["n"] == before
        assert c.execute("select count(*) n from processing.queue where processor = %s", (investigate.PROCESSOR,)).fetchone()["n"] == queued
    assert investigate.observe_course([key], decide=never, max_calls=0)["decision_calls"] == 0     # cap: no Decision at all


def test_a_deep_reading_needs_a_strong_signal_and_stays_within_the_scope_of_deep_readings():
    c = thing("component")                                          # W.Alter software: no routine understanding at all
    assert investigate.weigh(f"entity:{c}", decide=never)["course"] == "skip"   # (06/12: its documentation is its reference)
    c = thing("place")                                              # a place: kept current by the routine revision
    key = understood(c)
    x = item([c], "Le lieu a changé d'adresse")
    changed(x, "supersede", "replaces")
    r = investigate.weigh(key, decide=course("investigate"))
    assert r["course"] == "refresh" and r["decision_said"] == "investigate" and "champ" in r["why"]
    p = thing("person")
    key = understood(p)
    for i in range(12):
        item([p], f"Nouvelle chose {i}")                             # weight enough, but nothing strong
    r = investigate.weigh(key, decide=course("investigate"))
    assert r["strong"] == [] and r["course"] == "refresh" and "signal fort" in r["why"]


def test_the_deep_plan_is_one_reading_per_element_most_important_first_within_the_daily_capacity():
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    rows = [{"key": f"entity:{a}/santé", "course": "investigate", "strong": ["contradiction"], "importance": {"years_known": 2}},
            {"key": f"entity:{a}/travail", "course": "investigate", "strong": ["changement"], "importance": {"years_known": 2}},
            {"key": f"entity:{b}", "course": "investigate", "strong": ["contradiction"], "importance": {"family": True, "years_known": 1}},
            {"key": "entity:owner/sport", "course": "investigate", "strong": ["changement"], "importance": {"owner": True}},
            {"key": f"entity:{a}", "course": "refresh"}]
    plan = investigate.deep_plan(rows, per_day=2)
    assert [p["element"] for p in plan] == ["entity:owner", f"entity:{b}", f"entity:{a}"]
    assert plan[2]["keys"] == 2 and plan[2]["strong"] == ["changement", "contradiction"]
    assert [p["when"] for p in plan] == ["aujourd'hui", "aujourd'hui", "plus tard (capacité)"]
