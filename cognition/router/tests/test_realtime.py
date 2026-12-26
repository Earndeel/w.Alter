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


def test_thinking_level_only_for_thinking_models():
    # 2026-11-30: the Router adopted gemini-3.8-live-extended-thinking, whose setup without a level is refused (1007)
    g = rt.GeminiLive("gemini-3.8-live-extended-thinking", "k")
    assert g.setup({})["setup"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert g.setup({"thinking": "high"})["setup"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "high"}
    assert g.setup({"thinking": "minimal"})["setup"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert "thinkingConfig" not in rt.GeminiLive("gemini-3.8-live", "k").setup({})["setup"]["generationConfig"]


def test_live_dictation_is_transcription_only_whatever_the_client_sends():
    """stt_live (owner 2026-12-12): the poste forces a transcription session — no instructions, tools or greeting reach
    the provider even if a client sends them; interim then final text come back as transcript.in."""
    pick = {**PICK, "task": "stt_live", "model_id": "gemini-transcribe-live-1",
            "route": {"paid": {"provider": "google-ai-studio", "offer_key": "google-ai-studio/gemini-transcribe-live-1"}}}
    up = FakeUpstream([[{"serverContent": {"interimInputTranscription": {"text": "est-ce qu"}}},
                        {"serverContent": {"inputTranscription": {"text": "Est-ce qu'il pleut ?"}}}]])
    start = ("text", json.dumps({"type": "session.start", "languages": ["fr-FR"], "instructions": "x",
                                 "tools": [{"name": "walter"}], "greeting": "salut"}))
    client, logs = FakeClient([start, ("bytes", b"\x00\x00" * 320), ("text", json.dumps({"type": "audio.end"}))]), []
    s = rt.Session(client, agent="engine", pick=lambda: pick, key=lambda env: "k-test", log=logs.append,
                   connect=up.connect, task=rt.STT_TASK)
    run(s, client)
    assert up.sent[0] == {"setup": {"model": "models/gemini-transcribe-live-1",
                                    "generationConfig": {"responseModalities": ["TEXT"]},
                                    "inputAudioTranscription": {"languageCodes": ["fr-FR"]}}}
    assert not any("text" in (m.get("realtimeInput") or {}) for m in up.sent)       # no greeting
    assert {"realtimeInput": {"audioStreamEnd": True}} in up.sent
    tr = [e for e in client.events if e["type"] == "transcript.in"]
    assert tr == [{"type": "transcript.in", "text": "est-ce qu", "interim": True},
                  {"type": "transcript.in", "text": "Est-ce qu'il pleut ?"}]
    assert logs[0]["task"] == "stt_live"


# ── web dictation (owner 2026-12-14: Portal dictation through ChatGPT's own transcription, not Gemini) ──
WEB_PICK = {"task": "stt_live", "model_id": "chatgpt-web/transcribe", "provider": rt.WEB_PROVIDER,
            "route": {"paid": {"provider": rt.WEB_PROVIDER, "offer_key": "chatgpt-web/transcribe"}}}


def tone(seconds, amp=3000):
    import array
    import math
    n = int(16000 * seconds)
    return array.array("h", (int(amp * math.sin(2 * math.pi * 220 * i / 16000)) for i in range(n))).tobytes()


def quiet(seconds):
    return b"\x00\x00" * int(16000 * seconds)


async def until(cond, timeout=5.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not cond():
        assert loop.time() < end, "condition not reached in time"
        await asyncio.sleep(0.01)


def web_session(monkeypatch, inbound, calls):
    def fake(audio, mime="", duration_ms=0):
        calls.append(None if audio is None else round(duration_ms / 1000, 1))
        return {"ok": True, "text": "" if audio is None else f"phrase de {round(duration_ms / 1000, 1)} s."}
    monkeypatch.setattr(rt, "WEB_TRANSCRIBE", fake)
    monkeypatch.setattr(rt.WebDictation, "_opus", staticmethod(lambda pcm: pcm))
    client, logs = FakeClient([("text", json.dumps({"type": "session.start"})), *inbound]), []
    return rt.Session(client, agent="engine", pick=lambda: WEB_PICK, key=lambda env: pytest.fail("no key"),
                      log=logs.append, task=rt.STT_TASK), client, logs


def test_web_dictation_cuts_at_pauses_and_ends_with_one_final(monkeypatch):
    """Utterances are cut at pauses and transcribed in order; after audio.end the rest comes as ONE final (the Portal
    settles on the first final after audio.end), then turn.done. No key is read: the owner's session is the auth."""
    calls = []
    pcm = tone(1.0) + quiet(1.0) + tone(0.8)
    frames = [("bytes", pcm[i:i + 3200]) for i in range(0, len(pcm), 3200)]
    s, client, logs = web_session(monkeypatch, frames, calls)

    async def speak_then_end():
        # 2026-12-25 (flaky under load): the first phrase is cut at the pause and comes back as a final BEFORE the
        # speaker stops (audio.end) — sent at once, its final could land after audio.end and be merged into the
        # last one, as designed. Then wait for turn.done instead of a fixed delay (transcriptions run in threads).
        await until(lambda: any(e["type"] == "transcript.in" and not e.get("interim") for e in client.events))
        await client.inbound.put(("text", json.dumps({"type": "audio.end"})))
        await until(lambda: {"type": "turn.done"} in client.events)
    run(s, client, after=speak_then_end, wait=0)
    assert calls[0] is None                                   # warm-up of the logged-in tab
    assert client.events[0]["provider"] == rt.WEB_PROVIDER
    finals = [e["text"] for e in client.events if e["type"] == "transcript.in" and not e.get("interim")]
    assert finals == ["phrase de 1.3 s.", "phrase de 1.1 s."]  # + 300 ms of the pause / of pre-roll
    after = client.events.index({"type": "transcript.in", "text": "phrase de 1.1 s."})
    assert client.events[after + 1] == {"type": "turn.done"}
    assert logs[0]["provider"] == rt.WEB_PROVIDER and logs[0]["ok"]


def test_web_dictation_sends_nothing_without_voice(monkeypatch):
    calls = []
    s, client, _ = web_session(monkeypatch, [("bytes", quiet(2.0)), ("text", json.dumps({"type": "audio.end"}))], calls)
    run(s, client, wait=0.3)
    assert calls == [None]
    assert [e["type"] for e in client.events if e["type"] != "usage"] == ["session.ready", "turn.done"]


def test_web_dictation_interims_keep_unfinished_phrases():
    """Owner 2026-12-17 « ça manque de fluidité »: interims overlap (several in flight, short period) and each one
    carries every phrase not final yet, so nothing vanishes from the screen between a pause and its final."""
    d = rt.WebDictation("m")
    d._shown, d._seq, d._next_emit = {0: (1, "<un>")}, 1, 0       # phrase 0 cut, its final still on its way
    assert d._pending() == "<un>"
    d._shown[1] = (2, "<deux>")
    assert d._pending() == "<un> <deux>"
    d._done[0] = "Un."                                            # final back early, not emitted yet
    assert d._pending() == "Un. <deux>"
    assert rt.WebDictation.MAX_INFLIGHT >= 2 and rt.WebDictation.INTERIM_S < 1
