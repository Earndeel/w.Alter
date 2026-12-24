"""Minimal Google OAuth/REST helper for Walter Memory connectors (read-only scopes, no SDK).

Authorization: Walter's grant `google-memory` (walter-secrets, card in the instance's accounts/): it holds the OAuth
client and the refresh token (gmail.readonly + calendar.readonly) and is the only one renewing the access token.
First consent: `python3 connectors/google_api.py exchange '<callback url>'` writes the grant's token file.

Other mailboxes of the owner (2026-12-04): one grant per mailbox, `google-memory-<slug>`, chosen by the environment
variable WALTER_GOOGLE_GRANT (the template unit walter-memory-gmail@<slug> sets it). `google_api.py start <slug>
<address>` writes that grant's card (no secret) and prints the consent link (read-only Gmail, account pre-selected);
`google_api.py exchange '<callback url>' <slug>` stores the token. The connector keeps one checkpoint per address.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse

import httpx

GRANT = os.environ.get("WALTER_GOOGLE_GRANT") or "google-memory"


def _grants():
    from walter_secrets import grants   # walter-secrets public library, via the shared runtime
    return grants


def _client() -> dict:
    return json.loads(_grants().access(GRANT, "client"))


class Google:
    def __init__(self):
        self.http = httpx.Client(timeout=60)

    def _access(self) -> str:
        return _grants().access(GRANT)   # fresh access token; renewed by walter-secrets only

    def get(self, url: str, **params) -> dict:
        for attempt in range(5):
            r = self.http.get(url, params={k: v for k, v in params.items() if v is not None},
                              headers={"Authorization": f"Bearer {self._access()}"})
            if r.status_code in (429, 500, 502, 503) or (r.status_code == 403 and "rateLimit" in r.text):
                time.sleep(2 ** attempt); continue
            if r.status_code == 410 or (r.status_code == 404 and url.endswith("/history")):   # Gmail says 404, not 410
                raise SyncTokenExpired(r.text[:200])
            r.raise_for_status()
            return r.json()
        r.raise_for_status()
        return {}


class SyncTokenExpired(RuntimeError):
    pass


REDIRECT = "http://localhost:8080/oauth2callback"     # registered on Walter's OAuth client


def start(slug: str, address: str, calendar: bool = False) -> None:
    """Card for one more mailbox (metadata only, never a secret) + a PKCE consent link pre-selecting that account."""
    import base64
    import hashlib
    import secrets as pysecrets
    grants = _grants()
    ident = f"google-memory-{slug}"
    main = grants.card("google-memory")
    folder = grants.location("google-memory").parent
    cards = grants.accounts_dir()
    card_file = cards / f"{ident}.toml"
    scopes = ["gmail.readonly"] + (["calendar.readonly"] if calendar else [])
    if not card_file.exists():
        client = main["secret"]["client"]
        old = os.umask(0o027)
        card_file.write_text(
            f'title = "Lecture Gmail de la boîte {address} (Walter Memory)"\n'
            'owner = "owner"\nkind = "oauth"\nprovider = "google"\n'
            f'scopes = {json.dumps(scopes)}\n'
            'consumers = ["memory (connecteur gmail, unité walter-memory-gmail@' + slug + ')"]\n'
            'renewer = "walter-secrets"\n'
            f'notes = "Boîte supplémentaire de Monsieur. Consentement : connectors/google_api.py start/exchange {slug}."\n'
            f'[secret]\ntoken = "file:{folder / ("google-walter-memory-" + slug + ".json")}"\nclient = "{client}"\n')
        os.umask(old)
    token = folder / f"google-walter-memory-{slug}.json"
    verifier = base64.urlsafe_b64encode(pysecrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = pysecrets.token_urlsafe(24)
    old = os.umask(0o077)
    token.with_name(f".oauth_pending_{slug}.json").write_text(json.dumps(
        {"state": state, "verifier": verifier, "redirect_uri": REDIRECT, "address": address}))
    os.umask(old)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": _client()["client_id"], "redirect_uri": REDIRECT, "response_type": "code",
        "scope": " ".join("https://www.googleapis.com/auth/" + x for x in scopes), "access_type": "offline",
        "prompt": "consent", "login_hint": address, "state": state, "code_challenge": challenge,
        "code_challenge_method": "S256", "include_granted_scopes": "false"})
    print(json.dumps({"grant": ident, "card": str(card_file), "consent_url": url}))


def exchange(callback_url: str, slug: str | None = None) -> None:
    q = urllib.parse.parse_qs(urllib.parse.urlparse(callback_url).query)
    grant = f"google-memory-{slug}" if slug else GRANT
    token = _grants().location(grant)
    pending = token.with_name(f".oauth_pending_{slug}.json" if slug else ".oauth_pending_gmail.json")
    p = json.loads(pending.read_text())
    if q.get("state", [""])[0] != p["state"]:
        sys.exit("state mismatch")
    c = _client()
    r = httpx.post("https://oauth2.googleapis.com/token", data={
        "code": q["code"][0], "client_id": c["client_id"], "client_secret": c["client_secret"],
        "redirect_uri": p["redirect_uri"], "grant_type": "authorization_code", "code_verifier": p["verifier"]})
    r.raise_for_status()
    d = r.json()
    if not d.get("refresh_token"):
        sys.exit("no refresh token returned")
    old = os.umask(0o077)
    token.write_text(json.dumps({"refresh_token": d["refresh_token"], "access_token": d["access_token"],
                                 "expires_at": time.time() + d["expires_in"], "scope": d.get("scope")}))
    os.umask(old)
    pending.unlink()
    print("ok, scopes:", d.get("scope"))


if __name__ == "__main__":
    if len(sys.argv) in (3, 4) and sys.argv[1] == "exchange":
        exchange(sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else None)
    elif len(sys.argv) in (4, 5) and sys.argv[1] == "start":
        start(sys.argv[2], sys.argv[3], calendar="--calendar" in sys.argv)
    else:
        sys.exit("usage: google_api.py start <slug> <address> [--calendar] | exchange '<callback url>' [slug]")
