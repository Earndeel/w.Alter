"""The Portal's « Opus » choice (5.6 since 2026-12-24) (owner 2026-12-16: « Opus 5.5 en high … ça va sauter la partie décision … c'est
moi qui choisis »): Walter answers as usual, on exactly that model and effort, never Decision's tier. Offline."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walter_engine import api  # noqa: E402
from walter_engine import engine as E  # noqa: E402
from walter_engine.llm import Answer  # noqa: E402

from test_native_engine import BUDGET, _settings  # noqa: E402


@pytest.fixture
def engine(tmp_path):
    eng = E.Engine(_settings(tmp_path, budget=BUDGET))
    yield eng
    asyncio.run(eng.doors.close())
    asyncio.run(eng.llm.close())


def test_a_picked_turn_asks_the_named_model_at_high_effort_and_shows_it(engine, monkeypatch):
    a = engine.create(cwd="/w", door="web", principal={"kind": "test", "id": "e2e"})
    a.meta["level"] = "L1"                               # a tier pinned before: the pick wins over it
    a.pick = E.OWNER_PICKS["opus"]
    assert a.requested() == {"model": "claude-opus-5-6"}
    sent = {}

    async def chat(**kw):
        sent.update(kw)
        return Answer(text="ok", model="claude-opus-5-6", route="claude-pro/claude-opus-5-6")
    monkeypatch.setattr(engine.llm, "chat", chat)
    ans = asyncio.run(engine._call_model(a, [{"role": "user", "content": "x"}], None))
    assert sent["extra"] == {"reasoning_effort": "high"} and ans.effort == "high"
    plan = {"level": "L1", "effort": "L1", "model_level": "L1", "tier_by": "decision", "channel": "test"}
    plan.update(model_level=None, effort=None, tier_by="chosen", pinned=None)      # what _intake does on a pick
    assert engine._ceilings(plan)["level"] is None                                  # no L1 step budget on his pick
    a.plan = plan
    a.session.append("turn/start", {"turn": 1})
    a.session.append("assistant/message", {"turn": 1, "step": 1, "text": "ok", "route": "claude-pro/claude-opus-5-6",
                                           "poste": "exact:claude-opus-5-6", "reasoning_effort": "high"})
    served = engine._served(a, 1)
    assert served == {"level": "Opus 5.6", "tier_by": "chosen", "model": "claude-pro/claude-opus-5-6", "effort": "high"}
    a.pick = None
    assert a.requested() == {"pinned_level": "L1"}       # back to Auto: the conversation's own tier again


def test_obliterated_asks_the_routers_best_unrestricted_model(engine, monkeypatch):
    """Owner 2026-12-24: « le meilleur modèle oblitéré choisi par le routeur » — a constraint, never a model named here."""
    a = engine.create(cwd="/w", door="web", principal={"kind": "test", "id": "e2e"})
    a.meta.update(level="L1", model={"id": "gpt-6-sol"})      # pins of the conversation: the pick wins over them
    a.last = {"plan": {"model_level": "L3", "raised": True}}
    a.pick = E.OWNER_PICKS["obliterated"]
    assert a.requested() is None
    sent = {}

    async def chat(**kw):
        sent.update(kw)
        return Answer(text="ok", model="m", route="nanogpt/m")
    monkeypatch.setattr(engine.llm, "chat", chat)
    asyncio.run(engine._call_model(a, [{"role": "user", "content": "x"}], None))
    assert sent["model"] == "general?require=obliterated" and sent["extra"] == {"reasoning_effort": "high"}
    assert engine._serving(a, a.last["plan"])["poste"] == "general?require=obliterated"
    assert engine._may_raise(a) == "owner"
    assert "obliterated" in api.ROUTES and set(E.OWNER_PICKS) <= set(api.ROUTES)


def _open(door):
    return asyncio.run(door.op({"version": 1, "op": "session.open", "interface": "web", "conversation": "c-1",
                                "principal": {"kind": "test", "id": "e2e"}}))


def test_the_api_takes_opus_as_a_walter_turn_that_may_steer_and_regenerate(engine, tmp_path, monkeypatch):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    got = []
    monkeypatch.setattr(engine, "submit", lambda a, text, **kw: got.append(kw) or {})
    out = asyncio.run(door.op({"version": 1, "op": "turn.submit", "session_id": sid, "message": {"text": "salut"},
                               "idempotency_key": "k-opus-0001", "route": "opus"}))
    assert out["accepted"] and got[-1]["source"]["route"] == "opus"
    asyncio.run(door.op({"version": 1, "op": "turn.steer", "session_id": sid, "message": {"text": "et aussi"},
                         "idempotency_key": "k-opus-0002", "route": "opus"}))
    assert got[-1]["mode"] == "steer"                     # unlike GPT web / Dot, it steers a running turn
    with pytest.raises(api.ApiError):
        asyncio.run(door.op({"version": 1, "op": "turn.submit", "session_id": sid, "message": {"text": "x"},
                             "idempotency_key": "k-opus-0003", "route": "sonnet"}))
    a = door.agent(door.row(sid))
    s = a.session
    s.append("turn/start", {"turn": 1})
    s.append("user/message", {"text": "salut", "turn": 1, "source": {"kind": "user", "route": "opus"}})
    s.append("turn/end", {"turn": 1, "reason": {"kind": "completed"}})
    asyncio.run(door.op({"version": 1, "op": "turn.regenerate", "session_id": sid, "turn": 1}))
    assert got[-1]["source"]["route"] == "opus"           # asked again on his pick
