"""Telegram native conversational UX (2026-12-01): native replies both ways, drafts with the stop button, rich
messages with fallback, albums, edits, corrections that join the running turn, reactions. Offline (fake Telegram,
fake engine): these prove the door's logic, not Telegram's rendering — that is checked on the real bot."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bot as B  # noqa: E402
from test_bot import CHAT, OWNER, FakeEngine, FakeTg, msg  # noqa: E402

SID = f"telegram/monsieur/chat-{CHAT}"


class RichTg(FakeTg):
    def __init__(self):
        super().__init__()
        self.no_rich = False
        self.refuse_rich = False
        self.no_drafts = False

    def call(self, method, payload=None, timeout=30):
        if method == "sendRichMessage" and self.no_rich:
            raise B.TelegramError("Not Found: method not found", 404)
        if method == "sendRichMessage" and self.refuse_rich:
            raise B.TelegramError("Bad Request: can't parse rich message", 400)
        if method == "sendMessageDraft" and self.no_drafts:
            raise B.TelegramError("Not Found: method not found", 404)
        return super().call(method, payload, timeout)

    def of(self, method):
        return [p for m, p in self.calls if m == method]


@pytest.fixture
def door(tmp_path, monkeypatch):
    monkeypatch.setattr(B.Bot, "follow", lambda self, chat, sid: None)
    monkeypatch.setattr(B.Bot, "react", lambda self, chat, mid, emoji: self.tg.calls.append(
        ("setMessageReaction", {"message_id": mid, "emoji": emoji})))
    s = {"owner_ids": [OWNER], "account": "monsieur", "grant": "g", "ux": {"draft_interval_s": 0, "album_wait_s": 0.05}}
    return B.Bot(s, RichTg(), FakeEngine(), B.State(str(tmp_path)))


def submits(door):
    return [o for o in door.engine.ops if o["op"] in ("turn.submit", "turn.steer")]


def answer(door, text, request_id, **ev):
    door.on_event(CHAT, SID, {"type": "turn.started", "request_id": request_id, **ev})
    door.on_event(CHAT, SID, {"type": "message.assistant", "text": text})
    door.on_event(CHAT, SID, {"type": "turn.ended", "status": "ok"})
    return door.tg.n


# ── native replies, incoming ──
def test_a_reply_to_an_older_answer_names_its_exchange_and_quotes_as_data(door):
    door.handle(msg("Le devis du plombier ?", 10))
    first = answer(door, "Il est à **840 €**.", f"tg-{CHAT}-10")
    door.handle(msg("Et la météo ?", 12))
    answer(door, "Pluie demain.", f"tg-{CHAT}-12")
    door.handle(msg("ok on le prend", 14, reply_to_message={"message_id": first, "from": {"id": 9, "is_bot": True},
                                                          "text": "Il est à 840 €."},
                    quote={"text": "840 €", "position": 9}))
    s = submits(door)[-1]
    assert s["message"]["reply_to"] == {"role": "assistant", "request_id": f"tg-{CHAT}-10", "quote": "840 €",
                                        "excerpt": "Il est à 840 €."}
    assert s["message"]["text"].startswith("[Monsieur répond à ton message : « Il est à 840 €. » — passage cité : « 840 € »]")
    assert s["message"]["text"].endswith("ok on le prend")


def test_a_reply_to_walters_last_message_needs_no_marker(door):
    door.handle(msg("Le devis ?", 10))
    last = answer(door, "840 €.", f"tg-{CHAT}-10")
    door.handle(msg("oui", 11, reply_to_message={"message_id": last, "from": {"is_bot": True}, "text": "840 €."}))
    s = submits(door)[-1]
    assert s["message"]["text"] == "oui" and s["message"]["reply_to"]["request_id"] == f"tg-{CHAT}-10"


def test_a_reply_to_a_message_older_than_the_ledger_keeps_the_text_shown(door):
    door.handle(msg("oui", 20, reply_to_message={"message_id": 3, "from": {"id": OWNER}, "text": "ma vieille question"}))
    ref = submits(door)[-1]["message"]["reply_to"]
    assert ref == {"role": "owner", "request_id": f"tg-{CHAT}-3", "excerpt": "ma vieille question"}


def test_without_a_reply_the_message_is_unchanged(door):
    door.handle(msg("Bonjour", 30))
    s = submits(door)[-1]
    assert s == {"op": "turn.submit", "session_id": SID, "message": {"text": "Bonjour"}, "channel": "owner",
                 "idempotency_key": f"tg-{CHAT}-30"}


# ── native replies, outgoing ──
def test_an_answer_replies_to_its_request_only_once_another_answer_came_between(door):
    door.handle(msg("A ?", 40))
    answer(door, "réponse A", f"tg-{CHAT}-40")
    assert "reply_parameters" not in door.tg.of("sendRichMessage")[-1]          # adjacent: a plain answer
    door.handle(msg("B ?", 42))
    door.handle(msg("C ?", 43))
    answer(door, "réponse B", f"tg-{CHAT}-42")
    answer(door, "réponse C", f"tg-{CHAT}-43")
    assert door.tg.of("sendRichMessage")[-1]["reply_parameters"] == {"message_id": 43, "allow_sending_without_reply": True}


def test_a_late_result_answers_the_message_its_job_served(door):
    door.on_event(CHAT, SID, {"type": "turn.started", "origin_request_id": f"tg-{CHAT}-50"})
    door.on_event(CHAT, SID, {"type": "message.assistant", "text": "La vidéo est prête."})
    door.on_event(CHAT, SID, {"type": "turn.ended", "status": "ok"})
    assert door.tg.of("sendRichMessage")[-1]["reply_parameters"]["message_id"] == 50
    assert B.request_message(CHAT, "tg-999-50") is None and B.request_message(CHAT, f"tg-{CHAT}-7-e123") == 7


# ── drafts, stop, rich ──
def test_the_answer_streams_as_a_native_draft_then_lands_as_a_rich_message(door):
    door.on_event(CHAT, SID, {"type": "turn.started", "request_id": f"tg-{CHAT}-60"})
    door.on_event(CHAT, SID, {"type": "tool.called", "name": "mcp__walter__memory_search"})
    door.on_event(CHAT, SID, {"type": "message.delta", "text": "Voici "})
    door.on_event(CHAT, SID, {"type": "message.delta", "text": "le tableau"})
    drafts = door.tg.of("sendMessageDraft")
    assert drafts and drafts[0]["text"] == "⏳ 🧠 mémoire" and drafts[0]["can_stop"]
    assert drafts[-1]["text"] == "⏳ 🧠 mémoire\n\nVoici le tableau"
    assert len({d["draft_id"] for d in drafts}) == 1 and drafts[0]["draft_id"] != 0
    assert not door.tg.of("sendMessage")                                         # no status message any more
    door.on_event(CHAT, SID, {"type": "message.assistant", "text": "| a | b |\n|---|---|\n| 1 | 2 |"})
    door.on_event(CHAT, SID, {"type": "turn.ended", "status": "ok"})
    assert door.tg.of("sendRichMessage")[-1]["rich_message"] == {"markdown": "| a | b |\n|---|---|\n| 1 | 2 |"}
    assert not door.drafts


def test_the_stop_button_cancels_the_turn_and_keeps_what_was_written(door):
    door.on_event(CHAT, SID, {"type": "turn.started", "request_id": f"tg-{CHAT}-70"})
    door.on_event(CHAT, SID, {"type": "message.delta", "text": "Je commence la liste"})
    did = door.tg.of("sendMessageDraft")[-1]["draft_id"]
    door.handle({"update_id": 1, "stopped_message_generation": {"chat": {"id": 999}, "draft_id": did}})
    assert not [o for o in door.engine.ops if o["op"] == "turn.cancel"]           # another chat: nothing
    door.handle({"update_id": 2, "stopped_message_generation": {"chat": {"id": CHAT}, "draft_id": did}})
    assert door.engine.ops[-1] == {"op": "turn.cancel", "session_id": SID, "reason": "telegram stop button"}
    door.on_event(CHAT, SID, {"type": "turn.ended", "status": "cancelled"})
    assert door.tg.sent()[-1] == "Je commence la liste\n\n⏹ Interrompu."


def test_stop_alone_while_walter_works_is_the_stop_button(door):
    door.sessions[CHAT] = SID
    door.handle(msg("stop", 80))
    assert submits(door)                                           # nothing running: an ordinary message
    door.on_event(CHAT, SID, {"type": "turn.started", "request_id": f"tg-{CHAT}-81"})
    door.handle(msg("Arrête !", 82))
    assert door.engine.ops[-1]["op"] == "turn.cancel"


def test_without_rich_messages_or_drafts_the_door_falls_back_to_what_it_did(door):
    door.tg.no_rich = door.tg.no_drafts = True
    door.on_event(CHAT, SID, {"type": "turn.started", "request_id": f"tg-{CHAT}-90"})
    door.on_event(CHAT, SID, {"type": "tool.called", "name": "mcp__walter__memory_search"})
    door.on_event(CHAT, SID, {"type": "message.assistant", "text": "**ok**"})
    door.on_event(CHAT, SID, {"type": "turn.ended", "status": "ok"})
    assert not door.drafts_ok and not door.rich_ok
    sends = door.tg.of("sendMessage")
    assert sends[0]["text"] == "⏳ 🧠 mémoire" and sends[-1]["text"] == "<b>ok</b>"


def test_a_rich_message_telegram_cannot_parse_goes_as_html_and_rich_stays_on(door):
    door.tg.refuse_rich = True
    door.send(CHAT, "**gras**", rich=True)
    assert door.tg.of("sendMessage")[-1]["text"] == "<b>gras</b>" and door.rich_ok


# ── grouping, corrections, edits ──
def test_an_album_is_one_message_for_the_engine(door, monkeypatch):
    monkeypatch.setattr(B.Bot, "attachment", lambda self, chat, m: f"[photo {m['message_id']}]")
    for mid in (101, 100, 102):
        door.handle(msg("", mid, media_group_id="g1", photo=[{"file_id": "f"}],
                        **({"caption": "mes factures"} if mid == 100 else {})))
    assert not submits(door)
    time.sleep(0.3)
    s = submits(door)
    assert len(s) == 1 and s[0]["idempotency_key"] == f"tg-{CHAT}-100"
    assert s[0]["message"]["text"] == "[photo 100]\n[photo 101]\n[photo 102]\n\nmes factures"


def test_a_correction_while_walter_starts_joins_the_turn_anything_else_waits_marked(door):
    door.handle(msg("Réserve une table pour 4", 110))
    door.on_event(CHAT, SID, {"type": "turn.started", "request_id": f"tg-{CHAT}-110"})
    door.handle(msg("non pour 5", 111))
    assert submits(door)[-1]["op"] == "turn.steer"
    door.handle(msg("Au fait, la météo de demain ?", 112))
    assert submits(door)[-1]["op"] == "turn.submit"
    assert ("setMessageReaction", {"message_id": 112, "emoji": "👀"}) in door.tg.calls
    door.on_event(CHAT, SID, {"type": "turn.ended", "status": "ok"})
    door.on_event(CHAT, SID, {"type": "turn.started", "request_id": f"tg-{CHAT}-112"})
    assert ("setMessageReaction", {"message_id": 112, "emoji": None}) in door.tg.calls


def test_an_edit_corrects_its_exchange_never_duplicates_and_a_typo_changes_nothing(door):
    door.handle(msg("Envoie le devis à Paul demain", 120))
    edit = {"message_id": 120, "from": {"id": OWNER}, "chat": {"id": CHAT, "type": "private"}, "edit_date": 5}
    door.handle({"update_id": 2, "edited_message": {**edit, "text": "Envoie le devis à Paul demain."}})
    assert len(submits(door)) == 1                                            # minor: nothing
    door.handle({"update_id": 3, "edited_message": {**edit, "text": "Envoie le devis à Marie lundi", "edit_date": 6}})
    s = submits(door)[-1]
    assert s["op"] == "turn.submit" and s["idempotency_key"] == f"tg-{CHAT}-120-e6"
    assert "Marie lundi" in s["message"]["text"] and "Ne refais pas une action externe" in s["message"]["text"]
    door.on_event(CHAT, SID, {"type": "turn.started", "request_id": f"tg-{CHAT}-120"})
    door.handle({"update_id": 4, "edited_message": {**edit, "text": "Envoie le devis à Jean mardi", "edit_date": 7}})
    assert submits(door)[-1]["op"] == "turn.steer"                            # its own turn is running
    door.handle({"update_id": 5, "edited_message": {**edit, "message_id": 1, "text": "inconnu"}})
    assert len(submits(door)) == 3                                            # unknown to the ledger: nothing


# ── reactions ──
def test_the_owners_reaction_is_a_signal_given_with_his_next_message(door):
    door.handle(msg("Résume", 130))
    out = answer(door, "Voici le résumé de la réunion.", f"tg-{CHAT}-130")
    door.handle({"update_id": 9, "message_reaction": {"chat": {"id": CHAT}, "message_id": out, "user": {"id": 999},
                                                      "new_reaction": [{"type": "emoji", "emoji": "👎"}]}})
    assert not door.feedback                                                  # a stranger: nothing
    door.handle({"update_id": 10, "message_reaction": {"chat": {"id": CHAT}, "message_id": out, "user": {"id": OWNER},
                                                       "new_reaction": [{"type": "emoji", "emoji": "👍"}]}})
    assert not [o for o in submits(door) if "👍" in o["message"]["text"]]     # never a turn of its own
    door.handle(msg("merci", 132))
    assert submits(door)[-1]["message"]["text"] == (
        "[Réactions de Monsieur depuis ton dernier message : 👍 sur ton message « Voici le résumé de la réunion. »]\nmerci")


def test_the_ledger_is_private_and_keeps_both_directions(door):
    door.handle(msg("Bonjour", 140))
    out = answer(door, "Bonjour Monsieur", f"tg-{CHAT}-140")
    st = (door.state.dir / "messages.db").stat()
    assert oct(st.st_mode & 0o777) == "0o600"
    assert door.ledger.get(CHAT, 140)["dir"] == "in" and door.ledger.get(CHAT, out)["kind"] == "answer"
    assert door.ledger.get(CHAT, out)["request_id"] == f"tg-{CHAT}-140"
