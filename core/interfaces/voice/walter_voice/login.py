"""Signing Walter's Telegram user account in, once, without the code or the password ever entering a conversation.

A sign-in opens a one-time page on the tailnet (WireGuard-encrypted; never public, never on the bot): its link is sent
to the owner by the bot, it expires after `expires_min` and closes as soon as the account is signed in. He either
scans a QR code with the phone where the account is open (Paramètres → Appareils → Connecter un appareil), or types
the number, then the code Telegram sends, then the 2FA password if the account has one. Values typed are passed to
Telegram and dropped: never logged (no access log), never written. The session obtained — a critical secret, it
gives access to the account — goes straight to Bitwarden through `walter-secret store` (stdin); the service reads
it back through its grant card only.
"""
from __future__ import annotations

import asyncio
import html
import logging
import secrets
import subprocess
import time

log = logging.getLogger("walter-voice.login")

SESSION_ITEM = "W.Alter Telegram user session"


def store_session(value: str, *, update: bool) -> None:
    cmd = ["walter-secret", "store", SESSION_ITEM, "--kind", "note", "--stdin",
           "--field", "purpose=session MTProto du compte Telegram utilisateur de W.Alter (porte vocale)"]
    if update:
        cmd.append("--update")
    r = subprocess.run(cmd, input=value, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        if not update and "exist" in (r.stderr + r.stdout).lower():
            return store_session(value, update=True)
        raise RuntimeError("walter-secret store failed (exit %d)" % r.returncode)


class LoginFlow:
    """One sign-in: states idle → code_sent → password → done | failed. QR runs alongside until one path wins."""

    def __init__(self, client_factory, *, expires_min: int = 15, on_done=None, store=store_session):
        self.client_factory, self.on_done, self.store = client_factory, on_done, store
        self.token = secrets.token_urlsafe(24)
        self.expires = time.time() + expires_min * 60
        self.state, self.error, self.who = "idle", "", ""
        self.client = None
        self.phone = None
        self.qr = None
        self.qr_url = ""
        self.qr_task: asyncio.Task | None = None
        self.lock = asyncio.Lock()
        self.done = asyncio.Event()

    @property
    def expired(self) -> bool:
        return time.time() > self.expires

    async def open(self) -> None:
        self.client = self.client_factory()
        await self.client.connect()
        self.qr_task = asyncio.ensure_future(self._qr_loop())

    async def _qr_loop(self) -> None:
        from telethon.errors import SessionPasswordNeededError
        try:
            self.qr = await self.client.qr_login()
            while not self.done.is_set() and not self.expired and self.state in ("idle",):
                self.qr_url = self.qr.url
                try:
                    await self.qr.wait(timeout=25)
                    await self._signed_in()
                    return
                except asyncio.TimeoutError:
                    await self.qr.recreate()
                except SessionPasswordNeededError:
                    self.state = "password"
                    return
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — the code path stays available
            log.info("qr login unavailable: %s", type(e).__name__)
            self.qr_url = ""

    async def send_code(self, phone: str) -> None:
        from telethon.errors import FloodWaitError, PhoneNumberInvalidError
        phone = "".join(ch for ch in phone if ch.isdigit() or ch == "+")
        async with self.lock:
            if self.state not in ("idle", "code_sent"):
                return
            try:
                await self.client.send_code_request(phone)
                self.phone, self.state, self.error = phone, "code_sent", ""
            except PhoneNumberInvalidError:
                self.error = "Numéro refusé par Telegram (format international, ex. +66…)."
            except FloodWaitError as e:
                self.error = f"Telegram demande d'attendre {int(getattr(e, 'seconds', 60))} s avant un nouvel essai."
            except Exception as e:  # noqa: BLE001
                self.error = f"Envoi du code impossible ({type(e).__name__})."

    async def code(self, code: str) -> None:
        from telethon.errors import PhoneCodeExpiredError, PhoneCodeInvalidError, SessionPasswordNeededError
        code = "".join(ch for ch in code if ch.isdigit())
        async with self.lock:
            if self.state != "code_sent":
                return
            try:
                await self.client.sign_in(phone=self.phone, code=code)
                await self._signed_in()
            except SessionPasswordNeededError:
                self.state, self.error = "password", ""
            except PhoneCodeInvalidError:
                self.error = "Code incorrect."
            except PhoneCodeExpiredError:
                self.state, self.error = "idle", "Code expiré : redemandez un code."
            except Exception as e:  # noqa: BLE001
                self.error = f"Connexion refusée ({type(e).__name__})."

    async def password(self, pw: str) -> None:
        from telethon.errors import PasswordHashInvalidError
        async with self.lock:
            if self.state != "password":
                return
            try:
                await self.client.sign_in(password=pw)
                await self._signed_in()
            except PasswordHashInvalidError:
                self.error = "Mot de passe 2FA incorrect."
            except Exception as e:  # noqa: BLE001
                self.error = f"Connexion refusée ({type(e).__name__})."
            finally:
                pw = None  # noqa: F841 — dropped at once

    async def _signed_in(self) -> None:
        me = await self.client.get_me()
        value = self.client.session.save()
        await asyncio.to_thread(self.store, value, update=True)
        value = None  # noqa: F841
        self.who = (getattr(me, "first_name", "") or "") + (f" (@{me.username})" if getattr(me, "username", None) else "")
        self.state, self.error = "done", ""
        self.done.set()
        try:
            await self.client.disconnect()
        except Exception:  # noqa: BLE001
            pass
        if self.on_done:
            await self.on_done()

    async def close(self) -> None:
        if self.qr_task:
            self.qr_task.cancel()
        if self.client is not None and self.state != "done":
            try:
                await self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass
        self.done.set()


def qr_svg(url: str) -> str:
    import segno
    import io
    buf = io.BytesIO()  # segno writes SVG as bytes
    segno.make(url, error="m").save(buf, kind="svg", scale=6, dark="#000000", light="#ffffff", border=3, xmldecl=False)
    return buf.getvalue().decode("utf-8")


PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>W.Alter · connexion Telegram</title>
<style>:root{color-scheme:dark}body{margin:0;background:#000;color:#eee;font:16px/1.45 -apple-system,system-ui,sans-serif}
main{max-width:460px;margin:0 auto;padding:28px 16px}h1{font-size:20px;margin:0 0 6px}p{color:#bbb}
.card{border:1px solid #222;border-radius:12px;padding:16px;margin:16px 0}label{display:block;margin:8px 0 4px;color:#bbb}
input{box-sizing:border-box;width:100%%;padding:12px;border-radius:8px;border:1px solid #333;background:#0b0b0b;color:#fff;font-size:17px}
button{margin-top:12px;width:100%%;padding:12px;border:0;border-radius:8px;background:#01B7FF;color:#000;font-weight:600;font-size:16px}
.err{color:#ff7a7a}.ok{color:#5be08a}.qr{background:#fff;border-radius:8px;display:inline-block;padding:4px}.qr svg{display:block;width:220px;height:220px}
small{color:#888}</style></head><body><main><h1>Connexion du compte Telegram de W.Alter</h1>
<p>Cette page sert une seule fois et expire dans %(expires)s. Ce que vous tapez part directement à Telegram et n'est gardé nulle part.</p>
%(body)s</main>%(script)s</body></html>"""


def render(flow: LoginFlow, base: str) -> str:
    e = f'<p class="err">{html.escape(flow.error)}</p>' if flow.error else ""
    if flow.state == "done":
        body = (f'<div class="card"><p class="ok">Compte connecté : {html.escape(flow.who)}.</p>'
                "<p>Vous pouvez fermer cette page. W.Alter peut maintenant recevoir et passer des appels.</p></div>")
    elif flow.expired:
        body = '<div class="card"><p class="err">Lien expiré. Redemandez une connexion à Walter.</p></div>'
    elif flow.state == "password":
        body = (f'<div class="card">{e}<form method="post" action="{base}/password" autocomplete="off">'
                '<label for="p">Mot de passe de la validation en deux étapes</label>'
                '<input id="p" name="password" type="password" autocomplete="current-password" required autofocus>'
                '<button>Valider</button></form></div>')
    elif flow.state == "code_sent":
        body = (f'<div class="card">{e}<form method="post" action="{base}/code" autocomplete="off">'
                '<label for="c">Code reçu de Telegram (dans l\'application, ou par SMS)</label>'
                '<input id="c" name="code" inputmode="numeric" autocomplete="one-time-code" required autofocus>'
                '<button>Valider</button></form></div>')
    else:
        qr = (f'<div class="card"><p><b>Option 1</b> — sur le téléphone où le compte W.Alter est ouvert : '
              'Paramètres → Appareils → Connecter un appareil, puis scannez :</p>'
              f'<div class="qr">{qr_svg(flow.qr_url)}</div><p><small>Le code se renouvelle tout seul.</small></p></div>'
              if flow.qr_url else "")
        body = (qr + f'<div class="card">{e}<p><b>{"Option 2" if flow.qr_url else "Connexion"}</b> — par code :</p>'
                f'<form method="post" action="{base}/phone" autocomplete="off"><label for="n">Numéro du compte (format international)</label>'
                '<input id="n" name="phone" type="tel" placeholder="+66…" required><button>Recevoir le code</button></form></div>')
    script = ("<script>setTimeout(function(){location.reload()},20000)</script>"
              if flow.state == "idle" and not flow.expired else "")
    return PAGE % {"expires": f"{max(0, round((flow.expires - time.time()) / 60))} min", "body": body, "script": script}


async def serve(flow: LoginFlow, host: str, port: int):
    """The one-time page (aiohttp, no access log). Returns the runner; closed by the caller when done/expired."""
    from aiohttp import web
    base = "/" + flow.token

    def check(request):
        if request.match_info.get("token") != flow.token or flow.expired:
            raise web.HTTPNotFound()

    def page(_request=None):
        return web.Response(text=render(flow, base), content_type="text/html",
                            headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY",
                                     "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                                                                "script-src 'unsafe-inline'; img-src data:; form-action 'self'"})

    async def get(request):
        check(request)
        return page()

    async def post(request):
        check(request)
        form = await request.post()
        step = request.match_info["step"]
        if step == "phone":
            await flow.send_code(str(form.get("phone") or ""))
        elif step == "code":
            await flow.code(str(form.get("code") or ""))
        elif step == "password":
            await flow.password(str(form.get("password") or ""))
        raise web.HTTPSeeOther(base)

    app = web.Application(client_max_size=4096)
    app.router.add_get("/{token}", get)
    app.router.add_post("/{token}/{step}", post)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    return runner
