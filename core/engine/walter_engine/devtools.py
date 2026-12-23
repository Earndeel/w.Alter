"""Portal tools pane (owner 2026-12-01): the VM's files, a terminal and a browser, beside the conversation.

« Dans le Portal, avec des icônes en haut à droite : accéder aux fichiers de la VM et à l'arborescence, au terminal
et au navigateur, comme dans Claude Code » — the owner's web door is full admin (decision 2026-11-15), so these tools
act as root, like the engine itself. Every route sits behind the web door's own fence and sign-in (Host + same Origin +
signed cookie; on the public host, Cloudflare Access first, through walter-web-gate), WebSocket included.

  GET  /tools/fs/list?path=        a folder's entries (folders first)
  GET  /tools/fs/read?path=        a file for the viewer: text (first MiB), image or binary metadata
  GET  /tools/fs/raw?path=[&dl=1]  the bytes (inline in a sandbox, or as a download)
  WS   /tools/term?id=&fresh=      a login shell on a PTY; it outlives the page (reconnect = same shell, recent output
                                   replayed) and ends with `exit`, `fresh=1`, or the engine
  GET  /tools/browser/state        the Portal's tabs (Browse, Chromium engine, session `portal`), current one, viewport
  POST /tools/browser/tab          {op: new|close|select|viewport|clear}
  POST /tools/browser/nav          {url}: open it in the current tab
  GET  /tools/browser/shot?h=      the current tab as JPEG, 204 when unchanged since hash h; X-Url / X-Title / X-Hash
  POST /tools/browser/act          {a: click|inspect|type|key|scroll|back|forward|reload, …}
  POST /tools/upload?id=&name=&offset=&total=   one piece of a file the owner adds to his message (button, paste, drop),
                                   kept on the VM (0600, `uploads()`); the composer names its path to the engine
  POST /tools/browser/annotation   {png}: an annotated capture saved on the VM; its path goes into the composer

Ne fait pas : no write among the VM's files (view and download; uploads go to their own folder only), no cookie or session-state read from Browse.
"""
from __future__ import annotations

import asyncio
import base64
import codecs
import collections
import fcntl
import hashlib
import json
import logging
import mimetypes
import os
import re
import secrets
import shutil
import signal
import stat
import struct
import subprocess
import termios
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote

import httpx
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

log = logging.getLogger("walter_engine.devtools")
TEXT_MAX = 1 << 20
LIST_MAX = 5000
FREE_MIN = 3 << 30          # an upload never fills the VM's disk: refused when less than this would stay free
NO_STORE = {"Cache-Control": "no-store"}


# ── files the owner adds to a message (2026-12-02) ──
def uploads(state: Path) -> Path:
    return state / "web" / "uploads"


def upload_name(raw: str | None) -> str:
    """A safe file name: no folder, no space or bracket (the path is named inside « [… enregistré ici : <path>] »)."""
    n = re.sub(r"[^\w.-]+", "_", unicodedata.normalize("NFC", Path(str(raw or "").replace("\\", "/")).name)).strip("._")
    stem, dot, ext = n.rpartition(".")
    if not dot or len(ext) > 12:
        stem, ext = n, ""
    return ((stem[:90] or "fichier") + (f".{ext}" if ext else ""))


def upload_open(root: Path, uid: str, name: str, offset: int, total: int):
    """(part file opened at `offset`, part path, final path). Pieces arrive in order; a resent piece overwrites itself."""
    if not re.fullmatch(r"[0-9a-f]{16}", uid) or not 0 <= offset <= total:
        raise ValueError("envoi invalide")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    d = root / uid
    final = d / upload_name(name)
    part = d / ".part"
    if offset == 0:
        if shutil.disk_usage(root).free - total < FREE_MIN:
            raise ValueError("plus assez de place sur le disque de la VM pour ce fichier")
        d.mkdir(exist_ok=True, mode=0o700)
        for old in root.glob("*/.part"):                   # an upload given up more than a day ago
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink(missing_ok=True)
    if any(f != part for f in d.iterdir()):
        raise ValueError("fichier déjà reçu")
    fd = os.open(part, os.O_WRONLY | os.O_CREAT, 0o600)
    if os.fstat(fd).st_size < offset:
        os.close(fd)
        raise ValueError("morceau manquant")
    os.ftruncate(fd, offset)
    os.lseek(fd, offset, os.SEEK_SET)
    return fd, part, final


# ── files ──
def _path(raw: str | None) -> Path:
    p = Path(raw or "/root")
    if not p.is_absolute():
        p = Path("/root") / p
    return Path(os.path.normpath(p))


def _entry(d: os.DirEntry) -> dict:
    try:
        link = d.is_symlink()
        st = d.stat(follow_symlinks=True)
        kind = "dir" if stat.S_ISDIR(st.st_mode) else "file"
        return {"name": d.name, "type": kind, "link": link, "size": st.st_size if kind == "file" else None,
                "mtime": int(st.st_mtime)}
    except OSError:
        return {"name": d.name, "type": "broken", "link": True, "size": None, "mtime": None}


def fs_list(raw: str | None) -> dict:
    p = _path(raw)
    if not p.is_dir():
        raise FileNotFoundError(str(p))
    out = []
    with os.scandir(p) as it:
        for d in it:
            out.append(_entry(d))
            if len(out) >= LIST_MAX:
                break
    out.sort(key=lambda e: (e["type"] != "dir", e["name"].lower()))
    return {"path": str(p), "parent": str(p.parent) if p != p.parent else None, "entries": out,
            "truncated": len(out) >= LIST_MAX}


def fs_read(raw: str | None) -> dict:
    p = _path(raw)
    st = p.stat()
    if not stat.S_ISREG(st.st_mode):
        raise FileNotFoundError(str(p))
    mime = mimetypes.guess_type(p.name)[0] or ""
    base = {"path": str(p), "name": p.name, "size": st.st_size, "mtime": int(st.st_mtime), "mime": mime}
    if mime.startswith("image/") and mime != "image/svg+xml":
        return {**base, "kind": "image"}
    with open(p, "rb") as fh:
        head = fh.read(TEXT_MAX)
    if b"\x00" in head[:8192]:
        return {**base, "kind": "binary"}
    text = head.decode("utf-8", errors="replace")
    if text.count("�") > max(8, len(text) // 50):
        return {**base, "kind": "binary"}
    return {**base, "kind": "text", "text": text, "truncated": st.st_size > TEXT_MAX}


# ── terminal ──
SHELL_ENV = {"HOME": "/root", "USER": "root", "LOGNAME": "root", "SHELL": "/bin/bash", "TERM": "xterm-256color",
             "COLORTERM": "truecolor", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
             "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin"}


class Term:
    """A login shell on a PTY, kept by the engine between page loads; recent output is replayed to a new client."""

    def __init__(self, cols: int = 120, rows: int = 32):
        self.master, slave = os.openpty()
        self.resize(cols, rows)
        os.set_blocking(self.master, False)
        self.proc = subprocess.Popen(
            ["/bin/bash", "-l"], stdin=slave, stdout=slave, stderr=slave, cwd="/root", env=dict(SHELL_ENV),
            start_new_session=True, close_fds=True,
            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(slave)
        self.buf: collections.deque[str] = collections.deque()
        self.size = 0
        self.clients: set[asyncio.Queue] = set()
        self.dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.alive = True
        self.used = time.time()
        asyncio.get_running_loop().add_reader(self.master, self._read)

    def _read(self):
        try:
            data = os.read(self.master, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self.close()
            return
        s = self.dec.decode(data)
        if not s:
            return
        self.buf.append(s)
        self.size += len(s)
        while self.size > 200_000 and len(self.buf) > 1:
            self.size -= len(self.buf.popleft())
        for q in list(self.clients):
            q.put_nowait(s)

    def write(self, s: str):
        if self.alive:
            try:
                os.write(self.master, s.encode())
            except OSError:
                pass

    def resize(self, cols: int, rows: int):
        cols, rows = max(10, min(int(cols), 500)), max(4, min(int(rows), 200))
        try:
            fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        except OSError:
            pass

    def close(self):
        if not self.alive:
            return
        self.alive = False
        with _quiet():
            asyncio.get_running_loop().remove_reader(self.master)
        with _quiet():
            os.killpg(self.proc.pid, signal.SIGHUP)
        with _quiet():
            os.close(self.master)
        for q in list(self.clients):
            q.put_nowait(None)
        asyncio.get_running_loop().run_in_executor(None, self.proc.wait)


class _quiet:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return True


# ── browser ──
def _url(raw: str) -> str:
    u = (raw or "").strip()
    if not u:
        raise ValueError("adresse vide")
    if "://" not in u and not u.startswith(("about:", "data:")):
        u = ("https://" + u) if ("." in u and " " not in u) or u.startswith("localhost") else \
            "https://www.google.com/search?q=" + quote(u)
    return u


INSPECT = """(() => { const e = document.elementFromPoint(%f, %f); if (!e) return null; const r = e.getBoundingClientRect();
  const id = e.id ? '#' + e.id : ''; const cl = typeof e.className === 'string' && e.className.trim() ?
    '.' + e.className.trim().split(/\\s+/).slice(0, 2).join('.') : '';
  const t = (e.innerText || e.value || e.alt || e.title || e.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ').slice(0, 80);
  return {x: r.x, y: r.y, w: r.width, h: r.height, tag: e.tagName.toLowerCase(), sel: e.tagName.toLowerCase() + id + cl, text: t}; })()"""


class Browser:
    """The Portal's tabs in Browse's Chromium engine (session `portal`); Browse keeps exits and stealth. Tabs, their
    last known address and title, and the viewport live here (the engine's memory): Browse closes an idle session, and
    a tab it lost is reopened on its address when next used."""

    def __init__(self):
        self.base = os.environ.get("WALTER_CHROMIUM_URL", "http://127.0.0.1:9378")
        self.user = "portal"
        self.tabs: list[dict] = []            # {id, url, title, key}; key = stable id the Portal sees
        self.cur: str | None = None           # key of the current tab
        self.vp: tuple[int, int] | None = None
        self.lock = asyncio.Lock()
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=3.0))

    async def _post(self, path: str, body: dict) -> dict:
        r = await self.http.post(self.base + path, json={"userId": self.user, **body})
        if r.status_code == 404 and "Tab not found" in r.text:
            raise LookupError("tab")
        if r.status_code >= 400:
            raise RuntimeError(f"Browse {r.status_code}: {r.text[:200]}")
        return r.json()

    def tab(self, key: str | None = None) -> dict | None:
        key = key or self.cur
        return next((t for t in self.tabs if t["key"] == key), None)

    async def _open(self, t: dict) -> None:
        t["id"] = (await self._post("/tab/new", {"listItemId": "portal", "capture": False}))["tabId"]
        if self.vp:
            with _quiet():
                await self._post("/tab/viewport", {"tabId": t["id"], "width": self.vp[0], "height": self.vp[1]})
        if t.get("url"):
            with _quiet():
                await self._post("/tab/navigate", {"tabId": t["id"], "url": t["url"]})

    async def new(self, url: str | None = None) -> dict:
        async with self.lock:
            t = {"key": secrets.token_hex(4), "id": None, "url": _url(url) if url else "", "title": ""}
            await self._open(t)
            self.tabs.append(t)
            self.cur = t["key"]
            return t

    async def call(self, path: str, body: dict, key: str | None = None) -> dict:
        t = self.tab(key)
        if not t:
            t = await self.new()
        for _ in range(2):
            async with self.lock:
                if not t["id"]:
                    await self._open(t)
            try:
                return await self._post(path, {"tabId": t["id"], **body})
            except LookupError:
                t["id"] = None
        raise RuntimeError("Browse : onglet introuvable")

    async def evaluate(self, expr: str, key: str | None = None):
        return (await self.call("/tab/evaluate", {"expression": expr}, key)).get("result")

    async def nav(self, raw: str) -> str:
        u = _url(raw)
        t = self.tab() or await self.new()
        t["url"] = u
        res = await self.call("/tab/navigate", {"url": u})
        return res.get("url") or u

    async def close(self, key: str) -> None:
        t = self.tab(key)
        if not t:
            return
        self.tabs.remove(t)
        if t["id"]:
            with _quiet():
                await self._post("/tab/close", {"tabId": t["id"]})
        if self.cur == key:
            self.cur = self.tabs[-1]["key"] if self.tabs else None

    async def viewport(self, w: int, h: int) -> None:
        self.vp = (max(200, min(int(w), 3840)), max(200, min(int(h), 2400)))
        for t in self.tabs:
            if t["id"]:
                with _quiet():
                    await self._post("/tab/viewport", {"tabId": t["id"], "width": self.vp[0], "height": self.vp[1]})

    async def clear(self) -> None:
        """Clear browsing data: the `portal` session closes (its tabs, cookies and storage of this session)."""
        self.tabs, self.cur = [], None
        with _quiet():
            await self.http.delete(f"{self.base}/sessions/{self.user}")

    def state(self) -> dict:
        return {"tabs": [{"key": t["key"], "url": t["url"], "title": t["title"]} for t in self.tabs], "current": self.cur,
                "viewport": list(self.vp) if self.vp else [1280, 720]}


def routes(auth) -> list:
    terms: dict[str, Term] = {}
    browser = Browser()

    def gate(conn) -> Response | None:
        if not auth.fenced(conn):
            return PlainTextResponse("forbidden", 403)
        if not auth.authenticated(conn):
            return PlainTextResponse("authentication required", 401, headers=NO_STORE)
        return None

    def jerr(status: int, msg: str) -> JSONResponse:
        return JSONResponse({"error": msg[:300]}, status, headers=NO_STORE)

    async def fs_list_h(request: Request):
        if g := gate(request):
            return g
        try:
            return JSONResponse(await asyncio.to_thread(fs_list, request.query_params.get("path")), headers=NO_STORE)
        except PermissionError:
            return jerr(403, "accès refusé")
        except (FileNotFoundError, NotADirectoryError):
            return jerr(404, "dossier introuvable")

    async def fs_read_h(request: Request):
        if g := gate(request):
            return g
        try:
            return JSONResponse(await asyncio.to_thread(fs_read, request.query_params.get("path")), headers=NO_STORE)
        except PermissionError:
            return jerr(403, "accès refusé")
        except (FileNotFoundError, IsADirectoryError):
            return jerr(404, "fichier introuvable")

    async def fs_raw_h(request: Request):
        if g := gate(request):
            return g
        p = _path(request.query_params.get("path"))
        if not p.is_file():
            return PlainTextResponse("not found", 404)
        dl = request.query_params.get("dl") == "1"
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        # inline bytes never run in the Portal's origin (an .html or .svg of the VM stays inert)
        headers = {**NO_STORE, "X-Content-Type-Options": "nosniff",
                   "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'",
                   "Content-Disposition": f"{'attachment' if dl else 'inline'}; filename*=UTF-8''{quote(p.name)}"}
        return FileResponse(p, media_type=mime, headers=headers)

    async def term_ws(ws: WebSocket):
        if gate(ws):
            await ws.close(code=4401)
            return
        await ws.accept()
        tid = (ws.query_params.get("id") or "main")[:32]
        t = terms.get(tid)
        if t and (not t.alive or ws.query_params.get("fresh") == "1"):
            t.close()
            t = None
        if not t:
            try:
                t = Term(int(ws.query_params.get("cols") or 120), int(ws.query_params.get("rows") or 32))
            except Exception as e:  # noqa: BLE001
                log.exception("terminal")
                await ws.send_text(f"\r\n[terminal indisponible : {e}]\r\n")
                await ws.close()
                return
            terms[tid] = t
        q: asyncio.Queue = asyncio.Queue()
        t.clients.add(q)
        if t.buf:
            await ws.send_text("".join(t.buf))

        async def pump():
            while True:
                s = await q.get()
                if s is None:
                    await ws.send_text("\r\n\x1b[90m[session terminée — Entrée pour en ouvrir une autre]\x1b[0m\r\n")
                    await ws.send_text("\x1b]777;walter-ended\x07")
                    return
                parts = [s]
                while not q.empty():
                    nxt = q.get_nowait()
                    if nxt is None:
                        q.put_nowait(None)
                        break
                    parts.append(nxt)
                await ws.send_text("".join(parts))

        sender = asyncio.create_task(pump())
        try:
            while True:
                msg = await ws.receive_text()
                t.used = time.time()
                if msg.startswith("\x00"):           # control frame: \x00{"cols":..,"rows":..}
                    with _quiet():
                        c = json.loads(msg[1:])
                        t.resize(c["cols"], c["rows"])
                    continue
                t.write(msg)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            t.clients.discard(q)
            sender.cancel()

    async def _body(request: Request, limit: int = 65536) -> dict:
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > limit:
                raise ValueError("requête trop lourde")
        return json.loads(raw or b"{}")

    async def br_state(request: Request):
        if g := gate(request):
            return g
        return JSONResponse(browser.state(), headers=NO_STORE)

    async def br_tab(request: Request):
        if g := gate(request):
            return g
        try:
            b = await _body(request)
            op = b.get("op")
            if op == "new":
                await browser.new(b.get("url") or None)
            elif op == "close":
                await browser.close(str(b.get("key") or ""))
            elif op == "select":
                if not browser.tab(str(b.get("key") or "")):
                    return jerr(404, "onglet introuvable")
                browser.cur = str(b["key"])
            elif op == "viewport":
                await browser.viewport(int(b["width"]), int(b["height"]))
            elif op == "clear":
                await browser.clear()
            else:
                return jerr(400, "opération inconnue")
            return JSONResponse(browser.state(), headers=NO_STORE)
        except Exception as e:  # noqa: BLE001
            return jerr(502, str(e))

    async def br_nav(request: Request):
        if g := gate(request):
            return g
        try:
            url = await browser.nav(str((await _body(request)).get("url") or ""))
            return JSONResponse({"ok": True, "url": url, **browser.state()}, headers=NO_STORE)
        except Exception as e:  # noqa: BLE001
            return jerr(502, str(e))

    async def br_shot(request: Request):
        if g := gate(request):
            return g
        t = browser.tab()
        if not t:
            return Response(status_code=204, headers={**NO_STORE, "X-Empty": "1"})
        try:
            shot, meta = await asyncio.gather(
                browser.call("/tab/screenshot", {"type": "jpeg", "quality": 82}),
                browser.evaluate("({u: location.href, t: document.title, w: innerWidth, h: innerHeight})"))
        except Exception as e:  # noqa: BLE001
            return jerr(502, str(e))
        img = base64.b64decode(shot.get("buffer") or "")
        h = hashlib.sha1(img).hexdigest()[:16]
        meta = meta if isinstance(meta, dict) else {}
        if meta.get("u"):
            t["url"] = str(meta["u"])
        t["title"] = str(meta.get("t") or "")[:200]
        hdr = {**NO_STORE, "X-Hash": h, "X-Tab": t["key"], "X-Url": quote(t["url"], safe=":/?&=#%+@,;~"),
               "X-Title": quote(t["title"]), "X-Size": f"{meta.get('w') or 0}x{meta.get('h') or 0}"}
        if request.query_params.get("h") == h:
            return Response(status_code=204, headers=hdr)
        return Response(img, media_type="image/jpeg", headers=hdr)

    async def br_act(request: Request):
        if g := gate(request):
            return g
        try:
            b = await _body(request)
            a = b.get("a")
            if a == "click":
                await browser.call("/tab/click-at", {"x": float(b["x"]), "y": float(b["y"])})
            elif a == "inspect":
                return JSONResponse({"ok": True, "el": await browser.evaluate(INSPECT % (float(b["x"]), float(b["y"])))},
                                    headers=NO_STORE)
            elif a == "type":
                await browser.call("/tab/keyboard-type", {"text": str(b.get("text") or "")[:5000], "delay": 0})
            elif a == "key":
                await browser.call("/tab/keyboard-press", {"key": str(b.get("key") or "")[:40]})
            elif a == "scroll":
                dx, dy = int(b.get("dx") or 0), int(b.get("dy") or 0)
                x, y = float(b.get("x") or 640), float(b.get("y") or 360)
                await browser.evaluate(
                    f"(()=>{{let e=document.elementFromPoint({x},{y});while(e&&e!==document.body){{const s=getComputedStyle(e);"
                    f"if(/(auto|scroll)/.test(s.overflowY+s.overflowX)&&(e.scrollHeight>e.clientHeight||e.scrollWidth>e.clientWidth)){{"
                    f"e.scrollBy({dx},{dy});return}}e=e.parentElement}}window.scrollBy({dx},{dy})}})()")
            elif a == "back":
                await browser.evaluate("history.back()")
            elif a == "forward":
                await browser.evaluate("history.forward()")
            elif a == "reload":
                await browser.evaluate("location.reload()")
            else:
                return jerr(400, "action inconnue")
            return JSONResponse({"ok": True}, headers=NO_STORE)
        except Exception as e:  # noqa: BLE001
            return jerr(502, str(e))

    async def upload(request: Request):
        if g := gate(request):
            return g
        q = request.query_params
        try:
            offset, total = int(q.get("offset") or 0), int(q.get("total") or 0)
            fd, part, final = upload_open(uploads(auth.s.state), q.get("id") or "", q.get("name") or "", offset, total)
            with os.fdopen(fd, "wb") as fh:
                async for chunk in request.stream():
                    offset += len(chunk)
                    if offset > total:
                        raise ValueError("plus d'octets qu'annoncé")
                    await asyncio.to_thread(fh.write, chunk)
            if offset < total:
                return JSONResponse({"ok": True, "received": offset}, headers=NO_STORE)
            part.rename(final)
            return JSONResponse({"ok": True, "path": str(final), "name": final.name, "size": total}, headers=NO_STORE)
        except ValueError as e:
            return jerr(400, str(e))
        except OSError as e:
            return jerr(507 if e.errno == 28 else 500, e.strerror or "écriture impossible")

    async def br_annotation(request: Request):
        """An annotated capture of the pane's browser, kept on the VM (0600) for the engine to read with its tools,
        like a photo sent on Telegram."""
        if g := gate(request):
            return g
        try:
            b = await _body(request, 24 << 20)
            data = str(b.get("png") or "")
            if data.startswith("data:image/png;base64,"):
                data = data.split(",", 1)[1]
            png = base64.b64decode(data, validate=True)
            if not png.startswith(b"\x89PNG"):
                return jerr(400, "image PNG attendue")
            d = auth.s.state / "web" / "annotations"
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
            f = d / f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}.png"
            fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(png)
            return JSONResponse({"ok": True, "path": str(f)}, headers=NO_STORE)
        except Exception as e:  # noqa: BLE001
            return jerr(400, str(e))

    return [Route("/tools/fs/list", fs_list_h, methods=["GET"]),
            Route("/tools/fs/read", fs_read_h, methods=["GET"]),
            Route("/tools/fs/raw", fs_raw_h, methods=["GET", "HEAD"]),
            WebSocketRoute("/tools/term", term_ws),
            Route("/tools/browser/state", br_state, methods=["GET"]),
            Route("/tools/browser/tab", br_tab, methods=["POST"]),
            Route("/tools/browser/nav", br_nav, methods=["POST"]),
            Route("/tools/upload", upload, methods=["POST"]),
            Route("/tools/browser/annotation", br_annotation, methods=["POST"]),
            Route("/tools/browser/shot", br_shot, methods=["GET"]),
            Route("/tools/browser/act", br_act, methods=["POST"])]
