"""A native reply (Telegram reply-to, 2026-12-01): the exchange the owner points at is the one the message answers,
whatever its age — a strong signal for Decision, never a bypass of it (a clear change of subject still wins)."""
from walter_context import preflight
from walter_context.preflight import Exchange, Request, _state, _thread_options, fast_path, recent


def old(explicit: bool, quote: str | None = None) -> Exchange:
    return Exchange(message="Que vaut Gemini 3 en qualité ?", answer="Très bon en raisonnement…", age_s=3 * 86400,
                    thread_id="th-gemini", explicit=explicit, quote=quote)


def test_recent_counts_an_explicit_reply_whatever_its_age():
    assert not recent(old(False), 7200)
    assert recent(old(True), 7200)
    assert not recent(None, 7200)


def test_short_reply_to_an_old_message_keeps_its_thread():
    assert fast_path(Request("t", "et la latence ?", previous=old(False))) is None      # 3 days: not a reply
    plan = fast_path(Request("t", "et la latence ?", previous=old(True)))
    assert plan is not None and plan.thread.id == "th-gemini" and plan.fast_path == "short_reply"


def test_the_replied_thread_is_named_as_such_and_the_quote_is_in_the_state():
    req = Request("t", "Et en termes de latence pour un agent vocal ?", previous=old(True, quote="raisonnement"),
                  candidates=[{"id": "th-gemini", "title": "Gemini"}, {"id": "th-client", "title": "Client Dupont"}])
    opts = _thread_options(req)
    assert "explicitly replies to" in opts["th-gemini"] and "explicitly" not in opts["th-client"]
    st = _state(req)["previous_exchange"]
    assert st["replied_to_explicitly"] is True and st["quoted_passage"] == "raisonnement"


def test_without_reference_nothing_changes():
    req = Request("t", "Et en termes de latence ?", previous=old(False),
                  candidates=[{"id": "th-gemini", "title": "Gemini"}])
    assert "explicitly" not in _thread_options(req)["th-gemini"]
    assert "replied_to_explicitly" not in _state(req)["previous_exchange"]
