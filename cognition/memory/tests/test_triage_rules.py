"""Rules that settle a triage decision before any model call (2026-11-05)."""
from walter_memory import triage

R = {"muted_threads": ["!muted"], "vip_threads": ["!vip"], "vip_people": ["Maman"], "silent_group_networks": ["line"]}


def ctx(**k):
    return {"thread_kind": "group", "network": "line", "monsieur_messages_30d": 0, "monsieur_mentioned": False, **k}


def ev(thread="!g", sender="x"):
    return {"thread_id": thread, "payload": {"sender_name": sender}}


def test_silent_line_group_is_ignored_without_model():
    assert triage._without_model(R, ev(), ctx())[0] == "ignore"
    assert triage._without_model(R, ev(), ctx(network="LINE"))[0] == "ignore"


def test_line_group_still_goes_to_the_model_when_monsieur_is_involved():
    assert triage._without_model(R, ev(), ctx(monsieur_mentioned=True)) is None
    assert triage._without_model(R, ev(), ctx(monsieur_messages_30d=3)) is None


def test_other_cases_go_to_the_model():
    assert triage._without_model(R, ev(), ctx(thread_kind="single")) is None
    assert triage._without_model(R, ev(), ctx(network="WhatsApp")) is None
    assert triage._without_model(R, ev("!vip"), ctx()) is None
    assert triage._without_model(R, ev(sender="Maman"), ctx()) is None
    assert triage._without_model({**R, "silent_group_networks": []}, ev(), ctx()) is None


def test_muted_thread_is_remembered_without_model():
    assert triage._without_model(R, ev("!muted"), ctx(thread_kind="single")) == ("remember", "muted thread")


def test_an_old_event_brought_in_by_an_import_is_history_not_incoming(monkeypatch):
    """07/12/2026: 4 000 old e-mails read in full must not be triaged as if they had just arrived."""
    import uuid
    from datetime import datetime, timedelta, timezone
    from walter_memory import triage
    from walter_memory.events import record_event
    ids = []
    for days in (400, 0):
        r = record_event(event_type="email.received", source="gmail", source_id=uuid.uuid4().hex,
                         occurred_at=datetime.now(timezone.utc) - timedelta(days=days, minutes=5), content="Votre facture",
                         privacy_class="cloud_allowed", actor={"account": "test", "external_id": "shop@x.fr", "display_name": "Shop"})
        ids.append(str(r["event_ids"][0]))
    seen = []
    monkeypatch.setattr(triage, "_decide", lambda evs, **kw: seen.extend(str(e["event_id"]) for e in evs) or {"decided": 0})
    triage.run(limit=10000, dry=True)
    assert ids[1] in seen and ids[0] not in seen
