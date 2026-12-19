"""Memory views by the MemoryViewQuery contract: a thread of work is a project's understanding; noise filters."""
import uuid
from datetime import datetime, timezone

import numpy as np

from walter_memory import consolidate, understanding, views
from walter_memory.db import connection
from walter_memory.search import vec

NOW = datetime.now(timezone.utc)


def _embed(seed):
    def f(texts):
        v = np.random.default_rng(seed).normal(size=(len(texts), 256)).astype(np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)
    return f


def project(title, seed):
    """A project with an understanding in force, its embedding known."""
    from walter_memory.entities import gate
    with connection() as c:
        eid = c.execute("insert into core.entities (entity_type, canonical_name, status) values ('project', %s, 'active') "
                        "returning entity_id::text", (title,)).fetchone()["entity_id"]
        gate(c).understand(f"entity:{eid}", {"kind": "project", "domain": "projects", "horizon": "long", "title": title,
                           "entity_ids": [eid], "privacy_class": "cloud_allowed", "last_at": NOW, "attributes": {"use": "entity"}},
                           {"index": f"{title} — en cours", "overview": f"# {title}"},
                           refs={"points": [{"text": "Il avance.", "kind": "fait", "items": [], "events": [], "change": "new"}]},
                           watermark=NOW, model=None, builder=understanding.BUILDER, evidence=[], decided_by="pytest")
        c.execute("update views.view set embedding = %s::vector where view_key = %s", (vec(_embed(seed)(["x"])[0]), f"entity:{eid}"))
    return eid


def test_a_thread_of_work_is_the_understanding_of_its_project(monkeypatch):
    title = f"Banc {uuid.uuid4().hex[:6]}"
    seed = uuid.uuid4().int % 2**31          # unique per run: an earlier run's project left in the base never ties with it
    eid = project(title, seed)
    got = views.subject_candidates("où en est le banc", None, embed=_embed(seed))
    assert got["candidates"][0]["id"] == f"subject:{eid}" and got["candidates"][0]["title"] == title
    assert got["candidates"][0]["state"] == "Il avance." and got["waiting"] is None
    for key in (f"subject:{eid}", f"g1:subject:{eid}", f"entity:{eid}"):
        r = views.read({"depth": "overview", "key": key})
        assert r["key"] == f"entity:{eid}" and title in r["content"] and not r["stale"]
    board = views.read({"depth": "index", "domain": "projects", "max_tokens": 9000})
    assert f"subject:{eid}" in board["views"]
    assert "error" in views.read({"depth": "everything", "key": f"entity:{eid}"})
    assert views.subject_candidates("", None, embed=_embed(1)) == {"candidates": [], "waiting": None, "waiting_age_s": None}
    # the query is embedded like the fixture (live base: 11 000+ views, a random fixture vector ranks anywhere for a real one)
    import walter_memory.search as search
    monkeypatch.setattr(search, "embed", _embed(4242))
    assert any(f"entity:{eid}" in x for x in consolidate.related_views("banc", min_sim=-1.0, limit=200))


def test_exchange_noise_filters():
    assert views.NOISE.match("<system-reminder> x") and views.NOISE.match("Base directory for this skill: /x")
    assert views.is_test_session("dsh/vm/scenario-1") and not views.is_test_session("claude_code/vm/abc")
