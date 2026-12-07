"""Two entries with the same full name: merged only on cited precise facts, never on the name (07/12/2026, hypotheses.py)."""
import json
import uuid

from walter_memory import hypotheses
from walter_memory.db import connection


def _person(name, source, facts=()):
    with connection() as c:
        e = c.execute("insert into core.entities (entity_type, canonical_name) values ('person', %s) returning entity_id::text id",
                      (name,)).fetchone()["id"]
        i = c.execute("""insert into core.source_identities (source, account, external_id, display_name)
                         values (%s, 'acc', %s, %s) returning identity_id::text id""", (source, str(uuid.uuid4()), name)).fetchone()["id"]
        c.execute("insert into core.identity_links (identity_id, entity_id, status, confidence, method) values (%s, %s, 'confirmed', 1, 'single_identity')",
                  (i, e))
        for f in facts:
            c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, epistemic, stage, privacy_class,
                                                       attributes, subject_entity_ids)
                         values ('fact', %s, 'derived', 'l3.extract', 'g1', 'stated_third_party', 'stated', 'cloud_allowed', '{}', %s::uuid[])""",
                      (f, [e]))
    return e, i


def _hypothesis(identity, entity):
    with connection() as c:
        c.execute("insert into core.identity_links (identity_id, entity_id, status, confidence, method) values (%s, %s, 'proposed', 0.4, 'name_match')",
                  (identity, entity))


def _answer(verdict, agree=0, clash=0, bogus=False):
    """Cites the first `agree` / `clash` facts of each side, as received; `bogus` adds an id that does not exist."""
    calls = []

    def chat(messages, **kw):
        data = json.loads(messages[1]["content"])
        calls.append(data)
        fa, fb = [f["id"] for f in data["A"]["faits"]], [f["id"] for f in data["B"]["faits"]]
        pairs = list(zip(fa, fb))
        agreed = [{"a": a, "b": b, "pourquoi": "même fait"} for a, b in pairs[:agree]] + ([{"a": fa[0], "b": "Bf9"}] if bogus else [])
        return {"content": json.dumps({"verdict": verdict, "raison": "test", "concordances": agreed,
                                       "incompatibilites": [{"a": a, "b": b, "pourquoi": "contradiction"} for a, b in pairs[:clash]]}),
                "model": "fake"}
    return chat, calls


def _status(e):
    with connection() as c:
        return c.execute("select status from core.entities where entity_id = %s", (e,)).fetchone()["status"]


def test_precise_converging_facts_merge_and_a_name_alone_is_never_asked():
    tag = uuid.uuid4().hex[:6]
    a, _ = _person(f"Nora Test{tag}", "beeper", [f"Née le 3 mai 1990 {tag}", f"Infirmière à Lyon {tag}"])
    b, ib = _person(f"Nora Test{tag}", "gmail", [f"Anniversaire le 3 mai {tag}", f"Travaille à l'hôpital de Lyon {tag}"])
    _hypothesis(ib, a)
    lone, il = _person(f"Nora Test{tag}", "beeper")
    _hypothesis(il, a)
    chat, calls = _answer("même personne", agree=2)
    r = hypotheses.weigh(a, chat=chat)
    assert r["asked"] == 1 and r["merged"] == 1, r
    assert "Nora" in calls[0]["nom"] and len(calls[0]["A"]["faits"]) == 2
    assert sorted([_status(a), _status(b)]) == ["active", "merged"] and _status(lone) == "active"
    kept = a if _status(a) == "active" else b                       # the name-only pair now waits on the kept entry
    again = hypotheses.weigh(kept, chat=chat)
    assert again["pairs"] == 1 and again["name_only"] == 1 and len(calls) == 1


def test_a_vague_or_uncited_answer_keeps_the_hypothesis_and_is_never_asked_twice():
    tag = uuid.uuid4().hex[:6]
    a, _ = _person(f"Sami Test{tag}", "beeper", [f"Aime le football {tag}"])
    b, ib = _person(f"Sami Test{tag}", "gmail", [f"Parle français {tag}"])
    _hypothesis(ib, a)
    chat, calls = _answer("même personne", agree=1, bogus=True)   # one concordance, and an id that does not exist
    assert hypotheses.weigh(a, chat=chat)["kept"] == 1
    hypotheses.weigh(a, chat=chat)
    assert len(calls) == 1 and _status(a) == _status(b) == "active"


def test_a_cited_incompatibility_sets_the_proposal_aside():
    tag = uuid.uuid4().hex[:6]
    a, _ = _person(f"Lina Test{tag}", "beeper", [f"A 8 ans en 2026 {tag}"])
    b, ib = _person(f"Lina Test{tag}", "gmail", [f"Mère de deux enfants adultes {tag}"])
    _hypothesis(ib, a)
    chat, _ = _answer("deux personnes", clash=1)
    assert hypotheses.weigh(a, chat=chat)["set_aside"] == 1
    with connection() as c:
        assert c.execute("select status from core.identity_links where identity_id = %s and entity_id = %s", (ib, a)).fetchone()["status"] == "rejected"
    assert _status(a) == _status(b) == "active"
