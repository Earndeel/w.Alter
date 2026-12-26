"""Unit — audio path: resampling keeps the signal, the player paces 10 ms frames, drops stale audio on barge-in and
never grows without bound; the speech meter finds the edges of speech."""
import asyncio
import time

import numpy as np

from walter_voice import audio as A


def tone(freq, rate, seconds, amp=8000):
    t = np.arange(int(rate * seconds)) / rate
    return (amp * np.sin(2 * np.pi * freq * t)).astype("<i2").tobytes()


def peak_freq(pcm, rate):
    x = np.frombuffer(pcm, "<i2").astype(float)
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return np.fft.rfftfreq(len(x), 1 / rate)[int(spec.argmax())]


def test_resampler_keeps_length_and_pitch():
    rs, src = A.Resampler(48000, 16000), tone(440, 48000, 1.0)
    out = b"".join(rs.process(src[i:i + A.FRAME_BYTES]) for i in range(0, len(src), A.FRAME_BYTES))
    assert abs(len(out) / 2 - 16000) < 50
    assert abs(peak_freq(out[3200:], 16000) - 440) < 5
    up = A.Resampler(24000, 48000).process(tone(1000, 24000, 0.5))
    assert abs(len(up) / 2 - 24000) < 50 and abs(peak_freq(up[4800:], 48000) - 1000) < 5


def test_speech_meter_edges():
    m = A.SpeechMeter()
    loud, quiet = tone(300, 48000, 0.01, 6000), b"\x00" * A.FRAME_BYTES
    t, edges = 0.0, []
    for frame in [quiet] * 10 + [loud] * 30 + [quiet] * 50:
        e = m.feed(frame, now=t)
        if e:
            edges.append(e)
        t += 0.01
    assert edges == ["start", "end"]


def test_player_paces_flushes_and_bounds():
    async def run():
        sent = []

        async def send(f):
            sent.append((time.monotonic(), f))
        p = A.Player(send, max_s=1.0)
        p.push(tone(200, 24000, 0.5))
        p.end_of_response()
        p.start()
        await asyncio.sleep(0.25)
        voiced = [f for _, f in sent if any(f)]
        assert 15 <= len(voiced) <= 30                       # ~real time: 10 ms frames, not a burst
        assert all(len(f) == A.FRAME_BYTES for _, f in sent)
        dropped = p.flush()                                  # barge-in: the rest is never played
        assert dropped > 10 and not p.busy
        n = len(sent)
        await asyncio.sleep(0.05)
        assert all(not any(f) for _, f in sent[n:])          # only silence after the flush
        p.push(tone(200, 24000, 3.0))                        # more than max_s: older audio dropped
        assert len(p.frames) <= 100
        await p.stop()
        assert p.task is None
    asyncio.run(run())
