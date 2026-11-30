// Présentation seulement. app.js (le moteur) possède sessions, messages et autorisations ;
// ce fichier ne fait que refléter son état dans la barre d'onglets et le volet Documents.
const $ = (id) => document.getElementById(id);
const thread = $('thread');

/* Onglet ouvert : il y en a toujours exactement un raccordé au cadre.
   Brouillon (aucune conversation, aucun panneau) → l'onglet « Nouvelle conversation ». */
function reflectActiveTab() {
  const open = document.querySelector('#sessions li.active, #panels li.active');
  $('new-chat').classList.toggle('active', !open);
  if (open) open.setAttribute('aria-current', 'page');
  for (const li of document.querySelectorAll('#sessions li, #panels li')) if (li !== open) li.removeAttribute('aria-current');
}

/* Recherche dans les conversations */
function filterSessions() {
  const q = $('portal-search').value.trim().toLocaleLowerCase('fr');
  let shown = 0;
  for (const li of $('sessions').children) {
    const t = li.querySelector('.t');
    if (!t) continue;
    li.hidden = !!q && !t.textContent.toLocaleLowerCase('fr').includes(q);
    if (!li.hidden) shown++;
  }
  let none = $('portal-no-match');
  if (q && !shown) {
    if (!none) { none = document.createElement('li'); none.id = 'portal-no-match'; none.className = 'empty'; $('sessions').append(none); }
    none.textContent = 'Aucune conversation ne correspond';
  } else if (none) none.remove();
}
$('portal-search').addEventListener('input', filterSessions);
$('portal-search').addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { e.currentTarget.value = ''; filterSessions(); e.currentTarget.blur(); }
  if (e.key === 'Enter') { const first = [...$('sessions').children].find((li) => !li.hidden && li.querySelector('.t')); if (first) first.click(); }
});
$('new-chat').addEventListener('click', () => { $('portal-search').value = ''; filterSessions(); });

/* Panneaux et liens : visibles seulement s'il y en a. Description des liens en infobulle. */
function reflectConfiguration() {
  $('panels-wrap').hidden = !$('panels').children.length;
  $('links-wrap').hidden = !$('links').children.length;
  for (const a of $('links').querySelectorAll('a.link')) {
    const small = a.querySelector('small');
    if (small && !a.title) a.title = small.textContent;
  }
}

/* Noms d'outils lisibles : « mcp__walter__walter_browse » → « walter_browse » */
function tidyTools(root) {
  for (const nm of root.querySelectorAll('.card.tool .nm:not([data-tidy])')) {
    nm.dataset.tidy = '1';
    const full = nm.textContent;
    const short = full.replace(/^mcp__.+?__/, '');
    if (short !== full) { nm.textContent = short; nm.title = full; }
  }
}

/* Travail de W.Alter (Monsieur 28/11) : pour chaque échange, les appels d'outils et les messages intermédiaires sont
   regroupés sous une seule ligne (« 12 appels · walter_browse ×6 · python ×5 »). Pendant le tour, le groupe est ouvert
   et suit le travail en direct ; à la fin il se referme et il ne reste que la réponse ; un clic sur la ligne le déplie.
   Présentation seulement : app.js garde ses éléments, on les range dans le groupe. */
const WORK_ITEM = '.card.tool, .notice, .msg.assistant, .think';
const busyNow = () => !$('stop').hidden;
function setWorkOpen(w, open) {
  w.classList.toggle('open', open);
  w.querySelector('.work-sum').setAttribute('aria-expanded', String(open));
}
function makeWork() {
  const w = document.createElement('div'); w.className = 'work';
  const b = document.createElement('button'); b.type = 'button'; b.className = 'work-sum'; b.setAttribute('aria-expanded', 'false');
  b.innerHTML = '<span class="spinner"></span><span class="work-txt"></span>'
    + '<svg class="chev" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>';
  b.addEventListener('click', () => setWorkOpen(w, !w.classList.contains('open')));
  const body = document.createElement('div'); body.className = 'work-body';
  const inner = document.createElement('div'); inner.className = 'work-in';
  body.appendChild(inner); w.append(b, body);
  return w;
}
function workSummary(w) {
  const tools = [...w.querySelectorAll('.work-in > .card.tool')];
  const tally = new Map();
  for (const t of tools) {
    const n = ((t.querySelector('.nm') || {}).textContent || 'outil').trim().replace(/^mcp__.+?__/, '');
    tally.set(n, (tally.get(n) || 0) + 1);
  }
  const kinds = [...tally].sort((a, b) => b[1] - a[1]).map(([n, c]) => (c > 1 ? `${n} ×${c}` : n));
  const shown = kinds.slice(0, 4); if (kinds.length > 4) shown.push(`+${kinds.length - 4}`);
  const ko = tools.filter((t) => t.querySelector('.st.ko')).length;
  const steps = new Set(tools.map((t) => t.dataset.step).filter(Boolean)).size
    || w.querySelectorAll('.work-in > .think').length;
  const txt = [w.classList.contains('live') ? 'En cours' : '',
    tools.length ? '' : 'Réflexion',
    steps > 1 ? `${steps} étapes` : '',
    tools.length ? `${tools.length} appel${tools.length > 1 ? 's' : ''}` : '',
    ...shown, ko ? `${ko} échec${ko > 1 ? 's' : ''}` : ''].filter(Boolean).join(' · ');
  const el = w.querySelector('.work-txt'); if (el.textContent !== txt) el.textContent = txt;
}
/* Arborescence réflexion → actions (Monsieur 28/11) : chaque réflexion (ou message intermédiaire) est un nœud, ses
   appels en dessous ; les appels faits depuis une cellule Python (nested) un niveau plus bas. Classes seulement. */
function treeWork(items) {
  const lvl = (n) => (!n || !n.matches('.card.tool') ? 0 : n.classList.contains('nested') ? 2 : 1);
  items.forEach((n, i) => {
    const l = lvl(n), next = items[i + 1], ln = lvl(next);
    let more2 = false;                                   // un appel de niveau 1 suit-il après ces appels imbriqués ?
    if (l === 2) for (let j = i + 1; j < items.length; j++) { const lj = lvl(items[j]); if (lj === 1) { more2 = true; break; } if (lj === 0) break; }
    const want = { 'tw-1': l === 1, 'tw-2': l === 2, 'tw-end': l === 1 ? !nextAt(items, i, 1) : l === 2 && ln !== 2,
      'tw-cont': l === 2 && more2, 'tw-node': l === 0 && ln >= 1 };
    if (l === 0 && n.matches('.think')) want.long = n.textContent.length > 220;
    for (const [c, on] of Object.entries(want)) if (n.classList.contains(c) !== on) n.classList.toggle(c, on);
  });
}
function nextAt(items, i, level) {      // un autre appel de même niveau avant le prochain nœud ?
  for (let j = i + 1; j < items.length; j++) {
    const n = items[j]; if (!n.matches('.card.tool')) return false;
    if (!n.classList.contains('nested')) return level === 1;
  }
  return false;
}
function groupWork() {
  const segs = []; let seg = [];
  for (const k of [...thread.children]) { if (k.matches('.msg.user')) { segs.push(seg); seg = []; } else seg.push(k); }
  segs.push(seg);
  const busy = busyNow();
  segs.forEach((nodes, si) => {
    const seq = []; let wrap = null;
    for (const n of nodes) {
      if (n.classList.contains('work')) { if (!wrap) wrap = n; seq.push(...n.querySelector('.work-in').children); } else seq.push(n);
    }
    let last = -1; seq.forEach((n, i) => { if (n.matches('.card.tool')) last = i; });
    // la réflexion appartient toujours au travail, même celle du dernier pas (avant la réponse)
    const items = seq.filter((n, i) => n.matches('.think') || (i <= last && n.matches(WORK_ITEM)));
    if (!items.length) { if (wrap) { wrap.before(...wrap.querySelector('.work-in').children); wrap.remove(); } return; }
    if (!wrap) { wrap = makeWork(); items[0].before(wrap); }
    const inner = wrap.querySelector('.work-in');
    if (items[0].parentNode !== inner && items[0].compareDocumentPosition(wrap) & Node.DOCUMENT_POSITION_FOLLOWING) items[0].before(wrap);
    const cur = [...inner.children];
    if (cur.length !== items.length || cur.some((n, i) => n !== items[i])) inner.append(...items);
    treeWork(items);
    const live = busy && si === segs.length - 1;
    if (live !== wrap.classList.contains('live')) { wrap.classList.toggle('live', live); setWorkOpen(wrap, live); }
    workSummary(wrap);
  });
}
thread.addEventListener('click', (e) => {          // une réflexion longue se déplie au clic, une fois le tour fini
  const t = e.target.closest('.work:not(.live) .think.long');
  if (t && !getSelection().toString()) t.classList.toggle('full');
});
new MutationObserver(groupWork).observe(thread, { childList: true });
new MutationObserver(groupWork).observe($('stop'), { attributes: true, attributeFilter: ['hidden'] });

/* Volet Documents : livrables et liens cités, lus dans ce que le moteur a déjà affiché. */
const inspector = $('portal-inspector');
const toggle = $('portal-toggle-documents');
function documents(open, focus = false) {
  inspector.hidden = !open;
  toggle.setAttribute('aria-expanded', String(open));
  try { localStorage.setItem('walter.docs', open ? '1' : '0'); } catch (_) { /* ok */ }
}
toggle.addEventListener('click', () => documents(inspector.hidden, true));
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !inspector.hidden) { documents(false); toggle.focus(); } });
let wasOpen = false; try { wasOpen = localStorage.getItem('walter.docs') === '1'; } catch (_) { /* ok */ }
documents(wasOpen && window.innerWidth > 1180);

function renderLinks(container, empty, anchors) {
  const seen = new Set();
  const frag = document.createDocumentFragment();
  for (const original of anchors) {
    let url; try { url = new URL(original.href, location.href); } catch (_) { continue; }
    if (!['http:', 'https:'].includes(url.protocol) || seen.has(url.href)) continue;
    seen.add(url.href);
    const a = document.createElement('a');
    a.href = url.href; a.target = '_blank'; a.rel = 'noopener noreferrer';
    a.textContent = original.textContent.trim() || url.hostname;
    a.title = url.href;
    frag.append(a);
  }
  container.replaceChildren(frag);
  empty.hidden = seen.size > 0;
  return seen.size;
}
function reflectDocuments() {
  const n = renderLinks($('portal-deliverables'), $('portal-deliverables-empty'), thread.querySelectorAll('.card.deliv a'))
    + renderLinks($('portal-sources'), $('portal-sources-empty'), thread.querySelectorAll('.msg.assistant .bubble a'));
  toggle.title = n ? `Documents (${n})` : 'Documents';
  const inPanel = !$('panel-view').hidden;
  toggle.hidden = inPanel;
  if (inPanel && !inspector.hidden) inspector.hidden = true;
}


/* Barre d'icônes du cadre extérieur : Conversations, puis un bouton par panneau et par lien.
   Elle ne fait que relayer les éléments déjà rendus par app.js (aucune seconde liste). */
const ICON = {
  panel: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14"/></svg>',
  link: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4.5h4.5a2.5 2.5 0 0 1 2.5 2.5v12.5a2 2 0 0 0-2-2H5zM19 4.5h-4.5A2.5 2.5 0 0 0 12 7v12.5a2 2 0 0 1 2-2h5z"/></svg>',
};
function railButton(label, html, onClick) {
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'rail-btn'; b.title = label; b.setAttribute('aria-label', label);
  b.innerHTML = html; b.addEventListener('click', onClick);
  return b;
}
function reflectRail() {
  const panels = [...$('panels').children];
  $('rail-panels').replaceChildren(...panels.map((li) => {
    const b = railButton(li.textContent.trim(), ICON.panel, () => li.click());
    b.classList.toggle('active', li.classList.contains('active') && !$('panel-view').hidden);
    return b;
  }));
  const links = [...$('links').querySelectorAll('a.link')];
  $('rail-links').replaceChildren(...links.map((a) => {
    const label = a.firstChild ? a.firstChild.textContent.trim() : a.textContent.trim();
    const b = railButton(label + ' ↗', ICON.link, () => window.open(a.href, '_blank', 'noopener'));
    return b;
  }));
  $('rail-chat').classList.toggle('active', $('panel-view').hidden);
  /* Pas d'infobulle sur le rail : son survol ouvre le volet flottant (Monsieur 28/11). */
  $('rail').querySelectorAll('.rail-btn[title]').forEach((b) => {
    if (!b.getAttribute('aria-label')) b.setAttribute('aria-label', b.title);
    b.removeAttribute('title');
  });
}
$('rail-chat').addEventListener('click', () => {
  if ($('panel-view').hidden) { $('input').focus(); return; }
  let last = null; try { last = localStorage.getItem('walter.last'); } catch (_) { /* ok */ }
  if (last && document.querySelector('#sessions li .t')) location.hash = '#/c/' + last; else $('new-chat').click();
});

/* Masquer / afficher la barre latérale (ordinateur) ; sur téléphone, ouvre le tiroir. */
function side(open) {
  document.body.classList.remove('side-peek');
  document.body.classList.toggle('side-closed', !open);
  const t = $('portal-toggle-side');
  t.setAttribute('aria-expanded', String(open));
  t.title = open ? 'Masquer la barre latérale' : 'Afficher la barre latérale';
  t.setAttribute('aria-label', t.title);
  try { localStorage.setItem('walter.side', open ? '1' : '0'); } catch (_) { /* ok */ }
}
const phone = () => window.innerWidth <= 760;
const closeDrawer = () => { document.body.classList.remove('drawer'); $('scrim').hidden = true; };
$('portal-toggle-side').addEventListener('click', () => { if (phone()) closeDrawer(); else side(document.body.classList.contains('side-closed')); });
$('portal-new-top').addEventListener('click', () => $('new-chat').click());

/* Hauteur de la saisie flottante : la conversation garde la place qu'il faut pour défiler derrière elle. */
new ResizeObserver(() => { $('chat').style.setProperty('--composer-h', $('composer').offsetHeight + 'px'); }).observe($('composer'));

/* Étapes de la conversation : un tiret par message de Monsieur ; survol = aperçu, clic = y aller. */
const steps = document.createElement('nav');
steps.id = 'portal-steps'; steps.setAttribute('aria-label', 'Étapes de la conversation'); steps.hidden = true;
const stepPreview = document.createElement('div');
stepPreview.id = 'portal-step-preview'; stepPreview.hidden = true;
$('chat').append(steps, stepPreview);
const msgBox = $('messages');
const userMsgs = () => [...thread.querySelectorAll('.msg.user')];
function answerOf(u) {
  for (let n = u.nextElementSibling; n; n = n.nextElementSibling) {
    if (n.matches('.msg.user')) return null;
    if (n.matches('.msg.assistant')) return n.querySelector('.bubble');
  }
  return null;
}
function reflectSteps() {
  const users = userMsgs();
  steps.hidden = users.length < 2 || !$('panel-view').hidden;
  if (steps.hidden) { stepPreview.hidden = true; return; }
  if (steps.children.length !== users.length) {
    steps.replaceChildren(...users.map((u, i) => {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'step'; b.dataset.i = String(i);
      b.setAttribute('aria-label', 'Aller au message ' + (i + 1));
      return b;
    }));
  }
  markStep();
}
function markStep() {
  if (steps.hidden) return;
  const users = userMsgs(), top = msgBox.getBoundingClientRect().top + msgBox.clientHeight * 0.35;
  let cur = 0;
  users.forEach((u, i) => { if (u.getBoundingClientRect().top <= top) cur = i; });
  [...steps.children].forEach((b, i) => b.classList.toggle('current', i === cur));
}
let stepQueued = false;
msgBox.addEventListener('scroll', () => {
  if (stepQueued) return; stepQueued = true;
  requestAnimationFrame(() => { stepQueued = false; markStep(); });
}, { passive: true });
steps.addEventListener('mouseover', (e) => {
  const b = e.target.closest('.step'); if (!b) return;
  const u = userMsgs()[Number(b.dataset.i)]; if (!u) return;
  const q = document.createElement('div'); q.className = 'sp-q'; q.textContent = (u.textContent || '').trim().replace(/\s+/g, ' ');
  const a = document.createElement('div'); a.className = 'sp-a';
  const ans = answerOf(u);
  const first = ans && ans.querySelector('p');
  if (first) a.append(...[...first.cloneNode(true).childNodes]);
  else a.textContent = ans ? (ans.textContent || '').trim() : '…';
  stepPreview.replaceChildren(q, a);
  stepPreview.hidden = false;
  const chatTop = $('chat').getBoundingClientRect().top, r = b.getBoundingClientRect();
  const h = stepPreview.offsetHeight, max = $('chat').clientHeight - h - 8;
  stepPreview.style.top = Math.max(8, Math.min(max, r.top - chatTop - 14)) + 'px';
});
/* Au survol, les tirets s'allongent progressivement selon leur distance à la souris ; le plus proche est blanc. */
steps.addEventListener('mousemove', (e) => {
  let hot = null, best = Infinity;
  for (const b of steps.children) {
    const r = b.getBoundingClientRect(), d = Math.abs(e.clientY - (r.top + r.height / 2));
    const k = Math.pow(Math.max(0, 1 - d / 30), 1.5);
    b.style.setProperty('--w', (12 + 14 * k).toFixed(1) + 'px');
    if (d < best) { best = d; hot = b; }
  }
  for (const b of steps.children) b.classList.toggle('hot', b === hot);
});
steps.addEventListener('mouseleave', () => {
  stepPreview.hidden = true;
  for (const b of steps.children) { b.style.removeProperty('--w'); b.classList.remove('hot'); }
});
steps.addEventListener('click', (e) => {
  const b = e.target.closest('.step'); if (!b) return;
  const u = userMsgs()[Number(b.dataset.i)]; if (!u) return;
  stepPreview.hidden = true;
  msgBox.scrollTo({ top: msgBox.scrollTop + u.getBoundingClientRect().top - msgBox.getBoundingClientRect().top - 16, behavior: 'smooth' });
});

/* Mode flottant : volet replié, le survol de la bande noire de gauche l'affiche par-dessus la conversation ; le
   bouton du volet (dans la carte) le fixe ; il disparaît quand la souris s'en va, ou avec Échap. */
let peekTimer = null;
const peeking = () => document.body.classList.contains('side-peek');
const peek = (on) => { clearTimeout(peekTimer); document.body.classList.toggle('side-peek', on); };
const peekIn = () => {
  clearTimeout(peekTimer);
  if (!phone() && document.body.classList.contains('side-closed') && !peeking()) peekTimer = setTimeout(() => peek(true), 120);
};
const peekOut = () => { clearTimeout(peekTimer); if (peeking()) peekTimer = setTimeout(() => peek(false), 320); };
$('rail').addEventListener('mouseenter', peekIn);
$('rail').addEventListener('mouseleave', peekOut);
$('sidebar').addEventListener('mouseenter', () => { if (peeking()) clearTimeout(peekTimer); });
$('sidebar').addEventListener('mouseleave', peekOut);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && peeking()) peek(false); });
window.addEventListener('resize', () => { if (phone() && peeking()) peek(false); });

/* Recherche : la loupe de l'en-tête ouvre le champ ; vide et quitté, il se referme. */
/* La ligne « Rechercher » se change elle-même en champ (pas de second « Rechercher » dessous). */
function openSearch() {
  $('portal-search-btn').hidden = true;
  $('side-search').hidden = false;
  $('portal-search').focus();
}
$('portal-search-btn').addEventListener('click', openSearch);
$('portal-search').addEventListener('blur', () => {
  if ($('portal-search').value) return;
  $('side-search').hidden = true; $('portal-search-btn').hidden = false;
});
let sideOpen = true; try { sideOpen = localStorage.getItem('walter.side') !== '0'; } catch (_) { /* ok */ }
side(sideOpen);

/* Bande du bas : modèle de la dernière réponse (app.js le met en infobulle de chaque réponse), sinon « Auto »
   (le Router choisira). Aligné sous le bord droit de la saisie. */
function prettyModel(id) {
  const t = id.split('/').pop().split('-');
  const out = [];
  for (const w of t) {
    const prev = out[out.length - 1];
    if (/^\d+$/.test(w) && prev && /\d$/.test(prev)) out[out.length - 1] = prev + '.' + w;
    else if (/^(gpt|glm|ai)$/i.test(w)) out.push(w.toUpperCase());
    else out.push(w.charAt(0).toUpperCase() + w.slice(1));
  }
  return out.join(' ').replace(/^GPT (\S)/, 'GPT-$1');
}
/* Choix du modèle (Monsieur 29/11) : un clic sur la bande (ou sur la puce de la saisie, téléphone) ouvre le menu
   Auto / GPT web. Le choix reste d'une conversation à l'autre ; app.js l'envoie avec chaque message. */
let route = ''; try { route = localStorage.getItem('walter.route') || ''; } catch (_) { /* ok */ }
function setRoute(r) {
  route = r === 'gpt-web' ? 'gpt-web' : '';
  try { localStorage.setItem('walter.route', route); } catch (_) { /* ok */ }
  refresh();
}
function reflectRoute() {
  if ((document.body.dataset.route || '') !== route) {
    if (route) document.body.dataset.route = route; else delete document.body.dataset.route;
  }
  const ph = route ? 'Écrivez à ChatGPT…' : 'Écrivez à W.Alter…';
  if ($('input').placeholder !== ph) $('input').placeholder = ph;
  const chip = $('route-chip'), label = route ? 'GPT web' : 'Auto';
  if (chip.textContent !== label) chip.textContent = label;
  chip.classList.toggle('web', !!route);
  for (const b of $('model-menu').querySelectorAll('[data-route]')) b.setAttribute('aria-checked', String(b.dataset.route === route));
}
function openModelMenu(btn) {
  const menu = $('model-menu');
  if (!menu.hidden) { closeModelMenu(); return; }
  menu.hidden = false;
  const r = btn.getBoundingClientRect(), w = menu.offsetWidth;
  menu.style.bottom = Math.round(window.innerHeight - r.top + 8) + 'px';
  menu.style.left = Math.round(Math.max(8, Math.min(window.innerWidth - w - 8, r.right - w))) + 'px';
  btn.setAttribute('aria-expanded', 'true');
  (menu.querySelector('[aria-checked="true"]') || menu.querySelector('button')).focus();
}
function closeModelMenu() {
  $('model-menu').hidden = true;
  for (const b of [$('model-name'), $('route-chip')]) b.setAttribute('aria-expanded', 'false');
}
$('model-name').addEventListener('click', (e) => openModelMenu(e.currentTarget));
$('route-chip').addEventListener('click', (e) => openModelMenu(e.currentTarget));
$('model-menu').addEventListener('click', (e) => {
  const b = e.target.closest('[data-route]'); if (!b) return;
  setRoute(b.dataset.route); closeModelMenu(); $('input').focus();
});
document.addEventListener('pointerdown', (e) => {
  if ($('model-menu').hidden || e.target.closest('#model-menu, #model-name, #route-chip')) return;
  closeModelMenu();
});
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('model-menu').hidden) closeModelMenu(); });
window.addEventListener('resize', closeModelMenu);
function reflectModel() {
  const name = $('model-name');
  const answers = thread.querySelectorAll('.msg.assistant .bubble[title]');
  const last = answers[answers.length - 1];
  const inPanel = !$('panel-view').hidden;
  name.hidden = inPanel;
  name.classList.toggle('web', !!route);
  if (route) { name.textContent = 'GPT web'; name.title = 'Vos messages partent tels quels à ChatGPT (GPT-6.2, réflexion élevée) — cliquer pour changer'; name.classList.remove('auto'); }
  else if (last && !last.title.startsWith('gpt-web/')) { name.textContent = prettyModel(last.title); name.title = 'Modèle de la dernière réponse : ' + last.title + ' — cliquer pour changer'; name.classList.remove('auto'); }
  else { name.textContent = 'Auto'; name.title = 'Le Router choisira le modèle — cliquer pour changer'; name.classList.add('auto'); }
}
function alignModel() {
  const bar = $('model-bar'), c = $('composer');
  if (window.innerWidth <= 760 || c.offsetParent === null) return;
  const pad = bar.getBoundingClientRect().right - c.getBoundingClientRect().right + 16;
  bar.style.paddingRight = Math.max(16, Math.round(pad)) + 'px';
}
new ResizeObserver(alignModel).observe($('chat'));
window.addEventListener('resize', alignModel);

/* Observateurs (un seul passage par image) */
let queued = false;
function refresh() {
  if (queued) return;
  queued = true;
  requestAnimationFrame(() => {
    queued = false;
    reflectActiveTab(); filterSessions(); reflectConfiguration(); reflectRail(); tidyTools(thread); groupWork(); reflectDocuments(); reflectRoute(); reflectModel(); alignModel(); reflectSteps();
  });
}
const mo = new MutationObserver(refresh);
mo.observe($('sessions'), { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
mo.observe($('panels'), { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
mo.observe($('links'), { childList: true });
mo.observe(thread, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['title'] });
mo.observe($('panel-view'), { attributes: true, attributeFilter: ['hidden'] });
window.addEventListener('hashchange', refresh);
refresh();

/* Raccourci : ⌘K / Ctrl+K → recherche */
document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    if (phone()) $('menu-btn').click();
    else if (document.body.classList.contains('side-closed')) side(true);
    openSearch();
  }
});
/* Bouton d'envoi rond : app.js y écrit « Envoyer » ou « Ajouter » (pendant un tour) ; on le reflète en infobulle. */
const send = $('send');
const label = () => { send.setAttribute('aria-label', send.textContent); send.title = send.textContent; send.classList.toggle('steer', send.textContent !== 'Envoyer'); };
new MutationObserver(label).observe(send, { childList: true, characterData: true, subtree: true });
label();
/* Le nom affiché par app.js (#brand, caché) est recopié dans la bande du haut et le tiroir du téléphone. */
const brandDrawer = () => { $('brand-drawer').textContent = $('brand-top').textContent = $('brand').textContent; };
new MutationObserver(brandDrawer).observe($('brand'), { childList: true, characterData: true, subtree: true });
brandDrawer();
document.body.dataset.walterPortal = 'v12';
