"""The door's message ledger (2026-12-01, Telegram native UX): which Telegram message is which engine exchange.

One row per message the door saw or sent in an owner chat — direction, engine session, the request it belongs to
(`tg-<chat>-<message id>` for the owner's, the turn's request for Walter's), its kind (request, answer, notice,
status…) and the first characters of its text. It lets a native reply (Reply-to, a quote) name the exchange it points
at, an edit find the message it changes, a reaction find what it judges, and a late result answer the very message it
belongs to. It is a routing index, never a second journal: the conversation itself is the engine's, Memory's and
walter_logs'. SQLite of the standard library, in the door's state folder (0600); rows older than `keep_days` go.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path

EXCERPT = 1500

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    chat       INTEGER NOT NULL,
    tg_id      INTEGER NOT NULL,
    dir        TEXT    NOT NULL,          -- in (from the owner) | out (from Walter's bot)
    session    TEXT,
    request_id TEXT,                      -- the engine request this message is, or answers
    kind       TEXT,                      -- request | edit | answer | partial | notice | approval | status | other
    at         REAL    NOT NULL,
    text       TEXT,
    PRIMARY KEY (chat, tg_id)
);
CREATE INDEX IF NOT EXISTS messages_request ON messages (chat, request_id);
"""


class Ledger:
    def __init__(self, directory: str | Path, keep_days: int = 90):
        path = Path(directory) / "messages.db"
        fresh = not path.exists()
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        if fresh:
            os.chmod(path, 0o600)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")        # an index: a lost last row after a power cut is harmless
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()
        self.keep_s = keep_days * 86400
        self._pruned = 0.0

    def put(self, chat: int, tg_id: int | None, direction: str, *, session: str | None = None,
            request_id: str | None = None, kind: str = "other", text: str = "") -> None:
        if not tg_id:
            return
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO messages VALUES (?,?,?,?,?,?,?,?)",
                            (chat, int(tg_id), direction, session, request_id, kind, time.time(),
                             (text or "")[:EXCERPT]))
            if time.time() - self._pruned > 86400:
                self._pruned = time.time()
                self.db.execute("DELETE FROM messages WHERE at < ?", (time.time() - self.keep_s,))

    def get(self, chat: int, tg_id: int | None) -> dict | None:
        if not tg_id:
            return None
        with self.lock:
            r = self.db.execute("SELECT chat, tg_id, dir, session, request_id, kind, at, text FROM messages "
                                "WHERE chat=? AND tg_id=?", (chat, int(tg_id))).fetchone()
        return dict(zip(("chat", "tg_id", "dir", "session", "request_id", "kind", "at", "text"), r)) if r else None

    def answered_after(self, chat: int, tg_id: int) -> bool:
        """Did Walter send an answer after this message? Then a new answer to it is no longer adjacent."""
        with self.lock:
            return self.db.execute("SELECT 1 FROM messages WHERE chat=? AND dir='out' AND kind='answer' AND tg_id>? "
                                   "LIMIT 1", (chat, int(tg_id))).fetchone() is not None

    def last_out(self, chat: int) -> int | None:
        with self.lock:
            r = self.db.execute("SELECT MAX(tg_id) FROM messages WHERE chat=? AND dir='out'", (chat,)).fetchone()
        return r[0] if r else None
