"""A job's level (2026-12-10: walter_run(level="L3") from the owner's Portal conversation ran on general/L1). Offline."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walter_engine import api, config  # noqa: E402

from test_decisions_pane import engine  # noqa: E402,F401


def _door(engine, tmp_path, monkeypatch):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)

    async def submit(body, mode, keyed=False):          # the job itself is not run here: only how it is opened
        return {"result": {"done": True, "status": "ok", "reason": None, "text": "fait", "tools": []}}
    monkeypatch.setattr(door, "submit", submit)
    return door


def _parent(door, kind="owner", level=None):
    s = asyncio.run(door.op({"version": 1, "op": "session.open", "interface": "web", "conversation": f"c-{kind}-{level}",
                             "principal": {"kind": kind, "id": "owner" if kind == "owner" else "e2e"}}))
    row = door.row(s["session_id"])
    if level:
        row = door._set({**row, "level": level})
    return config.KEY_PREFIX + row["kernel"]


def _delegate(door, parent_key, level=None, n=1):
    d = {"version": 1, "goal": "revue", "task": "general", "idempotency_key": f"job-key-{n}-{level}",
         "parent": {"session_id": parent_key, "depth": 0}, **({"level": level} if level else {})}
    r = asyncio.run(door.op({"version": 1, "op": "delegate", "delegation": d, "caller": "walter_run"}))
    return door.row(r["session_id"])


def test_the_level_a_job_asks_from_the_owner_s_conversation_is_kept(engine, tmp_path, monkeypatch):
    door = _door(engine, tmp_path, monkeypatch)
    assert _delegate(door, _parent(door), "L3").get("level") == "L3"


def test_a_job_without_level_takes_the_level_pinned_on_its_conversation(engine, tmp_path, monkeypatch):
    door = _door(engine, tmp_path, monkeypatch)
    assert _delegate(door, _parent(door, level="L2"), n=2).get("level") == "L2"
    assert not _delegate(door, _parent(door), n=3).get("level")          # nothing pinned: the Router decides


def test_a_level_from_an_unknown_caller_is_still_refused(engine, tmp_path, monkeypatch):
    door = _door(engine, tmp_path, monkeypatch)
    with pytest.raises(api.ApiError) as e:
        _delegate(door, "claude_code/sess", "L3", n=4)
    assert e.value.code == "owner_only"
