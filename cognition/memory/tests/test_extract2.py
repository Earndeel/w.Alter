"""Extraction v2 end to end on the test database, with a scripted model (no network):
bus → dirty thread → segment → validated items; multi-runtime; long session; late event; duplicates; strict
provenance; supersession; local_only never sent; noise without calls; retries and dead letters; pre-V1 isolation."""
import json
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from walter_memory import bus, events, extract2, read_policy
from walter_memory.quota import gate as _real_gate  # noqa: E402 — captured before the autouse patch
from walter_memory.db import connection

NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    from walter_memory import search
    monkeypatch.setattr(search, "embed", lambda texts: (_ for _ in ()).throw(RuntimeError("no embedder in tests")))
    from walter_memory import quota
    monkeypatch.setattr(quota, "gate", lambda *a, **k: {"ok": True})        # A4 gate: open unless a test closes it
    extract2.set_v1_start(NOW - timedelta(days=1))
    yield


class Model:
    """Scripted model: `answer(lines)` gets the numbered transcript lines and returns the JSON payload."""
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, messages, **kw):
        prompt = "\n\n".join(m["content"] for m in messages[::-1])   # data, then the rules (15/12/2026)
        self.calls.append({"prompt": prompt, **kw})
        part = prompt.split("Messages à analyser (numérotés, seuls citables) :", 1)[1].split("\n\nRends un JSON", 1)[0]
        lines = [l for l in part.strip().splitlines() if re.match(r"^\d+\. \[", l)]
        known = re.findall(r"^(K\d+)\. \[[^\]]+\] (.*)$", prompt, re.M)
        return {"content": json.dumps(self.answer(lines, dict(known))), "cost_usd": 0.001, "model": "scripted",
                "usage": {"prompt_tokens": len(prompt) // 4}}


def thread():
    return f"t-{uuid.uuid4().hex[:10]}"


def say(source, thread_id, who, text, *, at=None, privacy="cloud_allowed", sid=None, **payload):
    return events.record_events([{
        "event_type": "message.sent" if who == "owner" else "message.received", "source": source,
        "source_account": "pytest", "source_id": sid or uuid.uuid4().hex, "thread_id": thread_id,
        "occurred_at": at or NOW - timedelta(hours=1), "content": text, "privacy_class": privacy,
        "payload": payload}])["event_ids"]


def feed_bus():
    c = bus.Consumer("memory.extract-pytest", ["memory.event"], batch=500)
    return c.drain_batch(extract2.on_bus_events)


def items(thread_id, status=("derived",)):
    with connection() as conn:
        return conn.execute("""select item_id::text, kind, content, status, attributes, source_event_ids, privacy_class
                               from core.derived_items where derived_by = 'l3.extract' and source_refs->>'thread' = %s
                                 and kind <> 'summary' and status = any(%s) order by created_at""",
                            (thread_id, list(status))).fetchall()


def decision(lines, known):
    out = []
    for i, l in enumerate(lines, 1):
        m = re.search(r"\[Monsieur[^\]]*\] (on garde (\w+))", l)
        if m:
            out.append({"kind": "decision", "text": f"Monsieur a décidé de garder {m.group(2)} pour le projet",
                        "subject": "project:demo", "state": "decided", "msgs": [i], "quote": m.group(1) + " pour le projet"})
    return {"summary": "Choix d'outil.", "items": out}


def test_message_to_knowledge_through_the_bus_for_every_runtime():
    model = Model(decision)
    threads = {src: thread() for src in ("hermes", "claude_code", "codex", "dsh")}
    for src, t in threads.items():
        say(src, t, "owner", f"on garde Postgres{src.replace('_', '')} pour le projet, c'est décidé")
        say(src, t, "agent", "Entendu, je note ce choix.")
    assert feed_bus() >= 8
    with connection() as conn:
        dirty = conn.execute("select source from extraction.threads where thread_id = any(%s) and status = 'dirty'",
                             (list(threads.values()),)).fetchall()
    assert {r["source"] for r in dirty} == set(threads)
    for _ in range(3):
        extract2.tick(limit=50, workers=2, chat=model)
    for src, t in threads.items():
        got = items(t)
        assert len(got) == 1 and got[0]["kind"] == "decision", (src, got)
        assert got[0]["attributes"]["state"] == "decided" and got[0]["attributes"]["epistemic"] == "owner_stated"
        assert len(got[0]["source_event_ids"]) == 1      # exactly the cited message, not the whole segment
    with connection() as conn:   # readable by the canonical read boundary (what Context uses)
        row = {"kind": "derived", "ref_id": got[0]["item_id"], "privacy_class": "cloud_allowed", "text": got[0]["content"]}
        assert read_policy.canonical_allowed(conn, row)


def test_a_long_session_gets_new_segments_and_old_ones_are_not_redone():
    model = Model(decision)
    t = thread()
    say("claude_code", t, "owner", "on garde Redis pour le projet", at=NOW - timedelta(hours=3))
    extract2.enqueue(thread=t)
    extract2.process_thread("claude_code", t, chat=model)
    assert len(model.calls) == 1 and len(items(t)) == 1
    say("claude_code", t, "owner", "on garde Kafka pour le projet aussi", at=NOW - timedelta(hours=2))
    extract2.process_thread("claude_code", t, chat=model)
    assert len(model.calls) == 2
    assert "Kafka" in model.calls[1]["prompt"].split("seuls citables")[1] and \
           "Redis" not in model.calls[1]["prompt"].split("seuls citables")[1]       # only the new messages
    assert "Redis" in model.calls[1]["prompt"].split("seuls citables")[0]            # the known item is shown (K)
    assert len(items(t)) == 2
    extract2.process_thread("claude_code", t, chat=model)
    assert len(model.calls) == 2                                                      # nothing left: no call


def test_an_active_thread_waits_unless_full_or_too_old():
    t = thread()
    say("codex", t, "owner", "on garde Nginx pour le projet", at=NOW)   # just ingested: the thread is active
    model = Model(decision)
    r = extract2.process_thread("codex", t, chat=model)
    assert r["waiting"] == 1 and not model.calls
    later = NOW + extract2.IDLE + timedelta(minutes=1)
    extract2.process_thread("codex", t, chat=model, now=later)
    assert len(model.calls) == 1


def test_a_late_older_event_is_still_processed():
    model = Model(decision)
    t = thread()
    say("hermes", t, "owner", "on garde Caddy pour le projet", at=NOW - timedelta(hours=2))
    extract2.process_thread("hermes", t, chat=model)
    say("hermes", t, "owner", "on garde Traefik pour le projet", at=NOW - timedelta(hours=5))   # arrives late, older
    extract2.process_thread("hermes", t, chat=model)
    assert {i["content"].split()[-4] for i in items(t)} == {"Caddy", "Traefik"}


def test_duplicate_events_and_restated_knowledge_create_no_duplicates():
    t = thread()
    sid = uuid.uuid4().hex
    say("codex", t, "owner", "on garde Ansible pour le projet", sid=sid)
    say("codex", t, "owner", "on garde Ansible pour le projet", sid=sid)      # same source id: one event
    with connection() as conn:
        assert conn.execute("select count(*) n from core.events where thread_id = %s", (t,)).fetchone()["n"] == 1
    extract2.process_thread("codex", t, chat=Model(decision))
    say("codex", t, "owner", "je confirme, on garde Ansible pour le projet", at=NOW - timedelta(minutes=50))

    def restate(lines, known):
        k = next(k for k, v in known.items() if "Ansible" in v)
        return {"items": [{"kind": "decision", "text": "Monsieur garde Ansible", "msgs": [1],
                           "quote": "on garde Ansible pour le projet", "same_as": k, "state": "decided"}]}
    extract2.process_thread("codex", t, chat=Model(restate))
    got = items(t)
    assert len(got) == 1 and len(got[0]["source_event_ids"]) == 2    # one item, two pieces of evidence


@pytest.mark.parametrize("bad,reason", [
    ({"msgs": [], "quote": "on garde Vault pour le projet"}, "invalid_citation"),
    ({"msgs": [7], "quote": "on garde Vault pour le projet"}, "invalid_citation"),
    ({"msgs": [1], "quote": "une phrase que personne n'a jamais écrite ici"}, "quote_not_found"),
    ({"msgs": [2], "quote": "Je propose plutôt Consul"}, "no_owner_evidence"),
])
def test_items_with_invalid_provenance_are_quarantined_not_stored(bad, reason):
    t = thread()
    say("dsh", t, "owner", "on garde Vault pour le projet", at=NOW - timedelta(hours=2))
    say("dsh", t, "agent", "Je propose plutôt Consul pour les secrets.", at=NOW - timedelta(hours=2) + timedelta(seconds=5))
    model = Model(lambda lines, known: {"items": [{"kind": "decision", "text": "Décision sur les secrets", **bad}]})
    extract2.process_thread("dsh", t, chat=model)
    assert items(t) == []
    with connection() as conn:
        seg = conn.execute("select status, rejected from extraction.segments where thread_id = %s and status = 'extracted' "
                           "or (thread_id = %s and status = 'empty')", (t, t)).fetchone()
    assert seg["rejected"][0]["reason"] == reason


def test_a_correction_supersedes_and_context_reads_only_the_current_version():
    t = thread()
    say("hermes", t, "owner", "on garde MySQL pour le projet", at=NOW - timedelta(hours=4))
    extract2.process_thread("hermes", t, chat=Model(decision))
    old = items(t)[0]
    say("hermes", t, "owner", "non finalement on passe à Postgres, MySQL est abandonné", at=NOW - timedelta(hours=3))

    def correct(lines, known):
        k = next(k for k, v in known.items() if "MySQL" in v)
        return {"items": [{"kind": "decision", "text": "Monsieur passe à Postgres au lieu de MySQL", "state": "decided",
                           "msgs": [1], "quote": "finalement on passe à Postgres", "supersedes": [k]}]}
    extract2.process_thread("hermes", t, chat=Model(correct))
    with connection() as conn:
        o = conn.execute("select status, valid_to, attributes from core.derived_items where item_id = %s",
                         (old["item_id"],)).fetchone()
        assert o["status"] == "superseded" and o["valid_to"] is not None and o["attributes"]["superseded_by"]
        rows = [{"kind": "derived", "ref_id": i["item_id"], "privacy_class": "cloud_allowed", "text": i["content"]}
                for i in items(t, ("derived", "superseded"))]
        current = read_policy.canonical_filter(conn, rows)
    assert [r["text"] for r in current] == ["Monsieur passe à Postgres au lieu de MySQL"]


def test_an_agent_cannot_supersede_the_owner_it_only_contests():
    t = thread()
    say("codex", t, "owner", "on garde Docker pour le projet", at=NOW - timedelta(hours=4))
    extract2.process_thread("codex", t, chat=Model(decision))
    say("codex", t, "owner", "où en est le déploiement ?", at=NOW - timedelta(hours=3))
    say("codex", t, "agent", "En fait Docker n'est plus utilisé, tout tourne sous systemd.",
        at=NOW - timedelta(hours=3) + timedelta(seconds=5))

    def agent_claims(lines, known):
        k = next(k for k, v in known.items() if "Docker" in v)
        return {"items": [{"kind": "fact", "text": "Tout tourne sous systemd", "msgs": [2],
                           "quote": "tout tourne sous systemd", "supersedes": [k]}]}
    extract2.process_thread("codex", t, chat=Model(agent_claims))
    got = {i["kind"]: i for i in items(t)}
    assert got["decision"]["status"] == "derived" and got["decision"]["attributes"]["contested"] is True
    assert got["fact"]["attributes"]["epistemic"] == "agent_reported"


def test_local_only_never_reaches_a_model_and_is_not_retried_forever():
    t = thread()
    say("hermes", t, "owner", "on garde SECRETPROJECT pour le projet", privacy="local_only", at=NOW - timedelta(hours=2))
    say("hermes", t, "owner", "on garde Grafana pour le projet", at=NOW - timedelta(hours=2) + timedelta(seconds=1))
    model = Model(decision)
    extract2.process_thread("hermes", t, chat=model)
    sent = " ".join(c["prompt"] for c in model.calls)
    assert "SECRETPROJECT" not in sent and all(c["privacy_class"] == "cloud_allowed" for c in model.calls)
    with connection() as conn:
        st = [r["status"] for r in conn.execute("select status from extraction.segments where thread_id = %s", (t,))]
    assert "local_only_unavailable" in st
    n = len(model.calls)
    extract2.process_thread("hermes", t, chat=model)
    assert len(model.calls) == n                      # nothing pending: never re-read


def test_noise_is_covered_without_a_model_call():
    t = thread()
    say("codex", t, "owner", "The following is the Codex agent history whose request action you are assessing...",
        at=NOW - timedelta(hours=2))
    say("codex", t, "agent", '{"risk_level":"low","outcome":"allow"}', model="codex-auto-review",
        at=NOW - timedelta(hours=2) + timedelta(seconds=1))
    model = Model(decision)
    r = extract2.process_thread("codex", t, chat=model)
    assert r["filtered"] == 2 and not model.calls


def test_failures_retry_with_backoff_then_dead_letter_then_replay(monkeypatch):
    monkeypatch.setattr(extract2, "HUMAN_SOURCES", [])   # the oldest thread is leased first: this one (1970)
    t = thread()
    say("claude_code", t, "owner", "on garde Loki pour le projet", at=NOW - timedelta(hours=2))
    extract2.enqueue(thread=t)

    def broken(messages, **kw):
        raise ConnectionError("router down")
    with connection() as conn:
        conn.execute("update extraction.threads set last_event_at = '1970-01-01' where thread_id = %s", (t,))
    extract2.tick(limit=1, chat=broken)
    with connection() as conn:
        th = conn.execute("select status, attempts, retry_after > now() later from extraction.threads where thread_id = %s",
                          (t,)).fetchone()
    assert th["status"] == "dirty" and th["attempts"] == 1 and th["later"]
    for _ in range(extract2.MAX_ATTEMPTS):
        with connection() as conn:
            conn.execute("update extraction.threads set retry_after = null, last_event_at = '1970-01-01' "
                         "where thread_id = %s", (t,))
        extract2.tick(limit=1, chat=broken)
    with connection() as conn:
        assert conn.execute("select status from extraction.segments where thread_id = %s", (t,)).fetchone()["status"] == "failed"
    assert extract2.replay(thread=t) == 1
    with connection() as conn:
        conn.execute("update extraction.threads set last_event_at = '1970-01-01' where thread_id = %s", (t,))
    extract2.tick(limit=1, chat=Model(decision))
    assert len(items(t)) == 1


def test_pre_v1_history_is_never_swept_but_can_be_enqueued_explicitly():
    t = thread()
    say("codex", t, "owner", "on garde Elastic pour le projet", at=NOW - timedelta(days=30))
    extract2.set_v1_start(datetime.now(timezone.utc) + timedelta(seconds=1))     # the event above is now pre-V1
    model = Model(decision)
    extract2.reconcile()
    with connection() as conn:
        assert conn.execute("select count(*) n from extraction.threads where thread_id = %s", (t,)).fetchone()["n"] == 0
    extract2.process_thread("codex", t, chat=model)
    assert not model.calls
    extract2.enqueue(thread=t)                          # explicit, targeted catch-up
    extract2.process_thread("codex", t, chat=model)
    assert len(model.calls) == 1 and len(items(t)) == 1


def test_reconcile_finds_threads_the_bus_did_not_report():
    t = thread()
    say("dsh", t, "owner", "on garde Mimir pour le projet", at=NOW - timedelta(hours=2))
    with connection() as conn:   # as if the bus notification had been lost
        conn.execute("delete from extraction.threads where thread_id = %s", (t,))
    r = extract2.reconcile()
    assert r["threads_marked"] >= 1
    with connection() as conn:
        assert conn.execute("select status from extraction.threads where thread_id = %s", (t,)).fetchone()["status"] == "dirty"
        assert conn.execute("select count(*) n from ingestion.reconciliation_runs where connector = 'extraction'").fetchone()["n"] >= 1


def test_many_telemetry_events_make_no_model_call():
    # GPS-like volume: not a runtime conversation → never a thread for the extractor
    model = Model(decision)
    events.record_events([{"event_type": "note.recorded", "source": "walter", "source_account": "pytest-gps",
                           "source_id": f"gps-{uuid.uuid4().hex}", "occurred_at": NOW, "content": f"lat {i}",
                           "privacy_class": "cloud_allowed"} for i in range(300)])
    t0 = datetime.now(timezone.utc)
    feed_bus()
    # not a conversation: no thread to extract, so no model call can follow. 07/12/2026: contacts, mail and ChatGPT are
    # read too now, so only threads these notes could have opened count (source walter, dirtied by this feed)
    with connection() as conn:
        assert conn.execute("select count(*) n from extraction.threads where source = 'walter' and dirty_since >= %s",
                            (t0,)).fetchone()["n"] == 0


# ─── selective catch-up of pre-V1 history (g0 → g1 migration, 2026-11-10) ───
def test_backfill_reads_only_the_selected_messages_and_their_neighbours_once_and_reverts():
    t = thread()
    old = NOW - timedelta(days=40)
    far = say("hermes", t, "owner", "on garde Mongo pour le projet", at=old)[0]          # not selected, far away
    for k in range(4):
        say("hermes", t, "agent", f"remplissage {k}", at=old + timedelta(minutes=1 + k))
    ask = say("hermes", t, "agent", "Je propose de garder Valkey ?", at=old + timedelta(minutes=10))[0]
    seed = say("hermes", t, "owner", "on garde Valkey pour le projet", at=old + timedelta(minutes=11))[0]
    extract2.set_v1_start(NOW - timedelta(days=1))
    model = Model(decision)
    r = extract2.backfill([seed], tag="pytest-bf", chat=model, workers=1)
    assert r["segments"] == 1 and r["items"] == 1 and len(model.calls) == 1
    part = model.calls[0]["prompt"].split("seuls citables")[1]
    assert "Valkey ?" in part and "Mongo" not in part                    # the seed and its neighbour, not the thread
    got = items(t)
    assert len(got) == 1 and got[0]["attributes"]["backfill"] == "pytest-bf"
    with connection() as conn:                                            # a backfill writes no segment summary
        assert conn.execute("""select count(*) n from core.derived_items where kind = 'summary'
                               and source_refs->>'thread' = %s""", (t,)).fetchone()["n"] == 0
    again = extract2.backfill([seed], tag="pytest-bf", chat=model, workers=1)
    assert again["segments"] == 0 and len(model.calls) == 1               # idempotent: covered events are not redone
    assert extract2.backfill_revert("pytest-bf")["executed"] is False     # dry run by default
    rv = extract2.backfill_revert("pytest-bf", confirm=True)
    assert rv["items"] == 1 and not items(t)
    with connection() as conn:
        assert conn.execute("select count(*) n from extraction.covered where event_id = %s",
                            (seed,)).fetchone()["n"] == 0                  # uncovered: a later backfill may redo it
    assert far and ask


def test_backfill_keeps_every_segment_in_its_ledger_and_never_reads_a_thread_another_extraction_holds():
    old = NOW - timedelta(days=40)
    extract2.set_v1_start(NOW - timedelta(days=1))
    seeds, threads = [], []
    for k in range(3):
        t = thread()
        threads.append(t)
        seeds.append(say("hermes", t, "owner", f"on garde Valkey{k} pour le projet", at=old + timedelta(minutes=k))[0])
    with connection() as conn:   # the live worker (or another run) holds the third thread
        conn.execute("""insert into extraction.threads (processor, source, thread_id, status, claimed_at, dirty_since)
                        values (%s, 'hermes', %s, 'working', now(), now())""", (extract2.PROCESSOR, threads[2]))
    model, tag = Model(decision), f"pytest-ledger-{uuid.uuid4().hex[:6]}"
    r = extract2.backfill(seeds, tag=tag, chat=model, workers=2)
    assert r["segments"] == 2 and r["busy"] == 1 and not items(threads[2])
    with connection() as conn:
        st = conn.execute("select value from extraction.state where key = %s", (f"backfill:{tag}",)).fetchone()["value"]
        assert len(st["segments"]) == 2                                   # every thread's segment, not the last one
        rows = {r["thread_id"]: r["status"] for r in conn.execute(
            "select thread_id, status from extraction.threads where thread_id = any(%s)", (threads,))}
    assert rows[threads[0]] == rows[threads[1]] == "idle" and rows[threads[2]] == "working"
    rv = extract2.backfill_revert(tag, confirm=True)
    assert rv["segments"] == 2 and rv["items"] == 2
    with connection() as conn:
        assert conn.execute("select count(*) n from extraction.covered where event_id = any(%s::uuid[])",
                            (seeds[:2],)).fetchone()["n"] == 0


def test_reverting_a_backfill_never_revives_knowledge_it_produced_itself():
    t = thread()
    old = NOW - timedelta(days=40)
    extract2.set_v1_start(NOW - timedelta(days=1))
    a = say("hermes", t, "owner", "on garde Valkey pour le projet", at=old)[0]
    for k in range(4):
        say("hermes", t, "agent", f"remplissage {k}", at=old + timedelta(minutes=1 + k))
    b = say("hermes", t, "owner", "on garde Redis pour le projet", at=old + timedelta(minutes=10))[0]

    def switch(lines, known):
        out = decision(lines, known)
        for it in out["items"]:
            it["supersedes"] = [k for k, txt in known.items() if "Valkey" in txt]
        return out
    extract2.backfill([a], tag="pytest-self", chat=Model(decision), workers=1, window=0)
    extract2.backfill([b], tag="pytest-self", chat=Model(switch), workers=1, window=0)
    assert [i["content"] for i in items(t)] == ["Monsieur a décidé de garder Redis pour le projet"]
    extract2.backfill_revert("pytest-self", confirm=True)
    assert not items(t)                                                   # Valkey stays retracted, not revived


def test_a_replayed_older_contradiction_never_contests_newer_knowledge():
    t = thread()
    say("hermes", t, "owner", "on garde Rust pour le projet", at=NOW - timedelta(hours=2))
    extract2.process_thread("hermes", t, chat=Model(decision))
    newer = items(t)[0]
    seed = say("hermes", t, "owner", "on garde Go pour le projet, pas Rust", at=NOW - timedelta(days=30))[0]

    def contra(lines, known):
        k = next(k for k, v in known.items() if "Rust" in v)
        return {"items": [{"kind": "decision", "text": "Monsieur garde Go pour le projet", "state": "decided",
                           "msgs": [1], "quote": "on garde Go pour le projet", "contradicts": [k]}]}
    extract2.backfill([seed], tag="pytest-old", chat=Model(contra), workers=1, window=0)
    with connection() as conn:
        n = conn.execute("select status, attributes from core.derived_items where item_id = %s",
                         (newer["item_id"],)).fetchone()
        o = conn.execute("""select status, attributes from core.derived_items where attributes->>'backfill' = 'pytest-old'
                            and source_refs->>'thread' = %s""", (t,)).fetchone()
    assert n["status"] == "derived" and "contested" not in n["attributes"]   # the newer knowledge stays current
    assert o["status"] == "superseded" and o["attributes"]["replayed_older"] is True


# ─── No percentage gate (owner 2026-11-20): only a real provider refusal holds Memory's poste ───
def test_only_a_real_provider_refusal_counts_as_a_limit():
    from walter_memory import quota
    assert quota.real_limit(RuntimeError("HTTP 429: Too Many Requests"))
    assert quota.real_limit(RuntimeError("HTTP 502: {'message': 'every route failed', 'attempts': "
                                         "['codex/gpt-6-1-terra: RateLimitError', 'kie/gpt-6-1-terra: RateLimitError']}"))
    assert not quota.real_limit(RuntimeError("HTTP 502: {'message': 'every route failed', 'attempts': "
                                             "['codex/gpt-6-1-terra: RateLimitError', 'kie/gpt-6-1-terra: Timeout']}"))
    assert quota.real_limit(RuntimeError("HTTP 502: {'message': 'every route failed', 'attempts': "
                                         "['antigravity/gemini-4-neon: QuotaExhausted']}"))   # his Google window spent
    now = datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc)
    m = {"used_percent": 20, "resets_at": "2026-12-11T01:00:00+00:00", "age_s": 10,
         "session": {"used_percent": 100, "resets_at": "2026-12-04T20:06:00+00:00"}}
    held = quota.background({"subscription": "google-ai-pro", "ceiling": 90, "margin": -20}, now=now, meter=m)
    assert not held["ok"] and "fenêtre courte" in held["reason"]                       # no slice in a spent 5 h window
    assert quota.background({"subscription": "google-ai-pro", "ceiling": 90, "margin": -20}, now=now,
                            meter={**m, "session": {"used_percent": 40, "resets_at": "2026-12-04T20:06:00+00:00"}})["ok"]
    assert not quota.real_limit(RuntimeError("HTTP 500: internal error")) and not quota.real_limit(ValueError("json"))


def test_a_real_limit_holds_the_poste_once_and_no_call_is_made_until_it_lifts(monkeypatch):
    """The single model door: the first real refusal records one hold; while it lasts no caller reaches the gateway
    (no retry loop); a hold that has passed lets the next call go; any other failure records nothing."""
    import httpx
    from walter_memory import llm, quota
    monkeypatch.setattr(quota, "gate", _real_gate)                    # the real hold, not the tests' open gate
    poste = f"pytest-poste-{uuid.uuid4().hex[:6]}"
    posts = []

    class R:
        def __init__(self, code, body):
            self.status_code, self._b, self.headers = code, body, {}

        def json(self):
            return self._b
    answers = [R(502, {"detail": {"message": "every route failed", "attempts": ["codex/m: RateLimitError"]}}),
               R(500, {"detail": "boom"}),
               R(200, {"choices": [{"message": {"content": "ok"}}], "usage": {}})]
    monkeypatch.setattr(httpx, "post", lambda *a, **k: posts.append(1) or answers.pop(0))
    monkeypatch.setattr(llm, "_gateway_token", lambda: "t")
    monkeypatch.setattr(quota, "_reset_of", lambda text, now: None)
    kw = dict(poste=poste, processor="pytest", privacy_class="cloud_allowed")
    try:
        with pytest.raises(quota.Waiting) as w:
            llm.chat([{"role": "user", "content": "x"}], **kw)
        assert w.value.until > datetime.now(timezone.utc) and len(posts) == 1
        with pytest.raises(quota.Waiting):                            # held: nothing sent to the gateway
            llm.chat([{"role": "user", "content": "x"}], **kw)
        assert len(posts) == 1
        with connection() as conn:                                    # the hold has passed
            conn.execute("""update extraction.state set value = jsonb_set(value, %s, to_jsonb(%s::text))
                            where key = 'provider_hold'""", ([poste, "until"], (NOW - timedelta(days=9)).isoformat()))
        with pytest.raises(RuntimeError) as e:                        # another failure: an error, no new hold
            llm.chat([{"role": "user", "content": "x"}], **kw)
        assert not isinstance(e.value, quota.Waiting) and quota.gate(poste)["ok"]
        assert llm.chat([{"role": "user", "content": "x"}], **kw)["content"] == "ok" and len(posts) == 3
    finally:
        quota.release(poste)


def test_over_the_quota_a_backfill_stops_and_covers_nothing(monkeypatch):
    from walter_memory import quota
    t = thread()
    seed = say("hermes", t, "owner", "on garde Valkey pour le projet", at=NOW - timedelta(days=40))[0]
    monkeypatch.setattr(quota, "gate", lambda *a, **k: {"ok": False, "reason": "limite réelle du fournisseur : HTTP 429 (72)"})
    model = Model(decision)
    r = extract2.backfill([seed], tag="pytest-quota", chat=model, workers=1, window=0)
    assert r["segments"] == 0 and not model.calls and "(72)" in r["quota_stopped"]
    with connection() as conn:
        assert conn.execute("select count(*) n from extraction.covered where event_id = %s",
                            (seed,)).fetchone()["n"] == 0
    assert extract2.tick(chat=model).get("quota", {}).get("ok") is False or extract2.tick(chat=model).get("paused")


def _served(conn, ids):
    return [dict(r) for r in conn.execute("""select item_id::text, status, valid_to, attributes, source_event_ids
                                             from core.derived_items where item_id = any(%s::uuid[]) order by 1""",
                                          (ids,)).fetchall()]


def test_a_staged_pilot_writes_apart_records_its_effects_and_reverts_to_the_exact_former_state():
    t = thread()
    say("hermes", t, "owner", "on garde Valkey pour le projet", at=NOW - timedelta(hours=3))
    extract2.process_thread("hermes", t, chat=Model(decision), force=True)
    served = items(t)
    assert len(served) == 1
    ids = [served[0]["item_id"]]
    with connection() as conn:
        before = _served(conn, ids)
    again = say("hermes", t, "owner", "on garde Valkey pour le projet, je confirme", at=NOW - timedelta(hours=2))[0]
    switch_ = say("hermes", t, "owner", "on garde Redis pour le projet finalement", at=NOW - timedelta(hours=1))[0]

    def pilot(lines, known):
        out = {"items": []}
        val = next(k for k, v in known.items() if "Valkey" in v)
        for i, l in enumerate(lines, 1):
            if "je confirme" in l:
                out["items"].append({"kind": "decision", "text": "Monsieur a décidé de garder Valkey pour le projet",
                                     "state": "decided", "msgs": [i], "quote": "on garde Valkey pour le projet",
                                     "same_as": val})
            elif "Redis" in l:
                out["items"].append({"kind": "decision", "text": "Monsieur a décidé de garder Redis pour le projet",
                                     "state": "decided", "msgs": [i], "quote": "on garde Redis pour le projet",
                                     "supersedes": [val]})
        return out
    tag = f"pytest-pilot-{uuid.uuid4().hex[:6]}"
    r = extract2.backfill([again, switch_], tag=tag, chat=Model(pilot), workers=1, window=0,
                          generation=extract2.STAGING)
    assert r["items"] == 1 and r["reused"] == 1 and r["staged"] == 2
    with connection() as conn:
        assert _served(conn, ids) == before                               # served knowledge untouched
        new = conn.execute("""select generation, attributes from core.derived_items where derived_by = 'l3.extract'
                              and attributes->>'backfill' = %s""", (tag,)).fetchall()
        assert [n["generation"] for n in new] == ["g1p"] and new[0]["attributes"]["supersedes"] == ids[0]
        staged = conn.execute("""select op, item_id::text, staged from core.derived_changes where tag = %s
                                 and item_id = any(%s::uuid[])""", (tag, ids)).fetchall()
        assert {(x["op"], x["staged"]) for x in staged} == {("evidence", True), ("supersede", True)}   # recorded only
        st = conn.execute("select value from extraction.state where key = %s", (f"backfill:{tag}",)).fetchone()["value"]
        assert {x["op"] for x in st["staged"]} == {"evidence", "supersede"} and st["generation"] == "g1p"
        assert conn.execute("select readable from core.generations where generation = 'g1p'").fetchone()["readable"] is False
    from walter_memory import generations
    assert "g1p" not in generations.read_set()                            # Context never reads the pilot
    replay = extract2.backfill([again, switch_], tag=tag, chat=Model(pilot), workers=1, window=0,
                               generation=extract2.STAGING)
    assert replay["segments"] == 0 and replay["items"] == 0                # idempotent
    extract2.backfill_revert(tag, confirm=True)
    with connection() as conn:
        assert _served(conn, ids) == before
        assert conn.execute("""select count(*) n from core.derived_items where attributes->>'backfill' = %s
                               and status <> 'retracted'""", (tag,)).fetchone()["n"] == 0


def test_the_live_worker_starts_at_the_live_start_and_stops_per_segment_over_the_quota(monkeypatch):
    """Production 19/11: the continuous extraction takes the messages ingested from its live start (the backlog is
    backfill's, in slices) and asks the Codex quota gate before each segment, not once per tick."""
    from walter_memory import quota
    t = thread()
    say("hermes", t, "owner", "on garde Valkey pour le projet", at=NOW - timedelta(hours=2))
    with connection() as conn:
        before = conn.execute("select value from extraction.state where key = 'live_start'").fetchone()
    try:
        extract2.set_live_start(datetime.now(timezone.utc) + timedelta(seconds=1))
        model = Model(decision)
        r = extract2.process_thread("hermes", t, chat=model, now=NOW + timedelta(days=1))
        assert r["segments"] == 0 and not model.calls                  # ingested before the live start: backlog
        import time as _t
        _t.sleep(1.2)
        say("hermes", t, "owner", "on garde Redis pour le cache", at=NOW - timedelta(hours=1))
        monkeypatch.setattr(quota, "gate", lambda *a, **k: {"ok": False, "reason": "limite réelle du fournisseur : HTTP 429 (71)"})
        r = extract2.process_thread("hermes", t, chat=model, now=NOW + timedelta(days=1), force=True)
        assert r["segments"] == 0 and not model.calls and "(71)" in r["quota_stopped"] and r["waiting"] >= 1
        monkeypatch.setattr(quota, "gate", lambda *a, **k: {"ok": True})
        r = extract2.process_thread("hermes", t, chat=model, now=NOW + timedelta(days=1), force=True)
        assert r["segments"] == 1 and len(model.calls) == 1
    finally:
        with connection() as conn:
            if before:
                conn.execute("update extraction.state set value = %s where key = 'live_start'",
                             (json.dumps(before["value"]),))
            else:
                conn.execute("delete from extraction.state where key = 'live_start'")


def test_the_history_catch_up_takes_the_oldest_backlog_first_in_slices_under_its_switch_and_the_quota(monkeypatch):
    """Production 19/11: the backlog between v1_start and live_start goes through backfill oldest first, one slice
    per run; paused or over the quota it reads nothing, and the next run resumes where the last one stopped."""
    from walter_memory import organic, quota
    with connection() as conn:
        saved = {k: conn.execute("select value from extraction.state where key = %s", (k,)).fetchone()
                 for k in ("v1_start", "live_start")}
    try:
        extract2.set_v1_start(datetime.now(timezone.utc))
        old, new = thread(), thread()
        say("hermes", new, "owner", "on garde Redis pour le cache", at=NOW - timedelta(hours=1))
        say("hermes", old, "owner", "on garde Valkey pour le projet", at=NOW - timedelta(days=3))
        extract2.set_live_start(datetime.now(timezone.utc))
        model = Model(decision)
        monkeypatch.setattr(organic, "stage", lambda n: {"mode": "paused"})
        assert extract2.catchup(1, chat=model, relate=0) == {"stopped": "paused"} and not model.calls
        monkeypatch.setattr(organic, "stage", lambda n: {"mode": "active"})
        monkeypatch.setattr(quota, "gate", lambda *a, **k: {"ok": False, "reason": "limite réelle du fournisseur : HTTP 429 (71)"})
        assert extract2.catchup(1, chat=model, relate=0)["stopped"] == "quota" and not model.calls
        monkeypatch.setattr(quota, "gate", lambda *a, **k: {"ok": True})
        r = extract2.catchup(1, chat=model, relate=0)
        assert r["segments"] == 1 and r["remaining"] == 1 and r["tag"].startswith("rattrapage-")
        assert "Valkey" in json.dumps(model.calls[0], ensure_ascii=False, default=str)     # the oldest one first
        r = extract2.catchup(1, chat=model, relate=0)
        assert r["segments"] == 1 and r["remaining"] == 0
        done = extract2.catchup(1, chat=model, relate=0)     # then the owner's history, in the background (03/12)
        assert done["done"] and done["remaining"] == 0 and "history" in done
        extract2.backfill_revert(r["tag"], confirm=True)
    finally:
        with connection() as conn:
            for k, v in saved.items():
                if v:
                    conn.execute("update extraction.state set value = %s where key = %s", (json.dumps(v["value"]), k))
                else:
                    conn.execute("delete from extraction.state where key = %s", (k,))


def test_a_retracted_message_is_not_counted_as_extraction_backlog():
    """2026-12-10: a retracted test prompt (06/12) was skipped by the reader, as it should be, but `stats` still
    counted it: « extraction backlog, oldest waiting 111 h » in the health score for good."""
    thread = f"!t-{uuid.uuid4().hex[:8]}"
    before = extract2.stats(24)["backlog"]["n"]
    ids = events.record_events([{"event_type": "message.received", "source": "claude_code", "source_account": "pytest",
                                 "source_id": uuid.uuid4().hex, "thread_id": thread, "occurred_at": datetime.now(timezone.utc),
                                 "content": "prompt pytest", "privacy_class": "cloud_allowed", "payload": {}}])["event_ids"]
    assert extract2.stats(24)["backlog"]["n"] == before + 1
    events.record_events([{"event_type": "event.retracted", "source": "walter", "source_id": f"retract:{ids[0]}",
                           "occurred_at": datetime.now(timezone.utc), "payload": {"target_event_id": str(ids[0])},
                           "privacy_class": "cloud_allowed"}])
    assert extract2.stats(24)["backlog"]["n"] == before
