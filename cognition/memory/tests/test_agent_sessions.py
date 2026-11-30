"""P8.2 parsers: Claude Code / Codex transcript lines → canonical events (pure, no database)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors"))
import agent_sessions as A  # noqa: E402

TS = "2026-10-02T10:00:00Z"


def test_claude_human_prompt_answer_and_tool():
    st = {}
    evs = A.parse_claude({"type": "user", "sessionId": "s1", "uuid": "u1", "timestamp": TS, "origin": {"kind": "human"},
                          "message": {"role": "user", "content": "Analyse la VM<system-reminder>secret ctx</system-reminder>"}}, 0, st)
    assert [e["event_type"] for e in evs] == ["conversation.started", "message.sent"]
    assert evs[1]["content"] == "Analyse la VM" and evs[1]["actor"]["is_self"]
    evs = A.parse_claude({"type": "assistant", "sessionId": "s1", "uuid": "a1", "timestamp": TS,
                          "message": {"model": "m", "content": [{"type": "thinking", "thinking": "hidden"},
                                                                 {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}},
                                                                 {"type": "text", "text": "Je regarde."}]}}, 1, st)
    assert [e["event_type"] for e in evs] == ["message.received"] and "hidden" not in evs[0]["content"]
    assert evs[0]["reply_to"] == "msg:u1"
    evs = A.parse_claude({"type": "user", "sessionId": "s1", "uuid": "r1", "timestamp": TS,
                          "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "OUTPUT", "is_error": True}]}}, 2, st)
    assert evs == [] and "pending" not in st                 # tool calls are walter_logs' (cleanup phase 2)


def test_claude_skips_injected_rows():
    st = {"started": ["s1"]}
    for d in ({"isMeta": True, "message": {"content": "<local-command-caveat>x"}},
              {"isCompactSummary": True, "message": {"content": "This session is being continued"}},
              {"message": {"content": "<command-name>/compact</command-name>"}},
              {"origin": {"kind": "task-notification"}, "message": {"content": "<task-notification>"}}):
        assert A.parse_claude({"type": "user", "sessionId": "s1", "uuid": "x", "timestamp": TS, **d}, 0, st) == []


def test_codex_exec_is_attributed_to_delegator():
    st = {}
    A.parse_codex({"type": "session_meta", "timestamp": TS, "payload": {"id": "c1", "originator": "codex_exec"}}, 0, st)
    evs = A.parse_codex({"type": "event_msg", "timestamp": TS, "payload": {"type": "user_message", "message": "fais X"}}, 10, st)
    assert evs[0]["actor"]["external_id"] == "delegator" and evs[0]["payload"]["automated"]
    A.parse_codex({"type": "response_item", "timestamp": TS, "payload": {"type": "function_call", "name": "shell",
                                                                         "arguments": "{\"cmd\": \"ls\"}", "call_id": "k"}}, 20, st)
    evs = A.parse_codex({"type": "response_item", "timestamp": TS, "payload": {"type": "function_call_output", "call_id": "k",
                                                                               "output": "x" * 50}}, 30, st)
    assert evs == []                                         # tool calls are walter_logs' (cleanup phase 2)


def test_no_connector_writes_observability_events():
    """Guard against reintroducing the copies: no parser emits tool.called / skill.used, whatever the line."""
    lines = {
        "claude": [{"type": "assistant", "sessionId": "s", "uuid": "a", "timestamp": TS, "message": {"content": [
                       {"type": "tool_use", "id": "t", "name": "Bash", "input": {}}]}},
                   {"type": "user", "sessionId": "s", "uuid": "r", "timestamp": TS, "message": {"content": [
                       {"type": "tool_result", "tool_use_id": "t", "content": "x"}]}}],
        "codex": [{"type": "session_meta", "payload": {"id": "c"}},
                  {"type": "response_item", "timestamp": TS, "payload": {"type": "function_call", "name": "shell",
                                                                         "arguments": "{}", "call_id": "k"}},
                  {"type": "response_item", "timestamp": TS, "payload": {"type": "function_call_output",
                                                                         "call_id": "k", "output": "x"}}],
        "dsh": [{"type": "session", "id": "d", "time": 1}, {"type": "tool/call", "time": 2, "data": {"callId": "k", "name": "bash"}},
                {"type": "tool/result", "time": 3, "data": {"message": {"toolCallId": "k", "content": "x"}}}],
    }
    for rt, ls in lines.items():
        st = {}
        out = [e for i, d in enumerate(ls) for e in A.PARSERS[rt](d, i, st)]
        assert not [e for e in out if e["event_type"] in ("tool.called", "skill.used")], rt
    src = (Path(__file__).resolve().parent.parent / "connectors").glob("*.py")
    assert not [p.name for p in src if '"tool.called"' in p.read_text() or '"skill.used"' in p.read_text()]


def test_codex_desktop_messages_reach_core_events():
    st = {}
    A.parse_codex({"type": "session_meta", "payload": {"id": "d1", "originator": "Codex Desktop"}}, 0, st)
    out = A.parse_codex({"type": "response_item", "timestamp": TS, "payload": {"type": "message", "role": "user",
                         "content": [{"type": "input_text", "text": "Calcule mon usage"}]}}, 1, st)
    assert [e["event_type"] for e in out] == ["message.sent"]
    out = A.parse_codex({"type": "response_item", "timestamp": TS, "payload": {"type": "message", "role": "assistant",
                         "content": [{"type": "output_text", "text": "Voici."}]}}, 2, st)
    assert out[0]["event_type"] == "message.received"
    assert A.parse_codex({"type": "event_msg", "timestamp": TS, "payload": {"type": "agent_message", "message": "Voici."}},
                         3, st) == []   # same answer, older duplicate channel


def test_walter_engine_owner_words_only():
    """17/11: Walter Engine's journals reach core.events for the owner's own conversations only (not a test account,
    a delegation or a sub-agent), and a conversation taken over from DSH adds only what the native engine wrote."""
    def run(header, lines):
        st = {}
        return [e for i, d in enumerate([header, *lines]) for e in A.PARSERS["walter"](d, i, st)]
    msgs = [{"type": "user/message", "seq": 5, "time": 1794540753078, "data": {"text": "bonjour", "source": {"kind": "user"}}},
            {"type": "user/message", "seq": 6, "time": 1794540753079, "data": {"text": "pack", "source": {"kind": "walter-intake"}}},
            {"type": "assistant/message", "seq": 7, "time": 1794540753080, "data": {"text": "Bonjour Monsieur", "model": "m"}}]
    owner = run({"type": "session", "id": "a", "created_at": 1794540753000, "principal": {"kind": "owner", "id": "monsieur"},
                 "door": "web"}, msgs)
    assert [e["event_type"] for e in owner] == ["conversation.started", "message.sent", "message.received"]
    assert owner[1]["source"] == "walter" and owner[1]["thread_id"] == "a" and owner[2]["reply_to"] == owner[1]["source_id"]
    assert run({"type": "session", "id": "b", "principal": {"kind": "test", "id": "e2e", "claimed": "owner"}}, msgs) == []
    assert run({"type": "session", "id": "c", "principal": {"kind": "machine", "id": "walter_run"}}, msgs) == []
    assert run({"type": "session", "id": "d", "depth": 1, "parent": "a", "principal": {"kind": "owner", "id": "owner"}}, msgs) == []
    taken = run({"type": "session", "id": "session-e", "seq_base": 6, "imported_from": "dsh",
                 "principal": {"kind": "owner", "id": "monsieur"}}, msgs)
    assert [e["event_type"] for e in taken] == ["message.received"] and taken[0]["thread_id"] == "session-e"


def test_walter_engine_call_lines_keep_his_words_not_the_relay():
    """2026-11-29 Telegram calls: the call's recorded lines are his words and Walter's (`via: voice`); the request the
    voice model relays for him is its own wording, never filed as his message."""
    st = {}
    A.parse_walter({"type": "session", "id": "k1", "door": "telegram", "principal": {"kind": "owner", "id": "monsieur"},
                    "created_at": 1794540753078}, 0, st)
    said = A.parse_walter({"type": "user/message", "seq": 2, "time": 1794540753079,
                           "data": {"text": "regarde mes mails", "source": {"kind": "user", "via": "voice"}}}, 1, st)
    heard = A.parse_walter({"type": "assistant/message", "seq": 3, "time": 1794540753080,
                            "data": {"text": "je regarde", "via": "voice", "model": "gemini-3-8-live"}}, 2, st)
    relay = A.parse_walter({"type": "user/message", "seq": 5, "time": 1794540753081,
                            "data": {"text": "Vérifie les mails non lus", "source": {"kind": "user", "via": "voice",
                                                                                 "relay": True, "rpcId": "r1"}}}, 3, st)
    assert said[0]["event_type"] == "message.sent" and said[0]["payload"]["via"] == "voice"
    assert heard[0]["event_type"] == "message.received" and heard[0]["payload"]["via"] == "voice"
    assert heard[0]["reply_to"] == said[0]["source_id"] and relay == []
