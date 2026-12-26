"""« Intelligence et coût » of the Portal overview: the same models priced three ways (owner, 2026-12-23).

- `openrouter`: AA's cost of one task at list price (OpenRouter mirrors it);
- `quota`: what the task takes from a subscription = monthly price / tasks the measured quota holds (yield_pareto);
- `kie`: the list cost scaled by Kie's token price over OpenRouter's (the Router's own rule, select.chat_route).
Each mode draws a chart and a table of the same rows; only models that mode really sells appear. Read-only."""
from __future__ import annotations

import html
import json
import math

from walter_router.analysis import catalog, select as sel, tiers
from walter_router.interface import portal_art as art

FLOOR = tiers.QUALITY_FLOOR - 5      # below: no use here, only noise on the chart
SHOWN = 10                           # table rows before « Voir les autres »
MODES = (("openrouter", "API OpenRouter"), ("quota", "Quota abonnement"), ("kie", "Kie.ai"))
SAYS = {"openrouter": "Prix catalogue : ce que coûte une tâche payée au token sur OpenRouter.",
        "quota": "Prix du forfait divisé par les tâches que son quota permet, d'après nos mesures, si le quota est utilisé en entier.",
        "kie": "Prix OpenRouter ramené au tarif au token de Kie (estimation)."}
PLANS = {"claude-pro": "Claude Pro", "codex": "ChatGPT Plus", "antigravity": "Google AI Pro"}
FAMILIES = (("claude", "Claude"), ("gpt", "GPT"), ("gemini", "Gemini"), ("other", "Autres"))
esc = html.escape


def _family(model_id: str) -> str:
    return next((f for f, _ in FAMILIES if model_id.startswith(f + "-")), "other")


def _offer(offers: list[dict], provider: str) -> dict | None:
    """The provider's cheapest chat offer: prices per million tokens, cached input included when published."""
    own = [o for o in offers if o["provider"] == provider and o["interface"] == "chat" and sel.blended(o)]
    if not own:
        return None
    o = min(own, key=sel.blended)
    pricing = o.get("pricing") if isinstance(o.get("pricing"), dict) else {}
    cached = pricing.get("Cached Input") if provider == "kie" else pricing.get("input_cache_read")
    try:
        cached = float(cached) * (1 if provider == "kie" else 1e6) if cached not in (None, "") else None
    except (TypeError, ValueError):
        cached = None
    return {"in": float(o["price_in_1m"]), "out": float(o["price_out_1m"]), "cached": cached, "blended": sel.blended(o)}


def build(bench: list[dict], offers: dict, quota: list[dict]) -> dict[str, list[dict]]:
    """{mode: rows best first}, each row with `cost` ($ per AA task) and `best` (nothing smarter is cheaper)."""
    out: dict[str, list[dict]] = {m: [] for m, _ in MODES}
    listed: dict[tuple, dict] = {}
    for b in sorted(bench, key=lambda b: -float(b["score"])):
        key = (b["model_id"], b["variant"] or "")
        if key in listed or not b["cost"] or float(b["cost"]) <= 0:
            continue
        listed[key] = row = {"model_id": key[0], "variant": key[1], "name": b["display_name"], "score": float(b["score"])}
        api, kie = (_offer(offers.get(key[0], []), p) for p in ("openrouter", "kie"))
        row["list"] = float(b["cost"])
        if api:
            out["openrouter"].append({**row, "cost": row["list"], "price": api})
            if kie:
                ratio = kie["blended"] / api["blended"]
                out["kie"].append({**row, "cost": row["list"] * ratio, "price": kie, "ratio": ratio})
    for q in quota:
        row = listed.get((q["model_id"], q["variant"]))
        if row and q["per_dollar"] > 0 and q["tasks_month"] > 0:
            cost = 1 / q["per_dollar"]
            out["quota"].append({**row, "cost": cost, "ratio": cost / row["list"], "tasks": q["tasks_month"],
                                 "plan": PLANS.get(q["provider"], q["provider"]), "basis": q["basis"], "status": q["status"]})
    for mode, rows in out.items():
        rows = [r for r in rows if r["score"] >= FLOOR]
        best = {(p["model_id"], p["variant"]) for p in tiers.frontier(rows)}
        out[mode] = [{**r, "best": (r["model_id"], r["variant"]) in best} for r in sorted(rows, key=lambda r: (-r["score"], r["cost"]))]
    return out


def load(conn) -> dict[str, list[dict]]:
    from walter_router.analysis import yield_pareto
    from walter_router.plan import measure
    snaps = sel.latest_snapshots(conn)
    if "aa" not in snaps:
        return {m: [] for m, _ in MODES}
    bench = conn.execute("""select model_id, variant, display_name, score, cost from models.benchmarks
                            where snapshot_id = %s and benchmark = 'aa_intelligence' and score is not null""",
                         (snaps["aa"],)).fetchall()
    try:
        quota = yield_pareto.points(conn, measured=measure.recent(conn))
    except Exception:  # noqa: BLE001 — the two paid modes do not need the quota measure
        quota = []
    return build(bench, sel.load_offers(conn, snaps), quota)


# --- drawing ----------------------------------------------------------------------------------------------------------
def _dec(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def _ticks(lo: float, hi: float, most: int) -> list[float]:
    for steps in ((1, 2, 5), (1, 3), (1,)):
        t = [s * 10 ** e for e in range(math.floor(math.log10(lo)), math.ceil(math.log10(hi)) + 1) for s in steps
             if lo <= s * 10 ** e <= hi]
        if len(t) <= most:
            return t
    return t


def _yield(cost: float) -> str:
    n = 1 / cost
    return _dec(n, 0) if n >= 10 else _dec(n, 1) if n >= 1 else _dec(n, 2)


def _title(r: dict, effort: dict, short) -> str:
    return short(r["name"]) + (f' {effort.get(r["variant"], r["variant"])}' if r["variant"] else "")


def _away(box: tuple, x: float, y: float) -> float:
    """Distance from a point to a label's box."""
    return math.hypot(max(box[0] - x, 0, x - box[2]), max(box[1] - y, 0, y - box[3]))


def _svg(rows: list[dict], levels: dict, names: dict, W: int, H: int, cls: str, tip) -> str:
    L, R, T, B = 34, 14, 14, 30
    lo, hi = min(r["cost"] for r in rows) / 1.25, max(r["cost"] for r in rows) * 1.25
    ylo, yhi = 5 * math.floor(min(r["score"] for r in rows) / 5), 5 * math.ceil((max(r["score"] for r in rows) + 1) / 5)
    X = lambda c: L + math.log(c / lo) / math.log(hi / lo) * (W - L - R)  # noqa: E731
    Y = lambda s: T + (yhi - s) / (yhi - ylo) * (H - T - B)  # noqa: E731
    g = []
    for c in _ticks(lo, hi, 10 if W > 600 else 5):
        g.append(f'<line class="gl" x1="{X(c):.1f}" y1="{T}" x2="{X(c):.1f}" y2="{H - B}"/>'
                 f'<text class="tk" x="{X(c):.1f}" y="{H - B + 18}" text-anchor="middle">{catalog.money(c)} $</text>')
    for s in range(ylo + (-ylo % 10), yhi + 1, 10):
        g.append(f'<line class="gl" x1="{L}" y1="{Y(s):.1f}" x2="{W - R}" y2="{Y(s):.1f}"/>'
                 f'<text class="tk" x="{L - 8}" y="{Y(s) + 4:.1f}" text-anchor="end">{s}</text>')
    best = sorted((r for r in rows if r["best"]), key=lambda r: r["cost"])
    if len(best) > 1:
        g.append('<polyline class="cm-line" points="' + " ".join(f'{X(r["cost"]):.1f},{Y(r["score"]):.1f}' for r in best) + '"/>')
    taken, texts = [], []
    named = sorted((r for r in rows if r["best"] or (r["model_id"], r["variant"]) in levels),
                   key=lambda r: ((r["model_id"], r["variant"]) not in levels, -r["score"]))
    for r in named:
        x, y = X(r["cost"]), Y(r["score"])
        taken.append((x - 6, y - 6, x + 6, y + 6))
    for r in sorted(rows, key=lambda r: (r["best"], (r["model_id"], r["variant"]) in levels)):
        lvl = (r["model_id"], r["variant"]) in levels
        size = 6 if lvl else 5 if r["best"] else 4
        g.append(f'<circle class="cm-p f-{_family(r["model_id"])}{" best" if r["best"] or lvl else ""}{" lvl" if lvl else ""}" '
                 f'cx="{X(r["cost"]):.1f}" cy="{Y(r["score"]):.1f}" r="{size}" data-h="{esc(tip(r), quote=True)}"/>')
    for r in named:
        key, x, y = (r["model_id"], r["variant"]), X(r["cost"]), Y(r["score"])
        lvl = levels.get(key)
        if W < 600 and not lvl:
            continue                     # phone: only the three levels are named, the table says the rest
        text = names[key] if W > 600 or not lvl else ""
        w = 6.1 * len(text) + (18 if lvl else 0)
        others = [(X(o["cost"]), Y(o["score"])) for o in named if o is not r]
        for dx, dy, anchor in ((-10, -9, "end"), (10, 15, "start"), (11, 4, "start"), (-11, 4, "end"), (10, -7, "start"), (-10, 15, "end"), (0, -12, "middle"), (0, 21, "middle")):
            x0 = x + dx - (w if anchor == "end" else w / 2 if anchor == "middle" else 0)
            box = (x0, y + dy - 10, x0 + w, y + dy + 3)
            if box[0] >= L and box[2] <= W and box[1] >= 0 and box[3] <= H - B and not any(
                    box[0] < t[2] and box[2] > t[0] and box[1] < t[3] and box[3] > t[1] for t in taken) and not any(
                    _away(box, *o) < _away(box, x, y) + 4 for o in others):      # a label never reads as its neighbour's
                taken.append(box)
                texts.append(f'<text class="cm-t" x="{x + dx:.1f}" y="{y + dy:.1f}" text-anchor="{anchor}">'
                             + (f'<tspan class="cm-l">{lvl}</tspan>{" " if text else ""}' if lvl else "") + f'{esc(text)}</text>')
                break
    return f'<svg class="{cls}" viewBox="0 0 {W} {H}" role="img" aria-label="Indice d\'intelligence selon le prix par tâche">{"".join(g + texts)}</svg>'


def _cells(mode: str, r: dict) -> list[str]:
    """The columns proper to a mode, in the order of HEADS."""
    if mode == "quota":
        basis = {"measured": "mesuré", "plan": "moyenne du forfait"}.get(r["basis"], "estimé")
        if r["status"] == "unverified":
            basis = "accès non vérifié"
        return [f'{r["tasks"]:,}'.replace(",", " "), f'÷ {_dec(1 / r["ratio"], 0)}', f'<span class="cm-two">{esc(r["plan"])}<small>{basis}</small></span>']
    p = r["price"]
    cells = [f'{catalog.money(p["in"])} / {catalog.money(p["out"])} $', f'{catalog.money(p["cached"])} $' if p["cached"] else "—"]
    if mode == "kie":
        gap = round((r["ratio"] - 1) * 100)
        cells.append("identique" if not gap else f'{"−" if gap < 0 else "+"}{abs(gap)} %')
    return cells


HEADS = {"openrouter": [("Entrée / sortie", "Prix par million de tokens"), ("Cache lu", "Prix par million de tokens relus du cache")],
         "quota": [("Tâches / mois", "Pour un compte, quota utilisé en entier"), ("Contre l'API", "Combien de fois moins cher qu'au prix OpenRouter"), ("Forfait", "")],
         "kie": [("Entrée / sortie", "Prix par million de tokens"), ("Cache lu", "Prix par million de tokens relus du cache ; — = non publié par Kie"),
                 ("Contre OpenRouter", "Écart de prix au token")]}


def _table(mode: str, rows: list[dict], levels: dict, effort: dict, short, dots) -> str:
    def rank(r):                         # the three levels, then the best ratios, then the rest; smartest first
        return ((r["model_id"], r["variant"]) not in levels, not r["best"], -r["score"])
    first = {id(r) for r in sorted(rows, key=rank)[:SHOWN]}
    body = []
    for r in rows:
        lvl = levels.get((r["model_id"], r["variant"]))
        tags = (f'<em class="cm-tag">{lvl}</em>' if lvl else "") + ('<i class="cm-best" title="Meilleur rapport : aucun modèle plus intelligent n\'est moins cher">★</i>' if r["best"] else "")
        cells = "".join(f'<td class="num{" cm-plan" if h == "Forfait" else ""}">{c}</td>' for (h, _), c in zip(HEADS[mode], _cells(mode, r)))
        body.append(f'<tr{"" if id(r) in first else " class=more"}><td><span class="cm-n">{art.logo(r["model_id"], r["name"])}<b>{esc(short(r["name"]))}</b>{dots(r["variant"])}<small>{esc(effort.get(r["variant"], r["variant"]))}</small>{tags}</span></td>'
                    f'<td class="num strong">{_dec(r["score"])}</td><td class="num strong">{catalog.money(r["cost"])} $</td><td class="num">{_yield(r["cost"])}</td>{cells}</tr>')
    heads = "".join(f'<th class="num" title="{esc(t, quote=True)}">{esc(h)}</th>' for h, t in HEADS[mode])
    more = len(rows) - len(first)
    return ('<div class="p-tw cm-tw"><table><thead><tr><th>Modèle</th><th class="num" title="Indice d\'intelligence Artificial Analysis">Indice</th>'
            f'<th class="num" title="Une tâche type du banc Artificial Analysis">Prix / tâche</th><th class="num">Tâches pour 1 $</th>{heads}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>'
            + (f'<button class="cm-more" data-n="{more}">Voir les {more} autres</button>' if more > 0 else ""))


def _missing(data: dict, short) -> str:
    """The best models Kie does not sell, so that their absence is not read as a bad rank."""
    sold = {r["model_id"] for r in data["kie"]}
    names = list(dict.fromkeys(short(r["name"]) for r in data["openrouter"] if r["score"] >= 45 and r["model_id"] not in sold))
    return f' Kie ne vend pas : {", ".join(names[:5])}.' if names else ""


def render(data: dict, levels: dict[tuple, str], effort: dict, short, dots) -> str:
    """`levels`: {(model_id, variant): 'L1'}. The first mode shows; JS switches the panes."""
    panes = []
    for mode, _ in MODES:
        rows = data.get(mode) or []
        hidden = "" if mode == MODES[0][0] else " hidden"
        if not rows:
            panes.append(f'<div data-cm="{mode}"{hidden}><p class="p-off">Pas de prix disponible pour ce mode.</p></div>')
            continue
        names = {(r["model_id"], r["variant"]): _title(r, effort, short) for r in rows}

        def tip(r, mode=mode, names=names):
            lines = [("Indice", _dec(r["score"])), ("Prix par tâche", f'{catalog.money(r["cost"])} $'), ("Tâches pour 1 $", _yield(r["cost"]))]
            if mode == "quota":
                lines += [("Tâches par mois", r["tasks"]), ("Forfait", r["plan"])]
            else:
                lines += [("Entrée / sortie", f'{catalog.money(r["price"]["in"])} / {catalog.money(r["price"]["out"])} $')]
            return json.dumps([names[(r["model_id"], r["variant"])], *lines], ensure_ascii=False)
        there = {_family(r["model_id"]) for r in rows}
        key = "".join(f'<span><i class="f-{f}"></i>{label}</span>' for f, label in FAMILIES if f in there)
        panes.append(
            f'<div data-cm="{mode}"{hidden}><p class="cm-say">{SAYS[mode]}{esc(_missing(data, short)) if mode == "kie" else ""}</p>'
            f'<figure class="cm-fig">{_svg(rows, levels, names, 940, 380, "wide", tip)}{_svg(rows, levels, names, 360, 330, "narrow", tip)}<div class="tip"></div>'
            f'<figcaption>{key}<span><i class="cm-ln"></i><i class="cm-best">★</i>Meilleur rapport : aucun modèle plus intelligent n\'est moins cher</span><span class="cm-ax">Indice d\'intelligence, selon le prix par tâche</span></figcaption></figure>'
            f'{_table(mode, rows, levels, effort, short, dots)}</div>')
    seg = "".join(f'<button data-to="{m}"{" class=on" if m == MODES[0][0] else ""} aria-pressed="{str(m == MODES[0][0]).lower()}">{label}</button>' for m, label in MODES)
    return (f'<div class="p-card p-cost" id="p-cost"><header><h3>Intelligence et coût</h3><div class="seg small-seg">{seg}</div></header>{"".join(panes)}</div>')


CSS = """
.p-cost{--f-claude:#d95926;--f-gpt:#199e70;--f-gemini:#3987e5;--f-other:#7d7d7d;padding:12px 18px 8px;margin-bottom:12px}
.p-cost>header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 16px}.p-cost h3{font-size:14px;font-weight:500}
.portal .p-cost .small-seg{margin:0;background:var(--l3)}.cm-say{margin:8px 0 12px;color:var(--mute);font-size:12.5px}
.cm-fig{margin:0;position:relative}.cm-fig svg{display:block;width:100%;height:auto}.cm-fig svg.narrow{display:none}
.f-claude{fill:var(--f-claude);--f:var(--f-claude)}.f-gpt{fill:var(--f-gpt);--f:var(--f-gpt)}.f-gemini{fill:var(--f-gemini);--f:var(--f-gemini)}.f-other{fill:var(--f-other);--f:var(--f-other)}
.cm-p{stroke:var(--surface);stroke-width:2;opacity:.55}.cm-p.best{opacity:1}.cm-p.lvl{stroke:#fff}.cm-p.near{stroke:#fff;opacity:1}
.cm-line{fill:none;stroke:rgba(255,255,255,.38);stroke-width:1.5}.cm-t{fill:var(--ink2);font-size:11.5px;paint-order:stroke;stroke:var(--surface);stroke-width:4px;stroke-linejoin:round}.cm-l{fill:#fff;font-weight:700}
.cm-fig .tk{fill:var(--mute);font-size:11px}
.cm-fig figcaption{display:flex;flex-wrap:wrap;gap:4px 16px;margin:8px 0 14px;font-size:12px;color:var(--ink2)}
.cm-fig figcaption i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:var(--f)}
.cm-fig figcaption i.cm-ln{width:16px;height:2px;border-radius:1px;background:rgba(255,255,255,.5);vertical-align:3px}.cm-ax{margin-left:auto;color:var(--mute)}
.portal .cm-fig .tip{min-width:180px;font-size:12.5px;z-index:2}.cm-fig .tip b{display:block;margin-bottom:4px}.cm-fig .tip span{display:flex;justify-content:space-between;gap:16px;color:var(--mute)}.cm-fig .tip span em{font-style:normal;color:var(--ink)}
.portal .cm-tw{margin:0 -18px;padding:0 18px;overflow-x:auto}.portal .cm-tw table{width:100%;border-collapse:collapse;font-size:13px}
.portal .cm-tw th{color:var(--mute);font-weight:400;font-size:12px;text-align:left;padding:8px 10px;white-space:nowrap;border:0;background:none;text-transform:none;letter-spacing:0}
.portal .cm-tw td{padding:8px 10px;border:0;border-top:1px solid var(--rule);white-space:nowrap;vertical-align:middle;color:var(--ink2)}
.portal .cm-tw .num{text-align:right;font-variant-numeric:tabular-nums}.portal .cm-tw .strong{color:var(--ink);font-weight:600}
.portal .cm-tw th:first-child,.portal .cm-tw td:first-child{padding-left:0}.portal .cm-tw th:last-child,.portal .cm-tw td:last-child{padding-right:0}
.cm-n{display:flex;align-items:center;gap:8px}.cm-n .lg{width:15px;height:15px;flex:none}.cm-n b{color:var(--ink);font-weight:500}
.cm-tag{font-style:normal;font-size:11px;font-weight:600;color:#171717;background:#ececec;border-radius:5px;padding:0 5px;line-height:16px}
.cm-n small{color:var(--mute);font-size:12px}.cm-best,.cm-fig figcaption i.cm-best{width:auto;height:auto;background:none;font-style:normal;font-size:12px;line-height:1;color:var(--amber);flex:none}.cm-two{display:inline-flex;flex-direction:column;line-height:1.3}.cm-two small{color:var(--mute);font-size:11.5px}
.cm-tw tr.more{display:none}.cm-open .cm-tw tr.more{display:table-row}
.cm-more{display:block;width:calc(100% + 36px);margin:0 -18px -8px;padding:11px;background:none;border:0;border-top:1px solid var(--rule);color:var(--mute);font:inherit;font-size:13px;cursor:pointer}.cm-more:hover{color:var(--ink)}
.p-cost+.p-arena ul{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 28px}.portal .p-cost+.p-arena li{border-top:1px solid var(--rule)}
@media(max-width:700px){.cm-fig svg.wide{display:none}.cm-fig svg.narrow{display:block}.cm-ax{margin-left:0}.p-cost .seg{width:100%}.portal .p-cost .seg button{flex:1;justify-content:center;padding:6px 4px;white-space:nowrap}
.p-cost+.p-arena ul{grid-template-columns:1fr}.portal .cm-tw{padding:0}.portal .cm-tw td:first-child,.portal .cm-tw th:first-child{position:sticky;left:0;background:var(--surface);padding-left:18px;z-index:1}
.portal .cm-tw td:last-child,.portal .cm-tw th:last-child{padding-right:18px}.cm-n{gap:5px}.cm-n small{display:none}.portal .cm-tw th,.portal .cm-tw td{padding-left:5px;padding-right:5px}.portal .cm-tw td:first-child,.portal .cm-tw th:first-child{padding-left:18px}}
"""

JS = """(()=>{const box=document.getElementById('p-cost');if(!box)return;
const go=m=>{box.querySelectorAll('[data-to]').forEach(b=>{const on=b.dataset.to===m;b.classList.toggle('on',on);b.setAttribute('aria-pressed',on)});box.querySelectorAll('[data-cm]').forEach(p=>p.hidden=p.dataset.cm!==m)};
box.querySelectorAll('[data-to]').forEach(b=>b.onclick=()=>{go(b.dataset.to);try{localStorage.setItem('cost-mode',b.dataset.to)}catch(e){}});
try{const m=localStorage.getItem('cost-mode');if(m&&box.querySelector('[data-to="'+m+'"]'))go(m)}catch(e){}
box.querySelectorAll('.cm-more').forEach(b=>b.onclick=()=>{const open=b.parentElement.classList.toggle('cm-open');b.textContent=open?'Réduire':'Voir les '+b.dataset.n+' autres'});
box.querySelectorAll('.cm-fig').forEach(fig=>{const tip=fig.querySelector('.tip');let last=null;
const off=()=>{if(last)last.classList.remove('near');last=null;tip.style.display='none'};
fig.querySelectorAll('svg').forEach(svg=>{const pts=[...svg.querySelectorAll('.cm-p')].map(c=>[c,+c.getAttribute('cx'),+c.getAttribute('cy')]);
svg.addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect(),k=svg.viewBox.baseVal.width/r.width,x=(e.clientX-r.left)*k,y=(e.clientY-r.top)*k;
let c=null,d=24*k;pts.forEach(p=>{const q=Math.hypot(p[1]-x,p[2]-y);if(q<d){d=q;c=p}});if(!c)return off();if(c[0]===last)return;off();last=c[0];last.classList.add('near');
const h=JSON.parse(last.dataset.h);tip.textContent='';const t=document.createElement('b');t.textContent=h[0];tip.append(t);h.slice(1).forEach(l=>{const s=document.createElement('span'),v=document.createElement('em');s.textContent=l[0];v.textContent=l[1];s.append(v);tip.append(s)});
tip.style.display='block';const px=c[1]/k,py=c[2]/k,w=tip.offsetWidth;tip.style.left=Math.max(0,Math.min(px+14,r.width-w))+'px';tip.style.top=(px+14+w>r.width?py+16:py-10)+'px'});
svg.addEventListener('pointerleave',off)})})})();"""
