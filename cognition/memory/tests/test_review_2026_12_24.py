"""Defects confirmed by the code review of 24/12/2026, one test each: what must not be lost, kept in clear or blocked."""
import hashlib
import importlib.util
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from walter_memory import logs, objects, pipeline, processing, purge
from walter_memory import understanding as U
from walter_memory.db import connect, connection

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime.now(timezone.utc)
BODY = "\n".join("MIIEpAIBAAKCAQEA" + c * 48 for c in "abcdef")


@pytest.mark.parametrize("text", [
    f"voici -----BEGIN RSA PRIVATE KEY-----\n{BODY}\nQ==\n-----END RSA PRIVATE KEY----- merci",
    f"voici -----BEGIN PRIVATE KEY-----\n{BODY}\n merci",
    "voici -----BEGIN PRIVATE KEY-----\\n" + BODY.replace("\n", "\\n") + "\\n-----END PRIVATE KEY----- merci"])
def test_a_private_key_is_masked_whole(text):
    out = logs.mask(text)
    assert "MIIE" not in out and "PRIVATE" not in out and out.startswith("voici «secret:private_key»") and out.endswith("merci")


def test_the_data_of_an_event_is_masked_and_the_same_event_is_not_stored_twice(monkeypatch):
    key = "sk-" + "Ab3dE" * 8
    data = {"env": {"API_TOKEN": "zz-court-1234", "tokens": 12, "note": f"clé {key}"}, "args": ["ok", key]}
    conn, sid = connect(), f"claude_code/vm/pytest-{uuid.uuid4().hex[:8]}"
    try:
        def write():
            w = logs.Writer(conn)
            w.session(sid, runtime="claude_code", native_id=sid)
            w.add(sid, "tool/call", NOW, "o1:a", tool="x", call_id="c1", data=data)
            return w.flush()
        with monkeypatch.context() as m:              # stored before the fix: in clear
            m.setattr(logs, "mask_data", lambda x, name="": x)
            write()
        write()
        rows = conn.execute("select data from walter_logs.events where session_id = %s", (sid,)).fetchall()
        assert len(rows) == 1
        out = json.dumps(logs.mask_data(data))
        assert key not in out and "zz-court" not in out and logs.mask_data(data)["env"]["tokens"] == 12
    finally:
        conn.rollback(), conn.close()


class S3:
    def __init__(self, files, broken=False, refuse=None):
        self.files, self.broken, self.refuse = files, broken, refuse

    def download_file(self, bucket, key, dest):
        Path(dest).write_bytes(self.files[(bucket, key)])

    def upload_file(self, src, bucket, key, ExtraArgs=None):
        self.files[(bucket, key)] = Path(src).read_bytes()[: 3 if self.broken else None]

    def delete_object(self, Bucket, Key):
        if self.refuse:
            raise self.refuse
        self.files.pop((Bucket, Key), None)


def an_object(conn, body=b"contenu d'essai"):
    sha = hashlib.sha256(body + uuid.uuid4().bytes).hexdigest() if body is None else hashlib.sha256(body).hexdigest()
    key = f"pytest/{uuid.uuid4().hex}"
    row = conn.execute("""insert into core.objects (sha256, size_bytes, mime, kind, storage_key, source, derived_text, privacy_class)
                          values (%s, %s, 'text/plain', 'document', %s, 'pytest', 'texte', 'cloud_allowed')
                          on conflict (sha256) do update set storage_key = excluded.storage_key, purged_at = null, storage_zone = 'clear',
                            derived_text = 'texte' returning id::text""", (sha, len(body), key)).fetchone()
    return row["id"], key


@pytest.mark.parametrize("broken", [True, False])
def test_the_clear_copy_goes_only_after_the_encrypted_one_was_read_again(monkeypatch, broken):
    conn = connect()
    try:
        oid, key = an_object(conn)
        s3 = S3({(objects.BUCKETS["clear"], key): b"contenu d'essai"}, broken=broken)
        monkeypatch.setattr(objects, "s3", lambda: s3)
        if broken:
            with pytest.raises(IOError):
                objects.move_to_secure(oid, conn=conn)
            assert (objects.BUCKETS["clear"], key) in s3.files
        else:
            assert objects.move_to_secure(oid, conn=conn)["storage_zone"] == "secure"
            assert list(s3.files) == [(objects.BUCKETS["secure"], key)]
    finally:
        conn.rollback(), conn.close()


class NoSuchKey(Exception):
    response = {"Error": {"Code": "NoSuchKey"}}


@pytest.mark.parametrize("error, purged", [(ConnectionError("coupure"), False), (NoSuchKey(), True), (None, True)])
def test_an_object_is_said_purged_only_when_its_bytes_are_gone(monkeypatch, error, purged):
    conn = connect()
    try:
        oid, key = an_object(conn)
        s3 = S3({(objects.BUCKETS["clear"], key): b"x"}, refuse=error)
        monkeypatch.setattr(objects, "s3", lambda: s3)
        n = purge._remove(conn, {"object": [oid]})
        row = conn.execute("select purged_at, derived_text from core.objects where id = %s", (oid,)).fetchone()
        assert (row["purged_at"] is not None) == purged and row["derived_text"] is None and bool(n.get("objects")) == purged
        if not purged:                                # the next pass finishes the work
            s3.refuse = None
            assert purge._remove(conn, {"object": [oid]})["objects"] == 1 and not s3.files
    finally:
        conn.rollback(), conn.close()


def test_a_dimension_that_was_not_folded_stays_in_force(monkeypatch):
    monkeypatch.setattr(U, "current", lambda conn, key: {"points": [], "version": 1})
    monkeypatch.setattr(U, "amend", lambda *a, **k: {"status": "missing", "key": "entity:x/b"})
    key = f"entity:x/{uuid.uuid4().hex[:6]}"
    assert U.merge_facet(key, "entity:x/b", reason="essai")["status"] == "not_merged"
    with connection() as conn:
        assert not conn.execute("select 1 from views.ledger where view_key = %s", (key,)).fetchone()


def test_an_expired_gmail_history_starts_a_full_reading_again(monkeypatch):
    sys.path.insert(0, str(ROOT / "connectors"))
    import google_api
    g = google_api.Google.__new__(google_api.Google)
    g._access = lambda: "x"
    g.http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404, json={"error": "notFound"}, request=r)))
    with pytest.raises(google_api.SyncTokenExpired):
        g.get("https://gmail.invalid/users/me/history")
    with pytest.raises(httpx.HTTPStatusError):
        g.get("https://gmail.invalid/users/me/messages/1")


def test_one_refused_conversation_does_not_stop_the_reconciliation(monkeypatch):
    spec = importlib.util.spec_from_file_location("beeper_review", ROOT / "connectors/beeper.py")
    beeper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(beeper)
    from walter_memory import ingestion
    ingestion.register_connector("beeper", "beeper", "pull", "pytest", timedelta(minutes=10))

    def read(bp, chat, since):
        if chat["id"] == "a":
            raise httpx.HTTPStatusError("500", request=httpx.Request("GET", "http://x.invalid"), response=httpx.Response(500))
        return 2, 1
    monkeypatch.setattr(beeper, "reconcile_chat", read)
    r = beeper.reconcile(None, [{"id": "a"}, {"id": "b"}], 1)
    assert (r["messages_seen"], r["events_repaired"], r["refused_chats"], r["connection_errors"]) == (2, 1, 1, 0)


def test_a_failed_reconciliation_does_not_block_the_extraction(monkeypatch):
    ticks = []

    def boom(*a, **k):
        raise RuntimeError("base occupée")

    class Consumer:
        def __init__(self, *a, **k): pass
        def run(self, on, idle, **k): idle()
    monkeypatch.setattr(pipeline.extract2, "reconcile", boom)
    monkeypatch.setattr(pipeline.extract2, "tick", lambda: ticks.append(1) or {"segments": 0, "errors": 0})
    monkeypatch.setattr(pipeline.bus, "Consumer", Consumer)
    monkeypatch.setattr(pipeline, "shadow_working", lambda: 0)
    from walter_memory import assimilation, consolidate
    monkeypatch.setattr(assimilation, "run", lambda: None)
    monkeypatch.setattr(assimilation, "engine", lambda: "events")
    monkeypatch.setattr(consolidate, "expire", lambda: {"expired_task_rules": 0})
    monkeypatch.setattr(consolidate, "tick", lambda: None)
    monkeypatch.setattr(pipeline.time, "monotonic", lambda: 1e6)
    pipeline.run()
    assert ticks == [1]


def test_a_new_mark_does_not_cancel_the_delay_after_a_failure():
    p, k = f"pytest.{uuid.uuid4().hex[:6]}", "k"
    with connection() as conn:
        processing.mark(conn, p, k)
    row = processing.due(p, now=NOW + timedelta(hours=1))[0]
    processing.failed(row, RuntimeError("x"))
    q = "select due_at from processing.queue where processor = %s and key = %s"
    with connection() as conn:
        after = conn.execute(q, (p, k)).fetchone()["due_at"]
        conn.execute("update processing.queue set dirty_since = now() - interval '2 days' where processor = %s", (p,))
        processing.mark(conn, p, k, reason="nouveau")
        assert conn.execute(q, (p, k)).fetchone()["due_at"] >= after
        conn.execute("delete from processing.queue where processor = %s", (p,))
