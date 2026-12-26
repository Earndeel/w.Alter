"""Working memory (P1.1), test database: pending owner instructions stay verbatim until interpreted; the state is the
same from another runtime on the same subject (it is rebuilt from Memory, not from a model window); audience rules;
the agent's plan without a model; the adaptive trigger; the shadow record."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from walter_memory import events, extract2, generations, pipeline, working
from walter_memory.db import connection

NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def setup():
    extract2.set_v1_start(NOW - timedelta(days=1))
    generations.rollback(confirm=True)


def say(source, thread, who, text, at, privacy="cloud_allowed"):
    return events.record_events([{"event_type": "message.sent" if who == "owner" else "message.received",
                                  "source": source, "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                  "thread_id": thread, "occurred_at": at, "content": text,
                                  "privacy_class": privacy}])["event_ids"][0]


def model_from(items):
    def chat(messages, **kw):
        return {"content": json.dumps({"summary": "", "items": items}), "cost_usd": 0, "model": "scripted",
                "usage": {"prompt_tokens": len(messages[0]["content"]) // 4}}
    return chat


def test_pending_stays_verbatim_until_interpreted_then_becomes_knowledge():
    t = f"w-{uuid.uuid4().hex[:8]}"
    say("claude_code", t, "owner", "Ne touche jamais au fichier config.yaml de Hermes, c'est clair ?", NOW - timedelta(minutes=3))
    st = working.state("claude_code", t)
    assert [p["text"] for p in st["pending"]] == ["Ne touche jamais au fichier config.yaml de Hermes, c'est clair ?"]
    assert "mot pour mot" in st["text"] and "config.yaml" in st["text"]
    extract2.process_thread("claude_code", t, force=True, chat=model_from([
        {"kind": "constraint", "text": "Ne jamais modifier config.yaml de Hermes", "msgs": [1],
         "quote": "Ne touche jamais au fichier config.yaml de Hermes"}]))
    st = working.state("claude_code", t)
    assert [p for p in st["pending"] if not p.get("last")] == [] and st["interpreted"]["constraint"][0]["text"] == "Ne jamais modifier config.yaml de Hermes"


def test_an_instruction_with_nothing_durable_leaves_pending_without_loss():
    t = f"e-{uuid.uuid4().hex[:8]}"
    say("codex", t, "owner", "ok merci", NOW - timedelta(minutes=30))
    say("codex", t, "agent", "Avec plaisir.", NOW - timedelta(minutes=29))
    extract2.process_thread("codex", t, force=True, chat=model_from([]))
    assert [p["text"] for p in working.state("codex", t)["pending"]] == ["ok merci"]   # only as the last message, verbatim


def test_same_state_from_another_runtime_on_the_same_subject():
    a, b = f"a-{uuid.uuid4().hex[:8]}", f"b-{uuid.uuid4().hex[:8]}"
    say("hermes", a, "owner", "Pour Orion, le budget est plafonné à 500 euros", NOW - timedelta(minutes=10))
    extract2.process_thread("hermes", a, force=True, chat=model_from([
        {"kind": "constraint", "text": "Budget d'Orion plafonné à 500 euros", "msgs": [1],
         "quote": "le budget est plafonné à 500 euros"}]))
    say("hermes", a, "owner", "et livre avant vendredi", NOW - timedelta(minutes=8))           # not interpreted yet
    from walter_memory import entities
    name = f"Orion{uuid.uuid4().hex[:6]}"
    with connection() as conn:          # what the first conversation taught is about the project the second one names
        eid = conn.execute("insert into core.entities (entity_type, canonical_name, aliases, status) values ('project', %s, %s, 'active') "
                           "returning entity_id", (name, [name])).fetchone()["entity_id"]
        conn.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, source_refs) values
                          ('fact', 'Orion se livre en deux lots', 'derived', 'l3.extract', 'g1', %s)""",
                     (json.dumps({"source": "hermes", "thread": a}),))
        conn.execute("update core.derived_items set subject_entity_ids = array[%s::uuid] where source_refs->>'thread' = %s", (eid, a))
    entities.changed()
    say("codex", b, "owner", f"on reprend {name} ici", NOW - timedelta(minutes=1))
    st = working.state("codex", b, message=f"on reprend {name} ici")   # the new runtime, after any compression of the old one
    assert "Budget d'Orion plafonné à 500 euros" in st["text"]
    assert "et livre avant vendredi" in st["text"] and f"on reprend {name} ici" in st["text"]
    assert not working.state("codex", b, subject=False)["interpreted"]["constraint"]


def test_audience_and_privacy_class():
    t = f"p-{uuid.uuid4().hex[:8]}"
    say("hermes", t, "owner", "mon code de porte est 4521, garde-le pour toi", NOW - timedelta(minutes=5), "local_only")
    say("hermes", t, "owner", "prépare le rendez-vous de demain", NOW - timedelta(minutes=4))
    cloud = working.state("hermes", t)
    assert "4521" not in cloud["text"] and cloud["privacy_class"] == "cloud_allowed"
    local = working.state("hermes", t, audience="owner_local")
    assert "4521" in local["text"] and local["privacy_class"] == "local_only"


def test_pre_v1_messages_are_history_not_pending():
    t = f"old-{uuid.uuid4().hex[:8]}"
    say("codex", t, "owner", "vieille consigne d'avant la V1", NOW - timedelta(days=40))
    extract2.set_v1_start(datetime.now(timezone.utc) + timedelta(seconds=1))
    assert working.state("codex", t)["pending"] == []


def test_agent_plan_is_read_without_a_model():
    t = f"plan-{uuid.uuid4().hex[:8]}"
    sid = f"claude_code/vm/{t}"
    with connection() as conn:
        conn.execute("insert into walter_logs.sessions (session_id, runtime, native_id) values (%s, 'claude_code', %s)", (sid, t))
        for seq, args in enumerate([{"items": [{"content": "Lire", "status": "in_progress"},
                                               {"content": "Écrire", "status": "pending"},
                                               {"content": "Tester", "status": "pending"}]},
                                    {"advance": True}], 1):
            conn.execute("""insert into walter_logs.events (session_id, seq, type, occurred_at, tool, text, privacy_class, source_ref)
                            values (%s, %s, 'tool/call', %s, 'mcp__ccd_turn__update_plan', %s, 'cloud_allowed', %s)""",
                         (sid, seq, NOW - timedelta(minutes=10 - seq), json.dumps(args), f"r{seq}"))
    say("claude_code", t, "owner", "vas-y", NOW - timedelta(minutes=9))
    st = working.state("claude_code", t)
    assert [(i["content"], i["status"]) for i in st["plan"]] == [("Lire", "completed"), ("Écrire", "in_progress"),
                                                                ("Tester", "pending")]
    assert working.session_state(st)["plan"] == "Écrire"


def m(kind, text, minutes_ago):
    at = NOW - timedelta(minutes=minutes_ago)
    return {"event_type": "message.sent" if kind == "o" else "message.received", "content": text,
            "occurred_at": at, "ingested_at": at, "privacy_class": "cloud_allowed"}


@pytest.mark.parametrize("msgs,due,reason", [
    ([m("o", "on garde Postgres finalement", 2), m("a", "Noté.", 1)], True, "marker"),
    # 15/12/2026: a long message, a request or a few turns wait for the calm of the conversation (20 min)
    ([m("o", "x" * 700, 2), m("a", "Je lis.", 1)], False, None),
    ([m("o", "et le reste ?", 2), m("a", "Voici.", 1)], False, None),
    ([m("o", "on garde Postgres finalement", 1)], False, None),                       # turn still open
    ([m("o", "a ?", 4), m("a", "b", 3.5), m("o", "c ?", 3), m("a", "d", 2.5), m("o", "e ?", 2), m("a", "f", 1)], False, None),
    ([m("o", "et le reste ?", 7), m("a", "Voici.", 6)], False, None),
    ([m("o", "et le reste ?", 26), m("a", "Voici.", 25)], True, "quiet"),
    ([m("o", "tu peux faire un jeton api pour hostinger", 2), m("a", "C'est fait.", 1)], False, None),
    ([m("o", "vas-y, regarde les logs", 2), m("a", "Voici.", 1)], False, None),
    ([m("o", "désormais réponds toujours en français", 2), m("a", "Entendu.", 1)], True, "marker"),
    ([m("o", "pourquoi ça a expiré ?", 2), m("a", "Parce que…", 1)], False, None),
    ([m("o", "retiens que mon vol est le 15", 2), m("a", "Noté.", 1)], True, "remember"),
    ([m("o", "c'est faux, Annie est ma cousine", 2), m("a", "Je corrige.", 1)], True, "remember"),
])
def test_adaptive_trigger(msgs, due, reason):
    segs, tail, why = extract2.adaptive_due(msgs, NOW)
    assert bool(segs) == due and why == reason


def test_a_human_exchange_is_read_at_once_when_he_asks_to_keep_or_triage_found_it_important():
    ev = {**m("a", "Je me marie le 3 mai !", 1), "event_id": uuid.uuid4()}
    calm = [{**m("o", "super", 1), "event_id": uuid.uuid4()}, ev]
    assert not extract2._pressing(calm)
    assert extract2._pressing([{**m("o", "souviens-toi : sa fille s'appelle Lina", 1), "event_id": uuid.uuid4()}])
    with connection() as conn:
        conn.execute("""insert into triage.decisions (event_id, occurred_at, source, thread_id, action, urgency, shadow)
                        values (%s, now(), 'beeper', 't', 'notify', 'now', true)""", (ev["event_id"],))
    assert extract2._pressing(calm)
    reply = {**m("a", "Tu passes quand ?", 1), "event_id": uuid.uuid4()}
    with connection() as conn:   # 15/12/2026: wanting an answer is not urgent for memory
        conn.execute("""insert into triage.decisions (event_id, occurred_at, source, thread_id, action, urgency, shadow)
                        values (%s, now(), 'beeper', 't', 'prepare_reply', 'today', true)""", (reply["event_id"],))
    assert not extract2._pressing([reply])


def test_shadow_records_state_and_decision_without_injecting():
    t = f"sh-{uuid.uuid4().hex[:8]}"
    say("claude_code", t, "owner", "désormais réponds toujours en français", NOW - timedelta(minutes=2))
    say("claude_code", t, "agent", "Entendu.", NOW - timedelta(minutes=1))
    assert pipeline.shadow_working(limit=200) >= 1
    with connection() as conn:
        r = conn.execute("select * from extraction.working_shadow where thread_id = %s", (t,)).fetchone()
    assert r["pending"] == 1 and r["would_call"] and r["reason"] == "marker" and not r["live_due"]
    assert "désormais réponds toujours en français" in r["state"]["pending"]
    with connection() as conn:   # shadow: nothing was extracted
        assert conn.execute("select count(*) n from extraction.covered c join core.events e on e.event_id = c.event_id "
                            "where e.thread_id = %s", (t,)).fetchone()["n"] == 0


def test_context_injects_the_rules_and_the_working_state_of_the_callers_thread(monkeypatch):
    """P1.1 activated (2026-11-03): get_context(session=…) carries the thread's state and the owner's durable rules
    from any thread; a task-scoped rule stays in its thread; rules are never duplicated in the knowledge section."""
    from walter_memory import context, search
    monkeypatch.setattr(search, "search", lambda *a, **k: [])        # no index / rerank in this test
    a, b = f"r-{uuid.uuid4().hex[:8]}", f"s-{uuid.uuid4().hex[:8]}"
    say("codex", a, "owner", "désormais, toujours répondre en français dans les rapports", NOW - timedelta(hours=5))
    extract2.process_thread("codex", a, force=True, chat=model_from([
        {"kind": "preference", "text": "Les rapports sont toujours rédigés en français", "msgs": [1], "scope": "durable",
         "quote": "toujours répondre en français dans les rapports"}]))
    say("claude_code", b, "owner", "pour ce chantier, ne touche pas au dossier vendor", NOW - timedelta(minutes=20))
    extract2.process_thread("claude_code", b, force=True, chat=model_from([
        {"kind": "constraint", "text": "Ne pas modifier le dossier vendor pendant ce chantier", "msgs": [1], "scope": "task",
         "quote": "ne touche pas au dossier vendor"}]))
    say("claude_code", b, "owner", "tu peux lancer la migration du schéma maintenant", NOW - timedelta(minutes=1))
    r = context.get_context("on lance la migration ?", session=("claude_code", b), include_profile=False)
    # 07/12/2026: since M3 (25/11) a durable preference reaches the « rules »/« preferences » sections only when it applies
    # to the message (nature.applicable), never because it exists; what stays true: shown at most once, and a task-scoped
    # constraint lives in its thread's working state only
    everything = "\n".join(r["sections"].values())
    assert everything.count("Les rapports sont toujours rédigés en français") <= 1
    assert "dossier vendor" in r["sections"]["working"] and "tu peux lancer la migration" in r["sections"]["working"]
    assert "dossier vendor" not in r["sections"].get("rules", "") + r["sections"].get("preferences", "")
    r2 = context.get_context("on lance la migration ?", include_profile=False)  # no session: no working state
    assert "working" not in r2["sections"] and "dossier vendor" not in "\n".join(r2["sections"].values())


def test_a_message_the_conversation_answered_is_not_presented_as_still_to_do():
    """28/11 (Portal): turn 1's request, already answered, was shown at turn 2 as « Consignes … à respecter »."""
    t = f"w-{uuid.uuid4().hex[:8]}"
    say("claude_code", t, "owner", "Trouve les cinq meilleurs hôtels de Lisbonne", NOW - timedelta(minutes=6))
    say("claude_code", t, "agent", "Voici les cinq hôtels.", NOW - timedelta(minutes=5))
    say("claude_code", t, "owner", "Et compare leurs prix pour décembre", NOW - timedelta(minutes=1))
    st = working.state("claude_code", t)
    by_text = {p["text"]: p for p in st["pending"]}
    assert by_text["Trouve les cinq meilleurs hôtels de Lisbonne"]["answered"]
    text = st["text"]
    waiting, _, handled = text.partition("déjà traités dans ce fil")
    assert "Et compare leurs prix" in text and "Trouve les cinq" in handled and "Trouve les cinq" not in waiting
    assert "à respecter" not in text
