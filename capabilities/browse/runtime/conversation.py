"""Conversational capabilities: send a message to a web chat interface and return its reply.

A conversational recipe is an ordinary capability of the ProfileIndex registry whose
``implementation.kind`` is ``"conversation"`` (no second registry). It names, with
structural selectors (never coordinates):

    start_url   page that opens a new conversation
    engine      camoufox | chromium (same engine API, same exit rules)
    site        optional browser_sites name: owner login injected on (re)creation of the tab
    input       where the message goes          submit  {"key": "Enter"} or {"selector": css}
    user        the user's turns                reply   the service's turns
    busy        element visible while generating (null = end by quiescence)
    error       element whose appearance after submit means the service refused (default [role=alert])
    settle_ms / quiet_ms / timeout_s
  optional controls (declared once per site, data like the rest):
    model       {open, option, effort, effort_attr}: model picker. Used only when a call names a model;
                otherwise the model already selected in the service is kept, nothing is clicked
    attach      file input for attachments (default: the page's most general input[type=file])
    download    control that downloads a file produced by the service, inside its reply

Attachments: bytes passed to the page in chunks, set on the file input (DataTransfer + change),
ready when the page's upload indicators (newly disabled buttons, progress bars) are gone.
Outputs: images (>= 128 px) and downloads that appear in the reply turn are read by the page
itself (blob/same-origin fetch, the page's own download intercepted, never saved by the browser)
and written under state/browse/conversations/files/ (0600, kept 7 days).

Nominal path of a validated recipe = no LLM, no subprocess besides the clipboard, direct
HTTP to the engine:
    per-conversation lock → idempotency (request_id) → reuse the tab (2 ms check; recreated
    and pointed back at the conversation URL if the engine session expired) → real Ctrl+V
    paste under a clipboard lock (previous clipboard restored) → in-page MutationObserver
    armed BEFORE submit → submit → await the observer (event driven, no polling) → reply =
    the first service turn after the echo of this exact message.

Discovery (no recipe) and repair (recipe no longer matches) use deterministic DOM heuristics
recorded by the same observer, then ``register_capability`` / ``bump_capability_version``.
A message is never submitted twice for one request_id: a retry after a submit resumes
waiting on the page instead of sending again.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

from profile_index import ProfileIndex
from walter_paths import state_home

ENGINES = {
    "camoufox": os.environ.get("WALTER_CAMOUFOX_URL", "http://127.0.0.1:9377"),
    "chromium": os.environ.get("WALTER_CHROMIUM_URL", "http://127.0.0.1:9378"),
}
DISPLAY = os.environ.get("WALTER_BROWSE_DISPLAY", ":101")  # X display of the engines (their units)
CHUNK_S = 45          # one awaited evaluate stays well under the engine's HTTP timeouts
LIVE_S = 0.7          # with a live caller: how often the reply being written is read
KEEP_REQUESTS = 20    # idempotency log per conversation
DEFAULTS = {"engine": "camoufox", "submit": {"key": "Enter"}, "busy": None, "error": '[role="alert"]',
            "settle_ms": 150, "quiet_ms": 2000, "timeout_s": 180}
RECIPE_KEYS = ("kind", "engine", "start_url", "submit", "error", "settle_ms", "quiet_ms", "timeout_s",
               "model", "attach", "download")          # kept as they are by discovery/repair
CHUNK_BYTES = 3 * 1024 * 1024    # per evaluate: base64 stays under the engine's 5 MB request body
MAX_FILE = 50 * 1024 * 1024      # attachment / output (Telegram bots cannot send more)
KEEP_FILES_S = 7 * 86400


class ConversationError(RuntimeError):
    pass


class TabGone(ConversationError):
    pass


# --------------------------------------------------------------------------- engine (HTTP)

class Engine:
    """Direct HTTP to the engine (camoufox-max / cloakbrowser-max), no CLI process."""

    def __init__(self, name: str, user: str) -> None:
        if name not in ENGINES:
            raise ConversationError(f"unknown engine {name!r}")
        self.name, self.base, self.user = name, ENGINES[name], user

    def call(self, path: str, body: Mapping[str, Any] | None = None, *, timeout: float = 30) -> dict[str, Any]:
        data = json.dumps({"userId": self.user, **(body or {})}).encode()
        req = urllib.request.Request(self.base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:300].decode("utf-8", "replace")
            if exc.code == 404:
                raise TabGone(detail) from None
            raise ConversationError(f"engine {path} HTTP {exc.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ConversationError(f"engine {path} unreachable: {exc}") from None

    def close_tab(self, tab: str) -> None:
        with contextlib.suppress(ConversationError):
            self.call("/tab/close", {"tabId": tab}, timeout=10)

    def new_tab(self) -> str:
        return self.call("/tab/new", {})["tabId"]

    def navigate(self, tab: str, url: str) -> None:
        self.call("/tab/navigate", {"tabId": tab, "url": url}, timeout=60)

    def evaluate(self, tab: str, expression: str, *, timeout: float = 30) -> Any:
        return self.call("/tab/evaluate", {"tabId": tab, "expression": expression}, timeout=timeout).get("result")

    def press(self, tab: str, key: str) -> None:
        self.call("/tab/keyboard-press", {"tabId": tab, "key": key})

    def type_fast(self, tab: str, text: str) -> None:
        self.call("/tab/keyboard-type", {"tabId": tab, "text": text, "delay": 0}, timeout=60)


# --------------------------------------------------------------------------- in-page library

# Installed once per page (idempotent); every call is one evaluate. Promises are awaited by
# the engine, so waiting is a MutationObserver resolving a promise: no polling from Python.
_JS = r"""
(() => {
const V = 28;
if (window.__wc && window.__wc.v === V) return window.__wc;
const norm = s => (s || '').replace(/\s+/g, ' ').trim();
const vis = el => { if (!el || !el.isConnected) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
const text = el => el ? (el.innerText ?? el.textContent ?? '') : '';
const qa = sel => { if (!sel) return []; try { return Array.from(document.querySelectorAll(sel)); } catch (e) { return []; } };
const follows = (a, b) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
const stable = v => v && v.length <= 40 && !/\d|[:\s]|^_/.test(v);   // no index, id or framework key
const stableClass = c => /^[a-zA-Z][a-zA-Z_-]{1,30}$/.test(c) && !/^(css|sc|jsx|tw)-/.test(c);
function cands(el) {          // structural selectors for el, most specific first; never coordinates
  const out = [], tag = el.tagName.toLowerCase();
  if (el.id && stable(el.id)) out.push('#' + CSS.escape(el.id));
  const data = [...el.attributes].filter(a => a.name.startsWith('data-') && a.name !== 'data-ref');
  // attribute=value first (data-message-role="assistant"), bare attribute names after
  for (const a of data) if (stable(a.value)) out.push(`${tag}[${a.name}="${CSS.escape(a.value)}"]`);
  for (const a of data) out.push(`${tag}[${a.name}]`);
  const role = el.getAttribute('role');
  if (role) out.push(`${tag}[role="${role}"]` + (el.isContentEditable ? '[contenteditable="true"]' : ''));
  if (el.isContentEditable && !role) out.push(`${tag}[contenteditable="true"]`);
  for (const c of el.classList) if (stableClass(c)) out.push(`${tag}.${CSS.escape(c)}`);
  if (['textarea', 'main', 'article'].includes(tag)) out.push(tag);
  return out;
}
function findInput(sel) {
  let list = sel ? qa(sel) : qa('[contenteditable="true"][role="textbox"], textarea, [contenteditable="true"], input[type="text"], input:not([type])');
  list = list.filter(e => vis(e) && !e.disabled && !e.readOnly);
  if (!list.length) return null;
  if (sel) return list[list.length - 1];
  return list.sort((a, b) => b.getBoundingClientRect().bottom - a.getBoundingClientRect().bottom)[0];
}
function inputValue(el) { return el ? ('value' in el && el.tagName !== 'DIV' ? el.value : text(el)) : ''; }
// Resolves with fn()'s first truthy value, re-evaluated on DOM mutations (no polling), or null after ms.
const waitFor = (fn, ms) => new Promise(res => {
  const v0 = fn(); if (v0) return res(v0);
  const obs = new MutationObserver(() => { const v = fn(); if (v) { obs.disconnect(); clearTimeout(t); res(v); } });
  obs.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
  const t = setTimeout(() => { obs.disconnect(); res(fn() || null); }, ms);
});
const disabled = b => b.disabled || b.getAttribute('aria-disabled') === 'true';
const R = {};                 // per-request state
const wc = { v: V, R };
wc.prepare = (cfg) => {       // find + focus + select the input so the paste replaces it
  const el = findInput(cfg.input);
  if (!el) return { ok: false, reason: 'input_not_found' };
  el.focus();
  if ('select' in el && el.tagName !== 'DIV') el.select();
  else { const r = document.createRange(); r.selectNodeContents(el); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }
  let inputSel = cfg.input;
  if (!inputSel) inputSel = cands(el).find(s => findInput(s) === el) || null;
  return { ok: true, input: inputSel, href: location.href, users: qa(cfg.user).length, replies: qa(cfg.reply).length };
};
wc.inputText = (cfg) => norm(inputValue(findInput(cfg.input)));
wc.buttons = () => {          // attribute selectors of the visible buttons; the label too (a stop button often has only that)
  const s = new Set();
  for (const b of qa('button, [role="button"]')) if (vis(b)) {
    for (const c of cands(b)) if (c.includes('[')) s.add(c);
    const l = b.getAttribute('aria-label');
    if (l && l.length <= 40) s.add(`${b.tagName.toLowerCase()}[aria-label="${CSS.escape(l)}"]`);
  }
  return s; };
wc.arm = (id, cfg, msg, resume) => {    // install the observer BEFORE submit
  wc.forget(id);
  const st = R[id] = { id, cfg, msg: norm(msg), t0: performance.now(), submitAt: null, firstAt: null, doneAt: null,
    lastMut: performance.now(), added: [], echo: null, reply: null, mode: null, state: 'pending', resume: !!resume,
    oldUsers: new Set(qa(cfg.user)), before: wc.buttons(), during: null, input: findInput(cfg.input),
    oldImgs: new Set(qa('img')), oldDl: new Set(wc.dlControls(cfg)),
    errBefore: new Set(qa(cfg.error).filter(vis)), error: null };
  // the echo is a user element that did not exist at arm time, never found by counting: chat UIs unmount
  // old turns of long conversations (ChatGPT keeps ~7 mounted), so the count can stay the same after a send
  if (resume) { const u = qa(cfg.user); if (u.length) st.oldUsers.delete(u[u.length - 1]); }
  st.done = new Promise(res => { st.resolve = res; });
  const finish = (state) => { if (st.state !== 'pending') return; st.state = state; st.doneAt = performance.now(); st.obs.disconnect(); clearTimeout(st.timer); st.resolve(state); };
  st.finish = finish;
  const recipeEcho = () => {
    const users = qa(cfg.user);
    for (let i = users.length - 1; i >= 0; i--) { if (st.oldUsers.has(users[i])) continue; const t = norm(text(users[i])); if (t === st.msg || (st.msg.length > 60 && t.startsWith(st.msg.slice(0, 60)))) return users[i]; }
    return null;
  };
  const genericEcho = () => {
    let best = null;
    for (const root of st.added) {
      if (!root.isConnected || (st.input && (st.input.contains(root) || root.contains(st.input)))) continue;
      const w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT); let n = root;
      while (n) { if (norm(text(n)) === st.msg) best = n; n = w.nextNode(); }
      if (best) return best;
    }
    return null;
  };
  const genericReply = (echo) => {
    // The reply sits between the echo and the composer: page chrome below the composer (disclaimers,
    // footers re-rendered on the conversation view) is never a reply.
    const inp = findInput(cfg.input) || (st.input && st.input.isConnected ? st.input : null);
    const below = inp && follows(echo, inp);
    let best = null, len = 0;
    for (const el of st.added) {
      if (!el.isConnected || el.contains(echo) || echo.contains(el) || !follows(echo, el)) continue;
      if (inp && (inp.contains(el) || el.contains(inp))) continue;
      if (below && follows(inp, el)) continue;
      const l = norm(text(el)).length; if (l > len) { best = el; len = l; }
    }
    return best;
  };
  const check = () => {
    if (st.state !== 'pending') return;
    let echo = null, reply = null, mode = 'recipe';
    let mediaOnly = false;    // a reply made only of produced images (no text element)
    if (cfg.user && cfg.reply) {
      echo = recipeEcho();
      if (echo) reply = qa(cfg.reply).find(r => follows(echo, r) && !r.contains(echo)) || null;
      if (reply) st.replySeen = true;
      if (echo && (!reply || !norm(text(reply)))) mediaOnly = wc.media(st, echo).length > 0;
    }
    // The generic search is for a recipe the page no longer matches. Once the recipe's own reply element was seen in
    // this exchange, the recipe holds: a turn with no text and no image yet is still coming (2026-11-30: a ChatGPT
    // image is drawn after its empty reply element is gone; the generic search took the page's « ChatGPT peut faire
    // des erreurs » line, above the composer, for the reply and returned it without the image).
    const waiting = !!echo && !reply && !mediaOnly && st.replySeen;
    if (!echo || (!reply && !mediaOnly && !waiting)) { mode = 'generic'; echo = genericEcho(); reply = echo ? genericReply(echo) : null; }
    st.echo = echo; st.reply = reply; st.mode = mode;
    // an image finishing its load changes no DOM node: look again shortly rather than wait for the next mutation
    if (waiting) { clearTimeout(st.poll); st.poll = setTimeout(check, 1000); }
    const t = reply ? norm(text(reply)) : '';
    // first real content (a '…' placeholder is not a token)
    if (st.firstAt === null && (mediaOnly || /[\p{L}\p{N}]/u.test(t))) {
      st.firstAt = performance.now(); st.during = wc.buttons();
      st.earlyReply = wc.around(reply, echo); st.earlyUser = wc.around(echo, reply);   // selectors true DURING generation
    }
    if (st.cancel) return finish('cancelled');
    const err = qa(cfg.error).find(e => vis(e) && !st.errBefore.has(e) && norm(text(e)));
    if (err) { st.error = norm(text(err)).slice(0, 200); return finish('error'); }
    if (!t && !mediaOnly) return;
    // a reply that is only a progress line (« Thinking », « Recherche sur le web… ») is not an answer: 2026-11-29, a
    // generation cut on the service's side left « Thinking » alone and it was returned as the reply
    if (!mediaOnly && PROGRESS.test(t)) return;
    if (cfg.busy && qa(cfg.busy).some(vis)) { st.busySeen = true; return; }   // still generating
    // short settle only once the recipe's busy element was really seen this exchange; a busy selector
    // the site no longer matches (update, other locale) falls back to quiescence instead of cutting the reply
    const wait = (mode === 'recipe' && cfg.busy && st.busySeen) ? cfg.settle_ms : cfg.quiet_ms;
    clearTimeout(st.timer);
    st.timer = setTimeout(() => { if (performance.now() - st.lastMut >= wait - 5) finish('done'); else check(); }, Math.max(0, wait - (performance.now() - st.lastMut)));
  };
  st.check = check;
  st.obs = new MutationObserver(muts => {
    let content = false;
    for (const m of muts) {
      if (m.type !== 'attributes') content = true;
      for (const n of m.addedNodes) if (n.nodeType === 1) { if (st.added.length < 3000) st.added.push(n); }
    }
    if (content) st.lastMut = performance.now();
    check();
  });
  st.obs.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'disabled', 'aria-busy', 'data-state'] });
  if (resume) {               // resuming after a submit: the echo is already on the page
    const all = Array.from(document.body.querySelectorAll('*'));
    st.added = all.filter(e => e.children.length < 50).slice(-3000);
  }
  check();
  return { armed: true, oldUsers: st.oldUsers.size };
};
const PROGRESS = /^(thinking|thought for|réflexion|réfléchi|pensée|searching|recherche (sur|en|dans)|analy[sz]ing|reading|browsing|looking)[^\n]{0,40}$/i;
wc.submitted = (id) => { const st = R[id]; if (st) st.submitAt = performance.now(); return true; };
wc.wait = (id, ms) => {
  const st = R[id]; if (!st) return { state: 'unknown' };
  return Promise.race([st.done, new Promise(r => setTimeout(() => r('pending'), ms))]).then(() => wc.status(id));
};
// The reply as shown at the end: every reply element between the echo and the next user turn that is still
// displayed, in order (a tool-using turn shows a progress message first, collapsed once the answer is written in
// a second element — real ChatGPT, 2026-11-08); an element inside another candidate counts once.
wc.replyText = (st) => {
  const own = st.reply ? text(st.reply).trim() : '';
  if (st.mode !== 'recipe' || !st.echo || !st.echo.isConnected || !st.cfg.reply) return own;
  const next = qa(st.cfg.user).find(u => u !== st.echo && follows(st.echo, u) && !st.echo.contains(u));
  let rs = qa(st.cfg.reply).filter(r => follows(st.echo, r) && !r.contains(st.echo) && (!next || follows(r, next)));
  rs = rs.filter(r => !rs.some(o => o !== r && o.contains(r)));
  const shown = rs.filter(vis);
  const parts = (shown.length ? shown : rs).map(r => text(r).trim()).filter(Boolean);
  return parts.length ? parts.join('\n\n') : own;
};
// The same reply as Markdown (owner 2026-11-29: the Portal shows ChatGPT's format — headings, lists, tables, code,
// links, images). Images keep their page source; the caller maps them to the files read by wc.outputs.
const SHOT_SEL = '[data-testid*="map-widget"], [data-testid*="chart-widget"], [data-testid*="chart-container"]';
const MD_SKIP = 'button,svg,style,script,noscript,[aria-hidden="true"],[role="tooltip"],[data-state="closed"] [role="menu"]';
wc.md = (root) => {
  const hidden = (n) => { const cs = getComputedStyle(n); return cs.display === 'none' || cs.visibility === 'hidden'; };
  const inl = (n) => {
    if (n.nodeType === 3) return n.nodeValue.replace(/\s+/g, ' ');
    if (n.nodeType !== 1 || n.matches(MD_SKIP) || hidden(n)) return '';
    const t = n.tagName, kids = () => [...n.childNodes].map(inl).join('');
    if (t === 'BR') return '  \n';
    if (t === 'IMG') { const src = n.currentSrc || n.src; return src ? `![${(n.alt || '').replace(/[\[\]]/g, '')}](${src})` : ''; }
    if (t === 'CODE') return '`' + n.textContent.replace(/`/g, '\u02cb') + '`';
    if (t === 'STRONG' || t === 'B') {
      const raw = kids(), k = raw.trim();
      return k ? `${/^\s/.test(raw) ? ' ' : ''}**${k}**${/\s$/.test(raw) ? ' ' : ''}` : '';
    }
    if (t === 'EM' || t === 'I') { const k = kids().trim(); return k ? `*${k}*` : ''; }
    if (t === 'DEL' || t === 'S') { const k = kids().trim(); return k ? `~~${k}~~` : ''; }
    if (t === 'A') { const k = kids().trim(), h = n.getAttribute('href') || '';
      return /^https?:/.test(h) ? (k && k !== h ? `[${k}](${h})` : h) : k; }
    if (t === 'SUP' && n.querySelector('a')) return '';
    if (n.getAttribute('role') === 'button' && n.querySelector('[data-pill]')) {   // a source pill (« Tourisme Bretagne +1 »): its name
      const parts = [...n.querySelectorAll('span')].filter(x => !x.querySelector('span')).map(x => x.textContent.trim()).filter(Boolean);
      const label = (parts.length ? parts.join(' ') : n.textContent).replace(/\s+/g, ' ').trim();
      return label && label.length <= 120 ? ` *(${label})*` : '';
    }
    return kids();
  };
  const blk = (n, depth) => {
    if (n.nodeType === 3) return n.nodeValue.trim() ? n.nodeValue.replace(/\s+/g, ' ') : '';
    if (n.nodeType !== 1 || n.matches(MD_SKIP) || (hidden(n) && !n.matches(SHOT_SEL))) return '';
    const t = n.tagName;
    if (n.matches(SHOT_SEL) || (t === 'CANVAS' && n.width >= 200 && n.height >= 120)) {   // a map or a chart: an image of it
      const k = (wc.shotEls = wc.shotEls || []).push(n) - 1;
      const alt = n.innerText ? n.innerText.split('\n').map(x => x.trim()).filter(x => x && !/^use .*(map|zoom)/i.test(x)).join(' ').slice(0, 200) : '';
      return `\n\n![${(alt || (/map/i.test(n.getAttribute('data-testid') || '') ? 'Carte' : 'Graphique')).replace(/[\[\]()]/g, '')}](wc-shot:${k})\n\n`;
    }
    if (/^H[1-6]$/.test(t)) return '\n\n' + '#'.repeat(+t[1]) + ' ' + inl(n).trim() + '\n\n';
    if (t === 'P') return '\n\n' + inl(n).trim() + '\n\n';
    if (t === 'HR') return '\n\n---\n\n';
    if (t === 'PRE') {
      const c = n.querySelector('code'), lang = ((c && c.className.match(/language-([\w+-]+)/)) || [])[1] || '';
      return '\n\n```' + lang + '\n' + (c || n).textContent.replace(/\n$/, '') + '\n```\n\n';
    }
    if (t === 'BLOCKQUOTE') return '\n\n' + kids(n, depth).trim().split('\n').map(l => '> ' + l).join('\n') + '\n\n';
    if (t === 'UL' || t === 'OL') {
      let i = +(n.getAttribute('start') || 1);
      const items = [...n.children].filter(c => c.tagName === 'LI').map(li => {
        const mark = t === 'OL' ? (i++) + '. ' : '- ', pad = '  '.repeat(depth);
        const body = kids(li, depth + 1).trim().replace(/\n{2,}/g, '\n');
        return pad + mark + body.split('\n').map((l, k) => k ? (/^\s*([-*]|\d+\.) /.test(l) ? l : pad + '  ' + l.trim()) : l).join('\n');
      });
      return '\n\n' + items.join('\n') + '\n\n';
    }
    if (t === 'TABLE') {
      const rows = [...n.querySelectorAll('tr')].map(tr => [...tr.children].map(c => inl(c).trim().replace(/\|/g, '\\|').replace(/\n/g, ' ')));
      if (!rows.length) return '';
      const w = Math.max(...rows.map(r => r.length)), line = r => '| ' + [...r, ...Array(w - r.length).fill('')].join(' | ') + ' |';
      return '\n\n' + [line(rows[0]), '|' + ' --- |'.repeat(w), ...rows.slice(1).map(line)].join('\n') + '\n\n';
    }
    if (t === 'IMG' || /^(SPAN|A|STRONG|B|EM|I|CODE|BR|DEL|S|SUP|SUB)$/.test(t)) return inl(n);
    return kids(n, depth);
  };
  const kids = (n, depth) => {
    let out = '', run = '';
    for (const c of n.childNodes) {
      const inline = c.nodeType === 3 || (c.nodeType === 1 && /^(SPAN|A|STRONG|B|EM|I|CODE|BR|DEL|S|SUP|SUB|IMG)$/.test(c.tagName));
      if (inline) run += inl(c); else { if (run.trim()) out += '\n\n' + run.trim() + '\n\n'; run = ''; out += blk(c, depth); }
    }
    if (run.trim()) out += (out ? '\n\n' : '') + run.trim();
    return out;
  };
  // « Source *(Source)* »: ChatGPT shows the source's name then its pill, keep the pill only
  return blk(root, 0).replace(/\*\*\*\*/g, '')
    .replace(/([^\n*()]+?)\s+\*\(\1((?: \+\d+)?)\)\*/g, '*($1$2)*')
    .replace(/[ \t]+\n/g, m => m.endsWith('  \n') ? m : '\n').replace(/\n{3,}/g, '\n\n').trim();
};
// the reply's elements, as replyText picks them
const replyEls = (st) => {
  if (st.mode !== 'recipe' || !st.echo || !st.echo.isConnected || !st.cfg.reply) return st.reply ? [st.reply] : [];
  const next = qa(st.cfg.user).find(u => u !== st.echo && follows(st.echo, u) && !st.echo.contains(u));
  let rs = qa(st.cfg.reply).filter(r => follows(st.echo, r) && !r.contains(st.echo) && (!next || follows(r, next)));
  rs = rs.filter(r => !rs.some(o => o !== r && o.contains(r)));
  const shown = rs.filter(vis);
  return shown.length ? shown : rs;
};
wc.replyMd = (id) => {
  const st = R[id]; if (!st) return null;
  wc.shotEls = [];
  const parts = replyEls(st).map(r => wc.md(r)).filter(Boolean);
  return parts.length ? parts.join('\n\n') : null;
};
// The reply as the service shows it (owner 2026-11-29, « regarde bien le retour dans le site et ce qu'on a dans le
// Portal, on est quand même loin »): its DOM frozen in an inert document (no script, no handler, no form), wrapped in
// empty copies of its ancestors (their classes carry the page's descendant rules, reset to plain blocks by the
// caller), with only the CSS rules that match it, taken under the dark theme. Images become wc-img:N (the caller
// reads them), the widgets of the last replyMd wc-shot:k (their screenshots), sprite icons are inlined, the fonts the
// kept rules name (math) embedded. Run after replyMd.
wc.snapshot = (id) => R[id] ? wc.snapshotOf(replyEls(R[id])) : null;
// The sources behind each citation pill, as its popover lists them (opened by the same pointer events as a click,
// closed after): site, title, summary; the link is the reply's own link to that site when it has one, else the site.
wc.pillSources = async (roots) => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const fire = (el) => { for (const t of ['pointerdown', 'pointerup']) el.dispatchEvent(new PointerEvent(t, { bubbles: true, pointerType: 'mouse', button: 0 })); el.click(); };
  const pills = roots.flatMap(r => [...r.querySelectorAll('[role="button"][data-d-component="popover-trigger"]')]).filter(p => p.querySelector('[data-pill]')).slice(0, 40);
  const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch (e) { return ''; } };
  const links = {};
  roots.forEach(r => r.querySelectorAll('a[href^="http"]').forEach(a => { const h = host(a.href); if (h && !links[h]) links[h] = a.href; }));
  const entries = [];
  for (const p of pills) {
    let got = [];
    try {
      const dialog = () => { const id = p.getAttribute('aria-controls'); return id ? document.getElementById(id) : null; };
      const opened = !dialog(); if (opened) fire(p);
      let items = [];
      for (let i = 0; i < 20; i++) {
        const d = dialog(); items = d ? [...d.querySelectorAll('button[aria-label^="Open"]')] : [];
        if (items.length && items.every(e => e.innerText.trim())) break;
        await sleep(100);
      }
      got = items.slice(0, 12).map(e => {
        const fav = (e.querySelector('img') || {}).src || '';
        let d = ''; try { d = host(new URL(fav).searchParams.get('domain') || ''); } catch (x) { }
        const t = e.innerText.split('\n').map(x => x.trim()).filter(Boolean).slice(0, 3).map(x => x.slice(0, 300));
        if (!t.length) t.push((e.getAttribute('aria-label') || '').replace(/^Open\s+/, ''));
        return { d, h: links[d] || (d ? 'https://' + d + '/' : ''), t };
      }).filter(x => x.t[0] || x.d);
      if (opened && dialog()) {
        for (const tg of [dialog(), document]) tg && tg.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        await sleep(120); if (dialog()) { fire(p); await sleep(120); }
      }
    } catch (e) { }
    entries.push(got);
  }
  return { pills, entries };
};
// The reply while it is written (owner 2026-11-29: « l'expérience de réponse continue »): its Markdown so far,
// without images (read as files at the end), or the progress line ChatGPT shows before it writes.
wc.live = (id) => {
  const st = R[id]; if (!st || !st.reply || !st.reply.isConnected) return null;
  const keep = wc.shotEls; wc.shotEls = [];
  try {
    const els = replyEls(st), t = els.map(e => norm(text(e))).join(' ').trim();
    if (!t || PROGRESS.test(t)) return { md: '', progress: t.slice(0, 80) };
    const md = els.map(r => wc.md(r)).filter(Boolean).join('\n\n');
    return { md: md.replace(/!\[[^\]]*\]\([^)]*\)/g, '').replace(/\n{3,}/g, '\n\n').trim() };
  } catch (e) { return null; } finally { wc.shotEls = keep; }
};
wc.snapshotOf = async (roots) => {
  if (!roots || !roots.length) return null;
  const H = document.documentElement, D = document.implementation.createHTMLDocument('');
  const abs = (u) => { try { return new URL(u, location.href).href; } catch (e) { return ''; } };
  // what the Portal makes interactive (owner 2026-11-29, « la carte n'est pas interactive, quand je clique sur les
  // images elles grossissent pas »): the places of each map, the sources behind each citation pill
  const maps = (wc.shotEls || []).map(w => [...w.querySelectorAll('[data-map-marker-latitude]')].slice(0, 60).map(m => ({
    lat: +m.getAttribute('data-map-marker-latitude'), lng: +m.getAttribute('data-map-marker-longitude'),
    label: (m.innerText || m.getAttribute('aria-label') || '').split('\n').map(x => x.trim()).filter(Boolean).slice(0, 3)
  })).filter(p => isFinite(p.lat) && isFinite(p.lng) && Math.abs(p.lat) <= 90 && Math.abs(p.lng) <= 180));
  const src = await wc.pillSources(roots);
  (wc.shotEls || []).forEach((e, k) => e.setAttribute('data-wc-shot', k));
  src.pills.forEach((e, k) => e.setAttribute('data-wc-pill', k));
  const clones = roots.map(r => D.importNode(r, true));
  (wc.shotEls || []).forEach(e => e.removeAttribute('data-wc-shot'));
  src.pills.forEach(e => e.removeAttribute('data-wc-pill'));
  // a <div> inside a <p> (React builds it, HTML cannot say it) would close the paragraph when the page is read back —
  // the citation pills came out empty (2026-11-29): such divs become spans that keep their displayed box
  const inP = (r) => [...r.querySelectorAll('p div')];
  const od = roots.flatMap(inP), cd = clones.flatMap(inP);
  if (od.length === cd.length) cd.forEach((dv, i) => {
    const sp = D.createElement('span');
    for (const a of dv.attributes) sp.setAttribute(a.name, a.value);
    sp.style.display = getComputedStyle(od[i]).display;
    while (dv.firstChild) sp.appendChild(dv.firstChild);
    dv.replaceWith(sp);
  });
  // ancestors, outermost last, as empty shells
  const anc = []; for (let e = roots[0].parentElement; e && e !== document.body && e !== H; e = e.parentElement) anc.push(e);
  let shell = null, inner = null;
  for (const e of anc) {
    const c = D.importNode(e, false); c.classList.add('wc-anc');
    if (shell) c.appendChild(shell); else inner = c;
    shell = c;
  }
  if (!shell) shell = inner = D.createElement('div');
  clones.forEach(c => inner.appendChild(c));
  // inert: no script, form, frame or handler; links open outside
  shell.querySelectorAll('script,noscript,iframe,frame,object,embed,template,style,link,meta,base,form,input,textarea,select').forEach(x => x.remove());
  shell.querySelectorAll('button').forEach(b => { if (!b.textContent.trim() && !b.querySelector('img')) b.remove(); });
  shell.querySelectorAll('[data-wc-shot]').forEach(w => {
    const box = w.cloneNode(false), im = D.createElement('img');
    box.removeAttribute('data-wc-shot');
    im.setAttribute('src', 'wc-shot:' + w.getAttribute('data-wc-shot'));
    im.setAttribute('alt', ''); im.setAttribute('style', 'display:block;width:100%;height:100%;object-fit:cover');
    const k = +w.getAttribute('data-wc-shot');
    if (maps[k] && maps[k].length) box.setAttribute('data-wc-map', JSON.stringify(maps[k]));
    // the box keeps the widget's own height: a failed screenshot (empty image) no longer collapses a map to nothing
    const h0 = wc.shotEls[k] ? Math.round(wc.shotEls[k].getBoundingClientRect().height) : 0;
    const hh = Math.max(maps[k] && maps[k].length ? 300 : 0, h0); if (hh) box.style.height = hh + 'px';
    box.appendChild(im); w.replaceWith(box);
  });
  shell.querySelectorAll('[data-wc-pill]').forEach(p => {
    const e = src.entries[+p.getAttribute('data-wc-pill')]; p.removeAttribute('data-wc-pill');
    if (e && e.length) p.setAttribute('data-wc-src', JSON.stringify(e));
  });
  for (const el of [shell, ...shell.querySelectorAll('*')]) {
    for (const a of [...el.attributes]) {
      const n = a.name.toLowerCase();
      if (n.startsWith('on') || ['srcset', 'sizes', 'contenteditable', 'tabindex', 'autofocus', 'formaction', 'ping'].includes(n)) el.removeAttribute(a.name);
      else if (/^\s*javascript:/i.test(a.value)) el.removeAttribute(a.name);
    }
    if (el.tagName === 'A' && el.getAttribute('href')) {
      el.setAttribute('href', abs(el.getAttribute('href'))); el.setAttribute('target', '_blank'); el.setAttribute('rel', 'noopener noreferrer');
    }
  }
  // images → wc-img:N
  const imgs = [], seen = new Map();
  shell.querySelectorAll('img').forEach(im => {
    const raw = im.getAttribute('src') || '';
    if (/^(wc-shot:|data:)/.test(raw)) return;
    const src = abs(raw); if (!/^https?:/.test(src)) { im.remove(); return; }
    if (!seen.has(src)) { seen.set(src, imgs.length); imgs.push({ src }); }
    im.setAttribute('src', 'wc-img:' + seen.get(src)); im.setAttribute('loading', 'lazy');
  });
  // sprite icons (<use href="/icons.svg#id">) inlined
  const sprites = {};
  for (const u of [...shell.querySelectorAll('use')]) {
    const href = u.getAttribute('href') || u.getAttribute('xlink:href') || '';
    const [file, frag] = href.split('#'); if (!frag) continue;
    try {
      let doc = null;
      if (file) { sprites[file] = sprites[file] || fetch(abs(file)).then(r => r.text()).then(t => new DOMParser().parseFromString(t, 'image/svg+xml')); doc = await sprites[file]; }
      const sym = (doc || document).getElementById(frag); if (!sym) continue;
      const svg = u.closest('svg');
      if (svg && !svg.getAttribute('viewBox') && sym.getAttribute('viewBox')) svg.setAttribute('viewBox', sym.getAttribute('viewBox'));
      const g = D.createElementNS('http://www.w3.org/2000/svg', 'g');
      for (const ch of sym.childNodes) g.appendChild(D.importNode(ch, true));
      u.replaceWith(g);
    } catch (e) { }
  }
  // CSS: the rules that match the reply, its ancestors or the root (theme variables), under the dark theme
  // inner blocks carry their own theme too (ChatGPT's widgets: data-theme="light")
  const themed = [H, ...anc, ...roots.flatMap(r => [r, ...r.querySelectorAll('[data-theme]')])].filter(e => e.hasAttribute('data-theme') || e === H);
  const themes = themed.map(e => e.getAttribute('data-theme')), hadDark = H.classList.contains('dark');
  themed.forEach(e => e.setAttribute('data-theme', 'dark')); H.classList.add('dark');
  shell.querySelectorAll('[data-theme]').forEach(e => e.setAttribute('data-theme', 'dark'));
  if (shell.hasAttribute('data-theme')) shell.setAttribute('data-theme', 'dark');
  const strip = (sel) => sel.replace(/::?(hover|focus|focus-visible|focus-within|active|visited|before|after|placeholder|marker|selection|first-line|first-letter|backdrop|-webkit-[\w-]+|-moz-[\w-]+)(\([^)]*\))?/g, '');
  const memo = new Map();
  const match = (r) => {
    if (memo.has(r)) return memo.get(r);
    let m = null;
    for (const part of r.selectorText.split(',')) {
      const p = strip(part).trim(); if (!p) continue;
      try {
        if (H.matches(p) || document.body.matches(p)) { m = 'root'; break; }   // theme variables ([data-theme=dark], :root…)
        if (roots.some(r0 => r0.matches(p) || r0.querySelector(p)) || anc.some(a => a.matches(p))) { m = 'el'; break; }
      } catch (e) { }
    }
    memo.set(r, m); return m;
  };
  const groups = (r) => r.cssRules && (r instanceof CSSMediaRule || r instanceof CSSSupportsRule || r instanceof CSSLayerBlockRule || (window.CSSContainerRule && r instanceof CSSContainerRule));
  const used = new Set(), defs = new Map(), anim = new Set(), fams = new Set();
  const scan = (txt) => { for (const m of txt.matchAll(/var\(\s*(--[\w-]+)/g)) used.add(m[1]); };
  const visit = (rules) => {
    for (const r of rules) {
      if (r instanceof CSSStyleRule) {
        const m = match(r);
        if (m === 'el') {
          scan(r.cssText);
          for (const m2 of r.cssText.matchAll(/animation(?:-name)?:\s*([^;}]+)/g)) m2[1].split(/[\s,]+/).forEach(x => anim.add(x));
          for (const m2 of r.cssText.matchAll(/font-family:\s*([^;}]+)/g)) m2[1].split(',').forEach(x => fams.add(x.trim().replace(/["']/g, '')));
        } else if (m === 'root') {
          for (const n of r.style) if (n.startsWith('--')) { const v = r.style.getPropertyValue(n); defs.set(n, (defs.get(n) || '') + ' ' + v); } else scan(r.style.getPropertyValue(n));
        }
      } else if (groups(r)) visit(r.cssRules);
    }
  };
  const sheets = []; for (const sh of document.styleSheets) { try { sheets.push(sh.cssRules); } catch (e) { } }
  let css = '';
  try {
    sheets.forEach(visit);
    clones.forEach(c => scan(c.outerHTML)); anc.forEach(a => scan(a.getAttribute('style') || ''));
    // variables used, and the variables their definitions use
    const todo = [...used];
    while (todo.length) { const v = todo.pop(); for (const m of (defs.get(v) || '').matchAll(/var\(\s*(--[\w-]+)/g)) if (!used.has(m[1])) { used.add(m[1]); todo.push(m[1]); } }
    const emit = (rules) => {
      const out = [];
      for (const r of rules) {
        if (r instanceof CSSStyleRule) {
          const m = match(r);
          if (m === 'el') out.push(r.cssText);
          else if (m === 'root') {
            const decl = [...r.style].filter(n => !n.startsWith('--') || used.has(n))
              .map(n => `${n}:${r.style.getPropertyValue(n)}${r.style.getPropertyPriority(n) ? ' !important' : ''}`);
            if (decl.length) out.push(`${r.selectorText}{${decl.join(';')}}`);
          }
        } else if (groups(r)) {
          const inner = emit(r.cssRules);
          if (inner.length) out.push(r.cssText.slice(0, r.cssText.indexOf('{')) + '{' + inner.join('') + '}');
        } else if (r instanceof CSSPropertyRule) { if (used.has(r.name)) out.push(r.cssText); }
        else if (r instanceof CSSKeyframesRule) { if (anim.has(r.name)) out.push(r.cssText); }
        else if (r instanceof CSSLayerStatementRule) out.push(r.cssText);
        else if (r instanceof CSSFontFaceRule) {
          const fam = (r.style.getPropertyValue('font-family') || '').replace(/["']/g, '').trim();
          if (fams.has(fam)) out.push({ font: r });
        }
      }
      return out;
    };
    const parts = []; sheets.forEach(rs => parts.push(...emit(rs)));
    for (const p of parts) {
      if (typeof p === 'string') { css += p + '\n'; continue; }
      const m = /url\(["']?([^"')]+\.woff2)["']?\)/.exec(p.font.style.getPropertyValue('src') || '');
      if (!m) continue;
      try {
        const b = await fetch(abs(m[1])).then(r => r.ok ? r.arrayBuffer() : null); if (!b) continue;
        let bin = ''; const u8 = new Uint8Array(b); for (let i = 0; i < u8.length; i += 32768) bin += String.fromCharCode.apply(null, u8.subarray(i, i + 32768));
        const rest = [...p.font.style].filter(n => n !== 'src').map(n => `${n}:${p.font.style.getPropertyValue(n)}`).join(';');
        css += `@font-face{${rest};src:url(data:font/woff2;base64,${btoa(bin)}) format("woff2")}\n`;
      } catch (e) { }
    }
  } finally {
    themed.forEach((e, i) => themes[i] === null ? e.removeAttribute('data-theme') : e.setAttribute('data-theme', themes[i]));
    if (!hadDark) H.classList.remove('dark');
  }
  const keep = (el, names) => Object.fromEntries([...el.attributes].filter(a => names.test(a.name)).map(a => [a.name, a.value]));
  return { html: shell.outerHTML, css, imgs, width: Math.round(roots[0].getBoundingClientRect().width),
           html_attrs: keep(H, /^(class|lang|dir|data-appearance-preset)$/), body_attrs: keep(document.body, /^(class|dir)$/) };
};
// where one widget of the last replyMd stands in the viewport, once scrolled into view and settled (map tiles)
wc.shotRect = async (k) => {
  const el = (wc.shotEls || [])[k]; if (!el || !el.isConnected) return null;
  el.scrollIntoView({ block: 'center' });
  await new Promise(r => setTimeout(r, 1500));
  const r = el.getBoundingClientRect(), W = window.innerWidth, H = window.innerHeight;
  const x = Math.max(0, r.left), y = Math.max(0, r.top), w = Math.min(W, r.right) - x, h = Math.min(H, r.bottom) - y;
  return w > 40 && h > 40 ? { x, y, width: w, height: h } : null;
};
wc.status = (id) => {
  const st = R[id]; if (!st) return { state: 'unknown' };
  const base = st.submitAt ?? st.t0;
  const busy = st.cfg.busy ? qa(st.cfg.busy).some(vis) : null;
  return { state: st.state, mode: st.mode, echo: !!st.echo, busy, busy_seen: !!st.busySeen, reply: wc.replyText(st), error: st.error,
           first_token_ms: st.firstAt === null ? null : Math.round(st.firstAt - base),
           generation_ms: Math.round((st.doneAt ?? performance.now()) - base), href: location.href };
};
// Elements carrying exactly the same text as `el` (the message itself, not page chrome), outermost first.
wc.same = (el, other) => {
  const T = norm(text(el)), up = [];
  for (let e = el; e && e !== document.body && !e.contains(other) && norm(text(e)) === T; e = e.parentElement) up.unshift(e);
  const down = Array.from(el.querySelectorAll('*')).filter(e => norm(text(e)) === T).slice(0, 200);
  return [...up, ...down];
};
wc.around = (el, other) => { const s = new Set(); if (el && other) for (const e of wc.same(el, other)) for (const c of cands(e)) s.add(c); return s; };
wc.learn = (id) => {          // post-hoc selectors from the observed exchange (discovery / repair)
  const st = R[id]; if (!st || !st.echo || !st.reply) return null;
  const pick = (start, other, early, isReply) => {
    const els = wc.same(start, other);
    for (const pass of [s => s.includes('="'), s => s.includes('['), s => true]) {   // attribute=value first
      for (const el of els) for (const s of cands(el)) {
        if (!pass(s) || (early && early.size && !early.has(s))) continue;
        const m = qa(s);
        if (!m.includes(el) || m.some(x => x.contains(other) || other.contains(x))) continue;
        if (isReply && m.find(r => follows(other, r)) !== el) continue;   // replay takes the first reply after the echo
        return s;
      }
    }
    return null;
  };
  const user = pick(st.echo, st.reply, st.earlyUser, false), reply = pick(st.reply, st.echo, st.earlyReply, true);
  let busy = null;
  if (st.during) {      // a button shown only while generating; one that says stop/cancel first
    const after = wc.buttons(), only = [...st.during].filter(s => !st.before.has(s) && !after.has(s));
    busy = only.find(s => /stop|cancel|abort|interrupt/i.test(s)) || only[0] || null;
  }
  return { user, reply, busy };
};
wc.cancel = () => {
  for (const st of Object.values(R)) if (st.state === 'pending') {
    st.cancel = true;
    const b = st.cfg.busy && qa(st.cfg.busy).find(vis); if (b) b.click();
    st.check();
  }
  return true;
};
// ---- produced files: images and downloads that appear in the reply turn (after the echo, before the composer)
wc.inTurn = (st, echo, el) => {
  if (!echo || !el.isConnected || echo.contains(el) || !follows(echo, el)) return false;
  const inp = findInput(st.cfg.input);
  return !(inp && follows(echo, inp) && (follows(inp, el) || inp.contains(el)));
};
const big = i => i.complete && i.naturalWidth ? (i.naturalWidth >= 128 && i.naturalHeight >= 128)
  : (i.getBoundingClientRect().width >= 128 && i.getBoundingClientRect().height >= 128);
wc.media = (st, echo) => qa('img').filter(i => !st.oldImgs.has(i) && big(i) && wc.inTurn(st, echo, i));
wc.dlControls = (cfg) => [...qa(cfg.download), ...qa('a[download], a[href^="blob:"]')];
wc.outputs = (id) => {
  const st = R[id]; if (!st || !st.echo) return [];
  const out = [], seen = new Set(); st.outEls = [];
  for (const i of wc.media(st, st.echo)) {
    const src = i.currentSrc || i.src; if (!src || seen.has(src)) continue; seen.add(src);
    st.outEls.push(i); out.push({ i: st.outEls.length - 1, kind: 'image', w: i.naturalWidth, h: i.naturalHeight, src: src.slice(0, 2000) });
  }
  for (const d of wc.dlControls(st.cfg)) {
    if (st.oldDl.has(d) || seen.has(d) || !wc.inTurn(st, st.echo, d)) continue; seen.add(d);
    st.outEls.push(d); out.push({ i: st.outEls.length - 1, kind: 'file', name: d.getAttribute('download') || '' });
  }
  return out;
};
// The next download the page starts after act() (anchor click on a blob/download link, window.open):
// captured, never handed to the browser's own download manager.
wc.capture = (act, ms) => new Promise(res => {
  const A = HTMLAnchorElement.prototype, oc = A.click, oo = window.open, co = URL.createObjectURL, blobs = new Map();
  let t = null, over = false;
  const restore = () => { A.click = oc; window.open = oo; URL.createObjectURL = co; clearTimeout(t); };
  const got = async (url, name) => {
    if (over) return; over = true; restore();
    try { res({ blob: blobs.get(url) || await (await fetch(url, { credentials: 'include' })).blob(), name: name || '' }); }
    catch (e) { res(null); }
  };
  URL.createObjectURL = function (o) { const u = co.call(URL, o); if (o instanceof Blob) blobs.set(u, o); return u; };
  A.click = function () { if (this.href && (this.download || this.href.startsWith('blob:'))) { got(this.href, this.download); return; } return oc.call(this); };
  window.open = function (u) { got(String(u), ''); return null; };
  t = setTimeout(() => { over = true; restore(); res(null); }, ms);
  try { act(); } catch (e) { over = true; restore(); res(null); }
});
wc.grab = async (id, i, ms) => {     // bytes of one output, kept in the page until read by chunks
  const st = R[id], el = st && st.outEls && st.outEls[i]; if (!el) return { ok: false, reason: 'gone' };
  let blob = null, name = '';
  try {
    if (el.tagName === 'IMG') blob = await (await fetch(el.currentSrc || el.src, { credentials: 'include' })).blob();
    else if (el.tagName === 'A' && /^(https?:|blob:|data:)/.test(el.href || '')) {
      name = el.getAttribute('download') || ''; blob = await (await fetch(el.href, { credentials: 'include' })).blob();
    } else { const c = await wc.capture(() => el.click(), ms); if (!c) return { ok: false, reason: 'no_download' }; blob = c.blob; name = c.name; }
  } catch (e) { return { ok: false, reason: String(e).slice(0, 160) }; }
  (window.__wcOut = window.__wcOut || {})[id + '#' + i] = blob;
  return { ok: true, size: blob.size, type: blob.type, name };
};
wc.chunk = async (key, off, n) => {
  const b = (window.__wcOut || {})[key]; if (!b) return null;
  const a = new Uint8Array(await b.slice(off, off + n).arrayBuffer());
  let s = ''; for (let i = 0; i < a.length; i += 32768) s += String.fromCharCode.apply(null, a.subarray(i, i + 32768));
  return btoa(s);
};
wc.dropOut = (id) => { for (const k of Object.keys(window.__wcOut || {})) if (k.startsWith(id + '#')) delete window.__wcOut[k]; return true; };
// ---- attachments: bytes arrive in base64 chunks, then one File list set on the file input
wc.upPush = (k, chunk) => { const u = window.__wcUp = window.__wcUp || {}; u[k] = (u[k] || '') + chunk; return u[k].length; };
const accepts = (inp, f) => {
  const a = (inp.getAttribute('accept') || '').split(',').map(x => x.trim().toLowerCase()).filter(Boolean);
  if (!a.length) return true;
  const n = f.name.toLowerCase(), t = (f.type || '').toLowerCase();
  return a.some(x => x.startsWith('.') ? n.endsWith(x) : x.endsWith('/*') ? t.startsWith(x.slice(0, -1)) : t === x);
};
wc.attach = (cfg, files, ms) => {
  const up = window.__wcUp || {};
  const fs = files.map(f => { const s = atob(up[f.k] || ''); delete up[f.k]; const b = new Uint8Array(s.length);
    for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i); return new File([b], f.name, { type: f.mime }); });
  // the most general file input (no accept filter first), never a camera capture input
  const inputs = qa(cfg.attach || 'input[type="file"]').filter(i => !i.disabled && !i.hasAttribute('capture')
    && fs.every(f => accepts(i, f)) && (fs.length < 2 || i.multiple))
    .sort((a, b) => (a.getAttribute('accept') ? 1 : 0) - (b.getAttribute('accept') ? 1 : 0));
  const inp = inputs[0];
  if (!inp) return { ok: false, reason: 'attach_input_not_found' };
  const before = new Set(qa('button, [role="button"]').filter(b => vis(b) && disabled(b)));
  const busyNow = () => qa('button, [role="button"]').some(b => vis(b) && disabled(b) && !before.has(b)) || qa('[role="progressbar"]').some(vis);
  const t0 = performance.now();
  return new Promise(res => {
    let timer = null, seenBusy = false, obs = null, cap = null;
    const done = (ok, reason) => { if (obs) obs.disconnect(); clearTimeout(timer); clearTimeout(cap);
      res({ ok, reason, ms: Math.round(performance.now() - t0), seen_busy: seenBusy, input: inp.getAttribute('accept') || '*' }); };
    // ready = upload indicators gone (300 ms confirmation), or nothing ever showed one (1.5 s)
    const evalState = () => {
      if (busyNow()) { seenBusy = true; clearTimeout(timer); timer = null; return; }
      clearTimeout(timer); timer = setTimeout(() => done(true), seenBusy ? 300 : 1500);
    };
    obs = new MutationObserver(evalState);
    obs.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['disabled', 'aria-disabled', 'role'] });
    cap = setTimeout(() => done(false, 'attach_timeout'), ms);
    const dt = new DataTransfer(); for (const f of fs) dt.items.add(f);
    inp.files = dt.files;
    inp.dispatchEvent(new Event('input', { bubbles: true })); inp.dispatchEvent(new Event('change', { bubbles: true }));
    evalState();
  });
};
// ---- model picker (recipe.model); touched only when a call names a model
const opts = m => qa(m.option || '[role="menuitemradio"]').filter(vis);
wc.modelOpen = async (m) => {
  if (!opts(m).length) { const b = qa(m.open).filter(vis).pop(); if (!b) return { ok: false, reason: 'model_picker_not_found' }; b.click(); }
  const l = await waitFor(() => { const o = opts(m); return o.length ? o : null; }, 3000);
  if (!l) return { ok: false, reason: 'model_menu_not_opened' };
  return { ok: true, options: l.map(o => ({ text: norm(text(o)), checked: o.getAttribute('aria-checked') === 'true' })) };
};
wc.modelPick = (m, name) => {
  const o = opts(m).find(x => norm(text(x)) === name); if (!o) return { ok: false };
  const was = o.getAttribute('aria-checked') === 'true'; if (!was) o.click();
  return { ok: true, clicked: !was };
};
wc.menuOpen = (m) => opts(m).length > 0;
wc.effort = (m) => {
  const b = qa(m.open).filter(vis).pop(); if (!b) return null;
  const lines = text(b).split('\n').map(norm).filter(Boolean);
  return { value: m.effort_attr ? b.getAttribute(m.effort_attr) : null, label: lines[lines.length - 1] || '' };
};
wc.effortFocus = async (m) => {
  const r = await wc.modelOpen(m); if (!r.ok) return r;
  const s = await waitFor(() => qa(m.effort).find(vis), 2000);
  if (!s) return { ok: false, reason: 'effort_control_not_found' };
  s.focus(); return { ok: true };
};
wc.labelAfter = (m, prev, ms) => waitFor(() => { const e = wc.effort(m); return e && prev && e.label !== prev.label ? e : null; }, ms).then(e => e || wc.effort(m));
// after a key press: the value attribute often updates before the visible label, wait for both
wc.effortAfter = (m, prev, ms) => waitFor(() => { const e = wc.effort(m); if (!e || !prev) return e;
  return (prev.value == null || e.value !== prev.value) && e.label !== prev.label ? e : null; }, ms).then(e => e || wc.effort(m));
wc.forget = (id) => { const st = R[id]; if (st) { try { st.obs.disconnect(); } catch (e) {} delete R[id]; } return true; };
window.__wc = wc;
return wc;
})()
"""


def _js(call: str) -> str:
    return "(() => { const wc = " + _JS.strip() + "; return " + call + "; })()"


def _j(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


# --------------------------------------------------------------------------- state + locks

@contextlib.contextmanager
def _flock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(path, "a+") as handle:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _state_dir() -> Path:
    return state_home() / "conversations"


def _conv_key(host: str, capability: str, session: str, conversation: str) -> str:
    return hashlib.sha1(f"{host}\0{capability}\0{session}\0{conversation}".encode()).hexdigest()[:20]


def _load(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def _save(path: Path, data: Mapping[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(tmp, path)


def _record(state: dict[str, Any], request_id: str, **fields: Any) -> dict[str, Any]:
    reqs = state.setdefault("requests", [])
    rec = next((r for r in reqs if r.get("id") == request_id), None)
    if rec is None:
        rec = {"id": request_id, "created_at": time.time()}
        reqs.append(rec)
    rec.update(fields, updated_at=time.time())
    reqs[:] = reqs[-KEEP_REQUESTS:]
    return rec


# --------------------------------------------------------------------------- clipboard paste

def _xclip(args: list[str], data: bytes | None = None) -> bytes | None:
    env = {**os.environ, "DISPLAY": DISPLAY}
    if data is None:
        out = subprocess.run(["xclip", "-selection", "clipboard", *args], env=env, capture_output=True, timeout=3)
        return out.stdout if out.returncode == 0 else None
    # -i forks a selection owner: its stdio must not be our pipes or run() would wait on it.
    subprocess.run(["xclip", "-selection", "clipboard", *args], env=env, input=data,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3, check=True)
    return None


def _paste(engine: Engine, tab: str, cfg: Mapping[str, Any], message: str) -> str:
    """Real Ctrl+V under the clipboard lock; previous clipboard restored. Returns the method used."""
    want = _norm(message)
    with _flock(_state_dir() / "clipboard.lock"):
        previous = None
        try:
            previous = _xclip(["-o"])
            _xclip(["-i"], message.encode())
            engine.press(tab, "Control+V")
            if engine.evaluate(tab, _js(f"wc.inputText({_j(dict(cfg))})")) == want:
                return "paste"
        except (OSError, subprocess.SubprocessError):
            pass
        finally:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                _xclip(["-i"], previous or b"")
    # Fallback (no clipboard on this display): one fast keyboard insertion, never human-paced.
    prep = engine.evaluate(tab, _js(f"wc.prepare({_j(dict(cfg))})"))
    if prep and prep.get("ok"):
        engine.type_fast(tab, message)
        if engine.evaluate(tab, _js(f"wc.inputText({_j(dict(cfg))})")) == want:
            return "keyboard"
    raise ConversationError("input_not_filled")


# --------------------------------------------------------------------------- model, attachments, outputs

def _choose_model(engine: Engine, tab: str, cfg: Mapping[str, Any], spec: str) -> dict[str, Any]:
    """Select a model and/or effort named by ``spec`` ("GPT-6", "sol high", "instant").

    Words found in a model option's name choose that model; the remaining words name the effort
    level (matched against the effort control's value or label). Nothing is clicked for what is
    already selected. Raises ConversationError before anything is sent if the spec cannot be met.
    """
    m = cfg.get("model")
    if not m:
        raise ConversationError("model_choice_unsupported")
    ev = lambda call, timeout=15: engine.evaluate(tab, _js(call), timeout=timeout)  # noqa: E731
    try:
        opened = ev(f"wc.modelOpen({_j(m)})") or {}
        for _ in range(12):     # a tab just opened may not show its picker yet (2026-11-29: cold tab, 20 s load)
            if opened.get("ok") or opened.get("reason") != "model_picker_not_found":
                break
            time.sleep(1)
            opened = ev(f"wc.modelOpen({_j(m)})") or {}
        if not opened.get("ok"):
            raise ConversationError(opened.get("reason") or "model_menu")
        names = [o["text"] for o in opened["options"]]
        current = next((o["text"] for o in opened["options"] if o.get("checked")), None)
        words = spec.lower().split()
        model_words = [w for w in words if any(w in n.lower() for n in names)]
        effort_words = [w for w in words if w not in model_words]
        chosen = current
        if model_words:
            found = [n for n in names if all(w in n.lower() for w in model_words)]
            exact = [n for n in found if n.lower() == " ".join(model_words)]
            found = exact or found
            if len(found) != 1:
                raise ConversationError(("model_ambiguous: " if found else "model_unknown: ") + " | ".join(names))
            chosen = found[0]
            if chosen != current:
                before = ev(f"wc.effort({_j(m)})")
                ev(f"wc.modelPick({_j(m)}, {_j(chosen)})")
                ev(f"wc.labelAfter({_j(m)}, {_j(before)}, 1000)")    # the picker shows the new model's level
        effort = None
        if effort_words:
            want = " ".join(effort_words)
            if not m.get("effort"):
                raise ConversationError("effort_choice_unsupported")
            focus = ev(f"wc.effortFocus({_j(m)})") or {}
            if not focus.get("ok"):
                raise ConversationError(focus.get("reason") or "effort_control")
            def matches(e: Mapping[str, Any] | None) -> bool:
                value, label = ((e or {}).get("value") or "").lower(), ((e or {}).get("label") or "").lower()
                return bool(e) and (want == value or want == label or label.endswith(" " + want))
            start = cur = ev(f"wc.effort({_j(m)})") or {}
            seen = [cur.get("label") or cur.get("value")]
            # step through the levels with real arrow keys until the named one is selected
            for key in ("ArrowRight", "ArrowLeft"):
                while not matches(cur):
                    engine.press(tab, key)
                    nxt = ev(f"wc.effortAfter({_j(m)}, {_j(cur)}, 600)") or {}
                    if nxt == cur:
                        break                          # end of the scale in this direction
                    cur = nxt
                    seen.append(cur.get("label") or cur.get("value"))
                if matches(cur):
                    break
            if not matches(cur):
                while cur != start:                    # put the owner's level back before failing
                    engine.press(tab, "ArrowRight")
                    nxt = ev(f"wc.effortAfter({_j(m)}, {_j(cur)}, 600)") or {}
                    if nxt == cur:
                        break
                    cur = nxt
                efforts = " | ".join(dict.fromkeys(x for x in seen if x))
                if model_words:
                    raise ConversationError(f"effort_unknown: {want} (efforts: {efforts})")
                raise ConversationError(f"model_or_effort_unknown: {want} (models: {' | '.join(names)}; efforts: {efforts})")
            effort = cur.get("label") or cur.get("value")
        final = ev(f"wc.effortAfter({_j(m)}, null, 0)") or {}
        return {"model": chosen, "effort": effort or final.get("label"),
                **({"effort_value": final["value"]} if final.get("value") else {})}   # the label can be the control's name
    finally:
        with contextlib.suppress(ConversationError):
            if ev(f"wc.menuOpen({_j(m)})"):
                engine.press(tab, "Escape")


def _attach(engine: Engine, tab: str, cfg: Mapping[str, Any], files: list[str]) -> dict[str, Any]:
    """Put local files on the page's file input; returns once the page finished uploading them."""
    import base64
    import mimetypes
    specs = []
    for n, path in enumerate(files):
        data = Path(path).read_bytes()
        if len(data) > MAX_FILE:
            raise ConversationError(f"attachment_too_large: {Path(path).name}")
        key = f"f{n}-{uuid.uuid4().hex[:8]}"
        b64 = base64.b64encode(data).decode()
        for off in range(0, len(b64), CHUNK_BYTES):
            engine.evaluate(tab, _js(f"wc.upPush({_j(key)}, {_j(b64[off:off + CHUNK_BYTES])})"), timeout=60)
        specs.append({"k": key, "name": Path(path).name,
                      "mime": mimetypes.guess_type(path)[0] or "application/octet-stream"})
    out = engine.evaluate(tab, _js(f"wc.attach({_j(dict(cfg))}, {_j(specs)}, 120000)"), timeout=140) or {}
    if not out.get("ok"):
        raise ConversationError(out.get("reason") or "attach_failed")
    return out


def _files_dir() -> Path:
    return _state_dir() / "files"


def _prune_files() -> None:
    root = _files_dir()
    if not root.is_dir():
        return
    limit = time.time() - KEEP_FILES_S
    for conv in root.iterdir():
        for req in (conv.iterdir() if conv.is_dir() else []):
            with contextlib.suppress(OSError):
                if req.stat().st_mtime < limit:
                    for f in req.iterdir():
                        f.unlink()
                    req.rmdir()


def _collect(engine: Engine, tab: str, request_id: str, key: str, timings: dict[str, float] | None = None) -> list[dict[str, Any]]:
    """Read the images and files produced in the reply turn; written 0600 under files/<conv>/<request>/.
    ``timings["download_ms"]``: the time the page waited for the service to hand each file over (external)."""
    import base64
    import mimetypes
    items = engine.evaluate(tab, _js(f"wc.outputs({_j(request_id)})")) or []
    saved: list[dict[str, Any]] = []
    if not items:
        return saved
    folder = _files_dir() / key / re.sub(r"[^A-Za-z0-9._-]+", "_", request_id)[:120]
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        for item in items:
            t = time.perf_counter()
            got = engine.evaluate(tab, _js(f"wc.grab({_j(request_id)}, {item['i']}, 30000)"), timeout=60) or {}
            if timings is not None:
                timings["download_ms"] = round(timings.get("download_ms", 0) + (time.perf_counter() - t) * 1000, 1)
            if not got.get("ok"):
                saved.append({"kind": item["kind"], "error": got.get("reason") or "unreadable"})
                continue
            size, mime = int(got.get("size") or 0), (got.get("type") or "application/octet-stream").split(";")[0]
            if size > MAX_FILE:
                saved.append({"kind": item["kind"], "error": "too_large", "bytes": size})
                continue
            data = bytearray()
            for off in range(0, size, CHUNK_BYTES):
                part = engine.evaluate(tab, _js(f"wc.chunk({_j(request_id + '#' + str(item['i']))}, {off}, {CHUNK_BYTES})"), timeout=60)
                data += base64.b64decode(part or "")
            ext = mimetypes.guess_extension(mime) or ""
            name = Path(got.get("name") or item.get("name") or "").name or f"{item['kind']}-{len(saved) + 1}{ext}"
            name = re.sub(r"[^\w.\- ]+", "_", name).strip() or f"file-{len(saved) + 1}{ext}"
            path = folder / name
            while path.exists():
                path = folder / f"{path.stem}-{len(saved) + 1}{path.suffix}"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            saved.append({"kind": item["kind"], "name": path.name, "path": str(path), "mime": mime, "bytes": len(data),
                          **({"src": item["src"]} if item.get("src") else {})})
    finally:
        with contextlib.suppress(ConversationError):
            engine.evaluate(tab, _js(f"wc.dropOut({_j(request_id)})"))
    return saved


def _shots(engine: Engine, tab: str, request_id: str, key: str, md: str) -> list[dict[str, Any]]:
    """Images of the reply's widgets that have no image of their own (a map, an interactive chart), named in the
    Markdown as ``wc-shot:<k>``: scrolled into view, then that part of the viewport (owner 2026-11-29: the format of
    ChatGPT's answers, maps included). Files like _collect's, ``src`` = the placeholder."""
    import base64
    saved: list[dict[str, Any]] = []
    for k in sorted({int(m) for m in re.findall(r"\]\(wc-shot:(\d+)\)", md)})[:6]:
        try:
            rect = engine.evaluate(tab, _js(f"wc.shotRect({k})"), timeout=20)
            if not rect:
                continue
            got = engine.call("/tab/screenshot", {"tabId": tab, "clip": rect}, timeout=40)
            data = base64.b64decode(got.get("buffer") or "")
        except (ConversationError, ValueError):
            continue
        if not data:
            continue
        folder = _files_dir() / key / re.sub(r"[^A-Za-z0-9._-]+", "_", request_id)[:120]
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = folder / f"widget-{k + 1}.png"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        saved.append({"kind": "image", "name": path.name, "path": str(path), "mime": "image/png", "bytes": len(data),
                      "src": f"wc-shot:{k}"})
    return saved


# The frozen reply's own rules: its ancestors are plain blocks (their classes stay for the descendant rules), the
# page has no background of its own and never scrolls (the Portal sizes the frame to it).
SNAPSHOT_CSS = """
html,body{background:transparent!important;margin:0!important;padding:0!important;height:auto!important;
  min-height:0!important;overflow:hidden!important;color-scheme:dark}
.wc-anc{display:block!important;position:static!important;height:auto!important;min-height:0!important;
  max-height:none!important;overflow:visible!important;margin:0!important;padding:0!important;width:auto!important;
  max-width:none!important;transform:none!important;contain:none!important;content-visibility:visible!important;
  background:transparent!important;border:0!important;box-shadow:none!important;opacity:1!important}
"""


def _snapshot(engine: Engine, tab: str, request_id: str, key: str, files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The reply as the service shows it (owner 2026-11-29): ``wc.snapshot`` frozen into one HTML document
    (``reply.html``, kind ``html``, ``src`` = ``wc-snapshot``) whose images are files of the request: those _collect
    already read get a ``ref`` (``wc-img:N``), the others (thumbnails, source icons) are read here; ``wc-shot:k`` are
    the widget screenshots of _shots. The document holds no script, form or handler; the caller serves it sandboxed."""
    import html as _html
    try:
        snap = engine.evaluate(tab, _js(f"wc.snapshot({_j(request_id)})"), timeout=90)
    except ConversationError:
        return []
    if not isinstance(snap, dict) or not snap.get("html"):
        return []
    folder = _files_dir() / key / re.sub(r"[^A-Za-z0-9._-]+", "_", request_id)[:120]
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    have = {f.get("src"): f for f in files if f.get("src") and f.get("path")}
    saved: list[dict[str, Any]] = []
    for n, im in enumerate((snap.get("imgs") or [])[:80]):
        src = str(im.get("src") or "")
        if src in have:
            have[src]["ref"] = f"wc-img:{n}"
            continue
        if not src.startswith(("https://", "http://")):
            continue
        try:
            req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130 Safari/537.36"})
            with urllib.request.urlopen(req, timeout=15) as r:
                mime = (r.headers.get_content_type() or "").lower()
                data = r.read(15 * 1024 * 1024 + 1)
        except (urllib.error.URLError, OSError, ValueError):
            continue
        if not mime.startswith("image/") or not data or len(data) > 15 * 1024 * 1024:
            continue
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif",
               "image/svg+xml": ".svg", "image/x-icon": ".ico", "image/vnd.microsoft.icon": ".ico",
               "image/avif": ".avif"}.get(mime, ".img")
        path = folder / f"img-{n + 1}{ext}"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        saved.append({"kind": "image", "name": path.name, "path": str(path), "mime": mime, "bytes": len(data),
                      "src": src, "ref": f"wc-img:{n}", "inline": True})
    attrs = lambda d: "".join(f' {k}="{_html.escape(str(v))}"' for k, v in (d or {}).items())
    hattrs = dict(snap.get("html_attrs") or {})
    hattrs["class"] = (str(hattrs.get("class") or "") + " dark").strip()
    hattrs["data-theme"] = "dark"
    css = str(snap.get("css") or "").replace("</", "<\\/")
    doc = (f"<!doctype html><html{attrs(hattrs)}><head><meta charset=\"utf-8\">"
           f"<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><base target=\"_blank\">"
           f"<meta name=\"referrer\" content=\"no-referrer\"><style>{css}</style><style>{SNAPSHOT_CSS}</style></head>"
           f"<body{attrs(snap.get('body_attrs'))}>{snap['html']}</body></html>")
    path = folder / "reply.html"
    raw = doc.encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(raw)
    saved.append({"kind": "html", "name": path.name, "path": str(path), "mime": "text/html", "bytes": len(raw),
                  "src": "wc-snapshot", "width": snap.get("width")})
    return saved


# --------------------------------------------------------------------------- tab

def _login(site: str, session: str, engine: str) -> None:
    """Owner login through the declared core command (cookies injected server side)."""
    subprocess.run(["walter-browser", "-e", engine, "-s", session, "login", site],
                   capture_output=True, timeout=120, check=False)


def _drop_tab(engine: Engine, state: dict[str, Any]) -> None:
    tab = state.pop("tab", None)
    if tab:
        with contextlib.suppress(ConversationError):
            engine.call("/tab/close", {"tabId": tab}, timeout=10)


def _ensure_tab(engine: Engine, state: dict[str, Any], cfg: Mapping[str, Any], session: str) -> tuple[str, bool]:
    """Reuse the conversation's tab; recreate it (expired engine session) at the conversation URL."""
    tab = state.get("tab")
    target = state.get("url") or cfg["start_url"]
    if tab:
        try:
            href = engine.evaluate(tab, "location.href", timeout=10)
            if href == target or (not state.get("url") and href):
                return tab, False
            engine.navigate(tab, target)
            return tab, True
        except TabGone:
            pass
    warm = _adopt_warm(engine, state, cfg, session)
    if warm:                                    # the pre-loaded tab: no page load, login already done
        if target != cfg["start_url"]:
            engine.navigate(warm, target)
        state["tab"] = warm
        state["warm_adopted_at"] = time.time()
        return warm, False                      # not "fresh": a stale warm tab still gets the recovery path
    if cfg.get("site"):
        _login(cfg["site"], session, engine.name)
    tab = engine.new_tab()
    engine.navigate(tab, cfg["start_url"])
    if target != cfg["start_url"]:
        engine.navigate(tab, target)
    state["tab"] = tab
    return tab, True


# --------------------------------------------------------------------------- main entry

def _host_of(url: str) -> str:
    from profile_index import _normalized_host  # same normalization as the registry
    return _normalized_host(url)


def send(
    host: str | None,
    capability: str,
    message: str,
    *,
    conversation: str = "default",
    request_id: str | None = None,
    session: str | None = None,
    start_url: str | None = None,
    site: str | None = None,
    index: ProfileIndex | None = None,
    timeout_s: float | None = None,
    model: str | None = None,
    files: list[str] | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Send ``message`` in a conversation and return the normalized result (never raises).

    ``model``: optional model/effort to select first; None keeps what the service has selected.
    ``files``: optional local files attached to the message. Produced images/files come back in
    ``result["files"]`` ([{kind, name, path, mime, bytes}]).
    ``on_progress``: optional callable, given {md} (the reply so far, no images) or {progress} (the service's progress
    line) whenever it changes while the reply is written.
    """
    t0 = time.perf_counter()
    timings: dict[str, float] = {}
    mark = lambda name, since: timings.__setitem__(name, round((time.perf_counter() - since) * 1000, 1))  # noqa: E731
    index = index or ProfileIndex()
    host = host or (_host_of(start_url) if start_url else "")
    request_id = request_id or uuid.uuid4().hex
    session = session or "conv-" + re.sub(r"[^a-z0-9.-]+", "-", host.lower())
    result: dict[str, Any] = {"ok": False, "status": "failed", "reply": "", "host": host, "capability": capability,
                              "conversation": conversation, "request_id": request_id, "transport": "browser",
                              "session": session, "mode": None, "recipe_version": None, "error": None, "files": []}
    cap = index.lookup_capability(host, capability) if host else None
    impl = (cap or {}).get("implementation") or {}
    if impl.get("kind") == "conversation":
        cfg = {**DEFAULTS, **impl}
        result["recipe_version"] = cap.get("version")
        mode = "replay"
    elif start_url:
        cfg = {**DEFAULTS, "kind": "conversation", "start_url": start_url, "site": site,
               "input": None, "user": None, "reply": None}
        mode = "discovery"
    else:
        result["error"] = "unknown_conversational_capability"
        return result
    if timeout_s:
        cfg["timeout_s"] = timeout_s
    result["engine"] = cfg["engine"]
    key = _conv_key(host, capability, session, conversation)
    state_path = _state_dir() / f"{key}.json"
    engine = Engine(cfg["engine"], session)
    t = time.perf_counter()
    with _flock(_state_dir() / f"{key}.lock"):
        mark("lock_ms", t)
        state = _load(state_path)
        state.update(host=host, capability=capability, session=session, conversation=conversation, engine=cfg["engine"])
        rec = next((r for r in state.get("requests", []) if r.get("id") == request_id), None)
        if rec and rec.get("status") == "done":   # idempotent: same request → same answer, nothing resent
            result.update(ok=True, status="done", reply=rec.get("reply", ""), duplicate=True, url=state.get("url"),
                          **({"reply_markdown": rec["reply_markdown"]} if rec.get("reply_markdown") else {}),
                          files=[f for f in rec.get("files", []) if not f.get("path") or Path(f["path"]).exists()],
                          mode="log", timings={"total_ms": round((time.perf_counter() - t0) * 1000, 1)})
            return result
        if rec and rec.get("submitted") and rec.get("status") in ("error", "cancelled"):
            # Terminal after a submit: never resent under the same request_id (the caller decides).
            result.update(status=rec["status"], duplicate=True, error="already_" + rec["status"], mode="log")
            return result
        resume = bool(rec and rec.get("submitted"))
        _prune_files()
        extras = {"model": model, "files": list(files or []), "key": key, "on_progress": on_progress}
        try:
            t = time.perf_counter()
            tab, fresh_tab = _ensure_tab(engine, state, cfg, session)
            mark("tab_ms", t)
            result["tab_reused"] = not fresh_tab
            persist = lambda: _save(state_path, state)  # noqa: E731
            try:
                out = _exchange(engine, tab, cfg, message, request_id, state, resume, timings, persist, extras)
            except ConversationError as exc:
                if fresh_tab or str(exc) != "input_not_found":
                    raise
                _drop_tab(engine, state)        # recovery: new tab, site login, back to the conversation
                t = time.perf_counter()
                tab, fresh_tab = _ensure_tab(engine, state, cfg, session)
                mark("recovery_ms", t)
                result["recovered"] = True
                out = _exchange(engine, tab, cfg, message, request_id, state, resume, timings, persist, extras)
        except ConversationError as exc:
            result["error"] = str(exc)[:300]
            out = None
        if out is not None:
            status = out["status"]
            result.update(status=status["state"], reply=status["reply"], url=status.get("href"),
                          resumed=resume, input_method=out.get("input_method"), match=status.get("mode"),
                          busy_seen=status.get("busy_seen"), files=out.get("files") or [])
            if out.get("reply_md"):
                result["reply_markdown"] = out["reply_md"]
            if out.get("model"):
                result["model"] = out["model"]
            # On a resume the generation started in an earlier call: only its remaining part is measured.
            timings["first_token_ms"] = None if resume else status.get("first_token_ms")
            timings["generation_ms"] = status.get("generation_ms")
            result["ok"] = status["state"] == "done" and bool(status["reply"] or result["files"])
            if status["state"] == "error":
                result["error"] = "service_error: " + (status.get("error") or "")
                _drop_tab(engine, state)        # next request re-establishes the page (login, conversation URL)
            elif status["state"] == "done" and not result["ok"]:
                result["error"] = "empty_reply"
            elif status["state"] == "pending":
                result["status"] = "incomplete"
                result["error"] = "timeout"
            learned = out.get("learned")
            # Recipe bookkeeping: discovery registers, a recipe that missed is repaired (new version).
            if result["ok"] and (mode == "discovery" or status.get("mode") == "generic"):
                new_impl = {k: cfg[k] for k in RECIPE_KEYS if k in cfg}
                new_impl.update(site=cfg.get("site"), input=out.get("input") or cfg.get("input"),
                                user=(learned or {}).get("user"), reply=(learned or {}).get("reply"),
                                busy=(learned or {}).get("busy") or None)
                if new_impl["input"] and new_impl["user"] and new_impl["reply"]:
                    if mode == "discovery":
                        if cap is None:
                            cap = index.register_capability(host, capability, inputs={"message": "text"},
                                                            outputs={"reply": "text"}, implementation=new_impl)
                        else:
                            cap = index.bump_capability_version(host, capability, implementation=new_impl, notes="conversation discovery")
                    else:
                        cap = index.bump_capability_version(host, capability, implementation=new_impl, notes="conversation repair")
                        mode = "repair"
                    result["recipe_version"] = (cap or {}).get("version")
                    result["learned"] = new_impl
            if cap is not None and status["state"] in ("done", "pending"):
                index.observe_capability(host, capability, success=result["ok"], latency_ms=timings.get("generation_ms") or 0)
            if result["url"] and result["ok"]:
                state["url"] = result["url"]
            reqfields = {"status": result["status"], "submitted": True}
            if result["ok"]:
                reqfields["reply"] = result["reply"]
                if result.get("reply_markdown"):
                    reqfields["reply_markdown"] = result["reply_markdown"]
                reqfields["files"] = result["files"]
            _record(state, request_id, **reqfields)
        elif cap is not None and impl.get("kind") == "conversation":
            index.observe_capability(host, capability, success=False, latency_ms=0)
        _save(state_path, state)
    result["mode"] = mode
    total = round((time.perf_counter() - t0) * 1000, 1)
    timings["total_ms"] = total
    if timings.get("generation_ms") is not None:
        # External time = from submit to the end condition minus our own settle window.
        settle = cfg["settle_ms"] if (result.get("busy_seen") and result.get("match") == "recipe") else cfg["quiet_ms"]
        timings["settle_ms"] = settle
        timings["external_ms"] = max(0.0, timings["generation_ms"] - settle) + (timings.get("upload_ms") or 0) \
            + (timings.get("download_ms") or 0)    # the service's own upload and file hand-over
        timings["walter_ms"] = round(total - timings["external_ms"], 1)
    result["timings"] = timings
    return result


def _exchange(engine: Engine, tab: str, cfg: dict[str, Any], message: str, request_id: str,
              state: dict[str, Any], resume: bool, timings: dict[str, float], persist: Any,
              extras: Mapping[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    extras = extras or {}
    if resume:
        engine.evaluate(tab, _js(f"wc.arm({_j(request_id)}, {_j(cfg)}, {_j(message)}, true)"))
        engine.evaluate(tab, _js(f"wc.submitted({_j(request_id)})"))
        first = engine.evaluate(tab, _js(f"wc.wait({_j(request_id)}, 1500)"), timeout=20) or {}
        if not first.get("echo"):
            # The submit never reached the page: safe to send now (no duplicate possible).
            engine.evaluate(tab, _js(f"wc.forget({_j(request_id)})"))
            resume = False
        else:
            out["status"] = first
    if not resume:
        if extras.get("model"):
            t = time.perf_counter()
            out["model"] = _choose_model(engine, tab, cfg, extras["model"])
            timings["model_ms"] = round((time.perf_counter() - t) * 1000, 1)
        t = time.perf_counter()
        prep = engine.evaluate(tab, _js(f"wc.prepare({_j(cfg)})"))
        if not (prep or {}).get("ok") and cfg.get("input"):
            # Recipe input selector broken: rediscover the input, the rest is repaired after the reply.
            cfg["input"] = None
            prep = engine.evaluate(tab, _js(f"wc.prepare({_j(cfg)})"))
        if not (prep or {}).get("ok"):
            raise ConversationError((prep or {}).get("reason") or "input_not_found")
        if not cfg.get("input"):
            cfg["input"] = prep.get("input")
            out["input"] = prep.get("input")
        out["input_method"] = _paste(engine, tab, cfg, message)
        timings["input_ms"] = round((time.perf_counter() - t) * 1000, 1)
        if extras.get("files"):
            t = time.perf_counter()
            att = _attach(engine, tab, cfg, extras["files"])
            timings["attach_ms"] = round((time.perf_counter() - t) * 1000, 1)
            timings["upload_ms"] = att.get("ms")       # the service's own upload, counted as external time
            out["attach"] = att
            if engine.evaluate(tab, _js(f"wc.inputText({_j(dict(cfg))})")) != _norm(message):
                raise ConversationError("input_changed_by_attach")
        mark_input = time.perf_counter()
        _record(state, request_id, status="prepared", submitted=False)
        engine.evaluate(tab, _js(f"wc.arm({_j(request_id)}, {_j(cfg)}, {_j(message)}, false)"))
        # Recorded as submitted BEFORE the key press: a crash after it can only resume, never resend.
        _record(state, request_id, status="submitted", submitted=True)
        persist()
        engine.evaluate(tab, _js(f"wc.submitted({_j(request_id)})"))
        submit = cfg.get("submit") or {"key": "Enter"}
        if submit.get("selector"):
            engine.evaluate(tab, f"(() => {{ const b = document.querySelector({_j(submit['selector'])}); if (b) b.click(); return !!b; }})()")
        else:
            engine.press(tab, submit.get("key", "Enter"))
        timings["submit_ms"] = round((time.perf_counter() - mark_input) * 1000, 1)
    deadline = time.monotonic() + float(cfg["timeout_s"])
    status = out.get("status") or {"state": "pending"}
    live, seen = extras.get("on_progress"), None
    while status.get("state") == "pending" and time.monotonic() < deadline:
        chunk_ms = int(min(LIVE_S if live else CHUNK_S, max(0.5, deadline - time.monotonic())) * 1000)
        status = engine.evaluate(tab, _js(f"wc.wait({_j(request_id)}, {chunk_ms})"), timeout=chunk_ms / 1000 + 15) or {"state": "unknown"}
        if live and status.get("state") == "pending":
            # the reply while it is written, for a caller that shows it live; never fails the exchange
            with contextlib.suppress(Exception):
                cur = engine.evaluate(tab, _js(f"wc.live({_j(request_id)})"), timeout=10)
                if cur and (cur.get("md"), cur.get("progress")) != seen:
                    seen = (cur.get("md"), cur.get("progress"))
                    live(cur)
    t = time.perf_counter()
    if status.get("state") == "done" and (status.get("mode") == "generic" or not cfg.get("user")):
        out["learned"] = engine.evaluate(tab, _js(f"wc.learn({_j(request_id)})"))
    timings["extract_ms"] = round((time.perf_counter() - t) * 1000, 1)
    if status.get("state") == "done":
        with contextlib.suppress(ConversationError):
            out["reply_md"] = engine.evaluate(tab, _js(f"wc.replyMd({_j(request_id)})"))
        t = time.perf_counter()
        out["files"] = _collect(engine, tab, request_id, extras.get("key") or "conv", timings)
        out["files"] += _shots(engine, tab, request_id, extras.get("key") or "conv", out.get("reply_md") or "")
        if out.get("reply_md") is not None:   # after replyMd (it names the widgets) and the shots
            out["files"] += _snapshot(engine, tab, request_id, extras.get("key") or "conv", out["files"])
        timings["outputs_ms"] = round((time.perf_counter() - t) * 1000, 1)
    if status.get("state") != "pending":
        engine.evaluate(tab, _js(f"wc.forget({_j(request_id)})"))
    out["status"] = status
    return out


def cancel(host: str, capability: str, *, conversation: str = "default", session: str | None = None,
           engine_name: str = "camoufox") -> bool:
    """Stop the pending generation of a conversation (clicks the recipe's busy/stop element)."""
    session = session or "conv-" + re.sub(r"[^a-z0-9.-]+", "-", host.lower())
    state = _load(_state_dir() / f"{_conv_key(host, capability, session, conversation)}.json")
    if not state.get("tab"):
        return False
    try:
        return bool(Engine(state.get("engine", engine_name), session).evaluate(state["tab"], _js("wc.cancel()")))
    except ConversationError:
        return False


def close(host: str, capability: str, *, conversation: str = "default", session: str | None = None) -> bool:
    """Close the conversation's tab (the conversation URL is kept: it can be resumed later)."""
    session = session or "conv-" + re.sub(r"[^a-z0-9.-]+", "-", host.lower())
    path = _state_dir() / f"{_conv_key(host, capability, session, conversation)}.json"
    state = _load(path)
    tab = state.pop("tab", None)
    if tab:
        with contextlib.suppress(ConversationError):
            Engine(state.get("engine", "camoufox"), session).call("/tab/close", {"tabId": tab})
        _save(path, state)
    return bool(tab)


# --------------------------------------------------------------------------- permanent pre-loaded tab

# Owner 2026-11-29: a chat service used as a conversation partner must answer at once, not after ~30 s of page
# load. Per (host, capability, session) one tab stays loaded on the start page, logged in ("warm"); a new
# conversation adopts it (no load, no login) and `keepalive` loads the next one. `keepalive` also touches the engine
# session (idle expiry 30 min), reloads the warm tab after `max_age_h`, checks the owner is still logged in, and
# keeps at most `keep` conversation tabs open (older ones closed, resumed later from their URL): low consumption.
WARM = "_warm"


def _warm_path(host: str, capability: str, session: str) -> Path:
    return _state_dir() / f"{_conv_key(host, capability, session, WARM)}.json"


def _adopt_warm(engine: Engine, state: Mapping[str, Any], cfg: Mapping[str, Any], session: str) -> str | None:
    host, capability = state.get("host"), state.get("capability")
    if not host or not capability:
        return None
    path = _warm_path(host, capability, session)
    with _flock(path.with_suffix(".lock")):
        warm = _load(path)
        if not warm.get("tab") or warm.get("engine") != engine.name:
            return None
        tab = warm.pop("tab")
        _save(path, warm)
    try:
        href = str(engine.evaluate(tab, "location.href", timeout=10) or "")
    except (TabGone, ConversationError):
        return None
    if not href.startswith(cfg["start_url"].rstrip("/")):
        engine.close_tab(tab)
        return None
    with contextlib.suppress(OSError):          # load the next one now, in the background
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "keepalive", "--host", host,
                          "--capability", capability, "--session", session,
                          *(["--model", warm["model"]] if warm.get("model") else [])],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    return tab


@contextlib.contextmanager
def _try_lock(path: Path) -> Iterator[bool]:
    with open(path, "a+") as handle:
        got = True
        if fcntl is not None:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                got = False
        try:
            yield got
        finally:
            if got and fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


_LOGGED_IN_JS = ("fetch('/api/auth/session', {credentials: 'include'}).then(r => r.ok ? r.json() : null)"
                 ".then(j => !!(j && j.user)).catch(() => null)")


def keepalive(host: str, capability: str = "chat", *, session: str | None = None, keep: int = 2,
              max_age_h: float = 6.0, model: str | None = None, index: ProfileIndex | None = None) -> dict[str, Any]:
    """Keep the service's pre-loaded tab ready (see WARM). Never raises; `ok` false = the owner is needed or the
    engine is down. ``model``: selected on a new or reloaded tab, so the next conversation starts on it (a call naming
    a model still checks it)."""
    index = index or ProfileIndex()
    cap = index.lookup_capability(host, capability)
    impl = (cap or {}).get("implementation") or {}
    session = session or "conv-" + re.sub(r"[^a-z0-9.-]+", "-", host.lower())
    out: dict[str, Any] = {"ok": False, "host": host, "session": session, "warm": None, "logged_in": None,
                           "closed": 0, "error": None}
    if impl.get("kind") != "conversation":
        out["error"] = "unknown_conversational_capability"
        return out
    cfg = {**DEFAULTS, **impl}
    engine = Engine(cfg["engine"], session)
    out["engine"] = engine.name
    path, now = _warm_path(host, capability, session), time.time()
    lock = path.with_suffix(".lock")
    t0 = time.perf_counter()
    try:
        with _flock(lock):
            warm = _load(path)
        tab = warm.get("tab") if warm.get("engine") == engine.name else None
        if warm.get("tab") and not tab:                       # engine changed: the old tab is useless
            Engine(warm.get("engine") or "camoufox", session).close_tab(warm["tab"])
        if tab:
            try:
                href = str(engine.evaluate(tab, "location.href", timeout=10) or "")   # also touches the session
                if not href.startswith(cfg["start_url"].rstrip("/")):
                    engine.close_tab(tab)
                    tab = None
                elif now - float(warm.get("loaded_at") or 0) > max_age_h * 3600:
                    engine.navigate(tab, cfg["start_url"])
                    out["warm"] = "reloaded"
                    warm["loaded_at"] = now
                else:
                    out["warm"] = "kept"
            except TabGone:
                tab = None
        if not tab:
            if cfg.get("site"):
                _login(cfg["site"], session, engine.name)
            tab = engine.new_tab()
            engine.navigate(tab, cfg["start_url"])
            out["warm"] = "created"
        logged = engine.evaluate(tab, _LOGGED_IN_JS, timeout=20)
        if logged is False and cfg.get("site"):              # session cookie expired: owner login again
            _login(cfg["site"], session, engine.name)
            engine.navigate(tab, cfg["start_url"])
            logged = engine.evaluate(tab, _LOGGED_IN_JS, timeout=20)
            out["relogin"] = True
        out["logged_in"] = logged
        if model and logged and out["warm"] in ("created", "reloaded"):
            try:
                out["model"] = _choose_model(engine, tab, cfg, model)
            except ConversationError as exc:
                out["model_error"] = str(exc)[:200]
        with _flock(lock):
            cur = _load(path)
            if out["warm"] == "created":
                if cur.get("tab") and cur.get("engine") == engine.name:
                    engine.close_tab(tab)                     # another keepalive won the race
                else:
                    cur.update(host=host, capability=capability, session=session, engine=engine.name, tab=tab,
                               loaded_at=now)
                    if model:
                        cur["model"] = model
                    _save(path, cur)
            elif cur.get("tab") == tab:                       # not adopted meanwhile
                cur["loaded_at"] = warm.get("loaded_at", cur.get("loaded_at"))
                if model:
                    cur["model"] = model
                cur["checked_at"] = now
                _save(path, cur)
        out["closed"] = _prune_tabs(engine, host, capability, session, keep)
        out["ok"] = logged is not False
        if logged is False:
            out["error"] = "logged_out"
    except ConversationError as exc:
        out["error"] = str(exc)[:300]
    out["ms"] = round((time.perf_counter() - t0) * 1000)
    return out


def _prune_tabs(engine: Engine, host: str, capability: str, session: str, keep: int) -> int:
    """Close the tabs of all but the `keep` most recently used conversations (their URL stays: resumable)."""
    rows = []
    for p in _state_dir().glob("*.json"):
        st = _load(p)
        if (st.get("tab") and st.get("host") == host and st.get("capability") == capability
                and st.get("session") == session and st.get("conversation") not in (None, WARM)):
            rows.append((p.stat().st_mtime, p, st))
    rows.sort(key=lambda r: r[0], reverse=True)
    closed = 0
    for _, p, _st in rows[max(0, keep):]:
        with _try_lock(p.with_suffix(".lock")) as got:
            if not got:                                       # in use right now: leave it
                continue
            st = _load(p)
            tab = st.pop("tab", None)
            if tab:
                Engine(st.get("engine") or engine.name, session).close_tab(tab)
                _save(p, st)
                closed += 1
    return closed


def _notify_streak(host: str, capability: str, res: Mapping[str, Any], after: int) -> None:
    """Owner told only when he is needed (guardian rule): `after` failures in a row, once per streak."""
    path = _warm_path(host, capability, res.get("session") or "")
    with _flock(path.with_suffix(".lock")):
        st = _load(path)
        if res.get("ok"):
            st.update(fail_streak=0, notified=False)
        else:
            st["fail_streak"] = int(st.get("fail_streak") or 0) + 1
            if st["fail_streak"] >= after and not st.get("notified"):
                why = ("la session " + host + " est déconnectée et la reconnexion automatique a échoué"
                       if res.get("error") == "logged_out" else "le navigateur ne répond pas (" + str(res.get("error"))[:120] + ")")
                txt = f"Onglet {host} permanent : {why}. Il faut vous reconnecter sur {host} dans Brave."
                with contextlib.suppress(Exception):
                    subprocess.run(["walter-telegram", "send", "--plain", txt], capture_output=True, timeout=30)
                st["notified"] = True
        _save(path, st)


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ["keepalive"]:
        kp = argparse.ArgumentParser(prog="conversation keepalive", description="Keep a chat service's tab ready")
        kp.add_argument("--host", required=True)
        kp.add_argument("--capability", default="chat")
        kp.add_argument("--session")
        kp.add_argument("--keep", type=int, default=2, help="conversation tabs kept open (most recent)")
        kp.add_argument("--max-age-h", type=float, default=6.0, help="reload the warm tab after this many hours")
        kp.add_argument("--model", help="model/effort selected on a new or reloaded tab (e.g. \"GPT-6.2 high\")")
        kp.add_argument("--notify-after", type=int, default=0,
                        help="tell the owner on Telegram after this many failed runs in a row (once per streak)")
        k = kp.parse_args(argv[1:])
        kp_notify = k.notify_after
        res = keepalive(k.host, k.capability, session=k.session, keep=k.keep, max_age_h=k.max_age_h,
                        model=k.model or None)
        if kp_notify:
            _notify_streak(k.host, k.capability, res, kp_notify)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 2
    ap = argparse.ArgumentParser(description="Walter Browse — conversational capability")
    ap.add_argument("message")
    ap.add_argument("--host")
    ap.add_argument("--capability", default="chat")
    ap.add_argument("--conversation", default="default")
    ap.add_argument("--session")
    ap.add_argument("--request-id")
    ap.add_argument("--start-url", help="discovery: page of a new conversation (no recipe yet)")
    ap.add_argument("--site", help="discovery: browser_sites name whose owner login the tab needs")
    ap.add_argument("--timeout", type=float)
    ap.add_argument("--model", help="model/effort to select first (default: keep the service's selection)")
    ap.add_argument("--file", action="append", default=[], help="attach a local file (repeatable)")
    a = ap.parse_args(argv)
    out = send(a.host, a.capability, a.message, conversation=a.conversation, request_id=a.request_id,
               session=a.session, start_url=a.start_url, site=a.site, timeout_s=a.timeout,
               model=a.model, files=a.file or None)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
