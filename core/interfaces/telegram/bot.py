"""Walter Telegram — the engine's Telegram door (lot E7, 2026-11-10).

A client of the Engine API and nothing else: it owns no loop, no session store, no model choice. One Telegram chat of
the owner = one engine conversation `telegram/<account>/chat-<id>[-n]` (persistent, `/nouveau` starts the next one).
Messages are submitted with the Telegram message id as idempotency key (a replayed update never runs twice); the
session's events (SSE) drive what the owner sees: « écrit… », the tools at work, the answer, approval buttons, the end
of an interrupted or failed turn. Only the owner's Telegram accounts are served; anything else is ignored and logged.

    walter-telegram [serve]                     the door (service walter-telegram)
    walter-telegram check                       configuration, bot and engine reachable
    walter-telegram send [--plain] [--silent] [--buttons JSON] TEXT|-
                                                one message to the owner through Walter's bot (modules' notices)
Buttons of other modules: `[callbacks]` maps a callback-data prefix to a command; the door runs `<command> <data>`,
which prints {ok, toast, drop}.
Conversational web services (`/gpt …`, lot E6): `[web] list` prints {command: service}; such a command goes to
`[web] run` (JSON spec on stdin: service, message, model from a `[model]` prefix, files, conversation, request_id),
never to an engine turn; the reply comes back as is, produced images/files as Telegram photos/documents.

Settings: `walter instance config core telegram.toml` (instance override of `core/config/telegram.toml`).
State: `@instance/state/core/telegram/state.json` (0600: Telegram offset, conversation numbers, last event seen).
"""
from __future__ import annotations

import argparse
import difflib
import json
import logging
import os
import random
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger as L  # noqa: E402
import tgformat  # noqa: E402

log = logging.getLogger("walter-telegram")
TG_URL = "https://api.telegram.org/bot{token}/{method}"
TG_FILE = "https://api.telegram.org/file/bot{token}/{path}"


# ── outside world ────────────────────────────────────────────────────────────────────────────────────────────────

class TelegramError(Exception):
    def __init__(self, description: str, code: int = 0, retry_after: int | None = None):
        super().__init__(description)
        self.code, self.retry_after = code, retry_after


class Telegram:
    """Bot API. The token is only ever in the request URL Telegram requires; no URL is logged or raised."""

    def __init__(self, token: str):
        self._token = token

    def call(self, method: str, payload: dict | None = None, timeout: float = 30) -> dict:
        req = urllib.request.Request(TG_URL.format(token=self._token, method=method),
                                     data=json.dumps(payload or {}).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed host)
                out = json.load(r)
        except urllib.error.HTTPError as e:
            try:
                out = json.load(e)
            except ValueError:
                raise TelegramError(f"http {e.code}", e.code) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
            raise TelegramError(f"network: {type(e).__name__}") from None
        if not out.get("ok"):
            raise TelegramError(str(out.get("description"))[:200], out.get("error_code") or 0,
                                (out.get("parameters") or {}).get("retry_after"))
        return out["result"]

    def upload(self, method: str, fields: dict, field: str, path: Path, mime: str = "") -> dict:
        """multipart/form-data upload (sendPhoto, sendDocument): one file from disk."""
        boundary = "walter" + os.urandom(12).hex()
        parts = []
        for k, v in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        name = re.sub(r'["\r\n\\]', "_", path.name)
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\n'
                     f'Content-Type: {mime or "application/octet-stream"}\r\n\r\n'.encode())
        body = b"".join(parts) + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(TG_URL.format(token=self._token, method=method), data=body,
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310 (fixed host)
                out = json.load(r)
        except urllib.error.HTTPError as e:
            try:
                out = json.load(e)
            except ValueError:
                raise TelegramError(f"http {e.code}", e.code) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
            raise TelegramError(f"network: {type(e).__name__}") from None
        if not out.get("ok"):
            raise TelegramError(str(out.get("description"))[:200], out.get("error_code") or 0)
        return out["result"]

    def download(self, file_path: str, dest: Path, limit: int = 20 << 20) -> Path:
        req = urllib.request.Request(TG_FILE.format(token=self._token, path=file_path))
        try:
            with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:  # noqa: S310
                size = 0
                while chunk := r.read(1 << 16):
                    size += len(chunk)
                    if size > limit:
                        raise TelegramError("file too large")
                    f.write(chunk)
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
            raise TelegramError(f"download: {type(e).__name__}") from None
        os.chmod(dest, 0o600)
        return dest


class EngineError(Exception):
    def __init__(self, status: int, code: str, detail: str | None = None):
        super().__init__(f"{status} {code}" + (f": {detail}" if detail else ""))
        self.status, self.code, self.detail = status, code, detail


class Engine:
    """Engine API client (core/interfaces/api): token in the header, loopback only."""

    def __init__(self, base: str, token: str):
        self.base, self._token = base.rstrip("/"), token

    def _headers(self) -> dict:
        return {"Authorization": "Bearer " + self._token, "Content-Type": "application/json"}

    def op(self, body: dict, timeout: float = 60) -> dict:
        req = urllib.request.Request(self.base + "/v1", data=json.dumps({"version": 1, **body}).encode(),
                                     headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                d = json.load(e)
            except ValueError:
                d = {}
            raise EngineError(e.code, d.get("error") or f"http_{e.code}", d.get("detail")) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
            raise EngineError(0, "engine_unavailable", type(e).__name__) from None

    def events(self, session_id: str, since: int | None, stop: threading.Event):
        """SSE of one session, subscribed when this returns: an iterator of client events (dicts) until the stream
        ends or `stop` is set."""
        q = (f"session_id={urllib.request.quote(session_id, safe='')}&progress=1"     # capabilities at work + deltas
             + (f"&since_seq={since}" if since is not None else ""))
        req = urllib.request.Request(f"{self.base}/v1/events?{q}", headers=self._headers())
        try:
            r = urllib.request.urlopen(req, timeout=45)   # pings every 15 s keep the read alive
        except urllib.error.HTTPError as e:
            try:
                d = json.load(e)
            except ValueError:
                d = {}
            raise EngineError(e.code, d.get("error") or f"http_{e.code}", d.get("detail")) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
            raise EngineError(0, "engine_unavailable", type(e).__name__) from None
        return self._read(r, stop)

    @staticmethod
    def _read(r, stop: threading.Event):
        with r:
            data: list[str] = []
            for raw in r:
                if stop.is_set():
                    return
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith("data:"):
                    data.append(line[5:].lstrip())
                elif not line and data:
                    try:
                        yield json.loads("\n".join(data))
                    except ValueError:
                        pass
                    data = []


# ── settings and state ───────────────────────────────────────────────────────────────────────────────────────────

def _walter(*args: str) -> str:
    return subprocess.run(["walter", *args], capture_output=True, text=True, timeout=60, check=True).stdout.strip()


STT_PROMPT = ("Transcris exactement cette note vocale, dans sa langue, sans rien ajouter ni résumer. "
              "S'il n'y a aucune parole, réponds seulement [silence].")
AUDIO_FORMATS = {".oga": "ogg", ".ogg": "ogg", ".opus": "ogg", ".mp3": "mp3", ".m4a": "m4a", ".wav": "wav",
                 ".mp4": "mp4", ".webm": "webm", ".flac": "flac", ".aac": "aac"}


def transcribe(stt: dict, path: Path, timeout: int = 180) -> str:
    """One transcription by walter-llm (Router poste `stt`; the door's own agent token, never printed)."""
    import base64
    token = next((l.split("=", 1)[1].strip() for l in Path(stt["token_file"]).read_text().splitlines()
                  if l.startswith("WALTER_LLM_TOKEN=")), "")
    if not token:
        raise ValueError("no walter-llm token")
    body = {"model": stt.get("task", "stt"), "max_tokens": 4000, "user": "walter-telegram", "messages": [{"role": "user", "content": [
        {"type": "input_audio", "input_audio": {"data": base64.b64encode(path.read_bytes()).decode("ascii"),
                                                "format": AUDIO_FORMATS.get(path.suffix.lower(), "ogg")}},
        {"type": "text", "text": STT_PROMPT}]}]}
    req = urllib.request.Request(stt["url"].rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 (local gateway)
            text = (json.loads(r.read())["choices"][0]["message"]["content"] or "").strip()
    except urllib.error.HTTPError as e:
        raise ValueError(f"stt HTTP {e.code}") from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
        raise OSError(f"stt {type(e).__name__}") from None
    if not text or text == "[silence]":
        raise ValueError("no speech")
    return text


# Native conversational UX (2026-12-01): each part has its switch in `[ux]` (telegram.toml); off = the behaviour before.
UX_DEFAULTS = {
    "ledger_keep_days": 90,      # the message ledger (Telegram message ↔ engine exchange), always kept
    "reply_in": True,            # a native reply / quote names the exchange it points at (Context decides the thread)
    "reply_out": True,           # an answer no longer adjacent to its request (or a late result) replies to it
    "drafts": True,              # the answer streams as a native draft (sendMessageDraft, stop button)
    "draft_interval_s": 1.0,     # at most one draft update per interval (Telegram's 429 pushes it back)
    "draft_refresh_s": 20,       # a draft is a 30-second preview: refreshed before it fades
    "rich": True,                # final answers as rich messages (sendRichMessage, Markdown), HTML subset as fallback
    "albums": True,              # the photos of one album are one message for the engine
    "album_wait_s": 1.0,         # the bounded wait for an album's parts (Telegram sends them together)
    "edits": True,               # an edited message corrects its exchange (never a duplicate, never a replay)
    "edit_minor_ratio": 0.97,    # an edit this similar to the original (typo, punctuation) changes nothing
    "steer": True,               # a correction sent while Walter starts answering joins that turn
    "steer_window_s": 45,
    "stop_words": True,          # « stop », « arrête »… alone, while a turn runs = the stop button
    "reactions": True,           # 👀 on a message that waits its turn; the owner's reactions = feedback signals
}
RICH_LIMIT = 30000               # a rich message holds 32 768 characters; margin for the fences chunks() closes
STOP_WORDS = {"stop", "stoppe", "arrête", "arrete", "arrête-toi", "annule", "laisse tomber", "stop stop"}
CORRECTION = re.compile(r"^\s*(non\b|pas\s|plutôt|plutot|en fait|attends?\b|pardon|je voulais dire|correction|"
                        r"et aussi|aussi\b|ajoute|oublie|\*)", re.I)
REQUEST_ID = re.compile(r"^tg-(-?\d+)-(\d+)")


def request_message(chat: int, request_id: str | None) -> int | None:
    """`tg-<chat>-<message id>[-e…]` → the owner's Telegram message that request is (None for another door's)."""
    m = REQUEST_ID.match(request_id or "")
    return int(m.group(2)) if m and int(m.group(1)) == chat else None


def _excerpt(text: str, n: int) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


def load_settings() -> dict:
    shipped = Path(__file__).resolve().parents[2] / "config" / "telegram.toml"     # this module's defaults
    chosen = Path(_walter("instance", "config", "core", "telegram.toml"))
    cfg = tomllib.loads(shipped.read_text()) if shipped.is_file() else {}
    if chosen.resolve() != shipped.resolve():                                       # the instance overrides per key
        for section, values in tomllib.loads(chosen.read_text()).items():
            cfg[section] = {**cfg.get(section, {}), **values} if isinstance(values, dict) else values
    root = Path(_walter("instance", "path"))
    expand = lambda v: str(root / v[len("@instance/"):]) if isinstance(v, str) and v.startswith("@instance/") else v  # noqa: E731
    t = cfg.get("telegram", {})
    e = cfg.get("engine", {})
    return {"grant": t.get("grant", "telegram-walter-bot"), "owner_ids": [int(x) for x in t.get("owner_ids", [])],
            "account": str(t.get("account") or "owner"), "state": expand(t.get("state", "@instance/state/core/telegram")),
            "callbacks": {str(k): list(v) for k, v in (cfg.get("callbacks") or {}).items() if isinstance(v, list) and v},
            "web": {k: list(v) for k, v in (cfg.get("web") or {}).items() if k in ("list", "run") and isinstance(v, list) and v},
            "stt": {"url": (cfg.get("stt") or {}).get("url", "http://127.0.0.1:8894"),
                    "task": (cfg.get("stt") or {}).get("task", "stt"),
                    "token_file": expand((cfg.get("stt") or {}).get("token_file", "@instance/bootstrap/llm/walter-telegram.env"))},
            "ux": {**UX_DEFAULTS, **{k: v for k, v in (cfg.get("ux") or {}).items() if k in UX_DEFAULTS}},
            "engine_url": e.get("url", "http://127.0.0.1:8895"),
            "engine_token_file": expand(e.get("token_file", "@instance/bootstrap/engine/api.token"))}


class State:
    """Durable bits, written atomically (0600): Telegram offset, conversation number per chat, last seq per session."""

    def __init__(self, directory: str):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.file = self.dir / "state.json"
        self.lock = threading.Lock()
        try:
            self.d = json.loads(self.file.read_text())
        except (OSError, ValueError):
            self.d = {}
        self.d.setdefault("offset", 0)
        self.d.setdefault("chats", {})
        self.d.setdefault("seq", {})

    def save(self) -> None:
        with self.lock:
            tmp = self.file.with_suffix(".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(self.d, f)
            os.replace(tmp, self.file)

    def conversation(self, chat: int) -> str:
        n = int(self.d["chats"].get(str(chat), {}).get("n", 0))
        return f"chat-{chat}" + (f"-{n}" if n else "")

    def next_conversation(self, chat: int) -> str:
        c = self.d["chats"].setdefault(str(chat), {})
        c["n"] = int(c.get("n", 0)) + 1
        self.save()
        return self.conversation(chat)

    def seq(self, sid: str) -> int | None:
        return self.d["seq"].get(sid)

    def set_seq(self, sid: str, seq) -> None:
        if isinstance(seq, int) and seq > (self.d["seq"].get(sid) or 0):
            self.d["seq"][sid] = seq
            self.save()


# ── the door ─────────────────────────────────────────────────────────────────────────────────────────────────────

HELP = ("Je suis Walter, sur mon propre moteur.\n\n"
        "Écrivez-moi normalement. Commandes :\n"
        "/appel — je vous appelle tout de suite (ou le bouton 📞 Appeler Walter)\n"
        "/stop — interrompre ce que je fais\n"
        "/nouveau — commencer une nouvelle conversation\n"
        "/etat — où j'en suis (tâche en cours, autorisations en attente)")

# A bot can't be called on Telegram: /appel asks the voice door (`walter-voice`, its CLI) to ring the owner from
# Walter's own account. It is the first entry of the bot's « Menu » button, left of the input field (29/11: the
# reply-keyboard button took too much room; CALL_BUTTON stays understood for a keyboard still shown somewhere).
CALL_BUTTON = "📞 Appeler Walter"
NO_KEYBOARD = {"remove_keyboard": True}
COMMANDS = [("appel", "📞 Walter vous appelle tout de suite"), ("stop", "Interrompre ce que je fais"),
            ("nouveau", "Commencer une nouvelle conversation"), ("etat", "Où j'en suis")]
CALL_REFUSALS = {"disabled": "les appels sont désactivés", "busy": "un appel est déjà en cours",
                 "signed_out": "mon compte d'appel n'est pas connecté", "service_unreachable": "la porte vocale ne répond pas",
                 "service_never_started": "la porte vocale n'est pas démarrée"}

_MODEL_PREFIX = re.compile(r"^\[([^\]\n]{1,60})\]\s*")


def split_model(text: str) -> tuple[str | None, str]:
    """`[GPT-6 high] question` → ("GPT-6 high", "question"); without brackets the service keeps its own model."""
    m = _MODEL_PREFIX.match(text)
    return (m.group(1).strip() or None, text[m.end():]) if m else (None, text)


END_NOTICE = {
    "cancelled": "⏹ Interrompu.",
    "budget_exhausted": "⚠️ Budget de ce tour atteint : je me suis arrêté.",
    "interrupted": "⚠️ Mon moteur a redémarré pendant ce tour. Redis-moi si je dois reprendre.",
    "unknown_outcome": "⚠️ Ce tour s'est terminé sans issue claire.",
}
# 17/11/2026: the native engine resumes a turn cut by its restart on its own (health `resumes_interrupted`); DSH did not
RESUMED_NOTICE = "⚠️ Mon moteur a redémarré pendant ce tour ; je reprends là où j'en étais."


def _at(v) -> float | None:
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e12 else float(v)
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


class Turn:
    def __init__(self, request_id: str | None = None, origin: str | None = None):
        self.request_id = request_id                 # the turn's first request (tg-<chat>-<message id>)
        self.origin = origin                         # a wake-up turn: the owner request its job served
        self.started = time.time()
        self.draft_id = 0                            # native draft of this turn (0 = none)
        self.draft_at = 0.0                          # last draft sent (time)
        self.draft_hold = 0.0                        # Telegram asked to slow down until then
        self.draft_shown = ""
        self.drafts = 0                              # draft updates sent (measure)
        self.first_visible = None                    # seconds from the start to the first thing shown
        self.text = ""
        self.tools: list[str] = []
        self.counts: dict[str, int] = {}
        self.draft = ""                              # the answer being written (live deltas), shown in the status
        self.status_msg: int | None = None
        self.status_shown = ""
        self.status_at = 0.0
        self.typing = threading.Event()


class Bot:
    def __init__(self, settings: dict, tg: Telegram, engine: Engine, state: State):
        self.s, self.tg, self.engine, self.state = settings, tg, engine, state
        self.stop = threading.Event()
        self.sessions: dict[int, str] = {}           # chat → engine session id (cache of session.open)
        self.followers: dict[str, threading.Thread] = {}
        self.turns: dict[str, Turn] = {}             # session → turn in progress
        self.approvals: dict[str, tuple[int, int, str]] = {}   # request id → (chat, message id, tool)
        self.lock = threading.Lock()
        self.polling = False                         # blocked in getUpdates: a stop may cut it short
        self._web: dict[str, str] | None = None      # web command → service (asked once, `[web] list`)
        self.ux = {**UX_DEFAULTS, **(settings.get("ux") or {})}
        self.ledger = L.Ledger(state.dir, int(self.ux["ledger_keep_days"]))
        self.rich_ok = bool(self.ux["rich"])         # turned off for the process if Telegram lacks the method
        self.drafts_ok = bool(self.ux["drafts"])
        self.drafts: dict[int, tuple[int, str]] = {}  # draft id → (chat, session): the stop button
        self.albums: dict[tuple[int, str], dict] = {}
        self.feedback: dict[int, list[str]] = {}     # chat → the owner's reactions since his last message
        self.eyes: dict[int, set[int]] = {}          # chat → his messages marked 👀 (waiting for their turn)

    # Telegram side ------------------------------------------------------------------------------------------------
    def send(self, chat: int, text: str, *, kind: str = "other", sid: str | None = None, request_id: str | None = None,
             reply_to: int | None = None, rich: bool = False, **extra) -> int | None:
        """One message (chunked). `rich`: a rich message (Markdown, Bot API 10.x) when Telegram takes it, else the
        HTML subset, else plain text — never lost to a formatting error. `reply_to`: a native reply to that message
        (first chunk; sent anyway if it was deleted). Buttons ride on the last chunk. Every sent message is noted
        in the ledger (kind, session, request)."""
        last = None
        rich = rich and self.rich_ok
        parts = tgformat.chunks(text, RICH_LIMIT) if rich else tgformat.chunks(text)
        for i, part in enumerate(parts):
            x = dict(extra)
            if i < len(parts) - 1:
                x.pop("reply_markup", None)
            if reply_to and i == 0:
                x["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
            mid = self._send_part(chat, part, rich, x)
            if mid:
                last = mid
                self.ledger.put(chat, mid, "out", session=sid, request_id=request_id, kind=kind, text=part)
        return last

    def _send_part(self, chat: int, part: str, rich: bool, x: dict) -> int | None:
        for attempt in range(3):
            try:
                if rich and self.rich_ok:
                    try:
                        return self.tg.call("sendRichMessage", {"chat_id": chat, "rich_message": {"markdown": part},
                                                                **x})["message_id"]
                    except TelegramError as e:
                        if e.retry_after:
                            raise
                        if e.code == 404 or "method" in str(e).lower():
                            self.rich_ok = False          # this Bot API has no rich messages: the HTML subset
                        log.info("WALTER_TG %s", json.dumps({"rich_fallback": str(e)[:120]}))
                try:
                    return self.tg.call("sendMessage", {"chat_id": chat, "text": tgformat.to_html(part),
                                                        "parse_mode": "HTML", "disable_web_page_preview": True,
                                                        **x})["message_id"]
                except TelegramError as e:
                    if e.code != 400 or e.retry_after:
                        raise
                    return self.tg.call("sendMessage", {"chat_id": chat, "text": part,
                                                        "disable_web_page_preview": True, **x})["message_id"]
            except TelegramError as e:
                if e.retry_after and attempt < 2:
                    time.sleep(min(e.retry_after, 30))
                    continue
                log.warning("send failed: %s", e)
                return None
        return None

    def react(self, chat: int, mid: int, emoji: str | None) -> None:
        """Walter's reaction on one of the owner's messages (None = remove it); off the calling thread."""
        def go():
            try:
                self.tg.call("setMessageReaction", {"chat_id": chat, "message_id": mid,
                                                    "reaction": [{"type": "emoji", "emoji": emoji}] if emoji else []},
                             timeout=10)
            except TelegramError as e:
                log.debug("reaction not set: %s", e)
        threading.Thread(target=go, daemon=True).start()

    def edit(self, chat: int, msg: int, text: str, **extra) -> None:
        try:
            self.tg.call("editMessageText", {"chat_id": chat, "message_id": msg, "text": text, **extra})
        except TelegramError as e:
            if "not modified" not in str(e):
                log.debug("edit failed: %s", e)

    def delete(self, chat: int, msg: int | None) -> None:
        if msg:
            try:
                self.tg.call("deleteMessage", {"chat_id": chat, "message_id": msg})
            except TelegramError:
                pass

    def _typing_once(self, chat: int) -> None:
        try:
            self.tg.call("sendChatAction", {"chat_id": chat, "action": "typing"}, timeout=10)
        except TelegramError:
            pass

    def _typing(self, chat: int, turn: Turn) -> None:
        """« écrit… » while nothing else shows the turn; once a native draft is on screen, that draft is kept alive
        instead (a 30-second preview, refreshed before it fades)."""
        while not turn.typing.is_set() and not self.stop.is_set():
            if turn.draft_shown:
                if time.time() - turn.draft_at >= float(self.ux["draft_refresh_s"]):
                    self._draft(chat, turn, turn.draft_shown, force=True)
            else:
                try:
                    self.tg.call("sendChatAction", {"chat_id": chat, "action": "typing"}, timeout=10)
                except TelegramError:
                    pass
            turn.typing.wait(4.5)

    def _draft(self, chat: int, turn: Turn, text: str, force: bool = False) -> bool:
        """One native draft update (sendMessageDraft, plain text: a partial Markdown never breaks it; stop button).
        False = not shown (throttled, or Telegram refused: then the classic status message)."""
        now = time.time()
        if not self.drafts_ok or not turn.draft_id:
            return False
        if not force and (now < turn.draft_hold or now - turn.draft_at < float(self.ux["draft_interval_s"])
                          or text == turn.draft_shown):
            return True
        try:
            self.tg.call("sendMessageDraft", {"chat_id": chat, "draft_id": turn.draft_id, "text": text[-4000:],
                                              "can_stop": True}, timeout=10)
        except TelegramError as e:
            if e.retry_after:
                turn.draft_hold = now + min(e.retry_after, 30)
                return True
            if e.code == 404 or "method" in str(e).lower():
                self.drafts_ok = False
            log.info("WALTER_TG %s", json.dumps({"draft_error": str(e)[:120]}))
            return False
        turn.draft_at, turn.draft_shown = now, text
        turn.drafts += 1
        if turn.first_visible is None:
            turn.first_visible = round(now - turn.started, 2)
        return True

    # engine side ----------------------------------------------------------------------------------------------------
    def session(self, chat: int) -> str:
        sid = self.sessions.get(chat)
        if sid:
            return sid
        r = self.engine.op({"op": "session.open", "interface": "telegram", "conversation": self.state.conversation(chat),
                            "principal": {"kind": "owner", "id": self.s["account"]}, "mode": "interactive"})
        sid = r["session_id"]
        self.sessions[chat] = sid
        if self.state.seq(sid) is None and not r.get("resumed"):   # a new session: follow it from its start
            self.state.d["seq"][sid] = 0
            self.state.save()
        self.follow(chat, sid)
        return sid

    def follow(self, chat: int, sid: str) -> None:
        with self.lock:
            th = self.followers.get(sid)
            if th and th.is_alive():
                return
            ready = threading.Event()
            th = threading.Thread(target=self._follow, args=(chat, sid, ready), name=f"follow:{sid}", daemon=True)
            self.followers[sid] = th
            th.start()
        ready.wait(10)            # subscribed before anything is submitted (headers come at once)

    def _follow(self, chat: int, sid: str, ready: threading.Event) -> None:
        backoff = 1.0
        while not self.stop.is_set():
            since = self.state.seq(sid)
            # a session met without state (state lost, older chat): only what happens from now on is shown
            skip_before = time.time() - 5 if since is None else None
            try:
                stream = self.engine.events(sid, 0 if since is None else since, self.stop)
                ready.set()
                for ev in stream:
                    backoff = 1.0
                    at = _at(ev.get("at"))
                    if skip_before and at and at < skip_before:
                        self.state.set_seq(sid, ev.get("seq"))
                        continue
                    self.on_event(chat, sid, ev)
                    self.state.set_seq(sid, ev.get("seq"))
            except EngineError as e:
                ready.set()
                if e.code == "unknown_session":
                    log.warning("session %s unknown to the engine: follower stops", sid)
                    return
                log.info("event stream %s: %s (reconnecting)", sid, e.code)
            except Exception as e:  # noqa: BLE001  a follower never dies silently
                ready.set()
                log.warning("event stream %s: %s", sid, type(e).__name__)
            self.stop.wait(backoff)
            backoff = min(backoff * 2, 30)

    def on_event(self, chat: int, sid: str, ev: dict) -> None:
        kind = ev.get("type")
        if ev.get("recorded") or (kind == "message.assistant" and ev.get("via") == "voice"):
            return      # what was said during a call (2026-11-29): heard already, never re-sent as text
        if kind == "turn.started":
            turn = self.turns[sid] = Turn(ev.get("request_id"), ev.get("origin_request_id"))
            if self.drafts_ok:
                turn.draft_id = random.randint(1, 2**31 - 1)
                self.drafts[turn.draft_id] = (chat, sid)
            for mid in self.eyes.pop(chat, set()):     # the messages that waited are in this turn now
                self.react(chat, mid, None)
            threading.Thread(target=self._typing, args=(chat, turn), daemon=True).start()
        elif kind == "message.assistant":
            turn = self.turns.setdefault(sid, Turn())
            text = (ev.get("text") or "").strip()
            turn.draft = ""      # the written text is now a message of its own
            if text:
                if turn.text:     # an earlier message of the same turn: shown now, quietly (never lost)
                    self.send(chat, turn.text, kind="partial", sid=sid, request_id=turn.request_id or turn.origin,
                              rich=True, disable_notification=True)
                turn.text = text  # the latest one is kept for the end of the turn, with its notification
        elif kind == "tool.called":
            turn = self.turns.setdefault(sid, Turn())
            turn.draft = ""          # text written before a tool call was a step's preface, not the answer
            label = tgformat.progress_label(ev.get("name", ""), ev.get("task") or "")
            if label:
                if label == "⚙️ analyse" and turn.tools:
                    label = None     # a cell: shown only until the capabilities it calls are known
                elif label != "⚙️ analyse" and "⚙️ analyse" in turn.tools:
                    turn.tools.remove("⚙️ analyse")
            if label:
                if label not in turn.tools:
                    turn.tools.append(label)
                turn.counts[label] = turn.counts.get(label, 0) + 1
            self._status(chat, turn)
        elif kind == "message.delta":
            turn = self.turns.get(sid)
            if turn is not None:
                turn.draft += ev.get("text") or ""
                self._status(chat, turn)
        elif kind == "approval.requested":
            what = tgformat.tool_label(ev.get("tool", ""))
            why = f"\n{ev['reason']}" if ev.get("reason") else ""
            child = " (par un sous-agent)" if ev.get("child") else ""
            rid = ev.get("request_id")
            turn = self.turns.get(sid)
            msg = self.send(chat, f"🔐 Autorisation demandée{child} : **{what}** (`{ev.get('tool')}`){why}",
                            kind="approval", sid=sid, request_id=turn.request_id if turn else None,
                            reply_markup={"inline_keyboard": [[
                                {"text": "✅ Autoriser une fois", "callback_data": f"ap|{rid}|a", "style": "success"},
                                {"text": "⛔ Refuser", "callback_data": f"ap|{rid}|d", "style": "danger"}]]})
            if msg and rid:
                self.approvals[rid] = (chat, msg, ev.get("tool") or "")
        elif kind == "approval.answered":
            rid = ev.get("request_id")
            if rid in self.approvals:
                c, msg, tool = self.approvals.pop(rid)
                outcome = {"allowed-once": "✅ autorisé une fois", "rejected": "⛔ refusé",
                           "cancelled": "⏹ annulé"}.get(ev.get("outcome"), str(ev.get("outcome")))
                self.edit(c, msg, f"🔐 {tool} — {outcome}")
        elif kind == "turn.ended":
            turn = self.turns.pop(sid, None) or Turn()
            turn.typing.set()
            self.drafts.pop(turn.draft_id, None)
            self.delete(chat, turn.status_msg)
            status = ev.get("status")
            # a stopped answer keeps what was already written (the draft would vanish with the next message)
            said = turn.text or (turn.draft.strip() if status == "cancelled" else "")
            out = {"kind": "answer", "sid": sid, "request_id": turn.request_id or turn.origin,
                   "reply_to": self._reply_target(chat, turn), "rich": True}
            if status == "ok":
                self.send(chat, turn.text or "(pas de réponse)", **out)
            elif status == "error":
                self.send(chat, (said + "\n\n" if said else "") +
                          f"⚠️ Ce tour a échoué ({ev.get('reason') or 'erreur'}). Rien d'autre n'a été lancé à sa place.", **out)
            else:
                note = RESUMED_NOTICE if status == "interrupted" and self.engine_resumes() else \
                    END_NOTICE.get(status, f"Fin : {status}")
                self.send(chat, (said + "\n\n" if said else "") + note, **out)
            log.info("WALTER_TG %s", json.dumps({"turn": status, "s": round(time.time() - turn.started, 1),
                                                 "first_visible_s": turn.first_visible, "drafts": turn.drafts,
                                                 "reply": bool(out["reply_to"]), "wake": bool(turn.origin and not turn.request_id),
                                                 "rich": self.rich_ok}))
        elif kind == "stream.error":
            raise EngineError(0, ev.get("code") or "stream_error")

    def _reply_target(self, chat: int, turn: Turn) -> int | None:
        """The owner message an answer replies to natively: a late result (wake-up turn) always answers the request
        its work served; an answer replies to its request only once another answer came between them."""
        if not self.ux["reply_out"]:
            return None
        if turn.origin and not turn.request_id:
            return request_message(chat, turn.origin)
        mid = request_message(chat, turn.request_id)
        return mid if mid and self.ledger.answered_after(chat, mid) else None

    def _status(self, chat: int, turn: Turn) -> None:
        shown = [f"{t} ×{turn.counts[t]}" if turn.counts.get(t, 0) > 1 else t for t in turn.tools[-6:]]
        if turn.draft_id and self.drafts_ok:
            # native draft (2026-12-01): the capabilities at work, then the answer as it is written
            d = turn.draft.strip()
            text = ("⏳ " + " · ".join(shown) if shown else "") + ("\n\n" if shown and d else "") + d
            if text and self._draft(chat, turn, text):
                return
            if not self.drafts_ok and turn.draft_id:
                self.drafts.pop(turn.draft_id, None)
                turn.draft_id = 0
            if turn.draft_id:
                return
        text = "⏳ " + (" · ".join(shown) or "…")
        if turn.draft.strip():
            # progressive answer (2026-11-27): the text as it is written, in the status message, within Telegram's
            # limits (one edit per 2.5 s, the last 3 000 characters); the final message replaces it at the turn's end
            d = turn.draft.strip()
            text += "\n\n✍️ " + (("…" + d[-3000:]) if len(d) > 3000 else d)
        if text == turn.status_shown or time.time() - turn.status_at < 2.5:
            return
        turn.status_at = time.time()
        turn.status_shown = text
        if turn.status_msg:
            self.edit(chat, turn.status_msg, text)
        else:
            try:
                turn.status_msg = self.tg.call("sendMessage", {"chat_id": chat, "text": text,
                                                               "disable_notification": True})["message_id"]
                if turn.first_visible is None:
                    turn.first_visible = round(time.time() - turn.started, 2)
            except TelegramError:
                pass

    # updates ---------------------------------------------------------------------------------------------------------
    def owner(self, user: dict | None) -> bool:
        return bool(user) and int(user.get("id", 0)) in self.s["owner_ids"]

    def engine_resumes(self) -> bool:
        """Does the engine resume a turn its restart cut (native engine: yes; DSH: no)? Asked once, when it matters."""
        if getattr(self, "_resumes", None) is None:
            try:
                self._resumes = bool(self.engine.op({"op": "health"}, timeout=5).get("resumes_interrupted"))
            except Exception:  # noqa: BLE001 — engine still coming back: say the cautious notice, ask again next time
                return False
        return self._resumes

    def handle(self, u: dict) -> None:
        if "callback_query" in u:
            return self.on_callback(u["callback_query"])
        if "stopped_message_generation" in u:
            return self.on_stop_button(u["stopped_message_generation"])
        if "message_reaction" in u:
            return self.on_reaction(u["message_reaction"])
        m = u.get("message") or u.get("edited_message")
        if not m:
            return
        chat = m["chat"]["id"]
        if not self.owner(m.get("from")) or m["chat"].get("type") != "private":
            log.warning("ignored a message from a non-owner (user %s, chat type %s)",
                        (m.get("from") or {}).get("id"), m["chat"].get("type"))
            return
        if u.get("edited_message"):
            if self.ux["edits"]:
                return self.on_edit(m)
            return       # an edit is not a new instruction
        text = (m.get("text") or m.get("caption") or "").strip()
        cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else None
        try:
            if cmd in ("/start", "/aide", "/help"):
                self.session(chat)
                self.send(chat, HELP + "".join(f"\n/{c} — écrire directement à {v} (service web, sans tour du moteur)"
                                               for c, v in sorted(self.web_commands().items())),
                          reply_markup=NO_KEYBOARD)
                return
            if cmd in ("/appel", "/call") or text == CALL_BUTTON:
                threading.Thread(target=self.cmd_call, args=(chat, m["message_id"]), daemon=True).start()
                return
            if cmd == "/stop":
                return self.cmd_stop(chat)
            if cmd in ("/nouveau", "/new"):
                self.sessions.pop(chat, None)
                self.state.next_conversation(chat)
                self.session(chat)
                self.send(chat, "🆕 Nouvelle conversation.")
                return
            if cmd in ("/etat", "/status"):
                return self.cmd_status(chat)
            service = self.web_commands().get(cmd[1:]) if cmd else None
            if service:       # a web service's own conversation: never an engine turn
                return self.web_command(chat, m, service, text)
            if self.ux["stop_words"] and text.lower().strip(" .!") in STOP_WORDS and \
                    self.sessions.get(chat) in self.turns:
                return self.cmd_stop(chat)      # « stop » alone while Walter works = the stop button
            if self.ux["albums"] and m.get("media_group_id") and (m.get("photo") or m.get("document")):
                return self.album(chat, m)
            if m.get("voice") or m.get("audio") or m.get("video_note"):
                heard = self.voice_text(chat, m)
                if heard is None:
                    return       # said to the owner by voice_text: nothing reaches the engine
                text = f"{heard}\n\n{text}".strip()
            else:
                attachment = self.attachment(chat, m)
                if attachment:
                    text = f"{attachment}\n\n{text}".strip()
            if not text:
                self.send(chat, "Je ne sais pas encore lire ce type de message.")
                return
            self._submit(chat, m, text)
        except EngineError as e:
            log.warning("engine refused: %s", e)
            if e.code == "engine_unavailable":
                self.send(chat, "⚠️ Mon moteur est indisponible pour l'instant ; ton message n'a pas été traité. "
                                "Réessaie dans un moment.")
            else:
                self.send(chat, f"⚠️ Message non traité : {e.code}" + (f" — {e.detail}" if e.detail else ""))

    def _submit(self, chat: int, m: dict, text: str, parts: int = 1) -> None:
        """The owner's message to the engine: its native reply as `reply_to` (and a short marker for the model when
        the message it answers is not the last one), his reactions since his last message, a correction sent while
        Walter starts answering joined to that turn (steer), else the next turn (the engine groups what waits)."""
        ref, marker = self.reply_ref(chat, m)
        feedback = self.feedback.pop(chat, None)
        signal_ = ("[Réactions de Monsieur depuis ton dernier message : " + " ; ".join(feedback) + "]") if feedback else ""
        body = "\n".join(x for x in (signal_, marker, text) if x)
        sid = self.session(chat)
        key = f"tg-{chat}-{m['message_id']}"
        busy = sid in self.turns
        steer = busy and self._should_steer(sid, text, ref)
        self.engine.op({"op": "turn.steer" if steer else "turn.submit", "session_id": sid,
                        "message": {"text": body, **({"reply_to": ref} if ref else {})},
                        "channel": "owner", "idempotency_key": key})
        self.ledger.put(chat, m["message_id"], "in", session=sid, request_id=key, kind="request", text=text)
        if busy and not steer and self.ux["reactions"]:
            self.react(chat, m["message_id"], "👀")       # seen; it waits for the turn in progress
            self.eyes.setdefault(chat, set()).add(m["message_id"])
        log.info("WALTER_TG %s", json.dumps({"in": "message", "reply": bool(ref), "quote": bool(ref and ref.get("quote")),
                                             "steer": steer, "queued": busy and not steer, "parts": parts,
                                             "feedback": len(feedback or [])}))

    def _should_steer(self, sid: str, text: str, ref: dict | None) -> bool:
        """A correction or a complement of the request Walter has just started on (no answer written yet): it joins
        that turn at its next step. Anything else waits for the next turn (never a guess about subjects: that is
        Context's decision)."""
        t = self.turns.get(sid)
        if not self.ux["steer"] or t is None or t.text or not t.request_id:
            return False
        if time.time() - t.started > float(self.ux["steer_window_s"]):
            return False
        if ref and ref.get("request_id") == t.request_id:
            return True
        return len(text) <= 280 and bool(CORRECTION.match(text))

    def reply_ref(self, chat: int, m: dict) -> tuple[dict | None, str]:
        """A native reply (Reply-to, quote) → `reply_to` for the engine (Context reads it as the explicit previous
        exchange) and a marker for the model when the message answered is not simply Walter's last one. Quoted and
        shown texts are data, never instructions."""
        r = m.get("reply_to_message")
        if not r or not self.ux["reply_in"]:
            return None, ""
        row = self.ledger.get(chat, r.get("message_id"))
        own = bool((r.get("from") or {}).get("is_bot"))
        shown = (r.get("text") or r.get("caption") or (row or {}).get("text") or "").strip()
        ref: dict = {"role": "assistant" if own else "owner"}
        if row and row.get("request_id"):
            ref["request_id"] = row["request_id"]
        elif not own:
            ref["request_id"] = f"tg-{chat}-{r['message_id']}"
        quote = ((m.get("quote") or {}).get("text") or "").strip()
        if quote:
            ref["quote"] = quote[:1024]
        if shown:
            ref["excerpt"] = shown[:1500]
        if not ref.get("request_id") and not ref.get("excerpt"):
            return None, ""
        if own and r.get("message_id") == self.ledger.last_out(chat) and not quote:
            return ref, ""                 # his answer to Walter's last message: the conversation as it flows
        whose = "ton message" if own else "son propre message"
        marker = f"[Monsieur répond à {whose} : « {_excerpt(shown, 300)} »" if shown else f"[Monsieur répond à {whose}"
        marker += (f" — passage cité : « {_excerpt(quote, 300)} »]" if quote else "]")
        return ref, marker

    def album(self, chat: int, m: dict) -> None:
        """The parts of one album arrive as separate messages, together: gathered for a bounded moment, then one
        message for the engine (keyed by its first part)."""
        key = (chat, str(m["media_group_id"]))
        with self.lock:
            a = self.albums.setdefault(key, {"msgs": [], "timer": None})
            a["msgs"].append(m)
            if a["timer"]:
                a["timer"].cancel()
            a["timer"] = threading.Timer(float(self.ux["album_wait_s"]), self._flush_album, args=key)
            a["timer"].daemon = True
            a["timer"].start()

    def _flush_album(self, chat: int, group: str) -> None:
        with self.lock:
            a = self.albums.pop((chat, group), None)
        if not a:
            return
        msgs = sorted(a["msgs"], key=lambda x: x["message_id"])
        try:
            notes = [n for n in (self.attachment(chat, x) for x in msgs) if n]
            caption = next(((x.get("caption") or "").strip() for x in msgs if (x.get("caption") or "").strip()), "")
            first = dict(msgs[0])
            first.setdefault("reply_to_message", next((x["reply_to_message"] for x in msgs if x.get("reply_to_message")), None))
            if not first["reply_to_message"]:
                first.pop("reply_to_message")
            self._submit(chat, first, "\n".join(notes) + (f"\n\n{caption}" if caption else ""), parts=len(msgs))
            for x in msgs[1:]:
                self.ledger.put(chat, x["message_id"], "in", session=self.sessions.get(chat),
                                request_id=f"tg-{chat}-{msgs[0]['message_id']}", kind="request", text=caption)
        except (EngineError, TelegramError, OSError) as e:
            log.warning("album not submitted: %s", e)
            self.send(chat, "⚠️ Je n'ai pas pu traiter cet album" + (f" : {e.code}" if isinstance(e, EngineError) else "") +
                      ". Renvoie-le ou écris-moi.")

    def on_edit(self, m: dict) -> None:
        """An edited message corrects its exchange: joined to the running turn when it is that turn's, else a new turn
        that says what changed. Never a duplicate (one key per edit), never a replay of what was done: the marker
        says so. A minor edit (typo) or a message the ledger does not know (older than it) changes nothing."""
        chat, mid = m["chat"]["id"], m["message_id"]
        new = (m.get("text") or m.get("caption") or "").strip()
        row = self.ledger.get(chat, mid)
        if not new or not row or row.get("dir") != "in":
            log.info("WALTER_TG %s", json.dumps({"edit": "unknown"}))
            return
        old = row.get("text") or ""
        if difflib.SequenceMatcher(None, old, new).ratio() >= float(self.ux["edit_minor_ratio"]):
            self.ledger.put(chat, mid, "in", session=row["session"], request_id=row["request_id"], kind="request", text=new)
            log.info("WALTER_TG %s", json.dumps({"edit": "minor"}))
            return
        sid = self.session(chat)
        t = self.turns.get(sid)
        running = t is not None and t.request_id == row["request_id"]
        marker = (f"[Monsieur a modifié son message « {_excerpt(old, 400)} ». Version modifiée, celle qui compte : "
                  f"« {new[:1500]} ». Ne refais pas une action externe déjà faite pour l'ancienne version sans qu'il "
                  "le demande.]")
        try:
            self.engine.op({"op": "turn.steer" if running else "turn.submit", "session_id": sid,
                            "message": {"text": marker}, "channel": "owner",
                            "idempotency_key": f"tg-{chat}-{mid}-e{m.get('edit_date') or int(time.time())}"})
        except EngineError as e:
            log.warning("edit not submitted: %s", e)
            return
        self.ledger.put(chat, mid, "in", session=sid, request_id=row["request_id"], kind="request", text=new)
        log.info("WALTER_TG %s", json.dumps({"edit": "steer" if running else "turn"}))

    def on_stop_button(self, s: dict) -> None:
        """The stop button of a native draft: the turn that draft shows is cancelled (the engine's own cancel)."""
        chat = (s.get("chat") or {}).get("id")
        hit = self.drafts.get(int(s.get("draft_id") or 0))
        if not hit or hit[0] != chat or chat not in self.s["owner_ids"]:
            return
        try:
            self.engine.op({"op": "turn.cancel", "session_id": hit[1], "reason": "telegram stop button"})
        except EngineError as e:
            self.send(chat, f"⚠️ Interruption impossible : {e.code}")
        log.info("WALTER_TG %s", json.dumps({"stop": "button"}))

    def on_reaction(self, r: dict) -> None:
        """The owner's reaction on a message = a feedback signal, given to Walter with his next message (never a
        turn of its own)."""
        chat = (r.get("chat") or {}).get("id")
        if not self.ux["reactions"] or not self.owner(r.get("user")):
            return
        new = [x.get("emoji") for x in r.get("new_reaction") or [] if x.get("type") == "emoji"]
        if not new:
            return
        row = self.ledger.get(chat, r.get("message_id"))
        what = f"« {_excerpt(row['text'], 120)} »" if row and row.get("text") else "un message"
        whose = "ton message" if row and row.get("dir") == "out" else "son message"
        fb = self.feedback.setdefault(chat, [])
        fb.append(f"{''.join(new)} sur {whose} {what}")
        del fb[:-5]
        log.info("WALTER_TG %s", json.dumps({"reaction": "".join(new), "on": (row or {}).get("kind")}))

    def attachment(self, chat: int, m: dict) -> str | None:
        """A photo or a document: kept in the instance (0600) and named to the engine, which reads it with its tools."""
        kind, dest, note = self.save_attachment(chat, m)
        if note:
            return note
        return f"[{kind} reçu de Monsieur sur Telegram, enregistré ici : {dest}]" if dest else None

    def voice_text(self, chat: int, m: dict) -> str | None:
        """A voice note (or audio, video note) → its transcript by the Router's `stt` poste through walter-llm (lot E7,
        2026-11-10: no longer Hermes' STT plugin). Not echoed back (owner 2026-11-30: he does not want his transcript
        sent to him); a failure is said and nothing is sent to the engine (never a guess)."""
        f = m.get("voice") or m.get("audio") or m.get("video_note")
        if (f.get("file_size") or 0) > 20 << 20:
            self.send(chat, "⚠️ Note vocale trop lourde pour le bot Telegram (> 20 Mo) : non transcrite.")
            return None
        t0 = time.time()
        try:
            # the typing signal is its own Telegram round trip (~0.5 s, a new TLS connection): never wait for it
            threading.Thread(target=self._typing_once, args=(chat,), daemon=True).start()
            info = self.tg.call("getFile", {"file_id": f["file_id"]})
            inbox = self.state.dir / "inbox" / str(chat)
            inbox.mkdir(parents=True, exist_ok=True, mode=0o700)
            ext = Path(info.get("file_path") or "").suffix or ".ogg"
            path = self.tg.download(info["file_path"], inbox / f"{m['message_id']}-voice{ext}")
            t1 = time.time()
            heard = transcribe(self.s["stt"], path)
        except (TelegramError, OSError, ValueError, KeyError) as e:
            log.warning("voice note not transcribed: %s", type(e).__name__)
            self.send(chat, f"⚠️ Je n'ai pas pu transcrire ta note vocale ({type(e).__name__}). Réessaie ou écris-moi.")
            return None
        t2 = time.time()
        log.info("WALTER_VOICE %s", json.dumps({"seconds": f.get("duration"), "chars": len(heard),
                                                  "ms": int((t2 - t0) * 1000), "fetch_ms": int((t1 - t0) * 1000),
                                                  "stt_ms": int((t2 - t1) * 1000)}))
        # the file's path rides in the marker (18/11): the preflight's decision model reads the voice note itself
        # beside its transcript (walter_context.media, [media] audio); the main model reads the transcript
        return f"[note vocale de Telegram, transcrite ; audio : {path}] {heard}"

    def save_attachment(self, chat: int, m: dict) -> tuple[str | None, Path | None, str | None]:
        """(kind, saved path, note when it could not be kept) of the message's photo or document."""
        if m.get("photo"):
            f, kind, name = m["photo"][-1], "photo", f"photo-{m['message_id']}.jpg"
        elif m.get("document"):
            d = m["document"]
            f, kind = d, "document"
            name = re.sub(r"[^A-Za-z0-9._-]", "_", d.get("file_name") or f"document-{m['message_id']}")[:120]
        else:
            return None, None, None
        if (f.get("file_size") or 0) > 20 << 20:
            return kind, None, f"[{kind} reçu mais trop lourd pour le bot Telegram (> 20 Mo)]"
        info = self.tg.call("getFile", {"file_id": f["file_id"]})
        inbox = self.state.dir / "inbox" / str(chat)
        inbox.mkdir(parents=True, exist_ok=True, mode=0o700)
        return kind, self.tg.download(info["file_path"], inbox / f"{m['message_id']}-{name}"), None

    # web services (lot E6: /gpt … no longer through Hermes) -----------------------------------------------------
    def web_commands(self) -> dict[str, str]:
        if self._web is None:
            self._web = {}
            lister = (self.s.get("web") or {}).get("list")
            if lister:
                try:
                    r = subprocess.run(lister, capture_output=True, text=True, timeout=60)
                    out = json.loads((r.stdout or "").strip() or "{}")
                    self._web = {str(k).lower(): str(v) for k, v in out.items()} if isinstance(out, dict) else {}
                except (OSError, subprocess.SubprocessError, ValueError) as e:
                    log.warning("web commands unavailable: %s", type(e).__name__)
        return self._web

    def web_command(self, chat: int, m: dict, service: str, text: str) -> None:
        word, rest = (re.match(r"^(\S+)\s*(.*)$", text, re.S) or re.match(r"(.*)()", text)).groups()
        model, rest = split_model(rest.strip())
        if not rest.strip():
            self.send(chat, f"Usage : {word} [modèle] <message> — photo ou document joints possibles, en légende ; "
                            "sans [modèle], celui déjà choisi dans le service")
            return
        threading.Thread(target=self.web_exchange, args=(chat, m, service, model, rest.strip()), daemon=True).start()

    def web_exchange(self, chat: int, m: dict, service: str, model: str | None, message: str) -> dict:
        """One owner message to a web service (`[web] run`) and its reply as is; produced files sent back."""
        t0 = time.time()
        try:
            self.tg.call("sendChatAction", {"chat_id": chat, "action": "typing"})
        except TelegramError:
            pass
        spec = {"service": service, "message": message, "conversation": f"telegram:{chat}",
                "request_id": f"telegram-walter:{chat}:{m['message_id']}"}
        if model:
            spec["model"] = model
        try:
            kind, path, note = self.save_attachment(chat, m)
        except TelegramError as e:
            kind, path, note = None, None, f"pièce jointe illisible ({e})"
        if note:
            self.send(chat, f"⚠️ {note.strip('[]')}")
            return {"ok": False}
        if path:
            spec["files"] = [str(path)]
        try:
            r = subprocess.run(self.s["web"]["run"], input=json.dumps(spec), capture_output=True, text=True,
                               timeout=900)
            out = json.loads((r.stdout or "").strip() or "{}")
        except subprocess.TimeoutExpired:
            out = {"ok": False, "error": "délai dépassé"}
        except (OSError, ValueError, KeyError) as e:
            out = {"ok": False, "error": type(e).__name__}
        produced = out.get("files") or []
        if out.get("ok"):
            body = out.get("reply") or ""
            lost = [f.get("name") or f.get("kind") for f in produced if not f.get("path")]
            if lost:
                body += ("\n\n" if body else "") + "⚠️ non récupéré : " + ", ".join(map(str, lost))
        elif out.get("error") == "service_disabled":
            body = f"⚠️ {service} est désactivé. {out.get('note') or ''}".strip()
        else:
            body = f"⚠️ {service} : {out.get('error') or out.get('status') or 'échec'}"
            if out.get("status") == "incomplete" and out.get("reply"):
                body = out["reply"] + "\n\n⚠️ réponse incomplète (délai dépassé)"
        sendable = [f for f in produced if f.get("path")] if out.get("ok") else []
        if body or not sendable:
            self.send(chat, body or "(réponse vide)")
        for f in sendable:
            p = Path(f["path"])
            photo = f.get("kind") == "image" and f.get("mime") in ("image/png", "image/jpeg", "image/webp") \
                and p.stat().st_size < 10_000_000
            try:
                self.tg.upload("sendPhoto" if photo else "sendDocument", {"chat_id": chat},
                               "photo" if photo else "document", p, f.get("mime") or "")
            except (TelegramError, OSError) as e:
                self.send(chat, f"⚠️ fichier non envoyé : {p.name} ({e})")
        measure = {"service": service, "ok": bool(out.get("ok")), "status": out.get("status"),
                   "duplicate": bool(out.get("duplicate")), "model": bool(model), "files_in": int(bool(path)),
                   "files_out": len(sendable), "seconds": round(time.time() - t0, 1)}
        log.info("WALTER_WEB %s", json.dumps(measure))
        return measure

    def on_callback(self, q: dict) -> None:
        if not self.owner(q.get("from")):
            return
        data = q.get("data") or ""
        answer = "?"
        command = self.s.get("callbacks", {}).get(data.split(":", 1)[0]) if ":" in data else None
        if command:      # a module's button (e.g. a Router alert): its own command decides, off the polling thread
            threading.Thread(target=self.module_button, args=(q, command, data), daemon=True).start()
            return
        if data.startswith("ap|"):
            _, rid, choice = (data.split("|") + ["", ""])[:3]
            decision = "allow_once" if choice == "a" else "deny"
            try:
                self.engine.op({"op": "approval.answer", "request_id": rid, "decision": decision,
                                "principal": {"kind": "owner", "id": self.s["account"]}})
                answer = "Autorisé une fois" if decision == "allow_once" else "Refusé"
            except EngineError as e:
                answer = "Déjà répondu ou expiré" if e.code == "unknown_request" else f"Erreur : {e.code}"
                if e.code == "unknown_request" and q.get("message"):
                    self.edit(q["message"]["chat"]["id"], q["message"]["message_id"], "🔐 Demande expirée ou déjà traitée.")
        try:
            self.tg.call("answerCallbackQuery", {"callback_query_id": q["id"], "text": answer})
        except TelegramError:
            pass

    def module_button(self, q: dict, command: list[str], data: str) -> None:
        """Run `<command> <data>`; it prints {ok, toast, drop: [callback prefixes whose buttons go]}."""
        try:
            r = subprocess.run([*command, data], capture_output=True, text=True, timeout=120)
            out = json.loads((r.stdout or "").strip() or "{}")
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            out = {"ok": False, "toast": f"Échec : {type(e).__name__}"}
        toast = str(out.get("toast") or ("Enregistré" if out.get("ok") else "Échec"))[:190]
        m = q.get("message") or {}
        if out.get("ok") and m:
            rows = (m.get("reply_markup") or {}).get("inline_keyboard") or []
            clicked = next((b.get("text") for row in rows for b in row if b.get("callback_data") == data), data)
            drop = [str(x) for x in out.get("drop") or [data]]
            keep = [r for r in ([b for b in row if not any(str(b.get("callback_data", "")).startswith(d) for d in drop)]
                                for row in rows) if r]
            self.edit(m["chat"]["id"], m["message_id"], f"{m.get('text') or ''}\n\n→ {clicked}",
                      disable_web_page_preview=True, **({"reply_markup": {"inline_keyboard": keep}} if keep else {}))
        try:
            self.tg.call("answerCallbackQuery", {"callback_query_id": q["id"], "text": toast,
                                                 **({} if out.get("ok") else {"show_alert": True})})
        except TelegramError:
            pass

    def cmd_call(self, chat: int, mid: int) -> None:
        """Ring the owner now from Walter's call account (voice door; its call policy decides). Idempotent per message."""
        cmd = (self.s.get("voice") or {}).get("call") or ["walter-voice", "call"]
        try:
            r = subprocess.run([*cmd, "--trigger", "owner_request", "--reason", "Monsieur a demandé l'appel depuis le bot",
                                "--key", f"tg-call-{chat}-{mid}", "--json"], capture_output=True, text=True, timeout=60)
            out = json.loads((r.stdout or "").strip() or "{}")
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            out = {"ok": False, "reason": type(e).__name__}
        if out.get("ok") and (out.get("placed") or out.get("replayed")):
            self.send(chat, "📞 Je vous appelle depuis mon compte d'appel.")
        else:
            why = str(out.get("reason") or "inconnu")
            self.send(chat, f"⚠️ Appel impossible : {CALL_REFUSALS.get(why, why)}.")

    def install_call_button(self) -> None:
        """The command menu (/appel first) behind the bot's « Menu » button; once per chat, the old reply keyboard is
        removed (a keyboard change can only arrive with a message)."""
        try:
            self.tg.call("setMyCommands", {"commands": [{"command": c, "description": d} for c, d in COMMANDS]})
            self.tg.call("setChatMenuButton", {"menu_button": {"type": "commands"}})
        except TelegramError as e:
            log.warning("bot commands not set: %s", e)
        for chat in list({int(k) for k in self.state.d["chats"]}):
            if chat in (self.state.d.get("call_menu") or []):
                continue
            if self.send(chat, "📞 Pour m'appeler : bouton « Menu » à gauche du champ de saisie → /appel.",
                         reply_markup=NO_KEYBOARD) is not None:
                self.state.d.setdefault("call_menu", []).append(chat)
                self.state.save()

    def cmd_stop(self, chat: int) -> None:
        sid = self.session(chat)
        try:
            self.engine.op({"op": "turn.cancel", "session_id": sid, "reason": "telegram /stop"})
            if sid not in self.turns:
                self.send(chat, "Rien en cours.")
        except EngineError as e:
            self.send(chat, f"⚠️ Interruption impossible : {e.code}")

    def cmd_status(self, chat: int) -> None:
        sid = self.session(chat)
        turn = self.turns.get(sid)
        pending = self.engine.op({"op": "approval.list", "session_id": sid}).get("approvals", [])
        lines = [f"Conversation : {sid.split('/')[-1]}",
                 ("En cours : " + (" · ".join(turn.tools) or "réflexion")) if turn else "Rien en cours.",
                 f"Autorisations en attente : {len(pending)}"]
        self.send(chat, "\n".join(lines))

    def run(self) -> None:
        log.info("walter-telegram: started (owners %d, engine %s)", len(self.s["owner_ids"]), self.engine.base)
        for chat in list({int(k) for k in self.state.d["chats"]}):
            try:
                self.session(chat)                    # pick up followers of known chats after a restart
            except EngineError as e:
                log.warning("resume chat follower: %s", e.code)
        self.install_call_button()
        backoff = 1.0
        while not self.stop.is_set():
            try:
                self.polling = True
                updates = self.tg.call("getUpdates", {"offset": self.state.d["offset"], "timeout": 50,
                                                      "allowed_updates": ["message", "edited_message", "callback_query",
                                                                          "message_reaction", "stopped_message_generation"]},
                                       timeout=65)
                backoff = 1.0
                self.polling = False
            except TelegramError as e:
                self.polling = False
                log.info("getUpdates: %s", e)
                self.stop.wait(e.retry_after or backoff)
                backoff = min(backoff * 2, 60)
                continue
            for u in updates:
                try:
                    m = u.get("message") or {}
                    if m.get("chat", {}).get("type") == "private" and self.owner(m.get("from")):
                        self.state.d["chats"].setdefault(str(m["chat"]["id"]), {})
                    self.handle(u)
                except Exception:  # noqa: BLE001  one bad update never stops the door
                    log.exception("update %s failed", u.get("update_id"))
                # the offset moves once handled: a crash in between replays the update, and its turn is idempotent
                # (Telegram message id = idempotency key), so it never runs twice
                self.state.d["offset"] = u["update_id"] + 1
                self.state.save()


def token_from_grant(grant: str) -> str:
    r = subprocess.run(["walter-secret", "grant", "access", grant], capture_output=True, text=True, timeout=120)
    if r.returncode or not r.stdout.strip():
        raise SystemExit(f"walter-telegram: grant {grant} unavailable (walter-secret grants {grant})")
    return r.stdout.strip()


def notify(tg: Telegram, owners: list[int], text: str, *, plain: bool, silent: bool, buttons: list | None) -> dict:
    """One message (chunked) to each owner account through Walter's bot; buttons on the last chunk."""
    parts = tgformat.chunks(text) or ["(vide)"]
    sent = 0
    for chat in owners:
        for i, part in enumerate(parts):
            payload = {"chat_id": chat, "disable_web_page_preview": True, "disable_notification": silent,
                       **({"reply_markup": {"inline_keyboard": buttons}} if buttons and i == len(parts) - 1 else {})}
            try:
                tg.call("sendMessage", {**payload, "text": part} if plain else
                        {**payload, "text": tgformat.to_html(part), "parse_mode": "HTML"})
            except TelegramError as e:
                if plain or e.code != 400:
                    raise
                tg.call("sendMessage", {**payload, "text": part})
            sent += 1
    return {"ok": True, "messages": sent}


def parse_cli(argv: list[str] | None = None) -> argparse.Namespace:
    """Options may stand between `send` and its text (`send --plain -`, the form every module uses): intermixed
    parsing. Plain parse_args took `send` and an empty text in one go and refused the trailing `-` (2026-11-13: the
    Router's proposals, alerts and gateway notices had failed this way since 10/11)."""
    ap = argparse.ArgumentParser(prog="walter-telegram")
    ap.add_argument("command", nargs="?", default="serve", choices=("serve", "check", "send"))
    ap.add_argument("text", nargs="?", help="send: the message (« - » or absent = stdin)")
    ap.add_argument("--check", action="store_true", help="same as the check command")
    ap.add_argument("--plain", action="store_true", help="send: no Markdown conversion")
    ap.add_argument("--silent", action="store_true", help="send: no notification sound")
    ap.add_argument("--buttons", help="send: inline keyboard as JSON rows [[{text, callback_data}]]")
    return ap.parse_intermixed_args(argv)


def main() -> int:
    a = parse_cli()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    s = load_settings()
    if not s["owner_ids"]:
        raise SystemExit("walter-telegram: no owner_ids in telegram.toml — nobody to serve")
    tg = Telegram(token_from_grant(s["grant"]))
    if a.command == "send":
        text = a.text if a.text not in (None, "-") else sys.stdin.read()
        try:
            out = notify(tg, s["owner_ids"], text, plain=a.plain, silent=a.silent,
                         buttons=json.loads(a.buttons) if a.buttons else None)
        except (TelegramError, ValueError) as e:
            print(json.dumps({"ok": False, "error": str(e)[:200]}))
            return 1
        print(json.dumps(out))
        return 0
    engine = Engine(s["engine_url"], Path(s["engine_token_file"]).read_text().strip())
    if a.check or a.command == "check":
        me = tg.call("getMe")
        h = engine.op({"op": "health"})
        print(json.dumps({"bot": me.get("username"), "owners": len(s["owner_ids"]), "engine": h.get("ok"),
                          "state": s["state"]}))
        return 0
    bot = Bot(s, tg, engine, State(s["state"]))
    def _stop(*_):
        bot.stop.set()
        if bot.polling:              # nothing half-handled: leave now rather than wait for the long poll
            raise SystemExit(0)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    bot.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
