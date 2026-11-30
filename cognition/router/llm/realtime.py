"""walter-llm — real-time speech sessions (Walter Realtime v1, 2026-11-29).

    voice door (Telegram calls…) ──token──▶ walter-llm  WS /v1/realtime?task=speech_to_speech
        ├─ Walter Router  → the poste's model and route (provider, offer)          [choice: never the door]
        ├─ walter-secrets → the provider key (grant read by `llm` only)            [secrets]
        └─ adapter        → the provider's live protocol (Gemini Live API today)    [protocol]

The door speaks one neutral protocol (contracts/realtime.v1.json) and never names a model or a provider: when the
Router's choice for `speech_to_speech` changes, the next call uses the new model with no change to the door, as long
as an adapter speaks that provider's live protocol. A choice no adapter speaks, or a route that refuses the session,
falls to the Router's next declared route; when none is left the door is told `no_realtime_route` (fatal) and ends
the call cleanly — never a silent switch to another voice architecture (STT → LLM → TTS).

Wire (client → gateway): text frames = JSON control messages, binary frames = PCM16 LE mono audio at the session's
input rate. Gateway → client: JSON events, binary frames = PCM16 LE mono audio at the output rate.
  client: session.start {instructions, tools?, voice?, vad?, history?, greeting?} · tool.result {call_id, name, output,
          scheduling?} · text {text} · audio.end · session.end
  server: session.ready {model_id, provider, in_rate, out_rate} · speech.started · speech.stopped · transcript.in
          {text, interim?} · transcript.out {text} · interrupted · generation.done · turn.done · tool.call {call_id,
          name, arguments} · tool.cancel {call_ids} · reconnecting · resumed · usage {...} · error {code, fatal}
Upstream connections that the provider closes (Gemini: about 10 minutes, `goAway`) are resumed transparently with the
provider's resumption handle; the audio that arrives meanwhile is kept (at most RESUME_BUFFER_S) and sent on resume.
Logged without content: one models.exec_log row per session (kind `realtime`, seconds, tokens).
"""
from __future__ import annotations

import asyncio
import base64
import json
import time
from collections import deque
from typing import Any, Awaitable, Callable

TASK = "speech_to_speech"
IN_RATE, OUT_RATE = 16000, 24000
RESUME_BUFFER_S = 4.0
SETUP_TIMEOUT_S = 10.0
MAX_TOOLS = 16


class RealtimeError(Exception):
    def __init__(self, code: str, detail: str = "", *, fatal: bool = True, retry_route: bool = False):
        super().__init__(detail or code)
        self.code, self.detail, self.fatal, self.retry_route = code, detail or code, fatal, retry_route


# ───────────────────────── route: the Router's choice → an adapter ─────────────────────────
def provider_model(route: dict) -> str:
    """The provider's model name of a declared live offer (`google-ai-studio/gemini-3.8-live` → `gemini-3.8-live`)."""
    key = str(route.get("offer_key") or route.get("model") or "")
    prov = str(route.get("provider") or "")
    return key[len(prov) + 1:] if prov and key.startswith(prov + "/") else key


def candidates(pick: dict) -> list[dict]:
    """Routes to try for the poste, in the Router's order: its pinned/best model on its route, then the models the
    Router itself declares as fallbacks (each with its own route). Nothing here chooses a model."""
    out: list[dict] = []
    paid = ((pick.get("route") or {}).get("paid") or {})
    if pick.get("model_id") and (paid.get("provider") or pick.get("provider")):
        out.append({"model_id": pick["model_id"], "provider": paid.get("provider") or pick.get("provider"),
                    "offer_key": paid.get("offer_key") or "", "why": "router"})
    for fb in pick.get("fallback_routes") or []:
        if isinstance(fb, dict) and fb.get("model_id") and fb.get("provider"):
            out.append({**fb, "why": "router_fallback"})
    return out


# ───────────────────────── adapters (provider live protocols) ─────────────────────────
class GeminiLive:
    """Gemini Live API (BidiGenerateContent over WebSocket). Input PCM16 16 kHz, output PCM16 24 kHz, native input
    and output transcription, asynchronous function calls (3.8), session resumption + sliding-window compression for
    calls longer than one connection (about 10 min) or the 15-minute audio session limit."""

    provider = "google-ai-studio"
    key_env = "GEMINI_API_KEY"
    URL = ("wss://generativelanguage.googleapis.com/ws/"
           "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")
    in_rate, out_rate = IN_RATE, OUT_RATE

    def __init__(self, model: str, key: str, connect: Callable[..., Awaitable[Any]] | None = None):
        self.model, self._key = model, key
        self._connect = connect
        self.ws = None
        self._session = None
        self.handle: str | None = None      # latest resumption handle (resumable)
        self.setup_msg: dict | None = None
        self.usage = {"prompt": 0, "response": 0, "total": 0}
        self.sync_tools = model.startswith("gemini-3.1") or model.startswith("gemini-2")

    def setup(self, spec: dict) -> dict:
        vad = spec.get("vad") or {}
        aad = {"disabled": False,
               "silenceDurationMs": int(vad.get("silence_ms", 500)),
               "prefixPaddingMs": int(vad.get("prefix_ms", 100))}
        if vad.get("start_sensitivity") in ("low", "high"):
            aad["startOfSpeechSensitivity"] = f"START_SENSITIVITY_{vad['start_sensitivity'].upper()}"
        if vad.get("end_sensitivity") in ("low", "high"):
            aad["endOfSpeechSensitivity"] = f"END_SENSITIVITY_{vad['end_sensitivity'].upper()}"
        gen: dict = {"responseModalities": ["AUDIO"]}
        if spec.get("voice"):
            gen["speechConfig"] = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": str(spec["voice"])}}}
        decls = []
        for t in (spec.get("tools") or [])[:MAX_TOOLS]:
            d = {"name": t["name"], "description": t.get("description") or "",
                 "parameters": t.get("parameters") or {"type": "object", "properties": {}}}
            if not self.sync_tools:
                d["behavior"] = "NON_BLOCKING" if t.get("async", True) else "BLOCKING"
            decls.append(d)
        s: dict = {"model": f"models/{self.model}", "generationConfig": gen,
                   "realtimeInputConfig": {"automaticActivityDetection": aad,
                                           "activityHandling": "START_OF_ACTIVITY_INTERRUPTS"},
                   "inputAudioTranscription": {}, "outputAudioTranscription": {},
                   "sessionResumption": {}, "contextWindowCompression": {"slidingWindow": {}}}
        if spec.get("instructions"):
            s["systemInstruction"] = {"parts": [{"text": str(spec["instructions"])}]}
        if decls:
            s["tools"] = [{"functionDeclarations": decls}]
        if spec.get("history"):
            s["historyConfig"] = {"initialHistoryInClientContent": True}
        return {"setup": s}

    async def open(self, spec: dict, *, resume: bool = False) -> None:
        msg = self.setup_msg or self.setup(spec)
        self.setup_msg = msg
        if resume and self.handle:
            msg = json.loads(json.dumps(msg))
            msg["setup"]["sessionResumption"] = {"handle": self.handle}
            msg["setup"].pop("historyConfig", None)
        if self._connect is not None:
            self.ws = await self._connect(self.URL, {"x-goog-api-key": self._key})
        else:
            import aiohttp
            self._session = self._session or aiohttp.ClientSession()
            self.ws = await self._session.ws_connect(self.URL, headers={"x-goog-api-key": self._key},
                                                     max_msg_size=0, heartbeat=20)
        await self.ws.send_str(json.dumps(msg))
        first = await asyncio.wait_for(self._recv(), SETUP_TIMEOUT_S)
        if first is None:
            code, reason = self._close_info()
            # a refused session (quota, credit, unknown model) is the route's own failure: the next route may serve
            raise RealtimeError("route_refused", f"upstream closed during setup ({code}): {reason[:160]}",
                                retry_route=True)
        if "setupComplete" not in first:
            raise RealtimeError("route_refused", f"unexpected setup reply {sorted(first)[:4]}", retry_route=True)
        if spec.get("history") and not resume:
            turns = [{"role": "model" if h.get("role") == "assistant" else "user", "parts": [{"text": h["text"]}]}
                     for h in spec["history"] if (h.get("text") or "").strip()]
            if turns:
                await self.ws.send_str(json.dumps({"clientContent": {"turns": turns, "turnComplete": False}}))

    def _close_info(self) -> tuple[Any, str]:
        ws = self.ws
        code = getattr(ws, "close_code", None)
        reason = str(getattr(ws, "_close_reason", "") or getattr(ws, "close_reason", "") or "")
        return code, reason

    async def _recv(self) -> dict | None:
        while True:
            m = await self.ws.receive()
            t = getattr(m, "type", None)
            name = getattr(t, "name", str(t))
            if name in ("TEXT", "BINARY"):
                data = m.data if isinstance(m.data, str) else m.data.decode()
                return json.loads(data)
            if name in ("CLOSE", "CLOSING", "CLOSED", "ERROR"):
                if name == "CLOSE" and getattr(m, "extra", None):
                    self._closed_reason = str(m.extra)
                    try:
                        self.ws._close_reason = str(m.extra)
                    except Exception:  # noqa: BLE001
                        pass
                return None

    async def send_audio(self, pcm: bytes) -> None:
        await self.ws.send_str(json.dumps({"realtimeInput": {"audio": {
            "mimeType": f"audio/pcm;rate={self.in_rate}", "data": base64.b64encode(pcm).decode()}}}))

    async def send_text(self, text: str) -> None:
        await self.ws.send_str(json.dumps({"realtimeInput": {"text": text}}))

    async def audio_end(self) -> None:
        await self.ws.send_str(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))

    async def tool_result(self, call_id: str, name: str, output: Any, scheduling: str | None) -> None:
        resp: dict = {"result": output} if not isinstance(output, dict) else dict(output)
        if scheduling and not self.sync_tools:
            resp["scheduling"] = {"interrupt": "INTERRUPT", "when_idle": "WHEN_IDLE", "silent": "SILENT"}.get(
                scheduling, "WHEN_IDLE")
        await self.ws.send_str(json.dumps({"toolResponse": {"functionResponses": [
            {"id": call_id, "name": name, "response": resp}]}}))

    def translate(self, d: dict) -> tuple[list[dict], list[bytes], dict]:
        """One server message → (neutral events, audio chunks, control {go_away, resumable})."""
        events, audio, ctl = [], [], {}
        if "sessionResumptionUpdate" in d:
            u = d["sessionResumptionUpdate"] or {}
            if u.get("resumable") and u.get("newHandle"):
                self.handle = u["newHandle"]
        if "goAway" in d:
            ctl["go_away"] = (d["goAway"] or {}).get("timeLeft")
        va = d.get("voiceActivity")
        if isinstance(va, dict):
            if va.get("type") == "ACTIVITY_START":
                events.append({"type": "speech.started"})
            elif va.get("type") == "ACTIVITY_END":
                events.append({"type": "speech.stopped"})
        um = d.get("usageMetadata")
        if isinstance(um, dict):
            self.usage = {"prompt": int(um.get("promptTokenCount") or 0) or self.usage["prompt"],
                          "response": int(um.get("responseTokenCount") or 0) or self.usage["response"],
                          "total": int(um.get("totalTokenCount") or 0) or self.usage["total"]}
        tc = d.get("toolCall")
        if isinstance(tc, dict):
            for fc in tc.get("functionCalls") or []:
                events.append({"type": "tool.call", "call_id": fc.get("id") or "", "name": fc.get("name") or "",
                               "arguments": fc.get("args") or {}})
        tcc = d.get("toolCallCancellation")
        if isinstance(tcc, dict):
            events.append({"type": "tool.cancel", "call_ids": list(tcc.get("ids") or [])})
        sc = d.get("serverContent")
        if isinstance(sc, dict):
            if sc.get("interrupted"):
                events.append({"type": "interrupted"})
            for p in (sc.get("modelTurn") or {}).get("parts") or []:
                inline = p.get("inlineData") if isinstance(p, dict) else None
                if inline and inline.get("data"):
                    audio.append(base64.b64decode(inline["data"]))
            if (sc.get("interimInputTranscription") or {}).get("text"):
                events.append({"type": "transcript.in", "text": sc["interimInputTranscription"]["text"], "interim": True})
            if (sc.get("inputTranscription") or {}).get("text"):
                events.append({"type": "transcript.in", "text": sc["inputTranscription"]["text"]})
            if (sc.get("outputTranscription") or {}).get("text"):
                events.append({"type": "transcript.out", "text": sc["outputTranscription"]["text"]})
            if sc.get("generationComplete"):
                events.append({"type": "generation.done"})
            if sc.get("turnComplete"):
                events.append({"type": "turn.done", **({"status": sc["interactionStatus"].lower()}
                                                       if isinstance(sc.get("interactionStatus"), str) else {})})
        return events, audio, ctl

    async def events(self):
        """Yield (events, audio, ctl) until the upstream connection closes (then yields None once)."""
        while True:
            d = await self._recv()
            if d is None:
                yield None
                return
            yield self.translate(d)

    async def close(self) -> None:
        try:
            if self.ws is not None:
                await self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._session is not None:
                await self._session.close()
        except Exception:  # noqa: BLE001
            pass
        self._session = None


ADAPTERS: dict[str, type] = {"google-ai-studio": GeminiLive}


# ───────────────────────── one session: client ⇄ adapter ─────────────────────────
class Session:
    """Bridges one client WebSocket to the provider. `client` needs: async receive() -> ("text", str) | ("bytes", b)
    | None ; async send_json(dict) ; async send_bytes(b) ; async close(code)."""

    def __init__(self, client, *, agent: str, pick: Callable[[], dict], key: Callable[[str], str],
                 log: Callable[[dict], None], connect=None, adapters: dict | None = None):
        self.client, self.agent = client, agent
        self._pick, self._key, self._log, self._connect = pick, key, log, connect
        self.adapters = adapters or ADAPTERS
        self.up = None
        self.route: dict | None = None
        self.t0 = time.monotonic()
        self.resuming = False
        self.pending: deque[bytes] = deque()
        self.pending_bytes = 0
        self.stats = {"audio_in_s": 0.0, "audio_out_s": 0.0, "resumes": 0, "tool_calls": 0, "attempts": []}
        self.closed = False

    async def _open(self, spec: dict) -> None:
        try:
            pick = await asyncio.to_thread(self._pick)      # a cold Router answer takes seconds: off the loop
        except Exception as e:  # noqa: BLE001
            raise RealtimeError("router_unavailable", type(e).__name__) from None
        routes = candidates(pick)
        if not routes:
            raise RealtimeError("no_realtime_route", "the Router names no callable speech_to_speech route")
        last = None
        for r in routes:
            cls = self.adapters.get(r["provider"])
            if cls is None:
                self.stats["attempts"].append({"provider": r["provider"], "model_id": r["model_id"],
                                               "skipped": "no_adapter"})
                continue
            try:
                key = await asyncio.to_thread(self._key, cls.key_env)
            except Exception as e:  # noqa: BLE001
                self.stats["attempts"].append({"provider": r["provider"], "model_id": r["model_id"],
                                               "skipped": "no_key", "error": type(e).__name__})
                continue
            up = cls(provider_model(r), key, connect=self._connect)
            try:
                await up.open(spec)
            except RealtimeError as e:
                self.stats["attempts"].append({"provider": r["provider"], "model_id": r["model_id"], "error": e.code,
                                               "detail": e.detail[:160]})
                await up.close()
                last = e
                if e.retry_route:
                    continue
                raise
            except Exception as e:  # noqa: BLE001
                self.stats["attempts"].append({"provider": r["provider"], "model_id": r["model_id"],
                                               "error": type(e).__name__})
                await up.close()
                last = RealtimeError("route_failed", type(e).__name__)
                continue
            self.up, self.route = up, r
            self.stats["attempts"].append({"provider": r["provider"], "model_id": r["model_id"], "ok": True})
            return
        raise RealtimeError("no_realtime_route", last.detail if last else "no adapter speaks the Router's routes")

    async def _resume(self, spec: dict) -> bool:
        """Reconnect the same provider session with its resumption handle (goAway / connection limit)."""
        up = self.up
        if up is None or not up.handle:
            return False
        self.resuming = True
        await self.client.send_json({"type": "reconnecting"})
        for attempt in range(3):
            try:
                await up.close()
                await up.open(spec, resume=True)
                break
            except Exception:  # noqa: BLE001
                await asyncio.sleep(0.3 * (attempt + 1))
        else:
            self.resuming = False
            return False
        self.stats["resumes"] += 1
        while self.pending:
            await up.send_audio(self.pending.popleft())
        self.pending_bytes = 0
        self.resuming = False
        await self.client.send_json({"type": "resumed"})
        return True

    async def _pump_up(self, spec: dict, upstream_done: asyncio.Event) -> None:
        """Provider → client."""
        while not self.closed:
            go_away = False
            async for item in self.up.events():
                if item is None:
                    break
                events, audio, ctl = item
                for chunk in audio:
                    self.stats["audio_out_s"] += len(chunk) / (2 * self.up.out_rate)
                    await self.client.send_bytes(chunk)
                for ev in events:
                    if ev["type"] == "tool.call":
                        self.stats["tool_calls"] += 1
                    await self.client.send_json(ev)
                if ctl.get("go_away") is not None:
                    go_away = True
                    break
            if self.closed:
                break
            # the provider ended this connection (goAway or its connection limit): resume, else end the session
            if not await self._resume(spec):
                await self.client.send_json({"type": "error", "code": "provider_disconnected", "fatal": True,
                                             "go_away": go_away})
                break
        upstream_done.set()

    async def run(self) -> None:
        spec = None
        try:
            first = await asyncio.wait_for(self.client.receive(), 15)
            if not first or first[0] != "text":
                raise RealtimeError("bad_request", "first message must be session.start")
            spec = json.loads(first[1])
            if spec.get("type") != "session.start":
                raise RealtimeError("bad_request", "first message must be session.start")
            await self._open(spec)
            await self.client.send_json({"type": "session.ready", "model_id": self.route["model_id"],
                                         "provider": self.route["provider"], "in_rate": self.up.in_rate,
                                         "out_rate": self.up.out_rate,
                                         "async_tools": not getattr(self.up, "sync_tools", False)})
            if spec.get("greeting"):
                await self.up.send_text(str(spec["greeting"]))
            done = asyncio.Event()
            pump = asyncio.create_task(self._pump_up(spec, done))
            try:
                await self._pump_down(done)
            finally:
                self.closed = True
                pump.cancel()
                await asyncio.gather(pump, return_exceptions=True)
        except RealtimeError as e:
            await self._safe_send({"type": "error", "code": e.code, "detail": e.detail[:200], "fatal": e.fatal,
                                   "attempts": self.stats["attempts"]})
            self.stats["error"] = e.code
        except (asyncio.TimeoutError, json.JSONDecodeError):
            await self._safe_send({"type": "error", "code": "bad_request", "fatal": True})
            self.stats["error"] = "bad_request"
        finally:
            self.closed = True
            usage = dict(getattr(self.up, "usage", {}) or {})
            await self._safe_send({"type": "usage", **usage, **{k: round(v, 1) for k, v in self.stats.items()
                                                                  if isinstance(v, float)}})
            if self.up is not None:
                await self.up.close()
            self._log({"agent": self.agent, "task": TASK, "kind": "realtime",
                       "model_id": (self.route or {}).get("model_id"), "provider": (self.route or {}).get("provider"),
                       "model": provider_model(self.route) if self.route else None,
                       "ok": self.route is not None and "error" not in self.stats,
                       "seconds": round(time.monotonic() - self.t0, 1),
                       "usage": {"prompt_tokens": usage.get("prompt"), "completion_tokens": usage.get("response"),
                                 "total_tokens": usage.get("total")},
                       "realtime": {k: v for k, v in self.stats.items() if k != "attempts"},
                       "attempts": self.stats["attempts"]})

    async def _pump_down(self, upstream_done: asyncio.Event) -> None:
        """Client → provider."""
        while not upstream_done.is_set():
            recv = asyncio.ensure_future(self.client.receive())
            stop = asyncio.ensure_future(upstream_done.wait())
            done, _ = await asyncio.wait({recv, stop}, return_when=asyncio.FIRST_COMPLETED)
            if recv not in done:
                recv.cancel()
                return
            stop.cancel()
            msg = recv.result()
            if msg is None:
                return
            kind, data = msg
            if kind == "bytes":
                self.stats["audio_in_s"] += len(data) / (2 * self.up.in_rate)
                if self.resuming:
                    self.pending.append(data)
                    self.pending_bytes += len(data)
                    while self.pending_bytes > RESUME_BUFFER_S * 2 * self.up.in_rate and self.pending:
                        self.pending_bytes -= len(self.pending.popleft())
                    continue
                try:
                    await self.up.send_audio(data)
                except Exception:  # noqa: BLE001 — the connection is closing: keep the audio for the resume
                    self.pending.append(data)
                    self.pending_bytes += len(data)
                continue
            ev = json.loads(data)
            t = ev.get("type")
            if t == "session.end":
                return
            if self.resuming:
                await asyncio.sleep(0.2)
            if t == "tool.result":
                out = ev.get("output")
                await self.up.tool_result(str(ev.get("call_id") or ""), str(ev.get("name") or ""),
                                          out if out is not None else "", ev.get("scheduling"))
            elif t == "text" and (ev.get("text") or "").strip():
                await self.up.send_text(str(ev["text"]))
            elif t == "audio.end":
                await self.up.audio_end()

    async def _safe_send(self, ev: dict) -> None:
        try:
            await self.client.send_json(ev)
        except Exception:  # noqa: BLE001
            pass


class StarletteClient:
    """Starlette WebSocket → the Session's client interface."""

    def __init__(self, ws):
        self.ws = ws

    async def receive(self):
        m = await self.ws.receive()
        if m.get("type") == "websocket.disconnect":
            return None
        if m.get("bytes") is not None:
            return ("bytes", m["bytes"])
        if m.get("text") is not None:
            return ("text", m["text"])
        return None

    async def send_json(self, ev: dict) -> None:
        await self.ws.send_text(json.dumps(ev, ensure_ascii=False))

    async def send_bytes(self, b: bytes) -> None:
        await self.ws.send_bytes(b)
