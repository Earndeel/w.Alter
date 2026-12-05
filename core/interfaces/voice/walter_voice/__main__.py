"""walter-voice — Walter's Telegram voice door.

  walter-voice serve                         the service (systemd unit walter-voice)
  walter-voice status [--json]               state, account, last call metrics (no content)
  walter-voice call --reason R [--trigger owner_request|scheduled|autonomous] [--key K] [--wait] [--json]
                                             ring the owner (call policy applies; --wait = until he picks up or not)
  walter-voice hangup                        end the current call
  walter-voice login                         open the one-time sign-in page; its link goes to the owner via the bot
  walter-voice logout                        end the account's session at Telegram and forget it
  walter-voice rename NAME                   the account's profile name (last name cleared)
  walter-voice hello                         the account writes to the owner first (its chat holds the call button)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import urllib.error
import urllib.request

from . import settings


def _ctl(cfg: dict, method: str, path: str, body: dict | None = None, timeout: float = 30) -> dict:
    host, port = cfg["voice"]["control"].rsplit(":", 1)
    req = urllib.request.Request(f"http://{host}:{port}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    if path != "/health":
        try:
            req.add_header("Authorization", "Bearer " + settings.read_token(cfg["voice"]["control_token"]))
        except (OSError, KeyError):
            return {"ok": False, "reason": "service_never_started"}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return {"ok": False, "reason": f"http_{e.code}"}
    except (urllib.error.URLError, OSError) as e:
        return {"ok": False, "reason": "service_unreachable", "detail": type(e).__name__}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="walter-voice", description="Walter's Telegram voice door")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve")
    st = sub.add_parser("status")
    st.add_argument("--json", action="store_true")
    c = sub.add_parser("call")
    c.add_argument("--reason", default="")
    c.add_argument("--trigger", default="owner_request", choices=["owner_request", "scheduled", "autonomous"])
    c.add_argument("--key", default="")
    c.add_argument("--wait", action="store_true")
    c.add_argument("--json", action="store_true")
    sub.add_parser("hangup")
    sub.add_parser("login")
    sub.add_parser("logout")
    sub.add_parser("hello")
    rn = sub.add_parser("rename")
    rn.add_argument("name")
    a = ap.parse_args(argv)
    cfg = settings.load()

    if a.cmd == "serve":
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
        for noisy in ("telethon", "pytgcalls", "aiohttp.access", "websockets"):
            logging.getLogger(noisy).setLevel(logging.WARNING)
        logging.getLogger("ntgcalls").setLevel(logging.ERROR)   # its WebRTC warnings: one line per relay ping
        from .service import main as serve
        asyncio.run(serve(cfg))
        return 0
    if a.cmd == "status":
        r = _ctl(cfg, "GET", "/status")
        if a.json or "status" not in r:
            print(json.dumps(r, ensure_ascii=False, indent=1))
        else:
            print(f"{r['status']} — appels {'activés' if r['enabled'] else 'désactivés'}"
                  f"{' — en appel (' + r['call'] + ')' if r.get('call') else ''}"
                  f"{' — ' + r['detail'] if r.get('detail') else ''}")
            lc = r.get("last_call")
            if lc:
                m = lc["metrics"]
                print(f"dernier appel {lc['id']} ({lc['direction']}, {lc['duration_s']} s, fin {lc['end_reason']}) : "
                      f"réponse p50 {m['first_audio_ms']['p50']} ms / p95 {m['first_audio_ms']['p95']} ms, "
                      f"interruption p50 {m['barge_in_ms']['p50']} ms")
        return 0 if r.get("ok") else 1
    if a.cmd == "call":
        r = _ctl(cfg, "POST", "/call", {"trigger": a.trigger, "reason": a.reason, "key": a.key, "wait": a.wait},
                 timeout=180 if a.wait else 30)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    if a.cmd == "rename":
        r = _ctl(cfg, "POST", "/rename", {"name": a.name})
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    path = {"hangup": "/hangup", "login": "/login", "logout": "/logout", "hello": "/hello"}[a.cmd]
    r = _ctl(cfg, "POST", path, {}, timeout=60)
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
