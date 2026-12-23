"""Walter's authorizations (grants): one registry, one renewer per grant, access through one interface.

A grant is anything that lets Walter act somewhere: its own identities (its Telegram bot, its subscription sessions,
its Google Cloud client, its tunnels) and access delegated to the owner's accounts (Gmail and Calendar reading,
Beeper, the Drive of the Raw Vault). Modules ask `access(id)` (or `walter-secret grant access|exec`); they never read
a token file themselves, and only the grant's renewer refreshes it.

Cards (no secret): the active instance's accounts/<id>.toml —
    title, owner = "walter" | "owner", kind = api_key | bot | oauth | subscription | tunnel | storage | cookies,
    provider, scopes, consumers, renewer = "walter-secrets" | "vendor:<cli>" | "none", notes
    [secret]   token = "<storage>", client = "<storage>" (OAuth client, optional), any other named secret part
    [attributes] non-secret values kept next to the grant (account id, login e-mail…), same storage forms
    allow = ["<component>", …]  components allowed to read it; when present, every read names its reader
               (`access(id, consumer=…)`, `walter-secret grant access <id> --as <component>`) and others are refused
    [env]      NAME = "<part>" | "attribute:<key>": the variable name a component knows the secret by (provider
               configs, third-party CLIs). `env_value(NAME, consumer)` and `environment(ids, consumer)` resolve them;
               the only source is the grant's storage — there is no env-file or Hermes fallback (2026-11-11).
Storage: "vault:<item>#<field>" (Bitwarden), "file:<path>" or "file:<path>#<dotted.json.key>" (a declared private
file, while the grant still lives at its historical place), "external:<where>" (not readable from here).
All processes run as the same system user: `allow` is an enforced contract plus an audit trail (every read records
grant, part and reader, never a value), not an operating-system barrier.
"""
from __future__ import annotations

import base64
import fcntl
import json
import os
import select
import stat
import subprocess
import threading
import time
import tomllib
import tempfile
from pathlib import Path

from . import settings

KINDS = {"api_key", "bot", "oauth", "subscription", "tunnel", "storage", "cookies"}
OWNERS = {"walter", "owner"}
REFRESH_MARGIN = {"oauth": 60, "subscription": 3600}
CODEX_REFRESH_RETRY_S = 60
STALE_AFTER_S = 3600   # a token walter-secrets renews but left expired this long is not being renewed: report it
_lock = threading.Lock()


def _oauth_state(tok: dict) -> tuple[str | None, float]:
    """(access token, expiry epoch) of an OAuth token file, in either shape kept on this host: ours
    {access_token, expires_at} or google-auth's authorized-user file {token, expiry: ISO 8601 UTC} (written by the
    Google Workspace skill). Reading only `expires_at` saw every google-auth file as expired since 1970 (25/11)."""
    if tok.get("expires_at") is not None:
        return tok.get("access_token"), float(tok["expires_at"])
    expiry = tok.get("expiry")
    if expiry:
        from datetime import datetime, timezone
        when = datetime.fromisoformat(str(expiry).replace("Z", "+00:00"))
        return tok.get("access_token") or tok.get("token"), \
            (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()
    return tok.get("access_token") or tok.get("token"), 0.0


def _refresh_error_file(path: Path) -> Path:
    return path.with_name(path.name + ".refresh-error")


def _note_refresh(path: Path, status: int | None) -> None:
    """Remember the last refused refresh beside the token (metadata only), so health reports it; a success clears it."""
    note = _refresh_error_file(path)
    try:
        if status is None:
            note.unlink(missing_ok=True)
        else:
            settings.write_private(note, json.dumps({"at": time.time(), "http_status": status}))
    except OSError:
        pass       # a health note must never change the refresh outcome


class GrantError(RuntimeError):
    pass


# ── registry ───────────────────────────────────────────────────────────────────────────────────────────────
_INSTANCE: dict = {"at": 0.0, "root": None}
INSTANCE_TTL = 60.0


def accounts_dir() -> Path:
    """The instance's grant cards. The instance root is asked once a minute, not once per card: each ask is a
    `walter instance path` process (~60 ms), and one key read looked at every card (18/11: 23 asks, 1.4 s per key)."""
    if os.environ.get("WALTER_GRANTS_DIR"):
        return Path(os.environ["WALTER_GRANTS_DIR"])
    now = time.time()
    if _INSTANCE["root"] is None or now - _INSTANCE["at"] > INSTANCE_TTL:
        root = settings._walter_instance("path")
        if root is None:
            raise GrantError("no active Walter instance")
        _INSTANCE.update(at=now, root=root)
    return _INSTANCE["root"] / "accounts"


def _validate(card: dict, ident: str) -> dict:
    if card.get("kind") not in KINDS:
        raise GrantError(f"grant {ident}: unknown kind {card.get('kind')!r}")
    if card.get("owner") not in OWNERS:
        raise GrantError(f"grant {ident}: owner must be walter or owner")
    if not isinstance(card.get("secret"), dict) or not isinstance(card["secret"].get("token"), str):
        raise GrantError(f"grant {ident}: [secret] token storage required")
    for v in card["secret"].values():
        if not isinstance(v, str) or v.split(":", 1)[0] not in ("vault", "file", "external"):
            raise GrantError(f"grant {ident}: storage must be vault:, file: or external:")
    allow = card.get("allow")
    if allow is not None and (not isinstance(allow, list) or not all(isinstance(a, str) and a for a in allow)):
        raise GrantError(f"grant {ident}: allow must be a list of component names")
    for name, part in (card.get("env") or {}).items():
        attr = part.split(":", 1)[1] if isinstance(part, str) and part.startswith("attribute:") else None
        if not isinstance(part, str) or (attr is None and part not in card["secret"]) or \
                (attr is not None and attr not in (card.get("attributes") or {})):
            raise GrantError(f"grant {ident}: env {name} points to an undeclared part {part!r}")
    return {"id": ident, "title": "", "provider": "", "scopes": [], "consumers": [], "renewer": "none",
            "notes": "", **card}


def cards() -> list[dict]:
    d = accounts_dir()
    return [card(p.stem) for p in sorted(d.glob("*.toml"))] if d.is_dir() else []


def card(ident: str) -> dict:
    p = accounts_dir() / f"{ident}.toml"
    if not p.is_file() or "/" in ident:
        raise GrantError(f"unknown grant {ident!r}")
    return _validate(tomllib.loads(p.read_text()), ident)


# ── storage ────────────────────────────────────────────────────────────────────────────────────────────────
def _split(storage: str) -> tuple[str, str, str | None]:
    scheme, rest = storage.split(":", 1)
    where, _, key = rest.partition("#")
    return scheme, where, key or None


def _file(where: str) -> Path:
    p = Path(where).expanduser()
    if not p.is_absolute():
        raise GrantError("grant file path must be absolute")
    return p


def _dig(doc, key: str | None):
    for part in (key.split(".") if key else []):
        doc = doc.get(part) if isinstance(doc, dict) else None
    return doc


def _read(storage: str, audit_as: str | None = None, consumer: str | None = None):
    scheme, where, key = _split(storage)
    if scheme == "vault":
        from .vault import VAULT, audit
        if not key:
            raise GrantError("vault storage needs #field")
        value = VAULT.value(where, key)
        if audit_as:
            audit("grant", VAULT.find(where), key, grant=audit_as, **({"consumer": consumer} if consumer else {}))
        return value
    if scheme == "file":
        p = _file(where)
        text = p.read_text()
        if key is None:
            return text.strip()
        value = _dig(json.loads(text), key)
        if value is None:
            raise GrantError(f"{p.name} has no {key}")
        return value
    raise GrantError("external grant: not readable from Walter (" + where + ")")


def _jwt_exp(token: str) -> float:
    part = token.split(".")[1]
    return float(json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("exp", 0))


# ── access (one renewer per grant) ─────────────────────────────────────────────────────────────────────────
def _oauth_access(c: dict, margin: float = REFRESH_MARGIN["oauth"]) -> str:
    """OAuth token file {refresh_token, access_token, expires_at}: walter-secrets is the only one refreshing it."""
    scheme, where, _ = _split(c["secret"]["token"])
    if scheme != "file":
        raise GrantError(f"grant {c['id']}: OAuth tokens are kept in a private file")
    path = _file(where)
    with _lock:
        descriptor = os.open(str(path) + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            os.fchmod(descriptor, 0o600)
            lock_file = os.fdopen(descriptor, "w")
        except BaseException:
            os.close(descriptor)
            raise
        with lock_file as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            tok = json.loads(path.read_text())
            current, expires_at = _oauth_state(tok)
            if current and expires_at - margin >= time.time():
                return current
            if c["renewer"] != "walter-secrets":
                raise GrantError(f"grant {c['id']}: access token expired and {c['renewer']} renews it")
            import httpx
            client = _read(c["secret"]["client"])
            client = json.loads(client) if isinstance(client, str) else client
            r = httpx.post(client.get("token_uri", "https://oauth2.googleapis.com/token"), timeout=60, data={
                "client_id": client["client_id"], "client_secret": client["client_secret"],
                "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
            if r.status_code >= 400:
                _note_refresh(path, r.status_code)
                raise GrantError(f"grant {c['id']}: refresh refused (HTTP {r.status_code})")
            _note_refresh(path, None)
            d = r.json()
            tok.update(access_token=d["access_token"], expires_at=time.time() + d["expires_in"])
            if "token" in tok or "expiry" in tok:   # google-auth's own fields (Workspace skill): same token, so it never refreshes itself
                from datetime import datetime, timezone
                tok.update(token=d["access_token"], expiry=datetime.fromtimestamp(tok["expires_at"], timezone.utc)
                           .strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
            settings.write_private(path, json.dumps(tok))
            return tok["access_token"]


def _refresh_codex(codex_home: Path) -> bool:
    """Ask the CLI to refresh its managed credentials without starting a model turn."""
    messages = (
        {"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "walter-secrets", "version": "1"}}},
        {"method": "initialized"},
        {"id": 2, "method": "account/read", "params": {"refreshToken": True}},
    )
    try:
        with subprocess.Popen(
            ["codex", "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=codex_home, env={**os.environ, "CODEX_HOME": str(codex_home)},
        ) as app:
            try:
                for message in messages:
                    app.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
                app.stdin.flush()
                deadline = time.monotonic() + 20
                pending = b""
                while (left := deadline - time.monotonic()) > 0:
                    if not select.select([app.stdout], [], [], left)[0]:
                        return False
                    chunk = os.read(app.stdout.fileno(), 65536)
                    if not chunk:
                        return False
                    *lines, pending = (pending + chunk).split(b"\n")
                    for line in lines:
                        reply = json.loads(line)
                        if reply.get("id") == 2:
                            account = (reply.get("result") or {}).get("account") or {}
                            return account.get("type") == "chatgpt"
                return False
            finally:
                app.stdin.close()
                try:
                    app.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    app.kill()
    except (OSError, ValueError):
        return False


def _codex_subscription_access(c: dict, storage: str) -> str:
    scheme, where, _ = _split(storage)
    if scheme != "file":
        raise GrantError("Codex credentials must be managed by the local CLI")
    path = _file(where)
    lock_path = path.with_name(path.name + ".walter-renewal")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        token = str(_read(storage) or "")
        now = time.time()
        if token and _jwt_exp(token) - now > REFRESH_MARGIN["subscription"]:
            return token
        state = os.fstat(lock.fileno())
        if not state.st_size or now - state.st_mtime >= CODEX_REFRESH_RETRY_S:
            lock.seek(0)
            lock.write(b"1")
            lock.flush()
            if _refresh_codex(path.parent):
                token = str(_read(storage) or "")
    if not token or _jwt_exp(token) <= time.time():
        raise GrantError(f"grant {c['id']}: no valid session (log in again with the vendor CLI)")
    return token


_antigravity: dict[str, tuple[str, float]] = {}       # grant id -> (access token, expiry epoch), this process only
_antigravity_secret: dict[tuple, str] = {}           # (cli path, size, mtime, client id) -> the CLI's client secret


def _antigravity_client_secret(cli: Path, client_id: str, refresh) -> tuple[str, dict | None]:
    """The Antigravity CLI's OAuth client secret (an installed-app client: public, compiled into the CLI binary,
    never stored by Walter). Read from the binary the grant names; the candidate Google accepts for this client id
    is kept in memory while the binary stays the same file (a CLI update re-reads it). Returns (secret, the
    refresh answer when finding it took one)."""
    import mmap
    import re
    st = cli.stat()
    key = (str(cli), st.st_size, st.st_mtime, client_id)
    if key in _antigravity_secret:
        return _antigravity_secret[key], None
    with open(cli, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        candidates = sorted({x.decode() for x in re.findall(rb"GOCSPX-[A-Za-z0-9_-]{28}", m)})
    for secret in candidates:
        status, answer = refresh(secret)
        if status == 200:
            _antigravity_secret[key] = secret
            return secret, answer
        if status not in (400, 401):            # network or server trouble: not a wrong secret
            raise GrantError(f"Antigravity refresh failed (HTTP {status})")
    raise GrantError("Antigravity CLI binary holds no client secret Google accepts for this session")


def _antigravity_subscription_access(c: dict, margin: float = 300) -> str:
    """Google AI Pro through the official Antigravity CLI's own login (2026-12-16, Monsieur's go).

    The CLI stays the single writer of its token file ({token: {access_token, refresh_token, expiry}}); Walter
    never rewrites it. When the CLI's access token is about to expire, Walter refreshes with the same refresh token
    and the CLI's public OAuth client, and keeps the new access token in this process only (Google does not
    rotate installed-app refresh tokens, so the CLI's own session is untouched). Card: provider
    "google-antigravity", renewer "vendor:antigravity", [secret] token = "file:<CLI token file>",
    `vendor_cli` = path of the agy binary, `oauth_client_id` = the CLI's client id (non-secret)."""
    import httpx
    scheme, where, _ = _split(c["secret"]["token"])
    if scheme != "file":
        raise GrantError(f"grant {c['id']}: the Antigravity session lives in the CLI's own file")
    with _lock:
        hit = _antigravity.get(c["id"])
        if hit and hit[1] - margin > time.time():
            return hit[0]
        tok = (json.loads(_file(where).read_text()) or {}).get("token") or {}
        current, expires_at = _oauth_state(tok)
        if current and expires_at - margin > time.time():
            return current
        if not tok.get("refresh_token") or not c.get("vendor_cli") or not c.get("oauth_client_id"):
            raise GrantError(f"grant {c['id']}: no valid session (log in again with the Antigravity CLI)")

        def refresh(secret: str):
            r = httpx.post("https://oauth2.googleapis.com/token", timeout=30, data={
                "client_id": c["oauth_client_id"], "client_secret": secret,
                "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
            return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else {})

        secret, fresh = _antigravity_client_secret(_file(c["vendor_cli"]), c["oauth_client_id"], refresh)
        status, fresh = (200, fresh) if fresh is not None else refresh(secret)
        if status != 200 or not fresh.get("access_token"):
            raise GrantError(f"grant {c['id']}: Antigravity refresh refused (HTTP {status})")
        _antigravity[c["id"]] = (fresh["access_token"], time.time() + float(fresh.get("expires_in") or 3599))
        return fresh["access_token"]


def _subscription_access(c: dict) -> str:
    """A vendor CLI session (e.g. Codex): the CLI stays the single writer; we make it refresh, then re-read."""
    if c.get("provider") == "anthropic-claude":
        return _claude_subscription_access(c)
    if c.get("provider") == "google-antigravity":
        return _antigravity_subscription_access(c)
    storage = c["secret"]["token"]
    tok = str(_read(storage) or "")
    if tok and _jwt_exp(tok) - time.time() > REFRESH_MARGIN["subscription"]:
        return tok
    if c["renewer"] == "vendor:codex":
        return _codex_subscription_access(c, storage)
    if not tok or _jwt_exp(tok) <= time.time():
        raise GrantError(f"grant {c['id']}: no valid session (log in again with the vendor CLI)")
    return tok


def _claude_subscription_access(c: dict, margin: float = 300) -> str:
    """Refresh an opaque Claude OAuth token once across all processes; only this grant is a writer.

    Token shape remains CLI-compatible, but the CLI receives only the current access token in memory.
    It never reads or rotates this private file. The OAuth client is public (PKCE), with no client secret.
    """
    import httpx
    scheme, where, _ = _split(c["secret"]["token"])
    if scheme != "file" or c.get("renewer") != "walter-secrets":
        raise GrantError("Claude subscription requires a private file and walter-secrets as renewer")
    path = _file(where)
    descriptor = os.open(str(path) + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        document = json.loads(path.read_text())
        token = document.get("claudeAiOauth") or {}
        if token.get("accessToken") and token.get("expiresAt", 0) / 1000 - time.time() > margin:
            return token["accessToken"]
        if not token.get("refreshToken"):
            raise GrantError("Claude subscription needs a new owner login")
        response = httpx.post("https://platform.claude.com/v1/oauth/token", timeout=30, json={
            "grant_type": "refresh_token", "refresh_token": token["refreshToken"],
            "client_id": "9d1c250a-e61b-44d9-88ed-5944d1962f5e",
            "scope": " ".join(token.get("scopes") or ["user:profile", "user:inference"])})
        if response.status_code != 200:
            _note_refresh(path, response.status_code)
            raise GrantError(f"Claude subscription refresh refused (HTTP {response.status_code})")
        _note_refresh(path, None)
        fresh = response.json()
        if not fresh.get("access_token") or float(fresh.get("expires_in", 0)) <= 0:
            raise GrantError("Claude subscription refresh response invalid")
        token.update(accessToken=fresh["access_token"], refreshToken=fresh.get("refresh_token") or token["refreshToken"],
                     expiresAt=int((time.time() + float(fresh["expires_in"])) * 1000))
        if fresh.get("scope"):
            token["scopes"] = fresh["scope"].split()
        document["claudeAiOauth"] = token
        fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
        try:
            with os.fdopen(fd, "w") as output:
                json.dump(document, output)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return token["accessToken"]


# ── proactive renewal ──────────────────────────────────────────────────────────────────────────────────────
RENEW_AHEAD_S = 600     # renew a token walter-secrets owns when it expires within this window
RETRY_REFUSED_S = 3600  # after a refused refresh (owner login needed), try again at most hourly


def renew_due(within: float = RENEW_AHEAD_S) -> dict[str, str]:
    """Refresh every OAuth/subscription grant whose renewer is walter-secrets and whose access token expires within
    `within` seconds, so it never lapses between two reads. Refresh used to happen only inside access(): a grant read
    rarely (google-workspace: contacts, sheets, the skill) stayed expired for hours and health reported it as not
    renewed (04/12). Called by walter-secrets-sync. Answers {grant id: outcome}, never a value."""
    out: dict[str, str] = {}
    for c in cards():
        if c.get("renewer") != "walter-secrets" or c.get("kind") not in ("oauth", "subscription"):
            continue
        state = _expiry(c)
        left = state.get("access_expires_in_s")
        if not isinstance(left, int) or left > within:
            continue
        if time.time() - (state.get("refresh_error") or {}).get("at", 0) < RETRY_REFUSED_S:
            out[c["id"]] = "refused earlier, owner login needed"
            continue
        try:
            if c["kind"] == "oauth":
                _oauth_access(c, margin=within)
            elif c.get("provider") == "anthropic-claude":
                _claude_subscription_access(c, margin=within)
            else:
                _subscription_access(c)
            out[c["id"]] = "renewed"
        except GrantError as exc:
            out[c["id"]] = f"error: {exc}"
        except Exception as exc:  # noqa: BLE001  (network, malformed file): report the type only
            out[c["id"]] = f"error: {type(exc).__name__}"
    return out


def _allowed(c: dict, consumer: str | None) -> None:
    allow = c.get("allow")
    if allow is None:
        return
    if not consumer or consumer not in allow:
        raise GrantError(f"grant {c['id']}: {consumer or 'an unnamed reader'} is not allowed")


# Static secrets (API keys, attributes) read from Bitwarden are kept in this process only, for CACHE_S: a Bitwarden
# read takes seconds. Nothing is ever written to disk.
CACHE_S = 900
_values: dict[tuple[str, str], tuple[float, str]] = {}


def _static(c: dict, part: str, storage: str, consumer: str | None) -> str:
    key = (c["id"], part)
    hit = _values.get(key)
    if hit and time.time() - hit[0] < CACHE_S:
        return hit[1]
    value = _read(storage, audit_as=c["id"], consumer=consumer)
    value = json.dumps(value) if isinstance(value, (dict, list)) else str(value)
    if c["kind"] not in ("oauth", "subscription"):
        _values[key] = (time.time(), value)
    return value


def access(ident: str, part: str = "token", consumer: str | None = None) -> str:
    """The usable secret of a grant (a fresh access token for OAuth and subscriptions). Never log it."""
    c = card(ident)
    _allowed(c, consumer)
    if part != "token":
        if part not in c["secret"]:
            raise GrantError(f"grant {ident}: no secret part {part!r}")
        return _static(c, part, c["secret"][part], consumer)
    if c["kind"] == "oauth":
        return _oauth_access(c)
    if c["kind"] == "subscription":
        return _subscription_access(c)
    return _static(c, "token", c["secret"]["token"], consumer)


def _part(c: dict, part: str, consumer: str | None) -> str:
    if part.startswith("attribute:"):
        return attribute(c["id"], part.split(":", 1)[1], consumer=consumer)
    return access(c["id"], part, consumer=consumer)


def env_value(name: str, consumer: str) -> str:
    """The secret a component knows as NAME (provider configs, third-party tools), from the first grant that
    declares NAME in [env] and allows `consumer`. Raises GrantError when none does — never falls back elsewhere."""
    declaring = [c for c in cards() if name in (c.get("env") or {})]
    if not declaring:
        raise GrantError(f"{name}: no grant declares it")
    usable = [c for c in declaring if consumer in (c.get("allow") or [])]
    if not usable:
        raise GrantError(f"{name}: {consumer} is not allowed by {', '.join(c['id'] for c in declaring)}")
    c = usable[0]
    return _part(c, c["env"][name], consumer)


def environment(idents: list[str], consumer: str) -> dict[str, str]:
    """Every [env] variable of these grants, for one targeted injection (a third-party CLI that only reads its
    environment). Only the named grants' variables, only for an allowed consumer."""
    out: dict[str, str] = {}
    for ident in idents:
        c = card(ident)
        _allowed(c, consumer)
        for name, part in (c.get("env") or {}).items():
            out[name] = _part(c, part, consumer)
    return out


def location(ident: str, part: str = "token") -> Path:
    """Where a file-kept grant lives — only for its own renewer or consent flow (e.g. writing a first OAuth token)."""
    scheme, where, _ = _split(card(ident)["secret"][part])
    if scheme != "file":
        raise GrantError(f"grant {ident}: {part} is not kept in a file")
    return _file(where)


def attribute(ident: str, storage_key: str, consumer: str | None = None) -> str:
    """A non-secret attribute stored next to a grant (e.g. a subscription's account id): declared in [attributes]."""
    c = card(ident)
    _allowed(c, consumer)
    storage = (c.get("attributes") or {}).get(storage_key)
    if not isinstance(storage, str):
        raise GrantError(f"grant {ident}: no attribute {storage_key!r}")
    return _static(c, "attribute:" + storage_key, storage, consumer)


# ── health (metadata only) ─────────────────────────────────────────────────────────────────────────────────
def _storage_health(storage: str) -> dict:
    scheme, where, key = _split(storage)
    if scheme == "external":
        return {"storage": "external", "where": where, "ok": True}
    if scheme == "file":
        p = _file(where)
        if not p.exists():
            return {"storage": "file", "ok": False, "problem": "missing"}
        mode = stat.S_IMODE(p.stat().st_mode)
        out = {"storage": "file", "ok": not mode & 0o077, "mode": oct(mode)}
        if mode & 0o077:
            out["problem"] = "readable by others"
        return out
    from .vault import VAULT
    try:
        item = VAULT.find(where)
    except Exception as exc:  # noqa: BLE001 — health reports, never raises
        return {"storage": "vault", "ok": False, "problem": type(exc).__name__}
    fields = VAULT.describe(item)["fields"]
    ok = key in fields or f"field:{key}" in fields
    return {"storage": "vault", "ok": ok, **({} if ok else {"problem": f"no field {key}"})}


def _refresh_error(path: Path) -> dict:
    try:
        return {"refresh_error": json.loads(_refresh_error_file(path).read_text())}
    except (OSError, ValueError):
        return {}


def _expiry(c: dict) -> dict:
    try:
        if c["kind"] == "oauth":
            path = _file(_split(c["secret"]["token"])[1])
            tok = json.loads(path.read_text())
            return {"refreshable": bool(tok.get("refresh_token")),
                    "access_expires_in_s": int(_oauth_state(tok)[1] - time.time()), **_refresh_error(path)}
        if c["kind"] == "subscription":
            if c.get("provider") == "anthropic-claude":
                path = _file(_split(c["secret"]["token"])[1])
                tok = json.loads(path.read_text()).get("claudeAiOauth") or {}
                return {"access_expires_in_s": int(tok.get("expiresAt", 0) / 1000 - time.time()),
                        "refreshable": bool(tok.get("refreshToken")), **_refresh_error(path)}
            tok = str(_read(c["secret"]["token"]) or "")
            return {"access_expires_in_s": int(_jwt_exp(tok) - time.time()) if tok else None}
    except Exception as exc:  # noqa: BLE001
        return {"expiry_problem": type(exc).__name__}
    return {}


def check(ident: str | None = None) -> dict:
    rows = []
    for c in ([card(ident)] if ident else cards()):
        storages = {k: _storage_health(v) for k, v in c["secret"].items()}
        storages.update({"attribute:" + k: _storage_health(v) for k, v in (c.get("attributes") or {}).items()})
        row = {k: c[k] for k in ("id", "title", "owner", "kind", "provider", "renewer", "consumers")}
        if c.get("allow") is not None:
            row["allow"] = c["allow"]
        if c.get("env"):
            row["env"] = sorted(c["env"])
        row["storage"] = storages
        row.update(_expiry(c))
        problems = [f"{k}: {s['problem']}" for k, s in storages.items() if not s["ok"]]
        if c["kind"] == "oauth" and row.get("refreshable") is False:
            problems.append("no refresh token")
        if c["kind"] == "subscription" and isinstance(row.get("access_expires_in_s"), int) and row["access_expires_in_s"] < 0 \
                and c["renewer"] == "none":
            problems.append("session expired")
        if c["renewer"] == "walter-secrets":
            # A token we renew ourselves must never stay expired: either the last refresh was refused (recorded by
            # the refresher), or nothing renewed it for an hour. Both need attention (Claude n°1, 23→25/11: shown OK).
            if row.get("refresh_error"):
                e = row["refresh_error"]
                problems.append(f"refresh refused (HTTP {e.get('http_status')}) at "
                                f"{time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(e.get('at', 0)))}: new owner login needed")
            elif isinstance(row.get("access_expires_in_s"), int) and row["access_expires_in_s"] < -STALE_AFTER_S:
                problems.append(f"access expired for {-row['access_expires_in_s'] // 3600} h and not renewed")
        row["ok"], row["problems"] = not problems, problems
        rows.append(row)
    return {"ok": all(r["ok"] for r in rows), "grants": rows}
