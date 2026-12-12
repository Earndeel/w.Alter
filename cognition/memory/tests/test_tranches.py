"""His history period after period (04/12/2026, mission « Construction de ma base cognitive personnelle par tranches »):
his e-mails read by the same extraction as a contact conversation, slices sized by the data from his origins on, every
reader taking the earliest slice it may read across all sources, and a slice's understanding written into the facets of
the ONE cumulative understanding of him."""
import json
import uuid
from datetime import date, datetime, timedelta, timezone

from test_contact_extraction import NOW, Model as ContactModel, isolated  # noqa: F401 — fixture
from walter_memory import events, extract2, investigate, tranches
from walter_memory.db import connection


def _retract_window(a: str, b: str, sources: tuple) -> None:
    with connection() as conn:
        old = [r["event_id"] for r in conn.execute("""select event_id from core.events e where source = any(%s) and occurred_at >= %s
                    and occurred_at < %s and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                    and r.payload->>'target_event_id' = e.event_id::text)""", (list(sources), a, b))]
    if old:
        events.record_events([{"event_type": "event.retracted", "source": "walter", "source_id": f"retract:{e}", "occurred_at": NOW,
                               "payload": {"target_event_id": str(e)}, "privacy_class": "cloud_allowed"} for e in old])


def mail(thread, et, text, at, *, frm="Monsieur <m@x.fr>", subject="Inscription en licence", labels=("IMPORTANT",)):
    return {"event_type": et, "source": "gmail", "source_account": "pytest", "source_id": uuid.uuid4().hex, "thread_id": thread,
            "occurred_at": at, "content": text, "privacy_class": "cloud_allowed",
            "payload": {"from": frm, "subject": subject, "labels": list(labels)}}


def test_his_emails_are_read_like_a_contact_conversation_sender_named_quotes_cut_promotions_aside():
    th, at = f"gm-{uuid.uuid4().hex[:8]}", NOW - timedelta(days=4000)
    ids = events.record_events([
        mail(th, "email.received", "Votre dossier est accepté pour la rentrée de septembre.\n\nLe 2 mai, Monsieur <m@x.fr> a écrit :\n> ma candidature",
             at, frm='"Université de Lyon" <scol@univ.fr>'),
        mail(th, "email.sent", "Merci, je confirme mon inscription en licence d'économie.", at + timedelta(hours=3)),
        mail(th, "email.received", "-50 % sur tout le site !", at + timedelta(hours=4), frm="Shop <promo@shop.fr>",
             labels=("CATEGORY_PROMOTIONS",)),
    ])["event_ids"]

    def answer(lines, known):
        assert any("[Université de Lyon ·" in l and "[e-mail · objet : Inscription en licence]" in l for l in lines)
        assert not any("ma candidature" in l for l in lines)                 # the quoted earlier mail is not read again here
        assert not any("-50 %" in l for l in lines)                          # a promotion is not his life
        i = next(n for n, l in enumerate(lines, 1) if "je confirme" in l)
        return {"items": [{"type": "fait", "author": "monsieur", "who": "monsieur", "domain": "formation",
                           "text": "Monsieur confirme son inscription en licence d'économie.", "msgs": [i],
                           "quote": "je confirme mon inscription en licence d'économie"}]}
    m = ContactModel(answer)
    r = extract2.backfill(ids, tag=f"pytest-mail-{uuid.uuid4().hex[:6]}", chat=m, workers=1, window=0)
    assert m.calls and "Ici ce sont des e-mails" in m.calls[0]
    assert r["items"] == 1 and r["filtered"] == 1
    with connection() as conn:
        got = conn.execute("""select attributes from core.derived_items where derived_by = 'l3.extract' and source_event_ids && %s::uuid[]""",
                           ([ids[1]],)).fetchone()
        covered = conn.execute("select count(*) n from extraction.covered where event_id = any(%s::uuid[])", (ids,)).fetchone()["n"]
    assert got["attributes"]["channel"] == "contact" and covered == 3
    assert extract2.backfill_revert(r["tag"], confirm=True)["items"] == 1


def test_slices_follow_the_density_of_his_history_from_his_origins(monkeypatch):
    months = {date(1969, 5, 1): 1, date(2013, 6, 1): 40, date(2014, 3, 1): 200, date(2015, 2, 1): 300, date(2016, 9, 1): 350,
              date(2017, 1, 1): 700, date(2017, 4, 1): 700, date(2017, 8, 1): 700, date(2017, 11, 1): 700,
              date(2018, 5, 1): 100, date(2023, 1, 1): 50}
    monkeypatch.setattr(tranches, "density", lambda conn: months)
    with connection() as conn:
        sl = tranches.compute(conn, target=600)
    assert sl[0]["since"] == "1900-01-01"                                   # his origins open the first slice
    assert sl[0]["until"] == "2016-01-01" and sl[0]["messages"] == 541      # a stray 1969 date joins the thin years after it
    dense = [s for s in sl if s["since"].startswith("2017")]
    assert len(dense) >= 4                                                  # a dense year is cut into quarters
    assert sl[-1]["until"] is None and sum(s["messages"] for s in sl) == sum(months.values())
    assert tranches.label({"since": "1900-01-01", "until": "2015-01-01"}) == "Des origines à 2014"
    assert tranches.label({"since": "2024-01-01", "until": "2024-04-01"}) == "01/2024 → 03/2024"


def test_every_reader_takes_the_earliest_slice_it_may_read_across_sources(monkeypatch):
    from walter_memory import organic, quota
    _retract_window("1990-01-01", "1991-01-01", ("gmail", "chatgpt"))
    th = f"gm-{uuid.uuid4().hex[:8]}"
    jan = datetime(1990, 1, 10, tzinfo=timezone.utc)
    gm = events.record_events([mail(th, "email.sent", "Je commence mon stage chez Renault lundi.", jan)])["event_ids"]
    gpt = events.record_events([{"event_type": "message.sent", "source": "chatgpt", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                 "thread_id": f"chatgpt-{uuid.uuid4().hex[:6]}", "occurred_at": jan.replace(month=3),
                                 "content": "Comment préparer un entretien d'embauche ?", "privacy_class": "cloud_allowed", "payload": {}}])["event_ids"]
    plan = {"slices": [{"id": "T01", "since": "1990-01-01", "until": "1990-02-01"}, {"id": "T02", "since": "1990-02-01", "until": "1991-01-01"}]}
    monkeypatch.setattr(tranches, "state", lambda conn: plan)
    base = organic.settings()
    conf = {**base, "stages": {**base["stages"], "history": "active"},
            "history": {**base["history"], "order": "tranches", "events": 5, "workers": 1, "readers": [{"name": "sol", "subscription": "openai-plus"}]}}
    monkeypatch.setattr(organic, "settings", lambda: conf)
    monkeypatch.setattr(quota, "background", lambda cfg=None, **k: {"ok": True, "subscription": "openai-plus"})
    m = ContactModel(lambda lines, known: {"items": []})
    first = extract2.history_slice(chat=m)
    assert first["source"] == "tranche T01" and first["tag"].startswith("tranche-T01-") and first["seed_events"] == 1
    second = extract2.history_slice(chat=lambda messages, **kw: {"content": json.dumps({"items": []}), "cost_usd": 0.0, "model": "x", "usage": {}})
    assert second["source"] == "tranche T02"
    with connection() as conn:
        n = conn.execute("select count(*) n from extraction.covered where event_id = any(%s::uuid[])", (gm + gpt,)).fetchone()["n"]
        cov = tranches.coverage(conn, plan["slices"][0])
    assert n == 2 and cov["by_source"]["gmail"]["read"] >= 1 and cov["shareable_left"] == 0
    for t in (first["tag"], second["tag"]):
        extract2.backfill_revert(t, confirm=True)


def test_a_slice_understanding_goes_into_the_facets_of_the_one_understanding_of_him():
    """The Builder numbers every facet's points globally; its answer is split back: a revised point stays in its facet
    under its own number, a new point goes to the dimension it names, a proof borrowed from another facet's point becomes
    that point's own proofs, a link to an earlier point names it, questions follow their dimension and period."""
    d1, d2, e1 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    b = {"map": [("entity:owner/parcours", 1, {"text": "A étudié à Lyon", "items": [d1], "events": []}),
                 ("entity:owner/parcours", 2, {"text": "Stage en 2016", "items": [d2], "events": []}),
                 ("entity:owner/relations", 1, {"text": "Proche de sa sœur", "items": [], "events": [e1]})],
         "facets": {"entity:owner/parcours": {}, "entity:owner/relations": {}}}
    answer = {"points": [
        {"from": "P2", "aspect": "parcours", "text": "Stage chez Renault en 2016", "kind": "fait", "period": "2016", "refs": ["P2", "derived:x"]},
        {"aspect": "Formation", "text": "Licence d'économie 2014-2017", "kind": "fait", "period": "09/2014 → 06/2017",
         "refs": ["P1", "P3"], "connects": [{"to": "point:1", "nature": "association", "why": "w", "basis": "partielle", "refs": ["P3"]},
                                            {"to": "P3", "nature": "association", "why": "w", "basis": "fragile", "refs": ["derived:y"]}]}],
        "given_up": [{"id": "P3", "why": "démenti", "refs": ["event:z"]}],
        "open_questions": [{"text": "Pourquoi l'économie ?", "aspect": "formation", "period": "2014"}, {"text": "Et après ?"}],
        "method": "m"}
    out = investigate._split(answer, b)
    par, form, rel = out["entity:owner/parcours"], out["entity:owner/formation"], out["entity:owner/relations"]
    assert par["points"][0]["from"] == "P2" and par["points"][0]["refs"] == ["P2", "derived:x"]
    assert par["points"][0]["detail"].startswith("Période : 2016")
    lic = form["points"][0]
    assert lic["from"] is None and f"derived:{d1}" in lic["refs"] and f"event:{e1}" in lic["refs"]   # borrowed proofs
    assert lic["connects"][0]["to"] == "view:entity:owner/parcours"                                  # a new point elsewhere
    assert lic["connects"][1]["to"] == "view:entity:owner/relations#P1"                              # an earlier point, named
    assert rel["given_up"] == [{"id": "P1", "why": "démenti", "refs": ["event:z"]}]
    assert form["open_questions"][0]["text"] == "Pourquoi l'économie ? (période : 2014)"
    assert any(q["text"] == "Et après ?" for f in out.values() for q in f["open_questions"])


def test_a_block_answer_is_split_back_into_its_conversations_with_local_numbers():
    """One call for many conversations (initial.py): numbers run across the block; each statement goes back to the
    conversation of its messages with numbers local to it, an entity to the conversations that name it, a truncated
    answer (no "fin") is never taken as read."""
    from walter_memory import initial
    t = datetime(2014, 5, 2, 10, tzinfo=timezone.utc)
    def m(et, text, who):
        return {"event_id": uuid.uuid4(), "event_type": et, "occurred_at": t, "content": text, "speaker": who, "source": "gmail",
                "privacy_class": "redacted_cloud"}
    block = [{"source": "gmail", "thread": "a", "chan": "contact", "msgs": [m("message.received", "Bienvenue à Lyon 2", "Université"),
                                                                           m("message.sent", "Merci je viens lundi", "Monsieur")]},
             {"source": "beeper", "thread": "b", "chan": "contact", "msgs": [m("message.sent", "On se voit chez Marie samedi", "Monsieur")]}]
    text, index = initial.render(block)
    assert "### C1" in text and "### C2" in text and "\n3 [" in text and index == [(0, 0), (0, 1), (1, 0)]
    ans = {"e": [["Marie", "personne"], ["Lyon 2", "organisation"]],
           "i": [{"t": "fait", "x": "Monsieur verra Marie samedi chez elle.", "a": "m", "w": "monsieur", "d": "relation",
                  "p": "personne", "s": "Marie", "n": ["Marie"], "m": [3], "q": "chez Marie samedi"},
                 {"t": "fait", "x": "Monsieur est inscrit à Lyon 2.", "a": "c", "m": [1, 2], "q": "Bienvenue à Lyon 2"},
                 {"t": "fait", "x": "sans source", "m": [9], "q": "x y z"}], "fin": True}
    per, lost = initial.split(ans, block, index)
    assert per[1]["items"][0]["msgs"] == [1] and per[0]["items"][0]["msgs"] == [1, 2] and per[0]["items"][0]["author"] == "contact"
    assert [e["name"] for e in per[1]["entities"]] == ["Marie"] and [e["name"] for e in per[0]["entities"]] == ["Lyon 2"]
    assert len(lost) == 1
    assert initial._parse(json.dumps(ans)) and initial._parse(json.dumps({**ans, "fin": None})) is None
    assert initial._parse('{"i": [{"t": "fait"') is None


def test_local_only_messages_are_packed_apart_so_the_rest_stays_readable_by_every_reader():
    from datetime import datetime, timezone
    from walter_memory import initial
    t = datetime(2020, 1, 1, tzinfo=timezone.utc)
    msgs = [{"event_id": str(i), "occurred_at": t, "content": "x" * 50, "privacy_class": c}
            for i, c in enumerate(["redacted_cloud", "local_only", "redacted_cloud", "cloud_allowed"])]
    out = initial.blocks([{"source": "beeper", "thread": "a", "chan": "contact", "msgs": msgs}], 10_000)
    classes = [{m["privacy_class"] for c in b for m in c["msgs"]} for b in out]
    assert len(out) == 2 and classes[1] == {"local_only"} and "local_only" not in classes[0]
    assert sum(len(c["msgs"]) for b in out for c in b) == 4


def test_a_reader_with_its_own_block_size_gets_the_queued_block_cut_to_it_and_its_own_prompt_hash():
    from datetime import datetime, timedelta, timezone
    from walter_memory import initial
    t = datetime(2025, 1, 1, tzinfo=timezone.utc)
    convs = [{"source": "beeper", "thread": f"t{k}", "chan": "contact",
              "msgs": [{"event_id": f"{k}-{i}", "occurred_at": t + timedelta(minutes=k * 100 + i), "content": "y" * 200,
                        "privacy_class": "redacted_cloud"} for i in range(40)]} for k in range(5)]
    big = initial.blocks(convs, 110_000)
    assert len(big) == 1
    small = initial._fit(big[0], 10_000)
    assert len(small) > 1 and sum(len(c["msgs"]) for b in small for c in b) == 200
    assert initial._hash("contact", {"name": "neon", "block_chars": 25000}) == "init-contact-neon25k"
    assert initial._hash("contact", {"name": "sol"}) == "init-contact"


def test_the_old_kardex_messages_beeper_also_holds_are_set_aside_as_duplicates_and_the_unique_ones_stay_to_read():
    from walter_memory import initial
    t = uuid.uuid4().hex[:8]
    at = NOW - timedelta(days=400)

    def ev(source, text, n):
        return events.record_events([{"event_type": "message.received", "source": source, "source_account": "pytest",
                                      "source_id": f"{source}-{t}-{n}", "thread_id": f"{source}:{t}", "occurred_at": at,
                                      "content": text, "privacy_class": "cloud_allowed",
                                      "payload": {"chat": {"type": "single"}}}])["event_ids"][0]
    ev("beeper", f"On se voit jeudi {t}", 1)
    twin = ev("kardex_legacy", f"On se voit jeudi {t}", 2)
    unique = ev("kardex_legacy", f"Mon frère arrive le 3 mai {t}", 3)
    r = initial.cover_legacy_twins()
    assert r["twins"] >= 1
    with connection() as conn:
        covered = {str(x["event_id"]) for x in conn.execute(
            "select event_id from extraction.covered where event_id = any(%s::uuid[])", ([str(twin), str(unique)],))}
    assert str(twin) in covered and str(unique) not in covered
