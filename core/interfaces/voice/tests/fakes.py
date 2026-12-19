"""Test doubles of the voice door's three neighbours: the speech-to-speech session (walter-llm realtime), the Engine
API and the owner's notifications. Telegram's double is `walter_voice.transport.FakeTransport`."""
from __future__ import annotations

import asyncio

from walter_voice.clients import EngineError, RealtimeError

OWNER = 1146774717


class FakeRealtime:
    instances: list["FakeRealtime"] = []

    def __init__(self, fail: str | None = None):
        self.fail = fail
        self.spec = None
        self.audio_in = 0
        self.texts: list[str] = []
        self.results: list[dict] = []
        self.closed = False
        self.q: asyncio.Queue = asyncio.Queue()
        FakeRealtime.instances.append(self)

    async def open(self, spec, timeout=20):
        if self.fail:
            raise RealtimeError(self.fail, "test")
        self.spec = spec
        return {"type": "session.ready", "model_id": "s2s-test", "provider": "test", "in_rate": 16000, "out_rate": 24000}

    async def audio(self, pcm):
        self.audio_in += len(pcm)

    async def send(self, ev):
        pass

    async def tool_result(self, call_id, name, output, scheduling="when_idle"):
        self.results.append({"call_id": call_id, "name": name, "output": output, "scheduling": scheduling})

    async def text(self, text):
        self.texts.append(text)

    async def events(self):
        while True:
            item = await self.q.get()
            if item is None:
                return
            yield item

    async def close(self):
        self.closed = True
        self.q.put_nowait(None)

    # the model's side
    def say(self, pcm24: bytes):
        self.q.put_nowait(("audio", pcm24))

    def event(self, **ev):
        self.q.put_nowait(("event", ev))


class FakeEngine:
    def __init__(self, ask_delay: float = 0.0, ask_text: str = "C'est fait."):
        self.records: list[dict] = []
        self.asks: list[dict] = []
        self.cancels: list[str] = []
        self.ask_delay, self.ask_text = ask_delay, ask_text
        self.closed = False

    async def owner_session(self, account, chat):
        return f"telegram/{account}/chat-{chat}"

    async def history(self, sid, limit):
        return [{"role": "user", "text": "Bonjour Walter"}, {"role": "assistant", "text": "Bonjour Monsieur"}]

    async def record(self, sid, key, lines, model):
        self.records.append({"sid": sid, "key": key, "lines": lines, "model": model})
        return {"accepted": True}

    async def ask(self, sid, key, text, wait_s):
        self.asks.append({"sid": sid, "key": key, "text": text})
        await asyncio.sleep(self.ask_delay)
        return {"accepted": True, "request_id": key,
                "result": {"done": True, "status": "ok", "text": self.ask_text}}

    async def result(self, sid, rid, wait_s):
        return {"result": {"done": True, "status": "ok", "text": self.ask_text}}

    async def cancel(self, sid, reason):
        self.cancels.append(reason)
        if len(self.cancels) > 1:
            raise EngineError(409, "not_running")
        return {"accepted": True}

    async def close(self):
        self.closed = True


async def fake_context(engine, sid, *, direction, reason, history_n, instance_root):
    return "SOUL + règles d'appel", await engine.history(sid, history_n)


def cfg(tmp_path, **voice):
    return {"voice": {"enabled": True, "state": str(tmp_path / "state"), "api_id": 1, "grant": "g", "reader": "voice",
                      "control": "127.0.0.1:0", **voice},
            "owner": {"ids": [OWNER], "account": "monsieur", "chat": OWNER},
            "policy": {"answer_owner": True, "allow_owner_request": True, "allow_scheduled": True,
                       "allow_autonomous": False, "allow_third_parties": False, "quiet_start": "22:30",
                       "quiet_end": "07:30", "timezone": "UTC", "max_per_hour": 3, "max_per_day": 10, "max_ignored": 2},
            "call": {"ring_timeout_s": 5, "answer_delay_s": 0.0, "max_minutes": 1, "idle_hangup_s": 120,
                     "voice": "Charon", "vad_silence_ms": 500, "vad_prefix_ms": 100, "history_messages": 4,
                     "record_every": 2},
            "llm": {}, "engine": {}, "login": {"listen": "127.0.0.1:0", "expires_min": 1}}
