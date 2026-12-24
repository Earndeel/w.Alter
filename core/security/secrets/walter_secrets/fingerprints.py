"""Value-free fingerprints of the vault's secret values, so other modules can mask them without ever holding them.

walter-logs (and the core.events write door) must mask a credential even when nothing in its shape says it is one
(2026-10-30: a bare 32-hex Kie key pasted in a Claude Code chat was written in clear to walter_logs). The index holds,
for every secret value of the owner's Bitwarden, only HMAC-SHA256(local key, value) truncated to 128 bits, plus the
set of value lengths. The key is a random local file (0600): without it the index cannot be tested offline against a
dictionary of weak passwords.

  build()                  read the whole vault (shared bw session), write the index; called by secrets_sync watch
                           on every vault revision, or `walter-secret fingerprints build`
  status()                 counts and age, never a value
  scrub(text)              text with every known vault value replaced by «secret:vault» (fail-open when no index)

Indexed: login password and TOTP seed, every hidden custom field, text custom fields whose name says they hold a
secret (secret_field), card number and code, identity numbers.
Skipped: values with whitespace, shorter than 8, short single-class values (8–11 chars, letters only or digits
only), e-mail addresses, URLs, dates, booleans; text fields that are metadata (project, domain, host, account id,
handle, said_on… — 2026-12-10). Notes are not indexed (free text).
"""
from __future__ import annotations

import bisect
import hashlib
import hmac
import json
import os
import re
import secrets as _random
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import settings

KEY_FILE = settings.path("fingerprint_key", "@instance/state/secrets/fingerprint.key")
INDEX_FILE = settings.path("fingerprints", "@instance/state/secrets/fingerprints.json")
MASK = "«secret:vault»"
MIN_LEN = 8
_TOKEN = re.compile(r"[^\s'\"`<>()\[\]{}|,;\\]+")
_CUT = re.compile(r"['\"`<>()\[\]{}|,;\\]")          # what ends a token: a value holding one is searched whole (_special)
_WORD = re.compile(r"\w")
_SPLIT = "=:&?/@#"
_BOUNDARY = "$.-+"
_BOUNDARY_RE = re.compile(r"([$.\-+]+)")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)
# A date is ordinary text whatever field holds it: indexed, it masked every mention of that day (2026-12-10).
_DATE = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?:[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
                   r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}")
# A text custom field holds a secret only when its name says so (see secret_field).
_STRONG_SECRET_NAME = re.compile(r"^sk_|secret|passw|pwd|passphrase|token|private|credential|recovery|seed|otp|cookie"
                                 r"|signature|salt|pin.?code|^pin$", re.I)
_WEAK_SECRET_NAME = re.compile(r"key|auth(?!or)|session", re.I)
_PUBLIC_NAME = re.compile(r"public|_name$|^name$|_id$|user.?name|handle|host|domain|dns|endpoint|region|address|shop"
                          r"|projet|project|entity|memory_item|said_on|source_event|url|e-?mail", re.I)
_RELOAD_S = 30


def _write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def _key(create: bool = False) -> bytes | None:
    try:
        return KEY_FILE.read_bytes()
    except OSError:
        if not create:
            return None
    key = _random.token_bytes(32)
    _write_private(KEY_FILE, key)
    return key


def _digest(key: bytes, value: str) -> str:
    return hmac.digest(key, value.encode(), "sha256")[:16].hex()


def worth_indexing(value) -> bool:
    if not isinstance(value, str):
        return False
    v = value.strip()
    if len(v) < MIN_LEN or any(c.isspace() for c in v) or v.lower() in ("true", "false", "null", "none"):
        return False
    if _EMAIL.match(v) or re.match(r"^[a-z][a-z0-9+.-]*://", v, re.I) or _DATE.fullmatch(v):
        return False
    classes = sum(bool(re.search(rx, v)) for rx in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]"))
    return len(v) >= 12 or classes >= 2


def secret_field(field: dict) -> bool:
    """A hidden custom field is a secret by declaration. A text field is metadata (project, domain, host, account id,
    handle, the date a value was given…) unless its name says it holds a secret: `sk_live_…`, `password`, `bot_token`
    always; `…key`, `auth…`, `session…` unless the name also says public or label (`peer_public_key`, `aa_key_name`).
    2026-12-10: text fields « projet » / « domaine » / « said_on » were indexed, so the project's name, its domain and
    those dates were masked in walter_logs and core.events, and every engine run naming them lost its cloud models."""
    if field.get("type") == 1:
        return True
    if field.get("type") != 0:
        return False
    name = (field.get("name") or "").strip()
    return bool(_STRONG_SECRET_NAME.search(name)
                or (_WEAK_SECRET_NAME.search(name) and not _PUBLIC_NAME.search(name)))


def secret_values(item: dict) -> list[str]:
    """The values of one Bitwarden item that are secrets (see module doc)."""
    out = []
    login = item.get("login") or {}
    out += [login.get("password"), login.get("totp")]
    out += [f.get("value") for f in item.get("fields") or [] if secret_field(f)]
    card = item.get("card") or {}
    out += [card.get("number"), card.get("code")]
    ident = item.get("identity") or {}
    out += [ident.get("ssn"), ident.get("passportNumber"), ident.get("licenseNumber")]
    return [v.strip() for v in out if worth_indexing(v)]


def build() -> dict:
    """Fingerprint every secret value of the vault (one `bw list items`, shared session)."""
    from .secrets_sync import bw
    bw("sync")
    items = json.loads(bw("list", "items"))
    key = _key(create=True)
    digests, lengths, special = set(), set(), {}
    for item in items:
        for v in secret_values(item):
            digests.add(_digest(key, v))
            lengths.add(len(v))
            if _CUT.search(v):
                special.setdefault(_digest(key, "head:" + v[:2]), set()).add(len(v))
    index = {"built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": len(items),
             "values": len(digests), "lengths": sorted(lengths), "special": {h: sorted(x) for h, x in special.items()}, "digests": sorted(digests)}
    _write_private(INDEX_FILE, json.dumps(index).encode())
    _matcher.reset()
    return status()


def status() -> dict:
    try:
        idx = json.loads(INDEX_FILE.read_text())
    except (OSError, ValueError):
        return {"ok": False, "index": str(INDEX_FILE), "error": "no index (walter-secret fingerprints build)"}
    return {"ok": True, "index": str(INDEX_FILE), "built_at": idx.get("built_at"), "items": idx.get("items"),
            "values": idx.get("values")}


class _Matcher:
    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self._checked, self._mtime, self._key, self._lengths, self._digests = 0.0, None, None, frozenset(), frozenset()
        self._specials, self._heads = {}, {}

    def _load(self) -> bool:
        now = time.monotonic()
        with self._lock:
            if now - self._checked >= _RELOAD_S:
                self._checked = now
                try:
                    mtime = INDEX_FILE.stat().st_mtime
                    if mtime != self._mtime:
                        idx = json.loads(INDEX_FILE.read_text())
                        key = _key()
                        if key:
                            self._key, self._mtime = key, mtime
                            self._lengths, self._digests = frozenset(idx["lengths"]), frozenset(idx["digests"])
                            self._specials = {h: sorted(x, reverse=True) for h, x in (idx.get("special") or {}).items()}
                            self._heads = {}
                except (OSError, ValueError, KeyError):
                    pass
            return bool(self._key and self._digests)

    def _hit(self, tok: str) -> bool:
        return len(tok) in self._lengths and _digest(self._key, tok) in self._digests

    def _strip_boundary(self, tok: str) -> str | None:
        s = tok.strip(_BOUNDARY)
        if s and s != tok and self._hit(s):
            i = tok.find(s)
            return tok[:i] + MASK + tok[i + len(s):]
        return None

    def _split_boundary(self, tok: str) -> str | None:
        for sep in _BOUNDARY:
            if sep in tok:
                parts = tok.split(sep)
                out = [MASK if len(p) >= MIN_LEN and self._hit(p) else p for p in parts]
                res = sep.join(out)
                if res != tok:
                    return res
        parts = _BOUNDARY_RE.split(tok)
        if len(parts) > 1:
            out = [MASK if i % 2 == 0 and len(p) >= MIN_LEN and self._hit(p) else p for i, p in enumerate(parts)]
            res = "".join(out)
            if res != tok:
                return res
        return None

    def _token(self, tok: str) -> str:
        if len(tok) < MIN_LEN:
            return tok
        if self._hit(tok):
            return MASK
        hit = self._strip_boundary(tok)
        if hit is not None:
            return hit
        for sep in _SPLIT:                          # KEY=value, user:pass, ?key=value&…, a/b
            if sep in tok:
                res = sep.join(self._token(part) for part in tok.split(sep))
                if res != tok:
                    return res
                break
        hit = self._split_boundary(tok)
        return hit if hit is not None else tok

    def _special(self, chunk: str) -> str:
        """A value holding ( ; , ' … would be cut by _TOKEN (2026-12-24): such values are tried whole (by the keyed print of their
        first two characters, then their length), from and to a place where a word may start or end, and only where the piece holds one of these characters."""
        n = len(chunk)
        if n < MIN_LEN or not _CUT.search(chunk):
            return chunk
        edge = [i for i in range(n + 1) if i in (0, n) or not (_WORD.match(chunk[i - 1]) and _WORD.match(chunk[i]))]
        ends, cuts = set(edge), [m.start() for m in _CUT.finditer(chunk)]
        out, done = [], 0
        if len(self._heads) > 20000:
            self._heads = {}
        for i in edge:
            if i < done:
                continue
            k = bisect.bisect_left(cuts, i)
            if k == len(cuts):
                break
            head = chunk[i:i + 2]
            sizes = self._heads.get(head)
            if sizes is None:
                sizes = self._heads[head] = self._specials.get(_digest(self._key, "head:" + head), ())
            for size in sizes:
                j = i + size
                if j in ends and cuts[k] < j and _digest(self._key, chunk[i:j]) in self._digests:
                    out += [chunk[done:i], MASK]
                    done = j
                    break
        return "".join(out) + chunk[done:]

    def scrub(self, text):
        if not text or not isinstance(text, str) or not self._load():
            return text
        if self._specials and _CUT.search(text):
            text = re.sub(r"\S+", lambda m: self._special(m.group()), text)
        return _TOKEN.sub(lambda m: self._token(m.group()), text)


_matcher = _Matcher()


def scrub(text):
    """Every known vault value in `text` replaced by «secret:vault». Without an index, the text is unchanged."""
    return _matcher.scrub(text)
