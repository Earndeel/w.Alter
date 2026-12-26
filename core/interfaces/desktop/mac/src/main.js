// W.Alter pour le Mac — le Portal dans une fenêtre native.
// Ce que l'app ajoute au Portal (rien d'autre : l'interface reste celle du Portal, une seule à maintenir) :
// barre rapide façon Spotlight (le Portal en mode intégré), raccourcis globaux, icône dans la barre des menus,
// notifications où l'on répond et où l'on approuve, pastille du Dock, fichiers déposés sur l'icône du Dock → joints
// au message, téléchargements dans ~/Téléchargements.
'use strict';
const {
  app, BrowserWindow, Tray, Menu, globalShortcut, shell, session, Notification, nativeImage, ipcMain, screen,
} = require('electron');
const path = require('path');
const fs = require('fs');

app.setName('W.Alter');
if (!app.requestSingleInstanceLock()) { app.quit(); return; }

/* Journal de l'app (erreurs, pannes de chargement) : ~/Library/Logs/W.Alter/main.log, gardé court. */
const LOG = path.join(app.getPath('logs'), 'main.log');
function log(...a) {
  try {
    fs.mkdirSync(path.dirname(LOG), { recursive: true });
    if (fs.existsSync(LOG) && fs.statSync(LOG).size > 512 * 1024) fs.renameSync(LOG, LOG + '.1');
    fs.appendFileSync(LOG, `${new Date().toISOString()} ${a.map((x) => (x instanceof Error ? x.stack : typeof x === 'string' ? x : JSON.stringify(x))).join(' ')}\n`);
  } catch (_) { /* jamais bloquant */ }
}
process.on('uncaughtException', (e) => log('exception', e));
process.on('unhandledRejection', (e) => log('rejet', e));

/* Réglages : config.json est écrit à la construction (adresse du Portal de l'instance, raccourcis par défaut) ;
   ~/Library/Application Support/W.Alter/settings.json peut les surcharger (même forme) et garde la fenêtre. */
const BAKED = (() => { try { return require('./config.json'); } catch (_) { return {}; } })();
const SETTINGS = path.join(app.getPath('userData'), 'settings.json');
function readSettings() {
  let user = {};
  try { user = JSON.parse(fs.readFileSync(SETTINGS, 'utf8')); } catch (_) { /* premier lancement */ }
  return {
    ...BAKED, ...user,
    shortcuts: { quick: 'Alt+Shift+Space', toggle: 'Alt+Shift+W', dictate: 'Alt+Shift+D', ...(BAKED.shortcuts || {}), ...(user.shortcuts || {}) },
    notify: { walter: true, dot: true, approvals: true, ...(BAKED.notify || {}), ...(user.notify || {}) },
  };
}
let S = readSettings();
function saveSettings(patch) {
  let user = {};
  try { user = JSON.parse(fs.readFileSync(SETTINGS, 'utf8')); } catch (_) { /* vide */ }
  Object.assign(user, patch);
  try { fs.writeFileSync(SETTINGS, JSON.stringify(user, null, 2)); } catch (_) { /* disque plein : on ne casse rien */ }
  S = readSettings();
}
const PORTAL = new URL(S.url || 'https://portal.walter-ai.cloud');
const isPortal = (u) => { try { return new URL(u).origin === PORTAL.origin; } catch (_) { return false; } };
// la connexion Cloudflare Access (code reçu par e-mail) se fait dans la fenêtre
const isLogin = (u) => { try { return new URL(u).hostname.endsWith('.cloudflareaccess.com'); } catch (_) { return false; } };

let win = null, quick = null, tray = null, quitting = false, lastBadge = '', quickHiddenAt = 0;
const J = JSON.stringify;
const pendingFiles = [];
const ICON_DIR = path.join(__dirname, '..', 'assets');

/* ───────── Fenêtre ───────── */
function bounds() {
  const b = S.bounds;
  if (b && screen.getAllDisplays().some((d) => {
    const a = d.workArea; return b.x < a.x + a.width - 80 && b.x + b.width > a.x + 80 && b.y >= a.y - 10 && b.y < a.y + a.height - 60;
  })) return b;
  const a = screen.getPrimaryDisplay().workArea;
  const width = Math.min(1440, Math.round(a.width * 0.82)), height = Math.min(960, Math.round(a.height * 0.88));
  return { width, height, x: a.x + Math.round((a.width - width) / 2), y: a.y + Math.round((a.height - height) / 2) };
}

function createWindow() {
  const ses = session.fromPartition('persist:walter');
  win = new BrowserWindow({
    ...bounds(), minWidth: 420, minHeight: 480, show: false, backgroundColor: '#000000',
    titleBarStyle: 'hiddenInset', trafficLightPosition: { x: 16, y: 15 }, title: 'W.Alter',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), session: ses, contextIsolation: true, sandbox: true, spellcheck: true },
  });
  // ouvert au démarrage du Mac : Walter attend dans la barre des menus, sans passer devant
  win.once('ready-to-show', () => { if (!app.getLoginItemSettings().wasOpenedAtLogin) win.show(); });

  let saveT = null;
  const keep = () => { clearTimeout(saveT); saveT = setTimeout(() => { if (win && !win.isMinimized() && !win.isFullScreen()) saveSettings({ bounds: win.getBounds() }); }, 400); };
  win.on('resize', keep); win.on('move', keep);
  // fermer la fenêtre la cache : Walter reste dans la barre des menus (⌘Q pour quitter)
  win.on('close', (e) => { if (!quitting) { e.preventDefault(); if (win.isFullScreen()) { win.once('leave-full-screen', () => win.hide()); win.setFullScreen(false); } else win.hide(); } });

  const wc = win.webContents;
  const css = fs.readFileSync(path.join(__dirname, 'mac.css'), 'utf8');
  const loginCss = 'body::before{content:"";position:fixed;z-index:2147483647;top:0;left:0;right:0;height:30px;-webkit-app-region:drag}';
  wc.on('dom-ready', () => {
    const u = wc.getURL();
    if (isPortal(u)) { wc.insertCSS(css).catch(() => {}); fitChrome(); }
    else { wc.insertCSS(loginCss).catch(() => {}); win.setWindowButtonPosition({ x: 16, y: 15 }); }
  });
  wc.on('zoom-changed', () => setTimeout(fitChrome, 50));
  wc.on('did-finish-load', () => { if (isPortal(wc.getURL())) flushFiles(); });
  wc.on('did-fail-load', (_e, code, _desc, url, main) => {
    if (!main || code === -3) return;                       // -3 = navigation annulée, pas une panne
    log('chargement échoué', code, _desc, url);
    wc.loadFile(path.join(__dirname, 'offline.html'), { query: { url: url || PORTAL.href } });
  });
  wc.on('render-process-gone', (_e, d) => { log('page arrêtée', d); if (d.reason !== 'clean-exit') setTimeout(() => win && win.loadURL(PORTAL.href), 1000); });
  wc.on('will-navigate', (e, url) => {
    if (isPortal(url) || isLogin(url) || url.startsWith('file:')) return;
    e.preventDefault(); shell.openExternal(url);
  });
  wc.setWindowOpenHandler(({ url }) => {
    if (isFile(url)) { openFile(url, wc); return { action: 'deny' }; }
    if (isPortal(url)) return { action: 'allow', overrideBrowserWindowOptions: { backgroundColor: '#000000', webPreferences: { session: ses, sandbox: true } } };
    if (/^(https?|mailto):/.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.loadURL(PORTAL.href);
}

/* Les trois boutons de la fenêtre suivent le zoom du Portal (⌘- / ⌘+, mémorisé par le Portal) : centrés dans sa bande
   noire du haut (44 px du Portal), et « W.Alter » commence 14 pt après le bouton vert, quel que soit le zoom. */
const TOPBAR = 44, LIGHTS_X = 16, LIGHTS_W = 54, LIGHTS_H = 14, GAP = 14;
let chromeKey = null;
async function fitChrome() {
  if (!win || win.isDestroyed()) return;
  const wc = win.webContents;
  if (!isPortal(wc.getURL())) return;
  const z = wc.getZoomFactor() || 1;
  win.setWindowButtonPosition({ x: LIGHTS_X, y: Math.max(4, Math.round((TOPBAR * z - LIGHTS_H) / 2)) });
  const pad = Math.ceil((LIGHTS_X + LIGHTS_W + GAP) / z);
  const old = chromeKey;
  chromeKey = await wc.insertCSS(`@media (min-width:761px){#topbar{padding-left:${pad}px!important}}`).catch(() => null);
  if (old) wc.removeInsertedCSS(old).catch(() => {});
}
function zoomBy(step) {
  const w = BrowserWindow.getFocusedWindow() || win;
  if (!w) return;
  const wc = w.webContents;
  wc.setZoomLevel(step === 0 ? 0 : wc.getZoomLevel() + step);
  setTimeout(fitChrome, 50);
}

function show() {
  if (!win) createWindow();
  if (win.isMinimized()) win.restore();
  win.show(); app.focus({ steal: true }); win.focus();
}
function toggle() { if (win && win.isVisible() && win.isFocused()) win.hide(); else show(); }

/* ───────── Barre rapide (Monsieur 16/12, « façon Spotlight ») ─────────
   Le Portal lui-même en mode intégré (?pane=quick : ni barre latérale ni « dernière conversation »), dans un panneau
   flottant sans cadre : une saisie seule, qui s'agrandit quand Walter répond. Échap ou clic ailleurs : elle se cache ;
   rouverte dans les 10 min, elle reprend la même conversation, après une nouvelle. ⌘O la passe dans la grande fenêtre. */
const QUICK_W = 800;              // ≥ 761 px : le Portal garde sa mise en page d'ordinateur
const QUICK_FRESH_MS = 10 * 60 * 1000;
let quickH = 80, quickUp = false;
function quickDisplay() { return screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea; }
// à l'endroit où Monsieur l'a déposée (poignée de la saisie), si cet endroit est encore sur un écran ; sinon en haut au centre
function quickBounds(h, a = quickDisplay()) {
  const p = S.quickPos;
  if (p && screen.getAllDisplays().some((d) => { const w = d.workArea; return p.x + QUICK_W / 2 >= w.x && p.x + QUICK_W / 2 <= w.x + w.width && p.y >= w.y - 4 && p.y + 40 <= w.y + w.height; })) {
    return { x: p.x, y: p.y, width: QUICK_W, height: h };
  }
  return { x: a.x + Math.round((a.width - QUICK_W) / 2), y: a.y + Math.round(a.height * 0.18), width: QUICK_W, height: h };
}
let quickProgUntil = 0;           // déplacements faits par l'app (taille, menu) : pas une position choisie par Monsieur
const quickSet = (b, animate = false) => { quickProgUntil = Date.now() + (animate ? 700 : 400); quick.setBounds(b, animate); };
function createQuick() {
  const ses = session.fromPartition('persist:walter');
  quick = new BrowserWindow({
    ...quickBounds(quickH), show: false, frame: false, transparent: true, backgroundColor: '#00000000', hasShadow: true,
    resizable: false, minimizable: false, maximizable: false, fullscreenable: false, skipTaskbar: true, type: 'panel',
    title: 'W.Alter', webPreferences: { preload: path.join(__dirname, 'preload.js'), session: ses, contextIsolation: true, sandbox: true, spellcheck: true },
  });
  quick.setAlwaysOnTop(true, 'floating');
  quick.on('moved', () => {
    if (Date.now() < quickProgUntil || quickUp) return;
    const b = quick.getBounds();
    saveSettings({ quickPos: { x: b.x, y: b.y } });
  });
  quick.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  quick.on('blur', () => { if (quick && !quick.webContents.isDevToolsOpened()) hideQuick(); });
  quick.on('close', (e) => { if (!quitting) { e.preventDefault(); hideQuick(); } });
  const wc = quick.webContents;
  const css = fs.readFileSync(path.join(__dirname, 'quick.css'), 'utf8');
  wc.on('dom-ready', () => {
    if (isPortal(wc.getURL())) { wc.insertCSS(css).catch(() => {}); return; }
    hideQuick(); show();                 // pas connecté : la connexion se fait dans la grande fenêtre (showQuick recharge ensuite)
  });
  wc.on('did-fail-load', (_e, code, desc, url, main) => { if (main && code !== -3) log('barre rapide : chargement échoué', code, desc, url); });
  wc.on('render-process-gone', (_e, d) => { log('barre rapide arrêtée', d); quick?.destroy(); quick = null; });
  wc.on('will-navigate', (e, url) => { if (isPortal(url)) return; e.preventDefault(); if (/^(https?|mailto):/.test(url)) shell.openExternal(url); });
  wc.setWindowOpenHandler(({ url }) => {
    if (isFile(url)) openFile(url, wc); else if (/^(https?|mailto):/.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  wc.loadURL(quickURL());
}
const quickURL = () => { const u = new URL(PORTAL.href); u.searchParams.set('pane', 'quick'); return u.href; };
const quickOn = () => !!quick && quick.isVisible();
function showQuick(fresh = Date.now() - quickHiddenAt > QUICK_FRESH_MS) {
  if (!quick) createQuick();
  else if (!quick.webContents.isLoading() && !isPortal(quick.webContents.getURL())) quick.webContents.loadURL(quickURL());
  const run = (js) => quick.webContents.executeJavaScript(js, true).catch(() => {});
  if (fresh && quickHiddenAt) run(`(() => { if (window.walterChat?.current?.() && document.getElementById('composer')?.dataset.dict !== 'rec') window.walterChat.fresh(); })()`);
  quickSet(quickBounds(quickH));
  quick.show(); quick.focus();
  run(`document.getElementById('input')?.focus()`);
}
function hideQuick() {
  if (!quickOn()) return;
  log('barre rapide cachée');
  quick.hide(); quickHiddenAt = Date.now();
  if (!(win && win.isVisible() && !win.isMinimized())) app.hide();   // rend la main à l'app d'avant
}
function toggleQuick() { if (quickOn() && quick.isFocused()) hideQuick(); else showQuick(); }
ipcMain.on('walter:quick-size', (e, h, up) => {
  if (!quick || e.sender !== quick.webContents) return;
  const a = screen.getDisplayMatching(quick.getBounds()).workArea;
  const z = quick.webContents.getZoomFactor() || 1;          // le zoom du Portal (⌘-/⌘+) vaut aussi ici
  const nh = Math.max(48, Math.min(Math.round(h * z), Math.round(a.height * 0.72)));
  if (Math.abs(nh - quickH) < 2) return;
  quickH = nh;
  const b = quick.getBounds();
  // vers le haut (menu ouvert, ou retour après sa fermeture) : le bas de la fenêtre reste en place ; sinon le haut
  const bottomFixed = up || quickUp;
  quickUp = !!up;
  quickSet({ ...b, height: nh, y: bottomFixed ? b.y + b.height - nh : b.y }, quickOn() && !bottomFixed);
  setTimeout(() => quick?.invalidateShadow?.(), 260);
});
ipcMain.on('walter:quick-hide', (e) => { if (quick && e.sender === quick.webContents) hideQuick(); });
ipcMain.on('walter:quick-open', (e, sid) => { if (quick && e.sender === quick.webContents) { hideQuick(); openInMain(sid); } });
function openInMain(sid) {
  show();
  if (sid && isPortal(win.webContents.getURL())) {
    win.webContents.executeJavaScript(`(async () => { try { await window.walterChat?.refresh?.(); } catch (e) {} window.walterChat?.open?.(${J(sid)}); })()`, true).catch(() => {});
  }
}

/* Envoyer un message à une conversation sans toucher à la saisie de la fenêtre (réponse depuis une notification). */
const SEND_JS = (sid, text, forced) => `(async () => {
  const rt = document.body.dataset.route, route = ${J(forced || null)} || (['gpt-web', 'dot', 'opus', 'obliterated'].includes(rt) && window.walterChat?.current?.() === ${J(sid)} ? rt : null);
  const r = await fetch('/v1', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ version: 1, op: 'turn.submit', session_id: ${J(sid)}, message: { text: ${J(text)} }, idempotency_key: crypto.randomUUID(), ...(route ? { route } : {}) }) });
  if (r.ok) return 'ok';
  const d = await r.json().catch(() => ({}));
  return (d.error && (d.error.code || d.error.message)) || ('HTTP ' + r.status);
})()`;
const API_JS = (body) => `(async () => {
  const r = await fetch('/v1', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ version: 1, ...${J(body)} }) });
  return r.ok ? await r.json() : { error: r.status };
})()`;
function portalPage() {
  for (const w of [win, quick]) if (w && !w.isDestroyed() && isPortal(w.webContents.getURL())) return w.webContents;
  return null;
}
async function sendTo(sid, text, wc = portalPage(), route = null) {
  if (!wc || !sid || !text.trim()) return;
  const r = await wc.executeJavaScript(SEND_JS(sid, text.trim(), route), true).catch((e) => String(e));
  if (r !== 'ok') { log('réponse depuis la notification refusée', r); notify('Message non envoyé', `Walter n'a pas reçu votre réponse (${r}). Ouvrez la conversation.`, () => openInMain(sid)); }
}

/* ───────── Dictée depuis n'importe où ─────────
   1er appui : Walter passe devant et la dictée du Portal démarre ; 2e appui : ✓ (le texte reste dans la saisie). */
const DICTATE_JS = `(() => {
  const $ = (id) => document.getElementById(id), f = $('composer');
  if (!f) return 'absent';
  const st = f.dataset.dict || 'idle';
  if (st === 'rec') { $('dict-ok')?.click(); return 'stop'; }
  if (st !== 'idle') return st;
  if ($('chat')?.hidden && window.walterChat?.current?.()) window.walterChat.open(window.walterChat.current());
  setTimeout(() => $('mic')?.click(), $('chat')?.hidden ? 350 : 0);
  return 'start';
})()`;
// grande fenêtre au premier plan : la dictée s'y fait ; sinon dans la barre rapide
function dictate() {
  const inMain = win && win.isVisible() && win.isFocused();
  if (inMain) { if (isPortal(win.webContents.getURL())) win.webContents.executeJavaScript(DICTATE_JS, true).catch(() => {}); return; }
  const wasOn = quickOn();
  if (!wasOn) showQuick(); else quick.focus();
  const go = () => quick.webContents.executeJavaScript(DICTATE_JS, true).catch(() => {});
  if (quick.webContents.isLoading()) quick.webContents.once('did-finish-load', () => setTimeout(go, 600)); else setTimeout(go, wasOn ? 0 : 150);
}

/* ───────── Fichiers déposés sur l'icône du Dock (ou « Ouvrir avec ») ───────── */
const MIME = {
  png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp', heic: 'image/heic', svg: 'image/svg+xml',
  pdf: 'application/pdf', txt: 'text/plain', md: 'text/markdown', csv: 'text/csv', json: 'application/json', html: 'text/html',
  mp3: 'audio/mpeg', m4a: 'audio/mp4', wav: 'audio/wav', mp4: 'video/mp4', mov: 'video/quicktime', zip: 'application/zip',
  doc: 'application/msword', docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  xls: 'application/vnd.ms-excel', xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  ppt: 'application/vnd.ms-powerpoint', pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
};
function flushFiles() {
  if (!win || !pendingFiles.length || !isPortal(win.webContents.getURL())) return;
  const files = [];
  for (const p of pendingFiles.splice(0)) {
    try {
      if (!fs.statSync(p).isFile()) { notify('Dossier non joint', 'Compressez-le en .zip : ' + path.basename(p)); continue; }
      files.push({ name: path.basename(p), type: MIME[path.extname(p).slice(1).toLowerCase()] || '', data: fs.readFileSync(p) });
    } catch (e) { notify('Fichier illisible', path.basename(p)); }
  }
  if (files.length) win.webContents.send('walter:attach', files);
}
app.on('open-file', (e, p) => {
  e.preventDefault(); pendingFiles.push(p);
  if (app.isReady()) { show(); flushFiles(); }
});

/* ───────── Notifications et pastille ───────── */
const live = new Set();          // garde les notifications vivantes tant qu'elles peuvent recevoir un clic ou une réponse
function keep(n) {
  live.add(n);
  const drop = () => live.delete(n);
  n.on('close', drop); n.on('failed', (_e, err) => { log('notification refusée par macOS', err); drop(); });
  n.show();
  return n;
}
function notify(title, body, onClick) {
  if (!Notification.isSupported()) return;
  const n = new Notification({ title, body: body || '', silent: false });
  n.on('click', () => { if (onClick) onClick(); else show(); });
  return keep(n);
}
const focusedApp = () => [win, quick].some((w) => w && !w.isDestroyed() && w.isVisible() && w.isFocused());
/* Couper les notifications (Monsieur 16/12) : par sorte (Walter, Dot, autorisations) et une pause pour toutes,
   depuis le menu de l'icône « W » et le menu W.Alter. Réglages gardés dans settings.json (notify, muteUntil). */
const muted = () => Number(S.muteUntil || 0) > Date.now();
const wants = (kind) => !muted() && S.notify[kind] !== false;
function muteFor(ms) {
  saveSettings({ muteUntil: ms ? Date.now() + ms : 0 }); refreshTray(); appMenu();
  if (ms) setTimeout(() => { refreshTray(); appMenu(); }, Math.min(ms + 1000, 2 ** 31 - 1));   // le menu revient à « actives »
}
function untilMorning() {               // demain 8 h, heure du Mac
  const d = new Date(); d.setDate(d.getDate() + (d.getHours() < 8 ? 0 : 1)); d.setHours(8, 0, 0, 0); return d - Date.now();
}
function notifMenu() {
  const set = (k) => (i) => { saveSettings({ notify: { ...S.notify, [k]: i.checked } }); refreshTray(); appMenu(); };
  const pause = muted() ? new Date(Number(S.muteUntil)).toLocaleString('fr-FR', { weekday: 'short', hour: '2-digit', minute: '2-digit' }) : '';
  return [
    { label: pause ? `En pause jusqu'à ${pause}` : 'Notifications actives', enabled: false },
    ...(pause ? [{ label: 'Reprendre les notifications', click: () => muteFor(0) }] : [
      { label: 'Pause 1 heure', click: () => muteFor(3600e3) },
      { label: "Pause jusqu'à demain 8 h", click: () => muteFor(untilMorning()) },
    ]),
    { type: 'separator' },
    { label: 'Réponses de Walter', type: 'checkbox', checked: S.notify.walter !== false, click: set('walter') },
    { label: 'Messages de Dot', type: 'checkbox', checked: S.notify.dot !== false, click: set('dot') },
    { label: 'Autorisations demandées', type: 'checkbox', checked: S.notify.approvals !== false, click: set('approvals') },
  ];
}

/* Fin d'un tour : notification où l'on peut répondre directement (« Répondre ») ; clic = la conversation. */
ipcMain.on('walter:turn-done', (e, d) => {
  const fromQuick = !!quick && e.sender === quick.webContents;
  if (!fromQuick && (!win || e.sender !== win.webContents)) return;
  const w = fromQuick ? quick : win;
  if (w.isVisible() && w.isFocused()) return;
  if (!Notification.isSupported() || !wants('walter')) return;
  const sid = d?.sid || '';
  const n = new Notification({ title: d?.title || 'W.Alter', body: d?.body || 'Walter a répondu.', silent: false,
    hasReply: !!sid, replyPlaceholder: 'Répondre à Walter…' });
  n.on('click', () => { if (fromQuick) showQuick(false); else openInMain(sid); });
  n.on('reply', (_ev, text) => sendTo(sid, text, w.webContents));
  keep(n);
  if (process.platform === 'darwin' && !fromQuick) app.dock.bounce('informational');
});

/* Dot (16/12) : quand Dot écrit pendant que W.Alter n'est pas au premier plan, une notification où l'on peut lui répondre.
   L'engine lit son salon chaque minute (dot.status : non lus + dernier message) ; la réponse part à Dot (route dot). */
let dotLast;                    // undefined = pas encore lu : rien d'ancien n'est notifié au démarrage
let dotNote = null;
async function pollDot() {
  const wc = portalPage();
  if (!wc) return;
  const r = await wc.executeJavaScript(API_JS({ op: 'dot.status' }), true).catch(() => null);
  if (!r || r.error) return;
  const last = r.last && r.last.id ? r.last : null;
  const fresh = dotLast !== undefined && last && last.id !== dotLast && r.unread > 0;
  dotLast = last ? last.id : null;
  if (!r.unread && dotNote) { try { dotNote.close(); } catch (_) { /* déjà fermée */ } dotNote = null; }
  if (!fresh || focusedApp() || !Notification.isSupported() || !r.session_id || !wants('dot')) return;
  // il parle à Dot dans l'app ChatGPT en ce moment (message écrit là-bas il y a moins de 10 min) : pas de doublon ici
  if (r.owner_at && Date.now() - Date.parse(r.owner_at) < 10 * 60e3) return;
  try { dotNote?.close(); } catch (_) { /* déjà fermée */ }
  const sid = r.session_id;
  const n = new Notification({ title: 'Dot', subtitle: r.unread > 1 ? `${r.unread} nouveaux messages` : '',
    body: last.text || 'Dot a écrit.', silent: false, hasReply: true, replyPlaceholder: 'Répondre à Dot…' });
  n.on('click', () => openInMain(sid));
  n.on('reply', (_ev, text) => sendTo(sid, text, portalPage(), 'dot'));
  dotNote = keep(n);
}

/* Autorisations demandées par Walter (Engine : approval.list / approval.answer) : boutons dans la notification. */
const asked = new Map();        // request_id -> notification
async function pollApprovals() {
  const wc = portalPage();
  if (!wc) return;
  const r = await wc.executeJavaScript(API_JS({ op: 'approval.list' }), true).catch(() => null);
  if (!r || !Array.isArray(r.approvals)) return;
  const now = new Set(r.approvals.map((a) => a.request_id));
  for (const [id, n] of asked) if (!now.has(id)) { try { n?.close(); } catch (_) { /* déjà fermée */ } asked.delete(id); }
  for (const a of r.approvals) {
    if (asked.has(a.request_id)) continue;
    asked.set(a.request_id, null);
    if (focusedApp() || !Notification.isSupported() || !wants('approvals')) continue;     // carte sous ses yeux, ou coupé
    const n = new Notification({ title: 'Walter demande une autorisation', subtitle: a.tool || '',
      body: a.reason || 'Une action attend votre accord.', silent: false, timeoutType: 'never',
      actions: [{ type: 'button', text: 'Autoriser une fois' }, { type: 'button', text: 'Refuser' }], closeButtonText: 'Plus tard' });
    n.on('action', async (_ev, i) => {
      const decision = i === 0 ? 'allow_once' : 'deny';
      const res = await portalPage()?.executeJavaScript(API_JS({ op: 'approval.answer', request_id: a.request_id, decision }), true).catch(() => null);
      if (!res || res.error) { log('réponse d\'autorisation refusée', res); notify('Réponse non transmise', 'Ouvrez la conversation pour répondre.', () => openInMain(a.session_id)); }
    });
    n.on('click', () => openInMain(a.session_id));
    asked.set(a.request_id, keep(n));
  }
}
ipcMain.on('walter:badge', (e, n) => {
  const v = n > 0 ? String(n) : '';
  if (v !== lastBadge && process.platform === 'darwin') { lastBadge = v; app.dock.setBadge(v); }
});

/* ───────── Fichiers de Walter (16/12) : « ouvrir » = dans l'app du Mac qui sait le lire, « télécharger » = ~/Téléchargements ─────────
   Un lien /files/… ouvert depuis le Portal ne fait plus une fenêtre vide : le fichier est récupéré avec la session du Portal
   (dossier temporaire) puis ouvert par macOS. Le bouton Télécharger du Portal (attribut download) va dans Téléchargements. */
const toOpen = new Set();
const isFile = (url) => { try { const u = new URL(url); return isPortal(url) && u.pathname.startsWith('/files/'); } catch (_) { return false; } };
function openFile(url, wc) { toOpen.add(url); wc.downloadURL(url); }

/* ───────── Téléchargements : directement dans ~/Téléchargements ───────── */
function freePath(dir, name) {
  const ext = path.extname(name), stem = name.slice(0, name.length - ext.length);
  let p = path.join(dir, name);
  for (let i = 2; fs.existsSync(p); i++) p = path.join(dir, `${stem} (${i})${ext}`);
  return p;
}

/* ───────── Menus ───────── */
const label = (acc) => (acc || '').replace(/Alt/g, '⌥').replace(/Shift/g, '⇧').replace(/(Command|Cmd|CommandOrControl)/g, '⌘')
  .replace(/Control|Ctrl/g, '⌃').replace(/Space/g, 'Espace').replace(/\+/g, '');
function trayMenu() {
  const login = app.getLoginItemSettings().openAtLogin;
  return Menu.buildFromTemplate([
    { label: `Demander à Walter    ${label(S.shortcuts.quick)}`, click: () => showQuick() },
    { label: `Ouvrir W.Alter    ${label(S.shortcuts.toggle)}`, click: show },
    { label: 'Nouvelle conversation', click: () => { show(); newChat(); } },
    { label: `Dicter    ${label(S.shortcuts.dictate)}`, click: dictate },
    { type: 'separator' },
    { label: muted() ? 'Notifications (en pause)' : 'Notifications', submenu: notifMenu() },
    { label: 'Ouvrir au démarrage du Mac', type: 'checkbox', checked: login, click: (i) => { app.setLoginItemSettings({ openAtLogin: i.checked }); refreshTray(); } },
    { label: 'Recharger', click: () => { show(); win.loadURL(PORTAL.href); } },
    { type: 'separator' },
    { label: 'Quitter W.Alter', role: 'quit' },
  ]);
}
function refreshTray() { tray?.setContextMenu(trayMenu()); }
// ⌘N : dans la fenêtre au premier plan (barre rapide ou grande fenêtre)
function newChat() {
  if (quickOn() && quick.isFocused()) { quick.webContents.executeJavaScript(`window.walterChat?.fresh?.()`, true).catch(() => {}); return; }
  show();
  win.webContents.executeJavaScript(`(() => { const b = document.getElementById('new-chat'); if (b) b.click(); else location.hash = '#/'; })()`, true).catch(() => {});
}
function appMenu() {
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: 'W.Alter', submenu: [
      { role: 'about', label: 'À propos de W.Alter' },
      { type: 'separator' },
      { label: 'Notifications', submenu: notifMenu() },
      { type: 'separator' },
      { role: 'hide', label: 'Masquer W.Alter' }, { role: 'hideOthers', label: 'Masquer les autres' }, { role: 'unhide', label: 'Tout afficher' },
      { type: 'separator' },
      { role: 'quit', label: 'Quitter W.Alter' },
    ] },
    { label: 'Fichier', submenu: [
      { label: 'Nouvelle conversation', accelerator: 'Cmd+N', click: newChat },
      { label: 'Demander à Walter (barre rapide)', click: () => showQuick() },
      { label: 'Dicter', click: dictate },
      { type: 'separator' },
      { role: 'close', label: 'Fermer la fenêtre' },
    ] },
    { role: 'editMenu', label: 'Édition' },
    { label: 'Présentation', submenu: [
      { role: 'reload', label: 'Recharger' },
      { role: 'forceReload', label: 'Recharger sans le cache' },
      { type: 'separator' },
      { label: 'Taille réelle', accelerator: 'Cmd+0', click: () => zoomBy(0) },
      { label: 'Agrandir', accelerator: 'Cmd+Plus', click: () => zoomBy(0.5) },
      { label: 'Agrandir', accelerator: 'Cmd+=', visible: false, acceleratorWorksWhenHidden: true, click: () => zoomBy(0.5) },
      { label: 'Réduire', accelerator: 'Cmd+-', click: () => zoomBy(-0.5) },
      { type: 'separator' },
      { role: 'togglefullscreen', label: 'Plein écran' },
      { role: 'toggleDevTools', label: 'Outils de développement' },
    ] },
    { role: 'windowMenu', label: 'Fenêtre' },
  ]));
}

function registerShortcuts() {
  globalShortcut.unregisterAll();
  const failed = [];
  for (const [k, fn] of [['quick', toggleQuick], ['toggle', toggle], ['dictate', dictate]]) {
    const acc = S.shortcuts[k];
    if (!acc) continue;
    try { if (!globalShortcut.register(acc, fn)) failed.push(label(acc)); } catch (_) { failed.push(acc); }
  }
  if (failed.length) log('raccourcis refusés', failed);
  if (failed.length) notify('Raccourci déjà pris', `${failed.join(', ')} est utilisé par une autre app. Changez-le dans settings.json.`);
}

/* ───────── Démarrage ───────── */
app.whenReady().then(() => {
  log('démarrage', app.getVersion(), PORTAL.href);
  const ses = session.fromPartition('persist:walter');
  ses.setUserAgent(ses.getUserAgent().replace(/\s(Electron|walter-mac|W\.Alter)\/\S+/g, '') + ' WAlterMac/' + app.getVersion());
  const allowed = new Set(['media', 'notifications', 'clipboard-read', 'clipboard-sanitized-write', 'fullscreen', 'pointerLock']);
  ses.setPermissionRequestHandler((_wc, perm, cb, d) => cb(allowed.has(perm) && isPortal(d.requestingUrl || '')));
  ses.setPermissionCheckHandler((_wc, perm, origin) => allowed.has(perm) && isPortal(origin || ''));
  ses.on('will-download', (_e, item) => {
    const opening = toOpen.delete(item.getURL());
    const dir = opening ? path.join(app.getPath('temp'), 'W.Alter-ouverts') : app.getPath('downloads');
    if (opening) fs.mkdirSync(dir, { recursive: true });
    const p = opening ? path.join(dir, item.getFilename()) : freePath(dir, item.getFilename());
    item.setSavePath(p);
    item.once('done', async (_ev, state) => {
      if (state === 'completed' && opening) {
        const err = await shell.openPath(p);       // l'app du Mac pour ce type (Aperçu, QuickTime, Reality Composer…)
        if (err) { log('ouverture refusée', p, err); shell.showItemInFolder(p); }
      } else if (state === 'completed') notify('Téléchargé', path.basename(p), () => shell.showItemInFolder(p));
      else if (state !== 'cancelled') notify(opening ? 'Ouverture échouée' : 'Téléchargement échoué', path.basename(p));
    });
  });

  appMenu();
  const img = nativeImage.createFromPath(path.join(ICON_DIR, 'trayTemplate.png'));
  img.setTemplateImage(true);
  tray = new Tray(img);
  tray.setToolTip('W.Alter');
  refreshTray();
  registerShortcuts();
  createWindow();
  setTimeout(createQuick, 4000);          // prête avant le premier appel, sans retarder la grande fenêtre
  setInterval(() => pollApprovals().catch((e) => log('autorisations', e)), 8000);
  setInterval(() => pollDot().catch((e) => log('Dot', e)), 10000);
  if (process.argv.includes('--quick')) setTimeout(() => showQuick(), 1500);
});
// `open -n -a W.Alter --args --quick|--dictate|--test-notify` (Raycast, Keyboard Maestro, tests) : l'app déjà ouverte agit
app.on('second-instance', (_e, argv) => {
  if (argv.includes('--quick')) showQuick();
  else if (argv.includes('--dictate')) dictate();
  else if (argv.includes('--test-notify')) notify('W.Alter', 'Les notifications de W.Alter fonctionnent.');
  else show();
});
app.on('activate', show);
app.on('before-quit', () => { quitting = true; });
app.on('will-quit', () => globalShortcut.unregisterAll());
app.on('window-all-closed', () => { /* reste dans la barre des menus */ });
