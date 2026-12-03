"""Personal assimilation (03/12/2026, mission « Assimilation personnelle et compréhension cognitive »): the history of a
human conversation goes through the same extraction as live (who spoke, contact-only exchanges kept, whole exchanges
packed), and the owner is understood through the same entity mechanism as anyone, deeper as his evidence grows."""
import json
import uuid
from datetime import timedelta

from test_contact_extraction import NOW, Model as ContactModel, contact, say, isolated  # noqa: F401 — fixture
from test_understanding import Model, point
from walter_memory import extract2, understanding
from walter_memory.db import connection


def test_the_history_of_a_contact_conversation_is_read_like_live_and_reverts():
    c = contact()
    chat = f"!hist{uuid.uuid4().hex[:8]}:pytest"
    old = NOW - timedelta(days=500)
    a = say(c, chat, "contact", "Je pars vivre à Lisbonne en mars", at=old)
    b = say(c, chat, "contact", "Et toi tu fais quoi cet été ?", at=old + timedelta(minutes=2))
    d = say(c, chat, "owner", "Je reste à Bangkok, je travaille dans la data", at=old + timedelta(days=3))

    def answer(lines, known):
        out = []
        for i, l in enumerate(lines, 1):
            if "Lisbonne" in l:
                assert f"[{c['name']} ·" in l                                     # who spoke, as live
                out.append({"type": "fait", "author": "contact", "who": "contact", "domain": "relation",
                            "text": "Le contact part vivre à Lisbonne en mars.", "msgs": [i], "quote": "Je pars vivre à Lisbonne en mars"})
        return {"items": out}
    m = ContactModel(answer)
    r = extract2.backfill([a, b, d], tag=f"pytest-hist-{uuid.uuid4().hex[:6]}", chat=m, workers=1, window=0)
    assert r["segments"] == 1 and r["items"] == 1 and r["filtered"] == 0   # one segment for the three, nothing filtered
    with connection() as conn:
        got = conn.execute("""select attributes from core.derived_items where derived_by = 'l3.extract'
                              and source_event_ids && %s::uuid[]""", ([a],)).fetchone()
    assert got["attributes"]["channel"] == "contact" and got["attributes"]["backfill"] == r["tag"]
    assert extract2.backfill_revert(r["tag"], confirm=True)["items"] == 1


def test_the_owner_is_understood_like_any_entity_from_what_is_said_about_him():
    tag = uuid.uuid4().hex[:6]
    with connection() as c:
        for i, (act, text) in enumerate([("fact", f"Monsieur a vécu à Val-d'Isère {tag}"), ("state", f"Monsieur vit à Bangkok {tag}"),
                                         ("fact", f"Monsieur a travaillé dans la data {tag}")] * 2):
            c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, epistemic, stage, privacy_class,
                                                         attributes, source_event_ids, valid_from)
                         values ('fact', %s, 'derived', 'l3.extract', 'g1', 'stated_owner', 'stated', 'cloud_allowed', %s, %s::uuid[], %s)""",
                      (f"{text} ({i})", json.dumps({"act": act, "subject": "owner"}), [str(uuid.uuid4())], NOW - timedelta(days=400 * (i % 3))))
    seen = []

    def answer(t):
        seen.append(t)
        k = next(x.split()[0] for x in t.splitlines() if f"Val-d'Isère {tag}" in x)
        return {"points": [point("Il a vécu à Val-d'Isère.", [k]) | {"aspect": "Parcours", "duration": "ponctuel"}]}
    r = understanding.understand("entity:owner", chat=Model(answer), force=True)
    assert r["status"] == "stored" and f"Bangkok {tag}" in seen[0]                # what is said of him, whatever the act
    with connection() as c:
        u = understanding.current(c, "entity:owner")
        kind = c.execute("select kind from views.view where view_key = 'entity:owner'").fetchone()["kind"]
    assert u["points"][0]["aspect"] == "parcours" and kind == "person"
    with connection() as c:                                                    # served when he speaks of himself
        text, shown = understanding._owner_view(c, "mon parcours", 800)
    assert "Qui il est" in text and "parcours : Il a vécu à Val-d'Isère." in text and shown


def test_depth_follows_how_much_is_said_never_who_it_is():
    with connection() as c:
        small = understanding._depth(c, "false", {})
    assert small == understanding.ITEMS and understanding.DEEP * understanding.ITEMS >= 4 * understanding.ITEMS


def test_an_external_assistant_is_read_like_an_agent_conversation_and_named():
    """ChatGPT (export, 03/12/2026): the same agent reading, by backfill; the assistant is named, never W.Alter; what it
    says is its own word."""
    from walter_memory import events
    chat, old = f"chatgpt-{uuid.uuid4().hex[:8]}", NOW - timedelta(days=200)
    mk = lambda et, text, at: {"event_type": et, "source": "chatgpt", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                               "thread_id": chat, "occurred_at": at, "content": text, "privacy_class": "cloud_allowed", "payload": {}}
    ids = events.record_events([mk("message.sent", "Je me remets au surf, quelle planche pour débuter à Bali ?", old),
                                mk("message.received", "Une mousse de 8 pieds est idéale pour débuter.", old + timedelta(minutes=1))])["event_ids"]
    seen = []

    def chat_model(messages, **kw):
        p = messages[0]["content"]
        seen.append(p)
        lines = [l for l in p.split("Messages à analyser (numérotés, seuls citables) :", 1)[1].splitlines() if l[:2] in ("1.", "2.")]
        assert lines[1].startswith("2. [ChatGPT ·") and "assistant externe" in p and "W.Alter" not in p.split("Contexte")[0]
        out = {"items": [{"type": "fait", "author": "monsieur", "domain": "personnel", "text": "Monsieur se remet au surf, à Bali.",
                          "msgs": [1], "quote": "Je me remets au surf"},
                         {"type": "proposition", "author": "assistant", "domain": "personnel",
                          "text": "Une mousse de 8 pieds est conseillée pour débuter.", "msgs": [2], "quote": "Une mousse de 8 pieds"}]}
        return {"content": json.dumps(out), "cost_usd": 0.0, "model": "scripted", "usage": {}}
    r = extract2.backfill(ids, tag=f"pytest-gpt-{uuid.uuid4().hex[:6]}", chat=chat_model, workers=1, window=0)
    assert r["segments"] == 1 and seen
    with connection() as conn:
        rows = conn.execute("""select epistemic, stage, attributes from core.derived_items where derived_by = 'l3.extract'
                               and source_event_ids && %s::uuid[] and status <> 'retracted'""", (ids,)).fetchall()
    assert rows and all(x["attributes"].get("assistant") == "ChatGPT" for x in rows)
    theirs = [x for x in rows if x["epistemic"] == "agent_reported"]
    assert all("ChatGPT" in understanding.label(x["epistemic"], x["attributes"], x["stage"]) for x in theirs)
    assert any(x["epistemic"] == "stated_owner" for x in rows)
    extract2.backfill_revert(r["tag"], confirm=True)
