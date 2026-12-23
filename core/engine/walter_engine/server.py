"""Walter Engine — its two HTTP faces (2026-11-17).

  Engine API (loopback, agent token): POST /v1, GET /v1/health, GET /v1/events (SSE) — engine-api.v1, unchanged.
  Web interface (tailnet + portal through walter-web-gate): the native UI (ui/), the same API as the owner behind a
  browser sign-in, the instance's panels (devboard) relayed read-only (+ declared actions), deliverables.

Web sign-in, as before the switch (the gate and the browsers keep working): a launch token per process, written to a
root-only file (`login_url_file`), never logged; `GET /?token=<it>` mints a signed cookie bound to the request's
authority (HMAC-SHA256 with a persistent 32-byte secret, 0600), valid `web_cookie_days`; every other request without
a valid cookie gets 401. A Host fence (loopback or `trusted_hosts`) and a same-origin check on Origin stop DNS
rebinding and cross-site requests.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import json
import logging
import mimetypes
import os
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket

from . import config
from .api import ApiError, EngineApi, ensure_token, same
from . import devtools

log = logging.getLogger("walter_engine.server")
UI = Path(__file__).parent / "ui"
# the GPT web live frame (2026-11-30): the frozen reply's resets (Browse SNAPSHOT_CSS), and the fade of what arrives
# (ChatGPT animates its words in script, which never runs here: new blocks and words fade in by these rules)
LIVE_SHELL = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<base target="_blank"><meta name="referrer" content="no-referrer"><style>
html,body{background:transparent!important;margin:0!important;padding:0!important;height:auto!important;
  min-height:0!important;overflow:hidden!important;color-scheme:dark}
body{padding-bottom:8px!important}
:root,[data-theme="dark"]{--color-surface-elevated:#282828!important;--app-color-background-elevated-primary:#282828!important;
  --color-border:rgba(255,255,255,.16)!important}
.wc-anc{display:block!important;position:static!important;height:auto!important;min-height:0!important;
  max-height:none!important;overflow:visible!important;margin:0!important;padding:0!important;width:auto!important;
  max-width:none!important;transform:none!important;contain:none!important;content-visibility:visible!important;
  background:transparent!important;border:0!important;box-shadow:none!important;opacity:1!important;
  clip-path:none!important;-webkit-clip-path:none!important;mask:none!important;-webkit-mask:none!important;
  border-radius:0!important;zoom:1!important}
.wc-anc::before,.wc-anc::after{content:none!important;display:none!important}
[data-wc-work]{margin:0 0 16px!important;padding:0!important}
[data-wc-work="done"]{margin-bottom:12px!important}
[data-wc-work] [data-turn-disclosure-button]{display:inline-flex!important;align-items:center!important;gap:8px!important;
  margin:0!important;padding:2px 0!important;border:0!important;background:none!important;cursor:default!important;
  font:500 13.5px/1.4 ui-sans-serif,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif!important;
  color:#8f8f8f!important;letter-spacing:-.005em}
[data-wc-work] [data-turn-disclosure-button]::before,[data-wc-work] [role="status"]::before{content:"";width:7px;height:7px;
  border-radius:50%;flex:none;background:#6b6b6b}
[data-wc-work="live"] [data-turn-disclosure-button]::before,[data-wc-work="live"] [role="status"]::before{background:#d4d4d4;
  animation:wl-dot 1.3s ease-in-out infinite}
[data-wc-work] [data-turn-disclosure-button] svg{display:none!important}
[data-wc-work] [class*="-ms-"],[data-wc-work] [class*="-mx-"]{margin-left:0!important;margin-inline-start:0!important;
  margin-right:0!important;margin-inline-end:0!important}
[data-wc-work] [data-spacing="item"]{margin:8px 0 0 3px!important;padding:2px 0 4px 15px!important;
  border-left:1.5px solid rgba(255,255,255,.11)!important;gap:10px!important}
[data-wc-work] .h-4{height:0!important;display:none!important}
[data-wc-work] [data-markdown-text-style]{color:#9e9e9e!important;font-size:13.5px!important;line-height:1.55!important}
[data-wc-work] [data-markdown-text-style] p{margin:0!important;color:#9e9e9e!important}
[data-wc-work] [class~="group/activity-header"]{display:inline-flex!important;align-items:center!important;gap:8px!important;
  padding:5px 12px 5px 8px!important;border-radius:999px!important;background:rgba(255,255,255,.045)!important;
  border:1px solid rgba(255,255,255,.09)!important;color:#b0b0b0!important;font-size:12.5px!important;line-height:1.35!important}
[data-wc-work] [class~="group/activity-header"]>span{gap:8px!important}
[data-wc-work] [class~="group/activity-header"] img{width:15px!important;height:15px!important;border-radius:4px!important;
  object-fit:contain!important;background:rgba(255,255,255,.08);padding:1px}
[data-wc-work] [class~="group/activity-header"] img:not([data-loaded]){opacity:.25}
[data-wc-work] [role="status"]{display:inline-flex!important;align-items:center!important;gap:8px!important;
  margin:0!important;padding:2px 0!important;font:500 13.5px/1.4 ui-sans-serif,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif!important;
  color:#9b9b9b!important}
@keyframes wl-dot{0%,100%{opacity:.4;transform:scale(.92)}50%{opacity:1;transform:scale(1.08)}}
@keyframes wl-word{from{opacity:0}to{opacity:1}}
@keyframes wl-block{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}
:where([data-wl-in]){animation:wl-block .34s cubic-bezier(.22,1,.36,1) both}
.wl-new{animation:wl-word .28s cubic-bezier(.22,1,.36,1) var(--wl-d,0ms) both}
@media (prefers-reduced-motion:reduce){:where([data-wl-in]),.wl-new,[data-wc-work="live"] [data-turn-disclosure-button]::before,[data-wc-work="live"] [role="status"]::before{animation:none}}
[data-wc-livemap]{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;
  gap:14px;padding:24px;box-sizing:border-box;color:#afafaf;font:14px/1.4 system-ui,-apple-system,sans-serif;
  background:radial-gradient(120% 90% at 50% 40%,rgba(255,255,255,.06),rgba(255,255,255,.015))}
[data-wc-livemap]>svg{width:30px;height:30px;color:#cfcfcf;animation:wl-pulse 2.4s ease-in-out infinite}
[data-wc-livemap]::after{content:"Carte \\2014  interactive dès la fin de la réponse";order:1;font-size:12.5px;color:#8f8f8f}
[data-wc-places]{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;max-width:560px}
[data-wc-place]{padding:6px 12px;border-radius:999px;background:rgba(255,255,255,.07);color:#e3e3e3;font-size:13.5px;
  white-space:nowrap;animation:wl-in .5s cubic-bezier(.2,.6,.3,1) both}
@keyframes wl-pulse{0%,100%{opacity:.55;transform:translateY(0)}50%{opacity:1;transform:translateY(-2px)}}
@media (prefers-reduced-motion:reduce){[data-wc-livemap]>svg,[data-wc-place]{animation:none}}
</style></head><body></body></html>"""
_MAPS: dict = {}


def maps_key() -> str:
    """The Portal's Google Maps browser key (owner 2026-11-30: GPT web maps on Google Maps; grant `google-maps`, reader
    engine, restricted by Google to the Maps JavaScript API and the Portal's sites). Read through Walter Secrets, kept an
    hour (a failed read is retried after 5 min); '' when not granted: the Portal then draws its OpenStreetMap map."""
    hit = _MAPS.get("k")
    if hit and time.time() - hit[0] < (3600 if hit[1] else 300):
        return hit[1]
    value = ""
    try:
        import subprocess
        import sys
        root = subprocess.run(["walter", "path", "secrets"], capture_output=True, text=True, timeout=30).stdout.strip()
        if root and root not in sys.path:
            sys.path.insert(0, root)
        from walter_secrets import grants   # audits grant, field and reader, never the value
        value = grants.env_value("GOOGLE_MAPS_BROWSER_KEY", "engine") or ""
    except Exception:  # noqa: BLE001
        value = ""
    _MAPS["k"] = (time.time(), value)
    return value
MAX_BODY = 1 << 20
COOKIE_PREFIXES = ("walter-auth-", "dsh-auth-")     # dsh-auth-: cookies minted before the switch (same secret)
WEB_OPS = {"health", "session.open", "session.list", "turn.submit", "turn.queue", "turn.steer", "turn.result",
           "turn.cancel", "approval.list", "approval.answer", "session.history", "session.rename",
           "gpt.entity", "session.pin", "session.delete", "session.fork", "session.context", "session.tasks",
           "turn.regenerate", "dot.session", "dot.status", "dot.seen", "dot.older", "dot.choices"}
WEB_ONLY_OPS = {"session.pin", "session.delete", "session.fork"}   # Portal menu (2026-12-01): only the Portal's own conversations
OWNER = {"kind": "owner", "id": "owner"}


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]*", s or "") or len(s) % 4 == 1:
        return None
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except ValueError:
        return None


async def _json(request: Request) -> dict:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise ApiError(413, "too_large")
    try:
        return json.loads(body or b"{}")
    except ValueError:
        raise ApiError(400, "invalid_json") from None


def _sse(it, stop: asyncio.Event):
    async def gen():
        yield b": walter engine events\n\n"
        nxt = None
        try:
            while True:
                nxt = asyncio.ensure_future(it.__anext__())
                done, _ = await asyncio.wait({nxt}, timeout=15)
                if not done:
                    yield b": ping\n\n"
                    while not nxt.done():
                        done, _ = await asyncio.wait({nxt}, timeout=15)
                        if not done:
                            yield b": ping\n\n"
                try:
                    e = nxt.result()
                except StopAsyncIteration:
                    return
                yield f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n".encode()
        finally:
            stop.set()
            if nxt is not None and not nxt.done():
                nxt.cancel()
            with contextlib.suppress(Exception):
                await it.aclose()
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "Connection": "keep-alive", "X-Accel-Buffering": "no"})


# ── Engine API ──
def api_app(api: EngineApi, token: str) -> Starlette:
    def err(e: Exception) -> JSONResponse:
        if isinstance(e, ApiError):
            return JSONResponse({"error": e.code, "detail": str(e.detail)[:300]}, e.status, headers={"Cache-Control": "no-store"})
        log.exception("api: %s", e)
        return JSONResponse({"error": "internal", "detail": str(e)[:300]}, 500)

    def authorised(request: Request) -> bool:
        auth = request.headers.get("authorization") or ""
        return auth.startswith("Bearer ") and same(auth[7:].strip(), token)

    async def health(request: Request):
        if not authorised(request):
            return err(ApiError(401, "unauthorised"))
        return JSONResponse(api.health(), headers={"Cache-Control": "no-store"})

    async def op(request: Request):
        try:
            if not authorised(request):
                raise ApiError(401, "unauthorised")
            body = await _json(request)
            if body.get("op") == "session.rename":
                raise ApiError(400, "unknown_op")          # web-only addition (session.history: read-only, also the
                                                           # voice door's opening context, 29/11)
            return JSONResponse(await api.op(body), headers={"Cache-Control": "no-store"})
        except Exception as e:  # noqa: BLE001
            return err(e)

    async def events(request: Request):
        try:
            if not authorised(request):
                raise ApiError(401, "unauthorised")
            sid = request.query_params.get("session_id")
            api.row(sid)
            since = request.query_params.get("since_seq")
            stop = asyncio.Event()
            progress = request.query_params.get("progress") in ("1", "true")
            return _sse(api.events(sid, None if since is None else int(since), stop, progress=progress), stop)
        except Exception as e:  # noqa: BLE001
            return err(e)

    async def not_found(request: Request):
        return err(ApiError(404, "not_found"))

    return Starlette(routes=[Route("/v1/health", health, methods=["GET"]), Route("/v1", op, methods=["POST"]),
                             Route("/v1/events", events, methods=["GET"]),
                             Route("/{path:path}", not_found, methods=["GET", "POST", "PUT", "DELETE", "HEAD"])])


# ── web ──
class WebAuth:
    def __init__(self, settings: config.Settings):
        self.s = settings
        d = settings.state / "web"
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        f = d / "cookie.secret"
        try:
            secret = _unb64(f.read_text().strip())
        except FileNotFoundError:
            secret = None
        if not secret or len(secret) != 32:
            secret = secrets.token_bytes(32)
            fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(_b64(secret) + "\n")
        self.secret = secret
        self.launch = _b64(secrets.token_bytes(32))
        self.max_age_ms = int(settings.web_cookie_days) * 86_400_000
        trusted = []
        for h in settings.trusted_hosts or []:
            u = urlsplit(f"http://{h}")
            trusted.append((u.hostname.lower(), u.port))
        self.trusted = trusted

    def write_login_url(self) -> None:
        f = self.s.login_url_file
        f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = f.with_name(f.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(f"http://127.0.0.1:{self.s.web_port}/?token={self.launch}\n")
        os.replace(tmp, f)
        log.info("web sign-in link written to %s", f)

    @staticmethod
    def authority(request: Request) -> str | None:
        host = request.headers.get("host")
        if not host:
            return None
        try:
            u = urlsplit(f"http://{host}")
            if not u.hostname:
                return None
            port = u.port
            h = u.hostname.lower()
            h = f"[{h}]" if ":" in h else h
            return f"{h}:{port}" if port and port != 80 else h
        except ValueError:
            return None

    def fenced(self, request: Request) -> bool:
        """Host is ours (loopback or trusted) and any Origin is same-origin."""
        auth = self.authority(request)
        if not auth:
            return False
        u = urlsplit(f"http://{auth}")
        h, p = (u.hostname or "").lower(), u.port
        loop = h in ("localhost", "127.0.0.1", "::1") or h.startswith("127.")
        if not loop and not any(h == th and (tp is None or tp == p) for th, tp in self.trusted):
            return False
        origin = request.headers.get("origin")
        if origin is None:
            return True
        try:
            return urlsplit(origin).netloc.lower() == auth
        except ValueError:
            return False

    def _sig(self, body: str) -> bytes:
        return hmac.new(self.secret, body.encode(), hashlib.sha256).digest()

    def cookie_name(self, authority: str, prefix: str = COOKIE_PREFIXES[0]) -> str:
        return prefix + _b64(hashlib.sha256(authority.encode()).digest())

    def mint(self, authority: str) -> str:
        now = int(time.time() * 1000)
        exp = now + self.max_age_ms
        body = _b64(json.dumps({"version": 1, "authority": authority, "issuedAt": now, "expiresAt": exp},
                               separators=(",", ":")).encode())
        value = f"v1.{body}.{_b64(self._sig(body))}"
        return (f"{self.cookie_name(authority)}={value}; Max-Age={self.max_age_ms // 1000}; Path=/; "
                f"Expires={time.strftime('%a, %d %b %Y %H:%M:%S GMT', time.gmtime(exp / 1000))}; HttpOnly; SameSite=Strict")

    def authenticated(self, request: Request) -> bool:
        auth = self.authority(request)
        raw = request.headers.get("cookie")
        if not auth or not raw:
            return False
        for prefix in COOKIE_PREFIXES:
            name = self.cookie_name(auth, prefix)
            for seg in raw.split(";"):
                k, _, v = seg.partition("=")
                if k.strip() != name:
                    continue
                parts = v.strip().split(".")
                if len(parts) != 3 or parts[0] != "v1":
                    continue
                sig = _unb64(parts[2])
                if sig is None or not hmac.compare_digest(sig, self._sig(parts[1])):
                    continue
                try:
                    p = json.loads(_unb64(parts[1]) or b"")
                except ValueError:
                    continue
                now = int(time.time() * 1000)
                if (isinstance(p, dict) and p.get("version") == 1 and p.get("authority") == auth
                        and isinstance(p.get("issuedAt"), int) and isinstance(p.get("expiresAt"), int)
                        and p["issuedAt"] <= now < p["expiresAt"] and p["expiresAt"] - p["issuedAt"] <= self.max_age_ms):
                    return True
        return False


def _unauth(request: Request) -> Response:
    return PlainTextResponse("" if request.method == "HEAD" else "walter web: authentication required; reopen the sign-in link.\n",
                             401, headers={"Cache-Control": "no-store"})


# Portal dictation (owner 2026-12-12, « comme sur Claude »): the browser records, the engine transcribes through
# walter-llm (Router poste `stt`, the engine's own token), the text goes back into the composer, never sent by itself.
STT_PROMPT = ("Transcris exactement cette dictée, dans sa langue, avec la ponctuation, sans rien ajouter ni résumer. "
              "S'il n'y a aucune parole, réponds seulement [silence].")
STT_FORMATS = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac",
               "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav", "audio/flac": "flac"}
STT_MAX_BYTES = 25 * 1024 * 1024
# live dictation (owner 2026-12-12: « le streaming du STT » in the composer): browser PCM16 16 kHz ⇄ engine ⇄ walter-llm
# /v1/realtime?task=stt_live (the Router's live transcription poste); only transcription events come back to the page.
STT_LIVE_EVENTS = {"session.ready", "transcript.in", "speech.started", "speech.stopped", "generation.done", "turn.done",
                   "reconnecting", "resumed", "error"}
STT_LIVE_KEEP = {"type", "text", "interim", "code", "fatal", "model_id", "in_rate"}
STT_LANGUAGES = ["fr-FR"]          # a hint, not a lock: the model follows code-switching (English words stay English)


async def stt_live_relay(ws: WebSocket, settings: config.Settings) -> None:
    """One dictation: the page's audio up, interim/final text down, until the page or walter-llm ends it."""
    from websockets.asyncio.client import connect
    token = config.env_value(settings.llm_env_file, "WALTER_LLM_TOKEN")
    if not token:
        await ws.send_text(json.dumps({"type": "error", "code": "no_engine_token", "fatal": True}))
        return
    url = re.sub(r"^http", "ws", config.LLM_URL) + "/v1/realtime?task=stt_live"
    try:
        async with connect(url, additional_headers={"Authorization": f"Bearer {token}"}, open_timeout=10,
                           max_size=None, ping_interval=20) as up:
            await up.send(json.dumps({"type": "session.start", "languages": STT_LANGUAGES}))

            async def page_to_llm():
                while True:
                    m = await ws.receive()
                    if m["type"] == "websocket.disconnect":
                        return
                    if m.get("bytes"):
                        await up.send(m["bytes"])
                    elif m.get("text"):
                        kind = (json.loads(m["text"]) or {}).get("type")
                        if kind in ("audio.end", "session.end"):
                            await up.send(json.dumps({"type": kind}))
                        if kind == "session.end":
                            return

            async def llm_to_page():
                async for m in up:
                    if isinstance(m, str):
                        ev = json.loads(m)
                        if ev.get("type") in STT_LIVE_EVENTS:
                            await ws.send_text(json.dumps({k: v for k, v in ev.items() if k in STT_LIVE_KEEP},
                                                          ensure_ascii=False))

            tasks = [asyncio.create_task(page_to_llm()), asyncio.create_task(llm_to_page())]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except Exception as e:  # noqa: BLE001 — the page falls back to the whole recording (POST /stt)
        log.warning("stt live: %s", type(e).__name__)
        with contextlib.suppress(Exception):
            await ws.send_text(json.dumps({"type": "error", "code": "stt_live_unavailable", "fatal": True}))


def stt_format(content_type: str) -> str | None:
    return STT_FORMATS.get(content_type.split(";")[0].strip().lower())


async def transcribe(http: httpx.AsyncClient, settings: config.Settings, audio: bytes, fmt: str) -> str:
    token = config.env_value(settings.llm_env_file, "WALTER_LLM_TOKEN")
    if not token:
        raise ApiError(503, "no_engine_token")
    body = {"model": "stt", "max_tokens": 16000, "user": "walter-portal", "messages": [{"role": "user", "content": [
        {"type": "input_audio", "input_audio": {"data": base64.b64encode(audio).decode("ascii"), "format": fmt}},
        {"type": "text", "text": STT_PROMPT}]}]}
    try:
        r = await http.post(f"{config.LLM_URL}/v1/chat/completions", json=body, timeout=180,
                            headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as e:
        raise ApiError(502, "stt_unavailable", type(e).__name__) from None
    if r.status_code != 200:
        raise ApiError(502, "stt_failed", f"HTTP {r.status_code}")
    text = (((r.json().get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    return "" if text == "[silence]" else text


def web_app(api: EngineApi, engine, settings: config.Settings, auth: WebAuth) -> Starlette:
    panels = [p for p in settings.panels if isinstance(p, dict) and p.get("id") and p.get("path") and p.get("upstream")]
    proxy = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=3.0))

    def werr(e: Exception) -> JSONResponse:
        if isinstance(e, ApiError):
            return JSONResponse({"error": {"code": e.code, "message": str(e.detail)[:300]}}, e.status,
                                headers={"Cache-Control": "no-store"})
        log.exception("web: %s", e)
        return JSONResponse({"error": {"code": "internal", "message": "erreur interne"}}, 500)

    def gate(request: Request) -> Response | None:
        if not auth.fenced(request):
            return PlainTextResponse("forbidden", 403)
        if not auth.authenticated(request):
            return _unauth(request)
        return None

    async def index(request: Request):
        if not auth.fenced(request):
            return PlainTextResponse("forbidden", 403)
        tokens = request.query_params.getlist("token")
        if tokens:
            a = auth.authority(request)
            if request.method == "GET" and len(tokens) == 1 and a and same(tokens[0], auth.launch):
                return Response(status_code=303, headers={"Location": "./", "Cache-Control": "no-store",
                                                          "Referrer-Policy": "no-referrer", "Set-Cookie": auth.mint(a)})
            if request.method == "GET" and auth.authenticated(request):
                return Response(status_code=303, headers={"Location": "./", "Cache-Control": "no-store",
                                                          "Referrer-Policy": "no-referrer"})
            return _unauth(request)
        if not auth.authenticated(request):
            return _unauth(request)
        return FileResponse(UI / "index.html", headers={"Cache-Control": "no-store"})

    async def asset(request: Request):
        g = gate(request)
        if g:
            return g
        name = request.path_params["name"]
        p = (UI / name).resolve()
        if p.parent != UI.resolve() or not p.is_file():
            return PlainTextResponse("not found", 404)
        return FileResponse(p, headers={"Cache-Control": "no-cache"})

    async def ui_config(request: Request):
        g = gate(request)
        if g:
            return g
        return JSONResponse({"name": settings.web_name, "tagline": settings.web_tagline,
                             "panels": [{"id": p["id"], "label": p.get("label") or p["id"], "path": p["path"],
                                         **({"title": p["title"]} if p.get("title") else {})} for p in panels],
                             "links": [{k: v for k, v in link.items() if k in ("id", "label", "description", "url", "section",
                                                                                 "section_label")} for link in settings.links],
                             **({"maps": {"google": key}} if (key := await asyncio.to_thread(maps_key)) else {})},
                            headers={"Cache-Control": "no-store"})

    async def v1(request: Request):
        g = gate(request)
        if g:
            return werr(ApiError(g.status_code, "unauthorised" if g.status_code == 401 else "forbidden"))
        try:
            body = await _json(request)
            body["version"] = 1
            if body.get("op") not in WEB_OPS:
                raise ApiError(400, "unknown_op")
            if body["op"] == "session.open":
                body = {**body, "interface": "web", "principal": OWNER, "mode": "interactive"}
                body.pop("permissions", None)
            if body["op"] == "approval.answer":
                body["principal"] = OWNER
            if body["op"] in WEB_ONLY_OPS and not str(body.get("session_id") or "").startswith("web/"):
                raise ApiError(403, "web_sessions_only")
            return JSONResponse(await api.op(body, web=True), headers={"Cache-Control": "no-store"})
        except Exception as e:  # noqa: BLE001
            return werr(e)

    async def events(request: Request):
        g = gate(request)
        if g:
            return g
        try:
            sid = request.query_params.get("session_id")
            api.row(sid)
            since = request.query_params.get("since_seq")
            stop = asyncio.Event()
            return _sse(api.events(sid, None if since in (None, "") else int(since), stop, rich=True), stop)
        except Exception as e:  # noqa: BLE001
            return werr(e)

    async def files(request: Request):
        g = gate(request)
        if g:
            return g
        token = request.path_params["token"]
        row = engine.deliverables.get(token)
        if row is None and token.startswith("dot"):
            # a file of an old Dot message (Dot tab, 2026-12-16): fetched from his room the first time it is shown
            got = await engine.dot.resolve(token[3:])
            row = {"path": str(got)} if got is not None else None
        elif row and Path(row["path"]).name != request.path_params["name"]:
            row = None
        if not row or not Path(row["path"]).is_file():
            return PlainTextResponse("not found", 404)
        p = Path(row["path"])
        mime = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        safe_name = p.name.replace("\r", "").replace("\n", "").replace('"', "")
        headers = {
            "Cache-Control": "no-store",
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        }
        gpt_web = p.resolve().is_relative_to((engine.s.state / "gpt-web").resolve())
        if mime == "text/html" and gpt_web:
            # a ChatGPT reply frozen by Browse (2026-11-29): shown in the Portal, never run (no script, no form, no
            # request out of the engine), even when opened on its own
            headers["Content-Security-Policy"] = ("sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox; "
                                                  "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; "
                                                  "font-src data:; base-uri 'none'; form-action 'none'")
        elif mime == "image/svg+xml" and gpt_web:
            headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
        elif mime in ("text/html", "image/svg+xml", "application/xhtml+xml", "text/xml", "application/xml"):
            headers["Content-Security-Policy"] = "sandbox allow-forms allow-popups"
        return FileResponse(p, media_type=mime, headers=headers)

    # GPT web live view (owner 2026-11-30): an empty inert page the Portal fills while ChatGPT writes, and ChatGPT's
    # stylesheet (kept by the engine per content, immutable, gzip). Same sandbox as a frozen reply, plus 'self' styles.
    async def gpt_live(request: Request):
        g = gate(request)
        if g:
            return g
        return Response(LIVE_SHELL, media_type="text/html", headers={
            "Cache-Control": "no-cache", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": ("sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox; "
                                        "default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                        "font-src data:; base-uri 'none'; form-action 'none'")})

    async def gpt_css(request: Request):
        g = gate(request)
        if g:
            return g
        name = request.path_params["name"]
        path = engine.s.state / "gpt-web" / "css" / name
        if not re.fullmatch(r"[0-9a-f]{32}\.css", name) or not path.is_file():
            return PlainTextResponse("not found", 404)
        headers = {"Cache-Control": "private, max-age=31536000, immutable", "Vary": "Accept-Encoding"}
        gz = path.with_name(name + ".gz")
        if "gzip" in request.headers.get("accept-encoding", "") and gz.is_file():
            return FileResponse(gz, media_type="text/css", headers={**headers, "Content-Encoding": "gzip"})
        return FileResponse(path, media_type="text/css", headers=headers)

    async def stt(request: Request):
        g = gate(request)
        if g:
            return werr(ApiError(g.status_code, "unauthorised" if g.status_code == 401 else "forbidden"))
        try:
            fmt = stt_format(request.headers.get("content-type", ""))
            if not fmt:
                raise ApiError(415, "unsupported_audio")
            try:
                n = int(request.headers.get("content-length") or "")
            except ValueError:
                n = -1
            if not 0 < n <= STT_MAX_BYTES:
                raise ApiError(413, "audio_too_large_or_without_length")
            audio = await request.body()
            if len(audio) > STT_MAX_BYTES:
                raise ApiError(413, "audio_too_large_or_without_length")
            return JSONResponse({"text": await transcribe(proxy, settings, audio, fmt)}, headers={"Cache-Control": "no-store"})
        except Exception as e:  # noqa: BLE001
            return werr(e)

    async def stt_live(ws: WebSocket):
        if not auth.fenced(ws) or not auth.authenticated(ws):
            await ws.close(code=4401)
            return
        await ws.accept()
        await stt_live_relay(ws, settings)
        with contextlib.suppress(Exception):
            await ws.close()

    def panel_route(p: dict):
        base = p["upstream"].rstrip("/")
        actions = [a for a in p.get("actions") or [] if isinstance(a, str) and a.startswith("/") and ".." not in a]

        async def relay(request: Request):
            path = request.url.path
            if path == p["path"]:
                q = f"?{request.url.query}" if request.url.query else ""
                return Response(status_code=308, headers={"Location": f"{p['path']}/{q}"})
            g = gate(request)
            if g:
                return g
            rest = path[len(p["path"]):]
            action = request.method == "POST" and any(rest.startswith(a) for a in actions) and ".." not in rest
            if request.method not in ("GET", "HEAD") and not action:
                return PlainTextResponse("read only", 405, headers={"Allow": "GET, HEAD"})
            body = None
            if action:
                try:
                    n = int(request.headers.get("content-length") or "")
                except ValueError:
                    n = -1
                if not 0 <= n <= 65536:
                    return PlainTextResponse("action body too large or without length", 413)
                body = await request.body()
            drop = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "upgrade", "te", "trailer",
                    "cookie", "authorization", "host", "content-length"}
            headers = {k: v for k, v in request.headers.items() if k.lower() not in drop}
            headers["x-forwarded-prefix"] = p["path"]
            url = base + rest + (f"?{request.url.query}" if request.url.query else "")
            try:
                up = await proxy.request(request.method, url, headers=headers, content=body)
            except httpx.HTTPError:
                return PlainTextResponse("panel unavailable", 502)
            out = {k: v for k, v in up.headers.items() if k.lower() not in ("connection", "keep-alive", "transfer-encoding",
                                                                            "set-cookie", "content-length", "content-encoding")}
            return Response(up.content, up.status_code, headers=out)
        return relay

    routes = [Route("/", index, methods=["GET", "HEAD"]), Route("/ui/config", ui_config, methods=["GET"]),
              Route("/ui/{name}", asset, methods=["GET", "HEAD"]), Route("/favicon.svg", asset, methods=["GET"]),
              Route("/v1", v1, methods=["POST"]), Route("/v1/events", events, methods=["GET"]),
              Route("/stt", stt, methods=["POST"]), WebSocketRoute("/stt/live", stt_live),
              Route("/files/{token}/{name}", files, methods=["GET", "HEAD"]),
              Route("/gpt/live.html", gpt_live, methods=["GET", "HEAD"]),
              Route("/gpt/css/{name}", gpt_css, methods=["GET", "HEAD"])]
    for p in panels:
        h = panel_route(p)
        routes += [Route(p["path"], h, methods=["GET", "HEAD", "POST"]),
                   Route(p["path"] + "/{rest:path}", h, methods=["GET", "HEAD", "POST"])]

    async def fallback(request: Request):
        g = gate(request)
        return g or PlainTextResponse("not found", 404)
    routes += devtools.routes(auth)     # Portal tools pane: files, terminal, browser (owner 2026-12-01)
    routes.append(Route("/{path:path}", fallback, methods=["GET", "HEAD", "POST"]))
    app = Starlette(routes=routes)
    app.state.proxy = proxy
    return app


class Quiet(uvicorn.Server):
    """A server whose signals the engine handles (two servers, one process, one orderly stop)."""

    @contextlib.contextmanager
    def capture_signals(self):
        yield


def serve_config(app, host: str, port: int) -> uvicorn.Config:
    return uvicorn.Config(app, host=host, port=port, log_level="warning", lifespan="off", server_header=False,
                          date_header=False, proxy_headers=False, timeout_graceful_shutdown=3, access_log=False)


def build(engine, settings: config.Settings) -> tuple[EngineApi, list[Quiet], WebAuth]:
    api = EngineApi(engine, settings)
    token = ensure_token(settings.api_token_file)
    if settings.api_host not in ("127.0.0.1", "::1", "localhost"):
        raise RuntimeError("walter engine api: loopback only")
    auth = WebAuth(settings)
    servers = [Quiet(serve_config(api_app(api, token), settings.api_host, settings.api_port)),
               Quiet(serve_config(web_app(api, engine, settings, auth), settings.web_host, settings.web_port))]
    return api, servers, auth
