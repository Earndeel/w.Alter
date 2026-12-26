"""Dot in the Portal (owner 2026-12-14): one conversation mirrors his Dot room — sends, Dot's messages and images,
his messages written elsewhere, Dot's approvals as cards answered in the Dot page. Offline (fake walter-llm door)."""
import asyncio
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walter_engine import api  # noqa: E402

from test_decisions_pane import _open, engine  # noqa: E402,F401


class Room:
    """The walter-llm /v1/web/dot door over a fake room."""

    def __init__(self):
        self.msgs, self.calls, self.n = [], [], 0

    def add(self, author, text="", **extra):
        self.n += 1
        m = {"id": f"m{self.n}", "at": f"t{self.n}", "updated": f"u{self.n}", "author": author, "text": text,
             "attachments": [], **extra}
        self.msgs.append(m)
        return m

    async def call(self, op, timeout=60, **body):
        self.calls.append((op, body))
        if op == "messages":
            return {"ok": True, "messages": self.msgs[-int(body.get("limit") or 30):]}
        if op == "send":
            m = self.add("owner", body["text"], attachments=[{"kind": "file", "name": f["name"]} for f in body.get("files") or []])
            return {"ok": True, "message_id": m["id"]}
        if op == "file":
            return {"ok": True, "mime": "image/png", "data": base64.b64encode(b"\x89PNG fake").decode()}
        if op == "answer":
            for m in self.msgs:
                if m["id"] == body["message_id"]:
                    m["approval"] = {**m["approval"], "answered": True, "status": "resolved",
                                     "response": {"action": "accept", "persist": "session"}}
                    m["updated"] += "+"
            return {"ok": True, "status": "resolved"}
        return {"ok": False, "error": "unknown_op"}


def _setup(engine, tmp_path, monkeypatch):
    engine.s.api_state = tmp_path / "api"
    door = api.EngineApi(engine, engine.s)
    sid = _open(door)["session_id"]
    a = door.agent(door.row(sid))
    room = Room()
    monkeypatch.setattr(engine.dot, "call", room.call)
    monkeypatch.setattr(engine.dot, "watch", lambda ag: None)        # no background follower in a test
    return door, sid, a, room


def _shown(door, sid):
    return [(e["type"], e.get("text"), e.get("via")) for e in door.history({"session_id": sid})["events"]]


def test_his_message_goes_to_dot_then_dots_answers_arrive_in_the_conversation(engine, tmp_path, monkeypatch):
    door, sid, a, room = _setup(engine, tmp_path, monkeypatch)
    room.add("dot", "ancien message d'avant le Portal")
    st = asyncio.run(engine.dot.turn(a, 1, "Fais le point", []))
    assert st[0] == "ok" and room.calls[-1] == ("send", {"text": "Fais le point"})
    assert engine.dot.session_id() == a.sid
    assert asyncio.run(door.op({"version": 1, "op": "dot.session"}))["session_id"] == sid
    room.add("dot", "Je regarde.")
    room.add("dot", "Voilà le résultat", attachments=[{"kind": "file", "file_id": "f1", "name": "capture.png",
                                                       "mime": "image/png", "url": "https://chatgpt.com/x"},
                                                      {"kind": "link", "url": "https://ex.site", "title": "Le site"}])
    room.add("owner", "écrit depuis mon téléphone")
    assert asyncio.run(engine.dot.sync(a)) is True
    shown = _shown(door, sid)
    texts = [t for _, t, _ in shown]
    assert not any("ancien message" in (t or "") for t in texts)          # the room before: read there, not copied
    assert texts.count("Fais le point") == 0                                # his Portal words are the turn's own message
    dot = [t for k, t, v in shown if k == "message.assistant" and v == "dot"]
    assert dot[0] == "Je regarde." and "![capture.png](/files/" in dot[1] and "[Le site](https://ex.site)" in dot[1]
    assert ("message.user", "écrit depuis mon téléphone", "dot-app") in shown
    assert asyncio.run(engine.dot.sync(a)) is False                         # nothing new: nothing twice


def test_dots_approval_is_a_card_answered_in_the_dot_page(engine, tmp_path, monkeypatch):
    door, sid, a, room = _setup(engine, tmp_path, monkeypatch)
    asyncio.run(engine.dot.turn(a, 1, "Télécharge le fichier", []))
    events = []
    engine.approval_listeners.add(lambda s, ev: events.append(ev))
    m = room.add("dot", "Allow download?", approval={
        "status": "pending", "message": "Allow download from http://127.0.0.1:4183?", "tool": "Download browser files",
        "connector": "Browser use", "answered": False, "response": None,
        "options": [{"decision": "always_allow", "label": "Toujours autoriser", "style": "secondary"},
                    {"decision": "allow_once", "label": "Autoriser une fois", "style": "primary"},
                    {"decision": "allow_session", "label": "Pour cette session", "style": "secondary"},
                    {"decision": "deny", "label": "Refuser", "style": "danger"}]})
    asyncio.run(engine.dot.sync(a))
    rid = "dot:" + m["id"]
    req = next(e for e in events if e["type"] == "approval.requested")
    assert req["request_id"] == rid and len(req["options"]) == 4 and req["via"] == "dot"
    assert any(v["request_id"] == rid for v in asyncio.run(door.op({"version": 1, "op": "approval.list"}))["approvals"])
    out = asyncio.run(door.op({"version": 1, "op": "approval.answer", "request_id": rid, "decision": "allow_session",
                               "principal": {"kind": "test", "id": "e2e"}}))
    assert out["accepted"] and room.calls[-1] == ("answer", {"message_id": m["id"], "decision": "allow_session"})
    assert rid not in engine.approvals and events[-1] == {"type": "approval.answered", "request_id": rid,
                                                          "decision": "allow_once"}
    asyncio.run(engine.dot.sync(a))                                         # its update in the room: nothing twice
    assert sum(1 for e in events if e["type"] == "approval.answered") == 1


def test_an_approval_answered_on_another_screen_closes_its_card(engine, tmp_path, monkeypatch):
    door, sid, a, room = _setup(engine, tmp_path, monkeypatch)
    asyncio.run(engine.dot.turn(a, 1, "go", []))
    events = []
    engine.approval_listeners.add(lambda s, ev: events.append(ev))
    m = room.add("dot", "ok?", approval={"status": "pending", "message": "ok?", "tool": "t", "answered": False,
                                         "options": [], "response": None})
    asyncio.run(engine.dot.sync(a))
    m["approval"] = {**m["approval"], "answered": True, "response": {"action": "decline"}}
    m["updated"] += "+"
    asyncio.run(engine.dot.sync(a))
    assert events[-1]["type"] == "approval.answered" and events[-1]["decision"] == "deny"
    assert ("dot:" + m["id"]) not in engine.approvals


def test_a_failed_send_says_so_in_the_conversation(engine, tmp_path, monkeypatch):
    door, sid, a, room = _setup(engine, tmp_path, monkeypatch)

    async def down(op, timeout=60, **body):
        return {"ok": False, "error": "service_http_503"} if op == "send" else {"ok": True, "messages": []}
    monkeypatch.setattr(engine.dot, "call", down)
    st = asyncio.run(engine.dot.turn(a, 1, "allô", []))
    assert st[0] == "error"
    assert any(k == "notice" and "Dot n'a pas reçu" in (t or "") for k, t, _ in _shown(door, sid))


# ── the Dot tab (owner 2026-12-16): badge when Dot wrote, the whole room on demand ──
class OldRoom(Room):
    """A room with a past (ISO times, as the service gives them) and the service's paging (before, at most 30)."""

    def add_at(self, author, iso, text="", **extra):
        m = self.add(author, text, **extra)
        m["at"] = iso
        return m

    async def call(self, op, timeout=60, **body):
        if op == "messages":
            self.calls.append((op, body))
            limit = int(body.get("limit") or 30)
            assert limit <= 30                                        # the service answers 422 above 30
            msgs = self.msgs
            if body.get("before"):
                msgs = msgs[:[m["id"] for m in msgs].index(body["before"])]
            return {"ok": True, "messages": msgs[-limit:]}
        return await super().call(op, timeout, **body)


def test_dot_words_count_as_unread_until_he_looks(engine, tmp_path, monkeypatch):
    door, sid, a, room = _setup(engine, tmp_path, monkeypatch)
    asyncio.run(engine.dot.turn(a, 1, "Salut", []))
    room.add("dot", "Premier")
    room.add("dot", "Second")
    room.add("owner", "écrit ailleurs")
    asyncio.run(engine.dot.sync(a))
    st = asyncio.run(door.op({"version": 1, "op": "dot.status"}))
    assert st["session_id"] == sid and st["unread"] == 2 and st["last"]["text"] == "Second"
    asyncio.run(door.op({"version": 1, "op": "dot.seen"}))
    assert asyncio.run(door.op({"version": 1, "op": "dot.status"}))["unread"] == 0


def test_the_room_before_the_conversation_is_read_page_by_page(engine, tmp_path, monkeypatch):
    door, sid, a, _ = _setup(engine, tmp_path, monkeypatch)
    room = OldRoom()
    monkeypatch.setattr(engine.dot, "call", room.call)
    for i in range(40):                                               # 40 old messages, two of them with an image
        extra = {"attachments": [{"kind": "file", "file_id": f"f{i}", "name": f"img{i}.png", "mime": "image/png",
                                  "url": "https://chatgpt.com/x"}]} if i in (3, 35) else {}
        room.add_at("dot" if i % 2 else "owner", f"2026-12-02T10:{i:02d}:00Z", f"vieux {i}", **extra)
    asyncio.run(engine.dot.turn(a, 1, "Salut", []))                   # the conversation starts now
    room.add_at("dot", "2099-01-01T00:00:00Z", "nouveau")
    asyncio.run(engine.dot.sync(a))
    cards = len([e for e in door.history({"session_id": sid})["events"] if e["type"] == "deliverable"])
    p1 = asyncio.run(door.op({"version": 1, "op": "dot.older", "session_id": sid}))
    texts = [e["text"].split("\n")[0] for e in p1["events"]]
    assert "nouveau" not in texts and "Salut" not in texts             # what the conversation shows is not repeated
    assert texts[-1] == "vieux 39" and p1["cursor"]
    assert p1["events"][-5]["type"] == "message.assistant" and "![img35.png](/files/" in p1["events"][-5]["text"]
    p2 = asyncio.run(door.op({"version": 1, "op": "dot.older", "session_id": sid, "cursor": p1["cursor"]}))
    assert p2["events"][0]["text"] == "vieux 0" and p2["cursor"] is None
    assert len(p1["events"]) + len(p2["events"]) == 40
    again = asyncio.run(door.op({"version": 1, "op": "dot.older", "session_id": sid}))
    assert again["events"][-5]["text"] == p1["events"][-5]["text"]   # an image read again keeps its link
    assert len([e for e in door.history({"session_id": sid})["events"] if e["type"] == "deliverable"]) == cards
    # its file is fetched only when the Portal shows it, then kept
    import re
    key = re.search(r"/files/dot([0-9a-f]+)/img35\.png", p1["events"][-5]["text"]).group(1)
    assert not any(op == "file" for op, _ in room.calls)
    path = asyncio.run(engine.dot.resolve(key))
    assert path.read_bytes() == b"\x89PNG fake" and [op for op, _ in room.calls].count("file") == 1
    assert asyncio.run(engine.dot.resolve(key)) == path and [op for op, _ in room.calls].count("file") == 1
    assert asyncio.run(engine.dot.resolve("0" * 32)) is None


def test_dots_choices_come_with_its_message(engine, tmp_path, monkeypatch):
    door, sid, a, room = _setup(engine, tmp_path, monkeypatch)
    asyncio.run(engine.dot.turn(a, 1, "Salut", []))
    room.add("dot", "On garde ces cinq vues ?", choices=["Valider les 5 cadrages", "Ajouter la macro 05"])
    room.add("owner", "Valider les 5 cadrages")
    asyncio.run(engine.dot.sync(a))
    ev = [e for e in door.history({"session_id": sid})["events"] if e["type"] == "message.assistant"][-1]
    assert ev["choices"] == ["Valider les 5 cadrages", "Ajouter la macro 05"]
    st = asyncio.run(door.op({"version": 1, "op": "dot.status"}))
    assert st["owner_at"] == room.msgs[-1]["at"]                     # he answered elsewhere: the Mac app stays quiet


def test_a_rebuilt_dot_tab_shows_the_whole_room_and_loses_nothing(engine, tmp_path, monkeypatch):
    door, sid, a, _ = _setup(engine, tmp_path, monkeypatch)
    room = OldRoom()
    monkeypatch.setattr(engine.dot, "call", room.call)
    for i in range(45):
        room.add_at("dot", f"2026-12-02T10:{i:02d}:00Z", f"vieux {i}")
    engine.dot.rebind(a)
    asyncio.run(engine.dot.sync(a))                                   # primes: nothing copied
    assert not [e for e in door.history({"session_id": sid})["events"] if e["type"] == "message.assistant"]
    p1 = asyncio.run(door.op({"version": 1, "op": "dot.older", "session_id": sid}))
    p2 = asyncio.run(door.op({"version": 1, "op": "dot.older", "session_id": sid, "cursor": p1["cursor"]}))
    assert len(p1["events"]) + len(p2["events"]) == 45 and p2["cursor"] is None
    for i in range(70):                                               # far more than one read while it was not read
        room.add_at("dot", f"2099-01-01T00:{i // 60:02d}:{i % 60:02d}Z", f"neuf {i}")
    asyncio.run(engine.dot.sync(a))
    got = [e["text"] for e in door.history({"session_id": sid})["events"] if e["type"] == "message.assistant"]
    assert got == [f"neuf {i}" for i in range(70)]


def test_a_video_from_dot_is_one_card_after_its_words(engine, tmp_path, monkeypatch):
    """17/12: a non-image file came twice (its card above the words + a link chip below): one card, after the words."""
    door, sid, a, room = _setup(engine, tmp_path, monkeypatch)
    asyncio.run(engine.dot.turn(a, 1, "Fais la vidéo", []))
    room.add("dot", "Le nouvel essai n'est pas fidèle.", attachments=[{"kind": "file", "file_id": "v1",
                                                                       "name": "Covent.mp4", "mime": "video/mp4",
                                                                       "url": "https://chatgpt.com/v"}])
    assert asyncio.run(engine.dot.sync(a)) is True
    evs = door.history({"session_id": sid})["events"]
    words = [i for i, e in enumerate(evs) if e["type"] == "message.assistant" and e.get("via") == "dot"]
    cards = [i for i, e in enumerate(evs) if e["type"] == "deliverable"]
    assert len(words) == 1 and len(cards) == 1 and cards[0] > words[0]
    assert "Covent.mp4" not in evs[words[0]]["text"]


def test_his_files_go_to_dot_as_files_even_without_words(engine, tmp_path, monkeypatch):
    """17/12: « je peux pas envoyer de fichier sur Dot » — his files travel to the Dot page, with or without words."""
    door, sid, a, room = _setup(engine, tmp_path, monkeypatch)
    f = tmp_path / "ecrin.jpg"
    f.write_bytes(b"\xff\xd8 fake jpeg")
    st = asyncio.run(engine.dot.turn(a, 1, "Pars de cette image", [f]))
    op, body = room.calls[-1]
    assert st[0] == "ok" and op == "send" and body["text"] == "Pars de cette image"
    assert [x["name"] for x in body["files"]] == ["ecrin.jpg"] and base64.b64decode(body["files"][0]["data"]) == f.read_bytes()
    st = asyncio.run(engine.dot.turn(a, 2, "", [f]))
    assert st[0] == "ok" and room.calls[-1][1]["text"] == "" and len(room.calls[-1][1]["files"]) == 1
    assert not any("ne partent pas" in (t or "") for _, t, _ in _shown(door, sid))


def test_a_voice_call_is_its_summary_on_dots_side_never_his_words(engine, tmp_path, monkeypatch):
    """Owner 2026-12-18: « Summarizing your call… » showed as if he had written it."""
    from datetime import datetime, timezone
    door, sid, a, room = _setup(engine, tmp_path, monkeypatch)
    asyncio.run(engine.dot.turn(a, 1, "Salut", []))
    now = datetime.now(timezone.utc).isoformat()
    m = room.add("owner", "Summarizing your call…", call={"seconds": 95, "outcome": "ended", "pending": True})
    m["at"] = now
    unread = engine.dot.st["unread"]
    asyncio.run(engine.dot.sync(a))
    assert not any("Summarizing" in (t or "") or "Appel vocal" in (t or "") for _, t, _ in _shown(door, sid))
    m.update(text="Vous avez revu le projet.", updated="u+", call={"seconds": 95, "outcome": "ended", "pending": False})
    asyncio.run(engine.dot.sync(a))
    asyncio.run(engine.dot.sync(a))
    calls = [x for x in _shown(door, sid) if "Appel vocal" in (x[1] or "")]
    assert calls == [("message.assistant", "**Appel vocal avec Dot · 1 min 35 s**\n\nVous avez revu le projet.", "dot")]
    assert engine.dot.st["unread"] == unread                         # his own call is not a new message from Dot
    old = room.add("owner", "Summarizing your call…", call={"seconds": 0, "outcome": "ended", "pending": True})
    old["at"] = "2026-12-01T00:00:00Z"                                # the summary never came: the call alone
    asyncio.run(engine.dot.sync(a))
    assert _shown(door, sid)[-1][1] == "**Appel vocal avec Dot**"
    a.session.append("user/message", {"text": "Summarizing your call…", "turn": 1,
                                      "source": {"kind": "user", "route": "dot", "via": "dot-app"}})
    assert not any("Summarizing" in (t or "") for _, t, _ in _shown(door, sid))      # a copy made before the fix
