#!/usr/bin/env python3
"""browser_auth — open a Camoufox session logged in as Monsieur, without any agent touching his cookies.

The agent asks for a *site* (google, meta, linkedin…, see browser_sites.json); this module, server-side:
  0. keeps the session as it is when the engine still holds it and the site still accepts it: sites such as Google
     renew their cookies in the browser that uses them, so Brave's copy may be older than the session's own;
  1. otherwise takes a consistent copy of Monsieur's Brave cookie database on the Mac (SSH, sqlite backup API),
     keeping only the cookies of that site's domains;
  2. decrypts them with the Brave Safe Storage password held in the vault;
  3. injects them into an isolated Camoufox Max browser context (userId = session name);
  4. checks the login with a real navigation and returns only metadata: session name, cookie count per host,
     authenticated (true = proven, false = refused, null = not proven, with the reason), final URL. Cookie values never leave this process and are never logged.

The agent then drives the browser through the Camoufox HTTP API (127.0.0.1:9377) with that userId, or the same API
of the Chromium engine (CloakBrowser, 127.0.0.1:9378) with engine="chromium".

CLI (timers, manual checks):  browser_auth.py login google [--session flow]   |   browser_auth.py sites
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

CONFIG = Path(os.environ.get("WALTER_BROWSER_SITES", Path(__file__).with_name("browser_sites.json")))
CAMOUFOX = os.environ.get("WALTER_CAMOUFOX_URL", "http://127.0.0.1:9377")
# Browser engines, same HTTP API: camoufox (Firefox, default) and chromium (CloakBrowser, for sites that need Chromium).
ENGINES = {"camoufox": CAMOUFOX, "chromium": os.environ.get("WALTER_CHROMIUM_URL", "http://127.0.0.1:9378")}
AUDIT_LOG = Path(os.environ.get("WALTER_BROWSER_AUDIT", "/root/.hermes/logs/browser-session.log"))
ANALYTICS = ("_ga", "_gcl", "_gat", "_gid", "_dd", "_fbp", "_hj", "_uet", "_clck", "_clsk")
SESSION_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,40}$")
CHROME_EPOCH_OFFSET = 11644473600  # seconds between 1601-01-01 and 1970-01-01
SETTLE_TRIES = 12  # address readings, 1 s apart, before judging the page as it stands


class CheckUnreachable(RuntimeError):
    """The check page did not load: nothing is known about the login."""

# Runs on the Mac (stdlib only). Consistent copy via the sqlite backup API (Brave may be writing), filtered
# to the requested domains, temp copy deleted. Prints one JSON document on stdout.
REMOTE = r'''
import json, os, sqlite3, sys, tempfile
args = json.loads(sys.argv[1])
src = os.path.expanduser(args["db"])
fd, tmp = tempfile.mkstemp(suffix=".db"); os.close(fd)
try:
    s = sqlite3.connect("file:" + src + "?mode=ro", uri=True); d = sqlite3.connect(tmp)
    s.backup(d); s.close()
    ver = int((d.execute("select value from meta where key='version'").fetchone() or [0])[0])
    where = " or ".join(["host_key = ? or host_key like ?"] * len(args["domains"]))
    params = [p for dom in args["domains"] for p in (dom, "%." + dom)]
    rows = d.execute("select host_key, name, value, hex(encrypted_value), path, expires_utc, is_secure, "
                     "is_httponly, samesite from cookies where " + where, params).fetchall()
    d.close()
    print(json.dumps({"version": ver, "rows": rows}))
finally:
    os.unlink(tmp)
'''


def load_config() -> dict:
    return json.loads(CONFIG.read_text())


def _vault(entry: str) -> str:
    r = subprocess.run(["vault", "get", entry], capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"vault entry '{entry}' unavailable (check settings.brave_key_vault_entry)")
    return r.stdout.strip()


def _brave_key(entry: str) -> bytes:
    secret = _vault(entry)
    if re.fullmatch(r"[0-9a-fA-F]{32}", secret):  # already the derived AES-128 key
        return bytes.fromhex(secret)
    return hashlib.pbkdf2_hmac("sha1", secret.encode(), b"saltysalt", 1003, dklen=16)  # Keychain password


def _decrypt(enc_hex: str, host: str, key: bytes, db_version: int) -> str | None:
    blob = bytes.fromhex(enc_hex)
    if blob[:3] not in (b"v10", b"v11"):
        return None
    dec = Cipher(algorithms.AES(key), modes.CBC(b" " * 16)).decryptor()
    plain = dec.update(blob[3:]) + dec.finalize()
    pad = plain[-1] if plain else 0
    if not 1 <= pad <= 16:
        return None
    plain = plain[:-pad]
    # Chromium ≥ DB v24 prefixes the plaintext with SHA-256(host_key); verify it rather than guess.
    if db_version >= 24 and plain[:32] == hashlib.sha256(host.encode()).digest():
        plain = plain[32:]
    try:
        value = plain.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return value if value.isprintable() else None


def _fetch_rows(domains: list[str], settings: dict) -> dict:
    payload = json.dumps({"db": settings.get("brave_cookies_db",
                                             "~/Library/Application Support/BraveSoftware/Brave-Browser/Default/Cookies"),
                          "domains": domains})
    remote = "python3 -c " + shlex.quote(REMOTE) + " " + shlex.quote(payload)
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
    if settings.get("ssh_identity"):
        cmd += ["-o", "IdentitiesOnly=yes", "-i", os.path.expanduser(settings["ssh_identity"])]
    r = subprocess.run([*cmd, settings.get("ssh_host", "mac"), remote], capture_output=True, text=True, timeout=90)
    if r.returncode != 0:
        raise RuntimeError(f"Mac unreachable or Brave DB unreadable (ssh exit {r.returncode}): {r.stderr.strip()[-300:]}")
    return json.loads(r.stdout)


def _to_playwright(row: list, value: str) -> dict | None:
    host, name, _, _, path, expires_utc, secure, httponly, samesite = row
    same = {0: "None", 1: "Lax", 2: "Strict"}.get(samesite, "Lax")
    if same == "None" and not secure:
        same = "Lax"
    c = {"name": name, "value": value, "domain": host, "path": path or "/", "secure": bool(secure),
         "httpOnly": bool(httponly), "sameSite": same}
    if expires_utc:
        exp = expires_utc / 1_000_000 - CHROME_EPOCH_OFFSET
        if exp < time.time():
            return None
        c["expires"] = int(exp)
    if name.startswith("__Host-"):
        c["domain"] = host.lstrip(".")
    return c


def engine_url(engine: str = "camoufox") -> str:
    if engine not in ENGINES:
        raise ValueError(f"unknown engine '{engine}'; available: {', '.join(ENGINES)}")
    return ENGINES[engine]


def _camoufox(path: str, body: dict, timeout: float = 60, base: str = CAMOUFOX) -> dict:
    r = httpx.post(f"{base}{path}", json=body, timeout=timeout)
    if r.status_code >= 400:
        # an engine error on the cookie route could quote what it was sent: never repeat it
        detail = "" if path == "/session/cookies" else f": {r.text[:200]}"
        raise RuntimeError(f"browser {path} → HTTP {r.status_code}{detail}")
    return r.json()


def _inject(session: str, cookies: list[dict], base: str = CAMOUFOX) -> tuple[int, int]:
    try:
        _camoufox("/session/cookies", {"userId": session, "cookies": cookies}, base=base)
        return len(cookies), 0
    except RuntimeError:  # one malformed cookie rejects the whole batch: retry one by one
        ok = bad = 0
        for c in cookies:
            try:
                _camoufox("/session/cookies", {"userId": session, "cookies": [c]}, base=base)
                ok += 1
            except RuntimeError:
                bad += 1
        return ok, bad


def _is_live(session: str, base: str = CAMOUFOX) -> bool:
    """Whether the engine still holds this session (contexts live in its memory, closed after 30 idle minutes)."""
    r = httpx.get(f"{base}/sessions", timeout=15)
    r.raise_for_status()
    return any(s.get("userId") == session for s in r.json().get("sessions", []))


def _settled_page(session: str, tab: str, settle: float, base: str) -> tuple[str, str]:
    """(address, text) once the page stopped moving: the address is read in the page (`/tab/navigate` only echoes the
    requested one), after `settle` seconds, until two readings in a row agree."""
    body = {"userId": session, "tabId": tab}
    url = previous = ""
    time.sleep(settle)
    for _ in range(SETTLE_TRIES):
        try:
            url = str(_camoufox("/tab/evaluate", {**body, "expression": "location.href"}, base=base).get("result") or "")
        except RuntimeError:                     # the page is navigating right now: read again
            url = ""
        if url and url == previous:
            break
        previous = url
        time.sleep(1)
    return url, str(_camoufox("/tab/snapshot", body, base=base).get("snapshot") or "")


def _judge(check: dict, url: str, text: str) -> dict:
    """authenticated: True only on proof, False when the site shows its signed-out page, None when neither is shown."""
    at, wanted = urlsplit(url), urlsplit(check["url"])
    out = {"final_url": f"{at.scheme}://{at.netloc}{at.path}"}
    if any(p in out["final_url"] for p in check.get("signed_out_url", [])) or \
            any(m in text for m in check.get("signed_out_text", [])):
        return {**out, "authenticated": False, "reason": "the site shows its signed-out page"}
    if check.get("signed_in_text"):
        if any(m in text for m in check["signed_in_text"]):
            return {**out, "authenticated": True}
        return {**out, "authenticated": False, "reason": "the page lacks the text only a signed-in account sees"}
    if not (check.get("signed_out_url") or check.get("signed_out_text")):
        return {**out, "authenticated": None, "reason": "not proven: this site has no sign-in criterion configured"}
    if at.hostname == wanted.hostname and (at.path + "/").startswith(wanted.path.rstrip("/") + "/"):
        return {**out, "authenticated": True}    # a page reserved to signed-in accounts, reached and kept
    return {**out, "authenticated": None, "reason": "not proven: the site moved away from the check page"}


def _verify(session: str, site: dict, base: str = CAMOUFOX) -> dict:
    check = site.get("check") or {}
    if not check.get("url"):
        return {"authenticated": None, "reason": "no check configured for this site"}
    tab = _camoufox("/tab/new", {"userId": session, "listItemId": "auth-check"}, base=base)["tabId"]
    try:
        _camoufox("/tab/navigate", {"userId": session, "tabId": tab, "url": check["url"]}, timeout=90, base=base)
        return _judge(check, *_settled_page(session, tab, float(check.get("settle_s", 4)), base))
    except (RuntimeError, httpx.HTTPError) as e:
        raise CheckUnreachable(f"the check page {check['url']} did not load in the browser, so the login is unknown "
                               f"(network exit of this engine down or slow?): {str(e)[:160]}") from None
    finally:
        try:
            _camoufox("/tab/close", {"userId": session, "tabId": tab}, base=base)
        except (RuntimeError, httpx.HTTPError):
            pass


def _audit(entry: dict) -> None:
    try:
        AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
        with AUDIT_LOG.open("a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        os.chmod(AUDIT_LOG, 0o600)
    except OSError:
        pass


def _done(result: dict, started: float, drive_with: str, client: str) -> dict:
    result.update(seconds=round(time.time() - started, 1), drive_with=drive_with)
    keep = ("site", "session", "engine", "reused", "cookies_injected", "rejected", "missing_required", "authenticated",
            "final_url", "reason")
    _audit({"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "client": client,
            **{k: result[k] for k in keep if k in result}})
    return result


def explain(error: Exception) -> str:
    """The cause, for the agent: bounded, one line, no command line (a subprocess timeout quotes its own)."""
    if isinstance(error, subprocess.TimeoutExpired):
        return f"{Path(str(error.cmd[0])).name} did not answer in {error.timeout:.0f} s (is the Mac awake and online?)"
    if isinstance(error, httpx.HTTPError):
        return f"the browser engine did not answer ({type(error).__name__})"
    return " ".join(str(error).split())[:400] or type(error).__name__


def login(site_name: str, session: str = "", client: str = "cli", verify: bool = True,
          engine: str = "camoufox", force: bool = False) -> dict:
    """Browser session `session` of `engine` (camoufox | chromium) signed in on one configured site: kept as it is while
    the site accepts it (`reused`), else given Monsieur's Brave cookies. `force` copies them anyway. Metadata only."""
    base = engine_url(engine)
    cfg = load_config()
    site = cfg.get("sites", {}).get(site_name)
    if not site:
        raise ValueError(f"unknown site '{site_name}'; configured: {', '.join(sorted(cfg.get('sites', {})))}")
    session = session or f"{site_name}-me"
    if not SESSION_RE.match(session):
        raise ValueError("session must match [a-z0-9][a-z0-9_-]{1,40}")
    settings = cfg.get("settings", {})
    started = time.time()
    drive_with = f"{engine} HTTP API {base} (/tab/new, /tab/navigate, /tab/snapshot…) userId={session}"
    if not force and _is_live(session, base):
        state = _verify(session, site, base)     # check page unreachable: raises, the session is left untouched
        if state["authenticated"]:
            return _done({"site": site_name, "session": session, "engine": engine, "reused": True,
                          "cookies_injected": 0, **state}, started, drive_with, client)
    data = _fetch_rows(site["domains"], settings)
    key = _brave_key(settings["brave_key_vault_entry"])
    cookies, undecryptable, expired, hosts = [], 0, 0, {}
    for row in data["rows"]:
        if row[1].startswith(ANALYTICS):
            continue
        value = row[2] or _decrypt(row[3], row[0], key, data["version"])
        if value is None:
            undecryptable += 1
            continue
        c = _to_playwright(row, value)
        if c is None:
            expired += 1
            continue
        cookies.append(c)
        host = row[0].lstrip(".")
        hosts[host] = hosts.get(host, 0) + 1
    if not cookies:
        raise RuntimeError(f"no usable cookie for {site_name} in Brave (undecryptable={undecryptable}, "
                           f"expired={expired}); is Monsieur logged in on Brave?")
    missing = [n for n in site.get("required_cookies", []) if n not in {c["name"] for c in cookies}]
    injected, rejected = _inject(session, cookies, base)
    result = {"site": site_name, "session": session, "engine": engine, "reused": False,
              "cookies_injected": injected, "rejected": rejected,
              "undecryptable": undecryptable, "expired_skipped": expired, "missing_required": missing,
              "hosts": dict(sorted(hosts.items(), key=lambda x: -x[1])[:12])}
    if verify and injected == 0:
        # Nothing reached the browser (e.g. refused: the owner's network exit is down): never report a login.
        result.update({"authenticated": False, "reason": "the browser took no cookie (its network exit is down or refused)"})
    elif verify:
        result.update(_verify(session, site, base))
        if result["authenticated"] is False:
            result["action"] = (f"{site_name} refuses the copy of Brave's cookies: ask the owner to sign in again on "
                                f"{site_name} in Brave, then log this session in again. Do not retry before.")
    return _done(result, started, drive_with, client)


def sites() -> dict:
    return {name: {"domains": s["domains"], "check": (s.get("check") or {}).get("url")}
            for name, s in load_config().get("sites", {}).items()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    lg = sub.add_parser("login")
    lg.add_argument("site")
    lg.add_argument("--session", default="")
    lg.add_argument("--no-verify", action="store_true")
    lg.add_argument("--force", action="store_true", help="copy Brave's cookies even over a session still signed in")
    lg.add_argument("--engine", choices=sorted(ENGINES), default="camoufox")
    sub.add_parser("sites")
    a = ap.parse_args()
    try:
        out = sites() if a.cmd == "sites" else login(a.site, a.session, client="cli", verify=not a.no_verify,
                                                         engine=a.engine, force=a.force)
    except Exception as e:
        print(json.dumps({"ok": False, "error": explain(e)}, ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(out, ensure_ascii=False, indent=2))
