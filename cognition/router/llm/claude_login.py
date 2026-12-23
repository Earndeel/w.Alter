"""Official Claude sign-in (OAuth PKCE) for one of the instance's Claude subscription accounts. Prints no credential.

  prepare  <account>          the sign-in link to open in a private window (the account's own login, not the
                              one already signed in); the flow (verifier, state) waits in the account's folder
  exchange <account> [--replace]
                              reads « code#state » (what claude.ai shows after sign-in) on stdin and writes the
                              account's session.json (0600, Walter Secrets renews it from then on); an existing session
                              is kept aside as session.json.replaced-<time>, never deleted; checks the plan and that
                              the account differs from the instance's other Claude accounts

<account> = the folder under @instance/state/router (claude = account 1, claude-2 = account 2). Written 2026-11-07 for
the second account (a one-off script then), made durable on 2026-12-10 when account 2's refresh token was refused
(HTTP 400 « new owner login needed ») and the sign-in had to be done again. See docs/CLAUDE-SUBSCRIPTION.md.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

CLIENT = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"            # the official CLI's public client
REDIRECT = "https://platform.claude.com/oauth/code/callback"
AUTHORIZE = "https://claude.ai/oauth/authorize"
TOKEN = "https://platform.claude.com/v1/oauth/token"
PROFILE = "https://api.anthropic.com/api/oauth/profile"
SCOPES = "user:profile user:inference"
FLOW_MAX_S = 24 * 3600                     # the link waits for the owner; claude.ai bounds the code itself
PLANS = {"claude_pro": "pro", "claude_max": "max", "claude_team": "team"}


def _root() -> Path:
    out = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, timeout=30)
    if out.returncode or not out.stdout.strip():
        sys.exit("no Walter instance (walter instance path)")
    return Path(out.stdout.strip()) / "state" / "router"


def _dir(account: str) -> Path:
    if not re.fullmatch(r"claude(-\d+)?", account):
        sys.exit("account must be claude or claude-<n>")
    d = _root() / account
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    return d


def _write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(data))
    os.replace(tmp, path)


def prepare(account: str) -> int:
    d = _dir(account)
    verifier, state = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    _write(d / "pkce-flow.json", {"verifier": verifier, "state": state, "created": time.time()})
    print(AUTHORIZE + "?" + urlencode({"code": "true", "client_id": CLIENT, "response_type": "code",
                                       "redirect_uri": REDIRECT, "scope": SCOPES, "code_challenge": challenge,
                                       "code_challenge_method": "S256", "state": state}))
    return 0


def _profile(client, token: str) -> dict:
    r = client.get(PROFILE, headers={"authorization": "Bearer " + token, "anthropic-beta": "oauth-2025-04-20"})
    return r.json() if r.status_code == 200 else {}


def exchange(account: str, replace: bool = False) -> int:
    import httpx
    d = _dir(account)
    session, flow_file = d / "session.json", d / "pkce-flow.json"
    try:
        flow = json.loads(flow_file.read_text())
    except (OSError, ValueError):
        return print(json.dumps({"ok": False, "reason": "no_pending_sign_in (run prepare first)"})) or 2
    if time.time() - float(flow.get("created", 0)) > FLOW_MAX_S:
        return print(json.dumps({"ok": False, "reason": "sign_in_link_expired (run prepare again)"})) or 2
    if session.exists() and not replace:
        return print(json.dumps({"ok": False, "reason": "session_present (add --replace)"})) or 2
    code, sep, state = sys.stdin.read().strip().partition("#")
    if not sep or not secrets.compare_digest(state, flow["state"]):
        return print(json.dumps({"ok": False, "reason": "state_mismatch (paste the whole code#state)"})) or 2
    with httpx.Client(timeout=30, trust_env=False) as client:
        r = client.post(TOKEN, json={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                                     "client_id": CLIENT, "code_verifier": flow["verifier"], "state": state})
        if r.status_code != 200:
            return print(json.dumps({"ok": False, "stage": "exchange", "http_status": r.status_code})) or 1
        t = r.json()
        auth = {"accessToken": t["access_token"], "refreshToken": t.get("refresh_token"),
                "expiresAt": int((time.time() + t["expires_in"]) * 1000), "scopes": t.get("scope", "").split()}
        mine = _profile(client, auth["accessToken"])
        org = mine.get("organization") or {}
        auth["subscriptionType"] = PLANS.get(org.get("organization_type"))
        others = []
        for other in sorted(_root().glob("claude*/session.json")):
            if other.parent == d:
                continue
            try:
                tok = json.loads(other.read_text())["claudeAiOauth"]["accessToken"]
            except (OSError, ValueError, KeyError):
                continue
            p = _profile(client, tok)
            others.append({"account": other.parent.name, "read": bool(p),
                           "same": bool(p) and (p.get("account") or {}).get("uuid") == (mine.get("account") or {}).get("uuid")})
    if session.exists():
        os.replace(session, d / f"session.json.replaced-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}")
    _write(session, {"claudeAiOauth": auth})
    flow_file.unlink(missing_ok=True)
    (d / "session.json.refresh-error").unlink(missing_ok=True)
    print(json.dumps({"ok": True, "account": account, "organization_type": org.get("organization_type"),
                      "plan": auth["subscriptionType"], "scopes": auth["scopes"], "other_accounts": others}))
    return 0


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "prepare":
        return prepare(argv[1])
    if len(argv) >= 2 and argv[0] == "exchange":
        return exchange(argv[1], replace="--replace" in argv[2:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
