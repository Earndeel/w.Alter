"""An understanding lives (03/12/2026): what was known before V1 counts as what it is (a proof or a clue), an open question
waits for its answer, whatever makes a proof fall or is lived calls for a new look, an exchange is evidence of a bond, a
subject that is not a project exists, is found from any session and is understood. Throwaway database, scripted models."""
import json
import uuid
from datetime import timedelta

from test_understanding import NOW, Model, decide, item, never, point, thing
from test_views import _embed
from walter_memory import assimilation, entities, knowledge, understanding, views
from walter_memory.db import connection


def old(ents, text, *, status="legacy_derived", kind="memory", days=90):
    with connection() as c:
        return c.execute("""insert into core.derived_items (kind, content, status, derived_by, subject_entity_ids, generation, privacy_class,
                              attributes, source_event_ids, valid_from, created_at)
                            values (%s, %s, %s, 'hindsight', %s::uuid[], 'g0', 'cloud_allowed', '{}', %s::uuid[], %s, %s) returning item_id::text id""",
                         (kind, text, status, ents, [str(uuid.uuid4())], NOW - timedelta(days=days), NOW - timedelta(days=days))).fetchone()["id"]


def u_of(key):
    with connection() as c:
        return understanding.current(c, key)


def queued(key):
    with connection() as c:
        r = c.execute("select reason from processing.queue where processor = %s and key = %s", (understanding.PROCESSOR, key)).fetchone()
    return r and r["reason"]


def test_older_knowledge_is_evidence_and_a_clue_alone_makes_a_hypothesis():
    e = thing()
    for i in range(4):
        item([e], f"Constat {i}")
    for i in range(3):
        old([e], f"Ancien souvenir {i}", days=200 + i)
    old([e], "Décision ancienne sourcée", status="derived", kind="decision", days=100)
    old([e], "Transcription brute", kind="document")
    seen = Model(lambda t: {"points": [
        point("Tiré des indices.", [x.split()[0] for x in t.splitlines() if "Ancien souvenir" in x]),
        point("Tiré d'une preuve.", [x.split()[0] for x in t.splitlines() if "Décision ancienne" in x]),
        point("Les deux.", ["K1", *[x.split()[0] for x in t.splitlines() if "Ancien souvenir" in x][:1]])]})
    assert understanding.understand(f"entity:{e}", chat=seen)["status"] == "stored"
    kinds = {p["text"]: p["kind"] for p in u_of(f"entity:{e}")["points"]}
    assert kinds == {"Tiré des indices.": "hypothèse", "Tiré d'une preuve.": "fait", "Les deux.": "fait"}
    assert "indice d'avant la V1" in seen.seen[0] and "Transcription brute" not in seen.seen[0]


def test_old_knowledge_linked_today_is_new_to_the_understanding():
    e = thing()
    for i in range(6):
        item([e], f"Constat {i}")
    understanding.understand(f"entity:{e}", chat=Model({"points": [point("Vu.", ["K1"])]}))
    ids = [old([], f"Retrouvé {i}", status="derived", kind="decision") for i in range(9)]
    with connection() as c:
        g = entities.gate(c, None)
        for i in ids:
            g.change(i, {"subject_entity_ids": [e]}, op="link", key=f"t:{i}", verdict="cited", decided_by="pytest")
    d = decide("deepen")
    assert understanding.understand(f"entity:{e}", chat=Model({"points": [point("Revu.", ["K1"])]}), decide=d)["status"] == "stored"
    assert any("Retrouvé" in x for x in d.asked[0]["new_evidence"])


def test_an_open_question_waits_for_its_answer_and_is_then_closed_with_a_proof():
    e = thing()
    for i in range(6):
        item([e], f"Constat {i}")
    key = f"entity:{e}"
    understanding.understand(key, chat=Model({"points": [point("Vu.", ["K1"])], "open_questions": [
        {"text": "Quel budget ?", "refs": ["K1"]}, {"text": "Quelle date ?", "refs": ["K2"]}]}))
    item([e], "Monsieur aime le bleu")
    d = decide("minor")
    r = understanding.understand(key, chat=never, decide=d)                       # one piece of news: confronted with the questions
    assert r["status"] == "not_due" and d.asked[0]["open_questions"] == ["Quel budget ?", "Quelle date ?"]
    assert understanding.understand(key, chat=never, decide=never)["status"] == "not_due"           # never asked twice
    assert u_of(key)["attributes"].get("put_off") is None                         # and what arrived keeps its weight
    b = item([e], "Le budget est de 500 euros")
    m = Model(lambda t: {"points": [point("Budget : 500 euros.", [next(x.split()[0] for x in t.splitlines() if "500 euros" in x)])],
                         "answered": [{"id": "Q1", "answer": "500 euros", "refs": [next(x.split()[0] for x in t.splitlines() if "500 euros" in x)]},
                                      {"id": "Q2", "answer": "inventée", "refs": []}],
                         "open_questions": [{"text": "Quelle date ?", "refs": ["K2"]}]})
    r = understanding.understand(key, chat=m, decide=decide("deepen"))
    u = u_of(key)
    assert r["answered"] == 1 and "Q1 [question ouverte depuis" in m.seen[0]
    assert u["answered"][0]["items"] == [b] and u["open_questions"] == ["Quelle date ?"]            # no proof, no answer
    assert "question résolue : Quel budget ?" in views.read({"depth": "synthesis", "key": key})["content"]
    assert "Quelle date ?" in understanding.view(e, ["analysis"])["text"]


def test_a_question_rests_on_evidence_and_goes_when_it_falls():
    e = thing()
    ids = [item([e], f"Constat {i}") for i in range(6)]
    key = f"entity:{e}"
    understanding.understand(key, chat=Model(lambda t: {"points": [point("Vu.", ["K1", "K2", "K3"])], "open_questions": [
        "Sans preuve ?", {"text": "Née d'une proposition ?", "refs": [next(x.split()[0] for x in t.splitlines() if "Constat 0" in x)]}]}))
    assert u_of(key)["open_questions"] == ["Née d'une proposition ?"]                 # no proof, no question
    with connection() as c:
        c.execute("update core.derived_items set status = 'superseded' where item_id = %s", (ids[0],))
        prev = understanding.current(c, key)
        understanding._gather(c, understanding.USES["entity"], e, prev)
    assert prev["open_questions"] == []                                                # what made it arise fell: it goes


def test_unsure_about_a_question_waits_and_a_point_without_proof_is_revised_at_once():
    e = thing()
    ids = [item([e], f"Constat {i}") for i in range(6)]
    key = f"entity:{e}"
    understanding.understand(key, chat=Model(lambda t: {"points": [
        point("Fragile.", [next(x.split()[0] for x in t.splitlines() if "Constat 0" in x)]), point("Solide.", ["K1", "K2", "K3"])],
        "open_questions": [{"text": "Quand ?", "refs": ["K1"]}]}))
    item([e], "Détail")
    assert understanding.understand(key, chat=never, decide=decide("deepen", 0.3))["status"] == "not_due"
    with connection() as c:
        c.execute("update core.derived_items set status = 'superseded' where item_id = %s", (ids[0],))
    r = understanding.understand(key, chat=Model({"points": [point("Solide.", ["P2"], src="P2")]}), decide=never)
    assert r["status"] == "stored" and [p["text"] for p in u_of(key)["points"]] == ["Solide."]


def test_whoever_changes_a_proof_or_lives_something_calls_for_a_new_look():
    e = thing()
    ids = [item([e], f"Constat {i}") for i in range(6)]
    key = f"entity:{e}"
    understanding.understand(key, chat=Model({"points": [point("Vu.", ["K1", "K2", "K3", "K4", "K5", "K6"])]}))
    with connection() as c:
        c.execute("delete from processing.queue where processor = %s", (understanding.PROCESSOR,))
        assimilation._route_derived(c, ids[0], {"op": "update", "kind": "fact", "derived_by": "l3.extract", "status": "superseded"})
        assimilation._route_derived(c, str(uuid.uuid4()), {"op": "insert", "kind": "visit", "derived_by": "flows.visits", "status": "derived"})
    assert queued(key) == "proof changed" and queued("habit:owner") == "visit"


def test_exchanges_are_evidence_of_a_bond():
    p, me_thread = thing("person", f"Ami {uuid.uuid4().hex[:6]}"), f"!{uuid.uuid4().hex}"
    with connection() as c:
        ident = c.execute("""insert into core.source_identities (source, external_id, display_name) values ('beeper', %s, 'Ami')
                             returning identity_id::text""", (uuid.uuid4().hex,)).fetchone()["identity_id"]
        c.execute("insert into core.identity_links (identity_id, entity_id, status, method) values (%s, %s, 'confirmed', 'pytest')", (ident, p))
        for i in range(60):
            c.execute("""insert into core.events (event_type, source, thread_id, occurred_at, content, privacy_class, actor_identity_id, source_id, payload)
                         values ('message.received', 'beeper', %s, %s, %s, 'cloud_allowed', %s, %s, '{}')""",
                      (me_thread, NOW - timedelta(days=60 - i), f"message {i}", ident, uuid.uuid4().hex))
        c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, privacy_class, attributes, valid_from)
                     values ('conversation', 'x', 'derived', 'flows.conversations', 'g1', 'cloud_allowed', %s, %s)""",
                  (json.dumps({"thread": me_thread, "chat_type": "single"}), NOW))
        assert understanding.mark_lived(c, "conversation", me_thread) == 2
    item([p], "Ami vit à Lyon")
    item([p], "Ami cherche un associé")
    m = Model({"points": [point("Ami proche.", ["K1", "M1"])]})
    r = understanding.understand(f"entity:{p}", chat=m, decide=never)
    assert r["status"] == "stored" and "60 messages en 60 jours" in m.seen[0]
    assert "message 59" in m.seen[0] and "message 25" in m.seen[0]                # the latest, and earlier moments


def test_a_relation_is_read_from_what_both_have_not_from_four_statements():
    a, b = thing("person", "Zoltan Testeur"), thing("project", "Projet Kalimba")
    item([a, b], "Zoltan demande une démo de Kalimba", mentions=[b])
    item([a, b], "Monsieur promet le devis de Kalimba à Zoltan", mentions=[a], kind="commitment")
    with connection() as c:
        assert understanding._pairs(c, a) == [f"relation:{'+'.join(sorted((a, b)))}"]
    item([a, b], "Kalimba : Zoltan valide le devis", mentions=[a])
    key = f"relation:{'+'.join(sorted((a, b)))}"
    r = understanding.understand(key, chat=Model({"points": [point("Client en cours.", ["K1", "K2"])]}), decide=never)
    assert r["status"] == "stored" and u_of(key)["points"][0]["text"] == "Client en cours."


def test_a_followed_subject_is_found_once_lives_by_its_evidence_and_is_a_thread():
    name = f"sommeil {uuid.uuid4().hex[:5]}"
    data = {"entities": [{"name": name, "type": "sujet"}]}
    with connection() as c:
        named = entities.cited(c, data, [{"text": f"Monsieur suit son {name}"}], [], chan="agent")
        g, ids = entities.gate(c, None), []
        for i in range(5):
            ids.append(item([], f"Constat sur le {name}, {i}"))
            entities.attach(g, ids[-1], {"names": [name]}, named, key=f"t{i}:{name}", at=NOW, cls="cloud_allowed")
        topic = next(iter(named["map"].values()))["id"]
        c.execute("update core.derived_items set valid_from = now() - interval '3 days' where item_id = %s", (ids[0],))
        row = c.execute("select attributes from core.derived_items where item_id = %s", (ids[0],)).fetchone()
    assert "mentions" not in row["attributes"] or topic not in row["attributes"]["mentions"]       # about it, not naming it
    entities.changed()
    with connection() as c:
        again = entities.cited(c, data, [{"text": f"Le {name} va mieux"}], [], chan="agent")
    assert next(iter(again["map"].values()))["id"] == topic                       # the same one next time
    entities.relevance([topic])
    with connection() as c:
        assert c.execute("select status from core.entities where entity_id = %s", (topic,)).fetchone()["status"] == "active"
        assert not any(x["entity_id"] == topic for x in entities.anchors(f"je dors mal, mon {name} est mauvais"))    # ordinary words
    with connection() as c:
        c.execute("delete from processing.queue where key = %s", (f"entity:{topic}",))
    understanding.mark_learned([topic], [])
    assert queued(f"entity:{topic}") and understanding.understand(f"entity:{topic}", force=True, chat=Model({"points": [point("Il dort mal.", ["K1"])]}))["status"] == "stored"
    with connection() as c:
        from walter_memory.search import vec
        c.execute("update views.view set embedding = %s::vector where view_key = %s", (vec(_embed(99)(["x"])[0]), f"entity:{topic}"))
        assert c.execute("select kind from views.view where view_key = %s", (f"entity:{topic}",)).fetchone()["kind"] == "subject"
    got = views.subject_candidates("j'ai encore mal dormi", None, embed=_embed(99))
    assert f"subject:{topic}" in [x["id"] for x in got["candidates"]]
    assert knowledge  # (the gate that wrote it all undoes it: knowledge.revert, tested with the rest)


def test_a_test_topic_never_becomes_a_subject():
    with connection() as c:
        e = c.execute("""insert into core.entities (entity_type, canonical_name, status, attributes) values ('topic', %s, 'inactive',
                         '{"origin": "entities@1"}') returning entity_id::text""", (f"tâche-{uuid.uuid4().hex[:6]}",)).fetchone()["entity_id"]
    for i in range(8):
        item([e], f"essai {i}")
    entities.relevance([e])
    with connection() as c:
        assert c.execute("select status from core.entities where entity_id = %s", (e,)).fetchone()["status"] == "inactive"


def test_neighbouring_points_merge_and_a_narrow_one_is_set_aside():
    e = thing()
    for i in range(8):
        item([e], f"Constat {i}")
    understanding.understand(f"entity:{e}", chat=Model({"points": [point(f"Point {i}.", [f"K{i}"]) for i in range(1, 6)]}))
    for i in range(10):
        item([e], f"Suite {i}")
    m = Model({"points": [point("Les deux vont ensemble.", ["P1", "P2"], src="P1"), point("Trois.", ["P3"], src="P3"), point("Neuf.", ["K1"])],
               "given_up": [{"id": "P4", "why": "accessoire", "refs": []}, {"id": "P5", "why": "je n'aime pas", "refs": []}]})
    with connection() as c:                      # revised, not rewritten: less than a third is later than the last writing
        c.execute("update views.version set source_refs = jsonb_set(source_refs, '{written}', to_jsonb('2100-01-01T00:00:00'::text)) where view_key = %s",
                  (f"entity:{e}",))
    understanding.understand(f"entity:{e}", force=True, chat=m)
    u = u_of(f"entity:{e}")
    texts = [p["text"] for p in u["points"]]
    assert "Point 2." not in texts and "Point 4." not in texts and "Point 5." in texts      # merged, set aside; refused without a reason
    assert len(next(p for p in u["points"] if p["text"] == "Les deux vont ensemble.")["items"]) == 2


def test_rewritten_from_the_evidence_when_much_arrived_and_its_points_find_their_ancestors():
    e = thing()
    first = [item([e], f"Constat {i}") for i in range(8)]
    understanding.understand(f"entity:{e}", chat=Model({"points": [point("Ancien.", ["K1", "K2"]), point("Abandonné.", ["K8"])]}))
    was = u_of(f"entity:{e}")["points"]
    for i in range(13):
        item([e], f"Suite {i}")
    with connection() as c:
        seen = understanding._gather(c, understanding.USES["entity"], e, None)[0]
        c.execute("update views.version set source_refs = jsonb_set(source_refs, '{written}', to_jsonb('2000-01-01T00:00:00'::text)) where view_key = %s",
                  (f"entity:{e}",))
    ids = {r["id"]: f"K{i}" for i, r in enumerate(sorted((r for r in seen if r["ref"] == "derived"), key=lambda r: r["at"], reverse=True), 1)}
    m = Model({"points": [point("Relu.", [ids[i] for i in was[0]["items"]]), point("Nouveau.", [next(k for i, k in ids.items() if i not in first)])]})
    r = understanding.understand(f"entity:{e}", force=True, chat=m)
    assert r["rewrite"] and "P1 [" not in m.seen[0]
    change = {p["text"]: p["change"] for p in u_of(f"entity:{e}")["points"]}
    assert change == {"Relu.": "revised", "Nouveau.": "new"}


def test_what_is_understood_reaches_the_answer(monkeypatch):
    """A project in capitals or lower case is recognised; the owner speaking of himself gets the part he names; an
    analysis resting on a local source is shown when the owner's policy lets Walter's models read it."""
    from walter_memory import privacy, resolve
    name = "Zu" + uuid.uuid4().hex[:5].translate(str.maketrans("0123456789", "ghijklmnop")) + "ka"
    p = thing(name=name)
    with connection() as c:
        me = entities.owner_id(c)
        if not me:
            me = thing("person", "Monsieur")
            i = c.execute("""insert into core.source_identities (source, external_id, is_self) values ('beeper', %s, true)
                             returning identity_id""", (uuid.uuid4().hex,)).fetchone()["identity_id"]
            c.execute("insert into core.identity_links (identity_id, entity_id, status, method) values (%s, %s, 'confirmed', 'pytest')", (i, me))
    resolve._CACHE.update(at=0.0, rows=[])
    for k in range(7):
        item([me], f"Il commence sa journée tard, cas {k}", privacy="local_only")
    for written in (name.upper(), name.lower()):
        got = resolve.resolve(f"où en est {written} ?")
        assert [r["candidates"][0]["entity_id"] for r in got if r["candidates"]] == [p], written
    r = [x for x in resolve.resolve("rappelle-moi mes habitudes et ce qui me bloque") if x["kind"] == "owner"]
    assert r[0]["status"] == "certain" and r[0]["candidates"][0]["entity_id"] == me
    assert resolve.owner_dimensions(r[0]["text"]) == ["habit", "problem"]
    for ordinary in ("ok continue", "c'est trop long", "fais la sauvegarde", "envoie mes photos"):
        assert resolve.owner_dimensions(ordinary) is None
    u = {"cls": "local_only", "points": [point("Il se lève tard.", []) | {"items": ["a"], "events": []}], "open_questions": ["Et le week-end ?"],
         "at": NOW, "evidence": 7, "stale": None}
    monkeypatch.setattr(understanding, "current", lambda conn, key: u if key == "habit:owner" else None)
    monkeypatch.setattr(privacy, "cloud_ceiling", lambda: "local_only")
    v = understanding.view(me, ref="mes habitudes")
    assert "Il se lève tard." in v["text"] and "Et le week-end ?" in v["text"]
    monkeypatch.setattr(privacy, "cloud_ceiling", lambda: "redacted_cloud")
    assert not understanding.view(me, ref="mes habitudes")["text"]


def test_a_person_not_understood_yet_is_shown_by_what_is_measured(monkeypatch):
    from walter_memory import relation
    e = thing("person", "Zora Pytest")
    monkeypatch.setattr(relation, "state", lambda *a, **k: {})
    monkeypatch.setattr(relation, "blocks", lambda s: {"rhythm": ("Rythme mesuré", [("- messages par jour 4.8 → 1.1", None)], [])})
    assert "4.8 → 1.1" in understanding.view(e, ["commitments", "analysis"])["text"]
    monkeypatch.setattr(understanding, "current", lambda conn, key: {"cls": "cloud_allowed", "points": [point("Compris.", [])],
                        "open_questions": [], "at": NOW, "evidence": 7, "stale": None})
    assert "4.8 → 1.1" not in understanding.view(e, ["commitments", "analysis"])["text"]
