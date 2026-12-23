"""Dot — the owner's persistent ChatGPT agent (chatgpt.com/dots/…), used from Walter's doors (owner 2026-12-14).

Dot is a messaging room, not a request/answer chat: the owner and Dot exchange messages in one permanent room, Dot
posts several messages while it works (sometimes minutes later) and asks approvals (« Allow once / for this session /
Always allow / Deny ») before some tools. Probed 14/12:
  - read  = JSON API of the owner's logged-in session: GET /backend-api/tbo (the dot, its `messaging_room_id`),
            GET /backend-api/messaging/rooms/<room>/messages?limit=N[&before=<id>] (latest N, oldest first);
  - send  = only the page can (POST …/messages carries an OpenAI-Sentinel-Token the page computes): the text is pasted
            in the Dot page's composer and sent with Enter, then confirmed in the API;
  - approve = the approval's own button in the Dot page (the page does what its click does).
Reads run in the session's light tab (conversation._entity_tab, chatgpt.com/robots.txt); sends and approvals in one
Dot tab, closed after DOT_IDLE_S without use. Never raises: every call answers {ok, error?, …}.
"""
from __future__ import annotations

import base64
import json
import re
import time
import urllib.parse
import urllib.request
from typing import Any

from conversation import (CHUNK_BYTES, ConversationError, Engine, TabGone, _entity_tab, _entity_tab_path, _flock, _j,
                          _load, _save, _state_dir)

ORIGIN = "https://chatgpt.com"
DOT_IDLE_S = 900
COMPOSER_WAIT_S = 30
FILL_SETTLE_S = 15
DRAFT_WINDOW_S = 10
INFO_TTL_S = 6 * 3600
MAX_FILE = 15 * 1024 * 1024

_API_JS = r"""
async (a) => {
  const W = window.__wcEnt = window.__wcEnt || { conv: {} };
  const tok = async (force) => {
    if (!force && W.tok && Date.now() - W.tokAt < 20 * 60e3) return W.tok;
    const j = await (await fetch('/api/auth/session', { credentials: 'include' })).json();
    W.tok = j && j.accessToken; W.tokAt = Date.now(); return W.tok;
  };
  for (const force of [false, true]) {
    const t = await tok(force); if (!t) return { status: 401 };
    const r = await fetch(a.path, { credentials: 'include', headers: { 'Authorization': 'Bearer ' + t } });
    if (r.status === 401 && !force) continue;
    if (a.bytes) {
      if (!r.ok) return { status: r.status };
      const b = new Uint8Array(await r.arrayBuffer());
      if (b.length > a.max) return { status: 413 };
      let s = ''; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768));
      return { status: r.status, mime: r.headers.get('content-type') || '', b64: btoa(s) };
    }
    return { status: r.status, text: (await r.text()).slice(0, 4000000) };
  }
}
"""

# the composer of the Dot page: paste (what ProseMirror understands), else insertText; then what it holds
_FILL_JS = r"""
(a) => {
  const ed = document.querySelector('div[data-virtualkeyboard="true"]') || document.querySelector('[contenteditable="true"]');
  if (!ed) return { ok: false, error: 'no_composer' };
  ed.focus();
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  if (norm(ed.innerText)) { document.execCommand('selectAll', false); document.execCommand('delete', false); }
  try {
    const dt = new DataTransfer(); dt.setData('text/plain', a.text);
    ed.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
  } catch (e) { }
  if (norm(ed.innerText) !== norm(a.text)) {
    document.execCommand('selectAll', false); document.execCommand('delete', false);
    document.execCommand('insertText', false, a.text);
  }
  return { ok: norm(ed.innerText) === norm(a.text), have: norm(ed.innerText).slice(0, 80) };
}
"""

_CLEAR_JS = r"""
(() => { const ed = document.querySelector('div[data-virtualkeyboard="true"]') || document.querySelector('[contenteditable="true"]');
  if (!ed) return false; ed.focus(); document.execCommand('selectAll', false); document.execCommand('delete', false); return true; })()
"""
_READ_JS = r"""
(() => { const ed = document.querySelector('div[data-virtualkeyboard="true"]') || document.querySelector('[contenteditable="true"]');
  return ed ? ed.innerText : ''; })()
"""

# the approval's buttons in its message row; a label of the page (English UI of the engine's browser)
_CLICK_JS = r"""
async (a) => {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const find = () => [...document.querySelectorAll('article[data-message-id]')].find((e) => e.getAttribute('data-message-id') === a.id);
  let row = find();
  for (let i = 0; i < 20 && !row; i++) {
    const sc = [...document.querySelectorAll('*')].filter((e) => e.scrollHeight > e.clientHeight + 50 && /(auto|scroll)/.test(getComputedStyle(e).overflowY));
    for (const s of sc) s.scrollTop = s.scrollHeight;
    await sleep(250); row = find();
  }
  if (!row) return { ok: false, error: 'approval_not_on_page' };
  row.scrollIntoView({ block: 'center' });
  const btn = (labels, root) => [...(root || row).querySelectorAll('button,[role=menuitem],[role=option]')]
    .find((b) => labels.some((l) => (b.innerText || b.getAttribute('aria-label') || '').trim().toLowerCase() === l));
  let b = btn(a.labels);
  if (!b && a.menu) {                       // « for this session » may sit in the split button's menu
    const more = [...row.querySelectorAll('button')].find((x) => /more|options|chevron|▾/i.test((x.getAttribute('aria-label') || '') + x.innerText));
    if (more) { more.click(); await sleep(300); b = btn(a.labels, document); }
  }
  if (!b) return { ok: false, error: 'button_not_found', have: [...row.querySelectorAll('button')].map((x) => (x.innerText || x.getAttribute('aria-label') || '').trim()).slice(0, 12) };
  if (b.disabled) return { ok: false, error: 'already_answered' };
  b.click();
  if (a.confirm) {                          // « Always allow this tool? » asks once more
    await sleep(400);
    const c = [...document.querySelectorAll('[role=dialog] button, [role=alertdialog] button')]
      .find((x) => /^(always allow|allow|confirm|continue)$/i.test((x.innerText || '').trim()));
    if (c) c.click();
  }
  return { ok: true };
}
"""

DECISIONS = {   # Portal decision → the page's labels
    "allow_once": {"labels": ["allow once", "allow"], "menu": False},
    "allow_session": {"labels": ["allow for this session", "allow this tool for this conversation"], "menu": True},
    "always_allow": {"labels": ["always allow"], "menu": False, "confirm": True},
    "deny": {"labels": ["deny", "decline", "reject"], "menu": False},
}


def _engine(session: str) -> Engine:
    return Engine("chromium", session)


def _api(session: str, path: str, *, raw: bool = False, timeout: float = 30) -> dict[str, Any]:
    engine = _engine(session)
    expr = "(" + _API_JS.strip() + ")(" + _j({"path": path, "bytes": raw, "max": MAX_FILE}) + ")"
    try:
        tab = _entity_tab(engine, session, ORIGIN)
        try:
            got = engine.evaluate(tab, expr, timeout=timeout)
        except TabGone:
            _save(_entity_tab_path(session), {})
            tab = _entity_tab(engine, session, ORIGIN)
            got = engine.evaluate(tab, expr, timeout=timeout)
    except ConversationError as exc:
        return {"ok": False, "error": str(exc)[:300]}
    if not isinstance(got, dict):
        return {"ok": False, "error": "no_result"}
    if got.get("status") != 200:
        return {"ok": False, "error": f"service_http_{got.get('status')}"}
    if raw:
        return {"ok": True, "mime": got.get("mime") or "", "data": base64.b64decode(got.get("b64") or "")}
    try:
        return {"ok": True, "json": json.loads(got.get("text") or "null")}
    except ValueError:
        return {"ok": False, "error": "bad_answer"}


def _info_path(session: str):
    folder = _state_dir() / "dot"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder / f"{re.sub(r'[^A-Za-z0-9._-]+', '_', session)[:100]}.json"


def info(session: str = "chatgpt", *, refresh: bool = False) -> dict[str, Any]:
    """The owner's dot: {ok, dot_id, room_id, name, url}. Cached INFO_TTL_S."""
    path = _info_path(session)
    st = _load(path)
    if not refresh and st.get("room_id") and time.time() - float(st.get("at") or 0) < INFO_TTL_S:
        return {"ok": True, **{k: st.get(k) for k in ("dot_id", "room_id", "name", "url")}}
    got = _api(session, "/backend-api/tbo")
    if not got["ok"]:
        return got
    items = [x for x in ((got["json"] or {}).get("items") or []) if isinstance(x, dict) and x.get("messaging_room_id")]
    if not items:
        return {"ok": False, "error": "no_dot"}
    d = items[0]
    out = {"dot_id": d["id"], "room_id": d["messaging_room_id"], "name": d.get("display_name") or "Dot",
           "url": f"{ORIGIN}/dots/{d['id']}"}
    _save(path, {**st, **out, "at": time.time()})
    return {"ok": True, **out}


def _action(a: dict[str, Any]) -> list[dict[str, Any]]:
    """One approval action of the service → the Portal's options (decision, label, style)."""
    t = a.get("type")
    if t == "always_allow":
        return [{"decision": "always_allow", "label": "Toujours autoriser", "style": "secondary"}]
    if t == "allow":
        out = [{"decision": "allow_once", "label": "Autoriser une fois", "style": "primary"}]
        if any(isinstance(o, dict) for o in a.get("split_action_options") or []):
            out.append({"decision": "allow_session", "label": "Pour cette session", "style": "secondary"})
        return out
    if t == "deny":
        return [{"decision": "deny", "label": "Refuser", "style": "danger"}]
    return []


def _message(m: dict[str, Any], owner_prefix: str = "user-") -> dict[str, Any]:
    c = m.get("content") or {}
    out: dict[str, Any] = {"id": m.get("id"), "at": m.get("created_at"), "updated": m.get("updated_at"),
                           "author": "owner" if str(m.get("account_user_id") or "").startswith(owner_prefix) else "dot",
                           "text": str(c.get("text") or ""), "deleted": bool(m.get("deleted_at")), "attachments": []}
    for a in c.get("attachments") or []:
        if not isinstance(a, dict):
            continue
        if a.get("type") == "call":          # a voice call with Dot (18/12): the service writes its summary in the
            t = out["text"].strip()          # owner's name, first as a short waiting text (« Summarizing your call… »)
            out["call"] = {"seconds": round(float(a.get("duration_ms") or 0) / 1000), "outcome": a.get("outcome"),
                           "pending": not t or (len(t) <= 60 and t.endswith(("…", "...")))}
        elif a.get("type") == "link" and a.get("url"):
            out["attachments"].append({"kind": "link", "url": a["url"], "title": a.get("title") or a["url"],
                                       "thumbnail": a.get("thumbnail_url")})
        elif isinstance(a.get("file"), dict):
            f = a["file"]
            out["attachments"].append({"kind": "file", "file_id": f.get("file_id") or a.get("file_id"),
                                       "name": f.get("name") or "fichier", "mime": f.get("mime_type") or "",
                                       "url": f.get("download_url")})
    rt = m.get("reply_to")                       # a reply to one message of the room (16/12): what it answers
    if isinstance(rt, dict):
        pm = rt.get("message") if isinstance(rt.get("message"), dict) else {}
        out["reply_to"] = {"id": rt.get("message_id") or pm.get("id"),
                           "author": "owner" if str(pm.get("account_user_id") or "").startswith(owner_prefix) else "dot",
                           "text": str((pm.get("content") or {}).get("text") or pm.get("preview") or "")[:400]}
    picker = (m.get("message_metadata") or {}).get("option_picker")   # Dot's numbered choices (16/12)
    if isinstance(picker, dict) and isinstance(picker.get("options"), list):
        out["choices"] = [str(o)[:300] for o in picker["options"] if isinstance(o, (str, int, float))][:8]
    el = c.get("elicitation")
    if isinstance(el, dict):
        p = el.get("params") or {}
        meta = p.get("_meta") or {}
        opts = [o for a in p.get("actions") or [] if isinstance(a, dict) for o in _action(a)]
        resp = el.get("tool_approval_response") or {}
        out["approval"] = {"status": el.get("status"), "message": str(p.get("message") or ""),
                           "tool": meta.get("tool_title") or meta.get("tool_name") or "outil",
                           "connector": meta.get("connector_name"), "origin": meta.get("origin"),
                           "options": opts or [{"decision": "allow_once", "label": "Autoriser une fois", "style": "primary"},
                                               {"decision": "deny", "label": "Refuser", "style": "danger"}],
                           "answered": bool(resp) or el.get("status") not in (None, "pending", "requested", "open"),
                           "response": {k: resp.get(k) for k in ("action", "persist") if resp.get(k)} or None}
    return out


def messages(session: str = "chatgpt", *, limit: int = 30, before: str | None = None) -> dict[str, Any]:
    """The room's latest messages (oldest first), normalized: {ok, room_id, messages:[{id, at, updated, author
    owner|dot, text (Markdown), attachments[{kind file|link…}], approval?{status, message, tool, options[], answered}}]}."""
    inf = info(session)
    if not inf.get("ok"):
        return inf
    # the service refuses limit > 30 (422) and reads `before` only with its « ~ » encoded (16/12)
    q = f"?limit={max(1, min(int(limit), 30))}" + (f"&before={urllib.parse.quote(before, safe='')}" if before else "")
    got = _api(session, f"/backend-api/messaging/rooms/{inf['room_id']}/messages{q}")
    if not got["ok"]:
        if got.get("error") == "service_http_404":
            info(session, refresh=True)
        return got
    items = [x for x in ((got["json"] or {}).get("items") or []) if isinstance(x, dict)]
    _prune_dot_tab(session)
    return {"ok": True, "room_id": inf["room_id"], "dot_url": inf["url"], "messages": [_message(m) for m in items]}


def file(session: str, url: str) -> dict[str, Any]:
    """An attachment's bytes: {ok, mime, data}. chatgpt.com paths through the logged-in session; the service's signed
    storage links (oaiusercontent) directly."""
    from urllib.parse import urlsplit
    u = urlsplit(url or "")
    if u.scheme != "https":
        return {"ok": False, "error": "bad_url"}
    if u.netloc == "chatgpt.com":
        return _api(session, u.path + (f"?{u.query}" if u.query else ""), raw=True, timeout=60)
    if not u.netloc.endswith(".oaiusercontent.com"):
        return {"ok": False, "error": "foreign_url"}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
            data = r.read(MAX_FILE + 1)
            if len(data) > MAX_FILE:
                return {"ok": False, "error": "too_large"}
            return {"ok": True, "mime": r.headers.get("content-type") or "", "data": data}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": type(exc).__name__}


# ── the Dot page (sends, approvals) ──
def _dot_tab_path(session: str):
    folder = _state_dir() / "dot"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder / f"{re.sub(r'[^A-Za-z0-9._-]+', '_', session)[:100]}.tab.json"


def _dot_tab(engine: Engine, session: str, url: str, *, fresh: bool = False) -> str:
    """The Dot page, its composer drawn. ``fresh`` = reopen it; a kept page that lost its composer is reopened (17/12)."""
    path = _dot_tab_path(session)
    for _ in range(2):
        with _flock(path.with_suffix(".lock")):
            st = _load(path)
            tab, kept = st.get("tab"), False
            if tab and not fresh:
                try:
                    kept = str(engine.evaluate(tab, "location.href", timeout=10) or "").startswith(url)
                except ConversationError:
                    kept = False
            if kept:
                _save(path, {**st, "used_at": time.time()})
            else:
                if tab:
                    engine.close_tab(tab)
                tab = engine.new_tab()
                engine.navigate(tab, url)
                _save(path, {"tab": tab, "used_at": time.time()})
        if _composer(engine, tab, COMPOSER_WAIT_S if not kept else 5):
            if not kept:
                _settle_draft(engine, tab)
            return tab                       # the app draws its composer a while after load (12-25 s seen 17/12)
        if not kept:
            return tab
        fresh = True
    return tab


def _settle_draft(engine: Engine, tab: str, window_s: float = DRAFT_WINDOW_S) -> None:
    """A reopened page gives back the text of a page closed with it (and a file) ~2 s after its composer, and takes it
    away a few seconds later (17/12: an old draft went out glued to his message). Let that pass, then empty it."""
    end = time.time() + window_s
    while time.time() < end:
        time.sleep(0.5)
    try:
        if re.sub(r"\s+", "", str(engine.evaluate(tab, _READ_JS, timeout=10) or "")):
            engine.evaluate(tab, _CLEAR_JS, timeout=10)
    except ConversationError:
        pass


def _composer(engine: Engine, tab: str, wait_s: float) -> bool:
    end = time.time() + wait_s
    while True:
        try:
            if engine.evaluate(tab, "!!document.querySelector('div[data-virtualkeyboard=\"true\"],[contenteditable=\"true\"]')",
                               timeout=10):
                return True
        except TabGone:
            return False
        except ConversationError:
            pass
        if time.time() >= end:
            return False
        time.sleep(0.5)


def _fill(engine: Engine, tab: str, text: str) -> dict[str, Any]:
    """Put ``text`` in the composer: paste / insertText, else real key strokes (one-line text only: a newline typed
    would send). {ok, have|error}."""
    end = time.time() + FILL_SETTLE_S      # a fresh page draws its composer ~4 s before it takes text (17/12)
    while True:
        got = engine.evaluate(tab, "(" + _FILL_JS.strip() + ")(" + _j({"text": text}) + ")", timeout=20)
        got = got if isinstance(got, dict) else {"ok": False, "error": "no_result"}
        if got.get("ok") or got.get("error") == "no_composer" or time.time() >= end:
            break
        time.sleep(1)
    if got.get("ok") or got.get("error") == "no_composer" or "\n" in text:
        return got
    engine.evaluate(tab, _CLEAR_JS, timeout=10)
    engine.type_fast(tab, text)
    have = str(engine.evaluate(tab, _READ_JS, timeout=10) or "")
    norm = lambda s: re.sub(r"\s+", " ", s or "").strip()  # noqa: E731
    return {"ok": norm(have) == norm(text), "have": norm(have)[:80], "via": "keys"}


def _drop_tab(engine: Engine, session: str) -> None:
    """Close the Dot page (its half-made message with it); the next use opens a new one."""
    path = _dot_tab_path(session)
    tab = _load(path).get("tab")
    if tab:
        try:                                  # emptied first: ChatGPT keeps a closed page's text as its draft and
            engine.evaluate(tab, _CLEAR_JS, timeout=10)     # gives it back to the next message (17/12)
            time.sleep(0.8)
        except ConversationError:
            pass
        engine.close_tab(tab)
    _save(path, {})


def _prune_dot_tab(session: str, idle_s: float = DOT_IDLE_S) -> None:
    path = _dot_tab_path(session)
    st = _load(path)
    if st.get("tab") and time.time() - float(st.get("used_at") or 0) > idle_s:
        _drop_tab(_engine(session), session)


# his files on the Dot page's own file input (one, multiple, any type — seen 17/12). Ready = the composer's send button
# enabled again with no progress bar inside the composer: the room's history keeps « Chargement de l'image jointe » bars
# of its own images forever, so a page-wide busy test never ends there.
_ATTACH_JS = r"""
async (a) => {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const ed = document.querySelector('div[data-virtualkeyboard="true"]') || document.querySelector('[contenteditable="true"]');
  if (!ed) return { ok: false, reason: 'no_composer' };
  const findInp = () => [...document.querySelectorAll('input[type="file"]')].find((i) => !i.disabled && !i.hasAttribute('capture'));
  let inp = findInp();
  for (let i = 0; i < 60 && !inp; i++) { await sleep(250); inp = findInp(); }   // drawn after the composer
  if (!inp) return { ok: false, reason: 'attach_input_not_found' };
  const up = window.__wcDotUp || {};
  const fs = a.files.map((f) => { const s = atob(up[f.k] || ''); delete up[f.k]; const b = new Uint8Array(s.length);
    for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i); return new File([b], f.name, { type: f.mime }); });
  const label = (b) => (b.getAttribute('aria-label') || b.innerText || '').trim();
  const composer = () => {            // the box holding the editor, its send button and the file tiles (no <form> here)
    const e = document.querySelector('div[data-virtualkeyboard="true"]') || ed;
    let el = e;
    while (el && !el.querySelector('#composer-submit-button,button[data-testid="send-button"],button[aria-label="Envoyer"],button[aria-label="Send prompt"],button[aria-label="Send"]'))
      el = el.parentElement;
    return el ? (el.parentElement || el) : null;
  };
  const send = (root) => [...root.querySelectorAll('button')].find((b) => vis(b) && (b.id === 'composer-submit-button'
    || b.getAttribute('data-testid') === 'send-button' || /^(envoyer|send|send prompt)$/i.test(label(b))));
  const drop = () => {                 // a page still settling ignores the first drop: dropped again (17/12)
    const i = findInp() || inp, dt = new DataTransfer(); for (const f of fs) dt.items.add(f);
    try { i.value = ''; } catch (e) { }
    i.files = dt.files;
    i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true }));
  };
  drop();
  const t0 = Date.now(); let okSince = 0, why = 'no_composer', drops = 1, last = Date.now(), anyTile = false;
  while (Date.now() - t0 < a.ms) {
    await sleep(250);
    const root = composer(); if (!root) { okSince = 0; continue; }
    const b = send(root), names = new Set([...root.querySelectorAll('button')].filter(vis).map(label));
    const named = fs.filter((f) => names.has(f.name)).length;
    anyTile = anyTile || named > 0 || [...root.querySelectorAll('img')].some(vis);
    if (!anyTile && drops < 4 && Date.now() - last > 4000) { drop(); drops++; last = Date.now(); }
    const tiles = named === fs.length || (anyTile && Date.now() - t0 > 6000);      // a tile may name it otherwise
    const busy = [...root.querySelectorAll('[role="progressbar"],[aria-busy="true"]')].some(vis);
    const retry = [...root.querySelectorAll('button')].find((x) => vis(x) && /^(réessayer|retry|try again)$/i.test(label(x)));
    if (retry && !busy && Date.now() - t0 > 1500) {   // the page refused a file (its rules, its size…): say why, now
      const said = (retry.closest('div') && retry.closest('div').parentElement || root).innerText.split('\n')
        .map((x) => x.trim()).find((x) => x && !/^(réessayer|retry|try again)$/i.test(x)) || '';
      return { ok: false, reason: 'file_refused: ' + said.slice(0, 160) };
    }
    why = !b ? 'no_send_button' : b.disabled ? 'send_disabled' : busy ? 'uploading' : !tiles ? 'no_tile' : '';
    okSince = !why ? (okSince || Date.now()) : 0;
    if (okSince && Date.now() - okSince >= 700) return { ok: true, ms: Date.now() - t0, drops };
  }
  return { ok: false, reason: 'attach_timeout:' + (anyTile ? why : 'no_tile') };
}
"""


_SEND_JS = r"""
(() => { const ed = document.querySelector('div[data-virtualkeyboard="true"]'); let el = ed;
  const sel = '#composer-submit-button,button[data-testid="send-button"],button[aria-label="Envoyer"],button[aria-label="Send prompt"],button[aria-label="Send"]';
  while (el && !el.querySelector(sel)) el = el.parentElement;
  const b = el && el.querySelector(sel); if (!b || b.disabled) return false; b.click(); return true; })()
"""


def _attach(engine: Engine, tab: str, files: list[str]) -> dict[str, Any]:
    """His files on the Dot page, uploaded by the page itself; returns once it is ready to send them."""
    import mimetypes
    from pathlib import Path
    specs = []
    for n, path in enumerate(files):
        data = Path(path).read_bytes()
        if len(data) > 50 * 1024 * 1024:
            raise ConversationError(f"attachment_too_large: {Path(path).name}")
        key = f"f{n}-{int(time.time() * 1000)}"
        b64 = base64.b64encode(data).decode()
        for off in range(0, len(b64), CHUNK_BYTES):
            engine.evaluate(tab, "((k,c)=>{const u=window.__wcDotUp=window.__wcDotUp||{};u[k]=(u[k]||'')+c;return u[k].length})("
                            + _j(key) + "," + _j(b64[off:off + CHUNK_BYTES]) + ")", timeout=60)
        specs.append({"k": key, "name": Path(path).name, "mime": mimetypes.guess_type(path)[0] or "application/octet-stream"})
    out = engine.evaluate(tab, "(" + _ATTACH_JS.strip() + ")(" + _j({"files": specs, "ms": 120000}) + ")", timeout=140)
    if not (isinstance(out, dict) and out.get("ok")):
        raise ConversationError((out or {}).get("reason") or "attach_failed" if isinstance(out, dict) else "attach_failed")
    return out


def send(session: str, text: str, *, files: list[str] | None = None, confirm_s: float = 20) -> dict[str, Any]:
    """Send ``text`` and local ``files`` to Dot as the owner, from the Dot page (files through its own file input, as
    his « + » does, 17/12); confirmed when the room shows it: {ok, message_id}."""
    text, files = (text or "").strip(), [f for f in (files or []) if f]
    if not text and not files:
        return {"ok": False, "error": "empty"}
    inf = info(session)
    if not inf.get("ok"):
        return inf
    engine = _engine(session)
    norm = lambda s: re.sub(r"\s+", " ", s or "").strip()  # noqa: E731
    before = messages(session, limit=5)
    known = {m["id"] for m in before.get("messages") or []}
    try:
        filled: dict[str, Any] = {"ok": True}
        for attempt in range(2):              # a page that would not take the text is reopened once
            tab = _dot_tab(engine, session, inf["url"], fresh=attempt > 0)
            filled = _fill(engine, tab, text) if text else {"ok": True}   # its settle wait = the page is ready
            if filled.get("ok") and files:    # then his files, uploaded by the page; ready when its tiles are
                _attach(engine, tab, files)
                if text and norm(str(engine.evaluate(tab, _READ_JS, timeout=10) or "")) != norm(text):
                    filled = _fill(engine, tab, text)
            if filled.get("ok"):
                break
        else:
            _drop_tab(engine, session)        # never leave a half-made message (files) in the kept page
            why = filled.get("error") or "text_differs"
            return {"ok": False, "error": f"input_not_filled ({why})", "detail": filled}
        if text:
            for _ in range(3):                # a reopened page gives back an old draft a moment later (17/12)
                time.sleep(1.2)
                have = norm(str(engine.evaluate(tab, _READ_JS, timeout=10) or ""))
                if have == norm(text):
                    break
                _fill(engine, tab, text)
            else:
                _drop_tab(engine, session)
                return {"ok": False, "error": "input_changed", "detail": {"have": have[:80]}}
            engine.press(tab, "Enter")
        else:                                 # files alone: no old draft goes with them
            time.sleep(1.2)
            if norm(str(engine.evaluate(tab, _READ_JS, timeout=10) or "")):
                engine.evaluate(tab, _CLEAR_JS, timeout=10)
        if not text and not engine.evaluate(tab, _SEND_JS, timeout=10):   # files alone: the page's own send button
            _drop_tab(engine, session)
            return {"ok": False, "error": "send_button_not_found"}
    except ConversationError as exc:
        _drop_tab(engine, session)
        return {"ok": False, "error": str(exc)[:300]}
    end = time.time() + confirm_s + 10 * bool(files)
    while time.time() < end:
        time.sleep(0.7)
        got = messages(session, limit=8)
        for m in got.get("messages") or []:
            if m["id"] in known or m["author"] != "owner":
                continue
            if norm(m["text"]) == norm(text):
                return {"ok": True, "message_id": m["id"]}
    return {"ok": False, "error": "not_confirmed"}


def answer(session: str, message_id: str, decision: str) -> dict[str, Any]:
    """Answer one of Dot's approvals as its button in the Dot page does: {ok, status}."""
    spec = DECISIONS.get(decision)
    if spec is None:
        return {"ok": False, "error": "invalid_decision"}
    inf = info(session)
    if not inf.get("ok"):
        return inf
    engine = _engine(session)
    try:
        tab = _dot_tab(engine, session, inf["url"])
        got = engine.evaluate(tab, "(" + _CLICK_JS.strip() + ")(" + _j({"id": message_id, **spec}) + ")", timeout=30)
    except ConversationError as exc:
        _save(_dot_tab_path(session), {})
        return {"ok": False, "error": str(exc)[:300]}
    if not (isinstance(got, dict) and got.get("ok")):
        return {"ok": False, **(got if isinstance(got, dict) else {"error": "no_result"})}
    for _ in range(12):
        time.sleep(0.5)
        for m in messages(session, limit=30).get("messages") or []:
            if m["id"] == message_id and (m.get("approval") or {}).get("answered"):
                return {"ok": True, "status": m["approval"]["status"], "response": m["approval"]["response"]}
    return {"ok": True, "status": "clicked"}

