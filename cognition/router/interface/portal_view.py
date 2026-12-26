"""The model library drawn for Walter's Portal (« Modèles » panel) — layout of 2026-12-23, cards.

Monsieur rejected in turn a one-line-per-task list (« pas assez visuel ») and a tasks x brands table (« trop le bordel »);
he chose cards with an illustration per speciality and the data readable without a click:
  - a task is ONE card: its drawing (`portal_art.py`) lit with the colour of the maker in use, the model in use and two
    rivals of other makers with their scores, the first provider, its price and the padlock;
  - the card unfolds across the page: more rivals, every provider in order, fallback, leaderboards, origin;
  - a poste no leaderboard measures (Walter's own work) is a small card without scores;
  - long pages are cut into families (GROUPS); levels, subscriptions and prepaid accounts wear the same cards.
Same data and same actions (padlock, plans, live refresh, search, filter) as `page.py`, which owns the document, the
script and the site variant; this module only draws the Portal's panes and its style.
"""
from __future__ import annotations

import html
import re

from walter_router.analysis import catalog
from walter_router.interface import cost_modes, portal_art as art

esc = html.escape
EFFORT = {"low": "faible", "medium": "moyenne", "high": "élevée", "xhigh": "très élevée", "max": "maximale"}
EFFORT_DOTS = {"low": 1, "medium": 2, "high": 3, "xhigh": 4, "max": 5}
ORIGIN = {"toi": "Ton choix", "calcul": "Calculé d’après les classements", "méthode des niveaux": "Méthode Pareto"}
# Families of the long « Texte » page, in reading order; a task absent from here lands in « Autres » (never hidden).
GROUPS = {"video": [("Retouche", ("video_edit",))],
          "image": [("", ("text_to_image", "image_edit", "graphic_design", "logo"))],
          "audio": [("", ("tts", "stt", "stt_live", "speech_to_speech", "music"))], "chat": [
    ("Code et interfaces", ("coding", "fullstack", "mobile_app", "frontend", "ui_component", "gamedev", "3d", "svg",
                            "dataviz", "cybersecurity")),
    ("Savoirs et métiers", ("engineering", "science", "medical", "legal", "finance", "strategy")),
    ("Textes, documents et images", ("writing", "document", "long_context", "vision", "voice_assist")),
    ("Fonctionnement interne de Walter", ("memory_extraction", "memory_understanding", "memory_synthesis",
                                          "memory_vision", "summarization", "devboard_reading"))]}
# Short names for the cards; a task absent from here keeps its own label.
SHORT = {
    "coding": "Code et agents", "fullstack": "Appli complète", "mobile_app": "Appli mobile", "frontend": "Site web",
    "ui_component": "Composants", "gamedev": "Jeu", "3d": "3D", "svg": "Dessin vectoriel", "dataviz": "Graphiques",
    "medical": "Santé", "legal": "Droit", "finance": "Finance", "strategy": "Stratégie", "science": "Sciences",
    "writing": "Écriture", "document": "Documents et PDF", "long_context": "Longs documents", "vision": "Analyse d’image",
    "voice_assist": "Aide en appel", "memory_extraction": "Extraction mémoire", "memory_understanding": "Compréhension",
    "memory_synthesis": "Synthèse mémoire", "memory_vision": "Albums photo", "summarization": "Résumé",
    "devboard_reading": "Suivi des projets", "text_to_image": "Création d’image", "graphic_design": "Affiche et graphisme",
    "image_edit": "Retouche", "logo": "Logo", "video_edit": "Montage et retouche",
    "speech_to_speech": "Conversation en direct", "stt_live": "Dictée en direct", "tts": "Voix", "stt": "Transcription",
    "embeddings": "Recherche par le sens", "rerank": "Tri des résultats", "decision": "Choix rapide",
    "decision_vision": "Choix rapide sur image"}
FAMILY = {"Vidéo depuis texte": "Créer depuis un texte"}
# A task cut into uses (video): name and drawing of each use.
USES = {"Équilibré": ("Usage courant", "v_default"), "Budget / brouillon": ("Brouillon", "v_draft"), "Action": ("Action", "v_action"),
        "UGC": ("Style réseaux sociaux", "v_ugc"), "Premium / cinématique": ("Cinéma", "v_premium")}
SHOWN, UNFOLDED = 3, 7   # models on a card, closed and open
_VARIANT = re.compile(r"\s*\((low|medium|high|xhigh|max)\)$")
_VENDOR = re.compile(r"^(OpenAI|Anthropic) ")
_MAKER = re.compile(r"^(Z\.ai|MoonshotAI|OpenAI|Anthropic|Microsoft AI|Alibaba|Google|Meta|Mistral AI) (?=\S)")


def _num(x: float | None, digits: int = 0) -> str:
    return "—" if x is None else f"{x:.{digits}f}".replace(".", ",")


def _provider(name: str) -> str:
    """'Codex (abonnement)' -> 'Codex', 'Claude Pro (compte 2)' -> 'Claude Pro 2'."""
    name = re.sub(r" \(compte (\d)\)", r" \1", name)
    return name.replace(" (abonnement)", "").replace(" (AI Pro)", "").replace("Flow à la main", "Flow")


def _price(price: str, provider: str = "") -> str:
    """'≈ 0,045/0,23 $/M' -> '0,045 / 0,23 $' (per million tokens, said in the tooltip); other units stay."""
    if not price:
        return "à la main" if "à la main" in provider else ""
    price = price.replace("≈", "").replace(" estimé", "").replace(" tokens", "").strip()
    price = re.sub(r"\s*/\s*(?=\d)", " / ", price)
    return price.replace("$/M", "$") if " / " in price else price


def _tip(price: str) -> str:
    if "/M" not in price:
        return "prix estimé" if "≈" in price or "estimé" in price else ""
    return ("prix de revient, " if "≈" in price else "") + "par million de tokens" + (" (lus / écrits)" if re.search(r"\d\s*/\s*\d", price) else "")


def _short(name: str) -> str:
    name = _MAKER.sub("", _VARIANT.sub("", name)).replace("MAI-Image", "MAI Image")
    return re.sub(r"^([a-z]+)[_-](\d)", lambda m: f"{m.group(1).capitalize()} {m.group(2)}", name)


def _dots(effort: str | None) -> str:
    n = EFFORT_DOTS.get(effort or "", 0)
    return (f'<span class="dots" title="réflexion {EFFORT[effort]}">' + "".join(f'<i{" class=on" if i < n else ""}></i>' for i in range(5))
            + "</span>") if n else ""


def _head(title: str, meta: str = "") -> str:
    return f'<div class="p-head"><h2>{title}</h2>{f"<div class=p-sum>{meta}</div>" if meta else ""}</div>'


def _models(r: dict, name_of) -> list[dict]:
    """The model in use among its rivals, best first: the measured n°1, then the best model of every other maker.
    `x` = shown only once the card is open."""
    mid = r["model_id"]
    same = lambda i: i.replace(".", "-") == mid.replace(".", "-")   # noqa: E731 — pins and boards write d1.2 / d1-2
    ranking = r.get("ranking") or []
    score = r.get("score")
    if score is None:
        score = next((s for i, s in ranking if same(i)), None)
    mine = {"id": mid, "name": _short(r["model"]), "s": score, "me": True}
    rivals, seen = [], {art.maker(mid)[0]}
    for n, (i, s) in enumerate(ranking):
        key = art.maker(i)[0]
        if not same(i) and (n == 0 or key not in seen):
            seen.add(key)
            rivals.append({"id": i, "name": _short(name_of(i)), "s": s, "x": len(rivals) >= SHOWN - 1})
    out = [mine, *rivals[:UNFOLDED - 1]]
    return sorted(out, key=lambda m: (m["s"] is None and not m.get("me"), -(m["s"] if m["s"] is not None else 101), not m.get("me")))


def _model(m: dict) -> str:
    bar = f'<i style="width:{min(100, m["s"]):.0f}%"></i>' if m["s"] is not None else ""
    return (f'<span class="p-m{" me" if m.get("me") else ""}{" x" if m.get("x") else ""}">{art.logo(m["id"], m["name"])}'
            f'<b title="{esc(m["name"])}">{esc(m["name"])}</b><u>{bar}</u><em>{_num(m["s"])}</em></span>')


def _card(r: dict, title: str, drawing: str, page, name_of) -> str:
    """One task on one card; the rest unfolds."""
    steps = page._steps(r.get("providers"))
    model, mid = r.get("model"), r.get("model_id")
    m = _VARIANT.search(model or "")
    effort = m.group(1) if m else None
    lock = page._lock(r["task"], r.get("role"), r.get("locked", True)) if model and r.get("task") else ""
    mine = bool(r.get("differs")) and r.get("chosen_by") == "toi"
    search = " ".join(str(x or "") for x in (title, *(r.get(k) for k in ("label", "category", "model", "providers", "fallback")))).lower()
    name, price, _ = steps[0] if steps else ("", "", "")
    if not model or not mid:
        body = f'<span class="p-none">{esc(r.get("warning") or "Aucun modèle")}</span>'
    elif r.get("ranking") or r.get("score") is not None:
        body = "".join(_model(x) for x in _models(r, name_of))
    else:
        body = f'<span class="p-solo">{art.logo(mid, model)}<b>{esc(_short(model))}</b>{_dots(effort)}</span>'
    foot = (f'<span class="p-foot"><span>{art.provider_logo(name)}{esc(_provider(name))}</span>'
            f'<span title="{_tip(price)}">{esc(_price(price, name))}</span></span>') if name else ""

    facts = [("Choix", esc(ORIGIN.get(r.get("chosen_by") or "", "Calculé")) + (f", réflexion {EFFORT[effort]}" if effort else ""))]
    if r.get("fallback") and not r["fallback"].startswith("—"):
        facts.append(("Modèle de secours", esc(r["fallback"])))
    if r.get("boards"):
        facts.append(("Classements utilisés", "<br>".join(esc(b) for b in r["boards"].split(" · "))))
    if "branché" in (r.get("differs") or "") or "aucun de nos" in (r.get("differs") or ""):
        facts.append(("N°1 mesuré", esc(r["differs"].replace("n°1 mesuré : ", ""))))
    if r.get("warning") and model:
        facts.append(("Attention", f'<span class="amber">{esc(r["warning"])}</span>'))
    chain = "".join(f'<li>{art.provider_logo(n)}<span>{esc(_provider(n))}{f"<small>{esc(d)}</small>" if d else ""}</span>'
                    f'<em title="{_tip(p)}">{esc(_price(p, n))}</em></li>' for n, p, d in steps)
    return (f'<article class="p-task" data-own data-search="{esc(search)}" data-differs="{int(mine)}" style="{art.tint(mid or "")}">'
            f'<details><summary>{art.art(drawing)}<span class="p-in"><span class="p-title">{esc(title)}</span>{body}{foot}</span></summary>'
            f'<div class="p-more"><div><h4>Ordre des fournisseurs</h4><ol>{chain or "<li>—</li>"}</ol></div>'
            f'<dl>{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)}</dl></div></details>{lock}</article>')


def tasks(key: str, title: str, rs: list[dict], page, name_of=str) -> str:
    """A task page: one grid of cards per family. `name_of` = display name of a model id (the rivals)."""
    multi = list(dict.fromkeys(r["label"] for r in rs if r.get("category")))
    fams: list[tuple[str, list[dict]]] = [(lbl, [r for r in rs if r["label"] == lbl]) for lbl in multi]
    rest = [r for r in rs if r["label"] not in multi]
    for lbl, ids in GROUPS.get(key, []):
        fams.append((lbl, sorted((r for r in rest if r["task"] in ids), key=lambda r: ids.index(r["task"]))))
        rest = [r for r in rest if r["task"] not in ids]
    if rest:
        fams.append(("Autres" if fams else "", rest))
    out = []
    for lbl, items in fams:
        if not items:
            continue
        cards = []
        for r in items:
            use = USES.get(r.get("category") or "")
            name = use[0] if use else r.get("category") or SHORT.get(r["task"], r["label"])
            cards.append(_card(r, name, use[1] if use else r["task"], page, name_of))
        small = not any(r.get("ranking") or r.get("score") is not None for r in items)
        out.append(f'<section class="p-fam">{f"<h3>{esc(FAMILY.get(lbl, lbl))}</h3>" if lbl else ""}'
                   f'<div class="p-grid{" small" if small else ""}">{"".join(cards)}</div></section>')
    return f'<div class="p-list"><h2 class="p-sr">{esc(title)}</h2>{"".join(out)}</div>'


# --- overview ---------------------------------------------------------------------------------------------------------
def _weekly(conn) -> tuple[list[dict], dict]:
    from walter_router.plan import consumption
    rows = consumption.weekly(conn)
    return rows, consumption.summary(rows)


DAYS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")


def _when(iso: str | None) -> str:
    """« sam. 26/12, 23 h 44 », in the owner's time zone (CARD_JS `rsWhen` writes the same)."""
    if not iso:
        return "—"
    from datetime import datetime

    from walter_router.plan.promotions import _zone
    at = datetime.fromisoformat(iso).astimezone(_zone())
    return f"{DAYS[at.weekday()]} {at:%d/%m}, {at.hour} h {at:%M}"


def _in(iso: str | None) -> str:
    """« 3,6 j », or hours on the last day (CARD_JS `rsIn`)."""
    from datetime import datetime, timezone
    if not iso:
        return "—"
    days = (datetime.fromisoformat(iso) - datetime.now(timezone.utc)).total_seconds() / 86400
    return f"{max(0, round(days * 24))} h" if days < 1 else f"{_num(round(days, 1), 1)} j"


def _tz() -> str:
    from walter_router.plan.promotions import _zone
    return f'data-tz="{esc(getattr(_zone(), "key", "UTC"))}"'


def _spare(resets: dict | None) -> str:
    """The resets he can press himself: how many, until when."""
    if not resets:
        return '<b class="none">aucun connu</b>'
    if not resets["count"]:
        return '<b class="none">aucun</b>'
    until = f'<small>à utiliser avant {_when(resets["until"])}</small>' if resets.get("until") else ""
    return f'<b class="has">{resets["count"]} disponible{"s" if resets["count"] > 1 else ""}</b>{until}'


def _tiles(rows: list[dict], page) -> str:
    """This week on each plan, small: share used, API value recovered, what is left and for how long."""
    out = []
    for r in rows:
        c = r["current"] or {}
        used = c.get("used_percent")
        name = esc(_VENDOR.sub("", r["name"]).replace(" (compte 2)", " 2"))
        if not r["measured"]:
            out.append(f'<article class="p-card p-tile"><h4>{art.provider_logo(_VENDOR.sub("", r["name"]))}{name}</h4><p class="p-off">Compteur non lisible</p></article>')
            continue
        out.append(
            f'<article class="p-card p-tile" data-sub="{esc(r["id"])}"><h4>{art.provider_logo(_VENDOR.sub("", r["name"]))}{name}</h4>'
            f'<div class="p-big"><b data-k="used">{page._pct(used)}</b><span>utilisés</span></div>'
            f'<i class="p-bar"><i data-k="bar" style="width:{min(100.0, used or 0):.0f}%"></i></i>'
            f'<p><span data-k="leftvalue">{page._usd(c.get("api_value_left_usd"))}</span> à prendre</p>'
            f'<dl class="p-rs"><div><dt>Remise à zéro</dt><dd><b>dans <span data-k="in">{_in(c.get("resets_at"))}</span></b>'
            f'<small data-k="when">{_when(c.get("resets_at"))}</small></dd></div>'
            f'<div><dt>Reset en réserve</dt><dd data-rs>{_spare(r.get("resets"))}</dd></div></dl></article>')
    return f'<div class="p-tiles" data-conso {_tz()}>{"".join(out)}</div>'


def home(conn, lvdata: list[dict], da: list[dict], pts: list[dict], page) -> str:
    from walter_router.interface.library import _name
    top = max([p["score"] for p in pts if p.get("score")] or [100])
    priced = cost_modes.load(conn)
    taken = {(r["model_id"], r["variant"]): r["cost"] for r in priced["quota"]}   # what a task takes from our own quota
    cards = []
    for d in lvdata:
        effort = EFFORT.get(d["var"], d["var"])
        cost = taken.get((d["id"], d["var"])) or d.get("cost")
        width = min(100, d["score"] / top * 100) if d.get("score") else 0
        names = [_provider(s[0]) for s in d["steps"]]
        kv = [("Fournisseur", f'{art.provider_logo(names[0])}<b>{esc(names[0])}</b>' if names else "—"),
              ("Ensuite", esc(", ".join(names[1:])) or "—"),
              ("Quota épuisé", esc(d["spent"].replace(", réflexion", ",")) if d.get("spent") else "—")]
        if d.get("proposal"):
            kv.append(("Proposé", f'<span class="amber">{esc(d["proposal"].replace(", réflexion", ","))}</span>'))
        cards.append(
            f'<article class="p-card p-level" style="{art.tint(d["id"])}"><header><span>{d["lvl"]}</span>{esc(d["name"])}{page._lock("general", d["lvl"], d["locked"])}</header>'
            f'<div class="p-who">{art.art(d["lvl"])}<div><h3>{art.logo(d["id"], d["model"])}{esc(_short(d["model"]))}</h3>'
            f'<div class="p-effort">{_dots(d["var"])}<span>réflexion {esc(effort)}</span></div></div></div>'
            f'<div class="p-duo"><div><b>{_num(d.get("score"), 1)}</b><span>indice AA</span></div>'
            f'<div><b>{catalog.money(cost) + " $" if cost else "—"}</b><span>par tâche</span></div></div>'
            f'<i class="p-bar"><i style="width:{width:.0f}%"></i></i>'
            f'<dl>{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in kv)}</dl></article>')
    try:
        rows, tot = _weekly(conn)
        week = (_head("Abonnements cette semaine",
                      f'<span data-conso><b data-k="totvalue">{page._usd(tot["api_value_used_usd"])}</b> récupérés · '
                      f'<b data-k="totleft">{page._usd(tot["api_value_left_usd"])}</b> à prendre</span> · '
                      f'{page._usd(tot["price_usd_week"])} payés') + _tiles(rows, page))
    except Exception as exc:  # noqa: BLE001 — the page must still publish
        week = f'<p class="p-off">Consommation indisponible : {esc(type(exc).__name__)}</p>'
    arena = []
    for r in da:
        lead = r["leader"]
        tip = f'Rang sur {r["of"]}' + (f' · n°1 : {_name(conn, lead["model_id"])}' if lead and r["rank"] != 1 else "")
        arena.append(f'<li><span>{art.logo(r.get("model_id") or "", r.get("model") or "")}<span><small>{esc(r["label"])}</small><b>{esc(_short(r.get("model") or "—"))}</b></span></span>'
                     f'<em{" class=one" if r["rank"] == 1 else ""} title="{esc(tip)}">{r["rank"] or "—"}</em></li>')
    chart = cost_modes.render(priced, {(d["id"], d["var"]): d["lvl"] for d in lvdata}, EFFORT, _short, _dots)
    return (f'<section class="pane" data-pane="home">{_head("Niveaux de réflexion")}<div class="p-levels">{"".join(cards)}</div>'
            f'{week}{PREPAID}{_head("Classements")}{chart}'
            f'<div class="p-card p-arena"><header><h3>Design Arena</h3><small>rang du modèle retenu</small></header>'
            f'<ul>{"".join(arena)}</ul></div></section>')


# Filled by CARD_JS `PV_HOME` with the « Fournisseurs » data (interface/providers.py): last stored check, then live.
PREPAID = (_head("Fournisseurs", '<button class="p-link" onclick="show(\'providers\');window.scrollTo(0,0)">Voir les autres</button>')
           + '<div class="p-tiles three" id="pv-home"></div>')


def _plan_tint(name: str) -> str:
    return art.tint(next((v for k, v in (("Claude", "claude"), ("Google", "gemini"), ("Gemini", "gemini"), ("ChatGPT", "gpt"), ("OpenAI", "gpt"))
                          if name.startswith(k)), ""))


# --- subscriptions ----------------------------------------------------------------------------------------------------
def _capacity(conn, s: dict, models: dict, page) -> str:
    """What the plan holds when used at 100 %, per model and per source (measures first)."""
    from walter_router.interface.library import _name
    price = float(s["price_usd_month"] or 0) or None
    rows = []

    def row(model: str, source: str, value, multiple, tokens, per_m) -> None:
        mult = "—" if multiple is None else f"{multiple:g} ×".replace(".", ",")
        rows.append(f'<tr><td>{model}</td><td class="mute">{source}</td><td class="num">{page._usd(value)}</td>'
                    f'<td class="num">{mult}</td><td class="num">{page._tok(tokens)}</td><td class="num">{page._usd(per_m)}</td></tr>')
    mine = s["measured_capacity"]
    if mine:
        row("Forfait entier", f'notre mesure, {mine["points"]:.0f} points', mine["month_usd"], mine["multiple"], None, None)
    for mid, v in sorted(models.items(), key=lambda kv: -(kv[1].get("api_value_month") or 0)):
        value = v.get("api_value_month")
        row(esc(_name(conn, mid)), "ModelDial (utilisé par le Router)", value, round(value / price, 1) if value and price else None,
            v.get("tokens_month"), v.get("usd_per_m"))
    for v in s["semianalysis"]:
        row(esc(_name(conn, v["model_id"])), "SemiAnalysis", v["usd_month"], v["multiple"], v["tokens_month"], v["usd_per_m_full"])
    for model, why in s["excluded"].items():
        row(esc(_name(conn, model)), esc(page.EXCLUDED.get(why, why)), None, None, None, None)
    if not rows:
        return ""
    return ('<details class="p-fold"><summary>Ce que contient le forfait utilisé à 100 %</summary><div class="p-tw"><table><thead><tr>'
            '<th>Modèle</th><th>Source</th><th class="num">Valeur API / mois</th><th class="num">× le prix</th>'
            f'<th class="num">Tokens / mois</th><th class="num">$ / million</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></details>')


def subscriptions(conn, page) -> tuple[str, int]:
    from walter_router.plan import subscriptions as plan
    try:
        subs = plan.state(conn)
        costs = {r["sub_id"]: r for r in conn.execute("select * from models.latest_subscription_costs")}
        week = {r["id"]: r for r in _weekly(conn)[0]}
    except Exception as exc:  # noqa: BLE001 — the page must still publish
        return f'<p class="p-off">Abonnements indisponibles : {esc(type(exc).__name__)}</p>', 0
    share = lambda x: "—" if x is None else f"{x * 100:.1f}".replace(".", ",") + "\u202f%"  # noqa: E731
    cards = []
    for s in subs:
        w, u, cost = week.get(s["id"]) or {}, s["usage_7d"], costs.get(s["id"]) or {}
        c = w.get("current") or {}
        used = c.get("used_percent")
        cached = u["tokens"]["cache_read"] / u["total_tokens"] * 100 if u["total_tokens"] else None
        past = "".join(f'<i style="height:{max(4, min(100, p["used_percent"] or 0)):.0f}%" title="{page._pct(p["used_percent"])}"></i>'
                       for p in reversed(w.get("past") or []))
        multiple = "—" if c.get("multiple") is None else f'{c["multiple"]:g}'.replace(".", ",")
        figs = [("Récupéré", f'<b data-k="value">{page._usd(c.get("api_value_usd"))}</b>',
                 f'<span data-k="multiple">{multiple}</span> × le prix payé'),
                ("À prendre", f'<b data-k="leftvalue">{page._usd(c.get("api_value_left_usd"))}</b>',
                 f'<span data-k="left">{page._tok(c.get("tokens_left"))}</span> tokens'),
                ("Prix de revient", f'<b>{share(cost.get("ratio_pace"))}</b>',
                 f'du prix API · {share(cost.get("ratio_full"))} à plein'),
                ("Tokens sur 7 jours", f'<b>{page._tok(u["total_tokens"])}</b>',
                 "aucun appel relevé" if cached is None else f"{cached:.0f} % lus en cache")]
        reset = (f'remise à zéro dans <span data-k="in">{_in(c.get("resets_at"))}</span>, '
                 f'<span data-k="when">{_when(c.get("resets_at"))}</span>')
        usage = page._codex_observed(c.get("observed_usage")) if s["id"] == "openai-plus" else ""
        gauge = (f'<div class="p-gauge"><div class="p-big"><b data-k="used">{page._pct(used)}</b><span>utilisés, {reset}</span></div>'
                 f'<i class="p-bar"><i data-k="bar" style="width:{min(100.0, used or 0):.0f}%"></i></i>'
                 f'<p class="p-rsl">Reset en réserve : <span data-rs>{_spare(w.get("resets"))}</span></p></div>'
                 if w.get("measured") else '<div class="p-gauge"><p class="p-off">Compteur non lisible</p></div>')
        cards.append(
            f'<article class="p-card p-sub" data-sub="{esc(s["id"])}" style="{_plan_tint(s["name"])}"><div class="p-emblem">{art.provider_logo(s["name"])}</div><header><h3 title="Utilisé par : {esc(s["execution"])}">{esc(s["name"])}</h3>'
            f'<span>{float(s["price_usd_month"] or 0):g} $ par mois</span>'
            + (f'<div class="p-past" title="Semaines précédentes"><small>semaines passées</small>{past}</div>' if past else "") + '</header>'
            f'{gauge}<div class="p-figs">{"".join(f"<div><span>{k}</span>{v}<small>{n}</small></div>" for k, v, n in figs)}</div>'
            f'{f"<div class=p-usage>{usage}</div>" if usage else ""}'
            f'{_capacity(conn, s, (cost.get("detail") or {}).get("models") or {}, page)}</article>')
    total = sum(float(s["price_usd_month"] or 0) for s in subs)
    extra = page._plan_forms(subs) + page._plan_facts(conn)
    return (f'{_head("Abonnements", f"{len(subs)} forfaits · {total:g} $ par mois")}'
            f'<div class="p-subs" data-conso {_tz()}>{"".join(cards)}</div><div class="p-extra">{extra}</div>'), len(subs)


# --- prepaid providers ------------------------------------------------------------------------------------------------
def providers(conn, page) -> tuple[str, int]:
    """Same data block and live refresh as the site (`page._providers`); the cards come from CARD_JS."""
    import json
    from walter_router.interface import providers as src
    try:
        data = src.items(conn, live=False)
    except Exception as exc:  # noqa: BLE001 — the page must still publish
        return f'<p class="p-off">Soldes indisponibles : {esc(type(exc).__name__)}</p>', 0
    blob = json.dumps(data, ensure_ascii=False, default=str).replace("</", "<\\/")
    try:
        week = _head("Abonnements cette semaine") + _tiles(_weekly(conn)[0], page)
    except Exception:  # noqa: BLE001
        week = ""
    return (f'{_head("Comptes prépayés", "<span id=pv-at></span>")}<div class="p-provs" id="pv-rows"></div>{week}'
            f'<script type="application/json" id="pv-data">{blob}</script>'), len(data["providers"])


CARD_JS = r"""const rsWhen=(t,tz)=>{const o={};new Intl.DateTimeFormat('fr-FR',{timeZone:tz,weekday:'short',day:'2-digit',month:'2-digit',hour:'numeric',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(t)).forEach(x=>o[x.type]=x.value);
return o.weekday+' '+o.day+'/'+o.month+', '+Number(o.hour)+' h '+o.minute};
const rsIn=t=>{const d=(new Date(t)-Date.now())/864e5;return d<1?Math.max(0,Math.round(d*24))+' h':d.toLocaleString('fr-FR',{maximumFractionDigits:1})+' j'};
window.RS_CARD=(el,p)=>{const tz=el.closest('[data-tz]').dataset.tz,n=el.querySelector('[data-k="in"]'),w=el.querySelector('[data-k="when"]'),b=el.querySelector('[data-rs]'),r=p.resets;if(p.current.resets_at){if(w)w.textContent=rsWhen(p.current.resets_at,tz);if(n)n.textContent=rsIn(p.current.resets_at)}
if(b)b.innerHTML=!r?'<b class="none">aucun connu</b>':!r.count?'<b class="none">aucun</b>':'<b class="has">'+Number(r.count)+' disponible'+(r.count>1?'s':'')+'</b>'+(r.until?'<small>à utiliser avant '+rsWhen(r.until,tz)+'</small>':'')};
const pvLabel={low:'bas',empty:'épuisé'};
const pvLogo=p=>{const lg={openrouter:'openrouter',liquid:'liquid','google-ai-studio':'gemini-color'}[p.id];return lg?'<i class="lg lg-'+lg+'"></i>':'<i class="lg mono">'+pvE(p.name[0])+'</i>'};
window.PV_HOME=o=>{const box=document.getElementById('pv-home');if(box)box.innerHTML=o.providers.slice(0,3).map(p=>{const known=p.left_usd!=null;
return '<article class="p-card p-tile"><h4>'+pvLogo(p)+pvE(p.name)+'</h4><div class="p-big"><b>'+(known?usd(p.left_usd):'—')+'</b><span'+(p.state==='low'?' class="amber"':p.state==='empty'?' class="red"':'')+'>'+(known?(pvLabel[p.state]||'de solde'):'solde non lu')+'</span></div>'
+'<dl class="p-kv"><div><dt>Dépensé en 7 jours</dt><dd>'+(p.spent_7d_usd?usd(p.spent_7d_usd):'0 $')+'</dd></div><div><dt>Tient encore</dt><dd>'+(p.days_left==null&&known&&!p.spent_7d_usd?'pas d’usage récent':pvDays(p.days_left))+'</dd></div></dl></article>'}).join('')};
window.PV_CARD=p=>{const why=p.error?'lecture impossible ('+p.error+')':(p.readable?[p.left_native,p.note].filter(Boolean).join(' · '):(p.note||''));
const known=p.left_usd!=null,label=pvLabel[p.state];
return '<article class="p-card p-prov-card"><h4>'+pvLogo(p)+pvE(p.name)+'</h4><p class="role">'+pvE(p.role)+'</p>'
+'<div class="p-big'+(known?'':' none')+'"><b>'+(known?usd(p.left_usd):'Solde non lu')+'</b>'+(label?'<span class="'+(p.state==='empty'?'red':'amber')+'">'+label+'</span>':'')+'</div>'
+'<p class="why">'+(pvE(why)||'&nbsp;')+'</p>'
+'<dl><div><dt>Dépensé en 7 jours</dt><dd>'+(p.spent_7d_usd?usd(p.spent_7d_usd):'0 $')+'</dd></div><div><dt>Tient encore</dt><dd>'+pvDays(p.days_left)+'</dd></div></dl></article>'};"""
CARD_JS += "\n" + cost_modes.JS


# The Portal's own greys (engine ui/style.css: --main-bg #171717 behind the pane, cards #212121) and the margins of the
# « Développement » page next to it, so that both panels line up.
CSS = "<style>" + cost_modes.CSS + """
:root{--bg:#171717;--paper:#212121;--surface:#212121;--ink:#ececec;--ink2:#c8c8c8;--mute:#9b9b9b;
--rule:rgba(255,255,255,.07);--rule2:rgba(255,255,255,.14);--accent:#fff;--amber:#e3a63b;--red:#f25c5c;
--c1:#3987e5;--c2:#d95926;--pt:#4a4a4a;--l3:#2a2a2a;--sel:#353535;--track:#383838;
--sans:ui-sans-serif,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
html{color-scheme:dark}
body.portal{background:var(--bg);color:var(--ink);font:14px/1.5 var(--sans)}
.portal ::selection{background:rgba(255,255,255,.18)}
.portal *{scrollbar-width:thin;scrollbar-color:#3a3a3a transparent}
.portal :focus-visible{outline:2px solid rgba(255,255,255,.4);outline-offset:2px}
.portal .wrap{max-width:1160px;padding:0 24px}.portal main.wrap{padding-top:18px;padding-bottom:20px}
.portal h2,.portal h3,.portal h4{font-family:var(--sans);letter-spacing:-.005em;margin:0}
.portal .amber{color:var(--amber);font-size:inherit}.portal small.amber{font-size:12px}.portal .red{color:var(--red)}
.portal small{font-size:12px}.portal b{font-weight:600}
/* navigation bar: only when the page is opened outside the Portal */
.portal nav{position:sticky;top:0;background:var(--bg);border-bottom:0;padding:14px 0 10px}
html.framed .portal>nav{display:none}
.portal .seg{background:var(--paper);border:0;border-radius:999px;padding:3px;gap:2px}
.portal .seg a,.portal .seg button{border-radius:999px;color:var(--ink2);padding:7px 13px;font-weight:500}
.portal .seg a:hover,.portal .seg button:hover{background:var(--l3);color:var(--ink)}
.portal .seg a.on,.portal .seg button.on{background:var(--sel);color:#fff}
.portal .seg .ic{display:none}.portal .seg .ct{background:none;border:0;color:var(--mute);padding:0}
.portal .tools{margin-left:0;width:100%;gap:14px;flex-wrap:wrap}
.portal input[type=search]{flex:1 1 180px;max-width:440px;background:var(--paper);border:0;border-radius:999px;padding:9px 16px}
.portal .tools .run{margin-left:auto;display:flex;align-items:center;gap:12px;flex-direction:row-reverse;padding:0}
.portal #runbtn{background:var(--paper);color:var(--ink);border:0;border-radius:999px;padding:10px 18px;font-weight:500}
.portal #runstate{margin:0;min-height:0}
/* shared pieces */
.p-head{display:flex;align-items:baseline;justify-content:space-between;gap:6px 20px;flex-wrap:wrap;margin:32px 0 12px;min-height:26px}
.pane>.p-head:first-child,.p-list>.p-head{margin-top:0}
.p-head h2{font-size:18px;font-weight:500}.p-sum{color:var(--mute);font-size:13px}.p-sum b{color:var(--ink)}
.p-card{background:var(--paper);border-radius:20px;min-width:0}
.p-card>header{padding:0;display:flex;align-items:center;gap:10px}
.p-bar{position:relative;display:block;height:4px;border-radius:2px;background:var(--track)}
.p-bar>i{display:block;height:100%;border-radius:2px;background:var(--ink)}
.p-bar>u{position:absolute;top:-3px;width:2px;height:10px;margin-left:-1px;border-radius:1px;background:var(--amber)}
.p-big{display:flex;align-items:baseline;gap:8px;min-width:0}.p-big b{font-size:24px;letter-spacing:-.02em;line-height:1.2;white-space:nowrap}
.p-big span{color:var(--mute);font-size:13px}.p-big span.amber{color:var(--amber)}.p-big span.red{color:var(--red)}
.p-off{color:var(--mute);margin:0}
.portal .lock{display:inline-flex;align-items:center;justify-content:center;width:32px;height:32px;padding:0;border-radius:999px;color:var(--ink);transition:background .15s}
.portal .lock svg{width:15px;height:15px}.portal .lock:hover{background:var(--sel)}
.portal .lock[data-locked="1"] .body{fill:currentColor}.portal .lock[data-locked="0"]{color:#858585}
.portal .lock[data-locked="0"]:hover{color:var(--ink)}
.portal .lock.flip svg{animation:lk .28s ease}@keyframes lk{40%{transform:scale(.8)}100%{transform:scale(1)}}
@media (prefers-reduced-motion:reduce){.portal *{animation:none!important;transition:none!important}}
/* logos and drawings */
.lg{display:inline-block;width:16px;height:16px;flex:none;background:center/contain no-repeat;font-style:normal}
.lg.mono{display:inline-grid;place-items:center;border-radius:50%;background:#3a3a3a;color:#bbb;font-size:10px;font-weight:600;line-height:1}
.p-art{display:block;width:134px;height:84px}
.dots{display:inline-flex;gap:2px;flex:none}.dots i{width:5px;height:4px;border-radius:2px;background:#484848}.dots i.on{background:#e8e8e8}
.p-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
/* task pages: one card per task */
.p-fam+.p-fam{margin-top:34px}.p-fam h3{font-size:15px;font-weight:600;margin-bottom:14px}
.p-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;grid-auto-flow:dense}
.p-task{position:relative;min-width:0;border-radius:20px;overflow:hidden;background:var(--paper) radial-gradient(260px 200px at 76px 50%,color-mix(in srgb,var(--t) var(--a),transparent),transparent)}
.p-task details{height:100%}
.p-task summary{display:grid;grid-template-columns:152px minmax(0,1fr);align-items:center;height:100%;cursor:pointer;list-style:none;transition:background .15s}
.p-task summary::-webkit-details-marker{display:none}.p-task summary:hover{background:rgba(255,255,255,.025)}
.p-task summary:focus-visible{outline-offset:-2px;border-radius:20px}
.p-task summary>.p-art{justify-self:center}
.p-in{display:flex;flex-direction:column;align-self:stretch;min-width:0;min-height:176px;padding:18px 20px 16px 8px}
.p-title{font-size:16px;font-weight:600;line-height:22px;margin-bottom:12px;padding-right:32px}
.p-task>.lock{position:absolute;right:12px;top:13px}
.p-m{display:grid;grid-template-columns:16px minmax(0,2.3fr) minmax(0,1fr) 28px;gap:8px;align-items:center;height:26px;color:var(--mute);font-size:13.5px}
.p-m b{font-weight:400;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.p-m .lg{opacity:.65}
.p-m u{height:4px;border-radius:2px;background:#333;overflow:hidden}.p-m u i{display:block;height:100%;border-radius:2px;background:#6a6a6a}
.p-m em{font-style:normal;text-align:right;font-variant-numeric:tabular-nums}
.p-m.me{color:#fff;font-weight:600}.p-m.me b{font-weight:600}.p-m.me .lg{opacity:1}.p-m.me u{height:6px;border-radius:3px}.p-m.me u i{border-radius:3px;background:var(--t)}
.p-task details:not([open]) .x{display:none}
.p-foot{display:flex;justify-content:space-between;gap:12px;margin-top:auto;padding-top:12px;color:var(--mute);font-size:12.5px;white-space:nowrap}
.p-foot>span:first-child{display:flex;align-items:center;gap:6px;min-width:0;overflow:hidden;text-overflow:ellipsis}.p-foot .lg{width:13px;height:13px;font-size:8.5px}
.p-none{color:var(--mute)}
.p-solo{display:flex;align-items:center;gap:7px;color:var(--ink2);font-size:13px;white-space:nowrap;min-width:0}.p-solo b{font-weight:400;overflow:hidden;text-overflow:ellipsis}.p-solo .lg{width:14px;height:14px}.p-solo .dots{margin-left:auto}
.p-grid.small{grid-template-columns:repeat(3,minmax(0,1fr))}
.small .p-task{background-image:radial-gradient(170px 120px at 46px 50%,color-mix(in srgb,var(--t) 20%,transparent),transparent)}
.small .p-task summary{grid-template-columns:92px minmax(0,1fr)}.small summary>.p-art{width:80px;height:50px}
.small .p-in{min-height:92px;padding:18px 16px 16px 4px;justify-content:center}.small .p-title{font-size:14.5px;margin-bottom:4px;padding-right:26px}
.small .p-foot{display:none}.small .p-task>.lock{top:12px;right:8px}
.p-grid .p-task:has(details[open]){grid-column:1/-1;background-image:radial-gradient(300px 260px at 76px 110px,color-mix(in srgb,var(--t) var(--a),transparent),transparent)}
.p-task details[open]{height:auto}.p-task details[open]>summary{height:auto}
.p-more{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:20px 40px;margin:0 20px;padding:18px 0 20px;border-top:1px solid var(--rule)}
.p-more dl,.p-level dl,.p-prov-card dl{margin:0}
.p-more dt,.p-more h4{color:var(--mute);font-size:12.5px;font-weight:400}.p-more dl>div+div{margin-top:12px}.p-more dd{margin:3px 0 0;font-size:13px;color:var(--ink2)}
.p-more h4{margin-bottom:6px}.p-more ol{margin:0;padding:0;list-style:none}
.p-more li{display:grid;grid-template-columns:16px minmax(0,1fr) auto;gap:10px;align-items:start;padding:5px 0;font-size:13.5px;color:var(--ink2)}
.p-more li:first-child{color:#fff}.p-more li .lg{margin-top:2px}.p-more li small{display:block;color:var(--mute)}.p-more li em{font-style:normal;color:var(--mute);white-space:nowrap}
.p-fam:not(:has(.p-task:not(.hide))){display:none}
.p-list:not(:has(.p-task:not(.hide)))::after{content:"Aucun résultat dans cette page.";color:var(--mute)}
/* overview */
.p-levels{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.p-level{padding:12px 18px 14px;background-image:radial-gradient(240px 180px at 70px 90px,color-mix(in srgb,var(--t) var(--a),transparent),transparent)}
.p-who{display:flex;align-items:center;gap:14px;margin:8px 0 0 -8px}.p-who .p-art{width:104px;height:65px;flex:none}.p-who>div{min-width:0}
.p-who h3 .lg{margin-right:7px;vertical-align:-2px}.p-level dd .lg{width:13px;height:13px;margin-right:6px;vertical-align:-2px;font-size:8.5px}
.p-level>header{color:var(--mute);font-size:13px}.p-level>header span{color:var(--ink);font-weight:600}
.p-level>header .lock{margin:0 -8px 0 auto}
.p-level h3{font-size:17px;font-weight:600;line-height:1.3;letter-spacing:-.01em;margin:0 0 5px}
.p-effort{display:flex;flex-wrap:wrap;align-items:center;gap:2px 8px;color:var(--mute);font-size:12.5px}
.p-duo{display:flex;justify-content:space-between;margin:20px 0 9px}.p-duo div{display:flex;align-items:baseline;gap:6px}
.p-duo b{font-size:17px}.p-duo span{color:var(--mute);font-size:12.5px}
.p-level dl{margin-top:16px;font-size:13px}
.p-level dl>div{display:grid;grid-template-columns:90px minmax(0,1fr);gap:10px;padding:3px 0}
.p-level dt,.p-prov-card dt{color:var(--mute)}.p-level dd{margin:0;color:var(--ink2)}
.p-level dd b{color:var(--ink)}
.p-tiles{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.p-tile{padding:14px 18px}.p-tile h4 .lg{width:14px;height:14px;margin-right:7px;vertical-align:-2px}.p-tile h4{font-size:13px;font-weight:400;color:var(--ink2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.p-tile .p-big{margin:4px 0 10px}.p-tile p{display:flex;gap:4px;margin:10px 0 0;color:var(--mute);font-size:12.5px}
.p-tiles.three{grid-template-columns:repeat(3,minmax(0,1fr))}.p-tile h4 .lg.mono{vertical-align:top;margin-top:2px}
.p-kv{margin:12px 0 0;padding-top:8px;border-top:1px solid var(--rule);font-size:12.5px}.p-kv>div{display:flex;justify-content:space-between;gap:8px;padding:2px 0}.p-kv dt{color:var(--mute)}.p-kv dd{margin:0}
.p-link{background:none;border:0;padding:4px 0;color:var(--mute);font:inherit;cursor:pointer}.p-link:hover{color:var(--ink)}
.p-rs{margin:12px 0 0;padding-top:4px;border-top:1px solid var(--rule)}.p-rs>div{padding:8px 0 0}
.p-rs dt{color:var(--mute);font-size:12px}.p-rs dd{margin:2px 0 0;font-size:13px;line-height:1.4}
.p-rs b,.p-rsl b{font-weight:500}.p-rs small,.p-rsl small{display:block;color:var(--mute);font-size:12px}
.p-rsl{margin:10px 0 0;color:var(--mute);font-size:12.5px}.p-rsl small{display:inline;margin-left:6px}
[data-rs] .has{color:var(--amber)}[data-rs] .none{color:var(--mute);font-weight:400}
.p-arena h3{font-size:14px;font-weight:500}
.portal .small-seg button{padding:6px 12px;font-size:12.5px}
.portal .gl{stroke:rgba(255,255,255,.05)}.portal .ax{stroke:rgba(255,255,255,.22)}.portal .ll{fill:#fff}
.portal .tip{background:#303030;border:0;border-radius:10px;padding:8px 11px;box-shadow:none}
.p-arena{padding:12px 18px 6px}.p-arena>header{justify-content:space-between;min-height:34px}.p-arena>header small{color:var(--mute)}
.p-arena ul{list-style:none;margin:0;padding:0}
.p-arena li{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:6px 0}.p-arena li+li{border-top:1px solid var(--rule)}
.p-arena li>span{display:flex;align-items:center;gap:12px;min-width:0}.p-arena li>span>span{display:flex;flex-direction:column;line-height:1.35;min-width:0}.p-arena li small{color:var(--mute)}.p-arena li b{font-weight:500}
.p-arena em{font-style:normal;min-width:26px;text-align:right;color:var(--mute);font-size:15px}.p-arena em::before{content:"n°";font-size:11px;margin-right:1px}
.p-arena em.one{color:var(--ink);font-weight:600}
/* subscriptions */
.p-subs{display:grid;gap:14px}.p-sub{position:relative;padding:18px 20px 16px 152px;background-image:radial-gradient(260px 220px at 76px 96px,color-mix(in srgb,var(--t) var(--a),transparent),transparent)}
.p-emblem{position:absolute;left:0;top:0;width:152px;height:192px;display:grid;place-items:center}.p-emblem .lg{width:56px;height:56px;font-size:26px}
.p-sub>header{min-height:24px}.p-sub>header h3{font-size:16px;font-weight:600}.p-sub>header>span{color:var(--mute);font-size:13px}
.p-past{margin-left:auto;display:flex;align-items:flex-end;gap:4px;height:22px}.p-past i{width:7px;border-radius:2px;background:#5a5a5a}
.p-past small{color:var(--mute);margin-right:5px;line-height:1}
.p-gauge{margin:10px 0 18px}.p-gauge .p-bar{height:6px;border-radius:3px;margin-top:8px}.p-gauge .p-bar>i{border-radius:3px}
.p-figs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px 20px}
.p-figs div{display:flex;flex-direction:column}.p-figs div>span{color:var(--mute);font-size:12.5px}.p-figs b{font-size:17px;letter-spacing:-.01em}.p-figs small{color:var(--mute)}
.p-usage>div{display:flex;flex-wrap:wrap;gap:2px 22px;margin-top:14px}
.portal .p-fold{margin:16px -20px -16px -152px;border-top:1px solid var(--rule)}
.p-fold>summary,.portal .fold>summary{list-style:none;cursor:pointer;padding:12px 18px;color:var(--ink2);font:400 13px/1.5 var(--sans);border:0;margin:0}
.p-fold>summary::-webkit-details-marker,.portal .fold>summary::-webkit-details-marker{display:none}
.p-fold>summary::before,.portal .fold>summary::before{content:"";display:inline-block;width:6px;height:6px;margin:0 11px 2px 1px;border:solid var(--mute);border-width:0 1.5px 1.5px 0;transform:rotate(-45deg);transition:transform .15s}
.p-fold[open]>summary::before,.portal .fold[open]>summary::before{transform:translateY(-2px) rotate(45deg)}
.p-fold>summary:hover,.portal .fold>summary:hover{color:#fff}
.p-tw,.portal .tw{overflow-x:auto;padding:0 18px 10px}
.portal table{font-size:13px}.portal th{color:var(--mute);font-size:12px;font-weight:400;letter-spacing:0;text-transform:none;border-bottom:1px solid var(--rule2);padding:6px 14px 8px 0}
.portal td{border-bottom:1px solid var(--rule);padding:8px 14px 8px 0}.portal tbody tr:last-child td{border-bottom:0}
.portal th:last-child,.portal td:last-child{padding-right:0}.portal .p-tw table{min-width:620px}
.p-extra{margin-top:12px;display:grid;gap:12px}
.portal .fold{background:var(--paper);border-radius:20px;margin:0}.portal .fold>summary{font-size:14px;color:var(--ink);padding:13px 18px}
.portal .fold>p{margin:0;padding:0 18px 12px}
.portal .planforms{margin:0;padding:0 18px 18px;gap:12px}
.portal .planform{background:var(--l3);border:0;border-radius:12px;padding:14px 16px}
.portal .planform input{background:var(--bg);border:0;border-radius:8px;padding:8px 10px}
.portal .pf-actions button{border:0;border-radius:999px;background:var(--sel);color:var(--ink);padding:8px 14px}
.portal .pf-actions button[type=submit]{background:#ececec;color:#171717}
/* prepaid providers */
.p-provs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.p-prov-card{padding:14px 18px;display:flex;flex-direction:column}.p-prov-card h4{display:flex;align-items:center;gap:9px;font-size:15px;font-weight:600;margin-bottom:4px}.p-prov-card h4 .lg{width:18px;height:18px}
.p-prov-card p{margin:0;color:var(--mute);font-size:12.5px}.p-prov-card .role{min-height:38px}
.p-prov-card .p-big{margin-top:12px}.p-prov-card .p-big.none b{font-size:16px;line-height:29px;font-weight:500;color:var(--ink2);letter-spacing:0}
.p-prov-card dl{margin-top:auto;padding-top:12px;font-size:13px}.p-prov-card dl>div{display:flex;justify-content:space-between;padding:2px 0}.p-prov-card dd{margin:0}
.portal #locknote{background:#303030;border:0;border-radius:14px;padding:12px 16px}
.portal footer{border-top:0;padding:4px 0 24px}.portal .foot-figs{color:var(--mute);margin:0}
@media (max-width:900px){.p-grid{grid-template-columns:minmax(0,1fr)}.p-grid.small{grid-template-columns:repeat(2,minmax(0,1fr))}
.p-levels,.p-split{grid-template-columns:minmax(0,1fr)}.p-tiles,.p-provs,.p-figs{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (min-width:641px){.p-task details[open] .p-m{grid-template-columns:16px 200px minmax(0,1fr) 28px}}
@media (max-width:640px){.portal .wrap{padding:0 14px}
.p-task summary{grid-template-columns:104px minmax(0,1fr)}.p-art{width:92px;height:58px}.p-in{padding:15px 15px 14px 4px}
.p-task{background-image:radial-gradient(190px 180px at 52px 50%,color-mix(in srgb,var(--t) var(--a),transparent),transparent)}
.p-m{grid-template-columns:16px minmax(0,2.3fr) minmax(0,.7fr) 26px;gap:8px}.p-task>.lock{right:8px;top:10px}
.p-grid.small{grid-template-columns:minmax(0,1fr)}.p-more{grid-template-columns:minmax(0,1fr);gap:16px;margin:0 15px}
.p-provs,.p-tiles.three{grid-template-columns:minmax(0,1fr)}.p-prov-card .role{min-height:0}.p-tile{padding:12px 14px}.p-gauge .p-big{flex-wrap:wrap;gap:0 8px}
.p-sub{padding:14px 16px}.p-emblem{display:none}.portal .p-fold{margin:14px -16px -14px}
.p-past small{display:none}.p-sub>header{gap:8px}.p-sub>header h3,.p-sub>header>span{white-space:nowrap}}
/*logos*/</style><script>if(window.parent!==window)document.documentElement.classList.add('framed')</script>"""
CSS = CSS.replace("/*logos*/", art.css())
