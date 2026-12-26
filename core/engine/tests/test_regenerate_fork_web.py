"""« Régénérer » under the last reply and the fork towards GPT web with the whole conversation (owner 2026-12-10). Offline."""
import asyncio
import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walter_engine import api, journal  # noqa: E402

from test_decisions_pane import _open, engine  # noqa: E402,F401


def _turns(s, n, web=False):
    for t in range(1, n + 1):
        s.append("turn/start", {"turn": t, "trigger": "request"})
        s.append("user/message", {"text": f"question {t}", "turn": t,
                                  "source": {"kind": "user", **({"route": "gpt-web"} if web else {})}})
        s.append("user/message", {"text": "<walter-context>pack</walter-context>", "turn": t, "source": {"kind": "walter-intake"}})
        s.append("assistant/message", {"turn": t, "step": 1, "text": "je regarde", "tool_calls": [{"id": f"c{t}", "name": "python"}]})
        s.append("tool/result", {"turn": t, "callId": f"c{t}", "content": "sortie"})
        s.append("assistant/message", {"turn": t, "step": 2, "text": f"réponse {t}", **({"via": "gpt-web"} if web else {})})
        s.append("turn/end", {"turn": t, "reason": {"kind": "completed"}})


def test_a_superseded_turn_leaves_the_model_history_and_the_thread(engine, tmp_path):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    s = door.agent(door.row(sid)).session
    _turns(s, 2)
    s.append("turn/superseded", {"turn": 2, "by": "owner"})
    seen = [m.get("content") for _, m in journal.surface(s)]
    assert "réponse 1" in seen and "réponse 2" not in seen and "question 2" not in seen
    h = door.history({"session_id": sid})["events"]
    texts = [e.get("text") for e in h]
    assert "réponse 1" in texts and "réponse 2" not in texts and "question 2" not in texts
    assert any(e["type"] == "turn.superseded" and e["turn"] == 2 for e in h)
    assert engine._last_exchange(door.agent(door.row(sid)))["answer"] == "réponse 1"


def test_regenerate_marks_the_last_turn_and_asks_his_words_again(engine, tmp_path, monkeypatch):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    a = door.agent(door.row(sid))
    _turns(a.session, 2)
    asked = []
    monkeypatch.setattr(engine, "submit", lambda ag, text, **k: asked.append((text, k)) or {"replayed": False})
    with pytest.raises(api.ApiError):
        asyncio.run(door.op({"version": 1, "op": "turn.regenerate", "session_id": sid, "turn": 1}))   # not the last
    r = asyncio.run(door.op({"version": 1, "op": "turn.regenerate", "session_id": sid, "turn": 2}))
    assert r["superseded"] == 2 and asked[0][0] == "question 2" and asked[0][1]["source"]["regenerated"] == 2
    assert a.session.events[-1]["type"] == "turn/superseded"
    with pytest.raises(api.ApiError):          # already superseded, no new turn ended yet
        asyncio.run(door.op({"version": 1, "op": "turn.regenerate", "session_id": sid}))


def test_a_gpt_web_reply_is_not_regenerated_here(engine, tmp_path):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    _turns(door.agent(door.row(sid)).session, 1, web=True)
    with pytest.raises(api.ApiError) as e:
        asyncio.run(door.op({"version": 1, "op": "turn.regenerate", "session_id": sid}))
    assert e.value.code == "gpt_web"


def test_a_fork_sends_chatgpt_the_conversation_it_has_not_seen(engine, tmp_path):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    _turns(door.agent(door.row(sid)).session, 2)
    assert engine._web_unseen(door.agent(door.row(sid))) == ""          # not a fork: ChatGPT gets his words only
    f = asyncio.run(door.op({"version": 1, "op": "session.fork", "session_id": sid}))
    b = door.agent(door.row(f["session_id"]))
    md = engine._web_unseen(b)
    assert "question 1" in md and "réponse 2" in md and "walter-context" not in md and "je regarde" not in md
    assert md.index("question 1") < md.index("réponse 1") < md.index("question 2")
    b.session.append("turn/start", {"turn": 3, "trigger": "request"})
    b.session.append("assistant/message", {"turn": 3, "step": 0, "text": "ok", "via": "gpt-web"})
    assert engine._web_unseen(b) == ""                                   # ChatGPT answered here: it has it


def test_the_first_gpt_web_message_after_a_fork_carries_the_transcript(engine, tmp_path, monkeypatch):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    _turns(door.agent(door.row(sid)).session, 1)
    b = door.agent(door.row(asyncio.run(door.op({"version": 1, "op": "session.fork", "session_id": sid}))["session_id"]))
    sent = {}

    class Stop(Exception):
        pass

    class Http:
        def stream(self, method, url, json=None, **k):
            sent.update(json)
            raise Stop

    monkeypatch.setattr(engine.llm, "http", Http())
    monkeypatch.setattr(engine.llm, "token", lambda: "t")
    status, _, _ = asyncio.run(engine._web_turn(b, 2, "et maintenant ?", [{"request_id": "r1", "source": {"route": "gpt-web"}}]))
    assert status == "error"                   # the fake door stopped right after reading what was sent
    assert sent["message"].endswith("et maintenant ?") and "conversation.md" in sent["message"]
    assert sent["files"][0]["name"] == "conversation.md"
    assert "question 1" in base64.b64decode(sent["files"][0]["data"]).decode()
