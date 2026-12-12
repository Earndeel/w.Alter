"""Telegram calls (2026-11-29): exchanges spoken during a call enter the owner's conversation as a recorded turn
(`turn.record`), never a model call; a request the voice model relays is marked `via`/`relay`. Offline."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walter_engine import api, journal  # noqa: E402

from test_native_engine import BUDGET, _settings  # noqa: E402

LINES = [{"role": "user", "text": "Tu peux regarder mes mails ?", "at": 1},
         {"role": "assistant", "text": "Je regarde tout de suite."}]


@pytest.fixture
def engine(tmp_path):
    from walter_engine import engine as E
    eng = E.Engine(_settings(tmp_path, budget=BUDGET))
    yield eng
    asyncio.run(eng.doors.close())
    asyncio.run(eng.llm.close())


def test_a_record_is_a_turn_with_no_model_and_both_voices(engine):
    a = engine.create(cwd="/w", door="telegram", principal={"kind": "test", "id": "e2e"})
    r = engine.record(a, LINES, key="call-1:0001", via="voice", model="gemini-3-8-live")
    assert r == {"replayed": False, "deferred": False}
    ev = a.session.events
    assert [e["type"] for e in ev] == ["turn/start", "user/message", "assistant/message", "turn/end"]
    assert ev[0]["data"]["trigger"] == "record" and ev[-1]["data"]["recorded"]
    assert ev[1]["data"]["source"] == {"kind": "user", "via": "voice", "at": 1}
    assert ev[2]["data"]["via"] == "voice" and ev[2]["data"]["model"] == "gemini-3-8-live"
    # the next turns see what was said by voice
    assert [m["role"] for _, m in journal.surface(a.session)] == ["user", "assistant"]
    # one key = one record, also after a reload of the journal
    assert engine.record(a, LINES, key="call-1:0001", via="voice")["replayed"]
    a.seen_requests = None
    assert engine.record(a, LINES, key="call-1:0001", via="voice")["replayed"]
    assert a.session.turns() == 1


def test_a_record_waits_for_the_running_turn_then_precedes_the_next(engine, monkeypatch):
    a = engine.create(cwd="/w", door="telegram", principal={"kind": "test", "id": "e2e"})
    order = []

    async def fake_turn(ag, items, trigger=None):
        order.append(("turn", items[0]["text"]))
        if items[0]["text"] == "premier":
            engine.record(ag, LINES, key="call-1:0002", via="voice")      # spoken while the turn runs
            assert ag.records and not [e for e in ag.session.events if e["data"].get("trigger") == "record"]
            engine.submit(ag, "second", request_id="r-second-0001")
            await asyncio.sleep(0)
    monkeypatch.setattr(engine, "_turn", fake_turn)

    async def go():
        engine.submit(a, "premier", request_id="r-first-00001")
        await a.task
    asyncio.run(go())
    assert order == [("turn", "premier"), ("turn", "second")]
    assert not a.records and a.session.events[0]["data"]["trigger"] == "record"


def test_client_events_mark_recorded_turns_and_voice_lines(engine):
    a = engine.create(cwd="/w", door="telegram", principal={"kind": "test", "id": "e2e"})
    engine.record(a, LINES, key="call-1:0003", via="voice")
    out = [api.to_client_event(e) for e in a.session.events]
    assert out[0]["type"] == "turn.started" and out[0]["recorded"] and out[0]["via"] == "voice"
    assert out[1]["type"] == "message.user" and out[1]["via"] == "voice"
    assert out[2]["type"] == "message.assistant" and out[2]["via"] == "voice"
    assert out[3]["type"] == "turn.ended" and out[3]["recorded"] and out[3]["status"] == "ok"
    plain = api.to_client_event({"type": "turn/start", "seq": 9, "time": 1, "data": {"turn": 2, "trigger": "request"}})
    assert "recorded" not in plain and "via" not in plain


def test_the_api_validates_records_and_relays(engine, tmp_path):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)

    async def go():
        o = await door.op({"version": 1, "op": "session.open", "interface": "telegram", "conversation": "chat-1",
                           "principal": {"kind": "test", "id": "e2e"}})
        sid = o["session_id"]
        base = {"version": 1, "op": "turn.record", "session_id": sid, "via": "voice"}
        for bad, code in (({"lines": LINES}, "idempotency_key_required"),
                          ({"idempotency_key": "k-00000001", "lines": []}, "invalid_lines"),
                          ({"idempotency_key": "k-00000001", "lines": [{"role": "system", "text": "x"}]}, "invalid_lines"),
                          ({"idempotency_key": "k-00000001", "lines": LINES, "via": "fax"}, "invalid_via")):
            with pytest.raises(api.ApiError) as e:
                await door.op({**base, **bad})
            assert e.value.code == code
        r = await door.op({**base, "idempotency_key": "k-00000001", "lines": LINES, "model": "gemini-3-8-live"})
        assert r["accepted"] and r["lines"] == 2 and not r.get("replayed")
        assert (await door.op({**base, "idempotency_key": "k-00000001", "lines": LINES}))["replayed"]
        with pytest.raises(api.ApiError) as e:
            await door.op({"version": 1, "op": "turn.queue", "session_id": sid, "message": {"text": "x"}, "via": "fax"})
        assert e.value.code == "invalid_via"
    asyncio.run(go())
