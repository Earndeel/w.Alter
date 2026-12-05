"""The walter-voice service: Walter's Telegram user account kept connected, calls answered and placed under the call
policy, one call at a time, and a loopback control API (CLI, scheduler, MCP tool `voice_call`).

    status: disabled (feature flag off: every call refused) | signed_out (no or revoked session: sign-in needed)
            | ready | error

Secrets come only through the grant card `telegram-walter-user` (reader `voice`), read with `walter-secret grant
access` — the api_hash and the session never touch a file, a log or a URL. Logs carry ids, states, reasons and
timings, never what is said, nor a stranger's Telegram id (a short hash)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import secrets as pysecrets
import subprocess
import time
from collections import deque
from pathlib import Path

from . import call as callmod
from . import context, login, policy
from .clients import Engine, Realtime
from .settings import read_token
from .transport import CallFailed, NotAuthorized, TelegramTransport

log = logging.getLogger("walter-voice")

SIGNED_OUT = "signed-out"            # value of the session item while the account is not signed in


def _hid(uid: int) -> str:
    return hashlib.sha256(f"walter-voice:{uid}".encode()).hexdigest()[:10]


def read_secret(grant: str, part: str, reader: str) -> str:
    r = subprocess.run(["walter-secret", "grant", "access", grant, part, "--as", reader], capture_output=True,
                       text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"grant {grant}/{part} unreadable (exit {r.returncode})")
    return r.stdout.strip()


def notify_owner(cmd: list[str], text: str) -> None:
    try:
        subprocess.run([*cmd, "--plain", text], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("owner not notified (%s)", type(e).__name__)


def tailnet_ip() -> str:
    r = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=10)
    ip = (r.stdout.split() or [""])[0]
    if not ip:
        raise RuntimeError("no tailnet address")
    return ip


class Service:
    def __init__(self, cfg: dict, *, transport_factory=None, realtime_factory=None, engine=None, notify=None,
                 secret=None, context_builder=None, login_factory=None):
        self.cfg = cfg
        v = cfg["voice"]
        self.enabled = bool(v.get("enabled"))
        self.state_dir = Path(v["state"])
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.secret = secret or (lambda part: read_secret(v["grant"], part, v.get("reader", "voice")))
        self.transport_factory = transport_factory or (lambda api_id, api_hash, session:
                                                       TelegramTransport(api_id, api_hash, session))
        self.realtime_factory = realtime_factory or self._realtime
        self.engine = engine or Engine(cfg["engine"]["url"], read_token(cfg["engine"]["token_file"]))
        self.notify = notify or (lambda text: notify_owner(list(cfg["login"].get("notify") or []), text))
        self.context_builder = context_builder or context.build
        self.login_factory = login_factory
        self.status = "starting"
        self.detail = ""
        self.transport = None
        self.account: dict = {}
        self.call: callmod.Call | None = None
        self.call_task: asyncio.Task | None = None
        self.login: login.LoginFlow | None = None
        self.login_runner = None
        self.events: deque = deque(maxlen=100)
        self.last_summary: dict | None = None
        self.history = self._load("outgoing.json", [])
        self.history_flags: dict = {}                 # once-per-process facts (owner saved in the account's contacts)
        self._results: dict[str, dict] = {}
        self._answered: dict[str, asyncio.Future] = {}
        self._signed_out_noted = False
        self._stopping = False

    # ── small state files (no content) ──
    def _load(self, name: str, default):
        try:
            return json.loads((self.state_dir / name).read_text())
        except (OSError, ValueError):
            return default

    def _save(self, name: str, value) -> None:
        p = self.state_dir / name
        fd = os.open(p.with_suffix(".tmp"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(value, fh)
        os.replace(p.with_suffix(".tmp"), p)

    def note(self, kind: str, **meta) -> None:
        ev = {"at": round(time.time(), 3), "kind": kind, **meta}
        self.events.append(ev)
        log.info("%s %s", kind, " ".join(f"{k}={v}" for k, v in meta.items()))

    def _realtime(self):
        return Realtime(self.cfg["llm"]["url"], read_token(self.cfg["llm"]["token_file"], "WALTER_LLM_TOKEN"))

    # ── account ──
    async def connect(self) -> None:
        """(Re)connect Walter's Telegram account from its grant; signed_out when there is no valid session."""
        if self.transport is not None:
            await self.transport.stop()
            self.transport = None
        try:
            session = self.secret("token")
        except Exception as e:  # noqa: BLE001
            self.status, self.detail = "error", f"secret: {type(e).__name__}"
            self.note("account_error", reason=self.detail)
            return
        if not session or session == SIGNED_OUT:
            self.status, self.detail = "signed_out", "no session yet"
            self.note("signed_out", reason="no_session")
            return
        try:
            api_hash = self.secret("api_hash")
            t = self.transport_factory(int(self.cfg["voice"]["api_id"]), api_hash, session)
            api_hash = session = None  # noqa: F841 — the transport keeps them, nothing else does
            t.on_incoming, t.on_audio, t.on_ended = self._incoming, self._audio, self._ended
            self.account = await t.start()
            self.transport = t
            self.status, self.detail = ("ready" if self.enabled else "disabled"), ""
            self._signed_out_noted = False
            self.note("connected", enabled=self.enabled)
            asyncio.ensure_future(self.keep_owner())
        except NotAuthorized:
            self.status, self.detail = "signed_out", "session revoked or expired"
            self.note("signed_out", reason="revoked")
            if not self._signed_out_noted:
                self._signed_out_noted = True
                self.notify("Walter (appels) : la session du compte Telegram de Walter n'est plus valide (révoquée ou "
                            "expirée). Dis « reconnecte ton compte Telegram » pour la refaire.")
        except Exception as e:  # noqa: BLE001
            self.status, self.detail = "error", type(e).__name__
            self.note("account_error", reason=self.detail)

    async def health_loop(self) -> None:
        while not self._stopping:
            await asyncio.sleep(60)
            if self.call is not None or self.login is not None:
                continue
            try:
                ok = self.transport is not None and await self.transport.connected()
            except Exception:  # noqa: BLE001
                ok = False
            if self.status in ("ready", "disabled", "error") and not ok:
                self.note("reconnect", status=self.status)
                await self.connect()

    # ── incoming ──
    async def _incoming(self, uid: int) -> None:
        d = policy.incoming(uid, self.cfg["owner"]["ids"], self.cfg["policy"], enabled=self.enabled,
                            busy=self.call is not None)
        if not d:
            who = "owner" if uid in self.cfg["owner"]["ids"] else _hid(uid)
            self.note("incoming_refused", caller=who, reason=d.reason)
            asyncio.ensure_future(self.transport.decline(uid))
            if who == "owner" and d.reason == "disabled":
                self.notify("Walter (appels) : ton appel a été refusé — les appels vocaux sont encore désactivés.")
            return
        self.note("incoming", caller="owner")
        asyncio.ensure_future(self.keep_owner())       # his call made him known to the account
        self.call_task = asyncio.ensure_future(self._run_incoming(uid))

    async def _new_call(self, direction: str, uid: int, reason: str, trigger: str) -> callmod.Call:
        o = self.cfg["owner"]
        sid = await self.engine.owner_session(o["account"], o["chat"])
        instructions, history = await self.context_builder(
            self.engine, sid, direction=direction, reason=reason,
            history_n=int(self.cfg["call"].get("history_messages", 16)),
            instance_root=self.cfg.get("_instance_root"))
        return callmod.Call(direction=direction, peer=uid, transport=self.transport,
                            realtime_factory=self.realtime_factory, engine=self.engine, settings=self.cfg,
                            instructions=instructions, history=history, session_id=sid, reason=reason,
                            trigger=trigger, state_dir=self.state_dir)

    async def _run_incoming(self, uid: int) -> None:
        c = None
        t0 = time.monotonic()
        try:
            self.call = c = await self._new_call("in", uid, "", "incoming")
            await c.prepare()
            await asyncio.sleep(max(0.0, float(self.cfg["call"].get("answer_delay_s", 0.6)) - (time.monotonic() - t0)))
            if c.ended.is_set():                       # he hung up while it was ringing
                await c._teardown()
                return
            c.to("connecting")
            await self.transport.accept(uid)
            c.metrics["pickup_ms"] = round((time.monotonic() - t0) * 1000)
            self.note("answered", call=c.id, pickup_ms=c.metrics["pickup_ms"], setup_ms=c.metrics["setup_ms"])
            await c.run()
        except Exception as e:  # noqa: BLE001
            reason = getattr(e, "reason", None) or getattr(e, "code", None) or type(e).__name__
            self.note("incoming_failed", reason=reason)
            await self.transport.decline(uid)
            if c is not None and not c.ended.is_set():
                c.finish(f"failed:{reason}")
                await c._teardown()
            self.notify(f"Walter (appels) : je n'ai pas pu décrocher ({reason}). Écris-moi ici en attendant.")
        finally:
            self._done(c)

    # ── outgoing ──
    async def place(self, trigger: str, reason: str, key: str, *, wait: bool = False) -> dict:
        """Ring the owner. Returns at once ({placed}) or, with wait, when he picked up or the call failed."""
        key = (key or "")[:200] or f"call-{pysecrets.token_hex(6)}"
        if key in self._results:
            return {**self._results[key], "replayed": True}
        prior = next((h for h in self.history if h.get("key") == key), None)
        if prior is not None:
            return {"ok": True, "replayed": True, "answered": prior.get("answered"), "reason": prior.get("reason")}
        target = self.cfg["owner"]["chat"]
        if self.transport is None and self.enabled:
            d = policy.Decision(False, self.status)
        else:
            d = policy.outgoing(target, trigger, self.cfg["owner"]["ids"], self.cfg["policy"], self.history,
                                enabled=self.enabled, busy=self.call is not None)
        if not d:
            self.note("outgoing_refused", trigger=trigger, reason=d.reason)
            return {"ok": False, "placed": False, "reason": d.reason}
        entry = {"at": time.time(), "trigger": trigger, "key": key, "answered": None}
        self.history = policy.prune(self.history + [entry], time.time())
        self._save("outgoing.json", self.history)
        fut = asyncio.get_running_loop().create_future()
        self._answered[key] = fut
        self.call_task = asyncio.ensure_future(self._run_outgoing(target, trigger, reason, key, entry))
        if not wait:
            return {"ok": True, "placed": True, "key": key}
        res = await fut
        return {"ok": True, "placed": True, "key": key, **res}

    def _resolve(self, key: str, res: dict) -> None:
        self._results[key] = {"ok": True, **res}
        fut = self._answered.pop(key, None)
        if fut and not fut.done():
            fut.set_result(res)

    async def _run_outgoing(self, uid: int, trigger: str, reason: str, key: str, entry: dict) -> None:
        c = None
        try:
            self.call = c = await self._new_call("out", uid, reason, trigger)
            prep = asyncio.ensure_future(c.prepare())          # the voice gets ready while it rings
            t0 = time.monotonic()
            try:
                await self.transport.dial(uid, int(self.cfg["call"].get("ring_timeout_s", 45)))
            except CallFailed:
                prep.cancel()
                raise
            c.metrics["ring_ms"] = round((time.monotonic() - t0) * 1000)
            await prep
            entry["answered"] = True
            self._save("outgoing.json", self.history)
            self._resolve(key, {"answered": True, "reason": "answered"})
            self.note("outgoing_answered", call=c.id, trigger=trigger, ring_ms=c.metrics["ring_ms"])
            c.to("connecting")
            await c.run()
        except Exception as e:  # noqa: BLE001
            why = getattr(e, "reason", None) or getattr(e, "code", None) or type(e).__name__
            entry["answered"], entry["reason"] = False, why
            self._save("outgoing.json", self.history)
            self.note("outgoing_unanswered", trigger=trigger, reason=why)
            self._resolve(key, {"answered": False, "reason": why})
            if c is not None and not c.ended.is_set():
                c.finish(f"failed:{why}")
                await c._teardown()
            elif self.transport is not None:
                await self.transport.hangup(uid)
            if trigger != "scheduled":                     # a scheduled call falls back to the written reminder
                msg = {"no_answer": "je t'ai appelé, pas de réponse", "declined": "tu as refusé mon appel",
                       "busy": "tu étais déjà en ligne"}.get(why, f"mon appel n'a pas pu aboutir ({why})")
                self.notify(f"Walter (appels) : {msg}." + (f" C'était pour : {reason}" if reason else ""))
        finally:
            self._done(c)

    def _done(self, c) -> None:
        if c is not None:
            if c.state != "ended":
                c.state = "ended"
            self.last_summary = c.summary()
            self.note("call_ended", call=c.id, reason=c.end_reason, duration_s=self.last_summary["duration_s"],
                      first_audio_p50=self.last_summary["metrics"]["first_audio_ms"]["p50"])
        if self.call is c:
            self.call = None

    # ── transport callbacks ──
    def _audio(self, uid: int, frame: bytes) -> None:
        c = self.call
        if c is not None and c.peer == uid:
            c.audio_in(frame)

    async def keep_owner(self) -> None:
        """The owner in the account's contacts (once): reachable for calls even if he hides or deletes the chat."""
        if self.transport is None or (self.history_flags.get("owner_contact")):
            return
        try:
            ok = await self.transport.keep_contact(int(self.cfg["owner"]["chat"]), "Monsieur")
        except Exception as e:  # noqa: BLE001
            self.note("owner_contact_failed", reason=type(e).__name__)
            return
        if ok:
            self.history_flags["owner_contact"] = True
            self.note("owner_contact")

    async def _ended(self, uid: int, reason: str) -> None:
        c = self.call
        if c is not None and c.peer == uid:
            self.note("remote_ended", call=c.id, reason=reason)
            c.finish(reason)

    async def hangup(self) -> dict:
        c = self.call
        if c is None:
            return {"ok": False, "reason": "no_call"}
        c.finish("hangup_requested")
        return {"ok": True, "call": c.id}

    # ── sign-in ──
    async def start_login(self) -> dict:
        if self.login is not None and not self.login.expired and self.login.state != "done":
            return {"ok": True, "already_open": True, "expires": self.login.expires}
        if self.call is not None:
            return {"ok": False, "reason": "busy"}
        lc = self.cfg["login"]
        api_hash = self.secret("api_hash")
        api_id = int(self.cfg["voice"]["api_id"])
        factory = self.login_factory or (lambda: TelegramTransport.client_for(api_id, api_hash, ""))
        flow = login.LoginFlow(factory, expires_min=int(lc.get("expires_min", 15)), on_done=self._login_done)
        await flow.open()
        host, port = str(lc.get("listen", "tailnet:3095")).rsplit(":", 1)
        host = tailnet_ip() if host == "tailnet" else host
        self.login_runner = await login.serve(flow, host, int(port))
        self.login = flow
        asyncio.ensure_future(self._login_expiry(flow))
        url = f"http://{host}:{port}/{flow.token}"
        self.note("login_opened", expires_min=lc.get("expires_min", 15))
        self.notify("Walter (appels) : connexion du compte Telegram de Walter. Ouvre ce lien sur un appareil du "
                    f"réseau privé (Tailscale) — il sert une fois et expire dans {lc.get('expires_min', 15)} min :\n{url}")
        return {"ok": True, "sent": True, "expires": flow.expires}

    async def _login_expiry(self, flow) -> None:
        while not flow.done.is_set() and not flow.expired:
            await asyncio.sleep(5)
        await asyncio.sleep(30)                            # the success page stays readable a moment
        await self._close_login(flow)

    async def _close_login(self, flow) -> None:
        if self.login is not flow:
            return
        await flow.close()
        if self.login_runner is not None:
            await self.login_runner.cleanup()
        self.login, self.login_runner = None, None
        self.note("login_closed", state=flow.state)

    async def _login_done(self) -> None:
        self.note("signed_in")
        await self.connect()
        self.notify("Walter (appels) : compte Telegram connecté. " + (
            "Tu peux m'appeler sur ce compte pour le premier essai." if self.enabled else
            "Les appels sont désactivés (interrupteur de l'instance)."))

    async def rename(self, name: str) -> dict:
        name = " ".join(str(name or "").split())[:64]
        if self.transport is None or not name:
            return {"ok": False, "reason": self.status if self.transport is None else "empty_name"}
        try:
            got = await self.transport.rename(name)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "reason": type(e).__name__}
        self.account = {**(self.account or {}), "first_name": got["first_name"]}
        self.note("renamed")
        return {"ok": True, **got}

    async def greet(self) -> dict:
        """The account writes to the owner first: a bot can't be called, the call button is in this account's chat."""
        if self.transport is None:
            return {"ok": False, "reason": self.status}
        chat = int(self.cfg["owner"]["chat"])
        try:
            await self.transport.greet(chat, "Bonjour Monsieur, c'est Walter. Pour m'appeler, utilisez le bouton "
                                             "d'appel de cette conversation.")
        except CallFailed as e:
            # a new account can't write to someone it has never met: the bot gives him the account's own link instead
            who = (self.account or {}).get("username") or ""
            phone = (self.account or {}).get("phone") or ""
            link = f"https://t.me/{who}" if who else (f"https://t.me/+{phone}" if phone else "")
            if str(e) == "unknown_peer" and link:
                self.notify("Walter (appels) : un bot ne peut pas être appelé. Ouvrez ce lien pour ouvrir la conversation "
                            f"avec mon compte d'appel, envoyez-y un mot, puis appelez avec son bouton d'appel : {link}")
                self.note("greet_link_sent")
                return {"ok": False, "reason": "unknown_peer", "link_sent": True}
            return {"ok": False, "reason": str(e)}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "reason": type(e).__name__}
        self.note("greeted")
        return {"ok": True}

    async def logout(self) -> dict:
        """Ends the account's session at Telegram (the device disappears from his list) and forgets it."""
        if self.call is not None:
            self.call.finish("logout")
        if self.transport is not None and getattr(self.transport, "client", None) is not None:
            try:
                await self.transport.client.log_out()
            except Exception as e:  # noqa: BLE001
                self.note("logout_remote_failed", reason=type(e).__name__)
            await self.transport.stop()
        self.transport = None
        await asyncio.to_thread(login.store_session, SIGNED_OUT, update=True)
        self.status, self.detail = "signed_out", "logged out"
        self.note("logged_out")
        return {"ok": True}

    # ── reporting ──
    def health(self) -> dict:
        return {"ok": self.status in ("ready", "disabled", "signed_out"), "status": self.status, "detail": self.detail,
                "enabled": self.enabled, "signed_in": self.transport is not None,
                "call": self.call.state if self.call else None, "login_open": self.login is not None}

    def full_status(self) -> dict:
        return {**self.health(), "account": {k: self.account.get(k) for k in ("first_name", "username")} if self.account else None,
                "events": list(self.events)[-30:], "last_call": self.last_summary,
                "outgoing_recent": [{k: h.get(k) for k in ("at", "trigger", "answered", "reason")}
                                    for h in self.history[-10:]]}

    async def stop(self) -> None:
        self._stopping = True
        if self.call is not None:
            self.call.finish("service_stopping")
            if self.call_task:
                try:
                    await asyncio.wait_for(asyncio.shield(self.call_task), 10)
                except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                    pass
        if self.login is not None:
            await self._close_login(self.login)
        if self.transport is not None:
            await self.transport.stop()
        await self.engine.close()


# ── control API (loopback, bearer token) ──
def control_token(path: Path) -> str:
    if path.is_file():
        return path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tok = pysecrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(tok + "\n")
    return tok


async def serve_control(svc: Service, host: str, port: int, token: str):
    from aiohttp import web

    def auth(request):
        if request.headers.get("Authorization") != f"Bearer {token}":
            raise web.HTTPUnauthorized()

    async def health(_):
        return web.json_response(svc.health())

    async def status(request):
        auth(request)
        return web.json_response(svc.full_status())

    async def place(request):
        auth(request)
        body = await request.json()
        trig = str(body.get("trigger") or "owner_request")
        res = await svc.place(trig, str(body.get("reason") or "")[:300], str(body.get("key") or ""),
                              wait=bool(body.get("wait")))
        return web.json_response(res)

    async def hangup(request):
        auth(request)
        return web.json_response(await svc.hangup())

    async def do_login(request):
        auth(request)
        try:
            return web.json_response(await svc.start_login())
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "reason": type(e).__name__}, status=500)

    async def logout(request):
        auth(request)
        return web.json_response(await svc.logout())

    async def rename(request):
        auth(request)
        return web.json_response(await svc.rename((await request.json()).get("name")))

    async def greet(request):
        auth(request)
        return web.json_response(await svc.greet())

    app = web.Application(client_max_size=64 * 1024)
    app.router.add_get("/health", health)
    app.router.add_get("/status", status)
    app.router.add_post("/call", place)
    app.router.add_post("/hangup", hangup)
    app.router.add_post("/login", do_login)
    app.router.add_post("/logout", logout)
    app.router.add_post("/hello", greet)
    app.router.add_post("/rename", rename)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    return runner


async def main(cfg: dict) -> None:
    import signal
    svc = Service(cfg)
    host, port = cfg["voice"]["control"].rsplit(":", 1)
    token = control_token(Path(cfg["voice"]["control_token"]))
    runner = await serve_control(svc, host, int(port), token)
    await svc.connect()
    log.info("walter-voice up: %s (calls %s)", svc.status, "on" if svc.enabled else "off")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    hl = asyncio.ensure_future(svc.health_loop())
    asyncio.ensure_future(asyncio.to_thread(context.memory_token))   # located once, before any call
    await stop.wait()
    hl.cancel()
    await svc.stop()
    await runner.cleanup()
