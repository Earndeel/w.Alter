"""One call: an explicit state machine and the bridge between the Telegram transport and the speech-to-speech session.

    ringing (in) | dialing (out) → preparing → connecting → active → ending → ended
                                                      ↘ failed (any step) → ended

The model on the line (Router poste `speech_to_speech`, through walter-llm) is Walter's voice: it gets Walter's
Soul and conduct, the voice communication profile, the call rules, the owner's recent conversation and his memory
context. Everything Walter does during a call goes through the Engine like any other message — the tool `walter`
submits the request to the owner's Telegram conversation (same Soul, memory, context, tools, skills, sub-agents; its
written answer arrives in the chat) and its result comes back to the voice when it is really done. What was said is
journaled into the same conversation (`turn.record`, via voice), so Memory and the next messages know it.

Interrupting the voice never cancels a request already handed to Walter (the engine turn runs to its end); only the
owner's explicit « annule » makes the voice ask Walter to stop, as he would in writing. No audio is kept.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from pathlib import Path

from . import audio

log = logging.getLogger("walter-voice.call")

STATES = ("ringing", "dialing", "preparing", "connecting", "active", "ending", "ended", "failed")
NEXT = {"ringing": {"preparing", "ending", "failed"}, "dialing": {"preparing", "connecting", "ending", "failed"},
        "preparing": {"connecting", "active", "ending", "failed"}, "connecting": {"active", "ending", "failed"},
        "active": {"ending", "failed"}, "ending": {"ended", "failed"}, "failed": {"ended"}, "ended": set()}

TOOLS = [
    {"name": "walter",
     "description": ("Hand a request to Walter's full engine: anything beyond small talk — memory, messages, mails, "
                     "agenda, files, web, tasks, reminders, sending a document or a link in the Telegram chat, any "
                     "action. Give the request in French with every detail he said. It runs in the background: tell "
                     "him briefly you are on it, keep the conversation going, and say the result only when it comes "
                     "back (never before, never invent progress). Its written answer also appears in the chat."),
     "parameters": {"type": "object", "properties": {"request": {"type": "string", "description": "the request, complete"}},
                    "required": ["request"]}},
    {"name": "stop_walter",
     "description": ("Stop the request Walter is working on, only when he explicitly asks to stop or cancel it "
                     "(« arrête », « annule ça »). Interrupting you is not such a request."),
     "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}}},
    {"name": "hang_up",
     "description": "End the call, after saying goodbye, when he says so or the conversation is clearly over.",
     "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}}},
]


class StateError(Exception):
    pass


class Call:
    def __init__(self, *, direction: str, peer: int, transport, realtime_factory, engine, settings: dict,
                 instructions: str, history: list[dict], session_id: str, reason: str = "", trigger: str = "",
                 on_state=None, state_dir: Path | None = None):
        self.id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.direction, self.peer, self.reason, self.trigger = direction, int(peer), reason, trigger
        self.transport, self.engine, self.cfg = transport, engine, settings
        self.realtime_factory = realtime_factory
        self.instructions, self.history, self.session_id = instructions, history, session_id
        self.on_state = on_state
        self.state_dir = state_dir
        self.state = "ringing" if direction == "in" else "dialing"
        self.transitions: list[tuple[str, float]] = [(self.state, time.time())]
        self.rt = None
        self.ready: dict = {}
        self.player = audio.Player(self._send_frame)
        self.uplink = audio.Uplink(self._send_up)
        self.meter = audio.SpeechMeter()
        self.inq: asyncio.Queue = asyncio.Queue(maxsize=200)     # 2 s of his voice at most; older frames dropped
        self.lines: list[dict] = []
        self.recorded = 0
        self.records = 0
        self._user_buf, self._walter_buf = "", ""
        self.asks: dict[str, asyncio.Task] = {}
        self.tasks: list[asyncio.Task] = []
        self.ended = asyncio.Event()
        self.end_reason = ""
        self.last_activity = time.monotonic()
        self.metrics = {"first_audio_ms": [], "barge_in_ms": [], "resumes": 0, "frames_in": 0, "frames_out": 0,
                        "asks": 0, "asks_done": 0, "records": 0, "usage": {}, "setup_ms": None, "answered": False}
        self._await_first = None        # monotonic end of his speech, waiting for Walter's first frame
        self._barge_at = None
        self.player.on_first_frame = self._first_frame
        self._hanging = False

    # ── state machine ──
    def to(self, state: str) -> None:
        if state == self.state:
            return
        if state not in NEXT[self.state]:
            raise StateError(f"{self.state} → {state}")
        self.state = state
        self.transitions.append((state, time.time()))
        log.info("call %s %s", self.id, state)
        if self.on_state:
            try:
                self.on_state(self, state)
            except Exception:  # noqa: BLE001
                pass

    # ── preparation (while it rings) ──
    async def prepare(self) -> None:
        self.to("preparing")
        t0 = time.monotonic()
        c = self.cfg["call"]
        spec = {"instructions": self.instructions, "voice": c.get("voice"), "tools": TOOLS,
                "history": [{"role": h["role"], "text": h["text"]} for h in self.history],
                "vad": self._vad(c)}
        self.rt = self.realtime_factory()
        self.ready = await self.rt.open(spec)
        self.metrics["setup_ms"] = round((time.monotonic() - t0) * 1000)
        self.metrics["model"] = {"model_id": self.ready.get("model_id"), "provider": self.ready.get("provider")}

    def _vad(self, c: dict) -> dict:
        """Voice activity detection: quick turns by default; patient listening when the call is the biographical
        interview (its reason says so), so long answers and pauses to think are never cut."""
        vad = {"silence_ms": c.get("vad_silence_ms", 500), "prefix_ms": c.get("vad_prefix_ms", 100)}
        reason = (self.reason or "").lower()
        if any(w in reason for w in c.get("interview_reasons", ["entretien", "biograph"])):
            vad.update(silence_ms=c.get("interview_vad_silence_ms", 2500), end_sensitivity=c.get("interview_end_sensitivity", "low"))
            self.metrics["listening"] = "patient"
        return vad

    # ── the call itself ──
    async def run(self) -> str:
        """Media is connected (he picked up, or Walter did): talk until someone hangs up."""
        self.to("active")
        self.metrics["answered"] = True
        self.player.start()
        self.tasks = [asyncio.ensure_future(self._downlink()), asyncio.ensure_future(self._watchdog()),
                      asyncio.ensure_future(self._uplink())]
        opener = ("[Appel entrant : Monsieur t'appelle sur Telegram. Décroche et salue-le en une phrase courte.]"
                  if self.direction == "in" else
                  f"[Tu appelles Monsieur sur Telegram ; il vient de décrocher. Raison de l'appel : {self.reason or 'non précisée'}. "
                  "Dis-lui en une phrase pourquoi tu appelles, puis écoute-le. S'il t'a lui-même demandé cet appel, "
                  "c'est qu'il veut te parler : salue-le et demande-lui ce qu'il souhaite. Ne raccroche que quand il "
                  "dit au revoir.]")
        await self.rt.text(opener)
        await self.ended.wait()
        await self._teardown()
        return self.end_reason

    def audio_in(self, frame: bytes) -> None:
        """A 10 ms frame of his voice from the transport (called from the transport's task)."""
        if self.state != "active" or self.rt is None:
            return
        self.metrics["frames_in"] += 1
        edge = self.meter.feed(frame)
        if edge == "end":
            self._await_first = self.meter.ended_at
            self.last_activity = time.monotonic()
        elif edge == "start":
            self.last_activity = time.monotonic()
            if self.player.busy:
                self._barge_at = time.monotonic()
        if self.inq.full():
            self.inq.get_nowait()
            self.metrics["frames_dropped_in"] = self.metrics.get("frames_dropped_in", 0) + 1
        self.inq.put_nowait(frame)

    async def _uplink(self) -> None:
        while True:
            frame = await self.inq.get()
            await self.uplink.push(frame)

    async def _send_up(self, pcm16: bytes) -> None:
        try:
            await self.rt.audio(pcm16)
        except Exception:  # noqa: BLE001 — the session is closing; the downlink reports why
            pass

    async def _send_frame(self, frame: bytes) -> None:
        try:
            await self.transport.send_audio(self.peer, frame)
            self.metrics["frames_out"] += 1
        except Exception:  # noqa: BLE001
            pass

    def _first_frame(self, at: float) -> None:
        if self._await_first is not None:
            self.metrics["first_audio_ms"].append(round((at - self._await_first) * 1000))
            self._await_first = None

    async def _downlink(self) -> None:
        try:
            async for kind, v in self.rt.events():
                if kind == "audio":
                    self.player.push(v)
                    self.last_activity = time.monotonic()
                    continue
                t = v.get("type")
                if t in ("interrupted", "speech.started"):
                    if self.player.busy:
                        self.player.flush()
                        if self._barge_at is not None:
                            self.metrics["barge_in_ms"].append(round((time.monotonic() - self._barge_at) * 1000))
                    self._barge_at = None
                    self._close_walter_line()
                elif t in ("generation.done", "turn.done"):
                    self.player.end_of_response()
                    if self._walter_buf and not self._walter_buf.endswith(" "):
                        self._walter_buf += " "        # the next generation is a new sentence
                    if t == "turn.done":
                        self._close_walter_line()
                elif t == "transcript.in" and not v.get("interim"):
                    self._close_walter_line()
                    self._user_buf += v.get("text") or ""
                elif t == "transcript.out":
                    self._close_user_line()
                    self._walter_buf += v.get("text") or ""
                elif t == "tool.call":
                    self._close_user_line()
                    self._tool(v)
                elif t == "tool.cancel":
                    for cid in v.get("call_ids") or []:
                        log.info("call %s: the voice dropped tool call %s (the request itself keeps running)", self.id, cid)
                elif t == "reconnecting":
                    self.metrics["resumes"] += 1
                elif t == "usage":
                    self.metrics["usage"] = {k: v.get(k) for k in ("prompt_tokens", "response_tokens", "total_tokens",
                                                                   "audio_in_s", "audio_out_s") if k in v}
                elif t == "error":
                    log.warning("call %s: realtime error %s", self.id, v.get("code"))
                    if v.get("fatal"):
                        self.finish("voice_model_unavailable")
                        return
            if not self.ended.is_set():
                self.finish("voice_session_closed")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.exception("call %s downlink: %s", self.id, e)
            self.finish("voice_session_error")

    def _close_user_line(self) -> None:
        text = " ".join(self._user_buf.split())
        if text:
            self.lines.append({"role": "user", "text": text, "at": int(time.time() * 1000)})
            self._maybe_record()
        self._user_buf = ""

    def _close_walter_line(self) -> None:
        text = " ".join(self._walter_buf.split())
        if text:
            self.lines.append({"role": "assistant", "text": text, "at": int(time.time() * 1000)})
            self._maybe_record()
        self._walter_buf = ""

    def _maybe_record(self) -> None:
        if len(self.lines) - self.recorded >= int(self.cfg["call"].get("record_every", 6)):
            asyncio.ensure_future(self.record())

    async def record(self) -> None:
        """What was said since the last record → the owner's conversation (idempotent key per chunk)."""
        chunk = self.lines[self.recorded:]
        if not chunk:
            return
        n, self.recorded = self.records, len(self.lines)
        self.records += 1
        try:
            await self.engine.record(self.session_id, f"voice-{self.id}-r{n:03d}",
                                     [{k: ln[k] for k in ("role", "text", "at")} for ln in chunk],
                                     (self.ready or {}).get("model_id"))
            self.metrics["records"] += 1
        except Exception as e:  # noqa: BLE001 — kept for the next attempt (same lines, same key)
            log.warning("call %s: record failed (%s), retried at the next one", self.id, getattr(e, "code", type(e).__name__))
            self.recorded, self.records = self.recorded - len(chunk), n

    # ── tools ──
    def _tool(self, ev: dict) -> None:
        name, cid, args = ev.get("name"), ev.get("call_id") or "", ev.get("arguments") or {}
        if name == "hang_up":
            if not self._user_buf.strip() and not any(l["role"] == "user" for l in self.lines):
                # 29/11: a call he asked for was hung up after one sentence, before he said a word
                self.metrics["hangup_refused"] = self.metrics.get("hangup_refused", 0) + 1
                asyncio.ensure_future(self._tool_reply(cid, "hang_up", {
                    "ok": False, "note": "Monsieur n'a encore rien dit : reste en ligne et écoute-le."}))
                return
            asyncio.ensure_future(self._hang_up(cid))
        elif name == "stop_walter":
            asyncio.ensure_future(self._stop(cid, str(args.get("reason") or "")))
        elif name == "walter":
            req = str(args.get("request") or "").strip()
            if not req:
                asyncio.ensure_future(self.rt.tool_result(cid, name, {"error": "empty request"}, "when_idle"))
                return
            self.asks[cid] = asyncio.ensure_future(self._ask(cid, req))
        else:
            asyncio.ensure_future(self.rt.tool_result(cid, name or "", {"error": "unknown tool"}, "when_idle"))

    async def _ask(self, cid: str, request: str) -> None:
        self.metrics["asks"] += 1
        await self.record()                       # his words precede the request in the conversation
        key = f"voice-{self.id}-a{self.metrics['asks']:03d}"
        deadline = time.monotonic() + float(self.cfg["call"].get("max_minutes", 45)) * 60
        try:
            r = await self.engine.ask(self.session_id, key, request, wait_s=min(1500.0, deadline - time.monotonic()))
            res = r.get("result") or {}
            rid = r.get("request_id") or key
            while not res.get("done") and self.state == "active" and time.monotonic() < deadline:
                res = (await self.engine.result(self.session_id, rid, min(600.0, deadline - time.monotonic()))).get("result") or {}
            if res.get("done"):
                self.metrics["asks_done"] += 1
                out = {"status": res.get("status"), "answer": (res.get("text") or "")[:6000],
                       "note": "Réponse écrite aussi envoyée dans le chat Telegram."}
            else:
                out = {"status": "still_running", "note": "Walter continue ; le résultat arrivera par écrit dans le chat."}
        except Exception as e:  # noqa: BLE001
            out = {"status": "error", "error": getattr(e, "code", type(e).__name__),
                   "note": "La demande n'a pas pu être transmise à Walter ; dis-le honnêtement."}
        if self.state == "active" and self.rt is not None:
            try:
                await self.rt.tool_result(cid, "walter", out, "when_idle")
            except Exception:  # noqa: BLE001
                pass

    async def _stop(self, cid: str, reason: str) -> None:
        """His explicit « arrête » / « annule »: the running engine turn of his conversation is interrupted."""
        try:
            await self.engine.cancel(self.session_id, "voix : Monsieur a demandé d'arrêter" + (f" ({reason[:120]})" if reason else ""))
            out = {"ok": True, "note": "Walter a arrêté la demande en cours."}
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "code", type(e).__name__)
            out = {"ok": False, "error": code,
                   "note": "Aucune demande en cours." if code == "not_running" else "L'arrêt n'a pas pu être transmis."}
        self.metrics["stops"] = self.metrics.get("stops", 0) + 1
        try:
            await self.rt.tool_result(cid, "stop_walter", out, "when_idle")
        except Exception:  # noqa: BLE001
            pass

    async def _tool_reply(self, cid: str, name: str, out: dict) -> None:
        try:
            await self.rt.tool_result(cid, name, out, "silent")
        except Exception:  # noqa: BLE001
            pass

    async def _hang_up(self, cid: str) -> None:
        if self._hanging:
            return
        self._hanging = True
        try:
            await self.rt.tool_result(cid, "hang_up", {"ok": True}, "silent")
        except Exception:  # noqa: BLE001
            pass
        deadline = time.monotonic() + 8
        await asyncio.sleep(0.5)
        while self.player.busy and time.monotonic() < deadline:      # let the goodbye be heard
            await asyncio.sleep(0.1)
        self.finish("walter_hung_up")

    async def _watchdog(self) -> None:
        c = self.cfg["call"]
        limit = time.monotonic() + float(c.get("max_minutes", 45)) * 60
        idle = float(c.get("idle_hangup_s", 180))
        warned = False
        while not self.ended.is_set():
            await asyncio.sleep(1)
            now = time.monotonic()
            if self.player.busy:
                self.last_activity = now
            if now > limit:
                self.finish("max_duration")
                return
            if now - self.last_activity > idle:
                if not warned and self.rt is not None:
                    warned = True
                    self.last_activity = now - idle + 20
                    try:
                        await self.rt.text("[Long silence : demande-lui s'il est toujours là ; s'il ne répond pas, dis au revoir et raccroche.]")
                    except Exception:  # noqa: BLE001
                        pass
                else:
                    self.finish("idle")
                    return

    # ── end ──
    def finish(self, reason: str) -> None:
        """Someone ended the call (he hung up, Walter did, the network, a limit): idempotent."""
        if self.ended.is_set():
            return
        self.end_reason = reason
        if self.state not in ("ending", "ended", "failed"):
            try:
                self.to("ending")
            except StateError:
                self.to("failed")
        self.ended.set()

    async def _teardown(self) -> None:
        for t in self.tasks:
            t.cancel()
        await self.player.stop()
        self._close_user_line()
        self._close_walter_line()
        if self.end_reason not in ("remote_hangup", "discarded"):
            try:
                await self.transport.hangup(self.peer)
            except Exception:  # noqa: BLE001
                pass
        if self.rt is not None:
            await self.rt.close()
        await self.record()
        # requests handed to Walter keep running in the engine; their written answers reach the chat
        for t in self.asks.values():
            if not t.done():
                t.cancel()
        self.to("ended")
        self.save()

    def summary(self) -> dict:
        start = next((t for s, t in self.transitions if s == "active"), None)
        end = self.transitions[-1][1]
        m = dict(self.metrics)
        for k in ("first_audio_ms", "barge_in_ms"):
            v = sorted(m.pop(k))
            m[k] = {"n": len(v), "p50": _pct(v, 50), "p95": _pct(v, 95), "values": v[:200]}
        m["player"] = dict(self.player.stats)
        try:
            with open("/proc/self/status") as fh:
                rss = next((ln.split()[1] for ln in fh if ln.startswith("VmRSS:")), None)
            m["rss_mb"] = round(int(rss) / 1024, 1) if rss else None
            t = os.times()
            m["cpu_s"] = round(t.user + t.system, 1)
        except OSError:
            pass
        return {"id": self.id, "direction": self.direction, "trigger": self.trigger, "end_reason": self.end_reason,
                "duration_s": round(end - start, 1) if start else 0, "states": [(s, round(t, 3)) for s, t in self.transitions],
                "lines": len(self.lines), "metrics": m}

    def save(self) -> None:
        if not self.state_dir:
            return
        try:
            d = self.state_dir / "calls"
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
            p = d / f"{self.id}.json"
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                json.dump(self.summary(), fh, ensure_ascii=False, indent=1)
        except OSError as e:
            log.warning("call %s: metrics not saved (%s)", self.id, e)


def _pct(v: list, p: int):
    if not v:
        return None
    k = max(0, min(len(v) - 1, round(p / 100 * (len(v) - 1))))
    return v[k]
