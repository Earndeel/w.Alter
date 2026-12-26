"""The Portal's « Décisions » zone and the tier the owner pins (2026-12-10: « passe en L3 » ran on the L1 model and the
owner could not see what was decided nor which model ran). Offline."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walter_engine import api  # noqa: E402

from test_native_engine import BUDGET, _settings  # noqa: E402


@pytest.fixture
def engine(tmp_path):
    from walter_engine import engine as E
    eng = E.Engine(_settings(tmp_path, budget=BUDGET))
    yield eng
    asyncio.run(eng.doors.close())
    asyncio.run(eng.llm.close())


def _open(door):
    return asyncio.run(door.op({"version": 1, "op": "session.open", "interface": "web", "conversation": "c-1",
                                "principal": {"kind": "test", "id": "e2e"}}))


def test_decisions_group_each_turn_s_plan_calls_and_checkpoint(engine, tmp_path):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    a = door.agent(door.row(sid))
    s = a.session
    s.append("turn/start", {"turn": 1, "trigger": "request"})
    s.append("user/message", {"text": "passe en L3 et répare le lecteur", "turn": 1, "source": {"kind": "user"}})
    s.append("user/message", {"text": "<walter-context>…</walter-context>", "turn": 1, "source": {
        "kind": "walter-intake", "thread": "task:x", "act": "continue", "level": "L2", "model_level": "L3",
        "effort": "L3", "tier_by": "named", "tier_judged": "L1", "tier_asked": "L3", "decision_model": "d1.2-ultra"}})
    for _ in range(2):
        s.append("assistant/message", {"turn": 1, "step": 1, "text": "", "route": "claude-pro/claude-opus-5-5",
                                       "poste": "general/L3", "reasoning_effort": "xhigh", "ms": 1000,
                                       "usage": {"prompt_tokens": 100, "completion_tokens": 10,
                                                 "completion_tokens_details": {"reasoning_tokens": 5}}})
    s.append("user/message", {"text": "Point d'étape (Walter) : …", "turn": 1, "source": {"kind": "walter-budget"}})
    s.append("turn/end", {"turn": 1, "reason": {"kind": "completed"}})
    out = asyncio.run(door.op({"version": 1, "op": "session.decisions", "session_id": sid}))
    t = out["turns"][0]
    assert t["message"].startswith("passe en L3") and t["decision"]["tier_by"] == "named"
    assert t["decision"]["model_level"] == "L3" and "thread" not in t["decision"]
    assert t["calls"] == [{"route": "claude-pro/claude-opus-5-5", "poste": "general/L3", "effort": "xhigh", "calls": 2,
                           "ms": 2000, "tokens_in": 200, "tokens_out": 20, "reasoning_tokens": 10}]
    assert t["checkpoint"].startswith("Point d'étape") and t["status"]


def test_the_checkpoint_is_no_longer_a_conversation_notice():
    ev = {"type": "user/message", "seq": 1, "time": 1, "data": {"text": "Point d'étape", "source": {"kind": "walter-budget"}}}
    assert api.to_client_event(ev, rich=True) is None


def test_a_tier_is_pinned_by_the_owner_or_his_words_and_unpinned(engine, tmp_path):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    a = door.agent(door.row(sid))
    r = asyncio.run(door.op({"version": 1, "op": "session.level", "session_id": sid, "level": "L3"}))
    assert r["level"] == "L3" and a.meta["level"] == "L3" and a.requested() == {"pinned_level": "L3"}
    asyncio.run(door.op({"version": 1, "op": "session.level", "session_id": sid, "level": None}))
    assert a.meta["level"] is None and a.requested() is None
    with pytest.raises(api.ApiError):
        asyncio.run(door.op({"version": 1, "op": "session.level", "session_id": sid, "level": "L9"}))
    engine.pin_level(a, "L2", by="asked")                 # the decision read « une gamme supérieure »
    assert door.row(sid)["level"] == "L2" and a.meta["level"] == "L2"
    engine.pin_level(a, None, by="named")                 # « repasse en auto »
    assert "level" not in door.row(sid) and a.meta["level"] is None


def test_the_last_exchange_carries_its_tier_to_a_short_reply(engine):
    a = engine.create(cwd="/w", door="web", principal={"kind": "test", "id": "e2e"})
    s = a.session
    s.append("turn/start", {"turn": 1, "trigger": "request"})
    s.append("user/message", {"text": "lance le rendu ?", "turn": 1, "source": {"kind": "user"}})
    s.append("user/message", {"text": "[ctx]", "turn": 1, "source": {"kind": "walter-intake", "thread": "task:x",
                                                                     "model_level": "L3"}})
    s.append("assistant/message", {"text": "60 crédits, je lance ?", "turn": 1, "step": 0})
    s.append("turn/end", {"turn": 1, "reason": {"kind": "completed"}})
    ex = engine._last_exchange(a)
    assert ex["model_level"] == "L3" and ex["thread_id"] == "task:x"


def test_turn_end_carries_what_served_it_to_the_reply_footer(engine):
    a = engine.create(cwd="/w", door="web", principal={"kind": "test", "id": "e2e"})
    s = a.session
    s.append("turn/start", {"turn": 1, "trigger": "request"})
    s.append("assistant/message", {"turn": 1, "step": 1, "text": "Bonjour", "route": "claude-pro/claude-opus-5-5",
                                   "poste": "general/L3", "reasoning_effort": "xhigh"})
    a.plan = {"model_level": "L3", "tier_by": "named"}
    served = engine._served(a, 1)
    assert served == {"level": "L3", "tier_by": "named", "model": "claude-pro/claude-opus-5-5", "effort": "xhigh"}
    ev = api.to_client_event({"type": "turn/end", "seq": 9, "time": 5, "data": {"turn": 1, "reason": {"kind": "completed"},
                                                                                "ms": 83000, **served}}, rich=True)
    assert ev["level"] == "L3" and ev["ms"] == 83000 and ev["effort"] == "xhigh"
    plain = api.to_client_event({"type": "turn/end", "seq": 9, "time": 5, "data": {"turn": 1, "ms": 1, **served}})
    assert "level" not in plain and "ms" not in plain              # the API stream keeps the contract's vocabulary


def test_fork_under_a_reply_copies_the_conversation_up_to_that_turn(engine, tmp_path):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    s = door.agent(door.row(sid)).session
    for n in (1, 2):
        s.append("turn/start", {"turn": n, "trigger": "request"})
        s.append("user/message", {"text": f"question {n}", "turn": n, "source": {"kind": "user"}})
        s.append("assistant/message", {"turn": n, "step": 0, "text": f"réponse {n}"})
        s.append("turn/end", {"turn": n, "reason": {"kind": "completed"}})
    r = asyncio.run(door.op({"version": 1, "op": "session.fork", "session_id": sid, "until_turn": 1}))
    texts = [e["data"].get("text") for e in door.agent(door.row(r["session_id"])).session.events if e["data"].get("text")]
    assert "réponse 1" in texts and "question 2" not in texts and "réponse 2" not in texts
    with pytest.raises(api.ApiError):
        asyncio.run(door.op({"version": 1, "op": "session.fork", "session_id": sid, "until_turn": 7}))
