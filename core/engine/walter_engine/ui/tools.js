// Volet Outils du Portal (Monsieur 01/12) : fichiers de la VM, terminal, navigateur, dans une carte grise à part, à droite
// de la carte de la conversation. Indépendant d'app.js et de portal.js : trois boutons de la barre du haut, un volet, les
// routes /tools/* du moteur (walter_engine/devtools.py).
const $ = (id) => document.getElementById(id);
// le Portal chargé dans la fenêtre de chat de droite (?pane=1) : interface réduite à la conversation, sans volet Outils
const EMBED = new URLSearchParams(location.search).has('pane');
if (EMBED) document.documentElement.classList.add('embed');
const pane = $('tools-pane');
const top = $('tp-top');      // en-tête du volet, dans la bande noire du haut
const body = $('tp-body');
const title = $('tp-title');
const actions = $('tp-actions');
const fullBtn = $('tp-full');
const buttons = { chat: $('tools-chat'), files: $('tools-files'), term: $('tools-term'), browser: $('tools-browser') };
const NAMES = { chat: 'Conversation', files: 'Fichiers', term: 'Terminal', browser: 'Navigateur' };
// xterm.js 5.5.0 (copié de npm, ?v= = empreinte : cache Cloudflare de 4 h)
const XTERM = { js: '/ui/xterm.js?v=1f991ac3b4', css: '/ui/xterm.css?v=ba8e698566',
  fit: '/ui/xterm-fit.js?v=bdaefa370b', links: '/ui/xterm-links.js?v=f230a6c821' };

// Bitwarden, 1Password, LastPass, Dashlane : pas de remplissage proposé dans les champs du Portal (Monsieur 02/12)
const noFill = (i) => { i.autocomplete = 'off'; for (const k of ['bwignore', '1p-ignore', 'lpignore']) i.setAttribute('data-' + k, 'true'); i.setAttribute('data-form-type', 'other'); return i; };
const svg = (d, extra = '') => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" ${extra}>${d}</svg>`;
const I = {
  close: svg('<path d="M6 6l12 12M18 6 6 18"/>'),
  chat: svg('<path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8.5A1.5 1.5 0 0 1 19 17h-8.5L6 20.5V17H5a1.5 1.5 0 0 1-1.5-1.5V7A1.5 1.5 0 0 1 5 5.5z"/>'),
  newchat: svg('<path d="M12 20H5.5a1 1 0 0 1-1-1V5.5a1 1 0 0 1 1-1H18.5a1 1 0 0 1 1 1V12"/><path d="M16 15v6M13 18h6"/>'),
  toleft: svg('<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.5 4.5v15M17 12h-5M14 9.5 11.5 12 14 14.5"/>'),
  chev: '<svg class="chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6"/></svg>',
  dir: svg('<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>'),
  file: svg('<path d="M7 3.5h7l4.5 4.5v11.5a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z"/><path d="M14 3.5V8h4.5"/>'),
  back: svg('<path d="M19 12H5M11 6l-6 6 6 6"/>'),
  fwd: svg('<path d="M5 12h14M13 6l6 6-6 6"/>'),
  left: svg('<path d="M15 5l-7 7 7 7"/>'),
  up: svg('<path d="M12 19V5M6 11l6-6 6 6"/>'),
  reload: svg('<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4h-4"/>'),
  dl: svg('<path d="M12 4v11M7 10.5l5 5 5-5M5 19.5h14"/>'),
  open: svg('<path d="M13.5 4.5h6v6M19.5 4.5 11 13M18 14v4.5a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1H10"/>'),
  plus: svg('<path d="M12 5v14M5 12h14"/>'),
  home: svg('<path d="M4 11 12 4.5 20 11M6 9.5V19.5h12V9.5"/>'),
  globe: svg('<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.3 2.4 3.4 5.2 3.4 8.5s-1.1 6.1-3.4 8.5c-2.3-2.4-3.4-5.2-3.4-8.5S9.7 5.9 12 3.5z"/>'),
  more: svg('<circle cx="6" cy="12" r="1.2" fill="currentColor"/><circle cx="12" cy="12" r="1.2" fill="currentColor"/><circle cx="18" cy="12" r="1.2" fill="currentColor"/>'),
  annotate: svg('<path d="M5 4.5 19 10l-6 2-2 6z"/>'),
  pointer: svg('<path d="M5.5 4.5 18 9.5l-5.5 2-2 5.5z"/><path d="m13 13 5 5"/>'),
  pen: svg('<path d="M15.5 5.5 18.5 8.5 9 18l-4 1 1-4z"/><path d="m13.5 7.5 3 3"/>'),
  rect: svg('<rect x="4.5" y="6" width="15" height="12" rx="1.5"/>'),
  text: svg('<path d="M6 6.5h12M12 6.5v12"/>'),
  fork: svg('<circle cx="7" cy="5.5" r="2"/><circle cx="7" cy="18.5" r="2"/><circle cx="17" cy="8.5" r="2"/><path d="M7 7.5v9M17 10.5c0 3.5-4 3-8.5 6.5"/>'),
  toright: svg('<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M14.5 4.5v15M7 12h5M9.5 9.5 12 12l-2.5 2.5"/>'),
  pin: svg('<path d="M9 4.5h6M10 4.5v5.5L7 13.5h10L14 10V4.5M12 13.5v6"/>'),
  trash: svg('<path d="M5 7h14M10 7V5h4v2M7 7l.8 12a1 1 0 0 0 1 1h6.4a1 1 0 0 0 1-1L17 7M10.5 11v5M13.5 11v5"/>'),
  undo: svg('<path d="M9 7 4.5 11.5 9 16"/><path d="M4.5 11.5H15a4.5 4.5 0 0 1 0 9h-2"/>'),
  full: svg('<path d="M14 4.5h5.5V10M19.5 4.5 13.5 10.5M10 19.5H4.5V14M4.5 19.5l6-6"/>'),
  unfull: svg('<path d="M19.5 4.5 14 10M14 5.5V10h4.5M4.5 19.5 10 14M10 18.5V14H5.5"/>'),
};
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const iconBtn = (icon, label, onClick) => { const b = el('button', 'icon-btn', icon); b.type = 'button'; b.title = label; b.setAttribute('aria-label', label); if (onClick) b.addEventListener('click', onClick); return b; };
const store = { get(k, d) { try { return localStorage.getItem(k) ?? d; } catch (_) { return d; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (_) { /* ok */ } } };
const size = (n) => n == null ? '' : n < 1024 ? `${n} o` : n < 1 << 20 ? `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} Ko` : n < 1 << 30 ? `${(n / 1048576).toFixed(1)} Mo` : `${(n / 1073741824).toFixed(1)} Go`;
async function getJSON(url, opts) {
  const r = await fetch(url, { credentials: 'same-origin', ...opts });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}
const post = (url, data) => getJSON(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });

/* ───────── Volet ───────── */
const views = {};
let current = null;
function setTitle(content) { if (typeof content === 'string') title.textContent = content; else title.replaceChildren(content); }
function open(tool) {
  if (current === tool || !tool) { close(); return; }
  if (current) views[current]?.hide?.();
  current = tool;
  pane.hidden = false; top.hidden = false; placeTop();
  for (const [k, b] of Object.entries(buttons)) b.setAttribute('aria-pressed', String(k === tool));
  if (!views[tool]) views[tool] = BUILD[tool]();
  setTitle(views[tool].head ? views[tool].head : NAMES[tool]);
  for (const [k, v] of Object.entries(views)) v.root.hidden = k !== tool;
  actions.replaceChildren(...(views[tool].actions || []));
  views[tool].show?.();
  store.set('walter.tools', tool);
}
function close() {
  if (current) views[current]?.hide?.();
  current = null;
  pane.hidden = true; top.hidden = true;
  full(false);
  for (const b of Object.values(buttons)) b.setAttribute('aria-pressed', 'false');
  store.set('walter.tools', '');
}
// l'en-tête s'arrête avant les icônes de droite de la bande du haut (Outils, Documents…), qui restent cliquables
function placeTop() {
  if (top.hidden || window.innerWidth <= 760) return;
  const icons = [...$('topbar').children].filter((e) => e.offsetParent && Number(getComputedStyle(e).order) >= 9);
  if (!icons.length) { top.style.setProperty('--tp-top-r', '6px'); return; }   // plein écran : la bande du haut n'a plus d'icônes
  const left = Math.min(...icons.map((e) => e.getBoundingClientRect().left));
  const right = document.body.classList.contains('tools-full') ? window.innerWidth : pane.getBoundingClientRect().right;
  top.style.setProperty('--tp-top-r', `${Math.max(0, Math.round(right - left + 14))}px`);
}
window.addEventListener('resize', placeTop);
new ResizeObserver(placeTop).observe(pane);
function full(on) {
  document.body.classList.toggle('tools-full', on);
  fullBtn.setAttribute('aria-pressed', String(on));
  fullBtn.innerHTML = on ? I.unfull : I.full;
  fullBtn.title = on ? 'Quitter le plein écran' : 'Plein écran';
  setTimeout(() => { placeTop(); views.term?.fit?.(); views.browser?.resized?.(); }, 30);
}
if (!EMBED) for (const [k, b] of Object.entries(buttons)) b.addEventListener('click', () => open(k));
$('tp-close').addEventListener('click', close);
fullBtn.addEventListener('click', () => full(!document.body.classList.contains('tools-full')));
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || !current) return;
  if (views.browser?.annotating?.()) return;
  if (document.body.classList.contains('tools-full')) { full(false); return; }
  if (!pane.contains(document.activeElement) && !top.contains(document.activeElement)) close();
});

// largeur : poignée à gauche de la carte, gardée par navigateur (variable sur la grille du Portal)
(() => {
  const app = $('app');
  const w = store.get('walter.tools.w', '');
  if (w) app.style.setProperty('--tools-w', w);
  const h = pane.querySelector('.tp-resize');
  h.addEventListener('pointerdown', (e) => {
    e.preventDefault(); h.setPointerCapture(e.pointerId); document.body.classList.add('tools-resizing');
    const box = app.getBoundingClientRect();
    const move = (ev) => {
      const px = Math.max(320, Math.min(box.right - ev.clientX - 6, box.width * 0.78));
      app.style.setProperty('--tools-w', `${Math.round(px)}px`);
      views.term?.fit?.();
    };
    const up = () => { h.removeEventListener('pointermove', move); document.body.classList.remove('tools-resizing'); store.set('walter.tools.w', app.style.getPropertyValue('--tools-w')); views.term?.fit?.(); views.browser?.resized?.(); };
    h.addEventListener('pointermove', move); h.addEventListener('pointerup', up, { once: true });
  });
  h.addEventListener('dblclick', () => { app.style.removeProperty('--tools-w'); store.set('walter.tools.w', ''); views.term?.fit?.(); views.browser?.resized?.(); });
})();

/* ───────── Fichiers : arborescence + lecteur ───────── */
function buildFiles() {
  const root = el('div', 'tp-view');
  const pathBar = el('label', 'fs-path', I.dir);
  const input = noFill(el('input')); input.spellcheck = false; input.setAttribute('aria-label', 'Dossier');
  pathBar.append(input);
  const tree = el('div', 'fs-tree'); tree.setAttribute('role', 'tree');
  const viewer = el('div', 'fs-viewer'); viewer.hidden = true;
  root.append(pathBar, tree, viewer);
  body.append(root);
  let base = store.get('walter.tools.dir', '/root');
  let selected = null;

  const join = (dir, name) => (dir.endsWith('/') ? dir : dir + '/') + name;
  async function list(dir, container, depth) {
    container.replaceChildren(el('div', 'fs-note', 'Chargement…'));
    try {
      const j = await getJSON(`/tools/fs/list?path=${encodeURIComponent(dir)}`);
      const frag = document.createDocumentFragment();
      // À la racine, les dossiers qu'Ubuntu impose (Monsieur 16/12) sont rangés dans un dossier « Système Ubuntu »
      // affiché seulement ici : ils restent à leur vraie place, Linux ne fonctionne pas sans eux.
      const sys = j.path === '/' ? j.entries.filter((e) => isSystem(e.name)) : [];
      for (const e of j.entries) if (!sys.includes(e)) frag.append(row(j.path, e, depth));
      if (sys.length) frag.append(systemGroup(j.path, sys, depth));
      if (!j.entries.length) frag.append(Object.assign(el('div', 'fs-note'), { textContent: 'Dossier vide', style: `padding-left:${depth * 14 + 30}px` }));
      if (j.truncated) frag.append(el('div', 'fs-note', 'Liste tronquée (5 000 éléments)'));
      container.replaceChildren(frag);
      return j;
    } catch (err) {
      container.replaceChildren(Object.assign(el('div', 'fs-note'), { textContent: err.message, style: `padding-left:${depth * 14 + 30}px` }));
      return null;
    }
  }
  const SYSTEM = new Set(['bin', 'boot', 'dev', 'etc', 'home', 'lib', 'lib32', 'lib64', 'libx32', 'lost+found', 'media',
    'mnt', 'opt', 'proc', 'root', 'run', 'sbin', 'snap', 'srv', 'sys', 'tmp', 'usr', 'var', 'swapfile', 'swap.img']);
  const isSystem = (name) => SYSTEM.has(name) || name.endsWith('.usr-is-merged') || /^(initrd|vmlinuz)/.test(name);
  function systemGroup(dir, entries, depth) {
    const wrap = el('div');
    const r = el('div', 'fs-row dir');
    r.style.paddingLeft = `${depth * 14 + 6}px`;
    r.setAttribute('role', 'treeitem');
    r.title = 'Dossiers imposés par Ubuntu, laissés à la racine (regroupés ici pour l’affichage)';
    r.innerHTML = I.chev + I.dir;
    const n = el('span', 'n hid'); n.textContent = 'Système Ubuntu'; r.append(n);
    const m = el('span', 'm'); m.textContent = String(entries.length); r.append(m);
    const kids = el('div'); kids.hidden = true; kids.setAttribute('role', 'group');
    for (const e of entries) kids.append(row(dir, e, depth + 1));
    r.addEventListener('click', () => { kids.hidden = !kids.hidden; r.classList.toggle('open', !kids.hidden); });
    wrap.append(r, kids);
    return wrap;
  }
  function row(dir, e, depth) {
    const wrap = el('div');
    const r = el('div', `fs-row ${e.type === 'dir' ? 'dir' : ''}`);
    r.style.paddingLeft = `${depth * 14 + 6}px`;
    r.setAttribute('role', 'treeitem');
    r.title = join(dir, e.name) + (e.link ? ' (lien)' : '');
    r.innerHTML = (e.type === 'dir' ? I.chev : I.chev.replace('class="chev"', 'class="chev none"')) + (e.type === 'dir' ? I.dir : I.file);
    const n = el('span', `n${e.name.startsWith('.') ? ' hid' : ''}`); n.textContent = e.name + (e.link ? ' ↗' : '');
    r.append(n);
    if (e.type === 'file') { const m = el('span', 'm'); m.textContent = size(e.size); r.append(m); }
    wrap.append(r);
    const path = join(dir, e.name);
    if (e.type === 'dir') {
      const kids = el('div'); kids.hidden = true; kids.setAttribute('role', 'group'); wrap.append(kids);
      r.addEventListener('click', () => {
        const opening = kids.hidden;
        kids.hidden = !opening; r.classList.toggle('open', opening);
        if (opening && !kids.dataset.done) { kids.dataset.done = '1'; list(path, kids, depth + 1); }
      });
      r.addEventListener('dblclick', (ev) => { ev.preventDefault(); go(path); });
    } else {
      r.addEventListener('click', () => { if (selected) selected.classList.remove('sel'); selected = r; r.classList.add('sel'); view(path); });
    }
    return wrap;
  }
  async function go(dir) {
    const j = await list(dir, tree, 0);
    if (j) { base = j.path; input.value = j.path; store.set('walter.tools.dir', j.path); }
    viewer.hidden = true; tree.hidden = false; pathBar.hidden = false;
  }
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); go(input.value.trim() || '/'); } });

  async function view(path) {
    viewer.hidden = false; tree.hidden = true; pathBar.hidden = true;
    const head = el('div', 'fs-vhead');
    const vbody = el('div', 'fs-vbody');
    head.append(iconBtn(I.left, 'Retour à l’arborescence', () => { viewer.hidden = true; tree.hidden = false; pathBar.hidden = false; }));
    const nm = el('span', 'nm'); nm.textContent = path; nm.title = path; head.append(nm);
    viewer.replaceChildren(head, vbody);
    vbody.append(el('div', 'fs-bin', 'Chargement…'));
    let j;
    try { j = await getJSON(`/tools/fs/read?path=${encodeURIComponent(path)}`); } catch (err) { vbody.replaceChildren(Object.assign(el('div', 'fs-bin'), { textContent: err.message })); return; }
    const raw = `/tools/fs/raw?path=${encodeURIComponent(j.path)}`;
    const sz = el('span', 'sz'); sz.textContent = size(j.size); head.append(sz);
    const o = el('a', 'icon-btn', I.open); o.href = raw; o.target = '_blank'; o.rel = 'noopener'; o.title = 'Ouvrir dans un onglet';
    const d = el('a', 'icon-btn', I.dl); d.href = `${raw}&dl=1`; d.title = 'Télécharger'; d.setAttribute('download', j.name);
    head.append(o, d);
    if (j.kind === 'image') {
      const box = el('div', 'fs-img'); const img = el('img'); img.src = raw; img.alt = j.name; box.append(img); vbody.replaceChildren(box);
    } else if (j.kind === 'text') {
      const lines = j.text.split('\n');
      if (lines.length > 1 && lines[lines.length - 1] === '') lines.pop();
      const pre = el('div', 'fs-code');
      const ln = el('div', 'ln'); ln.textContent = lines.map((_, i) => i + 1).join('\n');
      const tx = el('div', 'tx'); tx.textContent = lines.join('\n');
      pre.append(ln, tx);
      vbody.replaceChildren(pre);
      if (j.truncated) vbody.append(el('div', 'fs-bin', 'Affichage limité au premier Mo — téléchargez le fichier pour la suite.'));
    } else {
      vbody.replaceChildren(Object.assign(el('div', 'fs-bin'), { textContent: `Fichier binaire (${j.mime || 'type inconnu'}, ${size(j.size)}) : ouvrez-le ou téléchargez-le.` }));
    }
  }
  const acts = [iconBtn(I.up, 'Dossier parent', () => go(base.replace(/\/[^/]+\/?$/, '') || '/')),
    iconBtn(I.home, 'Dossier /root', () => go('/root')),
    iconBtn(I.reload, 'Actualiser', () => go(base))];
  go(base);
  return { root, actions: acts };
}

/* ───────── Terminal : un shell de connexion sur la VM, gardé par le moteur entre deux chargements ───────── */
function loadScript(src) {
  return new Promise((res, rej) => { const s = el('script'); s.src = src; s.onload = res; s.onerror = () => rej(new Error(src)); document.head.append(s); });
}
let xtermReady = null;
function loadXterm() {
  if (!xtermReady) {
    const l = el('link'); l.rel = 'stylesheet'; l.href = XTERM.css; document.head.append(l);
    xtermReady = loadScript(XTERM.js).then(() => Promise.all([loadScript(XTERM.fit), loadScript(XTERM.links)]));
  }
  return xtermReady;
}
function buildTerm() {
  const root = el('div', 'tp-view');
  const wrap = el('div', 'tm-wrap');
  root.append(wrap); body.append(root);
  let term = null, fit = null, ws = null, ended = false, retry = 0;
  const v = { root };
  const send = (s) => { if (ws && ws.readyState === 1) ws.send(s); };
  function sendSize() { if (term) send('\x00' + JSON.stringify({ cols: term.cols, rows: term.rows })); }
  v.fit = () => { if (term && !root.hidden && wrap.clientWidth) { try { fit.fit(); } catch (_) { /* ok */ } sendSize(); } };
  function connect(fresh = false) {
    ended = false;
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${proto}//${location.host}/tools/term?id=main&cols=${term.cols}&rows=${term.rows}${fresh ? '&fresh=1' : ''}`);
    ws.onopen = () => { retry = 0; sendSize(); };
    ws.onmessage = (e) => {
      const s = String(e.data);
      if (s.includes('\x1b]777;walter-ended\x07')) ended = true;
      term.write(s);
    };
    ws.onclose = (e) => {
      if (e.code === 4401) { term.write('\r\n\x1b[31m[connexion refusée : reconnectez-vous au Portal]\x1b[0m\r\n'); return; }
      if (ended) return;
      term.write('\r\n\x1b[90m[connexion perdue — reconnexion…]\x1b[0m\r\n');
      setTimeout(() => { if (!ended) { term.reset(); connect(); } }, Math.min(8000, 800 * 2 ** retry++));
    };
  }
  async function start() {
    try { await loadXterm(); } catch (err) { wrap.textContent = `Terminal indisponible (${err.message})`; return; }
    term = new window.Terminal({
      cursorBlink: true, fontSize: 13, fontFamily: 'ui-monospace,SFMono-Regular,Menlo,Consolas,"DejaVu Sans Mono",monospace',
      lineHeight: 1.2, scrollback: 10000, allowProposedApi: true, macOptionIsMeta: true,
      theme: { background: '#141414', foreground: '#e3e3e3', cursor: '#e3e3e3', selectionBackground: 'rgba(255,255,255,.22)',
        black: '#1e1e1e', brightBlack: '#6e6e6e' } });
    fit = new window.FitAddon.FitAddon();
    term.loadAddon(fit);
    term.loadAddon(new window.WebLinksAddon.WebLinksAddon((_, uri) => window.open(uri, '_blank', 'noopener')));
    term.open(wrap);
    try { fit.fit(); } catch (_) { /* ok */ }
    term.onData((d) => { if (ended) { if (d === '\r') { term.reset(); connect(true); } return; } send(d); });
    term.onResize(sendSize);
    new ResizeObserver(() => v.fit()).observe(wrap);
    connect();
    term.focus();
  }
  v.show = () => { if (!term) start(); else { v.fit(); term.focus(); } };
  v.actions = [iconBtn(I.plus, 'Nouveau shell (ferme celui-ci)', () => { if (!term) return; term.reset(); try { ws.onclose = null; ws.close(); } catch (_) { /* ok */ } connect(true); term.focus(); })];
  return v;
}

/* ───────── Navigateur : les onglets de Browse (Chromium, session « portal ») pilotés depuis le volet ───────── */
const VIEWPORTS = [
  { id: 'fit', label: 'Adaptée au volet' },
  { id: 'desktop', label: 'Ordinateur', w: 1280, h: 800 },
  { id: 'tablet', label: 'Tablette', w: 820, h: 1180 },
  { id: 'phone', label: 'Téléphone', w: 390, h: 844 },
];
function buildBrowser() {
  const root = el('div', 'tp-view');
  const v = { root };
  // en-tête : les onglets (comme Claude Code), + nouvel onglet
  const tabsBar = el('div', 'br-tabs');
  v.head = tabsBar;
  // barre : précédent, suivant, actualiser, adresse, annoter, menu
  const bar = el('div', 'br-bar');
  const url = noFill(el('input', 'br-url')); url.type = 'text'; url.placeholder = 'Adresse ou recherche'; url.spellcheck = false; url.setAttribute('aria-label', 'Adresse');
  const annBtn = iconBtn(I.annotate, 'Annoter la page pour W.Alter', () => (annotation ? stopAnnotate() : startAnnotate()));
  annBtn.setAttribute('aria-pressed', 'false');
  const moreBtn = iconBtn(I.more, 'Plus', () => toggleMenu());
  moreBtn.setAttribute('aria-expanded', 'false');
  const menu = el('div', 'br-menu'); menu.hidden = true; menu.setAttribute('role', 'menu');
  bar.append(iconBtn(I.back, 'Précédent', () => act({ a: 'back' }, 400)), iconBtn(I.fwd, 'Suivant', () => act({ a: 'forward' }, 400)),
    iconBtn(I.reload, 'Actualiser', () => act({ a: 'reload' }, 600)), url, annBtn, moreBtn, menu);
  const err = el('div', 'br-err'); err.hidden = true;
  const stage = el('div', 'br-stage');
  const img = el('img'); img.tabIndex = 0; img.alt = 'Page du navigateur'; img.hidden = true; img.draggable = false;
  const empty = el('div', 'br-empty', '<div>Saisissez une adresse ou une recherche.</div><div style="font-size:12.5px;color:var(--faint)">Le navigateur Chromium de Walter, sur la VM : cliquez dans la page puis tapez au clavier.</div>');
  const busy = el('div', 'br-busy'); busy.hidden = true;
  stage.append(img, empty, busy);
  root.append(bar, err, stage); body.append(root);

  let state = { tabs: [], current: null, viewport: [1280, 720] };
  let hash = '', timer = null, alive = false, lastObj = null, inflight = false, annotation = null;
  let vpMode = store.get('walter.tools.vp', 'fit');
  let linksHere = store.get('walter.tools.links', '0') === '1';
  const fail = (m) => { err.textContent = m || ''; err.hidden = !m; };

  /* onglets */
  function renderTabs() {
    const frag = document.createDocumentFragment();
    for (const t of state.tabs) {
      const b = el('div', `br-tab${t.key === state.current ? ' on' : ''}`, I.globe);
      b.setAttribute('role', 'tab'); b.title = t.url || 'Nouvel onglet';
      const tt = el('span', 'tt'); tt.textContent = t.title || t.url.replace(/^https?:\/\//, '') || 'Nouvel onglet';
      const x = el('span', 'x', I.close); x.title = 'Fermer l’onglet';
      x.addEventListener('click', async (e) => { e.stopPropagation(); setState(await post('/tools/browser/tab', { op: 'close', key: t.key })); hash = ''; shot(); });
      b.addEventListener('click', async () => { if (t.key === state.current) return; setState(await post('/tools/browser/tab', { op: 'select', key: t.key })); hash = ''; shot(); });
      b.append(tt, x); frag.append(b);
    }
    frag.append(iconBtn(I.plus, 'Nouvel onglet', () => newTab()));
    tabsBar.replaceChildren(frag);
  }
  function setState(s) {
    if (!s || !Array.isArray(s.tabs)) return;
    state = s; renderTabs();
    const t = s.tabs.find((x) => x.key === s.current);
    if (document.activeElement !== url) url.value = t ? t.url : '';
    if (!t) { img.hidden = true; empty.hidden = false; }
  }
  async function newTab(u) {
    try { setState(await post('/tools/browser/tab', { op: 'new', ...(u ? { url: u } : {}) })); hash = ''; await shot(); if (!u) url.focus(); }
    catch (e) { fail(e.message); }
  }
  v.openUrl = async (u) => { if (current !== 'browser') open('browser'); await refreshState(); await newTab(u); };

  /* image de la page : JPEG relevé ~1,5 fois par seconde tant que le volet est visible */
  async function shot() {
    if (inflight || annotation) return;
    inflight = true;
    try {
      const r = await fetch(`/tools/browser/shot?h=${hash}`, { credentials: 'same-origin', cache: 'no-store' });
      if (r.status === 204 && r.headers.get('X-Empty')) { img.hidden = true; empty.hidden = false; return; }
      if (!r.ok) { const j = await r.json().catch(() => ({})); fail(j.error || `HTTP ${r.status}`); return; }
      fail('');
      const key = r.headers.get('X-Tab');
      const t = state.tabs.find((x) => x.key === key);
      if (t) {
        const u = decodeURIComponent(r.headers.get('X-Url') || ''), ti = decodeURIComponent(r.headers.get('X-Title') || '');
        if (u !== t.url || ti !== t.title) { t.url = u; t.title = ti; renderTabs(); }
        if (document.activeElement !== url) url.value = u;
      }
      if (r.status === 200) {
        hash = r.headers.get('X-Hash') || '';
        const o = URL.createObjectURL(await r.blob());
        img.onload = () => { if (lastObj && lastObj !== o) URL.revokeObjectURL(lastObj); lastObj = o; };
        img.src = o; img.hidden = false; empty.hidden = true;
      }
    } catch (e) { fail(e.message); } finally { inflight = false; }
  }
  function loop() {
    clearTimeout(timer);
    if (!alive) return;
    if (!document.hidden) shot();
    timer = setTimeout(loop, 650);
  }
  async function act(a, wait = 150) {
    try { busy.hidden = false; await post('/tools/browser/act', a); fail(''); }
    catch (e) { fail(e.message); } finally { busy.hidden = true; }
    setTimeout(shot, wait);
  }
  async function nav(u) {
    busy.hidden = false; fail('');
    try { const j = await post('/tools/browser/nav', { url: u }); setState(j); url.value = j.url || u; url.blur(); hash = ''; await shot(); img.focus(); }
    catch (e) { fail(e.message); } finally { busy.hidden = true; }
  }
  async function refreshState() { try { setState(await getJSON('/tools/browser/state')); } catch (e) { fail(e.message); } }
  url.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); nav(url.value); } if (e.key === 'Escape') { url.blur(); } });
  url.addEventListener('focus', () => url.select());

  /* taille de la page : adaptée au volet (par défaut) ou un appareil */
  let vpTimer = null, vpSent = '';
  function wantedViewport() {
    const p = VIEWPORTS.find((x) => x.id === vpMode) || VIEWPORTS[0];
    if (p.w) return [p.w, p.h];
    return [Math.round(stage.clientWidth), Math.round(stage.clientHeight)];
  }
  function applyViewport(now = false) {
    clearTimeout(vpTimer);
    vpTimer = setTimeout(async () => {
      const [w, h] = wantedViewport();
      if (w < 200 || h < 200) return;
      const k = `${w}x${h}`;
      if (k === vpSent) return;
      vpSent = k;
      try { setState(await post('/tools/browser/tab', { op: 'viewport', width: w, height: h })); hash = ''; shot(); } catch (e) { fail(e.message); }
    }, now ? 0 : 350);
  }
  v.resized = () => { if (alive && vpMode === 'fit') applyViewport(); };
  new ResizeObserver(() => v.resized()).observe(stage);

  /* menu ⋯ (comme Claude Code) */
  function currentUrl() { return (state.tabs.find((x) => x.key === state.current) || {}).url || ''; }
  function item(label, fn, opts = {}) {
    const b = el('button', opts.cls || ''); b.type = 'button'; b.setAttribute('role', 'menuitem');
    if ('check' in opts) b.append(Object.assign(el('span', 'chk'), { textContent: opts.check ? '✓' : '' }));
    b.append(document.createTextNode(label));
    if (opts.value) b.append(Object.assign(el('span', 'v'), { textContent: opts.value }));
    b.addEventListener('click', (e) => { e.stopPropagation(); fn(b); });
    return b;
  }
  let subOpen = false;
  function renderMenu() {
    const vp = VIEWPORTS.find((x) => x.id === vpMode) || VIEWPORTS[0];
    const vpInfo = vp.w ? `${vp.w}×${vp.h}` : `${state.viewport[0]}×${state.viewport[1]}`;
    menu.replaceChildren(
      item('Ouvrir dans votre navigateur', () => { const u = currentUrl(); if (u) window.open(u, '_blank', 'noopener'); toggleMenu(false); }),
      item('Copier le lien', async () => { try { await navigator.clipboard.writeText(currentUrl()); } catch (_) { /* ok */ } toggleMenu(false); }),
      item('Enregistrer la capture', () => { if (img.src) { const a = el('a'); a.href = img.src; a.download = `capture-${Date.now()}.jpg`; a.click(); } toggleMenu(false); }),
      el('hr'),
      item('Taille de la page', () => { subOpen = !subOpen; renderMenu(); }, { value: `${vp.label} · ${vpInfo} ${subOpen ? '▾' : '›'}` }),
      ...(subOpen ? VIEWPORTS.map((p) => item(p.w ? `${p.label} (${p.w}×${p.h})` : p.label, () => {
        vpMode = p.id; store.set('walter.tools.vp', p.id); vpSent = ''; applyViewport(true); subOpen = false; toggleMenu(false);
      }, { check: p.id === vpMode, cls: 'sub' })) : []),
      el('hr'),
      item('Ouvrir les liens des réponses ici', () => { linksHere = !linksHere; store.set('walter.tools.links', linksHere ? '1' : '0'); renderMenu(); }, { check: linksHere }),
      el('hr'),
      item('Effacer les données de navigation', async () => {
        toggleMenu(false);
        if (!confirm('Fermer tous les onglets du navigateur du Portal et effacer les données de sa session ?')) return;
        try { setState(await post('/tools/browser/tab', { op: 'clear' })); hash = ''; vpSent = ''; } catch (e) { fail(e.message); }
      }, { cls: 'danger' }),
    );
  }
  function toggleMenu(on = menu.hidden) {
    menu.hidden = !on; moreBtn.setAttribute('aria-expanded', String(on));
    if (on) { subOpen = false; renderMenu(); }
  }
  document.addEventListener('click', (e) => { if (!menu.hidden && !menu.contains(e.target) && !moreBtn.contains(e.target)) toggleMenu(false); });

  // liens des réponses de W.Alter ouverts dans ce navigateur (option du menu)
  document.addEventListener('click', (e) => {
    if (!linksHere || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const a = e.target.closest && e.target.closest('#thread a[href]');
    if (!a || !/^https?:/.test(a.href) || a.href.startsWith(location.origin)) return;
    e.preventDefault(); e.stopPropagation();
    v.openUrl(a.href);
  }, true);

  /* page : clic, molette, clavier, coller */
  function box() {     // rectangle réellement occupé par l'image (object-fit: contain, calée en haut)
    const r = img.getBoundingClientRect();
    const nw = img.naturalWidth || state.viewport[0], nh = img.naturalHeight || state.viewport[1];
    const k = Math.min(r.width / nw, r.height / nh);
    const w = nw * k, h = nh * k;
    return { x: r.left + (r.width - w) / 2, y: r.top, w, h, k, nw, nh };
  }
  const at = (e) => { const b = box(); return { x: Math.round((e.clientX - b.x) / b.k), y: Math.round((e.clientY - b.y) / b.k) }; };
  const inside = (e) => { const b = box(); return e.clientX >= b.x && e.clientX <= b.x + b.w && e.clientY >= b.y && e.clientY <= b.y + b.h; };
  img.addEventListener('click', (e) => { img.focus(); if (inside(e)) act({ a: 'click', ...at(e) }, 250); });
  let wheel = { dx: 0, dy: 0, t: null, p: null };
  img.addEventListener('wheel', (e) => {
    e.preventDefault();
    const k = box().k;
    wheel.dx += e.deltaX / k; wheel.dy += e.deltaY / k; wheel.p = at(e);
    if (!wheel.t) wheel.t = setTimeout(() => { const w = wheel; wheel = { dx: 0, dy: 0, t: null, p: null }; act({ a: 'scroll', dx: Math.round(w.dx), dy: Math.round(w.dy), ...w.p }, 60); }, 90);
  }, { passive: false });
  let typed = '', typeT = null;
  const flush = () => { clearTimeout(typeT); typeT = null; if (typed) { const t = typed; typed = ''; act({ a: 'type', text: t }); } };
  const SPECIAL = new Set(['Enter', 'Backspace', 'Tab', 'Escape', 'Delete', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Home', 'End', 'PageUp', 'PageDown']);
  img.addEventListener('keydown', (e) => {
    const mod = e.ctrlKey || e.metaKey || e.altKey;
    if (!mod && e.key.length === 1) { e.preventDefault(); typed += e.key; clearTimeout(typeT); typeT = setTimeout(flush, 120); return; }
    if (mod && ['v', 'c'].includes(e.key.toLowerCase())) return;   // coller : événement paste ci-dessous
    if (SPECIAL.has(e.key) || (mod && e.key.length === 1)) {
      e.preventDefault(); e.stopPropagation(); flush();
      const combo = [e.ctrlKey || e.metaKey ? 'Control' : '', e.altKey ? 'Alt' : '', e.shiftKey && mod ? 'Shift' : '', e.key.length === 1 ? e.key.toLowerCase() : e.key].filter(Boolean).join('+');
      act({ a: 'key', key: combo });
    }
  });
  img.addEventListener('paste', (e) => { const t = e.clipboardData?.getData('text'); if (t) { e.preventDefault(); flush(); act({ a: 'type', text: t }); } });
  document.addEventListener('visibilitychange', () => { if (!document.hidden && alive) shot(); });

  /* annotation (comme Claude Code) : la page se fige ; désigner un élément, dessiner, encadrer, écrire ; puis
     « Joindre » enregistre l'image annotée sur la VM et met son chemin dans la saisie de la conversation */
  function startAnnotate() {
    if (img.hidden || !img.naturalWidth) { fail('Ouvrez d’abord une page à annoter.'); return; }
    toggleMenu(false);
    const b = box(), s = stage.getBoundingClientRect();
    const canvas = el('canvas', 'br-ann');
    canvas.width = b.nw; canvas.height = b.nh;
    Object.assign(canvas.style, { left: `${b.x - s.left}px`, top: `${b.y - s.top}px`, width: `${b.w}px`, height: `${b.h}px` });
    const tools = el('div', 'br-tools');
    const ctx = canvas.getContext('2d');
    annotation = { canvas, tools, ctx, shapes: [], tool: 'pen', draft: null, page: currentUrl() };
    const toolBtns = {};
    const pick = (t) => { annotation.tool = t; canvas.dataset.tool = t; for (const [k, x] of Object.entries(toolBtns)) x.setAttribute('aria-pressed', String(k === t)); };
    for (const [k, icon, label] of [['el', I.pointer, 'Désigner un élément de la page'], ['pen', I.pen, 'Dessiner'], ['rect', I.rect, 'Encadrer'], ['text', I.text, 'Écrire']]) {
      toolBtns[k] = iconBtn(icon, label, () => pick(k)); tools.append(toolBtns[k]);
    }
    const undo = iconBtn(I.undo, 'Annuler le dernier ajout (Ctrl+Z)', () => { annotation.shapes.pop(); redraw(); });
    const send = el('button', 'send'); send.type = 'button'; send.textContent = 'Joindre'; send.title = 'Joindre la capture annotée à la conversation';
    send.addEventListener('click', attach);
    tools.append(el('span', 'sep'), undo, send, iconBtn(I.close, 'Quitter l’annotation (Échap)', stopAnnotate));
    stage.append(canvas, tools);
    pick('pen');
    annBtn.setAttribute('aria-pressed', 'true');
    const pt = (e) => { const r = canvas.getBoundingClientRect(); return { x: (e.clientX - r.left) * canvas.width / r.width, y: (e.clientY - r.top) * canvas.height / r.height }; };
    canvas.addEventListener('pointerdown', async (e) => {
      const p = pt(e), t = annotation.tool;
      if (t === 'el') {
        try {
          const j = await post('/tools/browser/act', { a: 'inspect', x: p.x, y: p.y });
          if (j.el && annotation) { annotation.shapes.push({ type: 'el', n: annotation.shapes.filter((x) => x.type === 'el').length + 1, ...j.el }); redraw(); }
        } catch (er) { fail(er.message); }
        return;
      }
      if (t === 'text') { e.preventDefault(); textAt(p, e); return; }
      try { canvas.setPointerCapture(e.pointerId); } catch (_) { /* ok */ }
      annotation.draft = t === 'pen' ? { type: 'pen', pts: [p] } : { type: 'rect', x: p.x, y: p.y, w: 0, h: 0 };
    });
    canvas.addEventListener('pointermove', (e) => {
      const d = annotation && annotation.draft; if (!d) return;
      const p = pt(e);
      if (d.type === 'pen') d.pts.push(p); else { d.w = p.x - d.x; d.h = p.y - d.y; }
      redraw();
    });
    canvas.addEventListener('pointerup', () => { const d = annotation && annotation.draft; if (d) { annotation.shapes.push(d); annotation.draft = null; redraw(); } });
    annotation.key = (e) => {
      if (document.activeElement && document.activeElement.classList.contains('br-text')) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); annotation.shapes.pop(); redraw(); }
      if (e.key === 'Escape') stopAnnotate();
    };
    document.addEventListener('keydown', annotation.key);
  }
  function textAt(p, e) {
    const s = stage.getBoundingClientRect();
    const input = noFill(el('input', 'br-text')); input.placeholder = 'Votre note…';
    Object.assign(input.style, { left: `${e.clientX - s.left}px`, top: `${e.clientY - s.top - 14}px` });
    stage.append(input); setTimeout(() => input.focus(), 0);
    let gone = false;
    const done = (keep) => {
      if (gone) return; gone = true;
      if (keep && annotation && input.value.trim()) { annotation.shapes.push({ type: 'text', x: p.x, y: p.y, text: input.value.trim() }); redraw(); }
      input.remove();
    };
    input.addEventListener('keydown', (ev) => { ev.stopPropagation(); if (ev.key === 'Enter') done(true); if (ev.key === 'Escape') done(false); });
    input.addEventListener('blur', () => done(true));
  }
  function redraw(ctx = annotation.ctx) {
    const c = ctx.canvas;
    if (ctx === annotation.ctx) ctx.clearRect(0, 0, c.width, c.height);
    const lw = Math.max(2, c.width / 400);
    for (const s of [...annotation.shapes, ...(annotation.draft ? [annotation.draft] : [])]) {
      ctx.lineJoin = 'round'; ctx.lineCap = 'round';
      if (s.type === 'pen') {
        ctx.strokeStyle = '#ff4d4f'; ctx.lineWidth = lw * 1.4; ctx.beginPath();
        s.pts.forEach((q, i) => (i ? ctx.lineTo(q.x, q.y) : ctx.moveTo(q.x, q.y))); ctx.stroke();
      } else if (s.type === 'rect') {
        ctx.strokeStyle = '#ff4d4f'; ctx.lineWidth = lw * 1.4; ctx.strokeRect(s.x, s.y, s.w, s.h);
      } else if (s.type === 'text') {
        const fs = Math.max(16, c.width / 55);
        ctx.font = `600 ${fs}px ui-sans-serif,system-ui,sans-serif`;
        const w = ctx.measureText(s.text).width;
        ctx.fillStyle = '#ff4d4f'; ctx.beginPath(); ctx.roundRect(s.x - 6, s.y - fs, w + 12, fs * 1.4, 6); ctx.fill();
        ctx.fillStyle = '#fff'; ctx.fillText(s.text, s.x, s.y + fs * 0.1);
      } else if (s.type === 'el') {
        ctx.strokeStyle = '#2f7cf6'; ctx.lineWidth = lw; ctx.fillStyle = 'rgba(47,124,246,.12)';
        ctx.fillRect(s.x, s.y, s.w, s.h); ctx.strokeRect(s.x, s.y, s.w, s.h);
        const fs = Math.max(13, c.width / 80), r = fs * 0.95;
        const cx = Math.max(r, s.x), cy = Math.max(r, s.y);
        ctx.fillStyle = '#2f7cf6'; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#fff'; ctx.font = `700 ${fs}px ui-sans-serif,system-ui,sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.fillText(String(s.n), cx, cy + 1); ctx.textAlign = 'start'; ctx.textBaseline = 'alphabetic';
      }
    }
  }
  function stopAnnotate() {
    if (!annotation) return;
    document.removeEventListener('keydown', annotation.key);
    annotation.canvas.remove(); annotation.tools.remove();
    stage.querySelectorAll('.br-text').forEach((x) => x.remove());
    annotation = null; annBtn.setAttribute('aria-pressed', 'false'); hash = ''; shot();
  }
  v.annotating = () => !!annotation;
  async function attach(e) {
    const btn = e.currentTarget; btn.disabled = true; btn.textContent = 'Enregistrement…';
    try {
      const out = el('canvas'); out.width = annotation.canvas.width; out.height = annotation.canvas.height;
      const o = out.getContext('2d'); o.drawImage(img, 0, 0, out.width, out.height); redraw(o);
      const j = await post('/tools/browser/annotation', { png: out.toDataURL('image/png') });
      const els = annotation.shapes.filter((s) => s.type === 'el');
      const notes = annotation.shapes.filter((s) => s.type === 'text').map((s) => `« ${s.text} »`);
      const lines = [`[Capture annotée du navigateur du Portal (page ${annotation.page || 'sans adresse'}), enregistrée ici : ${j.path}]`];
      for (const s of els) lines.push(`[Élément ${s.n} désigné : <${s.sel}>${s.text ? ` « ${s.text} »` : ''}]`);
      if (notes.length) lines.push(`[Notes écrites sur la capture : ${notes.join(', ')}]`);
      const input = $('input');
      input.value = lines.join('\n') + '\n\n' + input.value;
      input.dispatchEvent(new Event('input', { bubbles: true }));
      stopAnnotate();
      if (document.body.classList.contains('tools-full')) full(false);
      input.focus(); input.setSelectionRange(input.value.length, input.value.length);
    } catch (er) { fail(er.message); btn.disabled = false; btn.textContent = 'Joindre'; }
  }

  v.show = async () => { alive = true; hash = ''; await refreshState(); if (vpMode === 'fit') { vpSent = ''; applyViewport(true); } loop(); };
  v.hide = () => { alive = false; clearTimeout(timer); toggleMenu(false); if (annotation) stopAnnotate(); };
  return v;
}

/* ───────── 2e conversation, à droite (Monsieur 01/12) : le Portal lui-même, réduit (?pane=1), dans la carte ───────── */
const chatTitle = () => { try { return views.chat.frame.contentDocument.getElementById('title').textContent.trim(); } catch (_) { return ''; } };
const chatSid = () => { try { const m = /^#\/c\/(.+)$/.exec(views.chat.frame.contentWindow.location.hash); return m ? decodeURIComponent(m[1]) : ''; } catch (_) { return ''; } };
function buildChat() {
  const root = el('div', 'tp-view');
  const frame = el('iframe', 'ch-frame'); frame.title = 'Conversation de droite'; frame.style.visibility = 'hidden';
  let loaded = false;
  frame.addEventListener('load', () => { loaded = true; frame.style.visibility = ''; });
  root.append(frame); body.append(root);
  const v = { root, frame };
  const head = el('div', 'ch-title'); head.textContent = 'Conversation';
  v.head = head;
  let timer = null, seen = '';
  function watch() {      // titre + conversation affichée, gardée pour le prochain chargement du Portal
    const sid = chatSid(), t = chatTitle() || 'Nouvelle conversation';
    if (head.textContent !== t) head.textContent = t;
    if (sid !== seen) { seen = sid; store.set('walter.tools.chat', sid); window.walterChat?.refresh?.(); }
  }
  v.openSid = (sid) => {
    const h = sid ? `#/c/${sid}` : '';
    if (!frame.src || !loaded) { loaded = false; frame.src = `/?pane=1${h}`; return; }   // pas encore chargé : on recharge sur la bonne
    try { if (sid) frame.contentWindow.location.hash = h; else frame.contentWindow.walterChat?.fresh?.(); } catch (_) { frame.src = `/?pane=1${h}`; }
  };
  v.show = () => { if (!frame.src) v.openSid(store.get('walter.tools.chat', '')); clearInterval(timer); timer = setInterval(watch, 800); };
  v.hide = () => { clearInterval(timer); };
  v.actions = [
    iconBtn(I.newchat, 'Nouvelle conversation à droite', () => v.openSid('')),
    iconBtn(I.toleft, 'Ouvrir cette conversation à gauche', () => {
      const sid = chatSid(); if (!sid) return;
      window.walterChat?.open?.(sid); v.openSid(''); close();
    }),
  ];
  return v;
}
function openChat(sid) {
  if (current !== 'chat') open('chat');
  views.chat.openSid(sid);
}

/* ───────── Menu ⋯ des conversations de la liste (Monsieur 01/12) ───────── */
const smenu = el('div', 'sess-menu'); smenu.hidden = true; smenu.setAttribute('role', 'menu');
document.body.append(smenu);
let smenuFor = null;
async function v1(body) {
  const r = await fetch('/v1', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ version: 1, ...body }) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error?.message || j.error?.code || `HTTP ${r.status}`);
  return j;
}
function closeSmenu() { smenu.hidden = true; if (smenuFor) smenuFor.setAttribute('aria-expanded', 'false'); smenuFor = null; }
function sessionMenu(s, anchor) {
  if (smenuFor === anchor) { closeSmenu(); return; }
  closeSmenu();
  const run = (fn) => async (e) => { e.stopPropagation(); closeSmenu(); try { await fn(); } catch (er) { alert(er.message); } };
  const item = (icon, label, fn, cls = '') => { const b = el('button', cls, icon); b.type = 'button'; b.setAttribute('role', 'menuitem'); b.append(document.createTextNode(label)); b.addEventListener('click', run(fn)); return b; };
  const C = window.walterChat || {};
  smenu.replaceChildren(
    item(I.pen, 'Renommer', () => C.rename?.(s)),
    item(I.fork, 'Bifurquer', async () => { const r = await v1({ op: 'session.fork', session_id: s.session_id }); await C.refresh?.(); C.open?.(r.session_id); }),
    item(I.toright, 'Ouvrir à droite', () => openChat(s.session_id)),
    item(I.pin, s.pinned ? 'Désépingler' : 'Épingler', async () => { await v1({ op: 'session.pin', session_id: s.session_id, pinned: !s.pinned }); await C.refresh?.(); }),
    el('hr'),
    item(I.trash, 'Supprimer', async () => {
      if (!confirm(`Supprimer « ${s.title || 'Nouvelle conversation'} » de la liste ?`)) return;
      await v1({ op: 'session.delete', session_id: s.session_id });
      if (C.current?.() === s.session_id) C.fresh?.();
      if (views.chat && chatSid() === s.session_id) views.chat.openSid('');
      await C.refresh?.();
    }, 'danger'),
  );
  smenu.hidden = false;
  const r = anchor.getBoundingClientRect();
  const w = smenu.offsetWidth, h = smenu.offsetHeight;
  smenu.style.left = `${Math.max(8, Math.min(window.innerWidth - w - 8, r.left))}px`;
  smenu.style.top = `${r.bottom + 4 + h > window.innerHeight - 8 ? Math.max(8, r.top - h - 4) : r.bottom + 4}px`;
  smenuFor = anchor; anchor.setAttribute('aria-expanded', 'true');
}
if (!EMBED) {
  window.walterSessionMenu = sessionMenu;
  document.addEventListener('pointerdown', (e) => { if (!smenu.hidden && !smenu.contains(e.target) && e.target !== smenuFor) closeSmenu(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !smenu.hidden) { e.stopPropagation(); closeSmenu(); } }, true);
  window.addEventListener('resize', closeSmenu);
  $('sessions')?.addEventListener('scroll', closeSmenu, { passive: true });
}

/* ───────── Volet de la conversation : zones repliables, Décisions (10/12), Contexte, Sous-tâches (Monsieur 01/12) ─────────
   Contexte = ce que le prochain appel du modèle emporterait (op session.context, estimation du moteur) ;
   Sous-tâches = sous-agents et tâches de fond de la conversation (op session.tasks). Lu seulement volet ouvert. */
const insp = $('portal-inspector');
if (insp && !EMBED) {
  const KEY = 'walter.insp.closed';
  let closed = new Set(); try { closed = new Set(JSON.parse(store.get(KEY, '[]'))); } catch (_) { /* ok */ }
  const CHEV = '<svg class="insp-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="m8 10 4 4 4-4"/></svg>';
  insp.querySelectorAll('.insp-sec').forEach((sec) => {
    const h = sec.querySelector('.insp-h');
    h.insertAdjacentHTML('beforeend', CHEV);
    const set = (shut) => { sec.classList.toggle('shut', shut); h.setAttribute('aria-expanded', String(!shut)); };
    set(closed.has(sec.dataset.sec));
    h.addEventListener('click', () => {
      const shut = !sec.classList.contains('shut'); set(shut);
      shut ? closed.add(sec.dataset.sec) : closed.delete(sec.dataset.sec);
      store.set(KEY, JSON.stringify([...closed]));
    });
  });
  const none = $('insp-none');
  const reflectNone = () => { none.hidden = [...insp.querySelectorAll('.insp-sec')].some(s => !s.hidden); };
  document.addEventListener('walter:inspector', reflectNone);

  const k = (n) => n >= 1e6 ? (n / 1e6).toFixed(1).replace('.', ',') + ' M' : n >= 1000 ? (n / 1000).toFixed(n >= 1e5 ? 0 : 1).replace('.', ',') + ' k' : String(n);
  const pct = (n, d) => d ? Math.round(n / d * 1000) / 10 : 0;
  const pctTxt = (p) => String(p).replace('.', ',') + ' %';
  const SYS = { soul: 'Identité', engine_rules: 'Règles du moteur', conduct: 'Conduite', owner_rules: 'Consignes de Monsieur',
    mcp_instructions: 'Modules W.Alter', skills: 'Carte des skills', skills_map: 'Carte des skills', communication: 'Profil de communication',
    environment: 'Environnement', journal_line: 'Journal', documentation: 'Documentation' };
  const PARTS = [
    ['system', 'Instructions système', 'c-sys'], ['tools', 'Outils', 'c-tools'], ['user', 'Messages de Monsieur', 'c-user'],
    ['assistant', 'Réponses', 'c-asst'], ['tool', 'Résultats d’outils', 'c-tool'],
  ];
  function drawContext(c) {
    const sec = $('insp-context'), body = $('ctx-body');
    if (!c) { sec.hidden = true; reflectNone(); return; }
    const used = c.estimate, win = c.window, free = Math.max(0, win - used - c.reserve);
    // GPT web choisi pour la suite (Monsieur 01/12) : le contexte est celui de ChatGPT, tenu sur chatgpt.com et non
    // mesurable ; le décompte Walter n'est plus qu'une hypothèse, « si vous repassez sur un modèle Walter »
    const web = document.body.dataset.route === 'gpt-web';
    $('ctx-meta').textContent = web ? 'ChatGPT' : pctTxt(Math.round(pct(used, win)));
    const seg = (cls, n, t) => n > 0 ? `<i class="${cls}" style="width:${Math.max(0.6, pct(n, win))}%" title="${t} · ${k(n)}"></i>` : '';
    const rows = PARTS.map(([id, label, cls]) => {
      const n = c.parts[id] || 0;
      const row = `<span class="dot ${cls}"></span><span class="lb">${label}</span><span class="v">${k(n)}</span><span class="p">${pctTxt(pct(n, win))}</span>`;
      if (id === 'system' && c.system_parts?.length) {
        const sub = c.system_parts.map(p => `<li><span class="lb">${SYS[p.name] || p.name}</span><span class="v">${k(p.tokens)}</span></li>`).join('');
        return `<li><details><summary>${row}</summary><ul class="ctx-sub">${sub}</ul></details></li>`;
      }
      return `<li>${row}</li>`;
    }).join('');
    const last = c.last ? `Dernier appel mesuré : ${k(c.last.prompt_tokens)} en entrée${c.last.cached_tokens ? ` (dont ${k(c.last.cached_tokens)} en cache)` : ''}, ${k(c.last.completion_tokens)} en sortie${c.last.model ? ` · ${c.last.model}` : ''}.` : '';
    const ext = c.external;
    const extTxt = ext ? `Dont ${ext.messages} message${ext.messages > 1 ? 's' : ''} de la discussion GPT web (${k(ext.tokens)}), recopié${ext.messages > 1 ? 's' : ''} dans le journal de Walter.` : '';
    const walterView = `<div class="ctx-num"><b>${k(used)}</b> / ${k(win)} tokens</div>
      <div class="ctx-bar">${PARTS.map(([id, label, cls]) => seg(cls, c.parts[id] || 0, label)).join('')}<span class="free"></span><i class="c-res" style="width:${pct(c.reserve, win)}%" title="Réserve de réponse · ${k(c.reserve)}"></i></div>
      <ul class="ctx-legend">${rows}
        <li><span class="dot c-free"></span><span class="lb">Espace libre</span><span class="v">${k(free)}</span><span class="p">${pctTxt(pct(free, win))}</span></li>
        <li><span class="dot c-res"></span><span class="lb">Réserve de réponse</span><span class="v">${k(c.reserve)}</span><span class="p">${pctTxt(pct(c.reserve, win))}</span></li></ul>
      <p class="ctx-note">Estimation ${web ? 'pour un modèle Walter' : 'du prochain appel'} (${c.messages} message${c.messages > 1 ? 's' : ''}). Compaction automatique vers ${k(c.compact_at)}${c.compacted ? ' ; l’historique a déjà été compacté' : ''}.${extTxt ? ' ' + extTxt : ''}${last ? '<br>' + last : ''}</p>`;
    body.innerHTML = web
      ? `<div class="ctx-ext"><b>Tenu par ChatGPT</b><span>La suite de cette conversation part à ChatGPT web : son contexte (ses instructions, sa mémoire, l’historique côté chatgpt.com) reste chez lui, et la page n’en donne aucune mesure.</span></div>
        <details class="ctx-alt"${drawContext.altOpen ? ' open' : ''}><summary>Si vous repassez sur un modèle Walter : <b>${k(used)}</b> / ${k(win)}</summary>${walterView}</details>`
      : walterView;
    const alt = body.querySelector('details.ctx-alt'); if (alt) alt.addEventListener('toggle', () => { drawContext.altOpen = alt.open; });
    // garder ouvert le détail système d'un rafraîchissement à l'autre
    const d = body.querySelector('.ctx-legend details'); if (d) { d.open = drawContext.sysOpen || false; d.addEventListener('toggle', () => { drawContext.sysOpen = d.open; }); }
    sec.hidden = false; reflectNone();
  }

  const STATUS = { running: 'En cours', completed: 'Terminé', failed: 'Échec', killed: 'Arrêté', lost: 'Interrompu' };
  const KIND = { subagent: 'Sous-agent', bash: 'Commande', python: 'Python' };
  const dur = (a, b) => { const s = Math.max(0, Math.round(((b || Date.now() / 1000) - a))); return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')} s` : `${Math.floor(s / 3600)} h ${String(Math.floor(s % 3600 / 60)).padStart(2, '0')}`; };
  const openRows = new Set();
  function drawTasks(t) {
    const sec = $('insp-tasks'), body = $('tasks-body');
    const list = t?.tasks || [];
    if (!list.length) { sec.hidden = true; reflectNone(); return; }
    $('tasks-meta').textContent = t.running ? `${t.running} en cours` : String(list.length);
    body.replaceChildren(...list.map((x) => {
      const id = x.job_id || x.agent_id || (x.label + x.started);
      const li = el('div', `task st-${x.status}${openRows.has(id) ? ' open' : ''}`);
      const kind = (KIND[x.kind] || x.kind) + (x.background ? ' · arrière-plan' : '');
      const act = x.status === 'running' && x.activity ? ` · ${x.activity}` : '';
      const head = el('button', 'task-h');
      head.type = 'button';
      head.innerHTML = `<span class="task-st" title="${STATUS[x.status] || x.status}"></span><span class="task-t"></span><span class="task-d">${dur(x.started, x.ended)}</span>`;
      head.querySelector('.task-t').textContent = x.label;
      const sub = el('div', 'task-sub'); sub.textContent = `${kind} · ${STATUS[x.status] || x.status}${act}`;
      li.append(head, sub);
      if (x.preview) {
        const pv = el('div', 'task-pv'); pv.textContent = x.preview.replace(/^\[(ok|error|cancelled)\]\s*/, '');
        li.append(pv);
        head.addEventListener('click', () => { li.classList.toggle('open'); li.classList.contains('open') ? openRows.add(id) : openRows.delete(id); });
      } else head.disabled = true;
      return li;
    }));
    sec.hidden = false; reflectNone();
  }

  let timer = null, busy = false, lastSid = null;
  async function tick() {
    clearTimeout(timer); timer = null;
    if (insp.hidden || document.hidden) return;
    const sid = window.walterChat?.current?.();
    if (sid !== lastSid) { lastSid = sid; openRows.clear(); }
    if (!sid) { drawContext(null); drawTasks(null); return; }
    let live = false;
    try {
      const [c, t] = await Promise.all([v1({ op: 'session.context', session_id: sid }).catch(() => null),
        v1({ op: 'session.tasks', session_id: sid }).catch(() => null)]);
      if (sid !== window.walterChat?.current?.()) return tick();      // la conversation a changé pendant la lecture
      drawContext(c); drawTasks(t);
      live = !!(c?.busy || t?.running);
    } catch (_) { /* le volet reste tel quel */ }
    if (!insp.hidden) timer = setTimeout(tick, live ? 3000 : 15000);
  }
  const soon = () => { clearTimeout(timer); timer = setTimeout(tick, 250); };
  new MutationObserver(() => { if (!insp.hidden) soon(); }).observe(insp, { attributes: true, attributeFilter: ['hidden'] });
  window.addEventListener('hashchange', soon);
  // Auto ↔ GPT web : la zone Contexte change de sens
  new MutationObserver(() => { if (!insp.hidden) soon(); }).observe(document.body, { attributes: true, attributeFilter: ['data-route'] });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) soon(); });
  // fin d'une réponse : le fil change, le contexte aussi (au plus une lecture par seconde)
  let lastMut = 0;
  new MutationObserver(() => { const n = Date.now(); if (n - lastMut > 1000 && !insp.hidden) { lastMut = n; soon(); } })
    .observe($('thread') || document.body, { childList: true });
  if (!insp.hidden) soon();
  reflectNone();
}

const BUILD = { chat: buildChat, files: buildFiles, term: buildTerm, browser: buildBrowser };
const last = EMBED ? '' : store.get('walter.tools', '');
if (last && NAMES[last] && window.innerWidth > 760) open(last);
