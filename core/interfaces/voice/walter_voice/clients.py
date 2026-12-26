"""The voice door's two clients, both loopback with their own agent tokens:

- `Realtime`: walter-llm's `/v1/realtime` (Walter Realtime v1) — the speech-to-speech model is the Router's choice
  for the poste `speech_to_speech`; this door never names a model or a provider and never holds a provider key.
- `Engine`: the Engine API — the owner's Telegram conversation (the call continues it), `turn.record` for what was
  said, `turn.submit` (via voice) for what Walter is asked to do, `session.history` for the call's opening context.
"""
from __future__ import annotations

import asyncio
import json
import time

import aiohttp
import websockets


class RealtimeError(Exception):
    def __init__(self, code: str, detail: str = "", fatal: bool = True):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail, self.fatal = code, detail, fatal


class Realtime:
    def __init__(self, url: str, token: str, *, connect=None):
        self.url, self.token = url, token
        self._connect = connect or (lambda url, headers: websockets.connect(url, additional_headers=headers,
                                                                            max_size=None, ping_interval=20,
                                                                            open_timeout=15))
        self.ws = None
        self.ready: dict = {}

    async def open(self, spec: dict, timeout: float = 20) -> dict:
        self.ws = await self._connect(self.url, {"Authorization": f"Bearer {self.token}"})
        await self.ws.send(json.dumps({"type": "session.start", **spec}))
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise RealtimeError("setup_timeout")
            msg = await asyncio.wait_for(self.ws.recv(), left)
            if isinstance(msg, bytes):
                continue
            ev = json.loads(msg)
            if ev.get("type") == "session.ready":
                self.ready = ev
                return ev
            if ev.get("type") == "error":
                raise RealtimeError(str(ev.get("code") or "error"), str(ev.get("detail") or ""), bool(ev.get("fatal", True)))

    async def audio(self, pcm16k: bytes) -> None:
        await self.ws.send(pcm16k)

    async def send(self, ev: dict) -> None:
        await self.ws.send(json.dumps(ev, ensure_ascii=False))

    async def tool_result(self, call_id: str, name: str, output, scheduling: str = "when_idle") -> None:
        await self.send({"type": "tool.result", "call_id": call_id, "name": name, "output": output,
                         "scheduling": scheduling})

    async def text(self, text: str) -> None:
        await self.send({"type": "text", "text": text})

    async def events(self):
        """(kind, value): ("audio", bytes) or ("event", dict) until the session closes."""
        try:
            async for msg in self.ws:
                if isinstance(msg, bytes):
                    yield "audio", msg
                else:
                    yield "event", json.loads(msg)
        except websockets.ConnectionClosed:
            return

    async def close(self) -> None:
        if self.ws is not None:
            try:
                await self.send({"type": "session.end"})
            except Exception:  # noqa: BLE001
                pass
            try:
                await self.ws.close()
            except Exception:  # noqa: BLE001
                pass
            self.ws = None


class EngineError(Exception):
    def __init__(self, status: int, code: str, detail: str = ""):
        super().__init__(f"{status} {code}")
        self.status, self.code, self.detail = status, code, detail


class Engine:
    def __init__(self, base: str, token: str, *, session=None):
        self.base, self.token = base.rstrip("/"), token
        self._session = session

    async def _http(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=10))
        return self._session

    async def op(self, body: dict, timeout: float = 60) -> dict:
        s = await self._http()
        async with s.post(self.base + "/v1", json={"version": 1, **body}, timeout=aiohttp.ClientTimeout(total=timeout),
                          headers={"Authorization": f"Bearer {self.token}"}) as r:
            try:
                data = await r.json(content_type=None)
            except (ValueError, aiohttp.ContentTypeError):
                data = {}
            if r.status >= 400:
                raise EngineError(r.status, str(data.get("error") or "error"), str(data.get("detail") or ""))
            return data

    async def owner_session(self, account: str, chat: int) -> str:
        """The owner's current Telegram conversation with Walter (the bot opens `chat-<id>`, then `chat-<id>-<n>`
        after « /nouveau »): the most recent one. The call opens it if he never wrote to the bot."""
        rows = (await self.op({"op": "session.list", "interface": "telegram", "account": account})).get("sessions") or []
        prefix = f"telegram/{account}/chat-{chat}"
        mine = [r for r in rows if r.get("session_id") == prefix or str(r.get("session_id", "")).startswith(prefix + "-")]
        if mine:
            def rank(r):
                sid = r["session_id"]
                n = int(sid.rsplit("-", 1)[1]) if sid != prefix and sid.rsplit("-", 1)[1].isdigit() else 0
                return (n, r.get("created_at") or "")
            return max(mine, key=rank)["session_id"]
        r = await self.op({"op": "session.open", "interface": "telegram", "conversation": f"chat-{chat}",
                           "principal": {"kind": "owner", "id": account}, "mode": "interactive"})
        return r["session_id"]

    async def history(self, session_id: str, limit: int) -> list[dict]:
        r = await self.op({"op": "session.history", "session_id": session_id, "limit": max(limit * 4, 40)})
        out = []
        for ev in r.get("events") or []:
            if ev.get("type") in ("message.user", "message.assistant") and (ev.get("text") or "").strip():
                out.append({"role": "user" if ev["type"] == "message.user" else "assistant", "text": ev["text"].strip(),
                            "via": ev.get("via")})
        return out[-limit:]

    async def record(self, session_id: str, key: str, lines: list[dict], model: str | None) -> dict:
        return await self.op({"op": "turn.record", "session_id": session_id, "idempotency_key": key, "via": "voice",
                              "lines": lines, **({"model": model} if model else {})})

    async def ask(self, session_id: str, key: str, text: str, wait_s: float) -> dict:
        """A request Walter is asked during the call: a real turn of the owner's conversation (Soul, memory, tools,
        skills, sub-agents), its written answer reaches the Telegram chat; returns the result if it ends within
        `wait_s`, else {pending: True} (it keeps running; `result` follows it)."""
        r = await self.op({"op": "turn.submit", "session_id": session_id, "idempotency_key": key, "channel": "owner",
                           "via": "voice", "message": {"text": text}, "wait_ms": int(wait_s * 1000)},
                          timeout=wait_s + 30)
        return r

    async def result(self, session_id: str, request_id: str, wait_s: float) -> dict:
        return await self.op({"op": "turn.result", "session_id": session_id, "request_id": request_id,
                              "wait_ms": int(wait_s * 1000)}, timeout=wait_s + 30)

    async def cancel(self, session_id: str, reason: str) -> dict:
        return await self.op({"op": "turn.cancel", "session_id": session_id, "reason": reason[:200]})

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
