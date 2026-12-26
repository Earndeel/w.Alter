"""28/11/2026 (Monsieur, after the validity / portée / relevance corrections):
- the pre-V1 stock (g0) without nature or portée is typed durably by the consolidation, a slice at a time in the
  background — never at read time — and readers then apply the portée rule to it like to any other item;
- a portée is recognised from the conversation in progress, not only from its last message (the same thread only,
  never a subject attachment; a message that names another project switches to it)."""
import json
import uuid
from datetime import datetime, timedelta, timezone

from walter_memory import consolidate, events, knowledge, nature, organic, working
from walter_memory.db import connection

NOW = datetime.now(timezone.utc)


def _item(content, attributes, *, generation="g1", derived_by="l3.extract", kind="preference"):
    with connection() as conn:
        return conn.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, privacy_class,
                                   stage, epistemic, scope, attributes, source_refs, valid_from)
                               values (%s, %s, 'derived', %s, %s, 'cloud_allowed', 'stated', 'stated_owner', 'durable',
                                       %s, '{}'::jsonb, now()) returning item_id::text id""",
                            (kind, content, derived_by, generation, json.dumps(attributes))).fetchone()["id"]


def _drop(*ids):
    with connection() as conn:
        conn.execute("delete from core.derived_changes where item_id = any(%s::uuid[])", (list(ids),))
        conn.execute("delete from core.derived_items where item_id = any(%s::uuid[])", (list(ids),))


def test_a_portee_is_recognised_from_the_conversation(monkeypatch):
    from walter_memory import projection
    known = {"sagora": "project:sagora", "walter router": "project:walterrouter"}
    monkeypatch.setattr(projection, "find_projects", lambda message, conn=None, **kw:
                        [k for n, k in known.items() if n in (message or "").lower()])
    person = {"reach": "person", "reach_on": "Alina"}
    assert not working.Scope("et qu'est-ce que je lui réponds ?").applies(person)
    assert working.Scope("et qu'est-ce que je lui réponds ?", ["Alina m'a écrit ce matin"]).applies(person)
    proj = {"reach": "project", "reach_on": "Sagora"}
    assert working.Scope("et ensuite ?", ["on avance sur Sagora"]).applies(proj)
    # the message names another project: the conversation's project no longer counts
    other = working.Scope("passons à Walter Router", ["on avance sur Sagora"])
    assert other.projects and not other.applies(proj)
    # no conversation (a new exchange): only the message counts
    assert not working.Scope("et ensuite ?").applies(proj)


def test_conversation_is_this_threads_previous_owner_messages_until_a_pause():
    tag = uuid.uuid4().hex[:8]
    thread = f"conv-{tag}"
    me = {"external_id": f"owner-{tag}", "account": "test", "display_name": "Monsieur", "is_self": True}

    def sent(text, minutes, th=thread):
        events.record_events([{"event_type": "message.sent", "source": "beeper", "source_account": "test",
                               "source_id": uuid.uuid4().hex, "thread_id": th, "content": text,
                               "privacy_class": "cloud_allowed", "occurred_at": NOW - timedelta(minutes=minutes),
                               "actor": me, "payload": {"chat": {"id": th, "type": "single"}}}])
    sent(f"vieux sujet {tag}", 600)                 # before a 2 h pause: another conversation
    sent(f"Alina m'a écrit {tag}", 30)
    sent(f"elle demande un rendez-vous {tag}", 10)
    sent(f"et je lui réponds quoi {tag}", 1)        # the current message, already ingested
    sent(f"ailleurs {tag}", 5, th=f"autre-{tag}")   # another thread is never read
    got = working.conversation("beeper", thread, message=f"et je lui réponds quoi {tag}")
    assert got == [f"elle demande un rendez-vous {tag}", f"Alina m'a écrit {tag}"]


def test_knowledge_lines_follow_the_portee_rule_whatever_their_generation(monkeypatch):
    tag = uuid.uuid4().hex[:8]
    name = f"Proj{tag}"
    ids = [_item(f"Monsieur préfère des déploiements de nuit pour {name}.",
                 {"act": "preference", "reach": "project", "reach_on": name},
                 generation="g0", derived_by=nature.STOCK_DERIVED_BY),
           _item("Monsieur aime les réponses courtes.", {"act": "preference", "reach": "universal"}),
           _item(f"Le serveur de {name} a été migré.", {"act": "fact", "reach": "project", "reach_on": name},
                 kind="fact")]
    try:
        out = working.out_of_scope(ids, "je cherche un matelas")
        assert out == {ids[0]: "scope"}                     # a fact stays reachable as history; universal always
        assert working.out_of_scope(ids, f"et pour {name} ?") == {}
        assert working.out_of_scope(ids, "et la suite ?", [f"on parle de {name}"]) == {}
        from walter_memory import projection
        monkeypatch.setattr(projection, "lifecycle", lambda on, conn=None, cat=None:
                            {"key": f"project:{on.lower()}", "status": "arrêté"} if on == name else None)
        assert working.out_of_scope(ids, f"et pour {name} ?") == {ids[0]: "suspended"}
    finally:
        _drop(*ids)


def test_the_stock_is_typed_by_the_consolidation_and_can_be_reverted():
    tag = uuid.uuid4().hex[:8]
    ids = [_item(f"Monsieur préfère un matelas ferme {tag}.", {}, generation="g0", derived_by=nature.STOCK_DERIVED_BY),
           _item(f"Relancer le fournisseur {tag}.", {}, generation="g0", derived_by=nature.STOCK_DERIVED_BY,
                 kind="open_loop")]
    with connection() as conn:
        got = {r["item_id"] for r in nature.pending(conn, 10, only=ids, stock=True)}
        assert got == set(ids) and not nature.pending(conn, 10, only=ids)       # the g1 loop never takes them

    def chat(messages, **kw):
        body = messages[0]["content"]
        keys = [line.split(" · ")[0] for line in body.splitlines() if line.startswith("E") and " · " in line]
        answers = {"preference": {"nature": "preference", "portee": "domaine", "sur": "le sommeil"},
                   "open_loop": {"nature": "objectif", "portee": "tache", "sur": None}}
        out = {}
        for k in keys:
            line = next(x for x in body.splitlines() if x.startswith(k + " · "))
            out[k] = answers["open_loop" if "open_loop/" in line else "preference"]
        return {"content": json.dumps(out), "model": "test"}

    stamp = f"typage-g0-test-{tag}"
    try:
        r = nature.retype(10, apply=True, stock=True, only=ids, tag=stamp, chat=chat)
        assert r["typed"] == 2 and r["changed"] == 2
        with connection() as conn:
            rows = {x["id"]: x for x in conn.execute("""select item_id::text id, generation, attributes from core.derived_items
                                                        where item_id = any(%s::uuid[])""", (ids,))}
        assert {x["generation"] for x in rows.values()} == {"g0"}           # never moved to another generation
        assert rows[ids[0]]["attributes"]["reach"] == "domain" and rows[ids[0]]["attributes"]["act"] == "preference"
        assert rows[ids[1]]["attributes"]["act"] == "goal" and rows[ids[1]]["attributes"]["reach"] == "task"
        with connection() as conn:
            assert not nature.pending(conn, 10, only=ids, stock=True)       # typed once, durably
        knowledge.revert(stamp, confirm=True)
        with connection() as conn:
            back = conn.execute("select count(*) n from core.derived_items where item_id = any(%s::uuid[]) "
                                "and attributes ? 'reach'", (ids,)).fetchone()["n"]
        assert back == 0
    finally:
        _drop(*ids)


def test_the_stock_slice_is_paced_and_never_runs_twice_at_once(monkeypatch):
    cfg = {**organic.settings(), "consolidation": {"stock_typing": "active", "stock_every_s": 600, "stock_slice": 5}}
    monkeypatch.setattr(organic, "settings", lambda: cfg)
    started = []
    monkeypatch.setattr(consolidate, "_stock_slice", lambda n: (started.append(n), consolidate._stock_lock.release()))
    monkeypatch.setattr(consolidate, "_stock_last", 0.0)
    assert consolidate.start_stock_typing(now=10_000.0) == {"started": 5}
    assert consolidate.start_stock_typing(now=10_100.0) is None           # not due yet
    assert consolidate.start_stock_typing(now=10_700.0) == {"started": 5}
    cfg["consolidation"]["stock_typing"] = "paused"
    assert consolidate.start_stock_typing(now=20_000.0) is None
    import time
    time.sleep(0.2)
    assert started == [5, 5]
