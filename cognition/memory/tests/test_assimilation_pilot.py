"""Personal assimilation (03/12/2026, mission « Assimilation personnelle et compréhension cognitive »): the history of a
human conversation goes through the same extraction as live (who spoke, contact-only exchanges kept, whole exchanges
packed), and the owner is understood through the same entity mechanism as anyone, deeper as his evidence grows."""
import json
import uuid
from datetime import timedelta

from test_contact_extraction import NOW, Model as ContactModel, contact, say, isolated  # noqa: F401 — fixture
from test_understanding import Model, point
from walter_memory import extract2, privacy, understanding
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
    # replies="full": the reply is read here whatever his next message (the adaptive reading, 04/12, sets it aside
    # when nothing points back to it — tested in test_extract2)
    r = extract2.backfill(ids, tag=f"pytest-gpt-{uuid.uuid4().hex[:6]}", chat=chat_model, workers=1, window=0, replies="full")
    assert r["segments"] == 1 and seen
    with connection() as conn:
        rows = conn.execute("""select epistemic, stage, attributes from core.derived_items where derived_by = 'l3.extract'
                               and source_event_ids && %s::uuid[] and status <> 'retracted'""", (ids,)).fetchall()
    assert rows and all(x["attributes"].get("assistant") == "ChatGPT" for x in rows)
    theirs = [x for x in rows if x["epistemic"] == "agent_reported"]
    assert all("ChatGPT" in understanding.label(x["epistemic"], x["attributes"], x["stage"]) for x in theirs)
    assert any(x["epistemic"] == "stated_owner" for x in rows)
    extract2.backfill_revert(r["tag"], confirm=True)


def test_background_work_takes_only_the_slack_of_the_week():
    """03/12/2026: the history is a background load — below the week's linear pace minus a margin, below a ceiling."""
    from datetime import datetime, timezone
    from walter_memory import quota
    reset = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
    cfg = {"subscription": "openai-plus", "ceiling": 75, "margin": 10}
    at = lambda days_left: reset - timedelta(days=days_left)
    meter = lambda used, age=60: {"used_percent": used, "resets_at": reset.isoformat(), "age_s": age}
    assert not quota.background(cfg, now=at(6.9), meter=meter(1))["ok"]           # the week just began: nothing to spare
    mid = quota.background(cfg, now=at(3.5), meter=meter(30))
    assert mid["ok"] and mid["allowed_percent"] == 40.0                            # half the week, 30 % used: slack
    assert not quota.background(cfg, now=at(3.5), meter=meter(45))["ok"]           # daily use ahead of the pace
    assert not quota.background(cfg, now=at(0.2), meter=meter(76))["ok"]           # never above the ceiling
    assert not quota.background(cfg, now=at(3.5), meter=meter(5, age=4 * 3600))["ok"]   # an old reading is not trusted
    assert not quota.background(cfg, now=at(3.5), meter={})["ok"]


def test_the_history_is_read_in_the_background_slice_by_slice(monkeypatch):
    """ChatGPT's export is read by the catch-up runs, oldest first, through the same backfill; paused or out of pace,
    nothing is read and nothing is lost."""
    from walter_memory import events, organic, quota
    chat, old = f"chatgpt-{uuid.uuid4().hex[:8]}", NOW.replace(year=2001)
    mk = lambda et, text, at: {"event_type": et, "source": "chatgpt", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                               "thread_id": chat, "occurred_at": at, "content": text, "privacy_class": "cloud_allowed", "payload": {}}
    retract = lambda evs: evs and events.record_events([{"event_type": "event.retracted", "source": "walter", "source_id": f"retract:{e}",
                                                         "occurred_at": NOW, "payload": {"target_event_id": str(e)}, "privacy_class": "cloud_allowed"}
                                                        for e in evs])
    with connection() as conn:      # a former run's messages, uncovered again by its revert, would be read first
        retract([r["event_id"] for r in conn.execute("""select event_id from core.events e where source = 'chatgpt'
                   and occurred_at < '2002-01-01' and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                   and r.payload->>'target_event_id' = e.event_id::text)""")])
    ids = events.record_events([mk("message.sent", "Je cherche un cadeau pour ma mère qui adore le jardinage", old),
                                mk("message.received", "Un kit de semis de plantes aromatiques est une bonne idée.", old + timedelta(minutes=1))])["event_ids"]
    base = organic.settings()
    conf = {**base, "stages": {**base["stages"], "history": "active"},
            "history": {**base["history"], "order": "sources", "sources": ["chatgpt"], "events": 2, "workers": 1, "readers": []}}   # the one default reader
    monkeypatch.setattr(organic, "settings", lambda: conf)
    monkeypatch.setattr(quota, "background", lambda cfg=None, **k: {"ok": False, "reason": "rythme"})
    assert extract2.history_slice()["stopped"] == "pace"
    monkeypatch.setattr(quota, "background", lambda cfg=None, **k: {"ok": True, "subscription": "openai-plus"})

    def chat_model(messages, **kw):
        out = {"items": [{"type": "fait", "author": "monsieur", "domain": "personnel", "text": "La mère de Monsieur adore le jardinage.",
                          "msgs": [1], "quote": "ma mère qui adore le jardinage"}]}
        return {"content": json.dumps(out), "cost_usd": 0.0, "model": "scripted", "usage": {}}
    r = extract2.history_slice(chat=chat_model)
    try:
        assert r["source"] == "chatgpt" and r["segments"] == 1 and r["items"] == 1 and r["tag"].startswith("historique-chatgpt-")
        with connection() as conn:
            assert conn.execute("select count(*) n from extraction.covered where event_id = any(%s::uuid[])", (ids,)).fetchone()["n"] == 2
    finally:
        extract2.backfill_revert(r["tag"], confirm=True)
        retract(ids)
    conf["stages"]["history"] = "paused"
    assert extract2.history_slice()["stopped"] == "paused"


def test_an_aspect_of_a_rich_portrait_is_understood_in_depth_by_the_same_mechanism(monkeypatch):
    """03/12/2026 (« pas de taille maximale arbitraire »): an aspect the portrait names with several points becomes its own
    understanding (entity:owner/<aspect>), reading what bears on it; Context goes down to it when asked."""
    monkeypatch.setattr(understanding, "ITEMS", 12)          # all six statements are read: which ones a smaller share keeps is not this test's matter
    tag = uuid.uuid4().hex[:6]
    texts = [f"Monsieur a fait une saison à Val-d'Isère {tag}", f"Monsieur a travaillé comme analyste de données {tag}",
             f"Monsieur a quitté son poste d'analyste pour la publicité {tag}", f"Monsieur aime la moto {tag}",
             f"Monsieur fait du drift le dimanche {tag}", f"Monsieur a vécu en colocation à Lyon {tag}"]
    with connection() as c:      # other tests' statements about the owner would compete for the 4 places (test database)
        c.execute("""update core.derived_items set status = 'retracted' where status in ('derived', 'verified', 'contested')
                     and (attributes->>'subject' = 'owner' or epistemic = 'stated_owner')""")
        c.execute("delete from processing.queue where processor = 'memory.understanding' and key like 'entity:owner/%%'")
        for i, text in enumerate(texts * 2):
            c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, epistemic, stage, privacy_class,
                                                         attributes, source_event_ids, valid_from)
                         values ('fact', %s, 'derived', 'l3.extract', 'g1', 'stated_owner', 'stated', 'cloud_allowed', %s, %s::uuid[], %s)""",
                      (f"{text} ({i})", json.dumps({"act": "fact", "subject": "owner"}), [str(uuid.uuid4())], NOW - timedelta(days=90 * (i % 6))))

    def k(t, words):
        return next(x.split()[0] for x in t.splitlines() if words in x and tag in x)

    def portrait(t):
        return {"points": [point("Il a été analyste de données.", [k(t, "analyste de données")]) | {"aspect": "Parcours"},
                           point("Il est passé de la data à la publicité.", [k(t, "publicité")]) | {"aspect": "Parcours"},
                           point("Il aime la moto.", [k(t, "moto")]) | {"aspect": "Loisirs"}]}
    assert understanding.understand("entity:owner", chat=Model(portrait), force=True)["status"] == "stored"
    with connection() as c:
        queued = {r["key"] for r in c.execute("select key from processing.queue where processor = 'memory.understanding' and key like 'entity:owner/%%'")}
    assert "entity:owner/parcours" in queued and "entity:owner/loisirs" not in queued     # several points make an aspect worth it
    seen = []

    def deep(t):
        seen.append(t)
        return {"points": [point("Analyste de données, puis publicité.", [k(t, "analyste de données"), k(t, "publicité")])
                           | {"aspect": "étapes", "kind": "évolution"}]}
    r = understanding.understand("entity:owner/parcours", chat=Model(deep), force=True)
    assert r["status"] == "stored"
    assert "moto" not in seen[0]                                                   # what bears on the aspect, not the rest
    with connection() as c:
        f = understanding.current(c, "entity:owner/parcours")
        assert f["title"] == "Monsieur — parcours" and f["points"][0]["kind"] == "évolution"
        text, _ = understanding._owner_view(c, "raconte mon parcours, de la data à la publicité", 900)
    assert "Parcours, en profondeur" in text and "puis publicité" in text


def test_the_interview_guide_is_read_from_the_understandings_and_served_as_a_view():
    """03/12/2026 (« entretien biographique adaptatif … appuyé sur les lacunes, contradictions et hypothèses ; ne redemande
    pas ce qui est connu »): no new store — the guide reads the open questions and the tensions of his understandings."""
    tag = uuid.uuid4().hex[:6]
    with connection() as c:
        c.execute("insert into core.derived_items (kind, content, status, derived_by, generation, epistemic, stage, privacy_class, attributes, source_event_ids) "
                  "values ('fact', %s, 'derived', 'l3.extract', 'g1', 'stated_owner', 'stated', 'cloud_allowed', %s, %s::uuid[])",
                  (f"Monsieur a vécu à Lyon {tag}", json.dumps({"act": "fact", "subject": "owner"}), [str(uuid.uuid4())]))

    def portrait(t):
        key = next(x.split()[0] for x in t.splitlines() if tag in x)
        return {"points": [point(f"Il a vécu à Lyon {tag}.", [key]) | {"aspect": "parcours", "kind": "tension"}],
                "open_questions": [{"text": f"Pourquoi a-t-il quitté Lyon {tag} ?", "refs": [key]}]}
    assert understanding.understand("entity:owner", chat=Model(portrait), force=True)["status"] == "stored"
    guide = understanding.interview()
    assert any(tag in q["question"] and q["life"] for q in guide["questions"])
    assert any(tag in x["text"] for x in guide["check"])
    assert any(k["about"] == "portrait" for k in guide["known"])
    from walter_memory import projection
    view = projection.read({"key": "questions", "max_tokens": 4000})
    assert f"Pourquoi a-t-il quitté Lyon {tag}" in view["content"] and "ne jamais redemander" in view["content"]
    assert "notes vocales" in view["content"] and projection.read({"key": "entretien"})["key"] == "questions"   # old name kept
    with connection() as c:                       # Context tells what it does not know yet, and who said what
        text, _ = understanding._owner_view(c, "qu'est-ce que tu ne sais pas de mon passé à Lyon", 1500)
    assert "Ce que Walter ne sait pas encore" in text and f"quitté Lyon {tag}" in text and "dit par lui" in text


def test_a_stricter_reader_of_the_history_never_gets_local_only_which_waits_for_sol(monkeypatch):
    """04/12/2026 (« les données local_only ne doivent pas être transmises à Claude ou Gemini »): the Gemini reader reads
    the shareable messages on its own subscription's slack; a local_only message is left uncovered for Sol, and every
    call made while Gemini reads sees the stricter ceiling, whatever « oui tout » allows."""
    from walter_memory import events, organic, quota
    chat, old = f"chatgpt-{uuid.uuid4().hex[:8]}", NOW.replace(year=2000)
    mk = lambda et, text, at, cls: {"event_type": et, "source": "chatgpt", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                    "thread_id": chat, "occurred_at": at, "content": text, "privacy_class": cls, "payload": {}}
    retract = lambda evs: evs and events.record_events([{"event_type": "event.retracted", "source": "walter", "source_id": f"retract:{e}",
                                                         "occurred_at": NOW, "payload": {"target_event_id": str(e)}, "privacy_class": "cloud_allowed"}
                                                        for e in evs])
    with connection() as conn:
        retract([r["event_id"] for r in conn.execute("""select event_id from core.events e where source = 'chatgpt'
                   and occurred_at < '2002-01-01' and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                   and r.payload->>'target_event_id' = e.event_id::text)""")])
    ids = events.record_events([mk("message.sent", "Je cherche un vélo de route pour mes sorties du dimanche", old, "cloud_allowed"),
                                mk("message.sent", "Mon numéro de dossier médical est le 4471", old + timedelta(minutes=1), "local_only")])["event_ids"]
    base = organic.settings()
    conf = {**base, "privacy": {**base["privacy"], "cloud_context": "local_only"}, "stages": {**base["stages"], "history": "active"},
            "history": {**base["history"], "order": "sources", "sources": ["chatgpt"], "events": 5, "workers": 1,
                        "readers": [{"name": "neon", "subscription": "google-ai-pro", "model": "gemini-test", "ceiling": "redacted_cloud"},
                                    {"name": "sol", "subscription": "openai-plus"}]}}
    monkeypatch.setattr(organic, "settings", lambda: conf)
    monkeypatch.setattr(quota, "background", lambda cfg=None, **k: {"ok": (cfg or {}).get("subscription") == "google-ai-pro",
                                                                     "subscription": (cfg or {}).get("subscription"), "reason": "rythme"})
    seen = []

    def gemini(messages, *, model, **kw):
        seen.append((model, privacy.cloud_ceiling(), messages[0]["content"]))
        return {"content": json.dumps({"items": [{"type": "fait", "author": "monsieur", "domain": "personnel",
                                                  "text": "Monsieur cherche un vélo de route pour ses sorties du dimanche.",
                                                  "msgs": [1], "quote": "un vélo de route pour mes sorties du dimanche"}]}),
                "cost_usd": 0.0, "model": model, "usage": {}}
    monkeypatch.setattr(extract2.llm, "chat", gemini)
    r = extract2.history_slice()
    try:
        assert r["reader"] == "neon" and r["items"] == 1 and r["tag"].endswith("-neon")
        assert seen and all(m == "gemini-test" and c == "redacted_cloud" and "4471" not in t for m, c, t in seen)
        assert privacy.cloud_ceiling() == "local_only"                       # the setting is back once Gemini has read
        with connection() as conn:
            covered = {str(x["event_id"]) for x in conn.execute(
                "select event_id from extraction.covered where event_id = any(%s::uuid[])", (ids,))}
        assert covered == {str(ids[0])}                                       # the local_only message waits for Sol
        again = extract2.history_slice()                                      # Gemini again (Sol is out of pace): never it either
        assert again.get("reader", "neon") == "neon" and not again.get("runs")
        with connection() as conn:
            assert not conn.execute("select 1 from extraction.covered where event_id = %s", (ids[1],)).fetchone()
    finally:
        extract2.backfill_revert(r["tag"], confirm=True)
        retract(ids)
