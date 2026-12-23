"""The same message seen by two sources is one message for the search, found without reading the whole index."""
from datetime import datetime, timedelta, timezone
import uuid

from walter_memory import search
from walter_memory.db import connection


def row(text, source, at):
    return {"ref_id": str(uuid.uuid4()), "text": text, "source": source, "label": "test", "occurred_at": at,
            "privacy_class": "cloud_allowed", "hidden": False}


def dup(conn, r):
    return conn.execute("select dup_of from search.chunks where ref_id = %s", (r["ref_id"],)).fetchone()["dup_of"]


def test_the_second_source_of_a_message_is_a_duplicate_whatever_the_batch():
    now, text = datetime.now(timezone.utc), f"Rendez-vous demain midi au port {uuid.uuid4()}"
    a, b = row(text, "telegram", now), row(text, "beeper", now + timedelta(seconds=20))
    later, same = row(text, "beeper", now + timedelta(hours=2)), row(text, "telegram", now + timedelta(seconds=5))
    with connection() as conn:
        search._index_rows(conn, [a], "event")
        search._index_rows(conn, [b, later, same], "event")
        assert dup(conn, a) is None and dup(conn, b) is not None
        assert dup(conn, later) is None          # two hours later: said again, not seen twice


def test_a_retracted_message_is_hidden_and_a_malformed_retraction_breaks_nothing():
    from walter_memory import events, ingestion
    ingestion.register_connector("search_indexer", "walter", "push", "test")
    now = datetime.now(timezone.utc)

    def ev(kind, content=None, **payload):
        return events.record_events([{"event_type": kind, "source": "beeper", "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                      "thread_id": "t", "occurred_at": now, "content": content, "payload": payload,
                                      "privacy_class": "cloud_allowed"}])["event_ids"][0]
    m = ev("message.received", f"Un message que son auteur retire {uuid.uuid4()}")
    search.index_pending()
    ev("event.retracted", target_event_id=str(m))
    ev("event.retracted", target_event_id="pas un identifiant")
    assert search.index_pending()["retracted_hidden"] >= 1
    with connection() as conn:
        assert conn.execute("select hidden_reason from search.chunks where ref_id = %s", (m,)).fetchone()["hidden_reason"] == "retracted"
