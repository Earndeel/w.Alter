"""Dot in the Portal (owner 2026-12-14: « l'accès à Dot … la même fluidité que si j'étais sur la page web de Dot »).

Dot is the owner's persistent ChatGPT agent: one messaging room (chatgpt.com/dots/…) where Dot answers in several
messages, sometimes minutes later, and asks approvals before some tools. It is not a request/answer service like GPT
web, so the Portal mirrors the room in ONE engine session (the Dot conversation):
  - a Portal message with route `dot` is sent to the room as the owner (walter-llm POST /v1/web/dot op send → Browse,
    the Dot page's own composer); the turn ends once the room shows it;
  - a follower reads the room (op messages, ~1 request a second) while the conversation is in use and appends what is
    new to the session journal: Dot's messages (Markdown, its images as files of the session, its links), the owner's
    own messages written elsewhere (ChatGPT app), Dot's approvals as the Portal's approval cards (answered through the
    Dot page: op answer), their outcome when answered anywhere;
  - nothing here calls a model; the journal (walter_logs) keeps the whole exchange with its door.
State: <engine state>/dot/state.json {sid, seen {message id: updated_at}, primed, unread, last}. Follows the room
closely FOLLOW_IDLE_S after the last use (message, Portal opening the conversation, new message in the room), then
reads it every IDLE_POLL_S (owner 2026-12-16, Dot tab of the Portal: a badge when Dot wrote while he was elsewhere).
The room before the conversation is read on demand (`older`: owner 2026-12-16, « tout l'historique »), never copied;
its files are fetched only when the Portal shows them (/files/dot<key>/…, `resolve`): a page of text comes in ~1 s.
Before 16/12 the follower lost messages (catch-up read refused above 30, no reads when unused: 445 of 557 Dot messages
of 14–16/12 never copied); `dot.rebuild` (Engine API) gives a fresh Dot tab whose past is the room itself, complete,
and a catch-up now reads back to a known message (`_back_to_known`). Dot's numbered choices (`choices`) are buttons.
A message's `reply_to` (the room message it answers) travels as `reply` and is shown above it in the Portal.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import logging
import os
import re
import time
from pathlib import Path

import httpx

from . import config

log = logging.getLogger("walter.engine.dot")

DOT_ROUTE = "dot"
FOLLOW_IDLE_S = 1800
PRIME = 12                 # messages of the room shown when the Dot conversation starts
POLL = 6                   # messages read per poll (a request takes ~1 s whatever its size)
GAP = 30                   # the room API refuses limit > 30 (422, measured 16/12)
IDLE_POLL_S = 60           # one read a minute while nobody uses the Dot conversation (no model, ~1 s)
OLDER_PAGE = 30
DECISIONS = {"allow_once": "Autorisé une fois", "allow_session": "Autorisé pour la session",
             "always_allow": "Toujours autorisé", "deny": "Refusé"}
RESPONSE_LABEL = {("accept", "session"): "Autorisé pour la session", ("accept", "always"): "Toujours autorisé",
                  ("accept", None): "Autorisé", ("decline", None): "Refusé", ("deny", None): "Refusé"}
IMAGE_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _epoch(iso) -> float:
    """The room's ISO time (2026-12-02T18:32:06.162637Z) → seconds; unknown → +inf (kept out of the past)."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return float("inf")


def _write(path: Path, data: dict) -> None:
    import json
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def _read(path: Path) -> dict:
    import json
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


CALL_WAIT_S = 180                            # a call's summary comes a few seconds after it; then without it


def call_text(m: dict) -> str:
    """A voice call with Dot as one message: its length, then the service's summary (owner 2026-12-18)."""
    c = m.get("call") or {}
    n = int(c.get("seconds") or 0)
    length = f"{n // 60} min {n % 60:02d} s" if n >= 60 else f"{n} s" if n else ""
    text = "" if c.get("pending") else (m.get("text") or "").strip()
    return "**Appel vocal avec Dot" + (f" · {length}" if length else "") + "**" + (f"\n\n{text}" if text else "")


class DotLink:
    def __init__(self, engine):
        self.e = engine
        self.dir = engine.s.state / "dot"
        self.path = self.dir / "state.json"
        self.st = _read(self.path)
        self.st.setdefault("seen", {})
        self.st.setdefault("unread", 0)
        self.st.pop("urls", None)                # left by the first Dot-tab build (16/12): links now made on demand
        self.task: asyncio.Task | None = None
        self.idle_task: asyncio.Task | None = None
        self.lazy: dict[str, dict] = {}          # files of old messages, fetched when the Portal shows them
        self.scan: asyncio.Task | None = None    # one read of the room for the choices copied before 16/12
        self.used_at = 0.0
        self.sync_lock = asyncio.Lock()
        self.sending: set[str] = set()          # his words on their way from the Portal: never shown twice

    def _save(self) -> None:
        seen = self.st.get("seen") or {}
        if len(seen) > 2000:                    # oldest first (insertion order): the room only grows at its end
            self.st["seen"] = dict(list(seen.items())[-1500:])
        _write(self.path, self.st)

    def session_id(self) -> str | None:
        return self.st.get("sid")

    # ── the Dot tab of the Portal (owner 2026-12-16) ──
    def start(self) -> None:
        """Read the room once a minute while nobody follows it closely: what Dot writes comes in, with a badge."""
        if self.idle_task is None or self.idle_task.done():
            self.idle_task = asyncio.get_running_loop().create_task(self._idle())

    async def _idle(self) -> None:
        if self.st.get("sid") and not self.st.get("choices_scanned"):
            with contextlib.suppress(Exception):
                await self.recent_choices()
        while not self.e.stopping:
            await asyncio.sleep(IDLE_POLL_S)
            sid = self.st.get("sid")
            if not sid or (self.task is not None and not self.task.done()):
                continue
            try:
                a = self.e.load(sid)
                if a is not None and await self.sync(a):   # new words often come in a series: read closely 2 min
                    self.used_at = time.monotonic() - FOLLOW_IDLE_S + 120
                    self.task = asyncio.get_running_loop().create_task(self._follow(sid))
            except Exception as e:  # noqa: BLE001 — the next minute tries again
                log.warning("dot idle read: %s", type(e).__name__)

    def rebind(self, a) -> None:
        """This (new, empty) conversation becomes the Dot tab (owner 2026-12-16): the room before now is read from the
        room on demand (`older`, complete), what Dot writes from now on is copied here."""
        self.st = {"sid": a.sid, "primed": False, "seen": {}, "unread": 0, "since": time.time(),
                   "choices": {}, "choices_scanned": True}
        self._save()

    def status(self) -> dict:
        return {"unread": int(self.st.get("unread") or 0), "last": self.st.get("last"), "owner_at": self.st.get("owner_at")}

    def seen_now(self) -> None:
        if self.st.get("unread"):
            self.st["unread"] = 0
            self._save()

    def _unread(self, mid: str, text: str, at: str | None) -> None:
        self.st["unread"] = int(self.st.get("unread") or 0) + 1
        self.st["last"] = {"id": mid, "text": _norm(text)[:280], "at": at}

    async def call(self, op: str, timeout: float = 60, **body) -> dict:
        try:
            r = await self.e.llm.http.post(f"{config.LLM_URL}/v1/web/dot", json={"op": op, **body},
                                           headers={"Authorization": f"Bearer {self.e.llm.token()}"},
                                           timeout=httpx.Timeout(timeout, connect=5.0))
            out = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": type(e).__name__}
        return out if isinstance(out, dict) else {"ok": False, "error": "bad_answer"}

    # ── the owner writes to Dot ──
    async def turn(self, a, turn: int, words: str, files: list) -> tuple[str, dict, dict | None]:
        if self.st.get("sid") != a.sid:          # this conversation becomes the Dot conversation
            self.st.update(sid=a.sid, primed=False)
            self._save()
        self.watch(a)
        with contextlib.suppress(Exception):
            await self.sync(a)                   # what arrived before his message stays before it
        if not words.strip() and not files:
            return "error", {"kind": "error", "error": {"code": "dot"}}, {"kind": "dot", "message": "empty"}
        body: dict = {"text": words}
        if files:                                # his files go to Dot as files, through its page (17/12)
            body["files"] = await asyncio.to_thread(
                lambda: [{"name": Path(p).name, "data": base64.b64encode(Path(p).read_bytes()).decode()} for p in files])
        key = _norm(words)
        self.sending.add(key)
        try:
            out = await self.call("send", timeout=240 + 30 * len(files), **body)   # page reopened, upload: minutes (17/12)
        finally:
            self.sending.discard(key)
        if not out.get("ok"):
            code = str(out.get("error") or "unreachable")[:200]
            a.session.append("user/message", {"text": f"Dot n'a pas reçu le message : {code}", "turn": turn,
                                              "source": {"kind": "dot-error"}})
            return "error", {"kind": "error", "error": {"code": "dot"}}, {"kind": "dot", "message": code}
        if out.get("message_id"):                # his message is already in this conversation: never twice
            self.st["seen"][out["message_id"]] = ""
            self._save()
        self.watch(a)
        return "ok", {"kind": "completed"}, None

    # ── following the room ──
    def watch(self, a) -> None:
        """The Dot conversation is in use: follow the room (again) for FOLLOW_IDLE_S."""
        if a.sid != self.st.get("sid"):
            return
        self.used_at = time.monotonic()
        if self.task is None or self.task.done():
            self.task = asyncio.get_running_loop().create_task(self._follow(a.sid))

    async def _follow(self, sid: str) -> None:
        fails = 0
        while not self.e.stopping and time.monotonic() - self.used_at < FOLLOW_IDLE_S and self.st.get("sid") == sid:
            a = self.e.load(sid)
            if a is None:
                return
            try:
                changed = await self.sync(a)
                fails = 0
                if changed:
                    self.used_at = time.monotonic()
            except Exception as e:  # noqa: BLE001 — the follower never dies on one bad read
                fails += 1
                log.warning("dot follow: %s", type(e).__name__)
            await asyncio.sleep(0.3 if not fails else min(30, 2 ** fails))

    async def sync(self, a) -> bool:
        async with self.sync_lock:
            primed = bool(self.st.get("primed"))
            out = await self.call("messages", timeout=30, limit=POLL if primed else PRIME)
            if not out.get("ok"):
                raise RuntimeError(str(out.get("error") or "read"))
            msgs = [m for m in out.get("messages") or [] if isinstance(m, dict) and m.get("id")]
            seen = self.st["seen"]
            if primed and msgs and not any(m["id"] in seen for m in msgs):     # more arrived than one read holds:
                msgs = await self._back_to_known(msgs)   # read back to a message already here, none is lost (16/12)
            changed = False
            for m in msgs:
                changed |= await self._absorb(a, m, primed)
            if not primed:
                self.st["primed"] = True
                changed = True
            if changed:
                self._save()
            return changed

    async def _back_to_known(self, msgs: list) -> list:
        seen, got = self.st["seen"], {m["id"]: m for m in msgs}
        out = await self.call("messages", timeout=30, limit=GAP)
        page = [m for m in out.get("messages") or [] if isinstance(m, dict) and m.get("id")] if out.get("ok") else []
        for _ in range(40):                      # 40 pages of 30: an engine stopped for a long while
            if not page:
                break
            got.update({m["id"]: m for m in page if m["id"] not in got})
            if any(m["id"] in seen for m in page) or len(page) < GAP:
                break
            out = await self.call("messages", timeout=30, limit=GAP, before=page[0]["id"])
            page = [m for m in out.get("messages") or [] if isinstance(m, dict) and m.get("id")] if out.get("ok") else []
        ordered = sorted(got.values(), key=lambda m: _epoch(m.get("at")))
        last = max((i for i, m in enumerate(ordered) if m["id"] in seen), default=-1)
        return ordered[last + 1:]                # what came after the newest message already here

    async def _absorb(self, a, m: dict, primed: bool) -> bool:
        seen = self.st["seen"]
        mid, upd = m["id"], m.get("updated") or ""
        ap = m.get("approval")
        rid = "dot:" + mid
        if mid in seen:
            if seen[mid] == upd:
                return False
            seen[mid] = upd
            if ap and ap.get("answered") and rid in self.e.approvals:     # answered here or on another screen
                self._settled(a, rid, ap)
            return True
        call = m.get("call")
        if primed and call and call.get("pending") and time.time() - _epoch(m.get("at")) < CALL_WAIT_S:
            return False                         # its summary is being written: taken at a next read (18/12)
        seen[mid] = upd
        if not primed:                           # the room before this conversation: read there, not copied here;
            if ap and not ap.get("answered"):    # only an approval still waiting comes in
                self._approval(a, rid, ap)
            return True
        if m.get("deleted"):
            return True
        if call:                                 # the service's summary of a call, never his own words (18/12)
            self.st["owner_at"] = m.get("at")
            a.session.append("assistant/message", {"text": call_text(m), "turn": a.turn_no, "via": DOT_ROUTE,
                                                   "model": "Dot", "dot_id": mid})
            return True
        if m.get("author") == "owner":           # written to Dot elsewhere (ChatGPT app, chatgpt.com)
            if _norm(m.get("text") or "") in self.sending:
                return True
            self.st["owner_at"] = m.get("at")    # he is talking to Dot there: the Mac app keeps quiet (16/12)
            a.session.append("user/message", {"text": m.get("text") or "", "turn": a.turn_no,
                                              "source": {"kind": "user", "route": DOT_ROUTE, "via": "dot-app"},
                                              **({"reply": m["reply_to"]} if m.get("reply_to") else {})})
            return True
        if ap:
            self._approval(a, rid, ap)
            self._unread(mid, ap.get("message") or "Dot demande une autorisation", m.get("at"))
            return True
        text = (m.get("text") or "").strip()
        cards = []                               # a non-image file = ONE card (its player), never also a link (17/12)
        for at in m.get("attachments") or []:
            if at.get("kind") == "link" and at.get("url") and at["url"] not in text:
                text += f"\n\n[{at.get('title') or at['url']}]({at['url']})"
            elif at.get("kind") == "file" and at.get("url"):
                url, image, card = await self._file(a, at)
                if url and image:
                    text += f"\n\n![{at.get('name') or ''}]({url})"
                elif card:
                    cards.append(card)
        if text:
            a.session.append("assistant/message", {"text": text, "turn": a.turn_no, "via": DOT_ROUTE, "model": "Dot",
                                                   "dot_id": mid, **({"choices": m["choices"]} if m.get("choices") else {}),
                                                   **({"reply": m["reply_to"]} if m.get("reply_to") else {})})
        for card in cards:                       # after the words that present it
            a.session.append("deliverable", {**card, "turn": a.turn_no})
        if text or cards:
            self._unread(mid, (m.get("text") or "").strip() or "Dot a envoyé un fichier", m.get("at"))
        return True

    async def recent_choices(self) -> dict:
        """{dot message id: [choices]} for the messages copied before 16/12, whose copies lack them: the room is read
        back once to the conversation's first copied message (in the background at start), then kept in the state."""
        if not self.st.get("choices_scanned"):
            if self.scan is None or self.scan.done():
                self.scan = asyncio.get_running_loop().create_task(self._scan_choices())
            out = await asyncio.shield(self.scan)
            if not out.get("ok"):
                return out
        return {"ok": True, "choices": self.st.get("choices") or {}}

    async def _scan_choices(self) -> dict:
        sid = self.st.get("sid")
        a = self.e.load(sid) if sid else None
        first = self._cut(a)[0] if a is not None else None
        found, before = {}, None
        for _ in range(120):
            out = await self.call("messages", timeout=30, limit=OLDER_PAGE, **({"before": before} if before else {}))
            if not out.get("ok"):
                return {"ok": False, "error": out.get("error")}
            msgs = [m for m in out.get("messages") or [] if isinstance(m, dict) and m.get("id")]
            found.update({m["id"]: m["choices"] for m in msgs if m.get("choices")})
            if len(msgs) < OLDER_PAGE or not first or any(m["id"] == first for m in msgs):
                break
            before = msgs[0]["id"]
        self.st.update(choices=found, choices_scanned=True)
        self._save()
        return {"ok": True}

    # ── the room before this conversation, read on demand (owner 2026-12-16) ──
    def _cut(self, a) -> tuple[str | None, float]:
        """Where the copied part starts: the oldest Dot message of the conversation, and the conversation's start."""
        evs = a.session.events
        first = next((e for e in evs if e.get("type") == "assistant/message" and (e.get("data") or {}).get("dot_id")), None)
        start = float(self.st.get("since") or 0) or ((evs[0]["time"] / 1000) if evs else time.time())
        return ((first["data"]["dot_id"]) if first else None), start

    async def older(self, a, cursor: str | None) -> dict:
        """One page of the room before what this conversation shows, as the Portal's events (oldest first):
        {events, cursor (None = the room's beginning)}."""
        first, start = self._cut(a)
        before = cursor or first
        for _ in range(8):                       # pages that only hold what is already shown are skipped
            out = await self.call("messages", timeout=30, limit=OLDER_PAGE, **({"before": before} if before else {}))
            if not out.get("ok"):
                return {"ok": False, "error": str(out.get("error") or "read")[:200]}
            msgs = [m for m in out.get("messages") or [] if isinstance(m, dict) and m.get("id")]
            more = len(msgs) >= OLDER_PAGE
            keep = [m for m in msgs if _epoch(m.get("at")) < start - 1 and not m.get("deleted")]
            if keep or not more:
                evs = [e for e in (self._event(a, m) for m in keep) if e]
                return {"ok": True, "events": evs, "cursor": msgs[0]["id"] if more and msgs else None}
            before = msgs[0]["id"]
        return {"ok": True, "events": [], "cursor": before}

    def _event(self, a, m: dict) -> dict | None:
        at = m.get("at")
        if m.get("author") == "owner" and not m.get("call"):
            return {"type": "message.user", "text": m.get("text") or "", "route": DOT_ROUTE, "via": "dot-app",
                    "at": _epoch(at) * 1000 if at else None, "dot_old": True,
                    **({"reply": m["reply_to"]} if m.get("reply_to") else {})}
        ap = m.get("approval")
        if m.get("call"):
            text = call_text(m)
        elif ap:
            text = f"*{ap.get('message') or ap.get('tool') or 'Autorisation'}* — " + \
                   (self._label(ap) if ap.get("answered") else "sans réponse")
        else:
            text = (m.get("text") or "").strip()
            for att in m.get("attachments") or []:
                if att.get("kind") == "link" and att.get("url") and att["url"] not in text:
                    text += f"\n\n[{att.get('title') or att['url']}]({att['url']})"
                elif att.get("kind") == "file" and att.get("url"):
                    url, image = self._lazy(a, att)
                    text += f"\n\n![{att.get('name') or ''}]({url})" if image else f"\n\n[{att.get('name') or 'fichier'}]({url})"
        if not text.strip():
            return None
        return {"type": "message.assistant", "text": text, "via": DOT_ROUTE, "model": "Dot",
                "at": _epoch(at) * 1000 if at else None, "dot_old": True,
                **({"choices": m["choices"]} if m.get("choices") else {}),
                **({"reply": m["reply_to"]} if m.get("reply_to") else {})}

    @staticmethod
    def _name(at: dict) -> str:
        return re.sub(r"[^\w.-]+", "_", Path(str(at.get("name") or "fichier")).name).strip("_") or "fichier"

    async def _fetch(self, sid: str, at: dict) -> tuple[Path | None, str]:
        """The file on disk, fetched from the room the first time: (path, mime)."""
        mime = str(at.get("mime") or "")
        name = self._name(at)
        fid = re.sub(r"[^\w-]+", "_", str(at.get("file_id") or ""))[:80] or \
            hashlib.sha256(str(at.get("url")).encode()).hexdigest()[:24]
        folder = self.dir / "files" / sid
        path = folder / f"{fid}-{name}"
        for p in [path] + ([] if path.suffix else [path.with_suffix(x) for x in IMAGE_EXT.values()]):
            if p.is_file():
                return p, mime
        out = await self.call("file", timeout=90, url=at["url"])
        if not out.get("ok") or not out.get("data"):
            return None, mime
        mime = mime or str(out.get("mime") or "")
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not path.suffix and mime in IMAGE_EXT:
            path = path.with_suffix(IMAGE_EXT[mime])
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as h:
            h.write(base64.b64decode(out["data"]))
        return path, mime

    @staticmethod
    def _is_image(mime: str, name: str) -> bool:
        return mime.startswith("image/") or Path(name).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif")

    async def _file(self, a, at: dict) -> tuple[str | None, bool, dict | None]:
        """(url, image, card): an image goes inside the message; any other file is a card, announced by the caller."""
        path, mime = await self._fetch(a.sid, at)
        if path is None:
            return None, False, None
        image = self._is_image(mime, path.name)
        url = self.e.deliverable(a, str(path), self._name(at), announce=False)
        return url, image, (None if image else {"url": url, "title": self._name(at), "path": str(path)})

    def _lazy(self, a, at: dict) -> tuple[str, bool]:
        """A link to a file of an old message, fetched only when the Portal asks for it (`resolve`)."""
        name = self._name(at)
        key = hashlib.sha256(str(at.get("file_id") or at.get("url")).encode()).hexdigest()[:32]
        self.lazy[key] = {**at, "sid": a.sid}
        if len(self.lazy) > 5000:
            self.lazy = dict(list(self.lazy.items())[-4000:])
        return f"/files/dot{key}/{name}", self._is_image(str(at.get("mime") or ""), name)

    async def resolve(self, key: str) -> Path | None:
        at = self.lazy.get(key)
        if not at:
            return None
        path, _ = await self._fetch(at["sid"], at)
        return path

    # ── Dot's approvals = the Portal's approval cards ──
    def _approval(self, a, rid: str, ap: dict) -> None:
        root = a.root()
        what = " · ".join(x for x in (ap.get("connector"), ap.get("tool")) if x)
        if ap.get("answered"):                   # already answered on another screen: a line, no buttons
            a.session.append("assistant/message", {"text": f"*{ap.get('message') or what}* — {self._label(ap)}",
                                                   "turn": a.turn_no, "via": DOT_ROUTE, "model": "Dot"})
            return
        if rid in self.e.approvals:
            return
        view = {"request_id": rid, "session_id": root.meta.get("engine_session") or root.sid,
                "tool": f"Dot · {what}" if what else "Dot", "reason": ap.get("message") or None,
                "summary": ap.get("message") or "", "child": False, "via": DOT_ROUTE,
                "options": [o for o in ap.get("options") or [] if o.get("decision") in DECISIONS],
                "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        self.e.approvals[rid] = {"view": view, "future": None, "principal": root.principal, "sid": root.sid,
                                 "dot": rid[4:]}
        a.session.append("approval/asked", {"request_id": rid, "tool": view["tool"], "reason": view["reason"],
                                            "via": DOT_ROUTE})
        self.e._approval_event(root, {"type": "approval.requested", **view})

    @staticmethod
    def _label(ap: dict) -> str:
        r = ap.get("response") or {}
        return RESPONSE_LABEL.get((r.get("action"), r.get("persist")), RESPONSE_LABEL.get((r.get("action"), None),
                                                                                          "Répondu"))

    def _settled(self, a, rid: str, ap: dict, decision: str | None = None) -> None:
        p = self.e.approvals.pop(rid, None)
        if p is None:
            return
        root = a.root()
        accepted = (decision != "deny") if decision else ((ap.get("response") or {}).get("action") == "accept")
        a.session.append("approval/decided", {"request_id": rid, "tool": p["view"]["tool"], "via": DOT_ROUTE,
                                              "outcome": "allowed" if accepted else "rejected",
                                              "label": DECISIONS.get(decision or "") or self._label(ap)})
        self.e._approval_event(root, {"type": "approval.answered", "request_id": rid,
                                      "decision": "allow_once" if accepted else "deny"})

    async def answer(self, rid: str, decision: str) -> dict:
        p = self.e.approvals.get(rid)
        if not p or not p.get("dot"):
            raise KeyError(rid)
        out = await self.call("answer", timeout=60, message_id=p["dot"], decision=decision)
        if not out.get("ok"):
            return {"accepted": False, "request_id": rid, "error": out.get("error")}
        a = self.e.load(p["sid"])
        if a is not None:
            self._settled(a, rid, {}, decision)
            self.watch(a)
        return {"accepted": True, "request_id": rid, "outcome": decision}
