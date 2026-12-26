"""Codex (ChatGPT subscription) transport details owned by walter-llm, offline."""
import ast
import json
import uuid
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "llm" / "gateway.py"


def _functions(*names):
    tree = ast.parse(SOURCE.read_text())
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {"json": json}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), ns)
    return ns


def test_cache_session_is_stable_per_conversation_or_prefix_and_hashed():
    f = _functions("codex_cache_session")["codex_cache_session"]
    body = {"messages": [{"role": "system", "content": "Extrais les faits."}, {"role": "user", "content": "a"}]}
    other = {"messages": [{"role": "system", "content": "Extrais les faits."}, {"role": "user", "content": "b"}]}
    a = f("walter-memory", "memory_extraction", body, {})
    assert a == f("walter-memory", "memory_extraction/L1", other, {})        # same caller and instructions
    assert a != f("walter-memory", "summarization", body, {})
    assert a != f("walter-memory", "memory_extraction",
                  {"messages": [{"role": "system", "content": "Autre consigne."}]}, {})
    s = f("dsh", "general", body, {"session_id": "dsh/vm/session-x"})
    assert s == f("dsh", "coding", other, {"session_id": "dsh/vm/session-x"})  # a conversation keeps its id
    assert "session-x" not in s and uuid.UUID(s)                              # never an internal identifier


def test_parallel_call_arguments_come_from_their_done_events():
    T = pytest.importorskip("litellm.completion_extras.litellm_responses_transformation.transformation")
    _functions("_install_codex_stream_arguments")["_install_codex_stream_arguments"]()
    it = T.OpenAiResponsesToChatCompletionStreamIterator(iter(()), sync_stream=True)
    events = []
    for i, (name, args) in enumerate((("weather", '{"city": "Paris"}'), ("clock", '{"tz": "Europe/Paris"}'))):
        call = {"type": "function_call", "id": f"fc_{i}", "call_id": f"call_{i}", "name": name, "arguments": ""}
        events += [{"type": "response.output_item.added", "output_index": i, "item": call},
                   {"type": "response.function_call_arguments.done", "output_index": i, "arguments": args},
                   {"type": "response.output_item.done", "output_index": i, "item": {**call, "arguments": args}}]
    single = {"type": "function_call", "id": "fc_9", "call_id": "call_9", "name": "weather", "arguments": ""}
    events += [{"type": "response.output_item.added", "output_index": 2, "item": single},
               {"type": "response.function_call_arguments.delta", "output_index": 2, "delta": '{"city":"Lyon"}'},
               {"type": "response.output_item.done", "output_index": 2, "item": {**single, "arguments": '{"city":"Lyon"}'}}]
    got = {}
    for ev in events:
        chunk = it.chunk_parser(ev)
        for tc in (chunk.choices[0].delta.tool_calls or []) if chunk.choices else []:
            fn = tc["function"] if isinstance(tc, dict) else tc.function
            args = fn["arguments"] if isinstance(fn, dict) else fn.arguments
            idx = tc["index"] if isinstance(tc, dict) else tc.index
            got[idx] = got.get(idx, "") + (args or "")
    assert got == {0: '{"city": "Paris"}', 1: '{"tz": "Europe/Paris"}', 2: '{"city":"Lyon"}'}   # streamed once only


BASE = "You are a coding agent."


def test_custom_instructions_open_the_input_as_a_developer_item_and_carry_the_cache_key():
    """2026-11-23 (payload lot 2): text after the required base instructions was never cached by the backend."""
    f = _functions("codex_cache_request")["codex_cache_request"]
    user = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "salut"}]}
    req = f({"instructions": BASE + "\n\nTu es W.Alter.", "input": [user], "tools": []}, "sess-1", BASE)
    assert req["instructions"] == BASE
    assert req["input"][0] == {"type": "message", "role": "developer",
                               "content": [{"type": "input_text", "text": "Tu es W.Alter."}]}
    assert req["input"][1] == user and req["prompt_cache_key"] == "sess-1"


def test_cache_request_leaves_what_it_cannot_or_must_not_move():
    f = _functions("codex_cache_request")["codex_cache_request"]
    only_base = f({"instructions": BASE, "input": []}, None, BASE)
    assert only_base == {"instructions": BASE, "input": []}                           # nothing to move, no session
    foreign = f({"instructions": "Autre texte.", "input": []}, "s", BASE)
    assert foreign["instructions"] == "Autre texte." and foreign["input"] == []        # not the expected shape
    off = f({"instructions": BASE + "\n\nX", "input": []}, "s", BASE,
            {"developer_instructions": False, "prompt_cache_key": False})
    assert off == {"instructions": BASE + "\n\nX", "input": []}                         # both switches off: as before


def test_litellm_codex_text_can_be_dropped_for_an_empty_instructions_field():
    """2026-11-25 (Monsieur): LiteLLM's Codex CLI text is ours, not the backend's; an empty field is accepted."""
    f = _functions("codex_cache_request")["codex_cache_request"]
    empty = {"base_instructions": "empty"}
    user = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "salut"}]}
    req = f({"instructions": BASE + "\n\nTu es W.Alter.", "input": [user]}, "s", BASE, empty)
    assert req["instructions"] == "" and req["input"][0]["content"][0]["text"] == "Tu es W.Alter."
    assert f({"instructions": BASE, "input": []}, None, BASE, empty)["instructions"] == ""     # no caller text
    alone = f({"instructions": BASE + "\n\nX", "input": []}, None, BASE, {**empty, "developer_instructions": False})
    assert alone["instructions"] == "X"                                  # the caller's text stays, without the base
    assert f({"instructions": "Autre texte.", "input": []}, None, BASE, empty)["instructions"] == "Autre texte."


def test_cache_key_names_only_the_part_every_session_shares():
    """2026-11-25: the engine marks its socle (and communication profile); a session's own lines never enter the key,
    whatever the socle's length (lot 3c s1: 9 % cached when they did)."""
    f = _functions("codex_cache_session")["codex_cache_session"]
    mark = {"cache_control": {"type": "ephemeral"}}

    def body(socle, lines):
        return {"messages": [{"role": "system", "content": [{"type": "text", "text": socle, **mark},
                                                            {"type": "text", "text": "Profil web.", **mark},
                                                            {"type": "text", "text": lines}]}]}
    short = "Tu es W.Alter."                                                     # far below 8 000 chars
    a = f("walter", "general", body(short, "Session A, 10:02"), {})
    assert a == f("walter", "general", body(short, "Session B, 17:40"), {})
    assert a != f("walter", "general", body(short + " Autre socle.", "Session A, 10:02"), {})
    unmarked = {"messages": [{"role": "system", "content": [{"type": "text", "text": short},
                                                            {"type": "text", "text": "Session A"}]}]}
    assert f("walter", "general", unmarked, {}) != f("walter", "general", {"messages": [
        {"role": "system", "content": [{"type": "text", "text": short}, {"type": "text", "text": "Session B"}]}]}, {})


def test_installed_transform_applies_to_litellm_chatgpt_requests():
    RT = pytest.importorskip("litellm.llms.chatgpt.responses.transformation")
    from litellm.llms.chatgpt.common_utils import get_chatgpt_default_instructions
    from litellm.types.router import GenericLiteLLMParams
    ns = _functions("codex_cache_request", "_install_codex_prompt_cache")
    ns["_CONF"] = {}
    ns["_install_codex_prompt_cache"]()
    ns["_install_codex_prompt_cache"]()                                                  # idempotent
    assert RT.ChatGPTResponsesAPIConfig.transform_responses_api_request._walter_cache
    cfg = RT.ChatGPTResponsesAPIConfig()
    req = cfg.transform_responses_api_request(
        "gpt-x", [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "a"}]}],
        {"instructions": "Tu es W.Alter."}, GenericLiteLLMParams(litellm_session_id="sess-2"), {})
    assert req["instructions"] == get_chatgpt_default_instructions()
    assert req["input"][0]["role"] == "developer" and req["prompt_cache_key"] == "sess-2"
    bare = cfg.transform_responses_api_request("gpt-x", [], {"instructions": "Tu es W.Alter."},
                                               GenericLiteLLMParams(), {})
    assert "prompt_cache_key" not in bare                                     # never LiteLLM's per-call fallback id


# ── one payload, two cache systems (2026-11-24) ──
def _layout():
    ns = _functions("anthropic_protocol", "_all_text_parts", "_unmarked", "_cache_marks", "_with_cache_mark", "cache_layout")
    ns["KIE_GPT"], ns["ANTHROPIC_MAX_MARKS"] = ("gpt-",), 4
    ns["_CONF"] = {}
    return ns


SOCLE = [{"type": "text", "text": "Tu es Walter.", "cache_control": {"type": "ephemeral"}},
         {"type": "text", "text": "## Environnement\n- Date : 2026-11-24 (UTC)"}]


def test_claude_routes_are_recognised_on_every_provider():
    f = _layout()["anthropic_protocol"]
    assert f({"provider": "claude-pro", "model": "claude-haiku-5-5"})
    assert f({"provider": "kie", "model": "claude-opus-5-5"}) and not f({"provider": "kie", "model": "gpt-6.2-sol"})
    assert f({"provider": "openrouter", "model": "anthropic/claude-opus-5.5"})
    assert not f({"provider": "openrouter", "model": "deepseek/deepseek-v4"}) and not f({"provider": "codex", "model": "gpt-6.2"})


def test_a_one_shot_claude_call_marks_its_system_only_a_conversation_also_its_last_message():
    f = _layout()["cache_layout"]
    claude = {"provider": "claude-pro", "model": "claude-haiku-5-5"}
    one = f(claude, {"messages": [{"role": "system", "content": "Règles"}, {"role": "user", "content": "x"}]})
    assert one["cache_control_injection_points"] == [{"location": "message", "role": "system"}]
    talk = f(claude, {"messages": [{"role": "system", "content": SOCLE}, {"role": "user", "content": "a"},
                                   {"role": "assistant", "content": "b"}, {"role": "user", "content": "c"}]})
    assert "cache_control_injection_points" not in talk                  # LiteLLM would drop them: written by us
    assert talk["messages"][-1] == {"role": "user", "content": "c", "cache_control": {"type": "ephemeral"}}
    tools = f(claude, {"messages": [{"role": "user", "content": "a"}], "tools": [{"type": "function"}]})
    assert {"location": "message", "index": -1} in tools["cache_control_injection_points"]
    assert talk["messages"][0]["content"] is SOCLE                       # the caller's socle marker is kept
    off = f(claude, {"messages": [{"role": "user", "content": "a"}]}, {"enabled": False})
    assert "cache_control_injection_points" not in off


def test_openai_protocols_get_back_the_exact_text_without_markers():
    f = _layout()["cache_layout"]
    body = {"messages": [{"role": "system", "content": SOCLE},
                         {"role": "user", "content": [{"type": "text", "text": "q", "cache_control": {"type": "ephemeral"}},
                                                      {"type": "image_url", "image_url": {"url": "data:x"}}]}],
            "cache_control_injection_points": [{"location": "message", "role": "system"}]}
    out = f({"provider": "codex", "model": "gpt-6.2-sol"}, dict(body))
    assert out["messages"][0] == {"role": "system", "content": "Tu es Walter.\n\n## Environnement\n- Date : 2026-11-24 (UTC)"}
    assert out["messages"][1]["content"] == [{"type": "text", "text": "q"}, {"type": "image_url", "image_url": {"url": "data:x"}}]
    assert "cache_control_injection_points" not in out
    assert SOCLE[0]["cache_control"]                                     # the caller's payload is not modified
    plain = {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]}
    assert f({"provider": "openrouter", "model": "deepseek/deepseek-v4"}, dict(plain))["messages"] is plain["messages"]


def test_the_codex_cache_key_of_two_blocks_is_the_key_of_their_marked_socle():
    """Until 2026-11-25 two blocks gave the key of their joined text; now only the marked socle names it (the
    session's own lines, here the date, stay out of the key)."""
    f = _functions("codex_cache_session")["codex_cache_session"]
    blocks = f("walter-engine", "general", {"messages": [{"role": "system", "content": SOCLE}]}, {})
    socle = SOCLE[0]["text"]
    assert blocks == f("walter-engine", "general", {"messages": [{"role": "system", "content": socle}]}, {})


# ── the conversation's marker on the real sending path (2026-12-18) ──
# From 24/11 to 18/12 no Claude conversation was cached past its socle (22 % read instead of 91 %): LiteLLM drops every
# configured injection point as soon as the caller marked anything (`_should_stand_down`), and the test of 24/11 called
# the hook directly, after that step. These send through `litellm.acompletion` to a local server and read the body sent.
def _sent_to_anthropic(messages, **extra):
    import asyncio
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    litellm = pytest.importorskip("litellm")
    bodies = []

    class Anthropic(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            out = json.dumps({"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                              "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
                              "usage": {"input_tokens": 1, "output_tokens": 1}}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    server = HTTPServer(("127.0.0.1", 0), Anthropic)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        kw = _layout()["cache_layout"]({"provider": "claude-pro", "model": "claude-opus-5-5"},
                                       {"messages": messages, **extra})
        asyncio.run(litellm.acompletion(model="anthropic/claude-opus-5-5", api_key="local", max_tokens=10,
                                        num_retries=0, api_base=f"http://127.0.0.1:{server.server_port}", **kw))
    finally:
        server.shutdown()
        server.server_close()
    return bodies[0]


def _marks(body):
    system = [i for i, b in enumerate(body["system"]) if b.get("cache_control")]
    talk = [(i, c["type"]) for i, m in enumerate(body["messages"]) if isinstance(m["content"], list)
            for c in m["content"] if c.get("cache_control")]
    return system, talk


TOOL = [{"type": "function", "function": {"name": "python", "description": "run",
                                          "parameters": {"type": "object", "properties": {"code": {"type": "string"}}}}}]
STEP = [{"role": "user", "content": "a"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "t1", "type": "function", "function": {
            "name": "python", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "t1", "content": "résultat"}]


@pytest.mark.parametrize("system, marked", [(SOCLE, [0]), ("Règles", [0])])
def test_a_conversation_is_cached_up_to_its_last_message_on_the_real_sending_path(system, marked):
    import copy
    messages = [{"role": "system", "content": copy.deepcopy(system)}, *copy.deepcopy(STEP)]
    before = copy.deepcopy(messages)
    assert _marks(_sent_to_anthropic(messages, tools=TOOL)) == (marked, [(2, "tool_result")])
    assert messages == before                                            # the caller's payload is not modified


def test_an_image_message_carries_the_marker_on_its_last_part_and_a_one_shot_call_none():
    import copy
    image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}}
    body = _sent_to_anthropic([{"role": "system", "content": copy.deepcopy(SOCLE)}, *copy.deepcopy(STEP),
                               {"role": "user", "content": [{"type": "text", "text": "vois"}, image]}], tools=TOOL)
    assert _marks(body)[1] == [(2, "image")]                             # tool result and image: one user message
    one = _sent_to_anthropic([{"role": "system", "content": copy.deepcopy(SOCLE)}, {"role": "user", "content": "x"}])
    assert _marks(one) == ([0], [])


def test_never_more_than_the_four_markers_anthropic_accepts():
    m = {"cache_control": {"type": "ephemeral"}}
    four = [{"type": "text", "text": str(i), **m} for i in range(4)]
    body = _sent_to_anthropic([{"role": "system", "content": four}, *STEP], tools=TOOL)
    assert _marks(body) == ([0, 1, 2, 3], [])
