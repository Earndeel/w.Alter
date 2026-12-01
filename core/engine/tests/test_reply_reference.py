"""Native replies and job origins (2026-12-01, Telegram native UX): a door's `message.reply_to` reaches Context as the
explicit previous exchange (never an instruction), and a job's result keeps the owner request it served so the door
can answer that very message. Offline."""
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


def _exchange(a, turn, rid, text, answer, thread=None):
    s = a.session
    s.append("turn/start", {"turn": turn, "request_id": rid, "trigger": "request"})
    s.append("user/message", {"text": text, "turn": turn, "source": {"kind": "user", "rpcId": rid}})
    if thread:
        s.append("user/message", {"text": "[context]", "turn": turn, "source": {"kind": "walter-intake", "thread": thread}})
    s.append("assistant/message", {"text": answer, "turn": turn, "step": 0})
    s.append("turn/end", {"turn": turn, "status": "ok", "reason": {"kind": "completed"}, "ms": 1})


def test_reply_ref_is_validated_and_bounded():
    assert api.reply_ref({}) is None
    r = api.reply_ref({"reply_to": {"request_id": "tg-1-00042", "role": "assistant", "quote": "  le devis  ",
                                    "excerpt": "x" * 5000, "turn": True, "extra": "ignored"}})
    assert r == {"request_id": "tg-1-00042", "role": "assistant", "quote": "le devis", "excerpt": "x" * 1500}
    assert api.reply_ref({"reply_to": {"turn": 3}}) == {"turn": 3}
    for bad in ("tg-1", {"quote": "only a quote"}, {"request_id": "short"}, {"turn": 0}):
        with pytest.raises(api.ApiError) as e:
            api.reply_ref({"reply_to": bad})
        assert e.value.code == "invalid_reply_to"


def test_a_reply_points_at_its_own_exchange_not_the_last_one(engine):
    a = engine.create(cwd="/w", door="telegram", principal={"kind": "test", "id": "e2e"})
    _exchange(a, 1, "tg-1-00010", "Le devis du plombier ?", "Il est à 840 €.", thread="th-plombier")
    _exchange(a, 2, "tg-1-00020", "Et la météo demain ?", "Pluie.", thread="th-meteo")
    assert engine._last_exchange(a)["thread_id"] == "th-meteo"
    ex = engine._exchange_of(a, {"request_id": "tg-1-00010", "quote": "840 €"})
    assert ex["message"] == "Le devis du plombier ?" and ex["answer"] == "Il est à 840 €."
    assert ex["thread_id"] == "th-plombier" and ex["explicit"] and ex["quote"] == "840 €"
    assert ex["age_s"] is not None
    assert engine._exchange_of(a, {"turn": 2})["thread_id"] == "th-meteo"


def test_a_reference_the_session_no_longer_holds_keeps_the_text_shown(engine):
    a = engine.create(cwd="/w", door="telegram", principal={"kind": "test", "id": "e2e"})
    ex = engine._exchange_of(a, {"request_id": "tg-1-99999", "role": "assistant", "excerpt": "Voici le résumé."})
    assert ex == {"message": "", "answer": "Voici le résumé.", "thread_id": None, "explicit": True, "age_s": None}
    assert engine._exchange_of(a, {"request_id": "tg-1-99999"}) is None


def test_a_job_keeps_the_request_it_served_and_its_notice_carries_it(engine):
    a = engine.create(cwd="/w", door="telegram", principal={"kind": "test", "id": "e2e"})
    child = engine.create(cwd="/w", door="telegram", principal={"kind": "test", "id": "e2e"},
                           parent=a.session.id)
    a.origin_request = "tg-1-00030"
    assert engine._origin_request(child.session.id) == "tg-1-00030"       # a sub-agent's job serves its root's request
    assert engine.jobs._origin(a.session.id, None) == {"origin": "tg-1-00030"}
    assert engine.jobs._origin(a.session.id, {"origin": "kept"}) == {"origin": "kept"}
    a.origin_request = None
    assert engine.jobs._origin(a.session.id, {"k": 1}) == {"k": 1}
    engine._ensure = lambda ag: None  # noqa: E731 — no real wake-up turn here
    engine.notice(a, "job done", "job", origin="tg-1-00030")
    item = a.inbox[-1]
    assert item["source"] == {"kind": "job", "origin": "tg-1-00030"}


def test_turn_started_names_its_request_and_origin():
    ev = api.to_client_event({"type": "turn/start", "seq": 3, "time": 1,
                              "data": {"turn": 4, "trigger": "wake", "request_id": None, "origin": "tg-1-00030"}})
    assert ev["origin_request_id"] == "tg-1-00030" and "request_id" not in ev
    ev = api.to_client_event({"type": "turn/start", "seq": 3, "time": 1,
                              "data": {"turn": 5, "trigger": "request", "request_id": "tg-1-00040"}})
    assert ev["request_id"] == "tg-1-00040" and "origin_request_id" not in ev


def test_the_api_carries_reply_to_into_the_request_source(engine, tmp_path, monkeypatch):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    seen = []

    async def fake_turn(ag, items, trigger=None):
        seen.extend(items)
    monkeypatch.setattr(engine, "_turn", fake_turn)

    async def go():
        o = await door.op({"version": 1, "op": "session.open", "interface": "telegram", "conversation": "chat-1",
                           "principal": {"kind": "test", "id": "e2e"}})
        sid = o["session_id"]
        base = {"version": 1, "op": "turn.submit", "session_id": sid}
        with pytest.raises(api.ApiError) as e:
            await door.op({**base, "idempotency_key": "k-00000002", "message": {"text": "x", "reply_to": "bad"}})
        assert e.value.code == "invalid_reply_to"
        # a refused reference never burns the key: the same key is accepted once corrected
        await door.op({**base, "idempotency_key": "k-00000002",
                       "message": {"text": "oui", "reply_to": {"request_id": "tg-1-00010", "quote": "840 €"}}})
        for a in list(engine.agents.values()):
            if a.task:
                await a.task
    asyncio.run(go())
    assert seen and seen[0]["source"]["reply_to"] == {"request_id": "tg-1-00010", "quote": "840 €"}
