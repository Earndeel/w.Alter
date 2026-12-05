// W.Alter — interface web du Walter Engine. JS pur, sans dépendance.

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

export function inline(src) {
  const stash = [];
  const put = (h) => '\u0000' + (stash.push(h) - 1) + '\u0000';
  let s = String(src).replace(/`([^`\n]+)`/g, (m, c) => put('<code>' + esc(c) + '</code>'));
  // images served by the engine only (/files/…): a GPT web answer shows its pictures in place, never a hot-link
  s = s.replace(/!\[([^\]\n]*)\]\((\/files\/[A-Za-z0-9]+\/[\w.%-]+)\)/g, (m, alt, url) =>
    put('<a class="md-img" href="' + url + '" target="_blank" rel="noopener"><img src="' + url + '" alt="' + esc(alt) + '" loading="lazy"></a>'));
  s = esc(s);
  s = s.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (m, label, url) =>
    put('<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + emph(label) + '</a>'));
  s = s.replace(/(^|[\s(])(https?:\/\/[^\s<]*[^\s<.,;:!?)\]])/g, (m, pre, url) =>
    pre + put('<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + url + '</a>'));
  s = emph(s);
  for (let i = 0; i < 5 && s.indexOf('\u0000') >= 0; i++)
    s = s.replace(/\u0000(\d+)\u0000/g, (m, n) => stash[+n]);
  return s;
}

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
    live: null, liveText: '', liveRaf: 0, think: null, thinkText: '', thinkRaf: 0, panel: null, opening: 0,
  };
  const EVENT_TYPES = ['turn.started', 'turn.ended', 'message.user', 'message.delta', 'message.live', 'reasoning.delta', 'message.assistant',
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

  /* Scroll */
  const msgs = $('messages'), thread = $('thread');
  const nearBottom = () => msgs.scrollHeight - msgs.scrollTop - msgs.clientHeight < 120;
  const toBottom = () => { msgs.scrollTop = msgs.scrollHeight; };
  function withScroll(fn) { const stick = nearBottom(); fn(); if (stick) toBottom(); }

  /* Rendu des événements */
  function bubble(role, html, cls) {
    const m = el('div', 'msg ' + role + (cls ? ' ' + cls : ''));
    const b = el('div', 'bubble');
    if (html != null) b.innerHTML = html; // html toujours issu de renderMarkdown/esc
    m.appendChild(b);
    return [m, b];
  }
  // A frozen ChatGPT reply (GPT web): its own page in an inert frame (sandbox without scripts; the engine also serves
  // it with a CSP sandbox), as tall as its content, followed as it lays out (fonts, images). The Portal makes it
  // interactive from outside (owner 2026-11-29, « la carte n'est pas interactive… quand je clique sur les images elles
  // grossissent pas »): images open in a viewer, each map becomes a real map with its places, each citation pill
  // lists its sources. The page itself never runs code; what it carries (places, sources) is read as text.
  function richFrame(url, onReady) {
    const wrap = el('div', 'rich-wrap');
    const f = document.createElement('iframe');
    f.className = 'rich-frame'; f.loading = 'lazy'; f.title = 'Réponse de ChatGPT';
    f.setAttribute('sandbox', 'allow-same-origin allow-popups allow-popups-to-escape-sandbox');
    f.src = url;
    wrap.appendChild(f);
    f.addEventListener('load', () => {
      let doc; try { doc = f.contentDocument; } catch (e) { return; }
      if (!doc || !doc.documentElement) return;
      const maps = [];
      const place = () => maps.forEach(m => m.place());
      const fit = () => { const h = Math.ceil(doc.documentElement.scrollHeight); if (h && Math.abs(h - f.offsetHeight) > 1) f.style.height = h + 'px'; place(); };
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
      const a = stack.find(n => n.closest && n.closest('a[href]'));
      const pic = stack.find(isPic);
      // a link above the image keeps its link (a card's title), an image alone or under an overlay opens the viewer
      if (pic && (!a || a === pic || a.contains(pic) || !a.closest('a[href]').textContent.trim())) return { pic };
      return {};
    };
    doc.addEventListener('click', (e) => {
      const u = under(e);
      if (u.pill) {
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
    let raf = 0, last = null;
    doc.addEventListener('mousemove', (e) => {
      last = e; if (raf) return;
      raf = requestAnimationFrame(() => { raf = 0; const u = under(last); doc.documentElement.style.cursor = u.pill ? 'pointer' : u.pic ? 'zoom-in' : ''; });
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
    const fr = frame.getBoundingClientRect(), r = boxOf(pill);
    const w = SRC.offsetWidth, h = SRC.offsetHeight;
    let top = fr.top + r.bottom + 6; if (top + h > window.innerHeight - 8) top = Math.max(8, fr.top + r.top - h - 6);
    SRC.style.top = top + 'px';
    SRC.style.left = Math.min(Math.max(8, fr.left + r.left), window.innerWidth - w - 8) + 'px';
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
    const ok = el('button', 'btn primary sm', 'Autoriser une fois'); ok.type = 'button';
    const no = el('button', 'btn danger sm', 'Refuser'); no.type = 'button';
    const answer = async (dec) => {
      ok.disabled = no.disabled = true;
      try { await api({ op: 'approval.answer', request_id: ev.request_id, decision: dec }); }
      catch (e) { ok.disabled = no.disabled = false; fail(e); }
    };
    ok.onclick = () => answer('allow_once'); no.onclick = () => answer('deny');
    acts.append(ok, no); body.appendChild(acts); c.appendChild(body);
    return { c, acts, body };
  }
  function safeUrl(u) {
    try { const x = new URL(u, location.href); return (x.origin === location.origin || /^https?:$/.test(x.protocol)) ? x.href : '#'; } catch (e) { return '#'; }
  }

  function dropLive() {
    if (S.live) { S.live.remove(); S.live = null; S.liveText = ''; }
    if (S.think) { S.think.remove(); S.think = null; S.thinkText = ''; }
  }
  // Réflexion du modèle (résumé fourni par le fournisseur), un bloc par pas, avant ses appels (28/11/2026)
  function thinkBlock(md, step) {
    const t = el('div', 'think');
    if (step != null) t.dataset.step = step;
    const b = el('div', 'think-body'); b.innerHTML = renderMarkdown(md || '');
    t.appendChild(b); return t;
  }
  function setBusy(b) {
    S.busy = b;
    $('working').hidden = !b; $('stop').hidden = !b; $('busy-dot').hidden = !b;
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
      case 'turn.started': if (live) setBusy(true); break;
      case 'turn.ended': {
        if (live) setBusy(false);
        if (ENDLABEL[ev.status]) parent.appendChild(el('div', 'endnote', ENDLABEL[ev.status] + (ev.reason ? ' (' + ev.reason + ')' : '')));
        break;
      }
      case 'message.user': {
        const [m, b] = bubble('user', null, ev.source === 'steer' ? 'steer' : '');
        b.textContent = ev.text || '';
        if (ev.route) m.dataset.route = ev.route;
        parent.appendChild(m); break;
      }
      case 'message.delta': {
        if (!live || !S.busy) break; // deltas rejoués hors tour : ignorés
        if (!S.live) { const [m, b] = bubble('assistant', ''); b.classList.add('live'); parent.appendChild(m); S.live = m; S.liveText = ''; }
        S.liveText += ev.text || '';
        if (!S.liveRaf) S.liveRaf = requestAnimationFrame(() => {
          S.liveRaf = 0;
          if (S.live) withScroll(() => { S.live.firstChild.innerHTML = renderMarkdown(S.liveText); });
        });
        break;
      }
      case 'message.live': {   // GPT web: the reply as ChatGPT writes it, whole each time (owner 2026-11-29)
        if (!live || !S.busy) break;
        if (!S.live) { const [m, b] = bubble('assistant', ''); b.classList.add('live'); m.classList.add('via-web'); parent.appendChild(m); S.live = m; }
        S.liveText = ev.text || ''; S.liveProg = ev.progress || '';
        if (!S.liveRaf) S.liveRaf = requestAnimationFrame(() => {
          S.liveRaf = 0;
          if (S.live) withScroll(() => {
            S.live.firstChild.innerHTML = S.liveText ? renderMarkdown(S.liveText)
              : '<span class="live-prog">' + esc(S.liveProg || 'Réflexion…') + '</span>';
          });
        });
        break;
      }
      case 'reasoning.delta': {
        if (!live || !S.busy) break;
        if (!S.think) { S.think = thinkBlock(''); S.think.classList.add('live'); parent.appendChild(S.think); S.thinkText = ''; }
        S.thinkText += ev.text || '';
        if (!S.thinkRaf) S.thinkRaf = requestAnimationFrame(() => {
          S.thinkRaf = 0;
          if (S.think) withScroll(() => { S.think.firstChild.innerHTML = renderMarkdown(S.thinkText); });
        });
        break;
      }
      case 'message.assistant': {
        // GPT web: the written reply stays until its frozen page has laid out, then gives way (no blank flash)
        const prev = live && ev.rich_url && S.live ? S.live : null;
        if (prev) S.live = null;
        if (live) dropLive();
        if (ev.reasoning && ev.reasoning.trim()) parent.appendChild(thinkBlock(ev.reasoning, ev.step));
        if (ev.rich_url && /^\/files\/[0-9a-f]+\/[\w.-]+$/.test(ev.rich_url)) {   // GPT web: the reply as ChatGPT shows it
          const [m, b] = bubble('assistant', null, 'via-web rich');
          if (ev.model) b.title = ev.model;
          if (prev) { prev.firstChild.classList.remove('live'); m.classList.add('rich-pending'); }
          b.appendChild(richFrame(ev.rich_url, () => { m.classList.remove('rich-pending'); if (prev) withScroll(() => prev.remove()); }));
          if (prev) prev.after(m); else parent.appendChild(m);
        } else if (ev.text && ev.text.trim()) {
          const [m, b] = bubble('assistant', renderMarkdown(ev.text));
          if (ev.model) b.title = ev.model;
          if (ev.step != null) m.dataset.step = ev.step;
          if (ev.via === 'gpt-web') m.classList.add('via-web');
          parent.appendChild(m);
        }
        break;
      }
      case 'tool.called': {
        const t = toolCard(ev); S.tools.set(ev.call_id, t);
        if (ev.step != null) t.d.dataset.step = ev.step;
        if (ev.nested) t.d.classList.add('nested');
        parent.appendChild(t.d); break;
      }
      case 'tool.result': {
        const t = S.tools.get(ev.call_id);
        if (t) finishTool(t, ev.ok !== false, ev.preview);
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
        const c = el('div', 'card deliv'); const a = el('a');
        a.href = safeUrl(ev.url || '#'); a.target = '_blank'; a.rel = 'noopener noreferrer';
        a.append(el('span', null, '📎'), el('span', null, ev.title || ev.path || 'Livrable'));
        c.appendChild(a); parent.appendChild(c); break;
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
    withScroll(() => renderEvent(ev, thread, true));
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
      const li = el('li', s.session_id === S.sid && !S.panel ? 'active' : '');
      if (withAppr.has(s.session_id)) li.appendChild(el('span', 'd appr'));
      else if (s.busy) li.appendChild(el('span', 'd busy'));
      li.appendChild(el('span', 't', s.title || 'Nouvelle conversation'));
      const r = el('button', 'ren', '✎'); r.type = 'button'; r.title = 'Renommer'; r.setAttribute('aria-label', 'Renommer');
      r.onclick = (e) => { e.stopPropagation(); rename(s); };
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
    thread.textContent = ''; S.tools.clear(); S.approvals.clear(); S.live = null; S.liveText = '';
    S.lastSeq = 0; S.firstSeq = 0; const old = $('more'); if (old) old.remove();
  }
  function addMore() {
    const old = $('more'); if (old) old.remove();
    if (S.firstSeq > 1) {
      const b = el('button', 'btn sm', 'Charger les messages précédents'); b.id = 'more'; b.type = 'button';
      b.onclick = loadOlder; msgs.insertBefore(b, thread);
    }
  }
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
    try { localStorage.setItem('walter.last', sid); } catch (e) { /* ok */ }
    const cur = S.sessions.find((x) => x.session_id === sid);
    $('title').textContent = cur?.title || 'Conversation'; renderSessions();
    try {
      const r = await api({ op: 'session.history', session_id: sid, limit: 200 });
      if (token !== S.opening) return;
      const evs = r.events || [];
      for (const ev of evs) { renderEvent(ev, thread, false); if (ev.seq != null && ev.seq > S.lastSeq) S.lastSeq = ev.seq; }
      S.lastSeq = Math.max(S.lastSeq, r.last_seq || 0); S.firstSeq = r.first_seq || 0;
      addMore();
      if (!evs.length) $('welcome').hidden = false;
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
    $('welcome').hidden = false; $('title').textContent = 'Nouvelle conversation'; renderSessions();
    if (location.hash) history.replaceState(null, '', location.pathname + location.search);
    $('input').focus();
  }
  const rid = () => { const a = 'abcdefghijklmnopqrstuvwxyz0123456789'; const b = crypto.getRandomValues(new Uint8Array(6)); return Array.from(b, (x) => a[x % 36]).join(''); };
  const convId = () => { const d = new Date(); const p = (n) => String(n).padStart(2, '0'); return 'c-' + d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '-' + rid(); };
  const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : 'k-' + Date.now() + '-' + rid());

  /* Envoi */
  const input = $('input');
  function autogrow() { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, window.innerHeight * 0.4) + 'px'; }
  input.addEventListener('input', autogrow);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('composer').requestSubmit(); }
  });
  let sending = false;
  $('composer').addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text || sending) return;
    sending = true; $('send').disabled = true;
    try {
      let created = false;
      if (!S.sid) {
        const r = await api({ op: 'session.open', interface: 'web', conversation: convId(), principal: { kind: 'owner', id: 'owner' } });
        S.sid = r.session_id; created = true;
        S.sessions.unshift({ session_id: r.session_id, title: r.title || '', busy: false });
        try { localStorage.setItem('walter.last', S.sid); } catch (x) { /* ok */ }
        history.replaceState(null, '', '#/c/' + S.sid);
        $('welcome').hidden = true; renderSessions(); openEs(S.sid);
      }
      // GPT web (Monsieur 29/11) : le message part tel quel à ChatGPT ; jamais en pilotage d'un tour en cours
      const route = document.body.dataset.route === 'gpt-web' ? 'gpt-web' : null;
      const op = S.busy && !created && !route ? 'turn.steer' : 'turn.submit';
      await api({ op, session_id: S.sid, message: { text }, idempotency_key: uuid(), ...(route ? { route } : {}) });
      input.value = ''; autogrow();
      if (op === 'turn.submit') setBusy(true);
    } catch (err) { fail(err); }
    finally { sending = false; $('send').disabled = false; input.focus(); }
  });
  $('stop').onclick = async () => {
    try { await api({ op: 'turn.cancel', session_id: S.sid, reason: 'owner' }); } catch (e) { fail(e); }
  };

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
    $('chat').hidden = true; $('panel-view').hidden = false; $('panel-frame').src = p.path;
    $('title').textContent = p.label; $('busy-dot').hidden = true; renderSessions(); renderPanels();
  }
  function renderPanels() {
    const ul = $('panels'); ul.textContent = '';
    for (const p of S.config.panels || []) {
      const li = el('li', S.panel === p.id ? 'active' : ''); li.appendChild(el('span', 't', p.label));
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
    if (!/^#\/[cp]\//.test(location.hash)) {
      let last = null; try { last = localStorage.getItem('walter.last'); } catch (e) { /* ok */ }
      if (last && S.sessions.some((s) => s.session_id === last)) { history.replaceState(null, '', '#/c/' + last); }
    }
    if (location.hash) route(); else newDraft();
    setInterval(() => { if (!document.hidden) { refreshSessions(); refreshApprovals(); } }, 15000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden && S.sid && !S.es) openEs(S.sid); });
  })();
}
