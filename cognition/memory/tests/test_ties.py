"""What people are to each other, read in what was said (ties.py). Invented people, test database."""
from __future__ import annotations

import re
import uuid

import pytest

from walter_memory import entities, kinship, organic, resolve, ties
from walter_memory.db import connection

from test_certainty_sources import NOW, fact, shipped_vocabulary  # noqa: F401
from test_kinship import one, tie


@pytest.fixture(autouse=True)
def on(monkeypatch):
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": {**(base.get("kardex") or {}), "ties": "on", "drawers": "on", "certainty": "on"}})


def me():
    with connection() as c:
        if i := entities.owner_id(c):
            return i
        i = c.execute("""insert into core.entities (entity_type, canonical_name, attributes) values ('person', 'Moi Test', '{"is_self": true}')
                         returning entity_id::text i""").fetchone()["i"]
        c.execute("""with s as (insert into core.source_identities (source, external_id, display_name, is_self) values ('beeper', 'pytest-moi', 'moi', true)
                     returning identity_id) insert into core.identity_links (identity_id, entity_id, status, confidence, method)
                     select identity_id, %s, 'confirmed', 1, 'pytest' from s""", (i,))
        return i


def who(name):
    return one(f"{name} {uuid.uuid4().hex[:6]}")


class Decision:
    """{(a, b): what a is to b}; the reverse is what is written, or nothing."""
    def __init__(self, says, p=.9):
        self.says, self.p, self.calls = says, p, 0

    def __call__(self, state, ask, **kw):
        self.calls += 1
        out = {}
        for k, q in ask.items():
            a, b = re.search(r"qu'est-ce que « (.+?) » est pour « (.+?) »", q["instructions"]).groups()
            c = self.says.get((a.split()[0], b.split()[0]), "aucun")
            out[k] = {"choice": c, "probabilities": {c: self.p}}
        return {"answers": out, "model": "pytest"}


def say(a, b, text, ab, ba, **kw):
    i = fact(a, a, text, entities=[b], **{k: v for k, v in kw.items() if k != "p"})
    with connection() as c:
        n = {r["i"]: "Monsieur" if r["me"] else r["n"].split()[0] for r in c.execute(
            """select entity_id::text i, canonical_name n, coalesce((attributes->>'is_self')::boolean, false) me from core.entities
               where entity_id = any(%s::uuid[])""", ([a, b],))}
    d = Decision({(n[a], n[b]): ab, (n[b], n[a]): ba}, kw.get("p", .9))
    return i, ties.run(i, decide=d), d


def of(x):
    with connection() as c:
        return {(t["id"], t["tie"]) for t in ties.of(c, x)}


def test_a_brother_said_once_is_on_both_cards():
    lea, marc = who("Léa"), who("Marc")
    i, n, d = say(marc, lea, "Marc est le frère de Léa", "frere", "soeur")
    assert n == 1 and of(lea) == {(marc, "frere")} and of(marc) == {(lea, "soeur")}
    assert ties.run(i, decide=d) == 0 and d.calls == 1                   # asked once


def test_two_answers_that_disagree_or_doubt_write_nothing():
    lea, marc = who("Léa"), who("Marc")
    say(marc, lea, "Marc est le père de Léa", "pere", "mere")
    say(marc, lea, "Marc est le collègue de Léa", "collegue", "flou")
    say(marc, lea, "Marc est l'ami de Léa", "ami", "ami", p=.5)
    assert of(lea) == set()


def test_a_withdrawn_statement_stops_counting():
    lea, marc = who("Léa"), who("Marc")
    i, _, _ = say(marc, lea, "Marc est l'associé de Léa", "associe", "associe")
    with connection() as c:
        c.execute("update core.derived_items set status = 'retracted' where item_id = %s", (i,))
    assert of(lea) == set()


def test_a_couple_follows_what_is_said_last_and_kinship_what_is_said_most():
    lea, marc = who("Léa"), who("Marc")
    ids = [say(marc, lea, t, k, k)[0] for t, k in (("Marc est le copain de Léa", "conjoint"), ("Marc est le compagnon de Léa", "conjoint"), ("Marc est l'ex de Léa", "ex"))]
    pair = [say(marc, lea, t, a, b)[0] for t, a, b in (("Marc, cousin de Léa", "cousin", "cousin"), ("Marc est le cousin de Léa !", "cousin", "cousin"), ("Marc, oncle de Léa", "oncle_tante", "neveu_niece"))]
    with connection() as c:
        for d, i in enumerate(ids + pair):
            c.execute("update core.relationships set attributes = jsonb_set(attributes, array['says', %s, 'at'], to_jsonb(%s::text)) where attributes->'says' ? %s",
                      (i, f"2026-0{d + 1}-01T00:00:00+00:00", i))
    assert of(lea) == {(marc, "ex"), (marc, "cousin")}


def test_an_agents_own_word_proves_nothing():
    from walter_memory import events
    lea, marc = who("Léa"), who("Marc")
    ev = events.record_events([{"event_type": "message.received", "source": "claude_code", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                "thread_id": "s", "occurred_at": NOW, "content": "Marc est le frère de Léa", "privacy_class": "cloud_allowed"}])["event_ids"][0]
    _, n, d = say(marc, lea, "Marc est le frère de Léa", "frere", "soeur", ev=ev, epistemic="agent_reported")
    assert n == 0 and d.calls == 0 and of(lea) == set()


def test_monsieur_is_asked_about_only_when_he_is_named():
    lea, moi = who("Léa"), me()
    _, n, d = say(lea, moi, "Léa cherche un associé", "associe", "associe")
    assert n == 0 and d.calls == 0
    say(lea, moi, "Léa est l'associée de Monsieur", "associe", "associe")
    assert (lea, "associe") in of(moi)
    with connection() as c:
        assert [k.split(".")[1] for k, l in ties.lines(c, lea)] == ["nature_du_lien"]


def test_the_tree_has_the_last_word_on_the_family():
    lea, marc, mum = one("Léa Arbre", tree=True, sex="F"), one("Marc Arbre", tree=True, sex="M"), one("Anne Arbre", tree=True, sex="F")
    tie(lea, mum, "mère"), tie(marc, mum, "mère")
    say(marc, lea, "Marc est le cousin de Léa", "cousin", "cousin")
    assert of(lea) == set()
    with connection() as c:
        assert any("frère : Marc Arbre" in l for _, l in kinship.lines(c, lea))


def test_kin_of_monsieur_said_once_by_another_waits_and_his_tree_is_not_repeated(monkeypatch):
    marc, gran, moi = who("Marc"), who("Odile"), me()
    said = lambda n: say(marc, moi, f"Marc est le frère de Monsieur, dit la voisine ({n})", "frere", "frere", epistemic="stated_third_party")
    monkeypatch.setattr(resolve, "_index", lambda: {"by_id": {}, "owner": moi})
    said(1)
    with connection() as c:
        assert any("à vérifier" in l for _, l in ties.lines(c, marc))
    assert all(marc not in ids for _, ids, _ in ties.named("mon grand frère vient demain"))
    said(2)
    assert marc in ties.named("mon grand frère vient demain")[0][1]
    say(gran, moi, "Odile est la grand-mère de Monsieur", "grand_parent", "petit_enfant", epistemic="stated_owner")
    monkeypatch.setattr(entities, "family", lambda conn, e, limit=30, **k: [{"id": gran}] if e == moi else [])
    assert (moi, "petit_enfant") not in of(gran) and (gran, "grand_parent") not in of(moi)


@pytest.mark.parametrize("text, role", [("mon petit frère", "petit frère"), ("ma petite amie", "petite amie"), ("mon grand père", "grand père"),
                                        ("ma meilleure amie", "amie"), ("mes grands-parents", "grands-parents")])
def test_an_adjective_does_not_hide_the_role(text, role):
    got = ties.REF.search(text)["role"]
    assert got == role or role.endswith(got) and not role.startswith(("petite amie", "grand père"))


def test_a_merge_keeps_every_statement():
    lea, marc, twin = who("Léa"), who("Marc"), who("Marco")
    say(marc, lea, "Marc est l'ami de Léa", "ami", "ami"), say(twin, lea, "Marco est le grand ami de Léa", "ami", "ami")
    with connection() as c:
        entities.merge(c, marc, twin, by="pytest", reason="test")
        got = [t for t in ties.of(c, lea)]
    assert [(t["id"], t["tie"], t["n"]) for t in got] == [(marc, "ami", 2)]


def test_questions_find_the_person(monkeypatch):
    lea, marc, paul, moi = one("Léandre Quille"), one("Marcel Quille"), one("Paulin Quille"), me()
    say(marc, lea, "Marcel est le frère de Léandre", "frere", "frere"), say(paul, lea, "Paulin est le collègue de Léandre", "collegue", "collegue")
    say(marc, moi, "Marcel est l'associé de Monsieur", "associe", "associe")
    names = {"léandre": lea, "marcel": marc}
    monkeypatch.setattr(resolve, "_index", lambda: {"by_id": {i: {"type": "person", "name": n} for i, n in ((lea, "Léandre Quille"), (marc, "Marcel Quille"), (paul, "Paulin Quille"))}, "owner": moi})
    monkeypatch.setattr(resolve, "_name_candidates", lambda t: {names[t.lower()]: (.9, "prénom")} if t.lower() in names else {})
    monkeypatch.setattr(resolve, "_own_kin", lambda ref: {})
    assert resolve.kin_named("c'est quoi l'anniversaire du frère de Léandre ?") == [marc]
    assert resolve.kin_named("le collègue de léandre aime quoi") == [paul]
    assert marc in ties.named("que devient mon associé ?")[0][1]
    assert ties.named("le frère de Léandre et la sœur de Bidule")[0][1] == [marc]
    assert ties.named("je vois un ami demain") == [] and ties.named("Quel est le chef de projet ?") == []


def test_off_changes_nothing(monkeypatch):
    lea, marc = who("Léa"), who("Marc")
    say(marc, lea, "Marc est l'ami de Léa", "ami", "ami")
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": {**base["kardex"], "ties": "off"}})
    with connection() as c:
        assert ties.lines(c, lea) == []
    assert ties.named("l'ami de Léa") == []


def test_a_new_statement_is_queued_and_the_backlog_reads_the_old_ones():
    from walter_memory import knowledge, properties
    lea, marc = who("Léa"), who("Marc")
    i, old = fact(marc, marc, "Marc est le frère de Léa", entities=[lea]), fact(marc, marc, "Marc est le voisin de Léa", entities=[lea])

    def queued(x):
        with connection() as c:
            return c.execute("select count(*) n from processing.queue where processor = 'properties.tie' and key = %s", (x,)).fetchone()["n"]
    with connection() as c:
        properties.observe(knowledge.Gate(c, generation="g1", tag=None, segment=None), i)
    assert queued(i) == 1 and queued(old) == 0
    assert ties.backlog() >= 2 and queued(old) == 1
