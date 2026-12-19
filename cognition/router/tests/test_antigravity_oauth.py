"""Antigravity OAuth transport (16/12/2026): model id + level, request wrapping, transport switch."""
import importlib.util

import pytest

from walter_router import paths

spec = importlib.util.spec_from_file_location("antigravity_oauth", paths.ROOT / "llm/antigravity_oauth.py")
oauth = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oauth)

VERIFIED = ["gemini-4-neon-low", "gemini-4-neon-medium", "gemini-4-neon-high", "gemini-4-neon-xhigh"]


def test_switch_takes_only_gemini_models_when_oauth_is_chosen():
    assert oauth.serves({"model": "gemini-4-neon"}, {"transport": "oauth"})
    assert not oauth.serves({"model": "gemini-4-neon"}, {})                    # default stays the CLI
    assert not oauth.serves({"model": "claude-opus-5-5"}, {"transport": "oauth"})


@pytest.mark.parametrize("effort,wire", [("low", "gemini-4-neon-low"), ("high", "gemini-4-neon-high"),
                                         ("max", "gemini-4-neon-xhigh"), (None, "gemini-4-neon-high"),
                                         ("minimal", "gemini-4-neon-low")])
def test_reasoning_level_lands_in_the_model_id(effort, wire):
    assert oauth.wire_model("gemini-4-neon", effort, VERIFIED) == wire


def test_unverified_model_is_refused():
    with pytest.raises(ValueError):
        oauth.wire_model("gemini-9-unknown", "high", VERIFIED)


def test_wrap_carries_the_level_and_the_service_envelope():
    body = oauth._wrap("gemini-4-neon-xhigh", {
        "contents": [{"role": "user", "parts": [{"text": "x"}]}], "system_instruction": {"parts": [{"text": "s"}]},
        "tools": [{"functionDeclarations": [{"name": "f"}]}],
        "generationConfig": {"thinkingConfig": {"thinkingBudget": 1024}, "maxOutputTokens": 10}})
    assert body["project"] == "aicode-consumers" and body["model"] == "gemini-4-neon-xhigh"
    assert body["userAgent"] == "antigravity" and body["requestType"] == "agent"
    assert body["requestId"].startswith("agent/")
    req = body["request"]
    assert req["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "XHIGH", "includeThoughts": True}
    assert req["generationConfig"]["maxOutputTokens"] == 10
    assert "systemInstruction" in req and "system_instruction" not in req
    assert req["tools"][0]["functionDeclarations"][0]["name"] == "f"


def test_litellm_call_goes_to_the_loopback_bridge_without_reasoning_effort():
    kw = oauth.litellm_kwargs({"model": "gemini-4-neon", "reasoning": "medium"},
                              {"messages": [], "reasoning_effort": "high", "stream": True},
                              {"verified_models": VERIFIED, "cli": "/nonexistent"})
    assert kw["model"] == "gemini/gemini-4-neon-high" and "reasoning_effort" not in kw
    assert kw["api_base"].startswith("http://127.0.0.1:") and kw["api_key"] and kw["stream"] is True
