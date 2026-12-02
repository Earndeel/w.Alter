"""The registry of entities (Memory's, 02/12/2026): accounts → entities, merges that undo, relevance, qualification."""
import uuid

from walter_memory import entities, knowledge
from walter_memory.db import connection


def account(conn, source, acc, ext, name, *, author="human", phones=(), emails=()):
    return conn.execute("""insert into core.source_identities (source, account, external_id, display_name, phones, emails, attributes)
                           values (%s, %s, %s, %s, %s, %s, jsonb_build_object('author', %s::text)) returning identity_id::text i""",
                        (source, acc, ext, name, list(phones), list(emails), author)).fetchone()["i"]


def entity_of(conn, identity):
    return conn.execute("""select entity_id::text e from core.identity_links where identity_id = %s and status = 'confirmed'""",
                        (identity,)).fetchone()["e"]


def split(conn, identity, name):
    """The former state: one entity of its own for this account."""
    e = entities.ensure(conn, "person", f"{name} {uuid.uuid4().hex[:6]}")
    conn.execute("update core.entities set canonical_name = %s where entity_id = %s", (name, e))
    knowledge.write_links(conn, identity, [{"entity_id": e, "status": "confirmed", "confidence": 0.9,
                                            "method": "single_identity", "provenance": {}}])
    return e


def test_the_same_network_id_seen_through_a_renamed_account_is_one_entity_and_the_merge_undoes_exactly():
    u = uuid.uuid4().hex[:8]
    with connection() as conn:
        a = account(conn, "beeper", "net", f"@net_{u}:beeper.local", f"Zoe {u}")
        b = account(conn, "beeper", "net.55", f"@net_{u}:beeper.local", f"Zoé {u} Martin")
        ea, eb = split(conn, a, f"Zoe {u}"), split(conn, b, f"Zoé {u} Martin")
        it = conn.execute("""insert into core.derived_items (kind, content, derived_by, processor_version, status, generation, privacy_class,
                               subject_entity_ids, attributes) values ('fact', %s, 'test', '1', 'derived', 'g1', 'cloud_allowed', %s::uuid[], '{}')
                             returning item_id::text i""", (f"fait {u}", [eb])).fetchone()["i"]
        before = (entity_of(conn, a), entity_of(conn, b))
    r = entities.reconcile_identities(tag=f"t-{u}")
    assert r["merged"] >= 1
    with connection() as conn:
        assert entity_of(conn, a) == entity_of(conn, b)
        keep = entity_of(conn, a)
        drop = ({ea, eb} - {keep}).pop()
        d = conn.execute("select status, merged_into::text m from core.entities where entity_id = %s", (drop,)).fetchone()
        assert d["status"] == "merged" and d["m"] == keep and entities.live(conn, drop) == keep
        assert conn.execute("select subject_entity_ids::text[] s from core.derived_items where item_id = %s", (it,)).fetchone()["s"] == [keep]
        names = conn.execute("select canonical_name, aliases from core.entities where entity_id = %s", (keep,)).fetchone()
        assert {f"Zoe {u}", f"Zoé {u} Martin"} <= {names["canonical_name"], *names["aliases"]}
        group = conn.execute("select change_group g from core.derived_changes where item_id = %s and op = 'merge' limit 1", (drop,)).fetchone()["g"]
    assert entities.reconcile_identities()["merged"] == 0              # nothing left to do: no write
    entities.unmerge(group, confirm=True)
    with connection() as conn:
        assert (entity_of(conn, a), entity_of(conn, b)) == before
        assert conn.execute("select status from core.entities where entity_id = %s", (drop,)).fetchone()["status"] == "active"
        assert conn.execute("select subject_entity_ids::text[] s from core.derived_items where item_id = %s", (it,)).fetchone()["s"] == [eb]


def test_the_same_first_name_never_merges_and_different_natures_stay_a_hypothesis():
    u = uuid.uuid4().hex[:8]
    with connection() as conn:
        a = account(conn, "beeper", "n1", f"@x_{u}:beeper.local", "Michaël")
        b = account(conn, "beeper", "n2", f"@y_{u}:beeper.local", "Michaël")
        c = account(conn, "gmail", "g", f"one-{u}", "Boutique", emails=[f"{u}@ex.fr"])
        d = account(conn, "beeper", "n3", f"@z_{u}:beeper.local", "Robot", emails=[f"{u}@ex.fr"])
        ec, ed = split(conn, c, f"Boutique {u}"), split(conn, d, f"Robot {u}")
        conn.execute("update core.entities set entity_type = 'bot' where entity_id = %s", (ed,))
    r = entities.reconcile_identities()
    assert r["held"] >= 1
    with connection() as conn:
        assert entity_of(conn, a) != entity_of(conn, b)
        assert entity_of(conn, c) == ec and entity_of(conn, d) == ed
        assert conn.execute("""select count(*) n from core.identity_links where status = 'proposed' and method = 'strong_key_held'
                               and identity_id = any(%s::uuid[])""", ([c, d],)).fetchone()["n"] == 1


def test_an_account_hidden_by_the_secret_mask_identifies_nothing():
    keys = entities.strong_keys({"source": "beeper", "external_id": "@telegram_***:x", "phones": [], "emails": [], "is_self": False,
                                 "author": "bot"})
    assert not keys


def test_a_latent_entity_wakes_on_evidence_and_sleeps_without_it():
    u = uuid.uuid4().hex[:8]
    with connection() as conn:
        a = account(conn, "beeper", "n1", f"@l_{u}:beeper.local", f"Laure {u}")
    entities.reconcile_identities()
    with connection() as conn:
        e = entity_of(conn, a)
        status = lambda: conn.execute("select status from core.entities where entity_id = %s", (e,)).fetchone()["status"]
        assert status() == "inactive"                               # an account seen, no more
        conn.execute("""insert into core.derived_items (kind, content, derived_by, processor_version, status, generation, privacy_class,
                          subject_entity_ids, attributes) values ('fact', %s, 'l3.extract', '4', 'derived', 'g1', 'cloud_allowed', %s::uuid[], '{}')""",
                     (f"Laure {u} est comptable", [e]))
    assert entities.relevance([e])["woken"] == 1
    with connection() as conn:
        assert conn.execute("select status from core.entities where entity_id = %s", (e,)).fetchone()["status"] == "active"
        conn.execute("update core.derived_items set status = 'retracted' where content = %s", (f"Laure {u} est comptable",))
    assert entities.relevance([e])["latent"] == 1


def test_a_project_like_name_is_qualified_by_decision_once_and_never_against_the_owner():
    u = uuid.uuid4().hex[:8]
    with connection() as conn:
        e = entities.ensure(conn, "project", f"Outil {u}")
        mine = entities.ensure(conn, "project", f"Voulu {u}", attributes={"qualification": {"by": "owner", "nature": "personal"}})
        for x in (e, mine):
            conn.execute("""insert into core.derived_items (kind, content, derived_by, processor_version, status, generation, privacy_class,
                              subject_entity_ids, attributes) values ('fact', %s, 'l3.extract', '4', 'derived', 'g1', 'cloud_allowed', %s::uuid[], '{}')""",
                         (f"Monsieur utilise l'outil {u}", [x]))
    asked = []

    def decide(state, questions, **kw):
        asked.append(state)
        return {"answers": {k: {"choice": "external" if k.endswith("_standing") else "tool", "confidence": 0.9}
                            for k in questions}, "model": "t"}
    r = entities.qualify([e, mine], decide=decide)
    assert r["decided"] == 1 and len(asked) == 1
    with connection() as conn:
        row = conn.execute("select entity_type, attributes->'qualification' q from core.entities where entity_id = %s", (e,)).fetchone()
        assert row["entity_type"] == "tool" and row["q"]["nature"] == "tool" and row["q"]["standing"] == "external"
        assert conn.execute("select entity_type t from core.entities where entity_id = %s", (mine,)).fetchone()["t"] == "project"


def test_a_new_project_like_entity_of_the_same_declared_name_joins_the_first_one(monkeypatch):
    from walter_memory import projection
    u = uuid.uuid4().hex[:8]
    key = f"project:orga{u}"
    monkeypatch.setattr(projection, "resolve", lambda s: key if u in s else "project:none")
    monkeypatch.setattr(projection, "catalog", lambda conn, fresh=False: {key: {"key": key}})
    with connection() as conn:
        a = entities.ensure(conn, "project", f"Orga {u}")
        b = entities.ensure(conn, "project", f"L'orga {u} de l'été")
    r = entities.reconcile_projects(tag=f"p-{u}")
    assert r["merged"] == 1
    with connection() as conn:
        assert {entities.live(conn, a), entities.live(conn, b)} == {entities.live(conn, a)}
        assert conn.execute("select attributes->>'project_key' k from core.entities where entity_id = %s",
                            (entities.live(conn, a),)).fetchone()["k"] == key


def test_one_index_answers_every_reader_and_a_latent_person_comes_last():
    from walter_memory import resolve
    u = "".join(chr(97 + int(c, 16)) for c in uuid.uuid4().hex[:7])
    with connection() as conn:
        act = entities.ensure(conn, "person", f"Zélie {u}")
        conn.execute("""insert into core.entities (entity_type, canonical_name, status) values ('person', %s, 'inactive')""", (f"Zélie {u}",))
        lat = conn.execute("""insert into core.entities (entity_type, canonical_name, status) values ('person', %s, 'inactive')
                              returning entity_id::text i""", (f"Ouma {u}",)).fetchone()["i"]
    entities.changed()
    assert [r["id"] for r in resolve.find(f"zelie {u}")] == [act]             # an active one hides the latent homonym
    assert [r["id"] for r in resolve.find(f"OUMA {u}")] == [lat]              # nobody else: the latent one is found
    assert resolve.find(f"OUMA {u}", latent=False) == []
