"""When a card is read again (lot 3, refresh.py)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from walter_memory import assimilation, organic, processing, refresh, understanding
from walter_memory.db import connection

from test_understanding import Model, item, point, thing

NOW = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
CFG = {**refresh.DEFAULTS, "mode": "on"}


def ago(**kw):
    return NOW - timedelta(**kw)


def facts(n, text="A mangé une pizza", **kw):
    return [{"seen": ago(**(kw or {"hours": 3})), "text": text} for _ in range(n)]


def say(kind="person", f=(), last=ago(days=2), **kw):
    return refresh.decide(kind, list(f), last, NOW, cfg=CFG, **kw)


def test_a_person_is_read_again_after_enough_facts_time_and_calm():
    assert say(f=facts(20))["do"] == "read"
    assert say(f=facts(19))["do"] == "wait"
    assert say(f=facts(20), last=ago(hours=7))["do"] == "wait"
    d = say(f=facts(20, minutes=20))
    assert d["do"] == "wait" and d["until"] == NOW + timedelta(minutes=40)


def test_facts_already_read_do_not_count():
    assert say(f=facts(30, days=5) + facts(3))["do"] == "wait"


def test_a_quiet_person_is_read_on_a_few_facts():
    assert say(f=facts(5), last=ago(days=31))["do"] == "read"
    assert say(f=facts(4), last=ago(days=31))["do"] == "wait"
    assert say(f=facts(5), last=ago(days=29))["do"] == "wait"
    assert say(f=facts(1, days=35) + facts(4), last=None)["do"] == "read"          # never read, known for a month


def news(n=1, **kw):
    return [{**f, "change": True} for f in facts(n, **kw)]


def test_someone_well_known_needs_more_news():
    """Twenty facts change little to a card built on six hundred: a tenth of what is known."""
    old = facts(600, days=40)
    assert say(f=old + facts(20), last=ago(days=2))["do"] == "wait"
    assert say(f=old + facts(70), last=ago(days=2))["do"] == "read"
    assert say(f=old + news(1, minutes=5), last=ago(days=2))["urgent"]


def test_a_change_of_life_is_read_at_once():
    d = say(f=news(minutes=1), last=ago(minutes=30))
    assert d["do"] == "read" and d["urgent"]


def test_a_change_about_someone_without_a_card_waits_for_five_facts():
    """No card, nothing false to serve: the fact itself answers. With five facts, the card is worth opening."""
    assert say(f=news(1, minutes=5), last=None)["do"] == "wait"
    assert say(f=news(1, minutes=5) + facts(4), last=None)["do"] == "read"


def test_the_same_news_told_again_is_read_once_a_day():
    d = say(f=news(hours=5) + news(3, minutes=5), last=ago(hours=4))
    assert d["do"] == "wait" and d["until"] <= NOW + timedelta(hours=20)
    assert say(f=news(hours=30) + news(3, minutes=5), last=ago(hours=25))["do"] == "read"


def test_monsieur_s_correction_is_read_at_once():
    d = say(f=(), last=ago(minutes=1), reason="knowledge,owner correction")
    assert d["do"] == "read" and d["urgent"]


def test_projects_only_active_and_the_rest_on_request():
    assert say("project")["do"] == "read" and say("project", last=ago(hours=1))["do"] == "wait"
    assert say("project", active=False)["do"] == "drop" and say("other", f=facts(50))["do"] == "drop"


@pytest.fixture
def on(monkeypatch):
    cur = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**cur, "kardex": {**(cur.get("kardex") or {}), "refresh": CFG}})


def queued(key, reason="knowledge"):
    with connection() as c:
        processing.mark(c, understanding.PROCESSOR, key, reason=reason)
    return next(r for r in processing.due(understanding.PROCESSOR, datetime.now(timezone.utc) + timedelta(minutes=5), 2000) if r["key"] == key)


def left(key):
    with connection() as c:
        return c.execute("select due_at, last_error from processing.queue where processor = %s and key = %s", (understanding.PROCESSOR, key)).fetchone()


class Asked:
    """Walter Decision, scripted: a fact that says « séparés » is a change."""
    def __init__(self):
        self.n, self.seen = 0, []

    def __call__(self, state, questions, **kw):
        self.n += 1
        self.seen += list(state["facts"].values())
        return {"model": "scripted", "answers": {k: {"choice": "x", "probabilities": {"changement": 0.45 if "séparés" in t else 0.1}}
                                                 for k, t in state["facts"].items()}}


def test_each_fact_is_asked_once_and_a_change_goes_through(on):
    e, ask = thing("person"), Asked()
    for t in ("Aime le thé", "Vit à Lyon", "Joue du piano", "Court le dimanche"):
        item([e], t)
    row = queued(f"entity:{e}")
    assert refresh.gate([row], ask=ask)[0] == [] and ask.n == 1
    refresh.gate([row], ask=ask)
    assert ask.n == 1
    item([e], "Elle et Paul sont séparés")
    go, _ = refresh.gate([row], ask=ask)
    assert go and go[0]["urgent"] == "changement de vie" and ask.seen.count("Aime le thé") == 1


def test_without_an_answer_the_card_comes_back_soon(on):
    def down(*a, **k):
        raise RuntimeError("no route")
    e = thing("person")
    item([e], "Elle et Paul sont séparés")
    assert refresh.gate([queued(f"entity:{e}")], ask=down)[0] == []
    assert left(f"entity:{e}")["due_at"] < datetime.now(timezone.utc) + timedelta(minutes=35)


def test_the_queue_keeps_drops_and_lets_through(on):
    few, tool, corrected = thing("person"), thing("tool"), thing("person")
    for i in range(3):
        item([few], f"Petit fait {i}")
        item([corrected], f"Petit fait {i}")
    rows = [queued(f"entity:{few}"), queued(f"entity:{tool}"), queued(f"entity:{corrected}", "owner correction"), queued("preference:owner")]
    go, n = refresh.gate(rows, ask=Asked())
    assert [r["key"] for r in go] == [f"entity:{corrected}", "preference:owner"] and n == {"wait": 1, "drop": 1}
    assert go[0]["urgent"] and left(f"entity:{tool}") is None
    assert left(f"entity:{few}")["due_at"] > datetime.now(timezone.utc) + timedelta(hours=5)


def test_each_card_counts_its_own_facts():
    a, b = thing("person"), thing("person")
    item([a], "Aime le thé", epistemic="stated_third_party")
    item([a, b], "Ont voyagé ensemble", epistemic="stated_third_party")
    item([a], "Lui a promis un livre", kind="commitment")
    with connection() as c:
        f = refresh.facts_of(c, [a, b])
    n = lambda use, base: len(refresh.own_facts(use, base, f))
    assert (n("entity", a), n("bond", a), n("relation", f"{a}+{b}"), n("entity", b)) == (3, 1, 1, 1)
    assert refresh.kind_of("entity", f"{a}/santé", {a: "person"}) == "aspect" and say("aspect", f=facts(40))["do"] == "drop"


def test_off_changes_nothing(monkeypatch):
    monkeypatch.setattr(refresh, "settings", lambda: {**refresh.DEFAULTS, "mode": "off"})      # the instance may have it on
    rows = [{"key": f"entity:{thing('tool')}"}]
    assert refresh.gate(rows) == (rows, {})


def test_an_urgent_card_is_never_put_off(on, monkeypatch):
    from walter_memory import investigate
    e = thing("person")
    for i in range(6):
        item([e], f"Fait {i}")
    m = lambda t: {"points": [point("Vit à Lyon.", ["K1"])], "open_questions": []}
    understanding.understand(f"entity:{e}", chat=Model(m), force=True)
    item([e], "A déménagé à Nice")
    monkeypatch.setattr(investigate, "course_active", lambda: True)
    monkeypatch.setattr(investigate, "course_last", lambda k: None)
    monkeypatch.setattr(investigate, "course_record", lambda k, r: None)
    monkeypatch.setattr(investigate, "weigh", lambda *a, **k: {"course": "wait", "why": "peu"})
    assert understanding.understand(f"entity:{e}", chat=Model(m))["status"] == "waiting"
    assert understanding.understand(f"entity:{e}", chat=Model(m), urgent="changement de vie")["status"] == "stored"


def test_a_card_that_asks_for_a_deep_reading_is_read_normally_while_they_are_paused(on, monkeypatch):
    from walter_memory import investigate, organic
    e = thing("person")
    for i in range(6):
        item([e], f"Fait {i}")
    m = Model(lambda t: {"points": [point("Vit à Lyon.", ["K1"])], "open_questions": []})
    queued_deep = []
    monkeypatch.setattr(investigate, "course_active", lambda: True)
    monkeypatch.setattr(investigate, "course_last", lambda k: None)
    monkeypatch.setattr(investigate, "course_record", lambda k, r: None)
    monkeypatch.setattr(investigate, "queue_deep", lambda k, r=None: queued_deep.append(k) or {"status": "queued"})
    monkeypatch.setattr(investigate, "weigh", lambda *a, **k: {"course": "investigate", "why": "riche"})
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "stages": {**base["stages"], "investigation": "paused"}})
    assert understanding.understand(f"entity:{e}", chat=m)["status"] == "stored" and queued_deep == []
    monkeypatch.setattr(organic, "settings", lambda: {**base, "stages": {**base["stages"], "investigation": "active"}})
    item([e], "A changé de métier")
    assert understanding.understand(f"entity:{e}", chat=m)["status"] == "to_deep" and len(queued_deep) == 1


def test_a_point_says_its_drawer_and_when_it_is_true(on):
    e = thing("person")
    for i in range(6):
        item([e], f"Fait {i}")
    m = Model({"points": [{**point("Vit à Lyon.", ["K1"]), "drawer": "histoire_de_vie.lieux_vecus", "true_from": "2024-03", "true_to": "2026"},
                          {**point("Aime le thé.", ["K2"]), "drawer": "inventé", "true_from": "hier"}], "open_questions": []})
    understanding.understand(f"entity:{e}", chat=m, force=True)
    with connection() as c:
        a, b = understanding.current(c, f"entity:{e}")["points"]
    assert (a["drawer"], a["true_from"], a["true_to"]) == ("histoire_de_vie.lieux_vecus", "2024-03", "2026")
    assert "drawer" not in b and "true_from" not in b


def test_a_new_fact_brings_a_waiting_card_back(on):
    e = thing("person")
    item([e], "Aime le thé")
    refresh.gate([queued(f"entity:{e}")], ask=Asked())
    with connection() as c:
        understanding.mark(c, [f"entity:{e}"])
    assert left(f"entity:{e}")["due_at"] <= datetime.now(timezone.utc) + timedelta(seconds=understanding.SETTLE_S + 900)
    refresh.gate([queued(f"entity:{e}")], ask=Asked())
    with connection() as c:
        understanding.mark(c, [f"entity:{e}"], reason="owner correction", settle=0)
    assert left(f"entity:{e}")["due_at"] <= datetime.now(timezone.utc) + timedelta(minutes=1)
