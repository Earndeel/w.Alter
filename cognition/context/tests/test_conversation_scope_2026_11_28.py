"""28/11/2026 (Monsieur): a portée can be recognised from the conversation the message carries on — Context hands
Memory the session's conversation only when the preflight says the message continues the exchange."""
from walter_context import retrieval
from walter_context.plan import ContextPlan, ThreadChoice


def _plan(act, new):
    return ContextPlan(turn_id="t", thread=ThreadChoice(id=None if new else "th-1", new=new), act=act, level="L2")


def test_the_conversation_is_given_only_when_the_message_continues_it():
    key = "walter_engine/portal/conv-1"
    assert retrieval.conversation_of(_plan("continue", False), key) == ("walter_engine", "conv-1")
    assert retrieval.conversation_of(_plan("new", True), key) is None
    assert retrieval.conversation_of(None, key) == ("walter_engine", "conv-1")    # prefetch: used once the plan says so
    assert retrieval.conversation_of(_plan("continue", False), None) is None
    assert retrieval.conversation_of(_plan("continue", False), "claude-code/vm/abc") == ("claude_code", "abc")
