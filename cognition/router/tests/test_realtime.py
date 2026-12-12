"""walter-llm realtime sessions (llm/realtime.py): neutral protocol ⇄ Gemini Live, entirely offline (fake upstream)."""
import asyncio
import base64
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "llm"))
import realtime as rt  # noqa: E402

PICK = {"task": "speech_to_speech", "model_id": "gemini-3-8-live", "provider": "google-ai-studio",
        "route": {"paid": {"provider": "google-ai-studio", "offer_key": "google-ai-studio/gemini-3.8-live"}}}


class Msg(SimpleNamespace):
    pass


class FakeUpstream:
    """A provider WebSocket: scripted server messages per connection; records what the client sent."""

    def __init__(self, scripts, refuse=None):
        self.scripts, self.refuse = list(scripts), refuse
        self.sent, self.connections, self.headers = [], 0, []

    async def connect(self, url, headers):
        self.connections += 1
        self.headers.append(headers)
        script = self.scripts.pop(0) if self.scripts else []
        return FakeWS(self, script)


class FakeWS:
    def __init__(self, up, script):
        self.up, self.queue = up, asyncio.Queue()
        self.close_code, self._close_reason = None, ""
        self.script = script
        self.started = False

    async def send_str(self, s):
        d = json.loads(s)
        self.up.sent.append(d)
        if "setup" in d and not self.started:
            self.started = True
            if self.up.refuse:
                self.close_code, self._close_reason = 1011, self.up.refuse
                await self.queue.put(Msg(type=SimpleNamespace(name="CLOSE"), data=1011, extra=self.up.refuse))
                return
            await self.queue.put(Msg(type=SimpleNamespace(name="TEXT"), data=json.dumps({"setupComplete": {}})))
            for m in self.script:
                await self.queue.put(m if isinstance(m, Msg) else Msg(type=SimpleNamespace(name="TEXT"), data=json.dumps(m)))

    async def receive(self):
        return await self.queue.get()

    async def close(self):
        await self.queue.put(Msg(type=SimpleNamespace(name="CLOSED"), data=None))


class FakeClient:
    def __init__(self, inbound):
        self.inbound = asyncio.Queue()
        for m in inbound:
            self.inbound.put_nowait(m)
        self.events, self.audio = [], []

    async def receive(self):
        return await self.inbound.get()

    async def send_json(self, ev):
        self.events.append(ev)

    async def send_bytes(self, b):
        self.audio.append(b)


def audio_msg(pcm=b"\x01\x00" * 240):
    return {"serverContent": {"modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000",
                                                                      "data": base64.b64encode(pcm).decode()}}]}}}


def run(session, client, after=None, wait=0.3):
    async def go():
        task = asyncio.create_task(session.run())
        await asyncio.sleep(wait)
        if after:
            await after()
        await client.inbound.put(None)
        await asyncio.wait_for(task, 5)
    asyncio.run(go())


def session(up, client, logs, pick=PICK):
    return rt.Session(client, agent="voice", pick=lambda: pick, key=lambda env: "k-test", log=logs.append,
                      connect=up.connect)


START = ("text", json.dumps({"type": "session.start", "instructions": "Tu es Walter.", "voice": "Charon",
                             "tools": [{"name": "walter", "description": "d", "parameters": {"type": "object"}}],
                             "history": [{"role": "user", "text": "avant"}, {"role": "assistant", "text": "réponse"}],
                             "greeting": "[appel entrant]"}))


def test_setup_uses_router_model_and_neutral_events():
    up = FakeUpstream([[audio_msg(),
                        {"serverContent": {"outputTranscription": {"text": "Bonjour"}}},
                        {"serverContent": {"inputTranscription": {"text": "salut"}}},
                        {"voiceActivity": {"type": "ACTIVITY_START"}},
                        {"serverContent": {"interrupted": True}},
                        {"toolCall": {"functionCalls": [{"id": "c1", "name": "walter", "args": {"request": "x"}}]}},
                        {"serverContent": {"turnComplete": True, "interactionStatus": "IDLE"}},
                        {"usageMetadata": {"promptTokenCount": 10, "responseTokenCount": 5, "totalTokenCount": 15}}]])
    client, logs = FakeClient([START, ("bytes", b"\x00\x00" * 320)]), []
    run(session(up, client, logs), client)
    setup = up.sent[0]["setup"]
    assert setup["model"] == "models/gemini-3.8-live"
    assert up.headers[0] == {"x-goog-api-key": "k-test"}            # key in a header, never in the URL
    assert setup["tools"][0]["functionDeclarations"][0]["behavior"] == "NON_BLOCKING"
    assert setup["realtimeInputConfig"]["activityHandling"] == "START_OF_ACTIVITY_INTERRUPTS"
    assert "inputAudioTranscription" in setup and "outputAudioTranscription" in setup
    assert setup["historyConfig"] == {"initialHistoryInClientContent": True}
    history = [m for m in up.sent if "clientContent" in m][0]["clientContent"]["turns"]
    assert [t["role"] for t in history] == ["user", "model"]
    assert {"realtimeInput": {"text": "[appel entrant]"}} in up.sent
    audio_in = [m for m in up.sent if "audio" in (m.get("realtimeInput") or {})]
    assert audio_in and audio_in[0]["realtimeInput"]["audio"]["mimeType"] == "audio/pcm;rate=16000"
    kinds = [e["type"] for e in client.events]
    assert kinds[0] == "session.ready" and client.events[0]["model_id"] == "gemini-3-8-live"
    for k in ("transcript.out", "transcript.in", "speech.started", "interrupted", "tool.call", "turn.done", "usage"):
        assert k in kinds
    assert client.audio == [b"\x01\x00" * 240]
    assert logs[0]["kind"] == "realtime" and logs[0]["ok"] and logs[0]["usage"]["total_tokens"] == 15
    assert "Bonjour" not in json.dumps(logs)                          # no content in the journal


def test_tool_result_scheduling():
    up = FakeUpstream([[]])
    client, logs = FakeClient([START]), []

    async def after():
        await client.inbound.put(("text", json.dumps({"type": "tool.result", "call_id": "c1", "name": "walter",
                                                       "output": "fait", "scheduling": "when_idle"})))
        await asyncio.sleep(0.1)
    run(session(up, client, logs), client, after)
    tr = [m for m in up.sent if "toolResponse" in m][0]["toolResponse"]["functionResponses"][0]
    assert tr == {"id": "c1", "name": "walter", "response": {"result": "fait", "scheduling": "WHEN_IDLE"}}


def test_refused_route_falls_to_router_fallback_then_fails_cleanly():
    pick = {**PICK, "fallback_routes": [{"model_id": "other", "provider": "nobody", "offer_key": "nobody/x"}]}
    up = FakeUpstream([[]], refuse="Your prepayment credits are depleted.")
    client, logs = FakeClient([START]), []
    run(session(up, client, logs, pick), client)
    err = [e for e in client.events if e["type"] == "error"][0]
    assert err["code"] == "no_realtime_route" and err["fatal"]
    assert [a.get("error") or a.get("skipped") for a in err["attempts"]] == ["route_refused", "no_adapter"]
    assert not logs[0]["ok"]


def test_no_route_when_router_names_nothing():
    up = FakeUpstream([])
    client, logs = FakeClient([START]), []
    run(session(up, client, logs, {"task": "speech_to_speech", "route": {}}), client)
    assert [e for e in client.events if e["type"] == "error"][0]["code"] == "no_realtime_route"
    assert up.connections == 0


def test_go_away_resumes_with_handle_and_keeps_audio():
    first = [{"sessionResumptionUpdate": {"newHandle": "h1", "resumable": True}}, {"goAway": {"timeLeft": "5s"}}]
    up = FakeUpstream([first, [audio_msg()]])
    client, logs = FakeClient([START]), []

    async def after():
        await client.inbound.put(("bytes", b"\x02\x00" * 320))
        await asyncio.sleep(0.2)
    run(session(up, client, logs), client, after)
    assert up.connections == 2
    resumed = [m["setup"] for m in up.sent if "setup" in m][1]
    assert resumed["sessionResumption"] == {"handle": "h1"} and "historyConfig" not in resumed
    kinds = [e["type"] for e in client.events]
    assert "reconnecting" in kinds and "resumed" in kinds
    assert logs[0]["realtime"]["resumes"] == 1


def test_provider_model_and_candidates():
    assert rt.provider_model({"provider": "google-ai-studio", "offer_key": "google-ai-studio/gemini-3.8-live"}) == \
        "gemini-3.8-live"
    assert rt.candidates({"route": {}}) == []
    assert rt.candidates(PICK)[0]["provider"] == "google-ai-studio"


def test_sync_tools_for_31():
    g = rt.GeminiLive("gemini-3.1-flash-live-preview", "k")
    s = g.setup({"tools": [{"name": "walter"}]})["setup"]
    assert "behavior" not in s["tools"][0]["functionDeclarations"][0]
