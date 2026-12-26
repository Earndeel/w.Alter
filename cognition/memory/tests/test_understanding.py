"""One mechanism understands everything (02/12/2026): each use brings its evidence and its question; the previous points are
kept, revised or given up with a proof; a point without proof is dropped; the same evidence is never read twice; a proof
that falls makes the understanding stale; what is written is undone. Throwaway database, scripted models."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from walter_memory import consolidate, entities, knowledge, understanding, views
from walter_memory.db import connection

NOW = datetime.now(timezone.utc)


def thing(etype="project", name=None, status="active"):
    with connection() as c:
        return c.execute("insert into core.entities (entity_type, canonical_name, status) values (%s, %s, %s) returning entity_id::text",
                         (etype, name or f"Chose {uuid.uuid4().hex[:6]}", status)).fetchone()["entity_id"]


def item(ents, text, *, kind="fact", epistemic="stated_owner", act=None, privacy="cloud_allowed", mentions=(), ev=True):
    with connection() as c:
        return c.execute("""insert into core.derived_items (kind, content, status, derived_by, subject_entity_ids, generation,
                              epistemic, stage, privacy_class, attributes, source_event_ids)
                            values (%s, %s, 'derived', 'l3.extract', %s::uuid[], 'g1', %s, 'stated', %s, %s, %s::uuid[])
                            returning item_id::text id""",
                         (kind, text, ents, epistemic, privacy, json.dumps({"act": act, "mentions": list(mentions)}),
                          [str(uuid.uuid4())] if ev else [])).fetchone()["id"]


class Model:
    """Answers the points it was given; remembers what it was shown."""
    def __init__(self, answer):
        self.answer, self.seen, self.kw = answer, [], []

    def __call__(self, messages, **kw):
        self.seen.append(messages[1]["content"])
        self.kw.append(kw)
        a = self.answer(messages[1]["content"]) if callable(self.answer) else self.answer
        return {"content": json.dumps(a), "model": "scripted"}


def decide(choice, conf=0.9):
    def f(state, questions, **kw):
        f.asked.append(state)
        return {"answers": {"due": {"choice": choice, "confidence": conf}}, "model": "scripted"}
    f.asked = []
    return f


def never(*a, **k):
    raise AssertionError("asked")


def point(text, refs, src=None, kind="fait"):
    return {"from": src, "text": text, "kind": kind, "refs": refs}


def test_a_first_understanding_cites_its_proofs_and_drops_what_has_none():
    e = thing()
    ids = [item([e], f"Constat numéro {i}") for i in range(6)]
    m = Model({"points": [point("Fondé.", ["K1", "K2"]), point("Sans preuve.", ["K99"]), point("Lecture.", ["K3"], kind="bizarre")],
               "open_questions": ["Quand ?"]})
    r = understanding.understand(f"entity:{e}", chat=m, decide=never)         # the first one needs no decision
    assert r["status"] == "stored" and r["points"] == 2 and r["dropped"] == 1 and r["version"] == 1
    assert m.kw[0]["poste"] == "memory_extraction"                            # the Router's choice, never a hardcoded model
    with connection() as c:
        u = understanding.current(c, f"entity:{e}")
        n = c.execute("select count(*) n from views.evidence where view_key = %s and ref_kind = 'derived'", (f"entity:{e}",)).fetchone()["n"]
        ch = c.execute("""select op, target_table, decided_by from core.derived_changes where key = %s""",
                       (f"understand:entity:{e}:1",)).fetchone()
    assert [p["kind"] for p in u["points"]] == ["fait", "interprétation"] and n == 3 and set(u["points"][0]["items"]) <= set(ids)
    assert (ch["op"], ch["target_table"], ch["decided_by"]) == ("create", "views", "model:memory_extraction")
    v = understanding.view(e, ["analysis"])
    assert "Fondé." in v["text"] and "Sans preuve" not in v["text"]
    d = views.read({"depth": "details", "key": f"entity:{e}"})
    assert "Constat numéro" in d["content"]


def test_too_little_is_not_understood_and_the_same_evidence_is_never_read_twice():
    e = thing()
    item([e], "Un seul constat")
    assert understanding.understand(f"entity:{e}", chat=never, decide=never)["status"] == "not_due"
    for i in range(6):
        item([e], f"Constat {i}")
    m = Model({"points": [point("Vu.", ["K1"])]})
    assert understanding.understand(f"entity:{e}", chat=m)["status"] == "stored"
    assert understanding.understand(f"entity:{e}", chat=never, decide=never)["status"] == "not_due"
    assert len(m.seen) == 1


def test_a_revision_keeps_revises_and_gives_up_with_a_proof():
    e = thing()
    old = [item([e], f"Le site utilise MySQL, note {i}") for i in range(6)]
    understanding.understand(f"entity:{e}", chat=Model({"points": [point("Base MySQL.", ["K1", "K2"]), point("Site en ligne.", ["K3"]),
                                                                   point("Jamais cité ensuite.", ["K4"])]}))
    for i in range(5):
        item([e], f"La base passe à Postgres, note {i}", kind="decision")
    d = decide("deepen")
    m = Model({"points": [point("Base Postgres depuis décembre.", ["K1", "K2"], src="P1"), point("Site en ligne.", ["P2"], src="P2")],
               "given_up": [{"id": "P3", "why": "sans preuve nouvelle", "refs": []}]})
    r = understanding.understand(f"entity:{e}", chat=m, decide=d)
    assert r["status"] == "stored" and r["version"] == 2 and r["revised"] == 1 and len(d.asked) == 1
    assert "P1 [" in m.seen[0] and "★" in m.seen[0]                           # what is understood, and what is new
    with connection() as c:
        u = understanding.current(c, f"entity:{e}")
    texts = {p["text"]: p for p in u["points"]}
    assert "Base MySQL." not in texts and texts["Base Postgres depuis décembre."]["change"] == "revised"
    assert set(texts["Site en ligne."]["items"]) <= set(old)                  # its own proofs, never the point itself
    assert "Jamais cité ensuite." in texts                                    # given up without a proof: kept while its proofs hold
    assert "révisé" in views.read({"depth": "synthesis", "key": f"entity:{e}"})["content"]


def test_decision_says_whether_a_revision_is_worth_it_and_waiting_raises_the_bar():
    e = thing()
    for i in range(6):
        item([e], f"Constat {i}")
    understanding.understand(f"entity:{e}", chat=Model({"points": [point("Vu.", ["K1"])]}))
    for i in range(4):
        item([e], f"Détail {i}")
    r = understanding.understand(f"entity:{e}", chat=never, decide=decide("minor"))
    assert r["status"] == "put_off" and r["verdict"] == "minor"
    for i in range(5):
        item([e], f"Autre détail {i}")                                        # 10 < 8 × 2: the bar was raised
    assert understanding.understand(f"entity:{e}", chat=never, decide=never)["status"] == "not_due"
    for i in range(3):
        item([e], f"Encore {i}")
    assert understanding.understand(f"entity:{e}", chat=Model({"points": [point("Revu.", ["K1"])]}),
                                    decide=decide("none", 0.3))["status"] == "stored"      # unsure: revised, never ignored


def test_a_proof_that_falls_makes_it_stale_weighs_and_its_point_goes_when_nothing_holds_it():
    e = thing()
    for i in range(6):
        item([e], f"Constat {i}")
    understanding.understand(f"entity:{e}", chat=Model(lambda t: {"points": [point("Tient à un constat.", ["K1"]), point("Tient à deux.", ["K2", "K3"])]}))
    with connection() as c:
        u = understanding.current(c, f"entity:{e}")
        gone = [p["items"][0] for p in u["points"]]
        c.execute("update core.derived_items set status = 'superseded', valid_to = now() where item_id = any(%s::uuid[])", (gone,))
    assert consolidate.invalidate(gone) >= 1
    with connection() as c:
        assert understanding.current(c, f"entity:{e}")["stale"]
    assert "une de ses preuves a changé" in understanding.view(e, ["analysis"])["text"]
    item([e], "Un constat de plus"), item([e], "Et un autre")
    m = Model({"points": [point("Nouveau.", ["K1"])]})
    assert understanding.understand(f"entity:{e}", chat=m, decide=decide("deepen"))["gone"] == 2
    with connection() as c:
        texts = [p["text"] for p in understanding.current(c, f"entity:{e}")["points"]]
    assert "Tient à deux." in texts and "Tient à un constat." not in texts


def test_an_undone_understanding_gives_the_former_one_back():
    e = thing()
    for i in range(6):
        item([e], f"Constat {i}")
    tag = f"pytest-{uuid.uuid4().hex[:6]}"
    understanding.understand(f"entity:{e}", chat=Model({"points": [point("Premier.", ["K1"])]}))
    understanding.understand(f"entity:{e}", force=True, tag=tag, chat=Model({"points": [point("Second.", ["K1"], src="P1")]}))
    assert knowledge.revert(tag=tag, confirm=True)["restored"] == 1
    with connection() as c:
        u = understanding.current(c, f"entity:{e}")
    assert [p["text"] for p in u["points"]] == ["Premier."] and u["version"] == 3


def test_links_are_stated_by_their_proofs_only_and_retracted_when_they_fall():
    e, p, stranger = thing(), thing("person"), thing("person")
    ids = [item([e, p], f"La personne {i} est cliente du projet") for i in range(6)]
    item([stranger], "Sans rapport")
    m = Model({"points": [point("Un client.", ["K1"])], "links": [{"from": "E1", "link": "client_of", "to": "E0", "refs": ["K1", "K2"]},
                                                                  {"from": "E9", "link": "owns", "to": "E0", "refs": ["K1"]},
                                                                  {"from": "E1", "link": "involves", "to": "E0", "refs": ["K1"]}]})
    r = understanding.understand(f"entity:{e}", chat=m)
    assert r["links"] == 1
    with connection() as c:
        rel = entities.related(c, e)
    assert [(x["id"], x["predicate"]) for x in rel] == [(p, "client_of")]
    with connection() as c:
        c.execute("update core.derived_items set status = 'superseded' where item_id = any(%s::uuid[])", (ids,))
    for i in range(6):
        item([e], f"Autre constat {i}")
    understanding.understand(f"entity:{e}", force=True, chat=Model({"points": [point("Plus de client.", ["K1"])], "links": []}))
    with connection() as c:
        assert entities.related(c, e) == []


def test_a_relation_is_understood_for_itself_when_enough_is_said_about_both():
    e, p = thing(), thing("person")
    for i in range(6):
        item([e, p], f"Ensemble {i}")
    understanding.understand(f"entity:{e}", chat=Model({"points": [point("Vu.", ["K1"])]}))
    key = f"relation:{'+'.join(sorted((e, p)))}"
    with connection() as c:
        assert c.execute("select 1 from processing.queue where processor = %s and key = %s", (understanding.PROCESSOR, key)).fetchone()
    r = understanding.understand(key, chat=Model({"points": [point("Il travaille dessus.", ["K1", "K2"])]}))
    assert r["status"] == "stored"
    with connection() as c:
        w = c.execute("select kind, domain, entity_ids::text[] ids from views.view where view_key = %s", (key,)).fetchone()
    assert (w["kind"], w["domain"]) == ("relation", "relations") and set(w["ids"]) == {e, p}


@pytest.mark.parametrize("use,kw", [
    ("preference", {"kind": "preference"}), ("objective", {"kind": "goal"}), ("decision", {"kind": "decision"}),
    ("behaviour", {"kind": "correction"}), ("problem", {"kind": "fact", "text": "Le serveur est en panne, cas {i}"})])
def test_the_owners_facets_use_the_same_mechanism(use, kw):
    text = kw.pop("text", f"Énoncé {use} {{i}} " + uuid.uuid4().hex[:5])
    for i in range(7):
        item([], text.format(i=i), **kw)
    r = understanding.understand(f"{use}:owner", force=True, chat=Model({"points": [point(f"Compris {use}.", ["K1", "K2"])]}))
    assert r["status"] == "stored"
    v = views.read({"depth": "overview", "key": f"{use}:owner"})
    assert f"Compris {use}." in v["content"]


def test_habits_are_counted_by_code_never_by_the_model():
    with connection() as c:
        for _ in range(3):                                                    # a habit is read from at least three counts
            name = f"Salle {uuid.uuid4().hex[:6]}"
            place = c.execute("insert into core.entities (entity_type, canonical_name, status) values ('place', %s, 'active') returning entity_id::text",
                              (name,)).fetchone()["entity_id"]
            for d in range(1, 9):
                at = NOW - timedelta(days=3 * d)
                c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, privacy_class, valid_from, attributes)
                             values ('visit', 'visite', 'derived', 'flows.visits', 'g1', 'cloud_allowed', %s, %s)""",
                          (at, json.dumps({"place_id": place, "start": at.isoformat(), "end": at.isoformat()})))
    m = Model(lambda t: {"points": [point("Va souvent à la salle.", [next(l.split()[0] for l in t.splitlines() if name in l)])]})
    r = understanding.understand("habit:owner", force=True, chat=m)
    assert r["status"] == "stored" and f"visites à « {name} » : 8 en 8 jours distincts" in m.seen[0]
    with connection() as c:
        p = understanding.current(c, "habit:owner")["points"][0]
    assert len(p["items"]) == 8                                               # every visit counted is a proof


def test_an_understanding_of_private_evidence_is_never_looser_than_it(monkeypatch):
    from walter_memory import privacy
    e = thing()
    for i in range(6):
        item([e], f"Constat {i}", privacy="redacted_cloud")
    monkeypatch.setattr(privacy, "allowed_classes", lambda c: ["cloud_allowed", "redacted_cloud"])
    understanding.understand(f"entity:{e}", chat=Model({"points": [point("Vu.", ["K1"])]}))
    with connection() as c:
        r = c.execute("""select w.privacy_class a, v.privacy_class b from views.view w join views.version v using (view_key)
                         where view_key = %s limit 1""", (f"entity:{e}",)).fetchone()
    assert (r["a"], r["b"]) == ("redacted_cloud", "redacted_cloud")


def test_what_an_extraction_taught_is_marked_not_the_owner_nor_a_latent_thing():
    e, asleep = thing(), thing(status="inactive")
    i = item([e], "Je préfère le bleu", kind="preference")
    understanding.mark_learned([e, asleep], [i])
    with connection() as c:
        keys = {r["key"] for r in c.execute("select key from processing.queue where processor = %s", (understanding.PROCESSOR,))}
    assert f"entity:{e}" in keys and f"entity:{asleep}" not in keys and "preference:owner" in keys
    assert understanding.understand(f"entity:{asleep}", chat=never, decide=never)["status"] == "latent"
    with pytest.raises(ValueError):
        understanding.split("subject:x")


def test_task_rules_expire_when_the_work_stops():
    with connection() as c:
        i = c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, scope, source_refs)
                         values ('constraint', 'Attendre avant la migration', 'derived', 'l3.extract', 'g1', 'task', %s) returning item_id::text id""",
                      (json.dumps({"source": "codex", "thread": uuid.uuid4().hex}),)).fetchone()["id"]
    assert consolidate.expire()["expired_task_rules"] >= 1
    with connection() as c:
        assert c.execute("select valid_to from core.derived_items where item_id = %s", (i,)).fetchone()["valid_to"]


def test_the_project_a_conversation_is_about_gathers_the_other_conversations_on_it():
    from walter_memory import working
    e = thing()
    with connection() as c:
        for t in ("a", "b"):
            for i in range(3):
                c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, subject_entity_ids, source_refs)
                             values ('fact', %s, 'derived', 'l3.extract', 'g1', array[%s::uuid], %s)""",
                          (f"{t}{i}", e, json.dumps({"source": "codex", "thread": f"{t}-{e[:8]}"})))
        assert entities.about_thread(c, "codex", f"a-{e[:8]}")["id"] == e
        assert working._threads(c, "codex", f"a-{e[:8]}", True) == [("codex", f"a-{e[:8]}"), ("codex", f"b-{e[:8]}")]


def test_old_knowledge_is_linked_to_what_it_names_sure_names_only_and_undone_by_its_tag():
    letters = "".join(chr(97 + int(x, 16)) for x in uuid.uuid4().hex[:6])
    full, word = f"Zora{letters} Belmont", f"Kolibri{letters}"
    p, proj = thing("person", full), thing("project", word)
    with connection() as c:
        c.execute("update core.entities set aliases = array[canonical_name] where entity_id = any(%s::uuid[])", ([p, proj],))
        ids = [c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation) values
                              ('memory', %s, 'legacy_derived', 'hindsight', 'g0') returning item_id::text id""", (t,)).fetchone()["id"]
               for t in (f"On a vu {full} pour {word}", "Rien de connu ici", f"{full.split()[0]} seule ne prouve rien")]
    entities.changed()
    tag = f"pytest-{uuid.uuid4().hex[:6]}"
    assert entities.link_stock(5000)["linked"] >= 1                           # a dry run writes nothing
    entities.link_stock(5000, apply=True, tag=tag)
    with connection() as c:
        got = [c.execute("select subject_entity_ids::text[] s, attributes->'mentions' m from core.derived_items where item_id = %s", (i,)).fetchone() for i in ids]
    assert set(got[0]["s"]) == {p, proj} == set(got[0]["m"]) and not got[1]["s"] and not got[2]["s"]
    assert knowledge.revert(tag=tag, confirm=True)["restored"] >= 1
    with connection() as c:
        assert not c.execute("select subject_entity_ids s from core.derived_items where item_id = %s", (ids[0],)).fetchone()["s"]


def test_a_weekday_is_never_counted_more_often_than_the_weeks():
    with connection() as c:
        for d in range(0, 70):
            at = NOW - timedelta(days=d)
            c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, privacy_class, valid_from, attributes)
                         values ('session', 'séance', 'derived', 'flows.work_sessions', 'g1', 'cloud_allowed', %s, %s)""",
                      (at, json.dumps({"owner_messages": 1, "end": at.isoformat()})))
        # every class readable: real local_only sessions of the same weekdays would otherwise hide them (07/12/2026)
        rows = [r["text"] for r in understanding._habits(c, "owner", ["cloud_allowed", "redacted_cloud", "local_only"])
                if "jour de semaine" in r["text"]]
    assert len(rows) == 7 and all("8 jours sur 8" in t for t in rows)


def test_a_count_takes_the_strictest_class_of_what_it_counts():
    with connection() as c:
        place = c.execute("insert into core.entities (entity_type, canonical_name, status) values ('place', %s, 'active') returning entity_id::text",
                          (f"Lieu {uuid.uuid4().hex[:6]}",)).fetchone()["entity_id"]
        # 07/12/2026: 40 distinct days, so the test place ranks among the real top-12 places of eight weeks
        for d, cls in ((d, ("local_only", "redacted_cloud", "cloud_allowed", "cloud_allowed")[d % 4]) for d in range(1, 41)):
            at = NOW - timedelta(days=d)
            c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, privacy_class, valid_from, attributes)
                         values ('visit', 'visite', 'derived', 'flows.visits', 'g1', %s, %s, %s)""",
                      (cls, at, json.dumps({"place_id": place, "start": at.isoformat(), "end": at.isoformat()})))
        rows = [r for r in understanding._habits(c, "owner", ["cloud_allowed", "redacted_cloud", "local_only"]) if "Lieu" in r["text"]]
    assert rows and rows[-1]["cls"] == "local_only"


def test_a_point_cut_by_the_old_code_is_completed_from_its_proofs_keeping_its_beginning_and_history():
    e = thing()
    [item([e], f"Constat numéro {i}") for i in range(6)]
    understanding.understand(f"entity:{e}", chat=Model({"points": [point("Fondé.", ["K1", "K2"])]}), decide=never)
    key = f"entity:{e}"
    head = "Monsieur a commencé ce projet en 2024 et l'a poursuivi"
    cut = head + " […] (suite coupée à 300 caractères par l'ancien code ; à compléter à la prochaine lecture)"

    def mark(refs):
        refs["points"][0]["text"] = cut
        return refs, ["coupé"]
    v = understanding.amend(key, mark, reason="test")["version"]
    wrong = Model({"points": {"0": "Un tout autre énoncé."}})
    assert understanding.complete_cut(key, chat=wrong)["status"] == "refused"          # beginning not kept: nothing replaced
    full = head + " jusqu'en 2025, d'après les constats."
    good = Model({"points": {"0": full}})
    r = understanding.complete_cut(key, chat=good)
    assert r["status"] == "amended" and r["completed"] == 1 and "Constat numéro" in good.seen[0]
    with connection() as c:
        u = understanding.current(c, key)
        old = c.execute("select source_refs from views.version where view_key = %s and depth = 'overview' and version = %s",
                        (key, v)).fetchone()["source_refs"]
    p = u["points"][0]
    assert p["text"] == full and p["completed"]["was"] == cut and p["items"]               # proofs and old text kept
    assert old["points"][0]["text"] == cut                                                 # the earlier version is untouched


def test_a_point_without_its_provenance_gets_it_from_its_original_messages():
    from walter_memory import events
    sid = f"pytest-meta-{uuid.uuid4().hex[:8]}"
    ev = events.record_events([{"event_type": "message.sent", "source": "beeper", "source_account": "pytest", "source_id": sid,
                                "occurred_at": NOW, "content": "Je pars à Lyon", "privacy_class": "cloud_allowed"}])["event_ids"][0]
    pts = [{"text": "Il part à Lyon.", "kind": "fait", "items": [], "events": [str(ev)]}]
    with connection() as c:
        understanding.point_meta(c, pts)
    assert pts[0]["provenance"] == ["déclaration directe"] and pts[0]["meta_from"] == "messages d'origine"
    assert pts[0]["text"] == "Il part à Lyon." and pts[0]["kind"] == "fait"


def test_a_kept_point_is_given_by_reference_and_gains_its_new_proofs():
    """15/12/2026: the routine model no longer copies a point it keeps — « from » + its new refs, no text — and an
    earlier point it does not cite stays as it was (cost: the points it rewrote word for word, ~half its output)."""
    from datetime import datetime, timezone
    at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    old = {"text": "Portal est l'interface web de Walter.", "detail": "depuis novembre", "kind": "fait", "aspect": "rôle",
           "items": ["i-old"], "events": [], "latest": "2026-11-20", "since": "2026-11-20"}
    other = {**old, "text": "Portal a un panneau Modèles.", "items": ["i-other"]}
    refs = {"P1": {"point": old}, "P2": {"point": other},
            "K1": {"ref": "derived", "id": "i-new", "events": ["e1"], "at": at, "clue": False}}
    points, given_up, dropped = understanding._checked(understanding.USES["entity"], {"points": [{"from": "P1", "refs": ["K1"]}]},
                                                       refs, {"points": [old, other]})
    assert dropped == 0 and not given_up
    kept = {p["text"]: p for p in points}
    assert kept[old["text"]]["items"] == ["i-new", "i-old"] and kept[old["text"]]["change"] == "kept"
    assert kept[old["text"]]["detail"] == "depuis novembre" and kept[old["text"]]["since"] == "2026-11-20"
    assert kept[other["text"]]["items"] == ["i-other"]           # not cited: unchanged
