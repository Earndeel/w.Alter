"""Audio of a call: Telegram speaks PCM s16le 48 kHz mono in 10 ms frames; the speech-to-speech session takes 16 kHz
and returns 24 kHz. Stateful polyphase resampling (no clicks at chunk edges), a paced player (one 10 ms frame every
10 ms, a short pre-buffer against jitter, flushed at once when the owner interrupts), and an energy meter that dates
the end of his speech (latency measured where the audio really leaves, never estimated). No audio is ever written."""
from __future__ import annotations

import asyncio
import collections
import math
import time
from math import gcd

import numpy as np
from scipy.signal import firwin, lfilter

TG_RATE = 48000
FRAME_MS = 10
FRAME_BYTES = TG_RATE * FRAME_MS // 1000 * 2          # 960 bytes: 10 ms at 48 kHz mono s16le


class Resampler:
    """Streaming rational resampler (src → dst), filter state kept between chunks."""

    def __init__(self, src: int, dst: int, taps_per_phase: int = 24):
        g = gcd(src, dst)
        self.up, self.down = dst // g, src // g
        m = max(self.up, self.down)
        self.h = firwin(taps_per_phase * m + 1, 0.92 / m) * self.up if m > 1 else np.array([1.0])
        self.zi = np.zeros(len(self.h) - 1)
        self.offset = 0

    def process(self, pcm: bytes) -> bytes:
        if not pcm:
            return b""
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
        if self.up == 1 and self.down == 1:
            return pcm
        if self.up > 1:
            y = np.zeros(len(x) * self.up)
            y[::self.up] = x
        else:
            y = x
        f, self.zi = lfilter(self.h, 1.0, y, zi=self.zi)
        out = f[self.offset::self.down]
        self.offset = (self.offset - len(f)) % self.down
        return np.clip(np.rint(out), -32768, 32767).astype("<i2").tobytes()


def rms_dbfs(pcm: bytes) -> float:
    if not pcm:
        return -120.0
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
    r = math.sqrt(float(np.mean(x * x))) if len(x) else 0.0
    return 20 * math.log10(r / 32768) if r > 0 else -120.0


class SpeechMeter:
    """Energy-based speech detector on the owner's audio, for measurement only (the model's own detection decides
    turns): `ended_at` is the monotonic time his last speech ended, `speaking` is the current state."""

    def __init__(self, threshold_dbfs: float = -42.0, hang_ms: int = 300, min_speech_ms: int = 120,
                 rate: int = TG_RATE):
        self.threshold, self.hang, self.min_speech = threshold_dbfs, hang_ms / 1000, min_speech_ms / 1000
        self.rate = rate
        self.speaking = False
        self.t = 0.0                      # audio clock (s of audio fed): durations survive network jitter / bursts
        self.started_t = self.last_voice_t = None
        self.ended_at = self.last_voice = None      # wall (monotonic) times, for latency measurement
        self.noise = -60.0

    def feed(self, pcm: bytes, now: float | None = None) -> str | None:
        now = time.monotonic() if now is None else now
        self.t += len(pcm) / 2 / self.rate
        db = rms_dbfs(pcm)
        voiced = db > max(self.threshold, self.noise + 15)
        if not voiced:
            self.noise = 0.98 * self.noise + 0.02 * db if db > -100 else self.noise
        if voiced:
            self.last_voice, self.last_voice_t = now, self.t
            if not self.speaking:
                self.started_t = self.started_t if self.started_t is not None else self.t
                if self.t - self.started_t >= self.min_speech:
                    self.speaking = True
                    return "start"
        else:
            if not self.speaking:
                self.started_t = None
            elif self.last_voice_t is not None and self.t - self.last_voice_t >= self.hang:
                self.speaking, self.started_t, self.ended_at = False, None, self.last_voice
                return "end"
        return None


class Player:
    """Walter's voice towards Telegram: 24 kHz chunks in, 48 kHz 10 ms frames out at real-time pace.

    `send(frame)` is the transport's coroutine. A response starts after `prebuffer_ms` of audio (or at once when it
    ends shorter); `flush()` drops everything not yet played (barge-in), and the frames counted as dropped say how
    much was cut. Backpressure: at most `max_s` seconds are kept; older audio is dropped (never a growing queue)."""

    def __init__(self, send, *, src_rate: int = 24000, prebuffer_ms: int = 60, max_s: float = 60.0, silence: bool = True):
        self.send, self.src_rate, self.rs = send, src_rate, Resampler(src_rate, TG_RATE)
        self.buf = bytearray()
        self.frames: collections.deque[bytes] = collections.deque()
        self.prebuffer = prebuffer_ms // FRAME_MS
        self.max_frames = int(max_s * 1000 / FRAME_MS)
        self.silence = silence
        self.playing = False
        self.response_done = False
        self.task: asyncio.Task | None = None
        self.on_first_frame = None          # callable(monotonic) when a response's first frame leaves
        self.stats = {"frames": 0, "dropped": 0, "underruns": 0, "flushes": 0, "late_ms_max": 0.0}
        self._first_pending = True

    def push(self, pcm24: bytes) -> None:
        self.buf += self.rs.process(pcm24)
        while len(self.buf) >= FRAME_BYTES:
            self.frames.append(bytes(self.buf[:FRAME_BYTES]))
            del self.buf[:FRAME_BYTES]
        while len(self.frames) > self.max_frames:
            self.frames.popleft()
            self.stats["dropped"] += 1

    def end_of_response(self) -> None:
        """The model finished this response: what remains is played even if shorter than the pre-buffer."""
        if self.buf:
            self.frames.append(bytes(self.buf).ljust(FRAME_BYTES, b"\x00"))
            self.buf.clear()
        self.response_done = True

    def flush(self) -> int:
        n = len(self.frames)
        self.frames.clear()
        self.buf.clear()
        self.rs = Resampler(self.src_rate, TG_RATE)
        self.playing, self.response_done, self._first_pending = False, False, True
        self.stats["flushes"] += 1
        self.stats["dropped"] += n
        return n

    @property
    def busy(self) -> bool:
        return bool(self.frames) or self.playing

    def start(self) -> None:
        if self.task is None:
            self.task = asyncio.ensure_future(self._run())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self.task = None

    async def _run(self) -> None:
        period = FRAME_MS / 1000
        silence = b"\x00" * FRAME_BYTES
        nxt = time.monotonic()
        while True:
            nxt += period
            if not self.playing and self.frames and (len(self.frames) >= self.prebuffer or self.response_done):
                self.playing = True
            if self.playing and self.frames:
                frame = self.frames.popleft()
                if self._first_pending:
                    self._first_pending = False
                    if self.on_first_frame:
                        try:
                            self.on_first_frame(time.monotonic())
                        except Exception:  # noqa: BLE001
                            pass
                await self.send(frame)
                self.stats["frames"] += 1
            else:
                if self.playing:
                    if self.response_done:
                        self.playing, self.response_done, self._first_pending = False, False, True
                    else:
                        self.stats["underruns"] += 1
                if self.silence:
                    await self.send(silence)
            delay = nxt - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            else:
                self.stats["late_ms_max"] = max(self.stats["late_ms_max"], -delay * 1000)
                if delay < -0.2:            # the loop fell behind (CPU): realign rather than burst
                    nxt = time.monotonic()


class Uplink:
    """The owner's voice towards the model: 48 kHz frames in, 16 kHz chunks of `chunk_ms` out."""

    def __init__(self, send, *, dst_rate: int = 16000, chunk_ms: int = 20):
        self.send, self.rs = send, Resampler(TG_RATE, dst_rate)
        self.chunk = dst_rate * chunk_ms // 1000 * 2
        self.buf = bytearray()

    async def push(self, pcm48: bytes) -> None:
        self.buf += self.rs.process(pcm48)
        while len(self.buf) >= self.chunk:
            out = bytes(self.buf[:self.chunk])
            del self.buf[:self.chunk]
            await self.send(out)
