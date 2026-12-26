"""The family tree joined to the living people (kinship.py). One invented family, test database."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest

from walter_memory import entities, events, kinship, organic, properties, resolve
from walter_memory.db import connection

from test_certainty_sources import NOW, fact, shipped_vocabulary  # noqa: F401


@pytest.fixture(autouse=True)
def on(monkeypatch):
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": {**(base.get("kardex") or {}), "kin": "on", "drawers": "on", "certainty": "on"}})


def one(name, *, born=None, sex=None, kin=None, tree=False, props=None, status="active", died=None):
    a = {"properties": {k: [{"value": v, "status": "current", "source": "pytest", "ref": uuid.uuid4().hex}] for k, v in (props or {}).items()}}
    if tree:
        a["genealogy"] = {"tree": "pytest", "xref": uuid.uuid4().hex, "born": born, "sex": sex, "kin_to_owner": kin, "died": died}
    with connection() as c:
        return c.execute("""insert into core.entities (entity_type, canonical_name, attributes, status) values ('person', %s, %s, %s)
                            returning entity_id::text i""", (name, json.dumps(a), status)).fetchone()["i"]


def tie(s, o, kin=None, by="genealogy", predicate="family_of"):
    with connection() as c:
        entities.relate(c, s, predicate, o, [], "cloud_allowed", NOW, derived_by=by, attributes={"kin": kin} if kin else {})


def account(who):
    """A confirmed account, through the ordinary door."""
    ident = f"pytest-{uuid.uuid4().hex}"
    ev = events.record_events([{"event_type": "message.received", "source": "beeper", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                "thread_id": ident, "occurred_at": NOW, "payload": {}, "content": "salut", "privacy_class": "cloud_allowed",
                                "actor": {"external_id": ident, "display_name": "x"}}])["event_ids"][0]
    with connection() as c:
        i = c.execute("select actor_identity_id::text i from core.events where event_id = %s", (ev,)).fetchone()["i"]
        c.execute("delete from core.identity_links where identity_id = %s", (i,))
        c.execute("insert into core.identity_links (identity_id, entity_id, status, confidence, method) values (%s, %s, 'confirmed', 1, 'pytest')", (i, who))


@pytest.fixture
def family(monkeypatch):
    """Ego; his mother's cousin Livia (known, writes to him), her brother Corentin and her parents; his aunts."""
    x = uuid.uuid4().hex[:5].translate(str.maketrans("0123456789", "ghijklmnop"))
    n = lambda first: f"{first} Var{x}"                            # noqa: E731 — a family name of this test only
    ego = one(n("Ego"), tree=True, kin="lui-même")
    monkeypatch.setattr(entities, "owner_id", lambda conn: ego)
    p = {"ego": ego, "x": x, "livia": one(n("Livia"), tree=True, born="9 mars 1994", sex="F", kin="cousine germaine d'un parent maternelle"),
         "corentin": one(n("Corentin"), tree=True, born="2 mars 1985", sex="M", kin="cousin germain d'un parent maternel", status="inactive"),
         "pa": one(n("Jeannot"), tree=True, born="1951", sex="M", kin="apparenté par alliance"),
         "ma": one(n("Odile"), tree=True, born="1953", sex="F", kin="grand-tante maternelle")}
    for c in ("livia", "corentin"):
        tie(p[c], p["pa"], "père")
        tie(p[c], p["ma"], "mère")
        with connection() as k:
            kin = k.execute("select attributes->'genealogy'->>'kin_to_owner' k from core.entities where entity_id = %s", (p[c],)).fetchone()["k"]
        tie(ego, p[c], kin)
    account(p["livia"])
    yield p
    with connection() as c:
        c.execute("delete from core.relationships where subject_id = any(%(i)s::uuid[]) or object_id = any(%(i)s::uuid[])", {"i": [v for k, v in p.items() if k != "x"]})
        c.execute("update core.entities set status = 'inactive', canonical_name = 'fini', aliases = '{}', attributes = '{}' where canonical_name ~* %s or canonical_name in ('Corentin', 'fini') or canonical_name ~* %s", (x, "^(Cor|Corentin|Livia|Odile|Jeannot|Ego|Ancetre[0-9]+) Var"))


def found(*pair):
    with connection() as c:
        return next((k for k in kinship.candidates(c, pair[1]) if (k["tree"], k["other"]) == pair), None)


def test_the_card_says_what_she_is_to_the_owner_and_who_is_around_her(family):
    with connection() as c:
        got = dict(kinship.lines(c, family["livia"]))
    assert "cousine germaine de la mère de Monsieur" in got["lien_avec_vous.nature_du_lien"]
    assert "frère : Corentin" in got["famille_et_entourage.freres_et_soeurs"]
    assert "père : Jeannot" in got["famille_et_entourage.parents"] and "mère : Odile" in got["famille_et_entourage.parents"]


def test_her_family_is_her_parents_and_her_brother(family):
    with connection() as c:
        got = kinship.for_drawers(c, family["livia"], ["famille_et_entourage.famille_elargie"])
        assert len(got) == 2 and {d for d, _ in got} == {"famille_et_entourage.famille_elargie"}
        assert [d for d, _ in kinship.for_drawers(c, family["livia"], ["lien_avec_vous.nature_du_lien"])] == ["lien_avec_vous.nature_du_lien"]
        assert kinship.for_drawers(c, family["livia"], ["gouts.petits_plaisirs"]) == []


def test_a_person_far_down_a_wide_tree_is_still_found(family):
    for i in range(35):                                     # the first thirty hid everyone else (24/12/2026)
        tie(family["ego"], one(f"Ancetre{i} Var{family['x']}", tree=True, kin="arrière-grand-père"), "arrière-grand-père")
    with connection() as c:
        assert entities.family(c, family["ego"], only=family["livia"])[0]["kin"].startswith("cousine germaine")


def test_a_first_name_joins_only_with_the_same_place_in_the_family(family):
    brother, stranger = one("Corentin"), one("Corentin")
    tie(brother, family["livia"], by="entities.stated")
    assert found(family["corentin"], brother)["sure"]
    assert found(family["corentin"], stranger) is None      # a first name alone says nothing


def test_a_full_name_alone_stays_probable_and_the_birthday_settles_it(family):
    x = family["x"]
    alone, dated = one(f"Corentin Var{x}"), one(f"Corentin VAR{x.upper()}", props={"anniversaire": "03-02"})
    other = one(f"Corentin Var{x}", props={"anniversaire": "07-14"})
    assert found(family["corentin"], alone)["sure"] is False
    assert found(family["corentin"], dated)["sure"]
    assert found(family["corentin"], other)["against"] == ["autre date de naissance"] and not found(family["corentin"], other)["sure"]


def test_a_shortened_name_needs_the_birthday_and_the_kinship(family):
    short = one(f"Cor Var{family['x'][:2]}", props={"anniversaire": "03-02"})
    assert found(family["corentin"], short)["sure"] is False
    tie(short, family["ego"], by="entities.stated")
    assert found(family["corentin"], short)["sure"]


def test_two_people_of_the_tree_who_fit_as_well_are_never_joined(family):
    x = family["x"]
    twin = one(f"Corentin Var{x}", tree=True, born="2 mars 1985", sex="M", kin="cousin germain d'un parent maternel")
    both = one(f"Corentin Var{x}", props={"anniversaire": "03-02"})
    assert not found(family["corentin"], both)["sure"] and not found(twin, both)["sure"]


def test_joining_keeps_everything_and_can_be_undone(family):
    x = family["x"]
    met = one(f"Corentin VAR{x}", props={"anniversaire": "03-02", "metier": "luthier"})
    account(met)
    item = fact(met, met, "Corentin répare des violons")
    assert kinship.run(met, tag=f"pytest-{x}")["joined"] == 1
    with connection() as c:
        a = c.execute("select attributes a, status from core.entities where entity_id = %s", (met,)).fetchone()
        old = c.execute("select status, merged_into::text m from core.entities where entity_id = %s", (family["corentin"],)).fetchone()
        assert a["a"]["genealogy"]["born"] == "2 mars 1985" and properties.of(c, met)["metier"][0]["value"] == "luthier"
        assert (old["status"], old["m"]) == ("merged", met)
        assert dict(kinship.lines(c, met))["lien_avec_vous.nature_du_lien"].count("cousin germain de la mère")
        assert "frère : Corentin" in dict(kinship.lines(c, family["livia"]))["famille_et_entourage.freres_et_soeurs"]
        assert c.execute("select subject_entity_ids::text[] s from core.derived_items where item_id = %s", (item,)).fetchone()["s"] == [met]
    assert kinship.run(met)["joined"] == 0                  # nothing left to join
    from walter_memory import knowledge
    knowledge.revert(tag=f"pytest-{x}", confirm=True)
    with connection() as c:
        r = {k["i"]: k for k in c.execute("select entity_id::text i, status, attributes a from core.entities where entity_id = any(%s::uuid[])",
                                          ([met, family["corentin"]],)).fetchall()}
    assert r[family["corentin"]]["status"] == "inactive" and "genealogy" not in r[met]["a"]


def test_several_entries_of_one_person_all_come_together(family):
    x = family["x"]
    a, b = (one(f"Corentin Var{x}", props={"anniversaire": "03-02"}) for _ in range(2))
    account(a)
    account(b)
    assert kinship.run(family["corentin"], tag=f"pytest-{x}")["joined"] == 2
    with connection() as c:
        live = c.execute("select count(*) n from core.entities where entity_id = any(%s::uuid[]) and status <> 'merged'",
                         ([a, b, family["corentin"]],)).fetchone()["n"]
    assert live == 1


def test_observe_joins_nothing(family, monkeypatch):
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": {**base["kardex"], "kin": "observe"}})
    met = one(f"Corentin Var{family['x']}", props={"anniversaire": "03-02"})
    assert kinship.run(met) == {"joined": 0, "sure": 1, "probable": 0}


def test_ma_tante_is_read_in_the_tree(monkeypatch):
    fam = [{"id": "1", "kin": "tante maternelle"}, {"id": "2", "kin": "tante paternelle"}, {"id": "3", "kin": "cousine germaine d'un parent maternelle"},
           {"id": "4", "kin": "cousin germain maternel"}, {"id": "5", "kin": "grand-père paternel"}, {"id": "6", "kin": "grand-tante maternelle"},
           {"id": "7", "kin": "tante maternelle"}]
    monkeypatch.setattr(resolve, "_family", lambda: fam)
    monkeypatch.setattr(resolve, "_index", lambda: {"by_id": {f["id"]: {"messages": 0 if f["id"] == "7" else 5} for f in fam}})
    assert resolve.kin_groups("Comment va ma tante ?") == [("ma tante", ["1", "2"])]        # the one he never wrote to comes after
    assert resolve.kin_named("Comment va ma tante paternelle ?") == ["2"]
    assert resolve.kin_named("Parle-moi de mon grand-père") == ["5"] and resolve.kin_named("mon cousin") == ["4"]
    assert resolve.kin_groups("Les tantes du projet") == []


def test_a_birth_date_or_a_tie_that_arrives_joins_the_entry_by_itself(family):
    """No list, no command: what Memory learns wakes the comparison (Monsieur, 24/12/2026: « pas des cas uniques »)."""
    from walter_memory import assimilation, knowledge, kinship as K
    met = one(f"Corentin Var{family['x']}")
    account(met)
    waiting = "select count(*) n from processing.queue where processor = 'registry.kin' and key = 'all'"
    with connection() as c:
        c.execute("delete from processing.queue where processor = 'registry.kin'")
        properties.put(knowledge.Gate(c, generation="g1", tag=None, segment=None), met, "anniversaire", "03-02", source="memory",
                       ref=str(uuid.uuid4()), events=[], stated_at=NOW)
    with connection() as c:
        assert c.execute(waiting).fetchone()["n"] == 1
        c.execute("delete from processing.queue where processor = 'registry.kin'")
        entities.relate(c, met, "family_of", family["livia"], [], "cloud_allowed", NOW, derived_by="entities.stated")
        assert c.execute(waiting).fetchone()["n"] == 1
    assert K.PROCESSOR in assimilation.ORDER
    assert assimilation._run_one(K.PROCESSOR, {"key": K.ALL, "range_from": None, "range_to": None})["changed"] == 1
    with connection() as c:
        assert dict(K.lines(c, met))["lien_avec_vous.nature_du_lien"]


def test_a_shared_second_first_name_is_not_a_family_name():
    """24/12/2026: « Jean Louis C… », who signed a school certificate, was joined to a « Jean-Louis G… » of the tree."""
    t = {"names": [("jean", "louis", "varenne")]}
    assert kinship._name(t, {"names": [("jean", "louis", "morel")]}) == "autre nom"
    assert kinship._name(t, {"names": [("jean", "louis")]}) == "complet"
    assert kinship._name({"names": [("marie", "varenne", "duval")]}, {"names": [("marie", "varenne", "morel")]}) == "autre nom"
    assert kinship._name({"names": [("marie", "varenne", "duval")]}, {"names": [("marie", "morel", "duval")]}) == "prénom"


def test_what_walter_said_himself_proves_nothing(family):
    """An answer of Walter's, read back, repeats the tree: neither the tie nor the sentence is a clue."""
    x = family["x"]
    met = one("Corentin")
    with connection() as c:
        entities.relate(c, met, "family_of", family["livia"], [], "cloud_allowed", NOW, derived_by="entities.stated",
                        attributes={"epistemic": "agent_reported"})
        found = [k for k in kinship.candidates(c, met) if k["tree"] == family["corentin"]]
        assert not any(k["sure"] for k in found) and not any("même place dans la famille" in k["clues"] for k in found)
    assert kinship.run(met, tag=f"pytest-{x}")["joined"] == 0
    with connection() as c:                                      # the same tie said by a person counts
        entities.relate(c, met, "family_of", family["livia"], [str(uuid.uuid4())], "cloud_allowed", datetime.now(timezone.utc),
                        derived_by="entities.stated", attributes={"epistemic": "stated_owner"})
        assert any(k["sure"] for k in kinship.candidates(c, met) if k["tree"] == family["corentin"])
