"""Simulated — whole calls through the service with a simulated Telegram (FakeTransport), a simulated
speech-to-speech session and a simulated Engine. No network, no model, no Telegram: these prove the wiring, the state
machine, the policy and the clean-up — not latency on a real call (see the README: real end-to-end tests)."""
import asyncio
import json
import os
import stat

import numpy as np
import pytest

from fakes import OWNER, FakeEngine, FakeRealtime, cfg, fake_context
from walter_voice import service as S
from walter_voice.transport import FakeTransport

STRANGER = 4242


def voice(seconds=0.3, amp=6000, rate=48000, freq=300):
    t = np.arange(int(rate * seconds)) / rate
    pcm = (amp * np.sin(2 * np.pi * freq * t)).astype("<i2").tobytes()
    return [pcm[i:i + 960] for i in range(0, len(pcm), 960)]


SILENCE = [b"\x00" * 960] * 60


def make(tmp_path, *, answer="answer", rt_fail=None, enabled=True, engine=None):
    FakeRealtime.instances.clear()
    tr = FakeTransport(answer=answer)
    notes = []
    secrets = {"token": "1session", "api_hash": "h"}
    svc = S.Service(cfg(tmp_path, enabled=enabled), transport_factory=lambda *a: tr,
                    realtime_factory=lambda: FakeRealtime(rt_fail), engine=engine or FakeEngine(),
                    notify=notes.append, secret=lambda part: secrets[part], context_builder=fake_context)
    return svc, tr, notes


async def until(cond, timeout=3.0):
    for _ in range(int(timeout / 0.01)):
        if cond():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not reached")


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 20))


def test_owner_call_end_to_end_with_tools_records_and_clean_teardown(tmp_path):
    async def go():
        eng = FakeEngine(ask_delay=0.2, ask_text="Ton prochain rendez-vous est demain à 10 h.")
        svc, tr, notes = make(tmp_path, engine=eng)
        await svc.connect()
        assert svc.status == "ready"
        await tr.ring(OWNER)
        await until(lambda: svc.call is not None and svc.call.state == "active")
        call, rt = svc.call, FakeRealtime.instances[-1]
        assert ("accept", OWNER) in tr.events
        assert rt.spec["instructions"].startswith("SOUL") and rt.spec["history"][0]["text"] == "Bonjour Walter"
        assert {t["name"] for t in rt.spec["tools"]} == {"walter", "stop_walter", "hang_up"}
        assert "Monsieur t'appelle" in rt.texts[0]
        # he speaks: his audio reaches the model at 16 kHz
        for f in voice(0.3) + SILENCE:
            tr.speak(OWNER, f)
        await until(lambda: rt.audio_in >= 9000)
        rt.event(type="transcript.in", text="Quel est mon prochain rendez-vous ?")
        rt.event(type="tool.call", call_id="c1", name="walter", arguments={"request": "Prochain rendez-vous de Monsieur"})
        # Walter speaks while the engine works (24 kHz in → 48 kHz 10 ms frames out)
        rt.event(type="transcript.out", text="Je regarde.")
        rt.say(b"\x10\x00" * 2400)
        rt.event(type="generation.done")
        await until(lambda: any(any(f) for f in tr.sent))
        await until(lambda: any(r["name"] == "walter" for r in rt.results))
        res = next(r for r in rt.results if r["name"] == "walter")
        assert res["output"]["answer"].startswith("Ton prochain rendez-vous") and res["scheduling"] == "when_idle"
        assert eng.asks[0]["text"] == "Prochain rendez-vous de Monsieur" and eng.asks[0]["sid"].endswith(f"chat-{OWNER}")
        # his words were journaled before the request was submitted
        assert eng.records and eng.records[0]["lines"][0] == {**eng.records[0]["lines"][0], "role": "user"}
        rt.event(type="transcript.out", text="Demain à 10 h.")
        rt.event(type="turn.done")
        await tr.remote_hangup(OWNER)
        await until(lambda: svc.call is None)
        assert rt.closed and call.player.task is None and all(t.done() for t in call.tasks)
        assert call.state == "ended" and call.end_reason == "remote_hangup"
        assert ("hangup", OWNER) not in tr.events                 # he hung up: nothing to discard
        said = [ln for r in eng.records for ln in r["lines"]]
        assert [ln["role"] for ln in said] == ["user", "assistant"]         # one model turn = one line
        assert said[1]["text"] == "Je regarde. Demain à 10 h."
        assert len({r["key"] for r in eng.records}) == len(eng.records)
        # metrics kept, never content
        files = list((tmp_path / "state" / "calls").glob("*.json"))
        assert len(files) == 1 and stat.S_IMODE(os.stat(files[0]).st_mode) == 0o600
        blob = files[0].read_text()
        assert "rendez-vous" not in blob and "Je regarde" not in blob
        m = json.loads(blob)["metrics"]
        assert m["answered"] and m["asks_done"] == 1 and m["model"]["model_id"] == "s2s-test"
        assert not notes
        await svc.stop()
    run(go())


def test_a_stranger_is_refused_and_no_model_session_is_opened(tmp_path):
    async def go():
        svc, tr, _ = make(tmp_path)
        await svc.connect()
        await tr.ring(STRANGER)
        await asyncio.sleep(0.05)
        assert ("decline", STRANGER) in tr.events and svc.call is None and not FakeRealtime.instances
        assert any(e["kind"] == "incoming_refused" for e in svc.events)
        assert str(STRANGER) not in json.dumps(list(svc.events))
        await svc.stop()
    run(go())


def test_feature_flag_off_refuses_the_owner_too_and_says_so(tmp_path):
    async def go():
        svc, tr, notes = make(tmp_path, enabled=False)
        await svc.connect()
        assert svc.status == "disabled"
        await tr.ring(OWNER)
        await asyncio.sleep(0.05)
        assert ("decline", OWNER) in tr.events and not FakeRealtime.instances
        assert notes and "désactivés" in notes[0]
        r = await svc.place("owner_request", "test", "k-off")
        assert r == {"ok": False, "placed": False, "reason": "disabled"}
        await svc.stop()
    run(go())


def test_no_voice_model_means_a_clean_refusal_never_a_silent_line(tmp_path):
    async def go():
        svc, tr, notes = make(tmp_path, rt_fail="no_model")
        await svc.connect()
        await tr.ring(OWNER)
        await until(lambda: notes)
        assert ("decline", OWNER) in tr.events and ("accept", OWNER) not in tr.events
        assert "no_model" in notes[0] and svc.call is None
        await svc.stop()
    run(go())


def test_barge_in_drops_stale_audio_and_a_fatal_model_error_ends_the_call(tmp_path):
    async def go():
        svc, tr, _ = make(tmp_path)
        await svc.connect()
        await tr.ring(OWNER)
        await until(lambda: svc.call is not None and svc.call.state == "active")
        call, rt = svc.call, FakeRealtime.instances[-1]
        rt.say(b"\x10\x00" * 24000 * 3)                          # 3 s of Walter speaking
        await until(lambda: call.player.busy and call.player.playing)
        for f in voice(0.2):                                     # he talks over Walter
            tr.speak(OWNER, f)
        await until(lambda: call._barge_at is not None)
        rt.event(type="interrupted")
        await until(lambda: call.player.stats["flushes"] == 1)
        assert call.player.stats["dropped"] > 200 and not call.player.frames
        assert call.metrics["barge_in_ms"] and call.metrics["barge_in_ms"][0] < 200
        rt.event(type="error", code="provider_down", fatal=True)
        await until(lambda: svc.call is None)
        assert call.end_reason == "voice_model_unavailable" and ("hangup", OWNER) in tr.events and rt.closed
        await svc.stop()
    run(go())


def test_interrupting_never_cancels_a_request_only_stop_walter_does(tmp_path):
    async def go():
        eng = FakeEngine(ask_delay=0.3)
        svc, tr, _ = make(tmp_path, engine=eng)
        await svc.connect()
        await tr.ring(OWNER)
        await until(lambda: svc.call is not None and svc.call.state == "active")
        rt = FakeRealtime.instances[-1]
        rt.event(type="tool.call", call_id="c1", name="walter", arguments={"request": "Envoie-moi le PDF dans le chat"})
        rt.event(type="interrupted")
        rt.event(type="tool.cancel", call_ids=["c1"])
        await until(lambda: any(r["name"] == "walter" for r in rt.results))
        assert not eng.cancels and eng.asks
        rt.event(type="tool.call", call_id="c2", name="stop_walter", arguments={"reason": "il a dit annule"})
        await until(lambda: any(r["name"] == "stop_walter" for r in rt.results))
        assert eng.cancels and eng.cancels[0].startswith("voix : Monsieur a demandé d'arrêter")
        rt.event(type="tool.call", call_id="c3", name="hang_up", arguments={})
        await until(lambda: any(r["name"] == "hang_up" for r in rt.results))
        assert svc.call is not None and rt.results[-1]["output"]["ok"] is False   # he hasn't spoken: stay on the line
        rt.event(type="transcript.in", text="Merci, au revoir.")
        rt.event(type="tool.call", call_id="c4", name="hang_up", arguments={})
        await until(lambda: svc.call is None)
        assert ("hangup", OWNER) in tr.events
        await svc.stop()
    run(go())


def test_a_second_call_while_busy_is_refused(tmp_path):
    async def go():
        svc, tr, _ = make(tmp_path)
        await svc.connect()
        await tr.ring(OWNER)
        await until(lambda: svc.call is not None and svc.call.state == "active")
        await tr.ring(OWNER)
        await asyncio.sleep(0.05)
        assert tr.events.count(("decline", OWNER)) == 1
        assert (await svc.place("owner_request", "x", "k-busy"))["reason"] == "busy"
        await tr.remote_hangup(OWNER)
        await svc.stop()
    run(go())


@pytest.mark.parametrize("answer,trigger,notified", [("answer", "owner_request", False), ("no_answer", "owner_request", True),
                                                     ("declined", "owner_request", True), ("no_answer", "scheduled", False)])
def test_outgoing_calls(tmp_path, answer, trigger, notified):
    async def go():
        svc, tr, notes = make(tmp_path, answer=answer)
        await svc.connect()
        r = await svc.place(trigger, "Rappel : appeler le notaire", "task:1:2026", wait=True)
        assert r["answered"] is (answer == "answer") and ("dial", OWNER) in tr.events
        if answer == "answer":
            await until(lambda: svc.call is not None and svc.call.state == "active")
            rt = FakeRealtime.instances[-1]
            assert "Raison de l'appel : Rappel : appeler le notaire" in rt.texts[0]
            await tr.remote_hangup(OWNER)
        await until(lambda: svc.call is None)
        assert bool(notes) is notified
        again = await svc.place(trigger, "Rappel : appeler le notaire", "task:1:2026", wait=True)
        assert again["replayed"] and tr.events.count(("dial", OWNER)) == 1      # never rings twice for one key
        hist = json.loads((tmp_path / "state" / "outgoing.json").read_text())
        assert hist[-1]["answered"] is (answer == "answer") and "notaire" not in json.dumps(hist)
        await svc.stop()
    run(go())


def test_the_interview_call_listens_patiently_and_other_calls_stay_quick(tmp_path):
    async def go():
        svc, tr, notes = make(tmp_path, answer="answer")
        await svc.connect()
        await svc.place("owner_request", "Entretien biographique : sa famille", "interview:1", wait=True)
        await until(lambda: svc.call is not None and svc.call.state == "active")
        vad = FakeRealtime.instances[-1].spec["vad"]
        assert vad["silence_ms"] >= 2000 and vad["end_sensitivity"] == "low"
        await tr.remote_hangup(OWNER)
        await until(lambda: svc.call is None)
        await svc.place("owner_request", "Rappel : appeler le notaire", "task:2", wait=True)
        await until(lambda: svc.call is not None and svc.call.state == "active")
        assert FakeRealtime.instances[-1].spec["vad"] == {"silence_ms": 500, "prefix_ms": 100}
        await tr.remote_hangup(OWNER)
        await until(lambda: svc.call is None)
        await svc.stop()
    run(go())


def test_his_scheduled_calls_still_ring_after_unanswered_ones(tmp_path):
    async def go():
        svc, tr, _ = make(tmp_path, answer="no_answer")
        await svc.connect()
        for i in range(2):
            await svc.place("scheduled", "r", f"k{i}", wait=True)
            await until(lambda: svc.call is None)
        assert (await svc.place("scheduled", "r", "k3"))["placed"] is True       # no « ignored calls » rule for his
        await until(lambda: svc.call is None)
        assert (await svc.place("autonomous", "r", "k4"))["reason"] == "autonomous_calls_off"
        await svc.stop()
    run(go())


def test_signed_out_and_revoked_sessions(tmp_path):
    async def go():
        svc, tr, notes = make(tmp_path)
        svc.secret = lambda part: S.SIGNED_OUT if part == "token" else "h"
        await svc.connect()
        assert svc.status == "signed_out" and svc.transport is None and not notes

        class Revoked(FakeTransport):
            async def start(self):
                raise S.NotAuthorized("x")
        svc.secret = lambda part: "1old"
        svc.transport_factory = lambda *a: Revoked()
        await svc.connect()
        await svc.connect()
        assert svc.status == "signed_out" and len(notes) == 1 and "reconnecte" in notes[0]
        assert (await svc.place("owner_request", "x", "k"))["reason"] == "signed_out"
        await svc.stop()
    run(go())


def test_hello_writes_to_the_owner_only_once_signed_in(tmp_path):
    async def go():
        svc, tr, _ = make(tmp_path)
        assert (await svc.greet())["ok"] is False          # not connected yet
        await svc.connect()
        assert (await svc.greet())["ok"] is True
        assert tr.events.count(("greet", OWNER)) == 1
        assert svc.full_status()["account"] == {"first_name": "Walter", "username": ""}
        await svc.stop()
    run(go())


def test_hello_to_an_unmet_owner_sends_the_account_link_via_the_bot(tmp_path):
    async def go():
        svc, tr, notes = make(tmp_path, answer="unknown_peer")
        await svc.connect()
        svc.account["phone"] = "66000000000"
        r = await svc.greet()
        assert r == {"ok": False, "reason": "unknown_peer", "link_sent": True}
        assert notes and "https://t.me/+66000000000" in notes[-1]
        assert "phone" not in svc.full_status()["account"]
        await svc.stop()
    run(go())


def test_rename_sets_the_account_profile_name(tmp_path):
    async def go():
        svc, tr, _ = make(tmp_path)
        assert (await svc.rename("W.Alter"))["ok"] is False          # not connected
        await svc.connect()
        assert (await svc.rename("  W.Alter "))["ok"] is True
        assert ("rename", "W.Alter", "") in tr.events and svc.full_status()["account"]["first_name"] == "W.Alter"
        await svc.stop()
    run(go())


def test_owner_is_kept_in_the_account_contacts_once(tmp_path):
    async def go():
        svc, tr, _ = make(tmp_path)
        await svc.connect()
        await until(lambda: ("contact", OWNER) in tr.events)
        await svc.keep_owner()
        assert tr.events.count(("contact", OWNER)) == 1
        await svc.stop()
    run(go())
