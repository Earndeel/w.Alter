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
  const q = searchOf('chat').trim().toLocaleLowerCase('fr');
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
$('portal-search').addEventListener('input', searchInput);
$('portal-search').addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { e.currentTarget.value = ''; searchInput(); e.currentTarget.blur(); }
  if (e.key === 'Enter' && sideMode === 'chat') { const first = [...$('sessions').children].find((li) => !li.hidden && li.querySelector('.t')); if (first) first.click(); }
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
   regroupés sous une seule ligne (« 12 appels · walter_browse ×6 · memory_view ×5 »). Pendant le tour, le groupe est
   ouvert et suit le travail en direct ; à la fin il se referme et il ne reste que la réponse ; un clic le déplie.
   Présentation seulement : app.js garde ses éléments, on les range dans le groupe.
   16/12 (Monsieur) : la racine de l'arbre est le nuage de points (animé pendant le tour, figé ensuite) ; la cellule
   Python qui porte des appels n'est plus montrée (tout passe par elle, Unharnessed) : ses appels montent d'un niveau ;
   une cellule sans appel prend le nom de ce qu'elle fait (bash, code) ; chaque type d'appel a son icône. */
const WORK_ITEM = '.card.tool, .notice, .msg.assistant, .think';
const busyNow = () => !$('stop').hidden;

/* Icône par type d'appel (Monsieur 16/12) : traits de 24 px, posés en masque sur le ::before de la ligne. */
const TOOL_ICON = {
  memory: '<ellipse cx="12" cy="6" rx="7" ry="2.6"/><path d="M5 6v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6V6M5 12v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6v-6"/>',
  person: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5"/>',
  web: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.4 2.6 3.5 5.4 3.5 8.5s-1.1 5.9-3.5 8.5c-2.4-2.6-3.5-5.4-3.5-8.5s1.1-5.9 3.5-8.5"/>',
  terminal: '<rect x="3.5" y="4" width="17" height="16" rx="3"/><path d="m8 10 3 2.5L8 15M13 15h3"/>',
  code: '<path d="m8.5 7.5-5 4.5 5 4.5M15.5 7.5l5 4.5-5 4.5M13.5 5l-3 14"/>',
  file: '<path d="M6.5 3.5h7l4 4v13h-11z"/><path d="M13.5 3.5v4h4M9 12.5h6M9 16h6"/>',
  edit: '<path d="M4.5 19.5l1-4L15.5 5.5l3 3-10 10z"/><path d="M13.5 7.5l3 3"/>',
  search: '<circle cx="10.5" cy="10.5" r="6"/><path d="m15 15 5 5"/>',
  skill: '<path d="M12 3.5l2.3 5.2 5.7.5-4.3 3.8 1.3 5.5L12 15.6 7 18.5l1.3-5.5L4 9.2l5.7-.5z"/>',
  module: '<path d="m12 3.5 8 4.5-8 4.5-8-4.5z"/><path d="m4 12 8 4.5 8-4.5M4 16l8 4.5 8-4.5"/>',
  agent: '<rect x="5" y="8" width="14" height="11" rx="3"/><path d="M12 4.5V8M9.5 12.5v1.5M14.5 12.5v1.5M9.5 16.5h5"/>',
  task: '<rect x="4.5" y="4.5" width="15" height="15" rx="3"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
  logs: '<path d="M4.5 6.5h15M4.5 12h15M4.5 17.5h9"/>',
  route: '<path d="M6 20v-8a4 4 0 0 1 4-4h9M16 5l3 3-3 3M6 4v4"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="m11 12 8-8M16 7l2.5 2.5M14 9l2 2"/>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="3"/><circle cx="9" cy="10" r="1.8"/><path d="m5 18 5-5 3.5 3.5 2.5-2.5 3.5 3.5"/>',
  mic: '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5"/>',
  chat: '<path d="M4.5 6.5a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H10l-4.5 3.5z"/>',
  money: '<circle cx="12" cy="12" r="8.5"/><path d="M14.8 9.2c-.5-.9-1.6-1.4-2.8-1.4-1.6 0-2.8.8-2.8 2s1.2 1.7 2.8 2 2.8.8 2.8 2-1.2 2-2.8 2c-1.3 0-2.4-.5-2.9-1.5M12 6v1.8M12 16.2V18"/>',
  share: '<path d="M12 4v11M7.5 8.5 12 4l4.5 4.5M5 15v4.5h14V15"/>',
  job: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  vault: '<rect x="3.5" y="5" width="17" height="4" rx="1"/><path d="M5 9v9.5h14V9M10 12.5h4"/>',
  tool: '<path d="M14.5 5.5a4 4 0 0 0 4.9 4.9L11 18.8a2.1 2.1 0 0 1-3-3l8.4-8.4"/>',
};
const ICON_URL = {};
const iconUrl = (k) => ICON_URL[k] || (ICON_URL[k] = `url("data:image/svg+xml,${encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${TOOL_ICON[k] || TOOL_ICON.tool}</svg>`)}")`);
function toolKind(n) {
  const R = [[/^(bash|terminal)$/, 'terminal'], [/^(python|code)$/, 'code'], [/^person_/, 'person'], [/^logs_/, 'logs'],
    [/^(memory_|context_recover)/, 'memory'], [/^(walter_browse|walter_web|browser_)/, 'web'], [/^(skill_|skills_)/, 'skill'],
    [/^(module_|walter_modules)/, 'module'], [/^(subagent|walter_call|walter_run|walter_dot|list_agents|agent)/, 'agent'],
    [/^job_/, 'job'], [/^(task_|tasks_)/, 'task'], [/^(walter_route|walter_decide|walter_plans)/, 'route'],
    [/^secret_/, 'key'], [/^vault_/, 'vault'], [/^(audio_|voice_)/, 'mic'], [/^beeper_/, 'chat'], [/^finance_/, 'money'],
    [/image/, 'image'], [/^present/, 'share'], [/^(write|edit)$/, 'edit'], [/^(grep|glob)$|_search$/, 'search'], [/^read$/, 'file']];
  for (const [re, k] of R) if (re.test(n)) return k;
  return 'tool';
}
const toolName = (d) => { const nm = d.querySelector('.nm'); return nm ? (nm.title || nm.textContent).trim().replace(/^mcp__.+?__/, '') : ''; };
/* Une cellule Python sans appel : ce qu'elle fait (la commande bash qu'elle lance, sinon son code). */
function dressTool(d) {
  if (d.dataset.dressed) return;
  const name = toolName(d), nm = d.querySelector('.nm'), ar = d.querySelector('.ar');
  if (!nm) return;
  d.dataset.dressed = '1'; d.dataset.tool = name;
  let label = name;
  if (name === 'python' && ar) {
    const raw = ar.textContent, m = raw.match(/"code"\s*:\s*"((?:[^"\\]|\\.)*)/);
    let code = m ? m[1] : raw;
    if (m) { try { code = JSON.parse('"' + m[1].replace(/\\+$/, (b) => (b.length % 2 ? b.slice(1) : b)) + '"'); } catch (_) { /* tronqué : brut */ } }
    const sh = code.match(/\bbash\(\s*f?(["'])((?:\\.|(?!\1).)*)/);
    label = sh ? 'bash' : 'code';
    ar.title = code; ar.textContent = (sh ? sh[2].replace(/\\(.)/g, '$1') : code).replace(/\s+/g, ' ').trim();
    nm.title = 'python'; nm.textContent = label;
  }
  const sum = d.querySelector('summary');
  if (sum) sum.style.setProperty('--ico', iconUrl(toolKind(label)));
}

function setWorkOpen(w, open) {
  w.classList.toggle('open', open);
  w.querySelector('.work-sum').setAttribute('aria-expanded', String(open));
}
function makeWork() {
  const w = document.createElement('div'); w.className = 'work';
  const b = document.createElement('button'); b.type = 'button'; b.className = 'work-sum'; b.setAttribute('aria-expanded', 'false');
  b.innerHTML = '<span class="orb-slot" aria-hidden="true"></span><span class="work-txt"></span>'
    + '<svg class="chev" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>';
  b.addEventListener('click', () => setWorkOpen(w, !w.classList.contains('open')));
  const body = document.createElement('div'); body.className = 'work-body';
  const inner = document.createElement('div'); inner.className = 'work-in';
  body.appendChild(inner); w.append(b, body);
  return w;
}
/* Racine de l'arbre pendant le tour : le vrai nuage animé (canvas d'app.js, prêté, à sa taille). Tour fini : plus de
   nuage, la ligne dit combien de temps W.Alter a travaillé (16/12). */
function placeCloud(w, live) {
  const slot = w.querySelector('.orb-slot'), cv = $('working-orb');
  if (!slot) return;
  if (live && cv) { if (cv.parentNode !== slot) slot.replaceChildren(cv); return; }
  if (cv && cv.parentNode === slot) $('working').prepend(cv);
  if (slot.firstChild) slot.replaceChildren();
}
const dureeTxt = (ms) => {
  const s = Math.max(1, Math.round(ms / 1000));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60), r = s % 60;
  if (m < 60) return r ? `${m} min ${r} s` : `${m} min`;
  const h = Math.floor(m / 60), rm = m % 60; return rm ? `${h} h ${rm} min` : `${h} h`;
};
/* Durée du travail : du message de Monsieur jusqu'à la réponse (sinon jusqu'au dernier appel terminé). */
function workMs(w) {
  let u = w.previousElementSibling; while (u && !u.matches('.msg.user')) u = u.previousElementSibling;
  const t0 = u ? +u.dataset.at || 0 : 0;
  let a = w.nextElementSibling; while (a && !a.matches('.msg.assistant, .msg.user')) a = a.nextElementSibling;
  let t1 = a && a.matches('.msg.assistant') ? +a.dataset.at || 0 : 0;
  if (!t1) for (const n of w.querySelectorAll('.work-in > [data-at], .work-in > [data-end]')) t1 = Math.max(t1, +n.dataset.end || +n.dataset.at || 0);
  return t0 && t1 > t0 ? t1 - t0 : 0;
}
function workSummary(w) {
  const all = [...w.querySelectorAll('.work-in > .card.tool')];
  const tools = all.filter((t) => !t.classList.contains('py-host'));
  const tally = new Map();
  for (const t of tools) {
    const n = ((t.querySelector('.nm') || {}).textContent || 'outil').trim().replace(/^mcp__.+?__/, '');
    tally.set(n, (tally.get(n) || 0) + 1);
  }
  const kinds = [...tally].sort((a, b) => b[1] - a[1]).map(([n, c]) => (c > 1 ? `${n} ×${c}` : n));
  const shown = kinds.slice(0, 4); if (kinds.length > 4) shown.push(`+${kinds.length - 4}`);
  const ko = tools.filter((t) => t.querySelector('.st.ko')).length;
  const steps = new Set(all.map((t) => t.dataset.step).filter(Boolean)).size
    || w.querySelectorAll('.work-in > .think').length;
  const n = tools.length, calls = n ? `${n} appel${n > 1 ? 's' : ''}` : '', fails = ko ? `${ko} échec${ko > 1 ? 's' : ''}` : '';
  let txt;
  if (w.classList.contains('live')) {
    txt = ['En cours', n ? '' : 'Réflexion', steps > 1 ? `${steps} étapes` : '', calls, ...shown, fails].filter(Boolean).join(' · ');
  } else {
    const ms = workMs(w), d = ms ? dureeTxt(ms) : '';
    const head = n ? (d ? `Travaillé pendant ${d}` : 'Travail') : (d ? `Réfléchi pendant ${d}` : 'Réflexion');
    txt = [head, calls, fails].filter(Boolean).join(' · ');
    const title = kinds.join(' · '); if (w.querySelector('.work-sum').title !== title) w.querySelector('.work-sum').title = title;
  }
  const el = w.querySelector('.work-txt'); if (el.textContent !== txt) el.textContent = txt;
}
/* Arborescence réflexion → actions (Monsieur 28/11, simplifiée 16/12) : un seul tronc ; chaque réflexion (ou message
   intermédiaire) y pose son point, ses appels s'y branchent ; la cellule Python qui les porte est cachée (py-host).
   Classes seulement (style.css) : tw-1 = appel, tw-first / tw-last = bouts du tronc. */
function treeWork(items) {
  items.forEach((n, i) => {
    if (!n.matches('.card.tool')) return;
    const host = n.dataset.tool === 'python' && !!items[i + 1] && items[i + 1].matches('.card.tool.nested') && !n.querySelector('.st.ko');
    if (n.classList.contains('py-host') !== host) n.classList.toggle('py-host', host);
  });
  const shown = items.filter((n) => !n.classList.contains('py-host'));
  const isTool = (n) => !!n && n.matches('.card.tool');
  shown.forEach((n, i) => {
    const tool = isTool(n), next = shown[i + 1];
    const want = { 'tw-1': tool, 'tw-2': false, 'tw-cont': false, 'tw-end': false, 'tw-node': false,
      'tw-first': i === 0, 'tw-last': !next };
    if (!tool && n.matches('.think')) want.long = n.textContent.length > 220;
    for (const [c, on] of Object.entries(want)) if (n.classList.contains(c) !== on) n.classList.toggle(c, on);
  });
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
    if (!items.length) { if (wrap) { placeCloud(wrap, false); wrap.before(...wrap.querySelector('.work-in').children); wrap.remove(); } return; }
    if (!wrap) { wrap = makeWork(); items[0].before(wrap); }
    const inner = wrap.querySelector('.work-in');
    if (items[0].parentNode !== inner && items[0].compareDocumentPosition(wrap) & Node.DOCUMENT_POSITION_FOLLOWING) items[0].before(wrap);
    const cur = [...inner.children];
    if (cur.length !== items.length || cur.some((n, i) => n !== items[i])) inner.append(...items);
    for (const n of items) if (n.matches('.card.tool')) dressTool(n);
    treeWork(items);
    const live = busy && si === segs.length - 1;
    if (live !== wrap.classList.contains('live')) { wrap.classList.toggle('live', live); setWorkOpen(wrap, live); }
    placeCloud(wrap, live);
    workSummary(wrap);
  });
  // le canvas prêté revient à sa place dès qu'aucun groupe en cours ne le tient
  const cv = $('working-orb');
  if (cv && !cv.closest('.work.live') && cv.parentNode !== $('working')) $('working').prepend(cv);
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
    // icône du site (Monsieur 01/12) : seul le domaine de la source part chez le service d'icônes, sans référent
    // un fichier de Walter (16/12) : son icône de fichier et un bouton Télécharger, pas l'icône d'un site
    const own = url.origin === location.origin && url.pathname.startsWith('/files/');
    const ico = document.createElement(own ? 'span' : 'img');
    if (own) { ico.className = 'fav file'; ico.textContent = '📎'; }
    else {
      ico.className = 'fav'; ico.alt = ''; ico.loading = 'lazy'; ico.referrerPolicy = 'no-referrer';
      ico.src = `https://www.google.com/s2/favicons?domain=${encodeURIComponent(url.hostname)}&sz=32`;
      ico.addEventListener('error', () => ico.classList.add('none'), { once: true });
    }
    const label = document.createElement('span');
    // une source sans titre (l'adresse nue) : « domaine › chemin », plus lisible que l'URL entière
    let text = original.textContent.trim();
    if (!text || /^https?:\/\//i.test(text)) text = url.hostname.replace(/^www\./, '') + (url.pathname.length > 1 ? ' › ' + (() => { try { return decodeURI(url.pathname.slice(1)); } catch (_) { return url.pathname.slice(1); } })().replace(/\/$/, '') : '');
    label.textContent = own ? text.replace(/^📎\s*/u, '') : text;   // l'icône de fichier est déjà là
    a.append(ico, label);
    if (own) {
      const dl = document.createElement('span');
      dl.className = 'dl'; dl.setAttribute('role', 'button'); dl.title = 'Télécharger'; dl.setAttribute('aria-label', 'Télécharger');
      dl.innerHTML = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11m-4.5-4.5L12 15l4.5-4.5M5 19.5h14"/></svg>';
      dl.addEventListener('click', (e) => {
        e.preventDefault(); e.stopPropagation();
        const t = document.createElement('a'); t.href = url.pathname; t.download = ''; document.body.appendChild(t); t.click(); t.remove();
      });
      a.append(dl);
    }
    a.title = url.href;
    frag.append(a);
  }
  // refait à chaque mutation du fil : on ne redessine que si la liste a changé (les icônes ne se rechargent pas)
  const sig = [...frag.children].map(a => a.href + '\t' + a.textContent).join('\n');
  if (container.dataset.sig !== sig) { container.replaceChildren(frag); container.dataset.sig = sig; }
  empty.hidden = true;
  // une zone vide n'apparaît pas (Monsieur 01/12) ; son titre porte le nombre d'éléments
  const sec = container.closest('.insp-sec');
  if (sec) { sec.hidden = seen.size === 0; const m = sec.querySelector('.insp-meta'); if (m) m.textContent = seen.size ? String(seen.size) : ''; }
  document.dispatchEvent(new Event('walter:inspector'));
  return seen.size;
}
// a map's own links (Google/OSM attribution, terms, « report an error ») are not sources of the reply
const NOT_SOURCE = '.rich-map, [data-wc-map], .gm-style, .leaflet-control-attribution, .map-area';
function replySources() {
  const out = [];
  const keep = (root) => root.querySelectorAll('a').forEach(a => { if (!a.closest(NOT_SOURCE)) out.push(a); });
  thread.querySelectorAll('.msg.assistant .bubble').forEach(b => {
    keep(b);
    // a GPT web reply is frozen in an iframe: its citations are the pills' source lists
    b.querySelectorAll('iframe').forEach(f => {
      let doc; try { doc = f.contentDocument; } catch (_) { return; }
      if (!doc || !doc.body) return;
      doc.querySelectorAll('[data-wc-src]').forEach(p => {
        let list; try { list = JSON.parse(p.getAttribute('data-wc-src')); } catch (_) { return; }
        if (!Array.isArray(list)) return;
        for (const s of list) {
          if (!s || typeof s.h !== 'string') continue;
          const t = Array.isArray(s.t) && s.t[0] ? String(s.t[0]) : '';
          out.push({ href: s.h, textContent: t || String(s.d || '') });
        }
      });
      doc.querySelectorAll('a').forEach(a => { if (!a.closest(NOT_SOURCE)) out.push({ href: a.href, textContent: a.textContent }); });
    });
  });
  return out;
}
// frozen replies load after the thread is drawn: refresh the list once their content is there
thread.addEventListener('load', (e) => { if (e.target && e.target.tagName === 'IFRAME') refresh(); }, true);
function reflectDocuments() {
  const n = renderLinks($('portal-deliverables'), $('portal-deliverables-empty'), thread.querySelectorAll('.card.deliv a.deliv-open, .bubble a.md-open'))
    + renderLinks($('portal-sources'), $('portal-sources-empty'), replySources());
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
  /* Modèles (Monsieur 01/12) : la bibliothèque du Router dans le Portal — un cube (un modèle) */
  models: '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.5 19.5 7.7v8.6L12 20.5l-7.5-4.2V7.7z"/><path d="M4.5 7.7 12 12l7.5-4.3M12 12v8.5"/></svg>',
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
    const b = railButton(li.textContent.trim(), ICON[li.dataset.id] || ICON.panel, () => li.click());
    b.dataset.id = li.dataset.id || '';
    // 01/12 (owner): the count of pending notifications lives on the bell of the top bar only, not on the rail
    b.classList.toggle('active', li.classList.contains('active') && !$('panel-view').hidden);
    return b;
  }));
  const links = [...$('links').querySelectorAll('a.link')];
  $('rail-links').replaceChildren(...links.map((a) => {
    const label = a.firstChild ? a.firstChild.textContent.trim() : a.textContent.trim();
    const b = railButton(label + ' ↗', ICON.link, () => window.open(a.href, '_blank', 'noopener'));
    return b;
  }));
  const inDot = document.body.classList.contains('in-dot');      // l'onglet Dot (16/12) a sa propre icône
  $('rail-chat').classList.toggle('active', $('panel-view').hidden && !inDot);
  $('rail-dot').classList.toggle('active', $('panel-view').hidden && inDot);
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
  applyMode();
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

/* Sections du panneau ouvert dans la carte latérale (Monsieur 01/12) : la bibliothèque des modèles n'a plus de barre en
   haut ; sa page annonce ses sections, leur nombre, le filtre « Mes choix ≠ n°1 » et l'état du cycle (postMessage, même
   origine), la carte les montre comme les conversations et lui renvoie les choix. La recherche de la carte cherche dans
   ce que la carte montre ; chaque mode garde la sienne. */
const PICON = {
  home: '<rect x="4" y="4" width="7" height="7" rx="1.6"/><rect x="13" y="4" width="7" height="7" rx="1.6"/><rect x="4" y="13" width="7" height="7" rx="1.6"/><rect x="13" y="13" width="7" height="7" rx="1.6"/>',
  chat: '<path d="M5 6.5h14M5 11h14M5 15.5h9"/>',
  image: '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="m4 17.5 5-4.5 4 3.5 3-2.5 4 3.5"/>',
  video: '<rect x="3.5" y="6" width="12" height="12" rx="2.5"/><path d="m15.5 10.5 5-3v9l-5-3"/>',
  audio: '<path d="M4.5 15v-3a7.5 7.5 0 0 1 15 0v3"/><rect x="3.5" y="14" width="4" height="6" rx="1.5"/><rect x="16.5" y="14" width="4" height="6" rx="1.5"/>',
  memory: '<ellipse cx="12" cy="6" rx="7" ry="2.5"/><path d="M5 6v12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>',
  decisions: '<circle cx="12" cy="12" r="8.5"/><path d="m15.5 8.5-2 5-5 2 2-5z"/>',
  subs: '<rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="M3 10h18M7 15h3"/>',
  providers: '<path d="M9 3.5v4M15 3.5v4"/><path d="M6.5 7.5h11v3.5a5.5 5.5 0 0 1-11 0z"/><path d="M12 16.5v4"/>',
  filter: '<path d="M4 5.5h16l-6 7v5l-4 1.5v-6.5z"/>',
  run: '<path d="M8 5.5v13l10.5-6.5z"/>',
  board: '<rect x="3.5" y="4.5" width="5" height="15" rx="1.5"/><rect x="9.5" y="4.5" width="5" height="10" rx="1.5"/><rect x="15.5" y="4.5" width="5" height="12.5" rx="1.5"/>',
  inbox: '<path d="M4 13.5h4.5l1.5 2.5h4l1.5-2.5H20"/><path d="M5.5 6.5h13l1.5 7v4.5a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18v-4.5z"/>',
  today: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  project: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
};
const pico = (k) => '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">' + (PICON[k] || PICON.home) + '</svg>';
let pnav = null;             // ce que la page du panneau ouvert a annoncé
let sideMode = 'chat';       // ce que montre la carte : 'chat' (conversations) ou 'panel' (sections du panneau)
let peekMode = null;         // mode demandé par l'icône survolée, tant que la carte flotte
const queries = { chat: '', panel: '' };
const frame = $('panel-frame');
const panelOpen = () => !$('panel-view').hidden;
const toFrame = (m) => { try { frame.contentWindow.postMessage(m, location.origin); } catch (_) { /* ok */ } };
function searchOf(mode) { return mode === sideMode ? $('portal-search').value : queries[mode]; }
function searchInput() {
  if (sideMode === 'panel') toFrame({ type: 'walter-panel-search', q: $('portal-search').value });
  else filterSessions();
}
/* Monsieur 01/12 : dans un panneau à sections (bibliothèque des modèles), la carte reste toujours fixée, sans toucher
   au choix replié / fixé des conversations, qui revient en sortant. */
const navPanels = new Set();
function lockSide() {
  const lock = panelOpen() && !phone() && (!!pnav || navPanels.has($('panel-view').dataset.panel));
  document.body.classList.toggle('panel-nav', panelOpen() && !!pnav);
  if (lock === document.body.classList.contains('side-locked')) return;
  document.body.classList.toggle('side-locked', lock);
  if (lock) { clearTimeout(peekTimer); peekMode = null; document.body.classList.remove('side-closed', 'side-peek'); return; }
  let open = true; try { open = localStorage.getItem('walter.side') !== '0'; } catch (_) { /* ok */ }
  document.body.classList.toggle('side-closed', !open);
}
function applyMode() {
  lockSide();
  let m = (peeking() && peekMode) || (panelOpen() && pnav ? 'panel' : 'chat');
  if (m === 'panel' && !pnav) m = 'chat';
  if (m === sideMode) return;
  const f = $('portal-search');
  queries[sideMode] = f.value;
  sideMode = m;
  f.value = queries[m];
  const ph = m === 'panel' ? ((pnav && pnav.placeholder) || 'Rechercher un modèle') : 'Rechercher';
  f.placeholder = ph; f.setAttribute('aria-label', m === 'panel' ? ph : 'Rechercher une conversation');
  if (document.activeElement !== f) { $('side-search').hidden = !f.value; $('portal-search-btn').hidden = !!f.value; }
  document.body.dataset.sideMode = m;
  if (m === 'chat') filterSessions();
}
function row(id, html, label, extra) {
  const li = document.createElement('li');
  li.dataset.id = id; li.innerHTML = html;
  const t = document.createElement('span'); t.className = 't'; t.textContent = label; li.append(t);
  if (extra) { const n = document.createElement('span'); n.className = 'n'; n.textContent = extra; li.append(n); }
  return li;
}
function renderPanelNav() {
  if (!pnav) return;
  $('panel-nav').replaceChildren(...(pnav.items || []).map((it) => {
    /* Développement (14/12) : un titre de groupe (« Projets »), une icône nommée et un voyant d'état par ligne. */
    if (it.heading) { const h = document.createElement('li'); h.className = 'ph'; h.setAttribute('role', 'presentation'); h.textContent = it.label; return h; }
    const li = row(it.id, pico(it.icon || it.id), it.label, it.count);
    if (it.tone) li.dataset.tone = it.tone;
    li.classList.toggle('active', it.id === pnav.active);
    if (it.id === pnav.active) li.setAttribute('aria-current', 'page');
    li.addEventListener('click', () => {
      pnav.active = it.id; renderPanelNav();
      toFrame({ type: 'walter-panel-go', id: it.id });
      if (phone()) closeDrawer();
    });
    return li;
  }));
  reflectPanelTop();
  const foot = [];
  if (pnav.run) {
    const li = document.createElement('li');
    li.id = 'panel-run'; li.className = pnav.run.disabled ? 'off' : '';
    li.innerHTML = pico('run');
    const rt = document.createElement('span'); rt.className = 'rt';
    const a = document.createElement('span'); a.textContent = pnav.run.label;
    const st = document.createElement('small'); st.textContent = pnav.run.state || '';
    rt.append(a, st); li.append(rt);
    li.addEventListener('click', () => { if (!pnav.run.disabled) toFrame({ type: 'walter-panel-run' }); });
    foot.push(li);
  }
  $('panel-run-list').replaceChildren(...foot);
}
window.addEventListener('message', (e) => {
  if (e.origin !== location.origin || e.source !== frame.contentWindow) return;
  const m = e.data || {};
  if (m.type !== 'walter-panel-nav' || !Array.isArray(m.items)) return;
  pnav = m; navPanels.add($('panel-view').dataset.panel); renderPanelNav(); applyMode();
});
window.addEventListener('resize', () => applyMode());

/* Filtre et notifications du Router, en haut à droite (Monsieur 01/12). La cloche lit en direct les messages que le
   Router a envoyés sur Telegram (/models/api/notifications), avec les mêmes boutons : une réponse ici vaut un clic sur
   Telegram. En haut, en rouge et épinglé : un classement inaccessible. Le nombre en attente s'affiche sur la cloche et
   sur l'icône Modèles de la barre de gauche. « Effacer les lus » retire de la liste ce qui n'attend plus rien. */
const NOTIF_PANEL = 'models';
const NOTIF_URL = '/models/api/notifications', NOTIFY_URL = '/models/api/notify';
let notifs = null;              // {items, pending} lu au Router
const fmtAt = (iso) => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }).replace(' ', ' · '); };
async function loadNotifs() {
  try {
    const r = await fetch(NOTIF_URL, { cache: 'no-store', credentials: 'same-origin' });
    if (!r.ok) return;
    const o = await r.json();
    if (Array.isArray(o.items)) { notifs = o; reflectPanelTop(); reflectRail(); if (!$('notif-menu').hidden) renderNotifs(); }
  } catch (_) { /* hors ligne : on garde la dernière lecture */ }
}
async function notify(body) {
  const r = await fetch(NOTIFY_URL, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const o = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(o.error || 'Refusé');
  if (Array.isArray(o.items)) { notifs = { items: o.items, pending: o.pending }; reflectPanelTop(); reflectRail(); renderNotifs(); }
  return o;
}
const pendingCount = () => (notifs && notifs.pending) || 0;
function setBadge(el, n) { el.hidden = !n; el.textContent = n > 99 ? '99+' : String(n); }
function reflectPanelTop() {
  if (pnav) {
    const f = $('panel-filter'), on = !!(pnav.filter && pnav.filter.on);
    f.hidden = !pnav.filter;
    if (pnav.filter) {
      f.setAttribute('aria-pressed', String(on));
      f.title = pnav.filter.label + (pnav.filter.count ? ' (' + pnav.filter.count + ')' : '');
      $('panel-filter-n').textContent = pnav.filter.count || '';
    }
  }
  const n = pendingCount();
  setBadge($('panel-bell-n'), n);
  $('panel-bell').title = n ? `Notifications (${n} en attente)` : 'Notifications';
}
$('panel-filter').addEventListener('click', () => {
  if (!pnav || !pnav.filter) return;
  pnav.filter.on = !pnav.filter.on; toFrame({ type: 'walter-panel-filter', on: pnav.filter.on }); reflectPanelTop();
});
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function renderNotifs() {
  const items = (notifs && notifs.items) || [];
  const readable = items.some((x) => !x.pending && !x.red);
  $('notif-clear').hidden = !readable;
  $('notif-count').textContent = pendingCount() ? pendingCount() + ' en attente' : '';
  if (!items.length) { $('notif-list').replaceChildren(el('div', 'ni-empty', notifs ? 'Aucune notification' : 'Chargement…')); return; }
  $('notif-list').replaceChildren(...items.map((x) => {
    const card = el('div', 'ni' + (x.red ? ' red' : '') + (x.pending ? ' wait' : ''));
    const top = el('div', 'ni-top');
    top.append(el('span', 'ni-at', fmtAt(x.at)));
    if (x.red) top.append(el('span', 'ni-chip red', 'épinglé'));
    else if (x.pending) top.append(el('span', 'ni-chip', 'en attente'));
    else if (x.done) top.append(el('span', 'ni-chip done', x.done));
    if (!x.pending && !x.red) {
      const del = el('button', 'ni-del'); del.type = 'button'; del.setAttribute('aria-label', 'Supprimer'); del.title = 'Supprimer';
      del.innerHTML = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>';
      del.addEventListener('click', async (e) => { e.stopPropagation(); card.classList.add('busy'); try { await notify({ action: 'hide', ids: x.ids }); } catch (err) { card.classList.remove('busy'); } });
      top.append(del);
    }
    const t = el('div', 'ni-t', x.text);
    t.addEventListener('click', () => card.classList.toggle('open'));
    card.append(top, t);
    if (x.effects && x.effects.length) card.append(el('div', 'ni-eff', x.effects.join('\n')));
    for (const row of x.buttons || []) {
      const r = el('div', 'ni-btns');
      for (const b of row) {
        const btn = el('button', 'ni-btn', b.label); btn.type = 'button';
        btn.addEventListener('click', async (e) => {
          e.stopPropagation();
          card.querySelectorAll('.ni-btn').forEach((z) => { z.disabled = true; });
          btn.classList.add('on');
          try { await notify({ action: 'answer', data: b.data }); }
          catch (err) { card.querySelectorAll('.ni-btn').forEach((z) => { z.disabled = false; }); btn.classList.remove('on'); card.append(el('div', 'ni-err', err.message)); }
        });
        r.append(btn);
      }
      card.append(r);
    }
    return card;
  }));
}
function closeNotifs() { $('notif-menu').hidden = true; $('panel-bell').setAttribute('aria-expanded', 'false'); }
function openNotifs() {
  const menu = $('notif-menu');
  renderNotifs();
  menu.hidden = false;
  const r = $('panel-bell').getBoundingClientRect(), w = menu.offsetWidth;
  menu.style.top = Math.round(r.bottom + 8) + 'px';
  menu.style.left = Math.round(Math.max(8, Math.min(window.innerWidth - w - 8, r.right - w))) + 'px';
  $('panel-bell').setAttribute('aria-expanded', 'true');
  loadNotifs();
}
$('panel-bell').addEventListener('click', () => { if ($('notif-menu').hidden) openNotifs(); else closeNotifs(); });
$('notif-clear').addEventListener('click', async () => { $('notif-clear').disabled = true; try { await notify({ action: 'hide' }); } catch (_) { /* ok */ } $('notif-clear').disabled = false; });
document.addEventListener('pointerdown', (e) => { if (!$('notif-menu').hidden && !e.target.closest('#notif-menu, #panel-bell')) closeNotifs(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('notif-menu').hidden) { closeNotifs(); $('panel-bell').focus(); } });
window.addEventListener('resize', closeNotifs);
window.addEventListener('blur', () => { if (document.activeElement === frame) closeNotifs(); });   // clic dans la page du panneau
loadNotifs(); setInterval(loadNotifs, 120000);
/* Autre page dans le cadre (ou plus de page) : ses sections ne valent plus ; la nouvelle les annonce à son tour. */
new MutationObserver(() => { pnav = null; queries.panel = ''; closeNotifs(); applyMode(); }).observe(frame, { attributes: true, attributeFilter: ['src'] });
frame.addEventListener('load', () => toFrame({ type: 'walter-panel-hello' }));
$('panel-back').addEventListener('click', () => { closeDrawer(); $('rail-chat').click(); });

/* Mode flottant : volet replié, le survol de l'icône Conversations l'affiche par-dessus la conversation ; le
   bouton du volet (dans la carte) le fixe ; il disparaît quand la souris s'en va, ou avec Échap. */
let peekTimer = null;
const peeking = () => document.body.classList.contains('side-peek');
const peek = (on, mode) => {
  clearTimeout(peekTimer); peekMode = on ? (mode || 'chat') : null;
  document.body.classList.toggle('side-peek', on); applyMode();
};
const peekIn = (mode) => {
  clearTimeout(peekTimer);
  if (phone() || !document.body.classList.contains('side-closed')) return;
  if (peeking()) { if (peekMode !== mode) { peekMode = mode; applyMode(); } return; }
  peekTimer = setTimeout(() => peek(true, mode), 120);
};
const peekOut = () => { clearTimeout(peekTimer); if (peeking()) peekTimer = setTimeout(() => peek(false), 320); };
/* Monsieur 01/12 : la carte des conversations n'apparaît qu'au survol de SON icône (bulle), plus de toute la bande ;
   celle des sections du panneau ouvert, au survol de l'icône de ce panneau. */
$('rail-chat').addEventListener('mouseenter', () => peekIn('chat'));
$('rail-chat').addEventListener('mouseleave', peekOut);
$('rail-panels').addEventListener('mouseover', (e) => {
  const b = e.target.closest('.rail-btn');
  if (b && pnav && panelOpen() && b.dataset.id === $('panel-view').dataset.panel) peekIn('panel');
});
$('rail-panels').addEventListener('mouseleave', peekOut);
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
  route = ['gpt-web', 'dot', 'opus', 'obliterated'].includes(r) ? r : '';   // Dot (14/12) : son agent ChatGPT ; Opus (16/12), Obliterated (24/12) : W.Alter sur ce modèle
  try { localStorage.setItem('walter.route', route); } catch (_) { /* ok */ }
  refresh();
}
const ROUTE_LABEL = { 'gpt-web': 'GPT web', dot: 'Dot', opus: 'Opus 5.6', obliterated: 'Obliterated' };
function reflectRoute() {
  if ((document.body.dataset.route || '') !== route) {
    if (route) document.body.dataset.route = route; else delete document.body.dataset.route;
  }
  const ph = route === 'dot' ? 'Écrivez à Dot…' : route === 'gpt-web' ? 'Écrivez à ChatGPT…' : 'Écrivez à W.Alter…';
  if ($('input').placeholder !== ph) $('input').placeholder = ph;
  const chip = $('route-chip'), label = ROUTE_LABEL[route] || 'Auto';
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
window.walterRoute = { set: setRoute, get: () => route };   // Fork vers GPT web / W.Alter (app.js, 10/12)
$('model-name').addEventListener('click', (e) => openModelMenu(e.currentTarget));
$('route-chip').addEventListener('click', (e) => openModelMenu(e.currentTarget));
$('model-menu').addEventListener('click', (e) => {
  const b = e.target.closest('[data-route]'); if (!b) return;
  const was = route;
  setRoute(b.dataset.route); closeModelMenu(); $('input').focus();
  if (route === 'dot' && was !== 'dot') window.walterChat?.openDot?.();     // Dot = une seule conversation, la sienne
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
  if (route === 'opus') { name.textContent = 'Opus 5.6'; name.title = 'W.Alter répond sur Opus 5.6, effort High, choisi par vous (Decision ne choisit ni le palier ni l\'effort) — cliquer pour changer'; name.classList.remove('auto'); }
  else if (route === 'obliterated') { name.textContent = 'Obliterated'; name.title = 'W.Alter répond sur le meilleur modèle sans censure du Router, choisi par vous — cliquer pour changer'; name.classList.remove('auto'); }
  else if (route === 'dot') { name.textContent = 'Dot'; name.title = 'Vos messages partent à Dot, votre agent ChatGPT ; ses réponses arrivent ici — cliquer pour changer'; name.classList.remove('auto'); }
  else if (route) { name.textContent = 'GPT web'; name.title = 'Vos messages partent tels quels à ChatGPT (GPT-6.2, réflexion élevée) — cliquer pour changer'; name.classList.remove('auto'); }
  else if (last && !last.title.startsWith('gpt-web/')) { name.textContent = prettyModel(last.title); name.title = 'Modèle de la dernière réponse : ' + last.title + ' — cliquer pour changer'; name.classList.remove('auto'); }
  else { name.textContent = 'Auto'; name.title = 'Le Router choisira le modèle — cliquer pour changer'; name.classList.add('auto'); }
}
function alignModel() {
  const bar = $('model-bar'), c = $('composer');
  if (!bar) return;   // bande du bas retirée le 01/12 : le choix du modèle est dans la saisie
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
    reflectActiveTab(); applyMode(); filterSessions(); reflectConfiguration(); reflectRail(); tidyTools(thread); groupWork(); reflectDocuments(); reflectRoute(); reflectModel(); alignModel(); reflectSteps();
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
/* Un seul bouton rond pendant un tour (Monsieur 16/12, « pas élégant » d'avoir Envoyer bleu + un carré Arrêter) :
   saisie vide → Arrêter à la place d'Envoyer ; dès que Monsieur écrit (ou joint un fichier) → Envoyer (ajouter au
   tour en cours). app.js garde ses deux boutons et leur logique ; on range Arrêter juste avant Envoyer. */
send.before($('stop'));
const composerText = () => {
  const has = !!$('input').value.trim() || !!$('attached').children.length;
  $('composer').classList.toggle('has-text', has);
};
$('input').addEventListener('input', composerText);
new MutationObserver(composerText).observe(send, { attributes: true, attributeFilter: ['disabled'] });   // après un envoi, la saisie est vidée
new MutationObserver(composerText).observe($('attached'), { childList: true });
composerText();
/* Le nom affiché par app.js (#brand, caché) est recopié dans la bande du haut et le tiroir du téléphone. */
const brandDrawer = () => { $('brand-drawer').textContent = $('brand-top').textContent = $('brand').textContent; };
new MutationObserver(brandDrawer).observe($('brand'), { childList: true, characterData: true, subtree: true });
brandDrawer();
document.body.dataset.walterPortal = 'v12';

/* Largeur de la barre latérale au choix (Monsieur 30/11 : « faut que la barre latérale puisse être redimensionnée ») :
   poignée sur son bord droit, glisser pour régler (220–560 px), double-clic pour revenir à la largeur d'origine ;
   retenue sur cet appareil. Ordinateur seulement : sur téléphone c'est un tiroir. */
(() => {
  const sb = $('sidebar'), root = document.documentElement, KEY = 'walter.side-w', MIN = 220, MAX = 560;
  const set = (w) => { if (w) root.style.setProperty('--side', w + 'px'); else root.style.removeProperty('--side'); };
  try { const w = +localStorage.getItem(KEY); if (w >= MIN && w <= MAX) set(w); } catch (_) { /* ok */ }
  const h = document.createElement('div');
  h.className = 'side-resize'; h.setAttribute('role', 'separator'); h.setAttribute('aria-orientation', 'vertical');
  h.title = 'Glisser pour redimensionner (double-clic : largeur d’origine)';
  sb.appendChild(h);
  h.addEventListener('pointerdown', (e) => {
    if (phone() || e.button !== 0) return;
    e.preventDefault(); h.setPointerCapture(e.pointerId);
    const x0 = e.clientX, w0 = sb.getBoundingClientRect().width;
    document.body.classList.add('side-resizing');
    const move = (ev) => set(Math.round(Math.min(MAX, Math.max(MIN, w0 + ev.clientX - x0))));
    const up = () => {
      h.removeEventListener('pointermove', move); document.body.classList.remove('side-resizing');
      try { localStorage.setItem(KEY, String(Math.round(sb.getBoundingClientRect().width))); } catch (_) { /* ok */ }
    };
    h.addEventListener('pointermove', move);
    h.addEventListener('pointerup', up, { once: true }); h.addEventListener('pointercancel', up, { once: true });
  });
  h.addEventListener('dblclick', () => { set(0); try { localStorage.removeItem(KEY); } catch (_) { /* ok */ } });
})();
