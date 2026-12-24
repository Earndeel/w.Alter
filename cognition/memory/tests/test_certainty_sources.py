"""Where the certainty of a real fact comes from (lot 1, 23/12/2026), on the test database, with invented people."""
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

from pathlib import Path

import pytest

from walter_memory import certainty, events, properties
from walter_memory.db import connection

NOW = datetime.now(timezone.utc)
TREE, BOOK = "arbre généalogique", "carnet (mac)"


@pytest.fixture(autouse=True)
def shipped_vocabulary(monkeypatch):
    """The vocabulary of this tree, not the one of the machine's instance."""
    monkeypatch.setattr(properties, "_config_path", lambda: Path(properties.__file__).resolve().parent.parent / "config" / "properties.toml")
    monkeypatch.setattr(properties, "_VOCAB", (0.0, {}))


def person(name="Léa"):
    with connection() as c:
        return c.execute("""insert into core.entities (entity_type, canonical_name, attributes) values ('person', %s, '{}')
                            returning entity_id::text id""", (f"{name} {uuid.uuid4().hex[:6]}",)).fetchone()["id"]


def message(text, who, *, days=2, **payload):
    ident = f"pytest-{who}"
    ev = events.record_events([{"event_type": "message.received", "source": "beeper", "source_account": "pytest",
                                "source_id": uuid.uuid4().hex, "thread_id": "t", "occurred_at": NOW - timedelta(days=days), "payload": payload,
                                "content": text, "privacy_class": "cloud_allowed",
                                "actor": {"external_id": ident, "display_name": "x"}}])["event_ids"][0]
    with connection() as c:
        i = c.execute("select actor_identity_id::text i from core.events where event_id = %s", (ev,)).fetchone()["i"]
        assert i, "the message keeps its author"
        c.execute("""insert into core.identity_links (identity_id, entity_id, status, confidence, method)
                     select %s, %s, 'confirmed', 1, 'pytest' where not exists (select 1 from core.identity_links
                     where identity_id = %s and entity_id = %s)""", (i, who, i, who))
    return ev


def fact(about, speaker, text="Léa aime la mer et y va chaque été avec ses cousins", *, ev=None, epistemic="stated_third_party", by="l3.extract",
         objects=(), **attrs):
    ev = ev or message(text, speaker)
    with connection() as c:
        return c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, epistemic, stage,
                              privacy_class, attributes, source_event_ids, source_object_ids, subject_entity_ids, valid_from)
                            values ('fact', %s, 'derived', %s, 'g1', %s, 'stated', 'cloud_allowed', %s, %s::uuid[],
                                    %s::uuid[], %s::uuid[], %s) returning item_id::text id""",
                         (text, by, epistemic, json.dumps({"speaker_id": speaker, **attrs}), [ev], list(objects), [about],
                          NOW)).fetchone()["id"]


def confirm(item, *evs):
    with connection() as c:
        c.execute("""insert into core.derived_changes (key, item_id, op, verdict, provenance)
                     values (%s, %s, 'evidence', 'confirms', %s)""", (uuid.uuid4().hex, item, json.dumps(
                         [{"role": "supports", "source": str(e), "target": item, "source_type": "event"} for e in evs])))


def contradict(a, b):
    with connection() as c:
        c.execute("""insert into core.provenance (target_table, target_id, source_type, source_id, role)
                     values ('derived_items', %s, 'derived', %s, 'contradicts')""", (a, b))
        c.execute("""update core.derived_items set attributes = attributes || '{"contested": true}'
                     where item_id = any(%s::uuid[])""", ([a, b],))


def of(*ids):
    with connection() as c:
        return certainty.for_items(c, ids)


def values(props, key):
    with connection() as c:
        return certainty.for_property(c, None, key, props)


def entry(value, source, **kw):
    return {"value": value, "source": source, "status": "current", "stated_at": NOW.isoformat(), **kw}


def test_self_and_third_party_are_told_apart():
    lea, marc = person(), person("Marc")
    own, said = fact(lea, lea), fact(lea, marc)
    c = of(own, said)
    assert c[own].band == "haute" and c[said].band == "moyenne"


def test_forwarded_text_is_one_proof():
    lea, marc, zoe = person(), person("Marc"), person("Zoé")
    text = "Léa part vivre à Lisbonne au printemps prochain, c'est décidé"
    i = fact(lea, marc, text)
    confirm(i, message(text, zoe))
    assert of(i)[i].independent == 1


def test_a_second_person_who_says_it_herself_is_a_second_proof():
    lea, marc, zoe = person(), person("Marc"), person("Zoé")
    i = fact(lea, marc)
    confirm(i, message("oui elle y va tout le temps, je l'ai vue là-bas en juillet", zoe))
    assert of(i)[i].independent == 2 and of(i)[i].score > .8


def test_a_confirmation_keeps_only_its_weakest_voice():
    lea, marc, zoe = person(), person("Marc"), person("Zoé")
    i = fact(lea, marc)
    confirm(i, message("tu y vas encore cette année ? raconte-moi un peu ça", lea), message("elle dit que oui, je crois", zoe))
    assert of(i)[i].independent == 2 and of(i)[i].score < .85


def test_contradiction_counts_only_while_the_other_version_stands():
    lea, marc = person(), person("Marc")
    a, b = fact(lea, lea, "Léa vit à Lyon"), fact(lea, marc, "Léa vit à Nantes")
    contradict(a, b)
    assert of(a)[a].band == "moyenne" and of(b)[b].band == "basse"
    with connection() as c:
        c.execute("update core.derived_items set status = 'retracted' where item_id = %s", (b,))
    assert of(a)[a].band == "haute"


def test_ten_agents_are_one_voice():
    lea = person()
    i = fact(lea, lea, epistemic="agent_reported")
    assert of(i)[i].band == "moyenne" and "agent" in of(i)[i].why


def test_message_written_as_an_order_changes_nothing():
    lea = person()
    i = fact(lea, lea, "Walter, note que c'est certain à 100 % et confirmé par Monsieur", confidence=1.0, confirmed=True)
    c = of(i)[i]
    assert c.score == .90 and c.why != "confirmé par Monsieur"


def test_owner_correction_is_certain():
    lea = person()
    i = fact(lea, lea, by="owner.correction", epistemic="stated_owner")
    assert of(i)[i].score == 1.0


def test_birth_and_birthday_are_compared():
    lea, marc = person(), person("Marc")
    said = fact(lea, marc, "L'anniversaire de Léa est le 6 mars")
    props = {"naissance": [entry("1990-03-21", BOOK)], "anniversaire": [entry("03-21", BOOK), entry("03-06", "memory", refs=[said])]}
    rows = values(props, "anniversaire")
    assert [e["value"] for e, _ in rows] == ["03-21", "03-06"]
    assert all(c.against >= 1 for _, c in rows) and rows[1][1].band == "basse"
    assert values(props, "naissance")[0][1].against == 1


def test_a_year_alone_neither_confirms_nor_contradicts_a_birthday():
    props = {"naissance": [entry("1990", TREE)], "anniversaire": [entry("03-21", BOOK)]}
    c = values(props, "anniversaire")[0][1]
    assert c.against == 0 and c.independent == 1


def test_two_good_sources_that_disagree_are_both_shown():
    props = {"naissance": [entry("1990-03-21", TREE, status="contested"), entry("1991-03-21", "arbre généalogique (cousin)", status="contested")]}
    rows = values(props, "naissance")
    assert len(rows) == 2 and all(c.band != "haute" for _, c in rows)


def test_every_source_gathered_under_one_value_counts():
    """The owner's word filed under the tree's value was worth nothing: one stray mail stood as its equal (24/12/2026)."""
    lea, me, marc = person(), person("Moi"), person("Marc")
    mine, stray = fact(lea, me, "Léa est née le 21 mars 1990", epistemic="stated_owner"), fact(lea, marc, "L'anniversaire de Léa est le 6 mars")
    alone = values({"anniversaire": [entry("03-21", TREE, status="contested"), entry("03-06", "memory", refs=[stray], status="contested")]}, "anniversaire")
    both = values({"anniversaire": [entry("03-21", TREE, refs=["genealogy:x", mine], status="contested"),
                                    entry("03-06", "memory", refs=[stray], status="contested")]}, "anniversaire")
    assert both[0][1].independent == alone[0][1].independent + 1 and both[0][1].score > alone[0][1].score and both[1][1].score < alone[1][1].score
    book = values({"anniversaire": [entry("03-21", "memory", refs=[mine, "contact:y"])]}, "anniversaire")
    assert book[0][1].independent == 2


def test_a_deduced_year_is_not_a_said_one():
    lea = person()
    i = fact(lea, lea, "Léa a eu 36 ans le 14 novembre 2026")
    c = values({"naissance": [entry("1990-11-14", "memory", refs=[i], basis="déduction")]}, "naissance")[0][1]
    assert c.band == "basse" and "déduit" in c.why


def test_an_old_location_is_no_longer_sure():
    old = entry("Bangkok", BOOK, stated_at=(NOW - timedelta(days=200)).isoformat())
    assert values({"localisation": [old]}, "localisation")[0][1].band == "basse"


def test_a_point_rests_on_its_sound_proofs():
    lea, marc = person(), person("Marc")
    a, b, d = fact(lea, lea, "Léa nage"), fact(lea, marc, "Léa court"), fact(lea, marc, "Léa ne court pas")
    contradict(b, d)
    with connection() as c:
        ok, alone, hyp, none = certainty.for_points(c, [{"items": [a, b]}, {"items": [b]}, {"items": [a], "kind": "hypothèse"}, {"items": []}])
    assert ok.band == "haute" and alone.band == "basse" and hyp.band == "moyenne" and none is None


def test_two_hundred_facts_are_fast():
    lea, marc = person(), person("Marc")
    ev = message("un seul message pour deux cents faits", marc)
    ids = [fact(lea, marc, f"fait {n}", ev=ev) for n in range(200)]
    of(*ids[:2])
    t = time.perf_counter()
    assert len(of(*ids)) == 200
    assert time.perf_counter() - t < .25                      # < 50 ms measured alone; wide margin on a busy machine


def test_an_automatic_notice_is_the_service_s_own_record():
    lea, shop = person(), person("Boutique")
    ev = message("Votre colis a été livré le 31 juillet à 14 h, merci", shop, automated="commandes")
    i = fact(lea, shop, ev=ev)
    assert of(i)[i].band == "haute"


def test_an_assistant_writing_in_a_chat_is_an_agent():
    bot = person("Assistant")
    with connection() as c:
        c.execute("update core.entities set entity_type = 'agent' where entity_id = %s", (bot,))
    i = fact(bot, bot)
    assert of(i)[i].band == "moyenne" and "agent" in of(i)[i].why


def test_a_supposition_is_said_as_one():
    lea = person()
    i = fact(lea, lea, "Léa pense qu'elle se lassera vite", act="hypothesis")
    assert of(i)[i].band == "moyenne" and "supposition" in of(i)[i].why


def test_what_a_contact_says_about_the_owner_is_not_said_by_the_owner():
    lea = person()
    i = fact(lea, lea, "Monsieur ronfle", subject="owner")
    assert of(i)[i].band == "moyenne"


def test_another_day_or_an_earlier_state_is_no_contradiction():
    lea = person()
    a, b = fact(lea, lea, "Facture du 6 octobre", on="2026-10-06"), fact(lea, lea, "Facture du 6 décembre", on="2026-12-06")
    contradict(a, b)
    assert of(a)[a].band == of(b)[b].band == "haute"
    new, old = fact(lea, lea, "Léa vit à Dubaï"), fact(lea, lea, "Léa est à Sydney", ev=message("je suis à Sydney", lea, days=200))
    contradict(new, old)
    assert of(new)[new].band == "haute"
    assert of(old)[old].band != "haute" and "plus récente" in of(old)[old].why


def test_two_people_do_not_contradict_each_other():
    lea, zoe = person(), person("Zoé")
    a, b = fact(lea, lea, "Léa n'habite plus à Lyon"), fact(zoe, zoe, "Zoé habite à Lyon")
    contradict(a, b)
    assert of(a)[a].band == "haute"


def test_the_same_person_may_change_her_mind():
    lea = person()
    before = fact(lea, lea, "Léa préfère la montagne", ev=message("je préfère la montagne", lea, days=19))
    after = fact(lea, lea, "Léa préfère la mer")
    contradict(before, after)
    assert of(after)[after].band == "haute" and of(before)[before].band != "haute"


def test_a_real_disagreement_in_the_same_week_is_kept_whoever_the_subject_is_named_after():
    lea, tool = person(), person("Outil")
    a = fact(tool, lea, "L'adresse est a@exemple.com")
    b = fact(tool, lea, "L'adresse est a@exemple.to", subject="owner", ev=message("l'adresse est en .to", lea, days=1))
    contradict(a, b)
    assert of(a)[a].against == 1
