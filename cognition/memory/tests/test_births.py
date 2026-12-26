"""Whose birthday is that date, read in the original (births.py)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from walter_memory import births, certainty, events, organic, properties
from walter_memory.db import connection

from test_certainty_sources import fact, message, person, shipped_vocabulary, entry  # noqa: F401


@pytest.fixture(autouse=True)
def on(monkeypatch):
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": {**(base.get("kardex") or {}), "births": "on", "certainty": "on"}})


class Decision:
    """Answers by (name fragment, « 6 janvier »); counts its calls."""
    def __init__(self, says, p=.9):
        self.says, self.p, self.calls, self.seen = says, p, 0, []

    def __call__(self, state, ask, **kw):
        self.calls += 1
        self.seen.append(state)
        out = {}
        for k, q in ask.items():
            c = next((v for (who, day), v in self.says.items() if who in q["instructions"] and f"Le {day} " in q["instructions"]), "flou")
            out[k] = {"choice": c, "probabilities": {c: self.p}}
        return {"answers": out, "model": "pytest"}


def props(who, key="anniversaire"):
    with connection() as c:
        return {e["value"]: e["status"] for e in properties.of(c, who).get(key, [])}


def set_props(who, **p):
    import json
    with connection() as c:
        c.execute("update core.entities set attributes = attributes || jsonb_build_object('properties', %s::jsonb) where entity_id = %s",
                  (json.dumps(p), who))


def observe(item):
    from walter_memory import knowledge
    with connection() as c:
        return properties.observe(knowledge.Gate(c, generation="g1", tag=None, segment=None), item)


def queued(item):
    with connection() as c:
        return c.execute("select count(*) n from processing.queue where processor = 'properties.birth' and key = %s", (item,)).fetchone()["n"]


def test_a_date_said_in_brackets_joins_the_card_with_its_year():
    lea, marc = person(), person("Marc")
    i = fact(lea, marc, "La sœur de Paul est Léa (étudiante, née le 21 janvier 1999)")
    births.run(i, decide=Decision({("Léa", "21 janvier"): "naissance"}))
    assert props(lea) == {"01-21": "current"} and props(lea, "naissance") == {"1999-01-21": "current"}


def test_the_date_of_a_reminder_leaves_the_card_and_never_comes_back():
    lea, marc = person(), person("Marc")
    ev = message("Rappel d'agenda : jeudi 6 janvier, rien pour l'anniversaire de Léa !", marc)
    i = fact(lea, marc, "L'anniversaire de Léa est le 6 janvier", ev=ev)
    observe(i)
    assert props(lea) == {"01-06": "current"} and queued(i) == 1
    d = Decision({("Léa", "6 janvier"): "autre"})
    births.run(i, decide=d)
    assert props(lea) == {"01-06": "withdrawn"} and "Rappel d'agenda" in d.seen[0]["original"]
    observe(i)
    assert props(lea) == {"01-06": "withdrawn"}


def test_asked_once_for_the_same_statement():
    lea = person()
    i, d = fact(lea, lea, "Léa est née le 3 mars 1990"), Decision({("Léa", "3 mars"): "naissance"})
    births.run(i, decide=d)
    births.run(i, decide=d)
    assert d.calls == 1


def test_a_party_or_a_doubt_writes_nothing():
    lea = person()
    a = fact(lea, lea, "L'anniversaire de Léa sera fêté le dimanche 31 janvier 2016")
    b = fact(lea, lea, "Vers l'anniversaire de Léa, repas le 2 février")
    births.run(a, decide=Decision({("Léa", "31 janvier"): "fete"}))
    births.run(b, decide=Decision({}))
    assert props(lea) == {}


def test_an_unsure_refusal_keeps_what_the_words_say():
    lea = person()
    i = fact(lea, lea, "L'anniversaire de Léa est le 6 janvier")
    observe(i)
    births.run(i, decide=Decision({("Léa", "6 janvier"): "autre"}, p=.5))
    assert props(lea) == {"01-06": "current"}


def test_the_year_of_the_party_is_not_the_year_of_birth():
    lea = person()
    i = fact(lea, lea, "Léa a fêté ses 81 ans le 6 janvier 2021")
    births.run(i, decide=Decision({("Léa", "6 janvier"): "naissance"}))
    assert props(lea) == {"01-06": "current"} and props(lea, "naissance") == {}


def test_nobody_answers_the_queue_tries_again():
    lea = person()
    i = fact(lea, lea, "Léa est née le 3 mars 1990")

    def down(*a, **k):
        raise RuntimeError("no route")
    with pytest.raises(RuntimeError):
        births.run(i, decide=down)
    with pytest.raises(RuntimeError):
        births.run(i, decide=lambda *a, **k: {"answers": {}})
    assert births.run(i, decide=Decision({("Léa", "3 mars"): "naissance"}))["set"] == 2


def test_an_agents_own_word_is_not_read():
    lea = person()
    ev = events.record_events([{"event_type": "message.received", "source": "claude_code", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                "thread_id": "s", "occurred_at": datetime.now(timezone.utc), "content": "Léa est née le 3 mars 1990",
                                "privacy_class": "cloud_allowed"}])["event_ids"][0]
    d = Decision({("Léa", "3 mars"): "naissance"})
    assert births.run(fact(lea, lea, "Léa est née le 3 mars 1990", ev=ev, epistemic="agent_reported"), decide=d)["set"] == 0 and d.calls == 0


def wish(thread, who, day, text="Joyeux anniversaire !! 🎂"):
    """Monsieur's message on that day, in a conversation where `who` also speaks."""
    message("Merci !", who)
    with connection() as c:
        c.execute("""insert into core.source_identities (source, external_id, display_name, is_self) values ('beeper', 'pytest-self', 'moi', true)
                     on conflict do nothing""")
    return events.record_events([{"event_type": "message.sent", "source": "beeper", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                  "thread_id": thread, "occurred_at": day, "content": text, "privacy_class": "cloud_allowed",
                                  "actor": {"external_id": "pytest-self", "display_name": "moi"}}])["event_ids"][0]


def test_wishes_settle_between_two_dates_and_never_add_a_third(monkeypatch):
    lea, thread = person(), uuid.uuid4().hex
    message_ = message

    def here(text, who, **k):
        ev = events.record_events([{"event_type": "message.received", "source": "beeper", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                    "thread_id": thread, "occurred_at": datetime(2026, 4, 19, 12, tzinfo=timezone.utc), "content": text,
                                    "privacy_class": "cloud_allowed", "actor": {"external_id": f"pytest-{who}", "display_name": "x"}}])["event_ids"][0]
        return ev
    message_("bonjour", lea)
    monkeypatch.setitem(globals(), "message", here)
    wish(thread, lea, datetime(2026, 4, 19, 9, tzinfo=timezone.utc))
    wish(thread, lea, datetime(2026, 8, 2, 9, tzinfo=timezone.utc))
    set_props(lea, anniversaire=[entry("04-19", "arbre généalogique", status="contested"), entry("04-20", "carnet (mac)", status="contested")])
    from walter_memory import knowledge
    with connection() as c:
        g = knowledge.Gate(c, generation="g1", tag=None, segment=None)
        assert births.wishes(g, lea) == 1 and births.wishes(g, lea) == 0
        p = certainty.annotate(c, properties.of(c, lea))
    assert set(props(lea)) == {"04-19", "04-20"}
    line = properties.lines(p, keys=("anniversaire",))[0]
    assert line.index("04-19") < line.index("04-20") and "bien moins appuyée" in line and "CONTRADICTION" not in line


def test_two_versions_equally_supported_say_so():
    with connection() as c:
        p = certainty.annotate(c, {"anniversaire": [entry("01-23", "arbre généalogique", status="contested"),
                                                    entry("01-24", "carnet (mac)", status="contested")]})
    line = properties.lines(p, keys=("anniversaire",))[0]
    assert "le plus probable" in line and "presque aussi appuyée" in line and "CONTRADICTION" not in line


def test_a_year_and_the_full_date_of_that_year_agree():
    def st(*v):
        return [e["status"] for e in properties._settle([{"value": x, "source": "memory"} for x in v], "durable")]
    assert st("2000", "2000-05-23") == ["current"] * 2 and st("2000", "2001-05-23") == ["contested"] * 2
    assert st("2000", "2000-05-23", "2000-05-24") == ["contested"] * 3


def test_off_changes_nothing(monkeypatch):
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": {**base["kardex"], "births": "off"}})
    lea = person()
    i = fact(lea, lea, "L'anniversaire de Léa est le 6 janvier")
    observe(i)
    assert props(lea) == {"01-06": "current"} and queued(i) == 0


def test_the_backlog_is_queued_once():
    lea = person()
    i = fact(lea, lea, "Léa est née le 3 mars 1990")
    assert births.backlog() >= 1 and queued(i) == 1
    births.run(i, decide=Decision({("Léa", "3 mars"): "naissance"}))
    with connection() as c:
        c.execute("delete from processing.queue where processor = 'properties.birth'")
        c.execute("update core.derived_items set status = 'retracted' where content = 'Le notaire est né le 4 mai 1950'")
    nobody = fact(lea, lea, "Le notaire est né le 4 mai 1950")
    with connection() as c:
        c.execute("update core.derived_items set subject_entity_ids = '{}' where item_id = %s", (nobody,))
    births.run(nobody, decide=Decision({}))
    births.backlog()
    assert queued(i) == 0 and queued(nobody) == 0
    assert "properties.birth" in __import__("walter_memory.assimilation", fromlist=["ORDER"]).ORDER


def test_monsieur_asks_his_own_birthday(monkeypatch):
    from walter_memory import context
    me, tree = person("Moi"), "arbre généalogique"
    with connection() as c:
        c.execute("update core.entities set attributes = attributes - 'is_self' where (attributes->>'is_self')::boolean")
        c.execute("""update core.entities set attributes = attributes || '{"is_self": true}' where entity_id = %s""", (me,))
    try:
        set_props(me, anniversaire=[entry("02-03", tree)], naissance=[entry("1990-02-03", tree)])
        for q in ("C'est quand mon anniversaire ?", "quel âge j'ai ?", "ma date de naissance"):
            assert "02-03" in "\n".join(context._own_birth_lines(q, "cloud_allowed"))
            assert "Monsieur, fiche" in str(context.get_context(q)["sections"].get("people"))
        for q in ("l'anniversaire de ma sœur", "quel âge a mon père", "mon travail"):
            assert context._own_birth_lines(q, "cloud_allowed") == []
    finally:
        with connection() as c:
            c.execute("update core.entities set attributes = attributes - 'is_self' where entity_id = %s", (me,))
