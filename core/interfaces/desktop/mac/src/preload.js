// Pont entre le Portal et l'app : n'expose rien au Portal (contextIsolation) ; lit le DOM et y clique comme Monsieur.
'use strict';
const { ipcRenderer } = require('electron');

const $ = (id) => document.getElementById(id);
const onPortal = () => !!$('composer');
const QUICK = new URLSearchParams(location.search).get('pane') === 'quick';
// l'identifiant contient des « / » (web/owner/…) : tout ce qui suit #/c/
const sidOf = () => (location.hash.startsWith('#/c/') ? decodeURIComponent(location.hash.slice(4).split('?')[0]) : '');

/* Fin d'un tour de Walter (le Portal met la classe « busy » sur <body> pendant un tour) : l'app notifie si la fenêtre
   n'est pas au premier plan. Rien quand on change seulement de conversation pendant un tour. */
function watchTurns() {
  let since = 0, where = '';
  new MutationObserver(() => {
    const busy = document.body.classList.contains('busy');
    if (busy && !since) { since = Date.now(); where = location.hash; return; }
    if (!busy && since) {
      const long = Date.now() - since > 2500, same = location.hash === where;
      since = 0;
      if (!long || !same || document.hasFocus()) return;
      const title = ($('title')?.textContent || '').trim();
      const last = [...document.querySelectorAll('#thread .msg.assistant')].pop();
      const text = (last?.querySelector('.bubble')?.innerText || last?.innerText || '').replace(/\s+/g, ' ').trim();
      ipcRenderer.send('walter:turn-done', {
        sid: sidOf(), title: title && title !== 'Nouvelle conversation' ? title : 'W.Alter',
        body: text ? (text.length > 180 ? text.slice(0, 177) + '…' : text) : 'Walter a répondu.',
      });
    }
  }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
}

/* Pastille du Dock = notifications en attente du Portal (cloche). */
function watchBadge() {
  const el = $('notif-count');
  if (!el) return;
  const send = () => ipcRenderer.send('walter:badge', parseInt(el.textContent, 10) || 0);
  new MutationObserver(send).observe(el, { childList: true, characterData: true, subtree: true });
  send();
}

/* Fichiers venus du Dock : joints au message comme avec le bouton « + » du Portal. */
ipcRenderer.on('walter:attach', (_e, files) => {
  const input = $('attach-file');
  if (!input) return;
  const dt = new DataTransfer();
  for (const f of files) dt.items.add(new File([f.data], f.name, { type: f.type || '' }));
  input.files = dt.files;
  input.dispatchEvent(new Event('change', { bubbles: true }));
  $('input')?.focus();
});

/* ───────── Barre rapide ─────────
   Une saisie seule tant que la conversation est vide ; dès le premier message, un bandeau (titre, « Ouvrir dans
   W.Alter », « Nouvelle ») et la conversation au-dessus de la saisie ; la hauteur suit le contenu (l'app la borne). */
function quickBar() {
  const root = document.documentElement;
  root.classList.add('walter-quick');
  const head = document.createElement('div');
  head.id = 'quick-head';
  const t = document.createElement('div'); t.className = 'qh-title';
  const btn = (label, title, fn) => {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'qh-btn'; b.textContent = label; b.title = title;
    b.addEventListener('click', fn); return b;
  };
  const fresh = () => { $('new-chat')?.click(); setTimeout(() => $('input')?.focus(), 50); };
  const open = () => ipcRenderer.send('walter:quick-open', sidOf());
  head.append(t, btn('Nouvelle', 'Nouvelle conversation (⌘N)', fresh), btn('Ouvrir dans W.Alter', 'Continuer dans la grande fenêtre (⌘O)', open));
  document.body.appendChild(head);
  // poignée pour déplacer la barre (Monsieur 16/12), juste après la saisie, à la place du faux trait qu'y dessinait
  // la barre de défilement de la saisie vide
  const grip = document.createElement('div');
  grip.id = 'quick-grip'; grip.title = 'Déplacer la barre'; grip.setAttribute('aria-hidden', 'true');
  document.querySelector('#composer .composer-row')?.prepend(grip);

  let raf = 0;
  const measure = () => {
    raf = 0;
    const thread = $('thread'), comp = $('composer');
    const has = !!thread && thread.children.length > 0 && $('welcome')?.hidden !== false;
    root.classList.toggle('has-thread', has);
    const title = ($('title')?.textContent || '').trim();
    t.textContent = title && title !== 'Nouvelle conversation' ? title : 'W.Alter';
    const ch = comp ? comp.offsetHeight : 56;
    const work = $('working') && !$('working').hidden ? $('working').offsetHeight : 0;
    let h = has ? 46 + thread.scrollHeight + work + ch + 34 : ch + 2, up = false;
    // menu du modèle (Auto, Opus, GPT web…) dans la barre vide : la place est prise AVANT l'ouverture (le Portal referme
    // ce menu à chaque redimensionnement), vers le haut ; la saisie ne bouge pas
    const menu = $('model-menu');
    if (!has && (opening || (menu && !menu.hidden))) { h = ch + MENU_ROOM; up = true; }
    ipcRenderer.send('walter:quick-size', h, up);
  };
  const MENU_ROOM = 300;
  let opening = false;
  addEventListener('click', (e) => {
    const b = e.target.closest?.('#model-name');
    if (!b || opening || root.classList.contains('has-thread') || !$('model-menu')?.hidden) return;
    e.stopImmediatePropagation(); e.preventDefault();
    opening = true;
    const go = () => { if (!opening) return; removeEventListener('resize', onResize); setTimeout(() => { b.click(); opening = false; }, 40); };
    const onResize = () => go();
    addEventListener('resize', onResize);
    measure();
    setTimeout(go, 700);                      // filet : la fenêtre avait déjà la place
  }, true);
  const later = () => { if (!raf) raf = requestAnimationFrame(measure); };
  const ro = new ResizeObserver(later);
  ['thread', 'composer', 'working'].forEach((id) => $(id) && ro.observe($(id)));
  new MutationObserver(later).observe($('messages') || document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden'] });
  new MutationObserver(later).observe($('title') || head, { childList: true, characterData: true, subtree: true });
  if ($('model-menu')) new MutationObserver(later).observe($('model-menu'), { attributes: true, attributeFilter: ['hidden'] });
  addEventListener('hashchange', later);
  later();

  addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      const dict = $('composer')?.dataset.dict || 'idle';
      const menu = [...document.querySelectorAll('#model-menu, #notif-menu, [role="menu"], [role="dialog"]')].some((m) => !m.hidden && getComputedStyle(m).display !== 'none');
      if (dict === 'idle' && !menu) { e.preventDefault(); ipcRenderer.send('walter:quick-hide'); }
    } else if (e.metaKey && !e.shiftKey && !e.altKey && (e.key === 'o' || e.key === 'O')) { e.preventDefault(); open(); }
  }, true);
}

window.addEventListener('DOMContentLoaded', () => {
  if (!onPortal()) return;
  document.documentElement.classList.add('walter-mac');
  watchTurns();
  if (QUICK) quickBar(); else watchBadge();
});
