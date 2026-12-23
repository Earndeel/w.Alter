"""Public client of conversational capabilities (Browse owns recipes and web interactions).

In-process and stdlib only: callers (the Walter Router gateway, tests, runtimes) import this
module instead of launching a process. Recipes live in the Browse registry (ProfileIndex,
``implementation.kind == "conversation"``); see runtime/conversation.py.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_RUNTIME = str(Path(__file__).resolve().parents[1] / "runtime")


def _runtime():
    if _RUNTIME not in sys.path:
        sys.path.append(_RUNTIME)       # appended: never shadows the caller's own modules
    import conversation
    return conversation


def converse(host: str | None, capability: str, message: str, **options: Any) -> dict[str, Any]:
    """Send ``message`` in a conversation; returns the normalized result (ok, status, reply, conversation,
    request_id, url, mode, recipe_version, transport, timings, error). Never raises for service errors."""
    return _runtime().send(host, capability, message, **options)


def cancel(host: str, capability: str, **options: Any) -> bool:
    return _runtime().cancel(host, capability, **options)


def close(host: str, capability: str, **options: Any) -> bool:
    return _runtime().close(host, capability, **options)


def entity(host: str, capability: str, name: str, **options: Any) -> dict[str, Any]:
    """The service's side panel for an underlined element of a reply (ChatGPT, 2026-11-30): {ok, panel, files,
    name, category, message_id, error}. Never raises for service errors."""
    return _runtime().entity(host, capability, name, **options)


def transcribe(host: str, capability: str, audio: bytes | None, **options: Any) -> dict[str, Any]:
    """The service's own transcription of one recording (ChatGPT dictation, 2026-12-14): {ok, text, service_ms,
    error}; ``audio=None`` warms the logged-in light tab. Never raises for service errors."""
    return _runtime().transcribe(host, capability, audio, **options)


def _dot():
    _runtime()
    import dot
    return dot


def dot(op: str, **options: Any) -> dict[str, Any]:
    """Dot, the owner's persistent ChatGPT agent (2026-12-14): op info | messages | file | send | answer (see
    runtime/dot.py). Never raises for service errors."""
    fn = {"info": "info", "messages": "messages", "file": "file", "send": "send", "answer": "answer"}.get(op)
    if fn is None:
        return {"ok": False, "error": "unknown_op"}
    return getattr(_dot(), fn)(**options)
