// W.Alter — interface web du Walter Engine. JS pur, sans dépendance.
// ?pane=1 : le Portal dans la 2e fenêtre de chat, à droite (Monsieur 01/12) — sans rail ni liste, et sans toucher à la
// dernière conversation retenue de la fenêtre principale.
const EMBED = new URLSearchParams(location.search).has('pane');

/* ───────── Markdown sûr ───────── */
export function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function emph(s) {
  return s
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/__(.+?)__/g, '<strong>$1</strong>')
    .replace(/~~(.+?)~~/g, '<del>$1</del>')
    .replace(/(^|[^*\w])\*([^*\s](?:[^*]*?[^*\s])?)\*(?!\*)/g, '$1<em>$2</em>')
    .replace(/(^|[^_\w])_([^_\s](?:[^_]*?[^_\s])?)_(?![_\w])/g, '$1<em>$2</em>');
}

// une adresse sans texte (Monsieur 18/12 « des adresses entières au lieu de liens ») : domaine/chemin, sans paramètres
function shortUrl(url) {
  let t = url.replace(/^https?:\/\/(www\.)?/i, '').replace(/[?#].*$/, '').replace(/\/$/, '');
  try { t = decodeURI(t); } catch (e) { /* tel quel */ }
  return t.length > 60 ? t.slice(0, 59) + '…' : t;
}
const link = (url, html) => '<a href="' + esc(url) + '" title="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + html + '</a>';

export function inline(src) {
  const stash = [];
  const put = (h) => '\u0000' + (stash.push(h) - 1) + '\u0000';
  let s = String(src).replace(/`([^`\n]+)`/g, (m, c) => put('<code>' + esc(c) + '</code>'));
  // toutes les formes Markdown d'un lien ramenées à [texte](adresse) : (<adresse>) — celle de Dot —, (adresse "titre")
  s = s.replace(/\]\(\s*<((?:https?:\/\/|\/files\/)[^<>\n]+)>(?:\s+(?:"[^"\n]*"|'[^'\n]*'))?\s*\)/g, (m, url) =>
    '](' + url.trim().replace(/[\s()]/g, (c) => ({ '(': '%28', ')': '%29' }[c] || '%20')) + ')');
  s = s.replace(/\]\(((?:https?:\/\/|\/files\/)[^\s<>]+)\s+(?:"[^"\n]*"|'[^'\n]*')\s*\)/g, ']($1)');
  // images served by the engine only (/files/…): a GPT web answer shows its pictures in place, never a hot-link
  s = s.replace(/!\[([^\]\n]*)\]\((\/files\/[A-Za-z0-9]+\/[\w.%-]+)\)/g, (m, alt, url) =>
    put('<a class="md-img" href="' + url + '" target="_blank" rel="noopener"><img src="' + url + '" alt="' + esc(alt) + '" loading="lazy"></a>'));
  // files served by the engine (16/12, Monsieur « je peux pas télécharger ou ouvrir les éléments ») : ouvrir + télécharger
  s = s.replace(/\[([^\]\n]+)\]\((\/files\/[A-Za-z0-9]+\/[\w.%-]+)\)/g, (m, label, url) =>
    put('<span class="md-file"><a class="md-open" href="' + url + '" target="_blank" rel="noopener">' + esc(label) + '</a>' +
        '<a class="md-dl" href="' + url + '" download aria-label="Télécharger" title="Télécharger"><svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11m-4.5-4.5L12 15l4.5-4.5M5 19.5h14"/></svg></a></span>'));
  // avant esc : l'adresse est échappée une seule fois, par link() ; une paire de parenthèses dans l'adresse est gardée
  s = s.replace(/\[([^\]\n]+)\]\((https?:\/\/(?:[^\s()<>\u0000]|\([^\s()<>\u0000]*\))+)\)/g, (m, label, url) =>
    put(link(url, /^https?:\/\/\S+$/i.test(label) ? esc(shortUrl(label)) : emph(esc(label)))));
  s = s.replace(/<(https?:\/\/[^\s<>\u0000]+)>/g, (m, url) => put(link(url, esc(shortUrl(url)))));
  s = s.replace(/(^|[\s(*«"“])(https?:\/\/(?:[^\s()<>*"\u0000]|\([^\s()<>*"\u0000]*\))*(?:[^\s()<>*"\u0000.,;:!?\]]|\([^\s()<>*"\u0000]*\)))/g, (m, pre, url) =>
    pre + put(link(url, esc(shortUrl(url)))));
  s = emph(esc(s));
  for (let i = 0; i < 5 && s.indexOf('\u0000') >= 0; i++)
    s = s.replace(/\u0000(\d+)\u0000/g, (m, n) => stash[+n]);
  return s;
}

// une image servie par le moteur (carte de livrable, lien d'une réponse)
const IMAGE_FILE = /^\/files\/[a-z0-9]+\/[^/]+\.(png|jpe?g|webp|gif|avif|svg)$/i;

const RE = {
  fence: /^\s{0,3}(`{3,}|~{3,})\s*([\w+#.-]*)\s*$/,
  head: /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/,
  hr: /^\s{0,3}([-*_])(\s*\1){2,}\s*$/,
  quote: /^\s{0,3}>\s?(.*)$/,
  li: /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/,
  tsep: /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/,
};

function cells(line) {
  let t = line.trim();
  if (t.startsWith('|')) t = t.slice(1);
  if (t.endsWith('|')) t = t.slice(0, -1);
  return t.split('|').map((c) => c.trim());
}

function codeBlock(lang, lines) {
  return '<div class="codeblock"><div class="codehead"><span>' + esc(lang || 'code') +
    '</span><button type="button" class="copy">Copier</button></div><pre><code>' +
    esc(lines.join('\n')) + '</code></pre></div>';
}

function renderList(items, i, base) {
  // items: [{indent, ordered, text}] ; renvoie [html, nextIndex]
  const ordered = items[i].ordered;
  const tag = ordered ? 'ol' : 'ul';
  let html = '<' + tag + '>';
  while (i < items.length && items[i].indent >= base) {
    if (items[i].indent > base) {
      const [sub, ni] = renderList(items, i, items[i].indent);
      html = html.replace(/<\/li>$/, sub + '</li>');
      i = ni;
      continue;
    }
    if (items[i].ordered !== ordered) break;
    html += '<li>' + inline(items[i].text) + '</li>';
    i++;
  }
  return [html + '</' + tag + '>', i];
}

export function renderMarkdown(text) {
  const lines = String(text == null ? '' : text).replace(/\r\n?/g, '\n').split('\n');
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if (!line.trim()) { i++; continue; }
    if ((m = RE.fence.exec(line))) {
      const mark = m[1], lang = m[2], buf = [];
      i++;
      while (i < lines.length && !(lines[i].trim().startsWith(mark[0].repeat(mark.length)) && /^\s*[`~]+\s*$/.test(lines[i]))) buf.push(lines[i++]);
      i++;
      out.push(codeBlock(lang, buf));
      continue;
    }
    if ((m = RE.head.exec(line))) { const n = m[1].length; out.push('<h' + n + '>' + inline(m[2]) + '</h' + n + '>'); i++; continue; }
    if (RE.hr.test(line)) { out.push('<hr>'); i++; continue; }
    if (RE.quote.test(line)) {
      const buf = [];
      while (i < lines.length && (m = RE.quote.exec(lines[i]))) { buf.push(m[1]); i++; }
      out.push('<blockquote>' + renderMarkdown(buf.join('\n')) + '</blockquote>');
      continue;
    }
    if (line.includes('|') && i + 1 < lines.length && RE.tsep.test(lines[i + 1]) && lines[i + 1].includes('-')) {
      const head = cells(line);
      i += 2;
      let h = '<div class="tablewrap"><table><thead><tr>' + head.map((c) => '<th>' + inline(c) + '</th>').join('') + '</tr></thead><tbody>';
      while (i < lines.length && lines[i].trim() && lines[i].includes('|')) {
        h += '<tr>' + cells(lines[i]).map((c) => '<td>' + inline(c) + '</td>').join('') + '</tr>';
        i++;
      }
      out.push(h + '</tbody></table></div>');
      continue;
    }
    if (RE.li.test(line)) {
      const items = [];
      while (i < lines.length) {
        const mm = RE.li.exec(lines[i]);
        if (mm) { items.push({ indent: mm[1].replace(/\t/g, '    ').length, ordered: /\d/.test(mm[2]), text: mm[3] }); i++; }
        else if (lines[i].trim() && /^\s{2,}\S/.test(lines[i]) && items.length) { items[items.length - 1].text += ' ' + lines[i].trim(); i++; }
        else break;
      }
      const base = Math.min(...items.map((x) => x.indent));
      let k = 0;
      while (k < items.length) { const [h, nk] = renderList(items, k, base); out.push(h); k = nk > k ? nk : k + 1; }
      continue;
    }
    const buf = [];
    while (i < lines.length && lines[i].trim() && !RE.fence.test(lines[i]) && !RE.head.test(lines[i]) &&
      !RE.quote.test(lines[i]) && !RE.hr.test(lines[i]) && !(RE.li.test(lines[i]) && buf.length)) buf.push(lines[i++]);
    if (!buf.length) { buf.push(lines[i++]); }
    out.push('<p>' + buf.map(inline).join('<br>') + '</p>');
  }
  return out.join('');
}

/* ───────── Application ───────── */
if (typeof document !== 'undefined') main();

function main() {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

  const S = {
    config: { name: 'W.Alter', tagline: 'Bonjour Monsieur. Que puis-je faire pour vous ?', panels: [], links: [] },
    sessions: [], sid: null, busy: false, lastSeq: 0, firstSeq: 0,
    es: null, esTries: 0, esTimer: null,
    tools: new Map(), approvals: new Map(), pending: new Map(), // request_id -> session_id
    live: null, liveText: '', liveRaf: 0, liveView: null, liveEv: null, think: null, thinkText: '', thinkRaf: 0, panel: null, opening: 0,
    dot: { sid: null, known: false, unread: 0, cursor: null, done: false, loading: false, of: null },   // l'onglet Dot (16/12)
  };
  const EVENT_TYPES = ['turn.started', 'turn.ended', 'turn.superseded', 'message.user', 'message.delta', 'message.live', 'reasoning.delta', 'message.assistant',
    'tool.called', 'tool.result', 'notice', 'approval.requested', 'approval.answered', 'deliverable', 'session.title'];

  /* API */
  class ApiError extends Error { constructor(status, code, msg) { super(msg); this.status = status; this.code = code; } }
  async function api(body) {
    let r;
    try {
      r = await fetch('/v1', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ version: 1, ...body }) });
    } catch (e) { throw new ApiError(0, 'network', 'Connexion impossible'); }
    let data = null;
    try { data = await r.json(); } catch (e) { /* vide */ }
    if (!r.ok) {
      const err = new ApiError(r.status, data?.error?.code, data?.error?.message || ('Erreur ' + r.status));
      if (r.status === 401) showBanner('Session expirée — rechargez la page', true);
      throw err;
    }
    return data || {};
  }
  let bannerTimer = 0;
  function showBanner(msg, sticky) {
    const b = $('banner'); b.textContent = msg; b.hidden = false;
    clearTimeout(bannerTimer);
    if (!sticky) bannerTimer = setTimeout(() => { b.hidden = true; }, 8000);
  }
  const fail = (e) => { if (e.status !== 401) showBanner(e.status === 0 ? 'Connexion perdue — nouvelle tentative…' : 'Erreur : ' + e.message); };

  /* Scroll — damped 60fps follower during streaming, yields immediately when the user scrolls up */
  const msgs = $('messages'), thread = $('thread');
  const nearBottom = () => msgs.scrollHeight - msgs.scrollTop - msgs.clientHeight < 120;
  let scrollRaf = 0, userUp = false;
  const cancelFollow = () => { if (scrollRaf) { cancelAnimationFrame(scrollRaf); scrollRaf = 0; } };
  msgs.addEventListener('wheel', (e) => { if (e.deltaY < 0) { userUp = true; cancelFollow(); } else if (nearBottom()) userUp = false; }, { passive: true });
  msgs.addEventListener('touchstart', () => { userUp = !nearBottom(); }, { passive: true });
  msgs.addEventListener('scroll', () => { if (nearBottom()) userUp = false; }, { passive: true });
  const toBottom = () => { userUp = false; cancelFollow(); msgs.scrollTop = msgs.scrollHeight; };
  function followBottom() {
    if (userUp || scrollRaf) return;
    const step = () => {
      scrollRaf = 0;
      if (userUp) return;
      const target = msgs.scrollHeight - msgs.clientHeight;
      const diff = target - msgs.scrollTop;
      if (diff <= 1) { if (diff > 0) msgs.scrollTop = target; return; }
      msgs.scrollTop += diff > 320 ? diff * 0.32 : Math.max(1.2, diff * 0.2);
      scrollRaf = requestAnimationFrame(step);
    };
    scrollRaf = requestAnimationFrame(step);
  }
  // une image ou une vidéo livrée prend sa hauteur une fois chargée : le bas de la conversation reste visible si on y était
  const mediaReady = (e) => {
    if (userUp || !e.target.closest?.('.card.deliv')) return;
    if (msgs.scrollHeight - msgs.scrollTop - msgs.clientHeight < e.target.offsetHeight + 120) toBottom();
  };
  for (const t of ['load', 'loadedmetadata']) thread.addEventListener(t, mediaReady, true);
  function withScroll(fn, smooth) { const stick = !userUp && nearBottom(); fn(); if (stick) (smooth ? followBottom : toBottom)(); }

  /* Sous une réponse, au survol (Monsieur 10/12) : Copier, Fork (la conversation jusqu'à cette réponse), le palier
     utilisé et le temps. Le modèle et son effort sont dans l'infobulle du palier. */
  const TIER_BY = { chosen: 'choisi par vous dans le menu', named: 'demandé par vous', asked: 'demandé par vous', pinned: 'niveau de la conversation',
    raised: 'monté en cours de travail', delegated: 'choisi par l’agent qui délègue', inherited: 'repris du message précédent', decision: 'choisi par Decision', rule: 'réponse courte' };
  const ICON_COPY = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5V6.5a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/></svg>';
  const ICON_REGEN = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4h-4"/></svg>';
  const ICON_FORK = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="7" cy="5.5" r="2"/><circle cx="7" cy="18.5" r="2"/><circle cx="17" cy="8.5" r="2"/><path d="M7 7.5v9M17 10.5c0 3.5-4 3-8.5 6.5"/></svg>';
  function dureeTxt(ms) {
    const s = Math.max(0, Math.round(ms / 1000));
    return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')}` : `${Math.floor(s / 3600)} h ${String(Math.floor(s % 3600 / 60)).padStart(2, '0')}`;
  }
  function closeForkMenu() {
    const open = document.querySelector('.fork-menu'); if (!open) return null;
    open.parentNode.classList.remove('menu-open'); open.remove(); return open._owner;
  }
  document.addEventListener('pointerdown', (e) => { if (!e.target.closest('.fork-menu, .mf-btn')) closeForkMenu(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeForkMenu(); });
  function replyFoot(m, ev, startedAt) {
    m.querySelector(':scope > .msg-foot')?.remove();
    const f = el('div', 'msg-foot');
    const copy = el('button', 'mf-btn'); copy.type = 'button'; copy.innerHTML = ICON_COPY; copy.title = 'Copier'; copy.setAttribute('aria-label', 'Copier');
    copy.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(m._text || m.innerText); copy.classList.add('done'); copy.title = 'Copié'; setTimeout(() => { copy.classList.remove('done'); copy.title = 'Copier'; }, 1500); } catch (_) { /* ok */ }
    });
    const fork = el('button', 'mf-btn'); fork.type = 'button'; fork.innerHTML = ICON_FORK;
    fork.title = 'Fork : nouvelle conversation jusqu’à cette réponse'; fork.setAttribute('aria-label', 'Fork');
    fork.setAttribute('aria-haspopup', 'menu');
    // Fork vers W.Alter ou vers GPT web (Monsieur 10/12) : la nouvelle conversation reprend tout jusqu'à cette réponse ;
    // vers GPT web, ChatGPT reçoit cet historique avec le premier message (moteur : _web_unseen).
    const forkTo = async (route) => {
      closeForkMenu();
      if (!S.sid || ev.turn == null) return;
      fork.disabled = true;
      try {
        const r = await api({ op: 'session.fork', session_id: S.sid, until_turn: ev.turn });
        window.walterRoute?.set(route);
        await refreshSessions(); go('#/c/' + r.session_id);
      } catch (e) { showBanner(e.message || 'Fork impossible pour l’instant'); } finally { fork.disabled = false; }
    };
    fork.addEventListener('click', (e) => {
      e.stopPropagation();
      if (closeForkMenu() === fork) return;
      const menu = el('div', 'fork-menu'); menu.setAttribute('role', 'menu');
      for (const [route, t, d] of [['', 'Dans W.Alter', 'Le Router choisit le modèle'], ['gpt-web', 'Vers GPT web', 'ChatGPT reçoit toute la conversation']]) {
        const b = el('button'); b.type = 'button'; b.setAttribute('role', 'menuitem');
        b.innerHTML = `<span class="fm-t">${t}</span><span class="fm-d">${d}</span>`;
        b.addEventListener('click', () => forkTo(route));
        menu.appendChild(b);
      }
      menu._owner = fork; f.appendChild(menu); f.classList.add('menu-open');
    });
    f.append(copy, fork);
    if (!m.classList.contains('via-web')) {     // une réponse GPT web vit dans la conversation ChatGPT : pas rejouée ici
      const regen = el('button', 'mf-btn mf-regen'); regen.type = 'button'; regen.innerHTML = ICON_REGEN;
      regen.title = 'Régénérer la réponse'; regen.setAttribute('aria-label', 'Régénérer');
      regen.addEventListener('click', async () => {
        if (!S.sid || S.busy) return;
        regen.disabled = true;
        try { await api({ op: 'turn.regenerate', session_id: S.sid, turn: ev.turn, idempotency_key: uuid() }); }
        catch (e) { showBanner(e.message || 'Régénération impossible'); regen.disabled = false; }
      });
      f.append(regen);
    }
    for (const o of thread.querySelectorAll('.msg-foot.last')) o.classList.remove('last');
    f.classList.add('last');
    const ms = ev.ms || (startedAt && ev.at ? ev.at - startedAt : 0);
    const meta = el('span', 'mf-meta');
    if (ev.level) {
      const t = el('span', 'mf-tier'); t.textContent = ev.level; t.dataset.tier = ev.level;
      const model = ev.model ? String(ev.model).split('/').slice(1).join('/') || ev.model : '';
      t.title = [ev.tier_by === 'chosen' ? `${ev.level}, ${TIER_BY.chosen}` : TIER_BY[ev.tier_by] ? `Palier ${ev.level}, ${TIER_BY[ev.tier_by]}` : `Palier ${ev.level}`,
        model && `${model}${ev.effort ? ' · effort ' + ev.effort : ''}`].filter(Boolean).join('\n');
      meta.append(t);
    }
    if (ms > 0) { const d = el('span', 'mf-time'); d.textContent = dureeTxt(ms); meta.append(d); }
    if (meta.childNodes.length) f.append(meta);
    m.appendChild(f);
  }

  /* Rendu des événements */
  function bubble(role, html, cls) {
    const m = el('div', 'msg ' + role + (cls ? ' ' + cls : ''));
    const b = el('div', 'bubble');
    if (html != null) b.innerHTML = html; // html toujours issu de renderMarkdown/esc
    m.appendChild(b);
    // Répondre à ce message (Monsieur 16/12, comme dans Dot) : il est cité en tête du prochain message
    const rb = el('button', 'msg-reply'); rb.type = 'button'; rb.title = 'Répondre à ce message'; rb.setAttribute('aria-label', 'Répondre à ce message');
    rb.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 8.5 5 13l4.5 4.5"/><path d="M5.5 13H14a5 5 0 0 0 5-5V6"/></svg>';
    rb.addEventListener('click', (e) => {         // le texte tel qu'il s'affiche (sans Markdown), son début s'il est long
      e.stopPropagation();
      const t = (b.innerText || m._text || '').replace(/\n{2,}/g, '\n').trim();
      addQuote(t.length > 320 ? t.slice(0, 320).replace(/\s+\S*$/, '') + '…' : t);
    });
    if (role === 'user') m.prepend(rb); else m.appendChild(rb);
    return [m, b];
  }
  // le message auquel celui-ci répond (Dot, 16/12) : une ligne au-dessus de son texte
  function replyLine(r) {
    const d = el('div', 'reply-to');
    d.append(el('span', 'rt-who', r.author === 'owner' ? 'Vous' : 'Dot'), el('span', 'rt-t', String(r.text || '').replace(/\s+/g, ' ').slice(0, 220)));
    return d;
  }
  // ses citations (« > … » en tête) : un bloc de citation, puis ce qu'il a écrit
  // un message : des blocs « > citation » et du texte, dans l'ordre (chaque citation suivie de sa réponse, 17/12)
  function userText(b, words) {
    if (!/^>/m.test(words)) { b.textContent = words; return; }
    const lines = words.split('\n'), parts = []; let i = 0;
    while (i < lines.length) {
      if (/^>/.test(lines[i])) {
        const q = [];
        while (i < lines.length && /^>/.test(lines[i])) { q.push(lines[i].replace(/^>\s?/, '')); i++; }
        parts.push(['q', q.join('\n').trim()]);
      } else {
        const t = [];
        while (i < lines.length && !/^>/.test(lines[i])) { t.push(lines[i]); i++; }
        const txt = t.join('\n').trim(); if (txt) parts.push(['t', txt]);
      }
    }
    b.textContent = '';
    parts.forEach(([k, v]) => b.append(k === 'q' ? el('div', 'quote', v) : el('div', 'qtext', v)));
  }
  // A frozen ChatGPT reply (GPT web): its own page in an inert frame (sandbox without scripts; the engine also serves
  // it with a CSP sandbox), as tall as its content, followed as it lays out (fonts, images). The Portal makes it
  // interactive from outside (owner 2026-11-29, « la carte n'est pas interactive… quand je clique sur les images elles
  // grossissent pas »): images open in a viewer, each map becomes a real map with its places, each citation pill
  // lists its sources. The page itself never runs code; what it carries (places, sources) is read as text.
  // Saved GPT web replies before 2026-12-07 kept raw light-mode data:image/svg+xml diagrams (dark ink on dark cards,
  // percentage width without height collapsing in WebKit flex columns): repair them in-frame as base64 dark SVGs.
  function fixRichSvgs(doc, fit) {
    const darkInk = (c) => {
      if (!c) return false;
      const s = String(c).trim().toLowerCase();
      if (s === 'black') return true;
      let r, g, b, m;
      if ((m = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/.exec(s))) { r = +m[1]; g = +m[2]; b = +m[3]; }
      else if ((m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/.exec(s))) {
        const h = m[1].length === 3 ? m[1].replace(/./g, x => x + x) : m[1];
        r = parseInt(h.slice(0, 2), 16); g = parseInt(h.slice(2, 4), 16); b = parseInt(h.slice(4, 6), 16);
      } else return false;
      return Math.max(r, g, b) < 110 && (Math.max(r, g, b) - Math.min(r, g, b)) < 35;
    };
    for (const im of doc.querySelectorAll('img[src^="data:image/svg+xml"]')) {
      try {
        const raw = im.getAttribute('src') || '';
        const m = /^data:image\/svg\+xml((?:;[^;,]*)*),([\s\S]*)$/i.exec(raw);
        if (!m) continue;
        const isB64 = /;base64(?:$|;)/i.test(m[1] || '');
        let txt;
        if (isB64) {
          const bin = atob(m[2].replace(/\s+/g, '')), u8 = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
          txt = new TextDecoder().decode(u8);
        } else txt = decodeURIComponent(m[2].replace(/%(?![0-9a-fA-F]{2})/g, '%25'));
        const sd = new DOMParser().parseFromString(txt, 'image/svg+xml');
        const svg = sd && sd.documentElement;
        if (!svg || svg.localName !== 'svg' || sd.querySelector('parsererror')) continue;
        if (!svg.getAttribute('xmlns')) svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
        const col = svg.style.color || svg.getAttribute('color') || '';
        if (!col || darkInk(col)) svg.style.color = '#ededed';
        const vb = (svg.getAttribute('viewBox') || '').trim().split(/[\s,]+/).map(Number);
        if (vb.length === 4 && vb[2] > 0 && vb[3] > 0) {
          const w = svg.getAttribute('width') || '', h = svg.getAttribute('height') || '';
          if (!w || /%/.test(w)) svg.setAttribute('width', String(vb[2]));
          if (!h || /%/.test(h)) svg.setAttribute('height', String(vb[3]));
        }
        const u8 = new TextEncoder().encode(new XMLSerializer().serializeToString(svg));
        let bin = ''; for (let i = 0; i < u8.length; i += 32768) bin += String.fromCharCode.apply(null, u8.subarray(i, i + 32768));
        im.addEventListener('load', fit, { once: true });
        im.setAttribute('src', 'data:image/svg+xml;base64,' + btoa(bin));
      } catch (e) { }
    }
  }
  function richFrame(url, onReady) {
    const wrap = el('div', 'rich-wrap');
    const f = document.createElement('iframe');
    f.className = 'rich-frame'; f.loading = onReady ? 'eager' : 'lazy'; f.title = 'Réponse de ChatGPT';
    f.setAttribute('sandbox', 'allow-same-origin allow-popups allow-popups-to-escape-sandbox');
    f.src = url;
    wrap.appendChild(f);
    f.addEventListener('load', () => {
      let doc; try { doc = f.contentDocument; } catch (e) { return; }
      if (!doc || !doc.documentElement) return;
      const maps = [];
      const place = () => maps.forEach(m => m.place());
      const fit = () => { const h = Math.ceil(doc.documentElement.scrollHeight); if (h && Math.abs(h - f.offsetHeight) > 1) f.style.height = h + 'px'; place(); };
      try {
        const st = doc.createElement('style');
        st.textContent = ':root,[data-theme="dark"]{--color-surface-elevated:#282828!important;--app-color-background-elevated-primary:#282828!important;--color-border:rgba(255,255,255,.16)!important}.wc-anc{clip-path:none!important;-webkit-clip-path:none!important;border-radius:0!important;zoom:1!important}.wc-anc::before,.wc-anc::after{content:none!important;display:none!important}';
        (doc.head || doc.documentElement).appendChild(st);
      } catch (e) { }
      try { fixRichSvgs(doc, fit); } catch (e) { }
      fit();
      try { new ResizeObserver(fit).observe(doc.body || doc.documentElement); } catch (e) { }
      doc.querySelectorAll('img').forEach(i => { if (!i.complete) i.addEventListener('load', fit, { once: true }); });
      try { richClicks(doc, f); } catch (e) { }
      doc.querySelectorAll('[data-wc-map]').forEach(box => { try { const m = richMap(box, wrap); if (m) maps.push(m); } catch (e) { } });
      place();
      if (onReady) onReady();
    }, { once: true });
    return wrap;
  }
  /* GPT web live view (owner 2026-11-30, « améliorer le rendu du streaming … avec les icônes, les effets ») : le tour
     tel que ChatGPT le dessine pendant qu'il écrit (ligne d'état scintillante, cartes, icônes, pastilles de sources,
     images), dans un cadre inerte (sandbox sans script, CSP du moteur) habillé de la feuille de style de ChatGPT
     elle-même. Chaque mise à jour n'ajoute ou ne change que ce qui a changé : les effets d'entrée du site jouent une
     fois, comme sur chatgpt.com, et les mots nouveaux apparaissent en fondu. Le HTML passe par une liste blanche avant
     d'entrer dans le cadre. Tant que le cadre n'est pas prêt (feuille pas encore chargée), le Markdown reste. */
  const LIVE_DROP = new Set(['script', 'style', 'iframe', 'frame', 'frameset', 'object', 'embed', 'link', 'meta', 'base',
    'form', 'input', 'textarea', 'select', 'option', 'template', 'noscript', 'foreignobject', 'use', 'image', 'animate',
    'animatemotion', 'animatetransform', 'set', 'video', 'audio', 'source', 'track', 'canvas', 'portal', 'slot']);
  const SVGNS = 'http://www.w3.org/2000/svg';
  function liveClean(root) {
    for (const n of [...root.querySelectorAll('*')]) {
      if (!n.isConnected) continue;
      const tag = n.localName.toLowerCase();
      if (LIVE_DROP.has(tag)) { n.remove(); continue; }
      for (const a of [...n.attributes]) {
        const k = a.name.toLowerCase(), v = a.value;
        let ok = !k.startsWith('on') && !/^(srcset|formaction|action|ping|xlink:href|background|poster|lowsrc|dynsrc)$/.test(k)
          && !/(java|vb)script:/i.test(v);
        if (ok && k === 'href') ok = tag === 'a' && /^https?:\/\//i.test(v);
        if (ok && k === 'src') ok = tag === 'img' && (/^\/files\/[0-9a-f]+\/[\w.%-]+$/.test(v) || /^data:image\/(png|gif|jpe?g|webp|avif);base64,[\w+/=]+$/i.test(v));
        if (ok && k === 'style') ok = !/url\s*\(\s*(?!["']?#)|expression\s*\(|@import/i.test(v);
        if (!ok) n.removeAttribute(a.name);
      }
      if (tag === 'a' && n.hasAttribute('href')) { n.setAttribute('target', '_blank'); n.setAttribute('rel', 'noopener noreferrer'); }
      if (tag === 'img') n.removeAttribute('data-loaded');   // set by the frame itself once the picture is drawn
      if (tag === 'img' && !n.hasAttribute('src')) n.remove();
    }
    return root;
  }
  // ChatGPT keeps a picture transparent until its own script marks it loaded: the frame marks it once really drawn
  // (never the blank placeholder of a picture still on its way)
  function livePics(doc) {
    for (const i of doc.querySelectorAll('img:not([data-loaded])')) {
      const ok = () => { if (i.naturalWidth > 1 && i.isConnected) i.setAttribute('data-loaded', ''); };
      if (i.complete) ok();
      else if (i.dataset.wlWait !== i.getAttribute('src')) { i.dataset.wlWait = i.getAttribute('src') || ''; i.addEventListener('load', ok, { once: true }); }
    }
  }
  // a text node grows by staggered fading word spans (.wl-new, zero blur); merged once settled
  const isWl = (n) => n.nodeType === 1 && n.classList.contains('wl-new');
  const liveKids = (n) => [...n.childNodes].filter(c => !isWl(c));
  const LEAF_TXT = new Set(['p', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'td', 'th', 'figcaption']);
  function liveDrop(n) {
    if (n.nodeType === 3) for (let f = n.nextSibling; f && isWl(f);) { const x = f.nextSibling; f.remove(); f = x; }
    n.remove();
  }
  function liveWordSpans(doc, txt) {
    const frag = doc.createDocumentFragment();
    const toks = txt.match(/\S+\s*|\s+/g);
    if (!toks || toks.length <= 1 || !txt.trim()) {
      const s = doc.createElement('span'); s.className = 'wl-new'; s.dataset.t = String(performance.now()); s.textContent = txt;
      frag.appendChild(s); return frag;
    }
    const g = Math.max(1, Math.ceil(toks.length / 16));
    const parts = [];
    for (let i = 0; i < toks.length; i += g) parts.push(toks.slice(i, i + g).join(''));
    const step = Math.min(22, Math.round(150 / Math.max(1, parts.length)));
    const now = performance.now();
    parts.forEach((p, idx) => {
      const s = doc.createElement('span'); s.className = 'wl-new';
      const d = idx * step;
      if (d) s.style.setProperty('--wl-d', d + 'ms');
      s.dataset.t = String(now + d);
      s.textContent = p;
      frag.appendChild(s);
    });
    return frag;
  }
  function liveFade(doc, after, txt) {
    if (!txt) return;
    after.after(liveWordSpans(doc, txt));
  }
  function liveCascade(doc, el) {
    if (el.closest && el.closest('pre')) return false;
    const w = doc.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const nodes = []; let t;
    while ((t = w.nextNode())) {
      if (t.nodeValue && t.nodeValue.trim() && t.parentNode && t.parentNode.namespaceURI !== SVGNS && !t.parentNode.closest('pre')) nodes.push(t);
    }
    if (!nodes.length) return false;
    let total = 0; const items = [];
    for (const tn of nodes) { const toks = tn.nodeValue.match(/\S+\s*|\s+/g) || [tn.nodeValue]; items.push([tn, toks]); total += toks.length; }
    const g = Math.max(1, Math.ceil(total / 16));
    const step = Math.min(20, Math.round(145 / Math.max(1, Math.ceil(total / g))));
    const now = performance.now(); let cIdx = 0;
    for (const [tn, toks] of items) {
      const frag = doc.createDocumentFragment();
      frag.appendChild(doc.createTextNode(''));
      for (let i = 0; i < toks.length; i += g) {
        const s = doc.createElement('span'); s.className = 'wl-new';
        const d = cIdx++ * step;
        if (d) s.style.setProperty('--wl-d', d + 'ms');
        s.dataset.t = String(now + d);
        s.textContent = toks.slice(i, i + g).join('');
        frag.appendChild(s);
      }
      tn.replaceWith(frag);
    }
    return true;
  }
  function liveText(doc, l, v) {
    const fol = []; let old = l.nodeValue;
    for (let f = l.nextSibling; f && isWl(f); f = f.nextSibling) { fol.push(f); old += f.textContent; }
    if (old === v) return;
    if (v.startsWith(old) && l.parentNode && l.parentNode.namespaceURI !== SVGNS && !(l.parentNode.closest && l.parentNode.closest('pre'))) {
      const now = performance.now(); let i = 0;
      while (i < fol.length && now - (+fol[i].dataset.t || 0) > 520) { l.nodeValue += fol[i].textContent; fol[i].remove(); i++; }
      liveFade(doc, i < fol.length ? fol[fol.length - 1] : l, v.slice(old.length));
    } else { fol.forEach(f => f.remove()); l.nodeValue = v; }
  }
  function liveIn(doc, y, parent, silent) {
    if (y.nodeType === 3) {
      const t = doc.createTextNode('');
      if (silent || !y.nodeValue.trim() || (parent && (parent.namespaceURI === SVGNS || (parent.closest && parent.closest('pre'))))) {
        t.nodeValue = y.nodeValue; return [t];
      }
      return [t, liveWordSpans(doc, y.nodeValue)];
    }
    const z = doc.importNode(y, true);
    if (!silent && z.nodeType === 1) {
      const tag = z.localName.toLowerCase();
      if (LEAF_TXT.has(tag) && !z.querySelector('img,svg,table,[data-d-component="card"]')) {
        if (!liveCascade(doc, z)) z.setAttribute('data-wl-in', '');
      } else z.setAttribute('data-wl-in', '');
    }
    return [z];
  }
  function liveMorph(doc, l, n, isRoot = true) {
    if (!isRoot) {
      const keep = (k) => k.startsWith('data-wl') || (k === 'data-loaded' && l.localName === 'img');
      for (const a of [...l.attributes]) if (!n.hasAttribute(a.name) && !keep(a.name)) l.removeAttribute(a.name);
      for (const a of n.attributes) if (l.getAttribute(a.name) !== a.value) {
        if (a.name === 'src') l.removeAttribute('data-loaded');   // a new picture fades in again once drawn
        try { l.setAttribute(a.name, a.value); } catch (e) { }
      }
    }
    const L = liveKids(l), N = [...n.childNodes];
    for (let i = 0; i < N.length; i++) {
      const x = L[i], y = N[i];
      if (!x) { l.append(...liveIn(doc, y, l, false)); continue; }
      if (x.nodeType === 3 && y.nodeType === 3) { liveText(doc, x, y.nodeValue); continue; }
      // an element of the same kind is patched; a status line whose words change is redrawn (its entrance replays)
      if (x.nodeType === 1 && y.nodeType === 1 && x.localName === y.localName && x.namespaceURI === y.namespaceURI
          && !(x.getAttribute('role') === 'status' && x.textContent !== y.textContent)) { liveMorph(doc, x, y, false); continue; }
      // if ChatGPT restructured already-visible text (e.g. wrapped in <strong> or link), swap silently with zero blink
      const xt = (x.textContent || '').trim(), yt = (y.textContent || '').trim();
      const sameText = !!(xt && yt && (yt.startsWith(xt.slice(0, 24)) || xt.startsWith(yt.slice(0, 24))));
      x.before(...liveIn(doc, y, l, sameText)); liveDrop(x);
    }
    for (let i = N.length; i < L.length; i++) liveDrop(L[i]);
  }
  // something the eye sees in the frame: text outside screen-reader-only, hidden or aria-hidden parts, or a picture
  function liveSeen(body) {
    if (body.querySelector('img')) return true;
    const c = body.cloneNode(true);
    c.querySelectorAll('.sr-only,[hidden],[aria-hidden="true"],[inert]').forEach(x => x.remove());
    return !!c.textContent.trim();
  }
  function liveView(host) {
    const v = { wrap: el('div', 'live-wrap'), f: document.createElement('iframe'), doc: null, css: '', cssOk: false, ev: null, shown: false };
    v.f.className = 'rich-frame live-frame'; v.f.title = 'Réponse de ChatGPT (en cours)';
    v.f.setAttribute('sandbox', 'allow-same-origin allow-popups allow-popups-to-escape-sandbox');
    v.f.src = '/gpt/live.html';
    v.wrap.appendChild(v.f);
    const fit = () => {
      if (!v.doc || !v.shown) return;
      const h = Math.ceil(v.doc.documentElement.scrollHeight);
      if (!h) return;
      const cur = v.f.offsetHeight;
      if (h > cur + 1 || h < cur - 48) withScroll(() => { v.f.style.height = h + 'px'; }, true);
    };
    v.f.addEventListener('load', () => {
      try { v.doc = v.f.contentDocument; } catch (e) { v.doc = null; }
      if (!v.doc || !v.doc.body) return;
      // the Portal's orb is the waiting sign (Monsieur 14/12, « il doit remplacer le point »): ChatGPT's dot never shows
      try { const st = v.doc.createElement('style'); st.textContent = '.pulsing-dot{display:none!important}'; v.doc.head.appendChild(st); } catch (e) { }
      try { new ResizeObserver(fit).observe(v.doc.body); } catch (e) { }
      if (v.ev) v.update(v.ev);
    }, { once: true });
    v.update = (ev) => {
      v.ev = ev;
      if (!v.doc || !v.doc.body) return;
      if (ev.css && ev.css !== v.css && /^\/gpt\/css\/[0-9a-f]{32}\.css$/.test(ev.css)) {
        v.css = ev.css; v.cssOk = false;
        const ln = v.doc.createElement('link'); ln.rel = 'stylesheet'; ln.href = ev.css;
        ln.onload = () => { v.cssOk = true; if (v.ev) v.update(v.ev); };
        v.doc.head.insertBefore(ln, v.doc.head.querySelector('style'));
      }
      if (!v.cssOk) return;
      const H = v.doc.documentElement, ha = ev.html_attrs || {}, ba = ev.body_attrs || {};
      H.className = String(ha.class || '') + ' dark'; H.setAttribute('data-theme', 'dark');
      if (ha.lang) H.lang = ha.lang;
      if (ha.dir) H.dir = ha.dir;
      if (ba.class) v.doc.body.className = ba.class;
      const nd = new DOMParser().parseFromString('<!doctype html><body>' + ev.html + '</body>', 'text/html');
      liveMorph(v.doc, v.doc.body, liveClean(nd.body));
      livePics(v.doc);
      // shown once it holds something to read or see; until then the bubble keeps its shimmering status line
      if (!v.shown && liveSeen(v.doc.body)) { v.shown = true; host.classList.add('live-ready'); host.parentNode.classList.remove('live-wait'); }
      fit();
    };
    return v;
  }

  const json = (s) => { try { return JSON.parse(s); } catch (e) { return null; } };
  const safeHref = (h) => (typeof h === 'string' && /^https?:\/\/[^\s"'<>]+$/i.test(h)) ? h : '';

  /* clicks in the frozen page: what lies under the pointer, whatever covers it (ChatGPT lays an empty overlay on its
     place cards): a citation pill lists its sources, an image opens in the viewer */
  function richClicks(doc, frame) {
    const isPic = (i) => i.tagName === 'IMG' && !i.closest('[data-wc-map],[data-wc-src]') &&
      /^(\/files\/|data:image\/)/.test(i.getAttribute('src') || '') && Math.min(i.offsetWidth, i.offsetHeight) >= 48;
    const under = (e) => {
      const stack = doc.elementsFromPoint(e.clientX, e.clientY);
      const pill = stack.map(n => n.closest && n.closest('[data-wc-src]')).find(Boolean);
      if (pill) return { pill };
      // an underlined element (dotted): ChatGPT's side panel for it (owner 2026-11-30)
      const ent = stack.map(n => n.closest && n.closest('[data-d-component="pressable"]'))
        .find(p => p && p.querySelector('[data-d-text-decoration="underline-dotted"]'));
      if (ent && ent.textContent.trim()) return { ent };
      const a = stack.find(n => n.closest && n.closest('a[href]'));
      const pic = stack.find(isPic);
      // a link above the image keeps its link (a card's title), an image alone or under an overlay opens the viewer
      if (pic && (!a || a === pic || a.contains(pic) || !a.closest('a[href]').textContent.trim())) return { pic };
      return {};
    };
    doc.addEventListener('click', (e) => {
      const u = under(e);
      if (u.ent) {
        e.preventDefault(); e.stopPropagation();
        entityOpen({ name: u.ent.textContent.replace(/\s+/g, ' ').trim() }, false);
      } else if (u.pill) {
        const list = json(u.pill.getAttribute('data-wc-src'));
        if (!Array.isArray(list) || !list.length) return;
        e.preventDefault(); e.stopPropagation(); sources(list, u.pill, frame);
      } else if (u.pic) {
        e.preventDefault(); e.stopPropagation();
        const list = [...doc.querySelectorAll('img')].filter(isPic);
        const srcs = [...new Set(list.map(x => x.getAttribute('src')))];
        viewer(srcs.map(s => ({ src: s, alt: (list.find(x => x.getAttribute('src') === s) || {}).alt || '' })), srcs.indexOf(u.pic.getAttribute('src')));
      }
    }, true);
    // the reply being read: its underlined elements are prepared in reading order, so a click opens at once
    if (frame && 'IntersectionObserver' in window) {
      const io = new IntersectionObserver((es) => {
        if (!es.some(x => x.isIntersecting)) return;
        io.disconnect();
        const names = [...new Set([...doc.querySelectorAll('[data-d-component="pressable"]')]
          .filter(p => p.querySelector('[data-d-text-decoration="underline-dotted"]'))
          .map(p => p.textContent.replace(/\s+/g, ' ').trim()).filter(Boolean))].slice(0, 12);
        names.forEach(n => entityPrefetch({ name: n }));
      }, { threshold: 0.15 });
      io.observe(frame);
    }
    let raf = 0, last = null, hov = null, hovT = 0;
    doc.addEventListener('mousemove', (e) => {
      last = e; if (raf) return;
      raf = requestAnimationFrame(() => {
        raf = 0; const u = under(last); doc.documentElement.style.cursor = (u.pill || u.ent) ? 'pointer' : u.pic ? 'zoom-in' : '';
        if ((u.ent || null) !== hov) {             // resting on an underlined element: its panel is prepared
          hov = u.ent || null; clearTimeout(hovT);
          if (hov) { const n = hov.textContent.replace(/\s+/g, ' ').trim(); hovT = setTimeout(() => entityPrefetch({ name: n }), 350); }
        }
      });
    }, { passive: true });
  }
  let VW = null;
  function viewer(items, at) {
    if (!VW) {
      VW = el('div', 'viewer'); VW.hidden = true;
      VW.innerHTML = '<button class="vw-close" aria-label="Fermer">×</button><button class="vw-prev" aria-label="Précédente">‹</button>' +
        '<figure><img alt=""><figcaption></figcaption></figure><button class="vw-next" aria-label="Suivante">›</button><div class="vw-count"></div>';
      document.body.appendChild(VW);
      const close = () => { VW.hidden = true; VW.querySelector('img').removeAttribute('src'); };
      const go = (d) => { if (VW.items.length > 1) { VW.at = (VW.at + d + VW.items.length) % VW.items.length; show(); } };
      const show = () => {
        const it = VW.items[VW.at]; VW.querySelector('img').src = it.src; VW.querySelector('img').alt = it.alt;
        VW.querySelector('figcaption').textContent = it.alt;
        VW.querySelector('.vw-count').textContent = VW.items.length > 1 ? (VW.at + 1) + ' / ' + VW.items.length : '';
        VW.classList.toggle('single', VW.items.length < 2);
      };
      VW.show = show;
      VW.addEventListener('click', (e) => { if (e.target === VW || e.target.tagName === 'FIGURE') close(); });
      VW.querySelector('.vw-close').onclick = close;
      VW.querySelector('.vw-prev').onclick = () => go(-1);
      VW.querySelector('.vw-next').onclick = () => go(1);
      document.addEventListener('keydown', (e) => {
        if (VW.hidden) return;
        if (e.key === 'Escape') close(); else if (e.key === 'ArrowLeft') go(-1); else if (e.key === 'ArrowRight') go(1); else return;
        e.preventDefault();
      });
      let x0 = null;
      VW.addEventListener('pointerdown', (e) => { x0 = e.clientX; });
      VW.addEventListener('pointerup', (e) => { if (x0 != null && Math.abs(e.clientX - x0) > 50) go(e.clientX < x0 ? 1 : -1); x0 = null; });
    }
    VW.items = items; VW.at = Math.max(0, at); VW.show(); VW.hidden = false;
    VW.querySelector('.vw-close').focus({ preventScroll: true });   // keys go to the Portal, not the frame clicked
  }

  /* citation pills → their sources */
  let SRC = null;
  // an element's box, or its visible content's when it has none of its own (ChatGPT's pills are display: contents)
  function boxOf(n) {
    const r = n.getBoundingClientRect(); if (r.width && r.height) return r;
    const rs = [...n.querySelectorAll('*')].map(c => c.getBoundingClientRect()).filter(x => x.width && x.height);
    if (!rs.length) return r;
    const left = Math.min(...rs.map(x => x.left)), top = Math.min(...rs.map(x => x.top));
    const right = Math.max(...rs.map(x => x.right)), bottom = Math.max(...rs.map(x => x.bottom));
    return { left, top, right, bottom, width: right - left, height: bottom - top };
  }
  function sources(list, pill, frame) {
    if (!SRC) {
      SRC = el('div', 'src-pop'); SRC.hidden = true; SRC.tabIndex = -1; document.body.appendChild(SRC);
      const close = () => { SRC.hidden = true; SRC.owner = null; };
      SRC.close = close;
      document.addEventListener('pointerdown', (e) => { if (!SRC.hidden && !SRC.contains(e.target)) close(); }, true);
      document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !SRC.hidden) close(); });
      window.addEventListener('resize', close);
      msgs.addEventListener('scroll', () => { if (!SRC.hidden && !SRC.matches('.sheet')) close(); }, { passive: true });
    }
    if (!SRC.hidden && SRC.owner === pill) { SRC.close(); return; }
    SRC.replaceChildren();
    const head = el('div', 'src-head', list.length > 1 ? list.length + ' sources' : 'Source');
    SRC.appendChild(head);
    for (const s of list.slice(0, 12)) {
      const t = Array.isArray(s.t) ? s.t.map(x => String(x || '')) : [];
      const href = safeHref(s.h);
      const it = el(href ? 'a' : 'div', 'src-item');
      if (href) { it.href = href; it.target = '_blank'; it.rel = 'noopener noreferrer'; }
      const site = el('div', 'src-site');
      if (s.d && /^[a-z0-9.-]+$/i.test(s.d)) {
        const fav = el('img'); fav.alt = ''; fav.loading = 'lazy'; fav.referrerPolicy = 'no-referrer';
        fav.src = 'https://www.google.com/s2/favicons?domain=' + encodeURIComponent(s.d) + '&sz=32';
        site.appendChild(fav);
      }
      site.appendChild(el('span', '', s.d || ''));
      it.appendChild(site);
      if (t[0]) it.appendChild(el('div', 'src-title', t[0]));
      if (t[1]) it.appendChild(el('div', 'src-sub', t[1]));
      if (t[2]) it.appendChild(el('div', 'src-snip', t[2]));
      SRC.appendChild(it);
    }
    SRC.owner = pill; SRC.hidden = false; SRC.focus({ preventScroll: true });
    const phone = window.innerWidth < 640;
    SRC.classList.toggle('sheet', phone);
    if (phone) { SRC.style.left = SRC.style.top = ''; return; }
    const fr = frame ? frame.getBoundingClientRect() : { top: 0, left: 0 }, r = boxOf(pill);
    const w = SRC.offsetWidth, h = SRC.offsetHeight;
    let top = fr.top + r.bottom + 6; if (top + h > window.innerHeight - 8) top = Math.max(8, fr.top + r.top - h - 6);
    SRC.style.top = top + 'px';
    SRC.style.left = Math.min(Math.max(8, fr.left + r.left), window.innerWidth - w - 8) + 'px';
  }

  /* GPT web entity panel (owner 2026-11-30, « sur ChatGPT quand on clique sur un élément souligné un onglet apparaît
     à droite avec des détails, images, vidéo… », then « une solution plus rapide et élégante ») : the engine asks
     ChatGPT for that panel's data in one request (op gpt.entity) and the Portal draws it here, in its own style —
     text, citation pills, galleries of related elements (each opens its own panel, ‹ goes back), videos, sources.
     Images are the conversation's files, never hot-links; a panel already read opens at once. */
  const ENT = { box: null, stack: [], seq: 0 };
  function entityBox() {
    if (ENT.box) return ENT.box;
    const box = $('gpt-entity');
    box.innerHTML = '<div class="ent-head"><button class="ent-back icon-btn" type="button" aria-label="Retour" hidden>' +
      '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="m14.5 6-6 6 6 6"/></svg></button>' +
      '<div class="ent-title"></div><button class="ent-close icon-btn" type="button" aria-label="Fermer">' +
      '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/></svg></button></div>' +
      '<div class="ent-body"></div>';
    box.querySelector('.ent-close').onclick = entityClose;
    box.querySelector('.ent-back').onclick = () => { if (ENT.stack.length > 1) { ENT.stack.pop(); entityOpen(ENT.stack.pop(), true); } };
    const bd = box.querySelector('.ent-body');
    bd.addEventListener('scroll', () => {
      if (SRC && !SRC.hidden && !SRC.matches('.sheet')) SRC.close();
      const h1 = bd.querySelector('.ent-h1');
      box.classList.toggle('scrolled', h1 ? h1.offsetTop + h1.offsetHeight - 52 < bd.scrollTop : bd.scrollTop > 8);
    }, { passive: true });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !box.hidden && (!VW || VW.hidden) && (!SRC || SRC.hidden)) entityClose();
    });
    ENT.box = box;
    return box;
  }
  // prepared ahead (a fresh ChatGPT panel takes 15–25 s, a known one about 1 s): the related elements of the panel
  // shown, and an underlined element the pointer rests on; two at a time, each once per conversation
  const PRE = { done: new Set(), queue: [], busy: 0 };
  function entityPrefetch(req) {
    const k = S.sid + '|' + req.name.toLowerCase() + '|' + (req.category || '') + '|' + (req.message_id || '');
    if (PRE.done.has(k)) return;
    PRE.done.add(k); PRE.queue.push({ req, sid: S.sid }); prefetchNext();
  }
  function prefetchNext() {
    while (PRE.busy < 3 && PRE.queue.length) {
      const { req, sid } = PRE.queue.shift();
      if (sid !== S.sid) continue;
      PRE.busy++;
      api({ op: 'gpt.entity', session_id: sid, name: req.name, ...(req.category ? { category: req.category } : {}),
            ...(req.message_id ? { message_id: req.message_id } : {}), ...(req.extra ? { extra: req.extra } : {}) })
        .catch(() => { }).finally(() => { PRE.busy--; prefetchNext(); });
    }
  }
  const relatedReq = (it, mid) => ({ name: it.query || it.name, category: it.category, message_id: mid,
    ...(it.disambiguation ? { extra: { disambiguation: it.disambiguation } } : {}) });
  function entityClose() {
    if (!ENT.box) return;
    ENT.box.hidden = true; ENT.stack = []; ENT.seq++;
    document.body.classList.remove('ent-open');
  }
  async function entityOpen(req, nested) {
    const box = entityBox(), sid = S.sid, seq = ++ENT.seq;
    if (!nested) ENT.stack = [];
    ENT.stack.push(req);
    box.hidden = false; document.body.classList.add('ent-open');
    box.classList.remove('scrolled'); box.classList.add('has-hero');   // most panels open on pictures
    box.querySelector('.ent-title').textContent = req.name;
    box.querySelector('.ent-back').hidden = ENT.stack.length < 2;
    const body = box.querySelector('.ent-body');
    body.scrollTop = 0;
    body.replaceChildren(entitySkeleton());
    let r;
    try {
      r = await api({ op: 'gpt.entity', session_id: sid, name: req.name, ...(req.category ? { category: req.category } : {}),
                      ...(req.message_id ? { message_id: req.message_id } : {}), ...(req.extra ? { extra: req.extra } : {}) });
    } catch (e) { r = { ok: false, error: e.message }; }
    if (seq !== ENT.seq || sid !== S.sid) return;
    if (!r || !r.ok || !r.panel) {
      const msg = el('div', 'ent-error');
      msg.appendChild(el('div', '', r && r.error === 'entity_not_found' ? 'ChatGPT ne propose pas de fiche pour cet élément.' : 'La fiche n\'a pas pu être chargée.'));
      const again = el('button', 'btn', 'Réessayer'); again.type = 'button';
      again.onclick = () => { ENT.stack.pop(); entityOpen(req, true); };
      msg.appendChild(again);
      body.replaceChildren(msg);
      return;
    }
    req.message_id = req.message_id || r.message_id; req.category = req.category || r.category;
    box.querySelector('.ent-title').textContent = r.panel.title || r.name || req.name;
    box.classList.toggle('has-hero', !!(r.panel.hero && (r.panel.hero.items || []).some(it => safeFile(it.thumb))));
    body.replaceChildren(entityRender(r.panel, r.message_id, r.panel.title || r.name || req.name));
    for (const g of r.panel.galleries || []) for (const it of (g.items || []).slice(0, 8))
      if (it.name && it.category) entityPrefetch(relatedReq(it, r.message_id));
  }
  function entitySkeleton() {
    const s = el('div', 'ent-skel');
    s.innerHTML = '<span class="sk sk-hero"></span><span class="sk sk-h1"></span><div class="sk-row">' + '<span class="sk sk-card"></span>'.repeat(3) + '</div>' +
      ['92%', '100%', '85%', '60%', '', '40%', '100%', '96%', '70%'].map(w => w ? '<span class="sk sk-line" style="width:' + w + '"></span>' : '<span class="sk-gap"></span>').join('');
    return s;
  }
  const safeFile = (u) => (typeof u === 'string' && /^\/files\/[0-9a-f]+\/[\w.%-]+$/.test(u)) ? u : '';
  // the panel's opening carousel (ChatGPT's pictures, else the element's own): swipe, arrows, dots, viewer
  function entityHero(h) {
    const items = (h && Array.isArray(h.items) ? h.items : []).filter(it => safeFile(it.thumb));
    if (!items.length) return null;
    const sec = el('div', 'ent-hero'), row = el('div', 'ent-hero-row');
    items.forEach((it, i) => {
      const b = el('button', 'ent-hero-slide'); b.type = 'button'; b.title = it.title || '';
      const im = el('img'); im.src = safeFile(it.thumb); im.alt = it.title || ''; if (i) im.loading = 'lazy';
      b.appendChild(im);
      b.onclick = () => viewer(items.map(x => ({ src: safeFile(x.img || x.thumb), alt: x.title || '' })), i);
      row.appendChild(b);
    });
    sec.appendChild(row);
    if (items.length > 1) {
      const dots = el('div', 'ent-hero-dots');
      items.forEach((_, i) => { const d = el('button', i ? '' : 'on'); d.type = 'button'; d.setAttribute('aria-label', 'Image ' + (i + 1));
        d.onclick = () => row.scrollTo({ left: i * row.clientWidth, behavior: 'smooth' }); dots.appendChild(d); });
      const nav = (cls, dir, path) => { const b = el('button', 'ent-hero-nav ' + cls); b.type = 'button';
        b.setAttribute('aria-label', dir < 0 ? 'Précédente' : 'Suivante');
        b.innerHTML = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="' + path + '"/></svg>';
        b.onclick = () => { const n = Math.round(row.scrollLeft / row.clientWidth) + dir;
          row.scrollTo({ left: ((n + items.length) % items.length) * row.clientWidth, behavior: 'smooth' }); };
        return b; };
      sec.append(nav('prev', -1, 'm14.5 6-6 6 6 6'), nav('next', 1, 'm9.5 6 6 6-6 6'), dots);
      row.addEventListener('scroll', () => { const n = Math.round(row.scrollLeft / Math.max(1, row.clientWidth));
        [...dots.children].forEach((d, i) => d.classList.toggle('on', i === n)); }, { passive: true });
    }
    return sec;
  }
  const ytId = (v) => { const m = /^[\w-]{11}$/.exec(String((v && v.id) || '')); return m ? m[0] : ''; };
  // a place's facts (owner 2026-12-01, restaurants): note, open now (the viewer's clock, never the cache's), the
  // actions ChatGPT offers (route, call, site), the full address in clear copyable text, the week's hours
  function entityPlace(pl) {
    if (!pl || typeof pl !== 'object') return null;
    const box = el('div', 'ent-place');
    const meta = el('div', 'ent-place-meta');
    if (typeof pl.rating === 'number') {
      meta.appendChild(el('span', 'ent-star', '★'));
      meta.appendChild(el('span', '', ' ' + pl.rating.toLocaleString('fr-FR') + (pl.reviews ? ' (' + pl.reviews.toLocaleString('fr-FR') + ')' : '')));
    }
    [...(Array.isArray(pl.categories) ? pl.categories.slice(0, 1) : []), pl.price].filter(Boolean).forEach(x => meta.appendChild(el('span', 'dot', ' · ' + x)));
    const hours = Array.isArray(pl.hours) ? pl.hours : [];
    const now = new Date(), wd = now.getDay(), hm = now.getHours() * 100 + now.getMinutes();
    const today = hours.find(h => h.wd === wd);
    let status = pl.status || '', open = null;
    if (hours.length) {
      const sp = (today && Array.isArray(today.spans)) ? today.spans : [];
      const cur = sp.find(([a, b]) => { const s = +a, e = +b; return e > s ? (hm >= s && hm < e) : (hm >= s || hm < e); });
      open = !!cur;
      if (cur) status = 'Ouvert · ferme à ' + fmtHm(cur[1]);
      else {
        const later = sp.map(x => x[0]).filter(a => +a > hm).sort()[0];
        if (later) status = 'Fermé · ouvre à ' + fmtHm(later);
        else for (let i = 1; i <= 7; i++) {
          const d = hours.find(h => h.wd === (wd + i) % 7);
          if (d && d.spans && d.spans.length) { status = 'Fermé · ouvre ' + (i === 1 ? 'demain' : d.day) + ' à ' + fmtHm(d.spans.map(x => x[0]).sort()[0]); break; }
        }
      }
    }
    if (/définitivement|temporairement/.test(pl.status || '')) { status = pl.status; open = false; }
    if (meta.childNodes.length) box.appendChild(meta);
    if (status) box.appendChild(el('div', 'ent-place-status' + (open === true ? ' open' : open === false ? ' closed' : ''), status.charAt(0).toUpperCase() + status.slice(1)));
    const acts = el('div', 'ent-place-acts');
    const link = (href, label) => {
      if (!/^(https:\/\/|tel:)/.test(href || '')) return;
      const a = el('a', 'ent-place-act', label); a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer'; acts.appendChild(a);
    };
    link(pl.map_url, 'Itinéraire');
    if (pl.phone) link('tel:' + String(pl.phone).replace(/[^+\d]/g, ''), 'Appeler');
    link(pl.website, 'Site web');
    if (acts.childNodes.length) box.appendChild(acts);
    const rows = el('div', 'ent-place-rows');
    const row = (k, v) => { if (!v) return; const r = el('div', 'ent-place-row'); r.appendChild(el('span', 'k', k)); r.appendChild(el('span', 'v', v)); rows.appendChild(r); };
    row('Adresse', pl.address);
    row('Téléphone', pl.phone);
    if (hours.length) {
      const det = el('details', 'ent-place-hours');
      det.appendChild(el('summary', '', 'Horaires' + (today ? ' · aujourd\u2019hui ' + today.text : '')));
      hours.forEach(h => { const r = el('div', 'ent-place-row' + (h.wd === wd ? ' today' : '')); r.appendChild(el('span', 'k', h.day.charAt(0).toUpperCase() + h.day.slice(1))); r.appendChild(el('span', 'v', h.text)); det.appendChild(r); });
      rows.appendChild(det);
    }
    if (rows.childNodes.length) box.appendChild(rows);
    return box.childNodes.length ? box : null;
  }
  function fmtHm(x) { x = String(x || ''); if (!/^\d{4}$/.test(x)) return x; const h = +x.slice(0, 2), m = x.slice(2); return h + ' h' + (m !== '00' ? ' ' + m : ''); }

  function entityRender(p, mid, title) {
    const wrap = el('div', 'ent-doc');
    const hero = entityHero(p.hero);
    const cites = Array.isArray(p.cites) ? p.cites : [], gals = Array.isArray(p.galleries) ? p.galleries : [];
    const vids = Array.isArray(p.videos) ? p.videos : [];
    let html = renderMarkdown(String(p.md || ''));
    // blocks alone in their paragraph, then pills inline
    html = html.replace(/<p>\s*⟦([gv])(\d+)⟧\s*<\/p>/g, (m, k, n) => '<div data-ent-' + k + '="' + n + '"></div>');
    html = html.replace(/⟦([gv])(\d+)⟧/g, (m, k, n) => '<div data-ent-' + k + '="' + n + '"></div>');
    html = html.replace(/\s*⟦c(\d+)⟧/g, (m, n) => '<span data-ent-c="' + n + '"></span>');
    wrap.innerHTML = html;
    const place = entityPlace(p.place);
    if (place) wrap.prepend(place);
    if (title) wrap.prepend(el('h2', 'ent-h1', title));
    if (hero) wrap.prepend(hero);
    wrap.querySelectorAll('[data-ent-c]').forEach(ph => {
      const list = cites[+ph.dataset.entC];
      if (!Array.isArray(list) || !list.length) { ph.remove(); return; }
      const b = el('button', 'ent-pill'); b.type = 'button';
      const d = String(list[0].d || '');
      if (/^[a-z0-9.-]+$/i.test(d)) {
        const fav = el('img'); fav.alt = ''; fav.loading = 'lazy'; fav.referrerPolicy = 'no-referrer';
        fav.src = 'https://www.google.com/s2/favicons?domain=' + encodeURIComponent(d) + '&sz=32';
        b.appendChild(fav);
      }
      b.appendChild(el('span', '', String(list[0].a || d.replace(/\.(com|fr|org|net|jp|co\.uk)$/, '') || 'Source')));
      const more = new Set(list.map(x => x.d)).size - 1;
      if (more > 0) b.appendChild(el('span', 'more', '+' + more));
      b.onclick = (e) => { e.stopPropagation(); sources(list, b, null); };
      ph.replaceWith(' ', b);
    });
    wrap.querySelectorAll('[data-ent-g]').forEach(ph => {
      const g = gals[+ph.dataset.entG];
      if (!g || !Array.isArray(g.items) || !g.items.length) { ph.remove(); return; }
      const sec = el('div', 'ent-gal' + (g.items.length === 1 ? ' one' : ''));
      if (g.title) sec.appendChild(el('div', 'ent-gal-title', g.title));
      const row = el('div', 'ent-gal-row');
      const pics = g.items.filter(it => safeFile(it.img || it.thumb));
      g.items.forEach(it => {
        const card = el('button', 'ent-card'); card.type = 'button';
        const th = safeFile(it.thumb || it.img);
        const fig = el('span', 'ent-card-img');
        if (th) { const im = el('img'); im.src = th; im.alt = it.name || ''; im.loading = 'lazy'; fig.appendChild(im); }
        card.appendChild(fig);
        if (it.name) card.appendChild(el('span', 'ent-card-name', it.name));
        if (it.subtitle) card.appendChild(el('span', 'ent-card-sub', it.subtitle));
        card.title = it.name ? (it.category ? 'Ouvrir la fiche ' + it.name : it.name) : (it.title || '');
        card.onclick = () => {
          if (it.name && it.category) entityOpen(relatedReq(it, mid), true);
          else if (th) viewer(pics.map(x => ({ src: safeFile(x.img || x.thumb), alt: x.name || x.title || '' })), pics.indexOf(it));
        };
        row.appendChild(card);
      });
      sec.appendChild(row);
      ph.replaceWith(sec);
    });
    wrap.querySelectorAll('[data-ent-v]').forEach(ph => {
      const v = vids[+ph.dataset.entV];
      const href = v && safeHref(v.url);
      if (!href) { ph.remove(); return; }
      // played in place, like ChatGPT's panel (YouTube's privacy-enhanced player, loaded only on that click)
      const id = ytId(v);
      const a = el('div', 'ent-video');
      const fig = el('button', 'ent-video-img'); fig.type = 'button'; fig.setAttribute('aria-label', 'Lire la vidéo');
      const th = safeFile(v.thumb);
      if (th) { const im = el('img'); im.src = th; im.alt = ''; im.loading = 'lazy'; fig.appendChild(im); }
      fig.insertAdjacentHTML('beforeend', '<span class="play"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l11-6.5z"/></svg></span>');
      if (v.duration) fig.appendChild(el('span', 'ent-video-dur', String(v.duration)));
      fig.onclick = () => {
        if (!id) { window.open(href, '_blank', 'noopener'); return; }
        const f = document.createElement('iframe');
        f.src = 'https://www.youtube-nocookie.com/embed/' + id + '?autoplay=1&rel=0&playsinline=1&modestbranding=1';
        f.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen'; f.allowFullscreen = true;
        f.referrerPolicy = 'strict-origin-when-cross-origin'; f.title = v.title || 'Vidéo';
        const box = el('div', 'ent-video-img playing'); box.appendChild(f); fig.replaceWith(box);
      };
      a.appendChild(fig);
      const cap = el('a', 'ent-video-cap'); cap.href = href; cap.target = '_blank'; cap.rel = 'noopener noreferrer';
      cap.appendChild(el('span', 'ent-video-title', v.title || 'Vidéo'));
      cap.appendChild(el('span', 'ent-video-site', ['YouTube', v.channel].filter(Boolean).join(' · ')));
      a.appendChild(cap);
      ph.replaceWith(a);
    });
    // no closing list of every source (owner 30/11 « la liste de toutes les sources à la fin doit dégager »): the pills carry them
    wrap.querySelectorAll('a[href^="http"]').forEach(a => { a.target = '_blank'; a.rel = 'noopener noreferrer'; });
    return wrap;
  }

  /* maps → a real map with the places (Leaflet, dark tiles) */
  let LEAFLET = null;
  function leaflet() {
    if (window.L) return Promise.resolve(window.L);
    if (!LEAFLET) LEAFLET = new Promise((res, rej) => {
      const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = '/ui/leaflet.css?v=1.9.4'; document.head.appendChild(css);
      const js = document.createElement('script'); js.src = '/ui/leaflet.js?v=1.9.4';
      js.onload = () => res(window.L); js.onerror = () => { LEAFLET = null; rej(new Error('leaflet')); };
      document.head.appendChild(js);
    });
    return LEAFLET;
  }
  const gmKey = () => ((S.config.maps || {}).google || '');
  let GMAPS = null; const GM_FALLBACK = [];
  function gmaps() {
    if (GMAPS) return GMAPS;
    GMAPS = new Promise((res, rej) => {
      // Google calls this when it refuses the key (quota, referrer): every Google map falls back to OpenStreetMap
      window.gm_authFailure = () => { S.config.maps = {}; GMAPS = Promise.reject(new Error('gm auth')); GMAPS.catch(() => {}); GM_FALLBACK.splice(0).forEach(f => f()); };
      window.__walterGmaps = async () => {
        try {
          const [mp, core] = await Promise.all([google.maps.importLibrary('maps'), google.maps.importLibrary('core')]);
          res({ ...mp, ...core, event: google.maps.event });
        } catch (e) { rej(e); }
      };
      const js = document.createElement('script');
      js.src = 'https://maps.googleapis.com/maps/api/js?key=' + encodeURIComponent(gmKey()) + '&v=weekly&language=fr&region=FR&loading=async&callback=__walterGmaps';
      js.async = true; js.onerror = () => { GMAPS = null; rej(new Error('gmaps')); };
      document.head.appendChild(js);
    });
    return GMAPS;
  }
  // light Google map (owner 2026-11-30); the reply's places stand out: no shops, no POI or transit icons (landmark names stay)
  const GM_STYLE = [
    { featureType: 'poi.business', stylers: [{ visibility: 'off' }] },
    { featureType: 'poi', elementType: 'labels.icon', stylers: [{ visibility: 'off' }] },
    { featureType: 'transit', elementType: 'labels.icon', stylers: [{ visibility: 'off' }] },
  ];
  let GM_PIN = null;
  function gmPin(g) {
    if (GM_PIN) return GM_PIN;
    GM_PIN = class extends g.OverlayView {
      constructor(pos, html, onClick) {
        super(); this.pos = pos; this.div = el('div', 'map-pin gm'); this.div.innerHTML = html; this.div.title = 'Ouvrir dans Google Maps';
        this.div.addEventListener('click', (e) => { e.stopPropagation(); onClick(); });
        g.OverlayView.preventMapHitsAndGesturesFrom(this.div);
      }
      onAdd() { this.getPanes().overlayMouseTarget.appendChild(this.div); }
      draw() {
        const p = this.getProjection().fromLatLngToDivPixel(this.pos);
        if (p) { this.div.style.left = (p.x - 9) + 'px'; this.div.style.top = (p.y - 9) + 'px'; }
      }
      onRemove() { this.div.remove(); }
    };
    return GM_PIN;
  }
  function richMap(box, wrap) {
    const pts = (json(box.getAttribute('data-wc-map')) || []).filter(p => p && isFinite(p.lat) && isFinite(p.lng)).slice(0, 60);
    if (!pts.length) return null;
    // a reply frozen while ChatGPT's map picture failed has a collapsed box: give the live map its room back
    const br = box.getBoundingClientRect();
    if (br.height < 120) box.style.height = Math.round(Math.min(420, Math.max(300, br.width * 0.5))) + 'px';
    const host = el('div', 'rich-map');
    const full = el('button', 'map-full'); full.type = 'button'; full.title = 'Agrandir'; full.setAttribute('aria-label', 'Agrandir la carte');
    full.innerHTML = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>';
    const area = el('div', 'map-area');
    host.append(area, full);
    wrap.appendChild(host);
    let map = null;
    const m = {
      place() {
        if (host.classList.contains('full')) return;
        const r = box.getBoundingClientRect();
        if (r.width < 40 || r.height < 40) { host.hidden = true; return; }
        host.hidden = false;
        // ChatGPT's square map picture underneath would show in the rounded corners
        box.style.visibility = host.classList.contains('ready') ? 'hidden' : '';
        Object.assign(host.style, { left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px' });
        const cs = box.ownerDocument.defaultView.getComputedStyle(box);
        host.style.borderRadius = parseFloat(cs.borderRadius) >= 12 ? cs.borderRadius : '16px';
        if (map) map.invalidateSize();
      },
    };
    const label = (p) => {
      const lines = (Array.isArray(p.label) ? p.label : []).map(x => String(x || '').trim()).filter(Boolean);
      const rating = lines.find(x => /^\d+([.,]\d)?$/.test(x)) || '';
      const name = lines.filter(x => x !== rating).sort((a, b) => b.length - a.length)[0] || '';
      return { name, rating };
    };
    // one click on a place opens it in Google Maps (Monsieur 2026-11-30: no bubble in between): its name searched where it is
    const placeUrl = (p, name) => name
      ? 'https://www.google.com/maps/search/' + encodeURIComponent(name) + '/@' + p.lat + ',' + p.lng + ',17z'
      : 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(p.lat + ',' + p.lng);
    const openPlace = (p, name) => window.open(placeUrl(p, name), '_blank', 'noopener,noreferrer');
    full.onclick = () => {
      const on = !host.classList.contains('full');
      host.classList.toggle('full', on);
      if (on) { host.style.left = host.style.top = host.style.width = host.style.height = ''; host.style.borderRadius = ''; }
      full.title = on ? 'Réduire' : 'Agrandir';
      if (!on) m.place();
      if (map) setTimeout(() => { map.invalidateSize(); if (map.full) map.full(on); }, 50);
    };
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && host.classList.contains('full')) full.onclick(); });
    const osm = () => leaflet().then((L) => {
      map = L.map(area, { zoomControl: false, attributionControl: false, scrollWheelZoom: false, tap: true });
      // OpenStreetMap tiles (no key; CARTO's now asks for one), darkened by the Portal's CSS
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a>' }).addTo(map);
      const ll = [];
      pts.forEach((p) => {
        const { name, rating } = label(p);
        const icon = L.divIcon({ className: 'map-pin', iconSize: null, iconAnchor: [9, 9],
          html: '<span class="dot"></span>' + (name ? '<span class="tag">' + esc(name) + (rating ? ' <b>★ ' + esc(rating) + '</b>' : '') + '</span>' : '') });
        const mk = L.marker([p.lat, p.lng], { icon, title: name, riseOnHover: true }).addTo(map);
        mk.on('click', () => openPlace(p, name));
        ll.push([p.lat, p.lng]);
      });
      if (ll.length > 1) map.fitBounds(ll, { padding: [48, 48], maxZoom: 16 }); else map.setView(ll[0], 15);
      // the page scrolls over the map until it is used, like on ChatGPT
      map.on('click focus', () => map.scrollWheelZoom.enable());
      area.addEventListener('mouseleave', () => { if (!host.classList.contains('full')) map.scrollWheelZoom.disable(); });
      host.classList.add('ready');
      m.place();
    });
    const pinHtml = (name, rating) => '<span class="dot"></span>' + (name ? '<span class="tag">' + esc(name) + (rating ? ' <b>★ ' + esc(rating) + '</b>' : '') + '</span>' : '');
    // Google Maps when the Portal has its key (owner 2026-11-30), OpenStreetMap otherwise or if Google refuses the key
    const gmap = () => gmaps().then((g) => {
      area.textContent = '';
      const gm = new g.Map(area, { center: { lat: pts[0].lat, lng: pts[0].lng }, zoom: 15, styles: GM_STYLE, backgroundColor: '#e8eaed',
        disableDefaultUI: true, zoomControl: false, keyboardShortcuts: false, clickableIcons: false, gestureHandling: 'cooperative' });
      const bounds = new g.LatLngBounds();
      pts.forEach((p) => {
        const { name, rating } = label(p);
        const pos = new g.LatLng(p.lat, p.lng);
        new (gmPin(g))(pos, pinHtml(name, rating), () => openPlace(p, name)).setMap(gm);
        bounds.extend(pos);
      });
      const fit = () => {
        if (pts.length > 1) gm.fitBounds(bounds, 48); else gm.setCenter(bounds.getCenter());
        g.event.addListenerOnce(gm, 'idle', () => { if (gm.getZoom() > 16) gm.setZoom(16); });
      };
      fit();
      gm.addListener('click', () => { gm.setOptions({ gestureHandling: 'greedy' }); });
      area.addEventListener('mouseleave', () => { if (!host.classList.contains('full')) gm.setOptions({ gestureHandling: 'cooperative' }); });
      map = { invalidateSize: () => setTimeout(fit, 120), full: (on) => gm.setOptions({ gestureHandling: on ? 'greedy' : 'cooperative' }) };
      GM_FALLBACK.push(() => { map = null; area.textContent = ''; host.classList.remove('ready'); osm().catch(() => host.remove()); });
      host.classList.add('ready');
      m.place();
    });
    (gmKey() ? gmap().catch((e) => { console.warn('google maps → osm', e); return osm(); }) : osm()).catch(() => { host.remove(); box.style.visibility = ''; });
    return m;
  }
  function shorten(v, n) {
    let s = typeof v === 'string' ? v : JSON.stringify(v);
    if (s == null) s = '';
    s = s.replace(/\s+/g, ' ');
    return s.length > n ? s.slice(0, n) + '…' : s;
  }
  function toolCard(ev) {
    const d = el('details', 'card tool');
    const sum = el('summary');
    sum.append(el('span', 'nm', ev.name || 'outil'), el('span', 'ar', shorten(ev.args_preview, 160)));
    const st = el('span', 'st'); st.appendChild(el('span', 'spinner'));
    sum.appendChild(st);
    d.appendChild(sum);
    const pre = el('pre', null, '(en cours…)');
    d.appendChild(pre);
    return { d, st, pre, done: false, args: ev.args_preview };
  }
  function finishTool(t, ok, preview) {
    t.done = true; t.st.textContent = ok ? '✓' : '✗'; t.st.className = 'st ' + (ok ? 'ok' : 'ko');
    t.pre.textContent = (preview == null || preview === '') ? '(vide)' : (typeof preview === 'string' ? preview : JSON.stringify(preview, null, 2));
  }
  function approvalCard(ev) {
    const c = el('div', 'card approval');
    const body = el('div', 'body');
    body.append(el('div', null, 'Autorisation demandée'), el('div', 'nm', ev.tool || ''), el('div', null, ev.summary || ''));
    const acts = el('div', 'acts');
    // Dot (14/12) : ses propres choix (une fois, pour la session, toujours, refuser), répondus dans la page de Dot
    const opts = Array.isArray(ev.options) && ev.options.length ? ev.options
      : [{ decision: 'allow_once', label: 'Autoriser une fois', style: 'primary' }, { decision: 'deny', label: 'Refuser', style: 'danger' }];
    const btns = opts.map((o) => {
      const b = el('button', 'btn sm ' + (o.style === 'primary' ? 'primary' : o.style === 'danger' ? 'danger' : 'ghost'), o.label || o.decision);
      b.type = 'button'; b.onclick = () => answer(o.decision); return b;
    });
    const answer = async (dec) => {
      btns.forEach((b) => { b.disabled = true; });
      try { await api({ op: 'approval.answer', request_id: ev.request_id, decision: dec }); }
      catch (e) { btns.forEach((b) => { b.disabled = false; }); fail(e); }
    };
    if (ev.via === 'dot') c.classList.add('via-dot');
    acts.append(...btns); body.appendChild(acts); c.appendChild(body);
    return { c, acts, body };
  }
  function safeUrl(u) {
    try { const x = new URL(u, location.href); return (x.origin === location.origin || /^https?:$/.test(x.protocol)) ? x.href : '#'; } catch (e) { return '#'; }
  }

  function dropLive() {
    if (S.live) { S.live.remove(); S.live = null; S.liveText = ''; S.liveView = null; S.liveEv = null; }
    if (S.think) { S.think.remove(); S.think = null; S.thinkText = ''; }
  }
  // Réflexion du modèle (résumé fourni par le fournisseur), un bloc par pas, avant ses appels (28/11/2026)
  function thinkBlock(md, step) {
    const t = el('div', 'think');
    if (step != null) t.dataset.step = step;
    const b = el('div', 'think-body'); b.innerHTML = renderMarkdown(md || '');
    t.appendChild(b); return t;
  }
  // Indicateur de génération 3D (Monsieur 08/12) : cœur géodésique orbital « Argent Pur », morphing entre 5 formes,
  // rotation 360° douce, double battement cardiaque (lub-dub) et signaux synaptiques parcourant les arêtes.
  // le même nuage sert deux fois (16/12) : l'attente d'un tour (48 px) et l'accueil, agrandi (`scale`), tant qu'il est là
  const makeOrb = (cv, active, scale = 1) => {
    if (!cv || !cv.getContext) return { start() {}, stop() {} };
    const ctx = cv.getContext('2d'), SIZE = 48, N = 14, phi = (1 + Math.sqrt(5)) / 2;
    const norm = (v, s = 0.74) => { const l = Math.hypot(...v) || 1; return [v[0] / l * s, v[1] / l * s, v[2] / l * s]; };
    const SHAPES = [
      [[0, 0.76, 0], [0, -0.76, 0],
        ...[-1, 1].flatMap(a => [-1, 1].map(b => norm([a, b * phi, 0]))),
        ...[-1, 1].flatMap(a => [-1, 1].map(b => norm([0, a, b * phi]))),
        ...[-1, 1].flatMap(a => [-1, 1].map(b => norm([a * phi, 0, b])))].slice(0, N),
      [[0, 0.92, 0], [0, -0.92, 0],
        ...Array.from({ length: 6 }, (_, i) => { const a = (i / 6) * Math.PI * 2; return [Math.cos(a) * 0.68, 0.24, Math.sin(a) * 0.68]; }),
        ...Array.from({ length: 6 }, (_, i) => { const a = ((i + 0.5) / 6) * Math.PI * 2; return [Math.cos(a) * 0.68, -0.24, Math.sin(a) * 0.68]; })],
      Array.from({ length: N }, (_, i) => {
        const u = (i / N) * Math.PI * 2, v = (i % 2 === 0 ? 0.6 : -0.6) + (i % 3) * 0.45, R = 0.62, r = 0.24;
        return [(R + r * Math.cos(v)) * Math.cos(u), r * Math.sin(v) * 1.45, (R + r * Math.cos(v)) * Math.sin(u)];
      }),
      Array.from({ length: N }, (_, i) => {
        const st = i % 2, k = Math.floor(i / 2), y = -0.72 + (k / 6) * 1.44, th = k * 0.95 + st * Math.PI;
        const r = 0.44 + Math.sin((k / 6) * Math.PI) * 0.24;
        return [Math.cos(th) * r, y, Math.sin(th) * r];
      }),
      [[0.52, 0.52, 0.52], [-0.52, 0.52, 0.52], [0.52, -0.52, 0.52], [-0.52, -0.52, 0.52],
        [0.52, 0.52, -0.52], [-0.52, 0.52, -0.52], [0.52, -0.52, -0.52], [-0.52, -0.52, -0.52],
        [0.86, 0, 0], [-0.86, 0, 0], [0, 0.86, 0], [0, -0.86, 0], [0, 0, 0.86], [0, 0, -0.86]],
    ];
    let seed = 101;
    const rnd = () => { let t = seed += 0x6D2B79F5; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    const sats = Array.from({ length: 10 }, () => {
      const u = rnd() * 2 - 1, th = rnd() * Math.PI * 2, rad = 1.02 + rnd() * 0.18, s = Math.sqrt(1 - u * u);
      return { p: [Math.cos(th) * s * rad, u * rad, Math.sin(th) * s * rad], speed: (rnd() > 0.5 ? 1 : -1) * (0.20 + rnd() * 0.22), tilt: (rnd() - 0.5) * 0.6 };
    });
    const rot3 = (p, ax, ay, az) => {
      const cy = Math.cos(ay), sy = Math.sin(ay), x1 = p[0] * cy + p[2] * sy, z1 = -p[0] * sy + p[2] * cy;
      const cx = Math.cos(ax), sx = Math.sin(ax), y2 = p[1] * cx - z1 * sx, z2 = p[1] * sx + z1 * cx;
      const cz = Math.cos(az), sz = Math.sin(az);
      return [x1 * cz - y2 * sz, x1 * sz + y2 * cz, z2];
    };
    const glow = (x, y, r, a) => {
      if (a <= 0.005 || r <= 0.5) return;
      const g = ctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, `rgba(245,245,245,${Math.min(1, a).toFixed(3)})`);
      g.addColorStop(0.42, `rgba(245,245,245,${Math.min(1, a * 0.32).toFixed(3)})`);
      g.addColorStop(1, 'rgba(245,245,245,0)');
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
    };
    const smoothstep = (x) => { const t = Math.max(0, Math.min(1, x)); return t * t * (3 - 2 * t); };
    const gauss = (x, mu, s) => Math.exp(-0.5 * ((x - mu) / s) ** 2);

    let raf = 0, t0 = 0, lastSec = 0, accumRot = 0, shapeOff = 0, lastLub = -1, lastDub = -1, dpr = 0;
    const pulses = [], flash = new Float32Array(N + sats.length);

    const resize = () => {
      const d = Math.min(window.devicePixelRatio || 1, 2);
      if (d === dpr) return;
      dpr = d; cv.width = Math.round(SIZE * scale * d); cv.height = Math.round(SIZE * scale * d);
      ctx.setTransform(d * scale, 0, 0, d * scale, 0, 0);
    };

    const draw = (now) => {
      raf = 0;
      if (!active()) return;
      if (document.hidden || cv.offsetParent === null) { raf = requestAnimationFrame(draw); return; }
      resize();
      const sec = Math.max(0, (now - t0) / 1000);
      const dt = Math.min(0.05, Math.max(0, sec - lastSec));
      lastSec = sec;
      const period = 1.65, cycle = Math.floor(sec / period), p = (sec % period) / period;
      const lub = gauss(p, 0.10, 0.036), dub = gauss(p, 0.26, 0.044) * 0.72, beat = Math.min(1, lub + dub);

      const sA = (shapeOff + Math.floor(cycle / 2)) % SHAPES.length, sB = (sA + 1) % SHAPES.length;
      const mw = (cycle % 2 === 1) ? smoothstep((p - 0.35) / 0.55) : 0;
      const base = [];
      for (let i = 0; i < N; i++) {
        const a = SHAPES[sA][i], b = SHAPES[sB][i];
        base.push([a[0] + (b[0] - a[0]) * mw, a[1] + (b[1] - a[1]) * mw, a[2] + (b[2] - a[2]) * mw]);
      }

      const edges = [], adj = Array.from({ length: N }, () => []), seen = new Set();
      for (let i = 0; i < N; i++) {
        const d = [];
        for (let j = 0; j < N; j++) if (i !== j) d.push([Math.hypot(base[i][0] - base[j][0], base[i][1] - base[j][1], base[i][2] - base[j][2]), j]);
        d.sort((a, b) => a[0] - b[0]);
        for (let k = 0; k < 4; k++) {
          const j = d[k][1], key = i < j ? i + ':' + j : j + ':' + i;
          if (!seen.has(key)) { seen.add(key); edges.push([i, j]); adj[i].push(j); adj[j].push(i); }
        }
      }

      accumRot += dt * (0.44 + beat * 0.36);
      const ay = accumRot, ax = 0.38 + Math.sin(sec * 0.34) * 0.22, az = Math.sin(sec * 0.21) * 0.14;
      const cx = SIZE / 2, cy = SIZE / 2, R = SIZE * 0.35, fov = 3.2;
      const cPulse = 1 + lub * 0.16 + dub * 0.09, sPulse = 1 + lub * 0.07 + dub * 0.15;

      const proj = [];
      for (let i = 0; i < N; i++) {
        const q = rot3([base[i][0] * cPulse, base[i][1] * cPulse, base[i][2] * cPulse], ax, ay, az);
        const sc = fov / (fov - q[2]);
        proj.push({ x: cx + q[0] * R * sc, y: cy + q[1] * R * sc, z: q[2], q, core: true, idx: i });
      }
      const satLinks = [];
      for (let si = 0; si < sats.length; si++) {
        const s = sats[si];
        const q = rot3([s.p[0] * sPulse, s.p[1] * sPulse, s.p[2] * sPulse], ax * 0.7 + s.tilt, ay * 0.65 + sec * s.speed, -az);
        const sc = fov / (fov - q[2]);
        proj.push({ x: cx + q[0] * R * sc, y: cy + q[1] * R * sc, z: q[2], q, core: false, idx: N + si });
        let b1 = -1, b2 = -1, d1 = 9, d2 = 9;
        for (let ci = 0; ci < N; ci++) {
          const d = Math.hypot(q[0] - proj[ci].q[0], q[1] - proj[ci].q[1], q[2] - proj[ci].q[2]);
          if (d < d1) { d2 = d1; b2 = b1; d1 = d; b1 = ci; } else if (d < d2) { d2 = d; b2 = ci; }
        }
        satLinks.push({ si, c1: d1 < 0.92 ? b1 : -1, d1, c2: d2 < 0.86 ? b2 : -1, d2 });
      }

      if (p >= 0.07 && lastLub !== cycle) {
        lastLub = cycle;
        const o = Math.floor(Math.random() * N);
        flash[o] = 1;
        for (const nb of (adj[o] || []).slice(0, 3)) pulses.push({ from: o, to: nb, t0: sec, dur: 0.34 * (0.85 + Math.random() * 0.3) });
      }
      if (p >= 0.23 && lastDub !== cycle) {
        lastDub = cycle;
        const active = []; for (let i = 0; i < N; i++) if (flash[i] > 0.25) active.push(i);
        for (const s of (active.length ? active.slice(0, 2) : [Math.floor(Math.random() * N)])) {
          const nb = (adj[s] || [])[Math.floor(Math.random() * (adj[s] || []).length)];
          if (nb != null) pulses.push({ from: s, to: nb, t0: sec, dur: 0.30 });
        }
        const ok = satLinks.filter(x => x.c1 >= 0);
        for (let k = 0; k < 2 && ok.length; k++) {
          const pk = ok[Math.floor(Math.random() * ok.length)];
          pulses.push({ from: pk.c1, to: N + pk.si, t0: sec + k * 0.03, dur: 0.36 });
        }
        if (pulses.length > 28) pulses.splice(0, pulses.length - 28);
      }
      for (let i = 0; i < flash.length; i++) flash[i] = Math.max(0, flash[i] - dt * 2.4);

      ctx.clearRect(0, 0, SIZE, SIZE);
      ctx.lineCap = 'round';
      for (const [i, j] of edges) {
        const a = proj[i], b = proj[j], depth = Math.max(0.12, Math.min(1, ((a.z + b.z) * 0.5 + 1.05) / 1.9));
        ctx.strokeStyle = `rgba(215,215,215,${(depth * (0.22 + beat * 0.22)).toFixed(3)})`;
        ctx.lineWidth = 0.55 + depth * 0.25;
        ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      }
      for (const lk of satLinks) {
        const s = proj[N + lk.si];
        for (const [ci, dist] of [[lk.c1, lk.d1], [lk.c2, lk.d2]]) {
          if (ci < 0) continue;
          const c = proj[ci], depth = Math.max(0.12, Math.min(1, ((s.z + c.z) * 0.5 + 1.1) / 2.0));
          ctx.strokeStyle = `rgba(215,215,215,${((1 - dist / 0.95) * depth * (0.20 + beat * 0.16)).toFixed(3)})`;
          ctx.lineWidth = 0.45;
          ctx.beginPath(); ctx.moveTo(s.x, s.y); ctx.lineTo(c.x, c.y); ctx.stroke();
        }
      }
      for (let k = pulses.length - 1; k >= 0; k--) {
        const pl = pulses[k], u = (sec - pl.t0) / pl.dur;
        if (u < 0) continue;
        if (u >= 1) { flash[pl.to] = Math.max(flash[pl.to], 0.95); pulses.splice(k, 1); continue; }
        const a = proj[pl.from], b = proj[pl.to]; if (!a || !b) continue;
        const u0 = Math.max(0, u - 0.44);
        const x0 = a.x + (b.x - a.x) * u0, y0 = a.y + (b.y - a.y) * u0;
        const x1 = a.x + (b.x - a.x) * u, y1 = a.y + (b.y - a.y) * u;
        const depth = Math.max(0.30, Math.min(1, (a.z + (b.z - a.z) * u + 1.1) / 2.0));
        const env = Math.sin(u * Math.PI);
        const g = ctx.createLinearGradient(x0, y0, x1, y1);
        g.addColorStop(0, 'rgba(245,245,245,0)');
        g.addColorStop(0.6, `rgba(245,245,245,${(depth * env * 0.78).toFixed(3)})`);
        g.addColorStop(1, `rgba(255,255,255,${(depth * (0.8 + env * 0.2)).toFixed(3)})`);
        ctx.strokeStyle = g; ctx.lineWidth = 1.15 + depth * 0.45;
        ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
        glow(x1, y1, 3.6 + depth * 1.4, depth * (0.45 + env * 0.45));
        ctx.fillStyle = `rgba(255,255,255,${(depth * 0.98).toFixed(3)})`;
        ctx.beginPath(); ctx.arc(x1, y1, 0.95 + depth * 0.35, 0, Math.PI * 2); ctx.fill();
      }
      for (const p0 of [...proj].sort((a, b) => a.z - b.z)) {
        const depth = Math.max(0.18, Math.min(1, (p0.z + 1.15) / 2.1)), fl = flash[p0.idx] || 0;
        const r = (p0.core ? (0.82 + depth * 0.55) : (0.55 + depth * 0.35)) * (1 + beat * 0.14 + fl * 0.45);
        const al = Math.min(1, depth * (p0.core ? 0.74 : 0.48) + fl * 0.45);
        if (fl > 0.15) glow(p0.x, p0.y, r * 3.4, fl * 0.58);
        ctx.fillStyle = fl > 0.2 ? `rgba(255,255,255,${al.toFixed(3)})` : `rgba(238,238,238,${al.toFixed(3)})`;
        ctx.beginPath(); ctx.arc(p0.x, p0.y, r, 0, Math.PI * 2); ctx.fill();
      }
      if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) raf = requestAnimationFrame(draw);
    };

    return {
      start() {
        if (raf) return;
        t0 = performance.now(); lastSec = 0; lastLub = -1; lastDub = -1;
        pulses.length = 0; flash.fill(0);
        shapeOff = Math.floor(Math.random() * SHAPES.length);
        accumRot = Math.random() * Math.PI * 2;
        raf = requestAnimationFrame(draw);
      },
      stop() { if (raf) { cancelAnimationFrame(raf); raf = 0; } }
    };
  };
  const orb = makeOrb($('working-orb'), () => S.busy);
  // l'accueil (Monsieur 16/12, « ajoute le nuage de neurones ici ») : au-dessus de « Bonjour Monsieur »
  const welcomeOrb = makeOrb($('welcome-orb'), () => !$('welcome').hidden, 2.5);
  const wakeWelcome = () => { if ($('welcome').hidden) welcomeOrb.stop(); else welcomeOrb.start(); };
  new MutationObserver(wakeWelcome).observe($('welcome'), { attributes: true, attributeFilter: ['hidden'] });
  wakeWelcome();

  /* Le nuage de points (Monsieur 14/12) : « il doit rester en place, il doit pas descendre » jusqu'à la fin du
     streaming. Il s'ancre dans le fil à la fin de ce qui est déjà là (sous son message) ; la réponse s'écrit en
     dessous ; il retourne à sa place hors du fil quand le tour finit. */
  const placeOrb = () => { const w = $('working'); if (w.parentNode !== thread) thread.appendChild(w); };
  const parkOrb = () => { const w = $('working'); if (w.parentNode !== $('messages')) $('messages').appendChild(w); };
  /* … et il n'apparaît qu'une fois le message de Monsieur posé (14/12) : montré avant, il naissait en haut du fil vide
     puis descendait d'une ligne quand le message s'insérait au-dessus. Filet : montré au bout de 4 s quoi qu'il arrive. */
  const orbShow = () => { S.awaitUser = false; clearTimeout(S.awaitT); if (S.busy) $('working').hidden = false; };
  const orbAwait = () => { S.awaitUser = true; clearTimeout(S.awaitT); S.awaitT = setTimeout(orbShow, 4000); };
  function setBusy(b) {
    S.busy = b; document.body.classList.toggle('busy', !!b);
    if (b) placeOrb(); else parkOrb();
    if (!b) { S.awaitUser = false; clearTimeout(S.awaitT); }
    $('working').hidden = !b || !!S.awaitUser; $('stop').hidden = !b; $('busy-dot').hidden = !b;
    if (b) orb.start(); else orb.stop();
    $('send').textContent = b ? 'Ajouter' : 'Envoyer';
    if (!b) {
      dropLive();
      for (const t of S.tools.values()) if (!t.done) { t.done = true; t.st.textContent = '–'; t.pre.textContent = '(interrompu)'; }
    }
    const s = S.sessions.find((x) => x.session_id === S.sid); if (s) { s.busy = b; renderSessions(); }
  }

  const ENDLABEL = { cancelled: 'Tour arrêté', budget_exhausted: 'Budget épuisé', error: 'Erreur pendant le tour', interrupted: 'Tour interrompu' };

  // live=true : événement en direct (pilote busy), false : relecture de l'historique
  function renderEvent(ev, parent, live) {
    switch (ev.type) {
      case 'turn.started': if (live) setBusy(true); S.turnAt = ev.at; S.turnMsg = null; break;
      case 'turn.superseded': if (live && S.sid) { const sid = S.sid; setTimeout(() => { if (S.sid === sid) openSession(sid); }, 0); } break;
      case 'turn.ended': {
        if (live) setBusy(false);
        if (ENDLABEL[ev.status]) parent.appendChild(el('div', 'endnote', ENDLABEL[ev.status] + (ev.reason ? ' (' + ev.reason + ')' : '')));
        if (S.turnMsg && !ev.recorded) replyFoot(S.turnMsg, ev, S.turnAt);
        S.turnMsg = null;
        break;
      }
      case 'message.user': {
        const [m, b] = bubble('user', null, ev.source === 'steer' ? 'steer' : '');
        const orbNext = parent === thread && thread.lastChild === $('working');   // son message passe au-dessus du nuage
        const [words, files] = splitFiles(ev.text || '');
        userText(b, words);
        if (ev.reply) b.prepend(replyLine(ev.reply));
        if (files.length) { m.classList.add('has-files'); m.prepend(fileRow(files)); b.hidden = !words; }
        if (ev.route) m.dataset.route = ev.route;
        if (ev.at) m.dataset.at = ev.at;   // durée du travail (portal.js, 16/12)
        const ghost = live && parent === thread && S.pendingUser?.isConnected ? S.pendingUser : null;
        if (ghost) { S.pendingUser = null; ghost.replaceWith(m); }        // la bulle envoyée est déjà là : pas de saut
        else if (orbNext) thread.insertBefore(m, $('working')); else parent.appendChild(m);
        if (live && !ghost) m.classList.add('msg-in');
        if (live && S.awaitUser) orbShow();
        break;
      }
      case 'message.delta': {
        if (!live || !S.busy) break; // deltas rejoués hors tour : ignorés
        if (!S.live) { const [m, b] = bubble('assistant', ''); b.classList.add('live'); parent.appendChild(m); S.live = m; S.liveText = ''; }
        S.liveText += ev.text || '';
        if (!S.liveRaf) S.liveRaf = requestAnimationFrame(() => {
          S.liveRaf = 0;
          if (S.live) withScroll(() => {
            const nd = new DOMParser().parseFromString('<!doctype html><body>' + renderMarkdown(S.liveText) + '</body>', 'text/html');
            liveMorph(document, S.live.firstChild, nd.body);
          }, true);
        });
        break;
      }
      case 'message.live': {   // GPT web: the reply as ChatGPT writes it, whole each time (owner 2026-11-29)
        if (!live || !S.busy) break;
        if (!S.live) {
          const [m, b] = bubble('assistant', ''); b.classList.add('live'); m.classList.add('via-web', 'live-wait');
          b.appendChild(el('div', 'live-md')); parent.appendChild(m); S.live = m; S.liveView = null;
        }
        S.liveText = ev.text || ''; S.liveProg = ev.progress || ''; S.liveEv = ev;
        if (!S.liveRaf) S.liveRaf = requestAnimationFrame(() => {
          S.liveRaf = 0;
          if (!S.live) return;
          const b = S.live.firstChild, e = S.liveEv;
          // the turn as ChatGPT draws it (2026-11-30), once its frame and stylesheet are ready; Markdown until then
          if (e && e.html && e.css) {
            if (!S.liveView) { S.liveView = liveView(b); b.appendChild(S.liveView.wrap); }
            try { S.liveView.update(e); } catch (x) { }
          }
          if (!b.classList.contains('live-ready')) withScroll(() => {
            b.querySelector('.live-md').innerHTML = S.liveText ? renderMarkdown(S.liveText)
              : S.liveProg ? '<span class="live-prog">' + esc(S.liveProg) + '</span>' : '';
            if (S.liveText.trim() || S.liveProg) S.live.classList.remove('live-wait');
          }, true);
        });
        break;
      }
      case 'reasoning.delta': {
        if (!live || !S.busy) break;
        if (!S.think) { S.think = thinkBlock(''); S.think.classList.add('live'); parent.appendChild(S.think); S.thinkText = ''; }
        S.thinkText += ev.text || '';
        if (!S.thinkRaf) S.thinkRaf = requestAnimationFrame(() => {
          S.thinkRaf = 0;
          if (S.think) withScroll(() => { S.think.firstChild.innerHTML = renderMarkdown(S.thinkText); }, true);
        });
        break;
      }
      case 'message.assistant': {
        // GPT web: the written reply stays until its frozen page has laid out, then gives way (no blank flash)
        const prev = live && ev.rich_url && S.live ? S.live : null;
        if (prev) { S.live = null; S.liveView = null; S.liveEv = null; }
        if (live) dropLive();
        if (ev.reasoning && ev.reasoning.trim()) { const tb = thinkBlock(ev.reasoning, ev.step); if (ev.at) tb.dataset.at = ev.at; parent.appendChild(tb); }
        if (ev.rich_url && /^\/files\/[0-9a-f]+\/[\w.-]+$/.test(ev.rich_url)) {   // GPT web: the reply as ChatGPT shows it
          const [m, b] = bubble('assistant', null, 'via-web rich');
          if (ev.model) b.title = ev.model;
          if (prev) { prev.firstChild.classList.remove('live'); m.classList.add('rich-pending'); }
          b.appendChild(richFrame(ev.rich_url, () => {
            const stick = !userUp && nearBottom(), keepTop = msgs.scrollTop;
            m.classList.remove('rich-pending');
            if (prev) prev.remove();
            if (stick) toBottom(); else msgs.scrollTop = keepTop;
          }));
          m._text = ev.text || ''; S.turnMsg = m;
          if (prev) prev.after(m); else parent.appendChild(m);
        } else if (ev.text && ev.text.trim()) {
          const [m, b] = bubble('assistant', renderMarkdown(ev.text));
          if (ev.reply) b.prepend(replyLine(ev.reply));
          if (ev.model) b.title = ev.model;
          if (ev.step != null) m.dataset.step = ev.step;
          if (ev.at) m.dataset.at = ev.at;
          if (ev.via === 'gpt-web') m.classList.add('via-web');
          if (ev.via === 'dot') m.classList.add('via-dot');
          if (Array.isArray(ev.choices) && ev.choices.length) b.appendChild(choiceBox(ev.choices));   // sous le texte, dans la bulle
          if (ev.dot_id) m.dataset.dotId = ev.dot_id;
          m._text = ev.text; S.turnMsg = m;
          parent.appendChild(m);
        }
        break;
      }
      case 'tool.called': {
        const t = toolCard(ev); S.tools.set(ev.call_id, t);
        if (ev.step != null) t.d.dataset.step = ev.step;
        if (ev.nested) t.d.classList.add('nested');
        if (ev.at) t.d.dataset.at = ev.at;
        parent.appendChild(t.d); break;
      }
      case 'tool.result': {
        const t = S.tools.get(ev.call_id);
        if (t) { finishTool(t, ev.ok !== false, ev.preview); if (ev.at) t.d.dataset.end = ev.at; }
        else { const t2 = toolCard({ name: 'outil', args_preview: '' }); finishTool(t2, ev.ok !== false, ev.preview); S.tools.set(ev.call_id, t2); parent.appendChild(t2.d); }
        break;
      }
      case 'notice': parent.appendChild(el('div', 'notice', ev.text || '')); break;
      case 'approval.requested': {
        const a = approvalCard(ev); S.approvals.set(ev.request_id, a); parent.appendChild(a.c);
        S.pending.set(ev.request_id, S.sid); renderSessions(); break;
      }
      case 'approval.answered': {
        const a = S.approvals.get(ev.request_id);
        if (a) { a.acts.remove(); a.body.appendChild(el('div', 'res', ev.decision === 'allow_once' || ev.decision === 'allow' ? 'Autorisé' : 'Refusé')); a.c.style.borderColor = 'var(--blue)'; }
        S.pending.delete(ev.request_id); renderSessions(); break;
      }
      case 'deliverable': {
        const c = el('div', 'card deliv'); const a = el('a', 'deliv-open');
        a.href = safeUrl(ev.url || '#'); a.target = '_blank'; a.rel = 'noopener noreferrer';
        a.append(el('span', null, '📎'), el('span', null, ev.title || ev.path || 'Livrable'));
        // Only files published by this Portal; never load a remote player from an event.
        const url = new URL(a.href);
        if (url.origin === location.origin && /^\/files\/[a-z0-9]+\/[\w.%-]+\.(mp4|webm)$/i.test(url.pathname)) {
          const video = el('video', 'deliv-video');
          video.controls = true;
          video.playsInline = true;
          video.preload = 'metadata';            // ses dimensions : le cadre prend son format
          video.src = url.pathname;
          video.setAttribute('aria-label', ev.title || 'Vidéo');
          c.appendChild(video);
        }
        // une image livrée se voit dans la conversation (Monsieur 20/12 « le Portal ne m'affiche pas les images »)
        if (url.origin === location.origin && IMAGE_FILE.test(url.pathname)) {
          const pic = el('a', 'md-img deliv-img'), img = el('img');
          pic.href = url.pathname; pic.target = '_blank'; pic.rel = 'noopener';
          img.alt = ev.title || 'Image'; img.loading = 'lazy'; img.src = url.pathname;
          img.addEventListener('error', () => pic.remove(), { once: true });   // illisible : la carte reste un fichier
          pic.appendChild(img); c.appendChild(pic);
        }
        const row = el('div', 'deliv-row'); row.appendChild(a);
        if (url.origin === location.origin && url.pathname.startsWith('/files/')) {     // 16/12 : télécharger
          const dl = el('a', 'deliv-dl'); dl.href = url.pathname; dl.download = ''; dl.title = 'Télécharger';
          dl.setAttribute('aria-label', 'Télécharger'); dl.innerHTML = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11m-4.5-4.5L12 15l4.5-4.5M5 19.5h14"/></svg>'; row.appendChild(dl);
        }
        c.appendChild(row); parent.appendChild(c); break;
      }
      case 'session.title': {
        const s = S.sessions.find((x) => x.session_id === S.sid);
        if (s) { s.title = ev.title; renderSessions(); }
        $('title').textContent = ev.title || 'Conversation'; break;
      }
      default: break;
    }
  }

  function handleLive(ev) {
    if (ev.seq != null) { if (ev.seq <= S.lastSeq) return; S.lastSeq = ev.seq; }
    $('welcome').hidden = true;
    const smooth = ev.type === 'message.delta' || ev.type === 'message.live' || ev.type === 'reasoning.delta';
    withScroll(() => renderEvent(ev, thread, true), smooth);
  }

  /* SSE */
  function closeEs() { if (S.es) { S.es.close(); S.es = null; } clearTimeout(S.esTimer); }
  function openEs(sid) {
    closeEs();
    const es = new EventSource('/v1/events?session_id=' + encodeURIComponent(sid) + '&since_seq=' + S.lastSeq, { withCredentials: true });
    S.es = es;
    const onmsg = (m) => {
      S.esTries = 0;
      let ev; try { ev = JSON.parse(m.data); } catch (e) { return; }
      if (sid === S.sid) handleLive(ev);
    };
    for (const t of EVENT_TYPES) es.addEventListener(t, onmsg);
    es.onmessage = onmsg;
    es.onopen = () => { S.esTries = 0; if (document.getElementById('banner').textContent.startsWith('Connexion perdue')) $('banner').hidden = true; };
    es.onerror = async () => {
      es.close(); if (S.es === es) S.es = null;
      S.esTries++;
      if (S.esTries >= 2) { try { await api({ op: 'session.list', interface: 'web' }); showBanner('Connexion perdue — nouvelle tentative…', true); } catch (e) { fail(e); } }
      if (sid !== S.sid) return;
      S.esTimer = setTimeout(() => { if (sid === S.sid) openEs(sid); }, Math.min(15000, 500 * 2 ** Math.min(S.esTries, 5)));
    };
  }

  /* Sessions */
  function renderSessions() {
    const ul = $('sessions'); ul.textContent = '';
    if (!S.sessions.length) ul.appendChild(el('li', 'empty', 'Aucune conversation'));
    const withAppr = new Set(S.pending.values());
    for (const s of S.sessions) {
      const li = el('li', (s.session_id === S.sid && !S.panel ? 'active' : '') + (s.pinned ? ' pinned' : ''));
      li.dataset.sid = s.session_id;
      if (withAppr.has(s.session_id)) li.appendChild(el('span', 'd appr'));
      else if (s.busy) li.appendChild(el('span', 'd busy'));
      li.appendChild(el('span', 't', s.title || 'Nouvelle conversation'));
      // ⋯ (Monsieur 01/12) : Renommer, Bifurquer, Ouvrir à droite, Épingler, Supprimer — menu dessiné par tools.js
      const r = el('button', 'ren', '⋯'); r.type = 'button'; r.title = 'Options'; r.setAttribute('aria-label', 'Options'); r.setAttribute('aria-haspopup', 'menu');
      r.onclick = (e) => { e.stopPropagation(); if (window.walterSessionMenu) window.walterSessionMenu(s, r); else rename(s); };
      li.appendChild(r);
      li.onclick = () => { go('#/c/' + s.session_id); closeDrawer(); };
      ul.appendChild(li);
    }
  }
  async function rename(s) {
    const t = prompt('Nom de la conversation', s.title || '');
    if (t == null || !t.trim()) return;
    try { await api({ op: 'session.rename', session_id: s.session_id, title: t.trim() }); s.title = t.trim(); renderSessions(); if (s.session_id === S.sid) $('title').textContent = s.title; }
    catch (e) { fail(e); }
  }
  async function refreshSessions() {
    try {
      const r = await api({ op: 'session.list', interface: 'web' });
      S.sessions = r.sessions || [];
      const cur = S.sessions.find((x) => x.session_id === S.sid);
      if (cur) $('title').textContent = cur.title || 'Conversation';
      renderSessions();
    } catch (e) { fail(e); }
  }
  async function refreshApprovals() {
    try {
      const r = await api({ op: 'approval.list' });
      S.pending = new Map((r.approvals || []).map((a) => [a.request_id, a.session_id]));
      renderSessions();
    } catch (e) { /* silencieux */ }
  }

  function resetThread() {
    parkOrb(); S.awaitUser = false; clearTimeout(S.awaitT); thread.textContent = ''; S.tools.clear(); S.approvals.clear(); S.live = null; S.liveText = ''; S.liveView = null; S.liveEv = null;
    S.lastSeq = 0; S.firstSeq = 0; const old = $('more'); if (old) old.remove();
    entityClose();
  }
  function addMore() {
    const old = $('more'); if (old) old.remove();
    if (S.firstSeq > 1) {
      const b = el('button', 'btn sm', 'Charger les messages précédents'); b.id = 'more'; b.type = 'button';
      b.onclick = loadOlder; msgs.insertBefore(b, thread);
    } else if (inDot() && !S.dot.done) {
      // Dot (16/12, « tout l'historique ») : au-delà de la conversation, son salon est lu à la demande, en remontant
      const b = el('button', 'btn sm', S.dot.loading ? 'Lecture du salon de Dot…' : 'Charger les messages précédents de Dot');
      b.id = 'more'; b.type = 'button'; b.disabled = S.dot.loading;
      b.onclick = loadDotOlder; msgs.insertBefore(b, thread); dotIO.observe(b);
    }
  }
  /* Les choix de Dot (Monsieur 16/12, « je vois pas les messages de choix ») : ses options numérotées sous son message ;
     un clic lui envoie l'option, comme dans ChatGPT. Une fois que Monsieur a répondu (ici ou ailleurs), le choix se fige. */
  function choiceBox(choices) {
    const box = el('div', 'choices');
    choices.forEach((t, i) => {
      const b = el('button', 'choice'); b.type = 'button'; b.dataset.text = String(t);
      b.append(el('span', 'choice-t', String(t)), el('span', 'choice-n', String(i + 1)));
      b.onclick = () => pickChoice(box, b);
      box.appendChild(b);
    });
    return box;
  }
  async function pickChoice(box, b) {
    if (box.classList.contains('done') || box.classList.contains('sending') || !S.sid) return;
    box.classList.add('sending'); b.classList.add('picked');
    try {
      await api({ op: 'turn.submit', session_id: S.sid, message: { text: b.dataset.text }, idempotency_key: crypto.randomUUID(), route: 'dot' });
    } catch (e) { b.classList.remove('picked'); fail(e); } finally { box.classList.remove('sending'); }
  }
  function settleChoices() {
    for (const box of thread.querySelectorAll('.choices:not(.done)')) {
      const msg = box.closest('.msg');
      let n = msg && msg.nextElementSibling;
      while (n && !n.matches('.msg.user')) n = n.nextElementSibling;
      if (!n) continue;
      box.classList.add('done');
      const said = (n.querySelector('.bubble')?.textContent || '').trim();
      for (const c of box.querySelectorAll('.choice')) { c.disabled = true; c.classList.toggle('picked', c.dataset.text.trim() === said); }
    }
  }
  new MutationObserver(settleChoices).observe(thread, { childList: true });
  /* Images d'une réponse (16/12, « quand je clique sur une image je veux pas que ça change de page ») : la visionneuse,
     avec toutes les images de la conversation ; ⌘/Ctrl-clic garde l'ouverture dans un onglet. */
  thread.addEventListener('click', (e) => {
    const a = e.target.closest('a.md-img, a.md-open, a.deliv-open');
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    const href = a.getAttribute('href');
    if (!a.matches('.md-img') && !(a.origin === location.origin && IMAGE_FILE.test(a.pathname))) return;
    e.preventDefault();
    const imgs = [...thread.querySelectorAll('.bubble a.md-img img, .card.deliv a.md-img img')];
    // le lien d'une image déjà montrée ouvre celle-ci ; sinon, l'image seule
    const pic = a.querySelector('img'), src = new URL(href, location.href).pathname;
    const at = pic ? imgs.indexOf(pic) : imgs.findIndex((i) => i.getAttribute('src') === src);
    if (at < 0) viewer([{ src, alt: a.textContent.replace(/^📎\s*/u, '').trim() }], 0);
    else viewer(imgs.map((i) => ({ src: i.getAttribute('src'), alt: i.alt || '' })), at);
  });
  /* ── L'onglet Dot (Monsieur 16/12) : une icône du rail, une pastille quand Dot a écrit, tout son salon en remontant ── */
  const inDot = () => !!S.sid && S.sid === S.dot.sid && !S.panel;
  const dotIO = new IntersectionObserver((es) => { for (const e of es) if (e.isIntersecting && e.target.id === 'more' && inDot()) loadDotOlder(); },
    { root: msgs, rootMargin: '400px 0px 0px 0px' });
  async function loadDotOlder() {
    const sid = S.sid;
    if (S.dot.loading || S.dot.done || !inDot()) return;
    S.dot.loading = true; addMore();
    try {
      const r = await api({ op: 'dot.older', session_id: sid, ...(S.dot.cursor ? { cursor: S.dot.cursor } : {}) });
      if (sid !== S.sid) return;
      const frag = document.createDocumentFragment();
      for (const ev of r.events || []) renderEvent(ev, frag, false);
      const h = msgs.scrollHeight, top = msgs.scrollTop, empty = !thread.querySelector('.msg');
      thread.insertBefore(frag, thread.firstChild);
      if (empty) toBottom(); else msgs.scrollTop = top + (msgs.scrollHeight - h);   // 1re page : les derniers messages
      S.dot.cursor = r.cursor || null; S.dot.done = !r.cursor;
      settleChoices();
    } catch (e) { fail(e); } finally { S.dot.loading = false; if (sid === S.sid) addMore(); }
  }
  function reflectDot() {
    const was = document.body.classList.contains('in-dot'), now = inDot();
    if (S.dot.of !== S.sid) { S.dot.of = S.sid; S.dot.cursor = null; S.dot.done = false; S.dot.loading = false; }
    document.body.classList.toggle('in-dot', now);
    $('rail-dot').hidden = !S.dot.known;
    const n = now ? 0 : S.dot.unread, badge = $('dot-badge');
    badge.hidden = !n; badge.textContent = n > 9 ? '9+' : String(n || '');
    $('rail-dot').setAttribute('aria-label', n ? `Dot — ${n} nouveau${n > 1 ? 'x' : ''} message${n > 1 ? 's' : ''}` : 'Dot');
    // Dans l'onglet Dot, ses messages partent à Dot ; en le quittant, la saisie revient à ce qu'elle était
    const R = window.walterRoute;
    if (R && now && !was && R.get() !== 'dot') { try { localStorage.setItem('walter.route.before-dot', R.get()); } catch (_) { /* ok */ } R.set('dot'); }
    else if (R && !now && was && R.get() === 'dot') {
      let prev = ''; try { prev = localStorage.getItem('walter.route.before-dot') || ''; localStorage.removeItem('walter.route.before-dot'); } catch (_) { /* ok */ }
      R.set(prev === 'dot' ? '' : prev);
    }
    if (now) $('welcome').hidden = true;
    if (now && !$('more') && S.firstSeq <= 1 && !S.dot.done) addMore();
    if (now && !was) recentChoices();
  }
  // les choix des messages recopiés avant le 16/12 n'étaient pas gardés : relus dans le salon à l'ouverture de l'onglet
  async function recentChoices() {
    const sid = S.sid;
    try {
      const r = await api({ op: 'dot.choices' });
      if (sid !== S.sid) return;
      for (const m of thread.querySelectorAll('.msg.assistant[data-dot-id]')) {
        const c = (r.choices || {})[m.dataset.dotId];
        if (Array.isArray(c) && c.length && !m.querySelector('.choices')) (m.querySelector('.bubble') || m).appendChild(choiceBox(c));
      }
      settleChoices();
    } catch (e) { /* pas grave : les nouveaux messages de Dot portent leurs choix */ }
  }
  async function dotStatus() {
    if (EMBED) return;
    try {
      const r = await api({ op: 'dot.status' });
      S.dot.known = true; S.dot.sid = r.session_id || null; S.dot.unread = r.unread || 0;
      if (inDot() && S.dot.unread && !document.hidden && document.hasFocus()) { S.dot.unread = 0; api({ op: 'dot.seen' }).catch(() => {}); }
    } catch (e) { /* le prochain passage */ }
    reflectDot();
  }
  $('rail-dot').addEventListener('click', async () => {
    closeDrawer();
    if (inDot()) { $('input').focus(); return; }
    await openDot();
    if (!S.dot.sid) window.walterRoute?.set('dot');      // pas encore de conversation Dot : le premier message la crée
  });
  async function loadOlder() {
    const sid = S.sid;
    try {
      const r = await api({ op: 'session.history', session_id: sid, limit: 200, before_seq: S.firstSeq });
      if (sid !== S.sid) return;
      const frag = document.createDocumentFragment();
      for (const ev of r.events || []) renderEvent(ev, frag, false);
      const h = msgs.scrollHeight, top = msgs.scrollTop;
      thread.insertBefore(frag, thread.firstChild);
      msgs.scrollTop = top + (msgs.scrollHeight - h);
      S.firstSeq = r.first_seq || 0; addMore();
    } catch (e) { fail(e); }
  }

  async function openSession(sid) {
    const token = ++S.opening;
    closeEs(); resetThread(); S.sid = sid; S.panel = null; showChat();
    $('welcome').hidden = true; setBusy(false);
    if (!EMBED) try { localStorage.setItem('walter.last', sid); } catch (e) { /* ok */ }
    const cur = S.sessions.find((x) => x.session_id === sid);
    $('title').textContent = cur?.title || 'Conversation'; renderSessions(); reflectDot();
    try {
      const r = await api({ op: 'session.history', session_id: sid, limit: 200 });
      if (token !== S.opening) return;
      const evs = r.events || [];
      for (const ev of evs) { renderEvent(ev, thread, false); if (ev.seq != null && ev.seq > S.lastSeq) S.lastSeq = ev.seq; }
      S.lastSeq = Math.max(S.lastSeq, r.last_seq || 0); S.firstSeq = r.first_seq || 0;
      addMore();
      if (inDot()) recentChoices();      // les choix de Dot des messages recopiés avant le 16/12
      if (!evs.length && !inDot()) $('welcome').hidden = false;    // l'onglet Dot montre son salon, pas l'accueil
      setBusy(!!r.busy);
      toBottom();
      openEs(sid);
    } catch (e) {
      if (token !== S.opening) return;
      fail(e);
      if (e.status === 404) { try { localStorage.removeItem('walter.last'); } catch (x) { /* ok */ } newDraft(); }
    }
  }
  function newDraft() {
    ++S.opening; closeEs(); resetThread(); S.sid = null; S.panel = null; showChat(); setBusy(false);
    $('welcome').hidden = false; $('title').textContent = 'Nouvelle conversation'; renderSessions(); reflectDot();
    if (location.hash) history.replaceState(null, '', location.pathname + location.search);
    $('input').focus();
  }
  const rid = () => { const a = 'abcdefghijklmnopqrstuvwxyz0123456789'; const b = crypto.getRandomValues(new Uint8Array(6)); return Array.from(b, (x) => a[x % 36]).join(''); };
  const convId = () => { const d = new Date(); const p = (n) => String(n).padStart(2, '0'); return 'c-' + d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '-' + rid(); };
  const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : 'k-' + Date.now() + '-' + rid());

  /* Fichiers du message (Monsieur 02/12) : bouton +, collage, glisser-déposer. Chaque fichier part aussitôt sur la VM
     (POST /tools/upload, par morceaux : Cloudflare refuse plus de 100 Mo d'un coup) ; à l'envoi, son chemin est nommé en
     tête du message, comme une photo Telegram, et GPT web reçoit le fichier lui-même. */
  const FILE_LINE = /^\[[^\]\n]*enregistrée? ici : (\/[^\]\s]+)\][ \t]*\n*/;
  const IMG = /\.(png|jpe?g|gif|webp|avif|bmp)$/i;
  function splitFiles(text) {
    const files = []; let m;
    while ((m = FILE_LINE.exec(text))) { files.push(m[1]); text = text.slice(m[0].length); }
    return [text, files];
  }
  const rawUrl = (p) => '/tools/fs/raw?path=' + encodeURIComponent(p);
  function fileRow(paths) {
    const row = el('div', 'msg-files');
    for (const p of paths) {
      const name = p.split('/').pop(), a = el('a', IMG.test(name) ? 'att img' : 'att');
      a.href = rawUrl(p); a.target = '_blank'; a.rel = 'noopener'; a.title = name;
      if (IMG.test(name)) { const i = el('img'); i.src = rawUrl(p); i.alt = name; i.loading = 'lazy'; a.appendChild(i); }
      else a.appendChild(el('span', 'att-n', name));
      row.appendChild(a);
    }
    return row;
  }
  const CHUNK = 16 * 1024 * 1024, attached = [], box = $('attached');
  async function upload(item) {
    const f = item.file, id = Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, '0')).join('');
    let offset = 0, out = null;
    do {
      const q = new URLSearchParams({ id, name: item.name, offset, total: f.size });
      let r;
      for (let t = 0; ; t++) {          // coupure passagère : le même morceau est renvoyé (il se réécrit lui-même)
        try { r = await fetch('/tools/upload?' + q, { method: 'POST', credentials: 'same-origin', body: f.slice(offset, offset + CHUNK), signal: item.abort.signal }); break; }
        catch (e) { if (item.abort.signal.aborted || t >= 2) throw new Error('connexion perdue'); await new Promise((ok) => setTimeout(ok, 1000 * (t + 1))); }
      }
      out = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(out.error || (r.status === 401 ? 'session expirée' : 'erreur ' + r.status));
      offset += CHUNK;
      item.chip.style.setProperty('--p', Math.min(100, f.size ? offset / f.size * 100 : 100) + '%');
    } while (offset < f.size);
    item.path = out.path;
  }
  function detach(item) {
    const i = attached.indexOf(item); if (i >= 0) attached.splice(i, 1);
    item.abort.abort(); item.chip.remove(); if (item.url) URL.revokeObjectURL(item.url);
    box.hidden = !attached.length;
  }
  function addFiles(list) {
    for (const file of list) {
      const ext = (file.type.split('/')[1] || 'bin').replace('jpeg', 'jpg').replace(/\W.*/, '');
      // une capture collée s'appelle « image.png » : on la date
      const pasted = !file.name || /^image\.\w+$/.test(file.name);
      const stamp = new Date().toLocaleString('sv').replace(/[^0-9]+/g, '-');
      const item = { file, name: pasted ? `capture-${stamp}.${ext}` : file.name, abort: new AbortController(), path: null };
      const chip = item.chip = el('div', 'att loading');
      if (IMG.test(item.name)) { chip.classList.add('img'); const i = el('img'); i.alt = item.name; i.src = item.url = URL.createObjectURL(file); chip.appendChild(i); }
      else chip.appendChild(el('span', 'att-n', item.name));
      chip.title = item.name;
      const x = el('button', 'att-x', '×'); x.type = 'button'; x.setAttribute('aria-label', 'Retirer ' + item.name); x.onclick = () => { detach(item); input.focus(); };
      chip.appendChild(x); box.appendChild(chip); attached.push(item); box.hidden = false;
      item.done = upload(item).then(() => chip.classList.remove('loading'), (e) => {
        if (item.abort.signal.aborted) return;
        detach(item); showBanner(`« ${item.name} » n'a pas pu être envoyé : ${e.message}`);
      });
    }
    input.focus();
  }
  $('attach-btn').onclick = () => $('attach-file').click();
  $('attach-file').onchange = (e) => { addFiles([...e.target.files]); e.target.value = ''; };
  document.addEventListener('paste', (e) => {
    const files = [...(e.clipboardData?.files || [])];
    // un texte copié depuis Word ou Excel arrive aussi en image : dans ce cas, le texte seul est collé ;
    // en revanche, un fichier copié dans le Finder/Explorateur met juste son nom dans text/plain : on colle le fichier.
    const plain = (e.clipboardData?.getData('text/plain') || '').trim();
    const onlyNames = !!plain && plain === files.map((f) => f.name).filter(Boolean).join('\n');
    if (!files.length || (plain && !onlyNames) || $('chat').hidden) return;
    if (e.target !== $('input') && e.target.closest?.('input, textarea, [contenteditable], #tools-pane')) return;
    e.preventDefault(); addFiles(files);
  });
  let drags = 0;
  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes('Files') && !$('chat').hidden;
  const dropping = (on) => document.body.classList.toggle('dropping', on);
  addEventListener('dragenter', (e) => { if (hasFiles(e)) { drags++; dropping(true); } });
  addEventListener('dragleave', (e) => { if (hasFiles(e) && --drags <= 0) { drags = 0; dropping(false); } });
  addEventListener('dragover', (e) => { if (hasFiles(e)) e.preventDefault(); });
  addEventListener('drop', async (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault(); drags = 0; dropping(false);
    const items = [...e.dataTransfer.items].filter((i) => i.kind === 'file');
    const dirs = items.map((i) => i.webkitGetAsEntry?.()).filter((x) => x?.isDirectory).map((x) => x.name);
    if (dirs.length) showBanner('Un dossier ne peut pas être joint tel quel : compressez-le en .zip (' + dirs.join(', ') + ')');
    addFiles([...e.dataTransfer.files].filter((f) => !dirs.includes(f.name)));
  });

  /* Envoi */
  const input = $('input');
  function autogrow() { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, window.innerHeight * 0.4) + 'px'; }
  input.addEventListener('input', autogrow);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('composer').requestSubmit(); }
  });
  let sending = false;
  /* Citer (Monsieur 16/12) : surligner un passage d'une conversation → « Citer » ; ou ↩ sur un message. Les citations
     s'affichent au-dessus de la saisie et partent en tête du message, en citation Markdown (« > … »). */
  /* Monsieur 17/12 « chaque quote doit avoir sa reply » : une citation porte sa propre réponse (dictée au micro de
     la bulle de sélection ou de la citation, ou écrite dans la citation) ; le message part en paires « > citation »
     puis sa réponse, et le texte de la saisie à la fin. */
  const quotes = [];
  const MIC = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>';
  function renderQuotes() {
    const bar = $('quote-bar');
    bar.replaceChildren(...quotes.map((q, i) => {
      const d = el('div', 'qt' + (q.reply ? ' has-reply' : ''));
      const body = el('div', 'qt-body'); body.append(el('span', 'qt-t', q.text));
      const r = el('div', 'qt-r'); r.contentEditable = 'plaintext-only'; r.spellcheck = true;
      r.dataset.ph = 'Votre réponse à ce passage…'; r.textContent = q.reply || ''; r.hidden = !q.reply && !q.open;
      r.oninput = () => { q.reply = r.textContent; d.classList.toggle('has-reply', !!q.reply.trim()); };
      r.onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); input.focus(); } };
      body.append(r); d.append(body);
      if (q.reply) d.append(el('span', 'qt-badge', 'Avec réponse'));
      const m = el('button', 'qt-mic'); m.type = 'button'; m.innerHTML = MIC;
      m.title = 'Répondre à ce passage à la voix'; m.setAttribute('aria-label', m.title);
      m.onclick = () => replyByVoice(i);
      const x = el('button', 'qt-x', '×'); x.type = 'button'; x.setAttribute('aria-label', 'Retirer la citation');
      x.onclick = () => { quotes.splice(i, 1); renderQuotes(); input.focus(); };
      d.append(m, x); return d;
    }));
    bar.hidden = !quotes.length;
  }
  function addQuote(text) {
    const t = String(text || '').replace(/\n{3,}/g, '\n\n').trim().slice(0, 1500);
    if (!t) return -1;
    quotes.push({ text: t, reply: '' }); renderQuotes(); input.focus();
    return quotes.length - 1;
  }
  // la dictée s'écrit dans la réponse de la citation, en direct ; ✓ / Entrée la garde, ✕ / Échap la retire
  function replyByVoice(i) {
    const q = quotes[i]; if (!q || !window.walterDictateTo) return;
    q.open = true; renderQuotes();
    const node = () => $('quote-bar').children[quotes.indexOf(q)];
    node()?.classList.add('dictating');
    window.walterDictateTo({
      get: () => q.reply || '',
      set: (v) => {
        q.reply = v; const d = node(); if (!d) return;
        const r = d.querySelector('.qt-r'); r.hidden = false; r.textContent = v;
        d.classList.toggle('has-reply', !!v.trim());
      },
      done: () => { q.open = false; q.reply = (q.reply || '').trim(); renderQuotes(); },
    });
  }
  window.walterQuote = addQuote;
  const quoteText = () => quotes.length ? quotes.map((q) => q.text.split('\n').map((l) => '> ' + l).join('\n')
    + (q.reply && q.reply.trim() ? '\n\n' + q.reply.trim() : '')).join('\n\n') + '\n\n' : '';
  // bulle de sélection : « Citer » et le micro (citer puis répondre à la voix, aussi ⌘D / Ctrl+D)
  const pop = el('div', 'quote-pop'); pop.hidden = true;
  const popQ = el('button', 'qp-quote'); popQ.type = 'button'; popQ.innerHTML = '<span aria-hidden="true">❝</span> Citer';
  const popM = el('button', 'qp-mic'); popM.type = 'button'; popM.innerHTML = MIC;
  popM.title = 'Citer et répondre à la voix (⌘D)'; popM.setAttribute('aria-label', popM.title);
  pop.append(popQ, popM); document.body.appendChild(pop);
  let popText = '';
  const hidePop = () => { pop.hidden = true; popText = ''; };
  function placePop() {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) { hidePop(); return; }
    const r = sel.getRangeAt(0), host = (n) => (n && (n.nodeType === 1 ? n : n.parentElement))?.closest('#thread .msg .bubble');
    if (!host(r.startContainer) || !host(r.endContainer)) { hidePop(); return; }
    popText = sel.toString().trim(); if (!popText) { hidePop(); return; }
    const box = r.getBoundingClientRect();
    pop.hidden = false;
    const w = pop.offsetWidth;
    pop.style.left = Math.round(Math.max(8, Math.min(innerWidth - w - 8, box.left + box.width / 2 - w / 2))) + 'px';
    pop.style.top = Math.round(box.top > 52 ? box.top - 44 : box.bottom + 8) + 'px';
  }
  let popT = 0;
  document.addEventListener('selectionchange', () => { clearTimeout(popT); popT = setTimeout(placePop, 180); });
  msgs.addEventListener('scroll', hidePop, { passive: true });
  pop.addEventListener('pointerdown', (e) => e.preventDefault());       // la sélection reste le temps du clic
  const takeSel = () => { const t = popText; hidePop(); window.getSelection()?.removeAllRanges(); return addQuote(t); };
  popQ.addEventListener('click', () => takeSel());
  const quoteAndSpeak = () => { const i = takeSel(); if (i >= 0) replyByVoice(i); };
  popM.addEventListener('click', quoteAndSpeak);
  document.addEventListener('keydown', (e) => {
    if (pop.hidden || !popText || e.key.toLowerCase() !== 'd' || !(e.metaKey || e.ctrlKey) || e.shiftKey || e.altKey) return;
    if ($('composer').dataset.dict && $('composer').dataset.dict !== 'idle') return;
    e.preventDefault(); e.stopPropagation(); quoteAndSpeak();
  }, true);
  let draft = null;
  function flyUser(text, steer) {
    if (S.pendingUser) S.pendingUser.remove();
    const [m, b] = bubble('user', null, 'pending' + (steer ? ' steer' : ''));
    const [words, files] = splitFiles(text);
    userText(b, words);
    if (files.length) { m.classList.add('has-files'); m.prepend(fileRow(files)); b.hidden = !words; }
    const box = $('composer').getBoundingClientRect();
    withScroll(() => {
      if (thread.lastChild === $('working')) thread.insertBefore(m, $('working')); else thread.appendChild(m);
    }, true);
    toBottom();
    // départ : là où est la saisie (FLIP), arrivée : sa place dans le fil
    const r = b.getBoundingClientRect();
    const dy = Math.max(0, box.top + box.height / 2 - (r.top + r.height / 2));
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches && dy > 0) {
      b.animate([{ transform: `translateY(${Math.min(dy, 260)}px) scale(.94)`, opacity: 0.35 },
        { transform: 'translateY(-3px) scale(1.01)', opacity: 1, offset: 0.75 }, { transform: 'none', opacity: 1 }],
      { duration: 420, easing: 'cubic-bezier(.2,.9,.25,1)' });
    }
    S.pendingUser = m;
  }
  $('composer').addEventListener('submit', async (e) => {
    e.preventDefault();
    let text = input.value.trim();
    if ((!text && !attached.length) || sending) return;
    // GPT web (Monsieur 29/11) : le message part tel quel à ChatGPT ; jamais en pilotage d'un tour en cours
    // Opus (Monsieur 16/12) et Obliterated (24/12) : W.Alter répond sur ce modèle ; il pilote un tour en cours comme Auto
    const route = ['gpt-web', 'dot', 'opus', 'obliterated'].includes(document.body.dataset.route) ? document.body.dataset.route : null;
    const relay = route === 'gpt-web' || route === 'dot';
    // Dot (17/12) : un fichier seul part aussi, comme depuis sa page
    if (route === 'gpt-web' && !splitFiles(text)[0].trim()) { showBanner('GPT web : ajoutez quelques mots avec le fichier'); return; }
    sending = true; $('send').disabled = true;
    try {
      const sent = [...attached];
      await Promise.all(sent.map((i) => i.done));
      const ready = sent.filter((i) => i.path && attached.includes(i));
      if (ready.length < sent.length) return;      // un envoi a échoué ou a été retiré : Monsieur relit avant d'envoyer
      text = input.value.trim();
      text = ready.map((i) => `[Fichier joint par Monsieur dans le Portal, enregistré ici : ${i.path}]\n`).join('') + (ready.length && text ? '\n' : '') + quoteText() + text;
      let created = false;
      if (!S.sid) {
        const r = await api({ op: 'session.open', interface: 'web', conversation: convId(), principal: { kind: 'owner', id: 'owner' } });
        S.sid = r.session_id; created = true;
        S.sessions.unshift({ session_id: r.session_id, title: r.title || '', busy: false });
        if (!EMBED) try { localStorage.setItem('walter.last', S.sid); } catch (x) { /* ok */ }
        history.replaceState(null, '', '#/c/' + S.sid);
        $('welcome').hidden = true; renderSessions(); openEs(S.sid);
      }
      const op = S.busy && !created && !relay ? 'turn.steer' : 'turn.submit';
      if (op === 'turn.submit') orbAwait();
      // Monsieur 17/12 « une animation fluide lorsque le message est envoyé » : la bulle part de la saisie tout de
      // suite (glisse et grandit à sa place), la saisie se vide ; le message reçu de l'engine prend sa place sans saut.
      draft = input.value; flyUser(text, op === 'turn.steer'); input.value = ''; autogrow();
      await api({ op, session_id: S.sid, message: { text }, idempotency_key: uuid(), ...(route ? { route } : {}) });
      draft = null; ready.forEach(detach); quotes.length = 0; renderQuotes();
      if (op === 'turn.submit') setBusy(true);
    } catch (err) {
      fail(err);
      if (S.pendingUser) { S.pendingUser.remove(); S.pendingUser = null; }
      if (draft != null && !input.value) { input.value = draft; autogrow(); }
      draft = null;
    }
    finally { sending = false; $('send').disabled = false; input.focus(); }
  });
  $('stop').onclick = async () => {
    try { await api({ op: 'turn.cancel', session_id: S.sid, reason: 'owner' }); } catch (e) { fail(e); }
  };

  /* Dictée (Monsieur 12/12, « à la Claude ») : l'onde de la voix dans une partie de la barre, le texte s'écrit en direct
     dans la saisie (poste stt_live du Router, par l'engine : /stt/live). Une dictée s'AJOUTE toujours à la suite de ce
     qui est déjà écrit, jamais à la place ; ✕ retire seulement ce que cette dictée a écrit ; rien ne part sans Monsieur.
     Filet : si le direct tombe, l'enregistrement complet (gardé en mémoire) est transcrit d'un coup (POST /stt). */
  (() => {
    const form = $('composer'), wave = $('dict-wave'), stateEl = $('dict-state');
    const RATE = 16000, CHUNK = 1600;      // 100 ms de PCM16 mono
    const WORKLET = `class P extends AudioWorkletProcessor{constructor(o){super();this.r=sampleRate/${RATE};this.t=0;this.acc=0;this.n=0;this.buf=new Int16Array(${CHUNK});this.i=0}
      process(ins){const c=ins[0]&&ins[0][0];if(!c)return true;for(let k=0;k<c.length;k++){this.acc+=c[k];this.n++;this.t+=1;if(this.t>=this.r){this.t-=this.r;
      const v=Math.max(-1,Math.min(1,this.acc/this.n));this.acc=0;this.n=0;this.buf[this.i++]=v<0?v*32768:v*32767;
      if(this.i===${CHUNK}){this.port.postMessage(this.buf.buffer,[this.buf.buffer]);this.buf=new Int16Array(${CHUNK});this.i=0}}}return true}}
      registerProcessor('walter-pcm',P)`;
    let st = 'idle', stream = null, actx = null, an = null, node = null, ws = null, live = false, failed = false;
    let orig = '', base = '', committed = '', interim = '', pcm = [], t0 = 0, raf = 0, amp = 0, phase = 0, last = 0, settle = null;
    const join = (a, b) => { b = (b || '').trim(); if (!a) return b; if (!b) return a; return a + (/[\s(«"'’-]$/.test(a) ? '' : ' ') + b; };
    // Monsieur 17/12 « ça manque de fluidité » : le texte reçu n'apparaît plus par blocs, il s'écrit en continu
    // (rattrape le texte du service en ~0,2 s) ; une correction du service efface seulement la fin qui change.
    let target = '', typeRaf = 0, sink = null;     // sink : la réponse d'une citation (Monsieur 17/12), sinon la saisie
    function put(v) {
      if (sink) { sink.set(v); return; }
      input.value = v; autogrow(); input.scrollTop = input.scrollHeight;
      input.setSelectionRange(v.length, v.length);
    }
    function type() {
      typeRaf = 0;
      const cur = sink ? sink.get() : input.value;
      let i = 0; while (i < cur.length && i < target.length && cur[i] === target[i]) i++;
      const rest = target.length - i;
      const next = target.slice(0, i + (rest > 0 ? Math.max(1, Math.ceil(rest / 10)) : 0));
      if (next !== cur) put(next);
      if (next !== target) typeRaf = requestAnimationFrame(type);
    }
    function show(instant) {
      const said = join(committed, interim);
      target = base + (base && said && !/\s$/.test(base) ? ' ' : '') + said;
      if (instant || st === 'idle' || matchMedia('(prefers-reduced-motion: reduce)').matches) {
        if (typeRaf) cancelAnimationFrame(typeRaf); typeRaf = 0; put(target); return;
      }
      if (!typeRaf) typeRaf = requestAnimationFrame(type);
    }
    function mode(s) {
      st = s; form.dataset.dict = s; form.classList.toggle('dictating', s !== 'idle');
      $('dictation').hidden = s === 'idle'; $('mic').hidden = s !== 'idle';
      $('dict-cancel').hidden = $('dict-ok').hidden = s === 'idle';
      $('dict-ok').disabled = s === 'finishing';
      stateEl.textContent = s === 'finishing' && failed ? 'Transcription…' : '';
      wave.hidden = s === 'finishing' && failed;
      input.readOnly = s !== 'idle';
      input.placeholder = s === 'idle' ? 'Écrivez à W.Alter…' : 'Parlez, le texte s’écrit ici…';
    }
    function release() {
      if (raf) cancelAnimationFrame(raf); raf = 0;
      try { node?.port.close(); node?.disconnect(); } catch (e) { /* déjà fermé */ }
      stream?.getTracks().forEach((t) => t.stop()); stream = null;
      actx?.close().catch(() => {}); actx = null; an = null; node = null;
    }
    function closeWs() { const w = ws; ws = null; if (w) { w.onmessage = w.onclose = w.onerror = null; try { w.close(); } catch (e) { /* ok */ } } }
    /* Monsieur 16/12 : plus de points ni de chrono ; trois lignes souples qui ondulent et s'amplifient avec le volume
       (montée vive, retombée douce), effilées aux deux bouts, presque plates dans le silence. */
    function draw(now) {
      raf = requestAnimationFrame(draw);
      let lvl = 0;
      if (an && st === 'rec') {
        const buf = new Uint8Array(an.fftSize); an.getByteTimeDomainData(buf);
        let sum = 0; for (const v of buf) { const x = (v - 128) / 128; sum += x * x; }
        lvl = Math.min(1, Math.sqrt(sum / buf.length) * 5);
      }
      const dt = Math.min(64, now - (last || now)); last = now;
      amp += (lvl - amp) * (1 - Math.exp(-dt / (lvl > amp ? 70 : 260)));
      phase += dt * (0.0035 + amp * 0.006);
      const dpr = devicePixelRatio || 1, w = Math.round(wave.clientWidth * dpr), h = Math.round(wave.clientHeight * dpr);
      if (!w || !h) return;
      if (wave.width !== w || wave.height !== h) { wave.width = w; wave.height = h; }
      const g = wave.getContext('2d'), mid = h / 2, a = Math.max(0.05, amp) * (mid - 2 * dpr);
      g.clearRect(0, 0, w, h); g.strokeStyle = getComputedStyle(form).getPropertyValue('--fg').trim() || '#ececec';
      g.lineCap = 'round'; g.lineJoin = 'round';
      [[1, 1.6, 0, 0.95, 1.7], [0.7, 2.3, 1.9, 0.5, 1.3], [0.45, 3.1, 4.2, 0.3, 1.1]].forEach(([k, f, ph, al, lw]) => {
        g.globalAlpha = al; g.lineWidth = lw * dpr; g.beginPath();
        for (let x = 0; x <= w; x += 2 * dpr) {
          const u = x / w, env = Math.sin(Math.PI * u) ** 2;
          const y = mid + a * k * env * Math.sin(u * f * Math.PI * 2 + phase * (1 + k * 0.4) + ph);
          if (x) g.lineTo(x, y); else g.moveTo(x, y);
        }
        g.stroke();
      });
      g.globalAlpha = 1;
    }
    function openLive() {
      const w = ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/stt/live');
      w.binaryType = 'arraybuffer';
      w.onmessage = (e) => {
        if (w !== ws) return;
        let ev; try { ev = JSON.parse(e.data); } catch (x) { return; }
        if (ev.type === 'session.ready') { live = true; for (const b of pcm) w.send(b); }     // ce qui a été dit avant
        else if (ev.type === 'transcript.in') {
          if (ev.interim) interim = ev.text || '';
          else { committed = join(committed, ev.text); interim = ''; settle?.(); }
          if (st !== 'idle') show();
        } else if (ev.type === 'generation.done' || ev.type === 'turn.done') { if (!interim) settle?.(); }
        else if (ev.type === 'error' && ev.fatal) { failed = true; closeWs(); settle?.(); }
      };
      w.onclose = w.onerror = () => { if (w !== ws) return; ws = null; if (st === 'rec' || st === 'finishing') failed = true; settle?.(); };
    }
    async function start(to) {
      if (st !== 'idle') return;
      sink = to && typeof to.set === 'function' ? to : null;
      const drop = () => { const t = sink; sink = null; t?.done?.(); };   // micro refusé : la citation se referme
      if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) {
        showBanner('La dictée demande une adresse sécurisée (https) : ouvrez portal.walter-ai.cloud'); return;
      }
      try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } }); }
      catch (e) { showBanner(e.name === 'NotAllowedError' ? 'Micro refusé : autorisez-le pour ce site dans le navigateur' : 'Micro indisponible : ' + (e.message || e.name)); drop(); return; }
      try {
        try { actx = new AudioContext({ sampleRate: RATE }); actx.createMediaStreamSource(stream); }
        catch (e) { actx?.close().catch(() => {}); actx = new AudioContext(); }        // Firefox : le worklet rééchantillonne
        const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }));
        await actx.audioWorklet.addModule(url); URL.revokeObjectURL(url);
        const src = actx.createMediaStreamSource(stream);
        an = actx.createAnalyser(); an.fftSize = 1024; src.connect(an);
        node = new AudioWorkletNode(actx, 'walter-pcm'); src.connect(node);
        node.port.onmessage = (e) => { if (st !== 'rec') return; pcm.push(e.data); if (live && ws?.readyState === 1) ws.send(e.data); };
        if (actx.state === 'suspended') await actx.resume();
      } catch (e) { release(); showBanner('Micro indisponible : ' + (e.message || e.name)); drop(); return; }
      // ce qui est déjà écrit reste tel quel : la dictée s'écrit à la suite
      orig = sink ? sink.get() : input.value; base = orig.replace(/\s+$/, ''); committed = interim = ''; pcm = []; live = failed = false; amp = phase = last = 0;
      t0 = performance.now(); mode('rec'); raf = requestAnimationFrame(draw);
      openLive();
    }
    function wav(chunks) {
      const n = chunks.reduce((a, b) => a + b.byteLength, 0), out = new DataView(new ArrayBuffer(44 + n));
      const str = (o, s) => [...s].forEach((c, i) => out.setUint8(o + i, c.charCodeAt(0)));
      str(0, 'RIFF'); out.setUint32(4, 36 + n, true); str(8, 'WAVEfmt '); out.setUint32(16, 16, true); out.setUint16(20, 1, true);
      out.setUint16(22, 1, true); out.setUint32(24, RATE, true); out.setUint32(28, RATE * 2, true); out.setUint16(32, 2, true);
      out.setUint16(34, 16, true); str(36, 'data'); out.setUint32(40, n, true);
      let o = 44; for (const c of chunks) { new Uint8Array(out.buffer, o, c.byteLength).set(new Uint8Array(c)); o += c.byteLength; }
      return new Blob([out.buffer], { type: 'audio/wav' });
    }
    async function finish() {
      if (st !== 'rec') return;
      const spoke = performance.now() - t0 > 500;
      mode('finishing'); release();
      if (!failed && ws && live) {
        // le texte final arrive ~0,3 s après la fin de l'audio ; au plus 3 s d'attente
        await new Promise((ok) => { settle = ok; try { ws.send(JSON.stringify({ type: 'audio.end' })); } catch (e) { ok(); } setTimeout(ok, 3000); });
        settle = null;
      }
      if (ws) { try { ws.send(JSON.stringify({ type: 'session.end' })); } catch (e) { /* ok */ } }
      closeWs();
      if ((failed || !live) && spoke && pcm.length) {
        mode('finishing');
        try {
          const r = await fetch('/stt', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'audio/wav' }, body: wav(pcm) });
          const out = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error(out.error?.message || (r.status === 401 ? 'session expirée' : 'erreur ' + r.status));
          committed = (out.text || '').trim(); interim = '';
          if (!committed) showBanner('Aucune parole entendue');
        } catch (e) { showBanner('Transcription impossible : ' + e.message); }
      }
      committed = join(committed, interim); interim = ''; show(true);
      const to = sink; sink = null;
      pcm = []; mode('idle'); input.focus(); input.setSelectionRange(input.value.length, input.value.length);
      to?.done?.();
    }
    function cancel() {
      if (st === 'idle') return;
      settle?.(); settle = null; closeWs(); release();
      if (typeRaf) cancelAnimationFrame(typeRaf); typeRaf = 0;
      committed = interim = '';
      if (sink) { sink.set(orig); sink.done?.(); sink = null; } else input.value = orig;
      pcm = []; mode('idle'); autogrow(); input.focus();
    }
    $('mic').onclick = () => start();
    window.walterDictateTo = (to) => start(to);
    $('dict-ok').onclick = finish;
    $('dict-cancel').onclick = cancel;
    document.addEventListener('keydown', (e) => {
      if (st === 'idle' || e.isComposing) return;
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); cancel(); }
      else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); if (!e.shiftKey) finish(); }
    }, true);
    form.addEventListener('submit', (e) => { if (st !== 'idle') { e.preventDefault(); e.stopImmediatePropagation(); } }, true);
    addEventListener('pagehide', () => { if (st === 'rec') cancel(); });
  })();

  /* Code : copier */
  thread.addEventListener('click', async (e) => {
    const b = e.target.closest('button.copy'); if (!b) return;
    const code = b.closest('.codeblock').querySelector('code').textContent;
    try { await navigator.clipboard.writeText(code); b.textContent = 'Copié'; }
    catch (x) {
      const ta = el('textarea'); ta.value = code; document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); b.textContent = 'Copié'; } catch (y) { b.textContent = 'Échec'; }
      ta.remove();
    }
    setTimeout(() => { b.textContent = 'Copier'; }, 1500);
  });

  /* Navigation */
  function showChat() { $('chat').hidden = false; $('panel-view').hidden = true; $('panel-frame').removeAttribute('src'); renderPanels(); }
  function openPanel(p) {
    ++S.opening; closeEs(); S.panel = p.id; S.sid = null;
    $('chat').hidden = true; $('panel-view').hidden = false; $('panel-view').dataset.panel = p.id; $('panel-frame').src = p.path;
    $('title').textContent = p.title || p.label; $('busy-dot').hidden = true; renderSessions(); renderPanels();
  }
  function renderPanels() {
    const ul = $('panels'); ul.textContent = '';
    for (const p of S.config.panels || []) {
      const li = el('li', S.panel === p.id ? 'active' : ''); li.dataset.id = p.id; li.appendChild(el('span', 't', p.label));
      li.onclick = () => { go('#/p/' + p.id); closeDrawer(); }; ul.appendChild(li);
    }
  }
  function renderLinks() {
    const box = $('links'); box.textContent = ''; let sec = null;
    for (const l of S.config.links || []) {
      if (l.section !== sec) { sec = l.section; if (l.section_label) box.appendChild(el('div', 'link-sec', l.section_label)); }
      const a = el('a', 'link'); a.href = safeUrl(l.url); a.target = '_blank'; a.rel = 'noopener noreferrer';
      a.appendChild(document.createTextNode(l.label || l.id));
      if (l.description) a.appendChild(el('small', null, l.description));
      box.appendChild(a);
    }
  }
  const go = (h) => { if (location.hash === h) route(); else location.hash = h; };
  // pour le menu des conversations et la fenêtre de droite (tools.js)
  // Dot (Monsieur 14/12) : son salon Dot vit dans UNE conversation du Portal ; la choisir y mène, sinon une nouvelle
  const openDot = async () => {
    try {
      const r = await api({ op: 'dot.session' });
      if (r.session_id) { S.dot.sid = r.session_id; if (r.session_id !== S.sid) go('#/c/' + r.session_id); else reflectDot(); return; }
    } catch (e) { /* une nouvelle conversation fera l'affaire */ }
    if (S.sid) newDraft();
  };
  window.walterChat = { refresh: () => refreshSessions(), rename: (s) => rename(s), open: (sid) => go('#/c/' + sid),
    current: () => S.sid, sessions: () => S.sessions, fresh: () => newDraft(), openDot };
  function route() {
    const h = location.hash;
    let m;
    if ((m = /^#\/c\/(.+)$/.exec(h))) { const sid = decodeURIComponent(m[1]); if (sid !== S.sid || S.panel) openSession(sid); }
    else if ((m = /^#\/p\/(.+)$/.exec(h))) { const p = (S.config.panels || []).find((x) => x.id === decodeURIComponent(m[1])); if (p) openPanel(p); else newDraft(); }
    else if (S.sid || S.panel) newDraft();
  }
  window.addEventListener('hashchange', route);
  $('new-chat').onclick = () => { newDraft(); closeDrawer(); };
  const closeDrawer = () => { document.body.classList.remove('drawer'); $('scrim').hidden = true; };
  $('menu-btn').onclick = () => { document.body.classList.add('drawer'); $('scrim').hidden = false; };
  $('scrim').onclick = closeDrawer;

  /* Démarrage */
  (async function init() {
    try {
      const r = await fetch('/ui/config', { credentials: 'same-origin' });
      if (r.status === 401) showBanner('Session expirée — rechargez la page', true);
      else if (r.ok) Object.assign(S.config, await r.json());
    } catch (e) { /* valeurs par défaut */ }
    const c = S.config;
    document.title = c.name || 'W.Alter';
    $('brand').textContent = c.name || 'W.Alter'; $('welcome-name').textContent = c.name || 'W.Alter';
    $('welcome-tag').textContent = c.tagline || 'Bonjour Monsieur. Que puis-je faire pour vous ?';
    renderPanels(); renderLinks();
    await refreshSessions(); refreshApprovals();
    if (!EMBED && !/^#\/[cp]\//.test(location.hash)) {
      let last = null; try { last = localStorage.getItem('walter.last'); } catch (e) { /* ok */ }
      if (last && S.sessions.some((s) => s.session_id === last)) { history.replaceState(null, '', '#/c/' + last); }
    }
    if (location.hash) route(); else newDraft();
    dotStatus();
    setInterval(() => { if (!document.hidden) { refreshSessions(); refreshApprovals(); dotStatus(); } }, 15000);
    window.addEventListener('focus', dotStatus);
    document.addEventListener('visibilitychange', () => { if (!document.hidden && S.sid && !S.es) openEs(S.sid); });
  })();
}
