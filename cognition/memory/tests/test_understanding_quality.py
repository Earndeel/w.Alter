"""Cognitive quality of an understanding (03/12/2026, mission « Qualité cognitive de Memory »): a proposal is attributed to
whoever made it; statements drawn from the same messages are one piece of evidence; what is read spreads over the whole past
instead of the latest weeks; depth follows the evidence; the model may ask once for what it finds missing; a point keeps its
detail and duration apart from the line that is injected. Throwaway database, scripted models."""
import json
import uuid
from datetime import timedelta

from test_understanding import NOW, Model, item, point, thing
from walter_memory import understanding
from walter_memory.db import connection


def dated(ents, text, days, *, ev=None, epistemic="stated_owner", act=None, stage="stated"):
    with connection() as c:
        return c.execute("""insert into core.derived_items (kind, content, status, derived_by, subject_entity_ids, generation,
                              epistemic, stage, privacy_class, attributes, source_event_ids, valid_from, created_at)
                            values ('fact', %s, 'derived', 'l3.extract', %s::uuid[], 'g1', %s, %s, 'cloud_allowed', %s, %s::uuid[], %s, %s)
                            returning item_id::text id""",
                         (text, ents, epistemic, stage, json.dumps({"act": act}), ev or [str(uuid.uuid4())],
                          NOW - timedelta(days=days), NOW - timedelta(days=days))).fetchone()["id"]


def test_a_proposal_is_attributed_to_whoever_made_it():
    assert understanding.label("stated_owner", {"act": "proposal"}, "proposed") == "proposé par Monsieur"
    assert understanding.label("stated_third_party", {"act": "proposal"}, "proposed").startswith("proposé par un tiers")
    assert understanding.label("agent_reported", {"act": "proposal"}, "proposed") == "proposé par Walter, non validé"
    assert understanding.label("agent_reported", {}, "proposed") == "proposé par Walter, non validé"


def test_statements_of_the_same_messages_are_one_piece_of_evidence():
    e = thing()
    src = [str(uuid.uuid4())]
    a = dated([e], "Il veut un avoir.", 3, ev=src)
    b = dated([e], "Il demande un avoir au fournisseur.", 3, ev=src)
    c = dated([e], "Autre chose, ailleurs.", 2)
    with connection() as conn:
        rows = understanding._rows(conn, "subject_entity_ids @> %(ents)s::uuid[]", {"ents": [e]}, 60, ["cloud_allowed"])
    assert len(rows) == 2
    head = next(r for r in rows if r["id"] in (a, b))
    assert head["same"] == 1 and set(head["more"]) | {head["id"]} == {a, b} and any(r["id"] == c for r in rows)
    refs, text = understanding._render(understanding.USES["entity"], "X", rows, None, [])
    assert "même source ×2" in text


def test_beyond_the_limit_the_past_is_read_month_by_month_not_only_the_latest_weeks():
    e = thing()
    for d in range(40):                       # a busy last month…
        dated([e], f"Récent {d}", d % 25)
    for m in range(1, 13):                    # …and a quiet year before it
        dated([e], f"Ancien {m}", 30 * m + 10)
    with connection() as conn:
        rows = understanding._rows(conn, "subject_entity_ids @> %(ents)s::uuid[]", {"ents": [e]}, 20, ["cloud_allowed"])
    old = [r for r in rows if r["text"].startswith("Ancien")]
    assert len(rows) == 20 and len(old) >= 10                 # most of the year is there, not 20 of the last weeks
    assert any(r["text"].startswith("Récent") for r in rows)


def test_one_busy_subject_does_not_hide_the_others():
    owner_a, owner_b = thing(), thing()
    for i in range(30):
        dated([owner_a], f"Projet {i}", 1)
    for i in range(3):
        dated([owner_b], f"Vie {i}", 1)
    heads = [{"id": str(i), "at": NOW, "dec": False, "dom": "project", "ent": owner_a} for i in range(30)] + \
            [{"id": f"v{i}", "at": NOW, "dec": False, "dom": "personal", "ent": owner_b} for i in range(3)]
    got = understanding._spread(heads, 8, True)
    assert sum(1 for x in got if x["dom"] == "personal") == 3


def test_depth_follows_the_evidence_and_details_stay_apart_from_the_injected_line():
    e = thing()
    for i in range(6):
        item([e], f"Constat {i}")
    key = f"entity:{e}"
    m = Model({"points": [point("Il tient à sa règle.", ["K1", "K2"]) | {"detail": "Dit trois fois, depuis mai.", "duration": "durable",
                                                                          "kind": "régularité"}]})
    r = understanding.understand(key, chat=m)
    assert r["status"] == "stored"
    with connection() as c:
        u = understanding.current(c, key)
        over = c.execute("select content from views.version where view_key = %s and depth = 'overview' order by version desc limit 1",
                         (key,)).fetchone()["content"]
        det = c.execute("select content from views.version where view_key = %s and depth = 'details' order by version desc limit 1",
                        (key,)).fetchone()["content"]
    p = u["points"][0]
    assert p["detail"] == "Dit trois fois, depuis mai." and p["duration"] == "durable" and p["kind"] == "régularité"
    assert "Dit trois fois" not in over and "durable" in over and "Dit trois fois" in det
    assert understanding._room([{"ref": "derived", "kind": "fact", "w": 1}] * 60) > understanding._room([{"ref": "derived", "kind": "fact", "w": 1}] * 6)


def test_the_model_may_ask_once_for_what_it_finds_missing():
    tag = uuid.uuid4().hex[:6]
    for i in range(6):
        item([], f"Il préfère le thé {tag} {i}", kind="preference")
    dated([], f"Voyage au Japon{tag} avec sa sœur", 900)          # not a preference: not read at first
    calls = []

    def answer(t):
        calls.append(t)
        if len(calls) == 1:
            return {"points": [point("Vu.", ["K1"])], "more": [{"about": f"Japon{tag} voyage", "from": "2020-01", "to": "2025-06"}]}
        k = next(x.split()[0] for x in t.splitlines() if f"Japon{tag}" in x)
        return {"points": [point("Il a voyagé au Japon.", [k]), point("Vu.", ["K1"])], "more": [{"about": "encore"}]}
    r = understanding.understand("preference:owner", chat=Model(answer), force=True)
    assert f"Japon{tag}" not in calls[0]
    assert r["status"] == "stored" and len(calls) == 2 and r["asked_more"] >= 1      # once, never a third call
    with connection() as c:
        assert any("Japon" in p["text"] for p in understanding.current(c, "preference:owner")["points"])


def test_a_message_delivered_twice_is_read_and_counted_once():
    with connection() as c:
        p = c.execute("insert into core.entities (entity_type, canonical_name, status) values ('person', %s, 'active') returning entity_id::text id",
                      (f"Personne {uuid.uuid4().hex[:6]}",)).fetchone()["id"]
    from walter_memory import style
    th = f"!dup{uuid.uuid4().hex[:8]}:pytest"
    orig = style.threads
    style.threads = lambda conn, eid, n=1: [{"source": "beeper", "thread_id": th}] if eid == p else orig(conn, eid, n)
    try:
        from walter_memory import events
        evs = []
        for i in range(5):
            at = NOW - timedelta(days=i)
            for copy in ("a", "b"):                   # the same message, re-delivered with another source id
                evs.append({"event_type": "message.received", "source": "beeper", "source_id": f"{th}|{i}|{copy}", "occurred_at": at,
                            "thread_id": th, "content": f"Bonjour {i}", "actor": {"external_id": "contact-x"}, "privacy_class": "cloud_allowed"})
        events.record_events(evs)
        with connection() as c:
            msgs = understanding._messages(c, p, ["cloud_allowed"])
        assert len(msgs) == 5
    finally:
        style.threads = orig
