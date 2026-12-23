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
