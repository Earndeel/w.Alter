"""Telegram side of the alerts: one message per piece of news with its buttons (2026-10-16 owner's format: header
« W.Alter Router — dd/mm », the router's category named, short readable lines, OpenRouter price, decision models on
three axes with a recommendation for his stack, plan news), sent through Walter's Telegram door
(`walter-telegram send`, core/interfaces/telegram, since 2026-11-10); the clicks come back through it as
`walter-router button` (alerts already sent by Hermes' bot keep their Hermes plugin handler)."""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone

from walter_router.analysis import catalog
from walter_router.analysis import media
from walter_router.analysis.alerts import pending

ROLE_LABELS = {"value": "ratio", "budget": "budget", "action": "action", "default": "défaut", "premium": "premium",
               "ugc": "UGC"}


def _challenger_line(conn, a: dict) -> str:
    e = a["evidence"]
    if "challenger" in e:  # alert recorded before 004 (single board)
        return f'[{a["alert_id"]}] {e["task_label"]} : {e["challenger"]} dépasse {e["pinned"]} (+{e["delta"]:.0f})'
    if "boards" not in e:
        return f'[{a["alert_id"]}] {a["task"]} : ton favori {e.get("pinned")} n\'apparaît dans aucun classement.'
    task = conn.execute("select interface, modes from models.tasks where task = %s", (a["task"],)).fetchone()
    c = catalog.card(conn, a["subject"], task["interface"], task["modes"])
    pinned = catalog.card(conn, e["pinned"], task["interface"], task["modes"])["name"]
    role = ROLE_LABELS.get(e.get("role"), "")
    gains = ", ".join(f'+{b["delta"]:.0f} {_short_board(name)} #{b["rank"]}' for name, b in e["boards"].items())
    return (f'[{a["alert_id"]}] {e["task_label"]}{f" ({role})" if role else ""} : {catalog.icon(c)} {c["name"]} dépasse {pinned} '
            f'({gains}) — {catalog.price_text(c)} — {", ".join(catalog.PROVIDERS.get(p, p) for p in c["providers"]) or "aucun provider"}')


def _short_board(name: str) -> str:
    return name.replace("text_to_", "t2").replace("image_to_", "i2").replace("_", " ")


def _fr(x, digits: int) -> str:
    return f"{x:.{digits}f}".replace(".", ",") if x is not None else "?"


def _head(c: dict) -> str:
    short = media.short_modes(c["modes"]) if c.get("modes") else ""
    modes = f' · {short}' if short else ""
    return f'{catalog.icon(c)} {c["name"]}{modes}'


def _money_line(c: dict) -> str:
    prov = ", ".join(catalog.PROVIDERS.get(p, p) for p in c.get("providers") or [])
    return f'💰 {catalog.price_text(c)}' + (f' — {prov}' if prov else "")


def _why(e: dict) -> str | None:
    return ("🔎 " + " ; ".join(str(w) for w in e["why"][:3])) if e.get("why") else None


# ── Decision cards (owner 2026-12-01: « plus synthétique, avec des informations claires pour une décision éclairée
# quand je clique sur les boutons proposés »). Every message has the same shape: the question in one line, at most
# three facts (quality, cost, usable), one verdict, then what each button does. Details stay in the library page.

def _pin(conn, task: str, role: str | None) -> str | None:
    row = conn.execute("select pinned_model_id from models.preferences where task = %s and role = %s",
                       (task, role or "default")).fetchone()
    return row and row["pinned_model_id"]


def _standing(conn, task: str, model_id: str | None) -> dict | None:
    """The model's line in the task's latest ranking: {rank, composite, callable, providers}."""
    if not model_id:
        return None
    row = conn.execute("select doc from models.latest_dossiers where task = %s", (task,)).fetchone()
    base = model_id.partition("/")[0]
    return next((r for r in ((row and row["doc"]) or {}).get("ranking") or [] if r.get("model_id") == base), None)


def _plans(c: dict) -> str:
    return ", ".join(catalog.PROVIDERS.get(s, s) for s in c.get("subscriptions") or [])


def _cost(c: dict, cur: dict | None) -> tuple[str, int | None]:
    """One cost line comparing the proposed model with the one in use, and its sign: -1 cheaper, 0 same, +1 dearer."""
    new_inc, cur_inc = bool(c.get("subscriptions")), bool(cur and cur.get("subscriptions"))
    if cur is not None and new_inc and cur_inc:
        return f"💰 Coût : inclus dans vos abonnements ({_plans(c)}), comme {cur['name']}", 0
    if cur is not None and new_inc:
        return f"💰 Coût : inclus dans votre abonnement {_plans(c)} ; {cur['name']} est payé à l'usage", -1
    if cur is not None and cur_inc and _per_m(c) is None and not c.get("prices"):
        return "💰 Coût : prix non publié", None
    if cur is not None and cur_inc:
        return (f"💰 Coût : payé à l'usage ({catalog.price_text(c)}) alors que {cur['name']} est inclus dans "
                f"un abonnement", 1)
    if c.get("prices") and cur and cur.get("prices"):          # media: per second / per image, cheapest offer each
        lo = min(v["price"] for v in c["prices"].values())
        lo_cur = min(v["price"] for v in cur["prices"].values())
        unit = catalog.UNIT_SHORT.get(next(iter(c["prices"].values())).get("unit") or "", "$")
        r = lo / lo_cur if lo_cur else None
        return (f"💰 Coût : dès {catalog.money(lo)} {unit} contre {catalog.money(lo_cur)} {unit}"
                + (f" ({_ratio_fr(r)})" if r else ""), _sign(r))
    mine, theirs = _per_m(c), _per_m(cur) if cur else None
    if mine is None:
        return "💰 Coût : prix non publié", None
    if not theirs:
        return f"💰 Coût : {catalog.price_text(c)}", None
    r = mine / theirs
    return f"💰 Coût : {_ratio_fr(r)} ({catalog.price_text(c)} contre {catalog.price_text(cur)})", _sign(r)


def _sign(r: float | None) -> int | None:
    return None if r is None else 0 if 0.9 <= r <= 1.1 else (1 if r > 1 else -1)


def _ratio_fr(r: float) -> str:
    return "même prix" if 0.9 <= r <= 1.1 else f"{_fr(r, 1)}× plus cher" if r > 1 else f"{_fr(1 / r, 1)}× moins cher"


def _usable(conn, a: dict, c: dict) -> list[str]:
    via = (a.get("evidence") or {}).get("callable_via")
    if via is None:
        st = _standing(conn, a["task"], a["subject"]) if a.get("task") else None
        via = (st or {}).get("providers") if st and st.get("callable") is not False else ([] if st else c.get("providers"))
    return [catalog.PROVIDERS.get(p, p) for p in via or []]


def _verdict(gain: float | None, cost: int | None, usable: bool, caveat: str | None) -> str:
    if not usable:
        return "⛔ Pas encore utilisable : aucun fournisseur branché, le changement ne pourrait pas s'exécuter."
    if gain is None:
        return "⚖️ À peser : pas encore mesuré sur le même classement que le modèle actuel."
    g = f"+{_fr(gain, 0)} point{'s' if round(gain) > 1 else ''}"
    if gain < 1:
        return ("✅ Recommandé : même qualité pour moins cher." if cost == -1 else
                "⛔ Déconseillé : gain de qualité négligeable.")
    if cost == 1:
        return (f"⛔ Déconseillé : {g} seulement, pour un coût plus élevé." if gain < 5 else
                f"⚖️ À peser : {g} de qualité, mais plus cher.")
    if caveat:
        return f"⚖️ À peser : {g} de qualité, mais voir l'avertissement."
    return f"✅ Recommandé : {g} de qualité" + (", et moins cher." if cost == -1 else ", sans surcoût." if cost == 0 else ".")


def _obsolete(conn, a: dict) -> str | None:
    """A proposal overtaken since it was sent (the padlock moved the task, or another answer did): clicking « Passer »
    would put back a model the router already left. Said instead of the comparison, with « Vu » only."""
    if a["kind"] not in ("challenger", "new_best", "tier") or conn is None:
        return None
    e = a.get("evidence") or {}
    task, role = (("general", a.get("role")) if a["kind"] == "tier" else (a["task"], a.get("role") or "default"))
    now = _pin(conn, task, role)
    was = e.get("pinned") or e.get("previous") or e.get("current")
    if not now or not was:
        return None
    if now.partition("/")[0] == (a["subject"] or "").partition("/")[0]:
        return f"ℹ️ Déjà en place : {_pin_name(conn, now)} est utilisé."
    if now.partition("/")[0] != was.partition("/")[0]:
        where = f"le niveau {a.get('role')}" if a["kind"] == "tier" else "la tâche"
        return f"ℹ️ Plus d'actualité : {where} utilise maintenant {_pin_name(conn, now)}."
    return None


def _effects(kind: str, new: str, cur: str, where: str, extra: str = "", usable: bool = True) -> list[str]:
    keep = f"✖️ Garder : {cur} reste ; la proposition est close."
    return ["", f"✅ Passer : {where} utilise {new} dès maintenant{extra}.", keep] if usable else ["", keep]


def _ord(n) -> str:
    return f"{n}{'er' if n == 1 else 'e'}"


def _unusable(conn, a: dict) -> bool:
    """A proposal nobody could run (no provider wired): only « Garder » is offered."""
    if a["kind"] not in ("challenger", "new_best") or conn is None or not a.get("task"):
        return False
    task = conn.execute("select interface, modes from models.tasks where task = %s", (a["task"],)).fetchone()
    return bool(task) and not _usable(conn, a, catalog.card(conn, a["subject"], task["interface"], task["modes"]))


def _title(task_label: str, role: str | None) -> str:
    return f"🎯 {task_label}" + (f" · {role}" if role else "")


def _proposal(conn, a: dict, c: dict, cur: dict, task_label: str, role: str | None, gain: float | None,
              quality: str, caveat: str | None = None, where: str | None = None, extra: str = "") -> list[str]:
    gone = _obsolete(conn, a)
    head = [_title(task_label, role), f"{catalog.icon(c)} {c['name']} à la place de {cur['name']} ?"]
    if gone:
        return head + ["", gone, "", "👁️ Vu : retire la notification, rien ne change."]
    usable = _usable(conn, a, c)
    cost, sign = _cost(c, cur)
    lines = head + ["", quality, cost,
                    f"🔌 Utilisable via {', '.join(usable)}" if usable else "🔌 Aucun fournisseur branché"]
    if caveat:
        lines.append(f"⚠️ {caveat}")
    note = (a.get("evidence") or {}).get("agent_note")
    lines += ["", _verdict(gain, sign, bool(usable), caveat)] + ([f"🧠 {str(note)[:240]}"] if note else [])
    return lines + _effects(a["kind"], c["name"], cur["name"], where or "la tâche", extra, bool(usable))


def _ranks(r: dict | None, r_cur: dict | None) -> str:
    if r and r_cur and r.get("rank") and r_cur.get("rank"):
        return f" — {_ord(r['rank'])} contre {_ord(r_cur['rank'])}"
    return ""


def _challenger_group(conn, group: list[dict]) -> list[str]:
    """One new model beating one of the owner's choices (several roles of one task are one message)."""
    a0 = group[0]
    e = a0["evidence"]
    task = conn.execute("select label, interface, modes, requirements from models.tasks where task = %s",
                        (a0["task"],)).fetchone()
    c = catalog.card(conn, a0["subject"], task["interface"], task["modes"])
    cur = catalog.card(conn, e["pinned"], task["interface"], task["modes"])
    roles = []
    for a in group:
        pref = conn.execute("select label from models.preferences where task = %s and role = %s",
                            (a["task"], a.get("role") or "default")).fetchone()
        r = (pref and pref["label"]) or ("" if (a.get("role") or "default") == "default"
                                          else ROLE_LABELS.get(a.get("role"), a.get("role")))
        if r and r not in roles:
            roles.append(r)
    comp = e.get("composite") or {}
    boards = [b for b in (e.get("all_boards") or {}).values() if b.get("challenger") is not None and b.get("pinned") is not None]
    won = sum(1 for b in boards if b["challenger"] > b["pinned"])
    if comp.get("challenger") is not None and comp.get("pinned") is not None:
        gain = comp["challenger"] - comp["pinned"]
        ranks = f" — {_ord(comp['rank'])} contre {_ord(comp['pinned_rank'])}" if comp.get("rank") and comp.get("pinned_rank") else ""
        quality = f"🏆 Qualité : {comp['challenger']:.0f} contre {comp['pinned']:.0f}{ranks}"
        if len(boards) > 1:
            quality += f" (meilleur sur {won} classement{'s' if won > 1 else ''} sur {len(boards)})"
    else:
        gain, quality = None, "🏆 Qualité : pas encore mesurée face au modèle actuel"
    caveat = ((task["requirements"] or {}).get("on_change"))
    return _proposal(conn, a0, c, cur, task["label"], ", ".join(roles) or None, gain, quality, caveat)


def _new_best(conn, a: dict, task: dict) -> list[str]:
    e = a["evidence"]
    c = catalog.card(conn, a["subject"], task["interface"], task["modes"])
    cur = catalog.card(conn, e["previous"], task["interface"], task["modes"]) if e.get("previous") else \
        {**c, "name": e.get("previous_name") or "le modèle actuel", "subscriptions": [], "prices": {},
         "price_in_1m": None}
    if e.get("score") is not None:
        gain = e["score"] - (e.get("previous_score") or 0) if e.get("previous_score") is not None else None
        r, r_cur = _standing(conn, a["task"], a["subject"]), _standing(conn, a["task"], e.get("previous"))
        quality = (f"🏆 Qualité : {e['score']:.0f} contre {e['previous_score']:.0f}{_ranks(r, r_cur)}"
                   if e.get("previous_score") is not None else f"🏆 Qualité : {e['score']:.0f}")
    else:
        gain, quality = None, f"🧪 Qualité : version plus récente de {cur['name']}, pas encore classée sur ce benchmark"
    return _proposal(conn, a, c, cur, task["label"], None, gain, quality,
                     (task.get("requirements") or {}).get("on_change"))


def _tier(conn, a: dict) -> list[str]:
    e = a["evidence"]
    model_id, _, variant = a["subject"].partition("/")
    c = catalog.card(conn, model_id, "chat")
    c = {**c, "name": f"{c['name']} ({variant})" if variant else c["name"]}
    cur_id, _, cur_var = (e.get("current") or "").partition("/")
    cur = catalog.card(conn, cur_id, "chat") if cur_id else {**c, "name": "le modèle actuel"}
    cur = {**cur, "name": f"{cur['name']} ({cur_var})" if cur_var else cur["name"]}
    gain = e["score"] - e["current_score"] if e.get("current_score") is not None and e.get("score") is not None else None
    quality = (f"🏆 Qualité : {_fr(e['score'], 1)} contre {_fr(e['current_score'], 1)} au score AA"
               if gain is not None else f"🏆 Qualité : {_fr(e.get('score'), 1)} au score AA")
    if e.get("real_cost") is not None:
        quality += f" · {_fr(e['real_cost'], 3)} $ par tâche"
    spent = e.get("when_quota_spent")
    extra = f" (repli {_pin_name(conn, spent)} quand le quota est épuisé)" if spent else ""
    return _proposal(conn, a, c, cur, f"Niveau texte {e['level']}", None, gain, quality,
                     where=f"le niveau {e['level']}", extra=extra)


def _nerf(conn, a: dict, task: dict | None) -> list[str]:
    e = a["evidence"]
    c = catalog.card(conn, a["subject"], task["interface"] if task else "chat")
    drops = "; ".join(f'{_board_fr(catalog.BOARDS.get(d["board"].partition(":")[0], d["board"].partition(":")[0]) + " " + d["board"].partition(":")[2])} '
                      f'{d["before"]:.0f} → {d["after"]:.0f} ({(d["after"] - d["before"]) / d["before"] * 100:+.0f} %)'
                      .replace(".", ",").replace("(-", "(−") for d in e["drops"][:2] if d.get("before"))
    lines = [f"📉 {c['name']} en baisse — {task['label'] if task else a['task']}", f"   {drops}", ""]
    now = _pin(conn, a["task"], "default") if a.get("task") else None
    if now and now.partition("/")[0] != a["subject"]:
        return lines + [f"ℹ️ Plus d'actualité : la tâche utilise maintenant {_pin_name(conn, now)}.", "",
                        "👁️ Vu : retire la notification, rien ne change."]
    st = _standing(conn, a["task"], a["subject"]) if a.get("task") else None
    locked = conn.execute("select bool_or(locked) l from models.preferences where task = %s", (a["task"],)).fetchone()
    if st and st.get("rank") == 1:
        lines.append("✅ Reste n°1 de la tâche : rien à faire.")
    elif st and st.get("rank"):
        lines.append(f"ℹ️ Désormais {st['rank']}e de la tâche : "
                     + ("le cadenas est fermé, le Router vous proposera le meilleur au prochain cycle."
                        if locked and locked["l"] else "cadenas ouvert, le Router passera seul sur le meilleur."))
    else:
        lines.append("ℹ️ Le Router réévalue la tâche au prochain cycle.")
    return lines + ["", "👁️ Vu : retire la notification, rien ne change."]


def _pareto(conn, a: dict) -> list[str]:
    e = a["evidence"]
    model_id, _, variant = a["subject"].partition("/")
    c = catalog.card(conn, model_id, "chat")
    used = [r["role"] for r in conn.execute("""select role from models.preferences where task = 'general'
                                               and split_part(pinned_model_id, '/', 1) = %s order by role""", (model_id,))]
    why = (e.get("why") or [None])[0]
    return [f"💸 Meilleur rapport qualité/prix (texte) : {c['name']}" + (f" ({variant})" if variant else ""),
            f"📊 {_fr(e['score'], 1)} au score AA pour {_fr(e['real_cost'], 3)} $ par tâche",
            (f"🔎 {_short(why, 120)}" if why else None), "",
            (f"ℹ️ Déjà utilisé au niveau {', '.join(used)}." if used else
             "ℹ️ Information : aucun modèle ne change. S'il mérite un niveau L1–L3, le Router le proposera à part."),
            "", "👁️ Vu : retire la notification."]


def _short(text: str | None, n: int) -> str:
    """At most n characters, cut after a whole sentence when one ends late enough (a cut sentence loses its point)."""
    t = " ".join((text or "").split())
    if len(t) <= n:
        return t
    head = t[:n]
    end = max(head.rfind(". "), head.rfind(" : "), head.rfind("; "))
    if end >= n * 0.45:
        return head[:end + 1].rstrip(" :;")
    return head.rsplit(" ", 1)[0].rstrip(",;:") + "…"


def _plan_block(a: dict) -> list[str]:
    """2026-10-22: a billing e-mail differs from the declared plans, or news about a plan the owner has."""
    e = a["evidence"]
    if e.get("news"):
        title = _short(e.get("title"), 160)
        title += "…" if title and title[-1] not in ".!?…" else ""
        return [f"💳 {e.get('plan')} — info", title,
                (f"« {_short(e.get('quote'), 200)} »" if e.get("quote") else None),
                (f"🔗 {e['url']}" if e.get("url") else (f"🔗 {e.get('source')}" if e.get("source") else None)), "",
                "ℹ️ Information : vos abonnements déclarés ne changent pas.", "👁️ Vu : retire la notification."]
    if e.get("action") == "none":
        return [f"💳 {e.get('vendor')} {e.get('plan')} — fin d'offre", _short(e.get("text"), 200), "",
                "👁️ Vu : retire la notification."]
    amount = f' — {_fr(e["amount"], 2)} {"€" if e.get("currency") == "EUR" else "$"}' if e.get("amount") else ""
    what = ("est retiré de vos abonnements déclarés" if e.get("action") == "retire" else
            "est mis à jour dans vos abonnements déclarés"
            + (f" ({', '.join(f'{k} → {v}' for k, v in (e.get('fields') or {}).items())})" if e.get("fields") else ""))
    return [f"💳 {e.get('vendor')} {e.get('plan') or ''}{amount} — changement repéré dans un mail"
            + (f" du {e['mail_date']}" if e.get("mail_date") else ""),
            f"💡 {_short(e.get('text'), 200)}", (f"« {_short(e.get('quote'), 160)} »" if e.get("quote") else None), "",
            f"✅ Mettre à jour : {e.get('plan') or e.get('vendor')} {what} ; le Router recalcule les coûts.",
            "✖️ Ignorer : rien ne change."]


def _advice_block(a: dict) -> list[str]:
    """The Router guardian's advice (2026-11-20): what it saw, what each answer does."""
    e = a["evidence"]
    act = _actionable(a)
    return [f"🛠 Conseil du Router — {e.get('title_fr') or a['subject']}", _short(e.get("why_fr"), 360), "",
            *((f"✅ Appliquer : {_short(e.get('consequences_fr'), 320)}" if e.get("consequences_fr")
               else "✅ Appliquer : le Router fait le changement décrit.", "✖️ Non : rien ne change.") if act else
              (f"ℹ️ {_short(e.get('consequences_fr'), 320)}" if e.get("consequences_fr") else None,
               "👁️ Vu : retire la notification."))]


def _board_down(conn, a: dict) -> list[str]:
    e = a["evidence"]
    board, _, btask = e["board"].partition(":")
    labels = [r["label"] for r in conn.execute("select label from models.tasks where task = any(%s) order by label",
                                                (e["tasks"],))]
    last = e.get("last_ok")
    last = datetime.fromisoformat(str(last)).strftime("%d/%m") if last else "jamais"
    return [f'⚠️ Classement inaccessible : {_board_fr(f"{catalog.BOARDS.get(board, board)} {btask}")}',
            f'   {e["reason"]} — dernière lecture réussie : {last}',
            f'   Tâches touchées : {", ".join(labels)}',
            "ℹ️ Le gardien du Router le répare ; en attendant, le dernier classement connu reste utilisé."]


def _block(conn, a: dict) -> list[str]:
    if a["kind"] == "plan_change":
        return _plan_block(a)
    if a["kind"] == "advice":
        return _advice_block(a)
    if a["kind"] == "board_down":
        return _board_down(conn, a)
    if a["kind"] == "tier":
        return _tier(conn, a)
    if a["kind"] == "pareto":
        return _pareto(conn, a)
    task = conn.execute("select label, interface, modes, requirements from models.tasks where task = %s",
                        (a["task"],)).fetchone() if a["task"] else None
    if a["kind"] == "nerf":
        return _nerf(conn, a, task)
    if task and task["interface"] == "decisions" and a["kind"] in ("new_best", "challenger"):
        return _decision_block(conn, a, task)
    if a["kind"] == "challenger":
        return _challenger_group(conn, [a])
    if a["kind"] == "new_best":
        return _new_best(conn, a, task)
    return [f'• {a["kind"]} {a["subject"]}']


SHORT_TASK = {"decision": "Routage d’intention", "decision_vision": "Décision avec image"}


def _decision_block(conn, a: dict, task: dict) -> list[str]:
    """Decision model proposal, short (2026-10-16: « trop gros, des informations inutiles »): who replaces
    whom, the three axes side by side, a one-line verdict. Buttons do the rest."""
    from walter_router.analysis import decision_pareto as dp
    e = a["evidence"]
    pts = dp.points(conn, task["modes"])
    by = {p["model_id"]: p for p in pts}
    new, cur = by.get(a["subject"]), by.get(e.get("previous") or e.get("pinned"))
    label = SHORT_TASK.get(a["task"], task["label"])
    if not new or not cur:
        return [f'🧭 {label} : {_name(conn, a["subject"])} proposé']
    gone = _obsolete(conn, a)
    if gone:
        return [f'🧭 {label}', f'{new["name"]} à la place de {cur["name"]} ?', "", gone, "",
                "👁️ Vu : retire la notification, rien ne change."]

    def fr(x, d=1):
        return f"{x:.{d}f}".replace(".", ",")
    lines = [f'🧭 {label}', f'{new["name"]} à la place de {cur["name"]} ?', "",
             f'🧠 Intelligence : {fr(new["index"])} vs {fr(cur["index"])}',
             f'⚡ Vitesse : {new["ms"]:.0f} ms vs {cur["ms"]:.0f} ms',
             f'💰 Prix : {fr(new["cost"])} $ vs {fr(cur["cost"])} $ (par million de tâches)', ""]
    from walter_router.analysis.recommend import recommendation   # written once by the router's L1 model from facts about the stack
    c = catalog.card(conn, a["subject"], task["interface"], task["modes"])
    usable = _usable(conn, a, c)
    lines.insert(-1, f"🔌 Utilisable via {', '.join(usable)}" if usable else "🔌 Aucun fournisseur branché")
    lines.append(f"💡 {recommendation(conn, a, new, cur)}" if usable else _verdict(None, None, False, None))
    return lines + _effects(a["kind"], new["name"], cur["name"], "la tâche")


def _group_key(conn, a: dict) -> tuple:
    if a["kind"] != "challenger":
        return (a["alert_id"],)
    iface = conn.execute("select interface from models.tasks where task = %s", (a["task"],)).fetchone()
    return ("challenger", a["subject"], iface and iface["interface"])


BOARD_TASKS = {"text_to_video": "vidéo depuis texte", "image_to_video": "animation d'image", "text_to_image": "image",
               "image_edit": "retouche d'image", "tts": "voix", "music": "musique", "text": "texte",
               "text_coding": "code", "webdev": "web", "3d": "3D", "frontend": "front-end", "decision": "", "intelligence": "intelligence",
               "wer": "fidélité (100 − WER)", "speed": "vitesse", "rerank": "rerank (ELO)", "rerank_speed": "rerank latence",
               "embeddings": "embeddings (ELO)", "embeddings_speed": "embeddings latence",
               "retrieval_fr": "recherche en français"}


def _board_fr(key: str) -> str:
    """'Arena text_to_video' -> 'Arena vidéo depuis texte'."""
    source, _, task = key.rpartition(" ")
    return f"{source} {BOARD_TASKS.get(task, task.replace('_', ' '))}".strip()


def _modes_fr(modes: list[str]) -> str:
    return ", ".join(media.MODE_LABELS.get(m, m) for m in ("t2i", "i2i", "t2v", "i2v", "r2v", "v2v") if m in modes)


def _origin(e: dict) -> str | None:
    """'nouveau chez kie' -> 'Nouveau chez Kie'."""
    why = [str(w) for w in e.get("why") or []]
    if not why:
        return None
    out = "; ".join(why[:2])
    for k, v in catalog.PROVIDERS.items():
        out = out.replace(f"chez {k}", f"chez {v}")
    out = re.sub(r"nouveau sur (\w+):(\w+)", lambda m: "nouveau au classement "
                 + _board_fr(f"{catalog.BOARDS.get(m.group(1), m.group(1))} {m.group(2)}"), out)
    return out[:1].upper() + out[1:]


def _price_lines(c: dict, current: dict | None = None) -> list[str]:
    """One line per resolution with its cheapest provider, then the current model's entry price."""
    items = [(r, v) for r, v in c["prices"].items() if r] or list(c["prices"].items())
    if not items or c.get("interface") in ("decisions", "chat", "rerank"):
        return [f"💰 {catalog.price_text(c)}"] + _token_compare(c, current)
    unit = catalog.UNIT_SHORT.get(items[0][1]["unit"] or "", "$")
    per = {"$/s": "Prix par seconde", "$/img": "Prix par image"}.get(unit, f"Prix ({unit})")
    lines = [f"💰 {per}"]
    lines += [f"• {r or 'standard'} : {catalog.money(v['price'])} $ — {catalog.PROVIDERS.get(v['provider'], v['provider'])}"
              for r, v in items[:5]]
    if c["audio"] == [False, True]:
        lines.append("  son en option")
    if current and current["prices"]:
        lo = min(v["price"] for v in current["prices"].values())
        lines.append(f"• Actuel, {current['name']} : dès {catalog.money(lo)} $")
    return lines


def _per_m(c: dict) -> float | None:
    """One price per million tokens to compare two models: input only for decision and rerank models (their output
    is a few tokens), the usual 3 input : 1 output blend for chat."""
    i, o = c.get("price_in_1m"), c.get("price_out_1m")
    if i is None:
        return None
    return i if c.get("interface") != "chat" or o is None else (3 * i + o) / 4


def _token_compare(c: dict, current: dict | None) -> list[str]:
    """2026-11-21 (owner): « 1 point de mieux mais quasiment 3 fois plus cher » must be in the message itself."""
    if not current:
        return []
    mine, theirs = _per_m(c), _per_m(current)
    if theirs is None:
        return []
    lines = [f"• Actuel, {current['name']} : {catalog.price_text(current)}"]
    if mine and theirs:
        r = mine / theirs
        lines.append("  ≈ même prix" if 0.9 <= r <= 1.1 else
                     f"  ≈ {_fr(r, 1)}× plus cher" if r > 1 else f"  ≈ {_fr(1 / r, 1)}× moins cher")
    return lines


def _route_line(conn, a: dict, c: dict) -> list[str]:
    """'🔁 Fournisseurs : Kie → OpenRouter · Secours : Wan 3' for a media model (what would run if adopted)."""
    if c["interface"] not in ("video", "image", "audio", "music"):
        return []
    from walter_router.serve import media_exec
    try:
        cfg = media_exec._models(conn).get(a["subject"]) or {}
        mode = {"text_to_video": "t2v", "image_to_video": "i2v", "text_to_image": "t2i", "image_edit": "i2i"}.get(a["task"])
        order = media_exec.choose_provider(conn, a["subject"], c["interface"], None,
                                           bool((cfg.get("kie") or {}).get(mode)), media_exec.openrouter_id(conn, a["subject"]))
        fb = media_exec.fallback_models(conn, a["task"], a.get("role"), a["subject"], mode, n=1)
    except Exception:  # noqa: BLE001 — the line is informative only
        return []
    route = " → ".join(catalog.PROVIDERS.get(p, p) for p in order) or "aucun branché"
    return [f"🔁 Fournisseurs : {route}" + (f" · Secours : {_name(conn, fb[0])}" if fb else "")]


def render(alerts: list[dict], conn=None, typed: bool = False) -> str:
    return "\n\n━━━━━━━━━━\n\n".join(render_each(alerts, conn, typed))


def render_each(alerts: list[dict], conn=None, typed: bool = False) -> list[str]:
    """One message per piece of news (2026-10-16: « 2 messages différents, pas un gros message »)."""
    groups: dict[tuple, list[dict]] = {}
    for a in alerts:
        groups.setdefault(_group_key(conn, a), []).append(a)
    day = datetime.now(timezone.utc).strftime("%d/%m")
    out = []
    for key, group in groups.items():
        lines = _challenger_group(conn, group) if key[0] == "challenger" else _block(conn, group[0])
        if typed:
            n = group[0].get("ref") or group[0]["alert_id"]
            lines.append(f"→ « adopter {n} » ou « ignorer {n} »")
        out.append(f"W.Alter Router — {day}\n\n" + "\n".join(x for x in lines if x is not None).strip())
    return out


# Buttons (2026-10-14): one row per piece of news; the Hermes plugin walter-router handles the clicks
# (callback data 'wr:<a|d>:<ref>[:<role>]' → `walter-router verdict`).
BUTTONS = {"challenger": (("✅ Changer", "a"), ("✖️ Garder l'actuel", "d")),
           "tier": (("✅ Changer", "a"), ("✖️ Garder l'actuel", "d")),
           "new_best": (("✅ Passer au nouveau", "a"), ("✖️ Garder l'actuel", "d")),
           "pareto": (("👁️ Vu", "d"),),        # information only (2026-12-01: « Noté » and « Ignorer » did the same)
           "nerf": (("👁️ Vu", "d"),),
           "board_down": (("👁️ Vu", "d"),),
           "plan_change": (("✅ Mettre à jour", "a"), ("✖️ Ignorer", "d")),
           "advice": (("✅ Appliquer", "a"), ("✖️ Non", "d"))}


def _actionable(a: dict) -> bool:
    action = (a.get("evidence") or {}).get("action")
    return action != "none" and not (isinstance(action, dict) and action.get("op") == "note")


def keyboard(conn, alerts: list[dict]) -> list[list[dict]]:
    groups: dict[tuple, list[dict]] = {}
    for a in alerts:
        groups.setdefault(_group_key(conn, a), []).append(a)
    rows = []
    for group in groups.values():
        a0 = group[0]
        n = a0.get("ref") or a0["alert_id"]
        # 2026-12-01: an overtaken proposal offers « Vu » only, one nobody could run offers « Garder » only
        live = _actionable(a0) and not _obsolete(conn, a0)
        choices = (BUTTONS.get(a0["kind"], (("✖️ Ignorer", "d"),)) if live else (("👁️ Vu", "d"),))
        if live and _unusable(conn, a0):
            choices = tuple(c for c in choices if c[1] == "d")
        rows.append([{"text": _button_text(conn, a0, label, code), "callback_data": f"wr:{code}:{n}"}
                     for label, code in choices])
        roles = sorted({a.get("role") or "" for a in group} - {""})
        if a0["kind"] == "challenger" and len(roles) > 1 and live and not _unusable(conn, a0):   # one model beating several roles: adopt one role only
            rows.append([{"text": f"✅ Seulement {ROLE_LABELS.get(r, r)}"[:40], "callback_data": f"wr:a:{n}:{r}"[:64]}
                         for r in roles][:4])
    return rows


def _name(conn, model_id: str | None) -> str:
    if not model_id or conn is None:
        return model_id or ""
    row = conn.execute("select coalesce(display_name, model_id) as n from models.canonical where model_id = %s",
                       (model_id,)).fetchone()
    return row["n"] if row else model_id


def _button_text(conn, a: dict, label: str, code: str) -> str:
    """'✅ Passer à Grok Imagine Video 1.5' / '✖️ Garder MiniMax H3' (names, not numbers: several news per message)."""
    e = a.get("evidence") or {}
    if label == "👁️ Vu":
        return label
    if a["kind"] in ("challenger", "tier", "new_best"):
        if code == "a":
            return f"✅ Passer à {_name(conn, (a.get('subject') or '').partition('/')[0])}"[:48]
        cur = e.get("pinned") or e.get("previous") or (e.get("current") or "").partition("/")[0]
        return f"✖️ Garder {_name(conn, cur)}"[:48] if cur else label
    if a["kind"] == "new_best" and code == "d" and e.get("previous_name"):
        return f"↩️ Garder {e['previous_name']}"[:48]
    if a["kind"] in ("board_down", "plan_change", "advice", "pareto", "nerf") or code == "d" and label == "👁️ Vu":
        return label
    return f"{label} · {_name(conn, (a.get('subject') or '').partition('/')[0])}".rstrip(" ·")[:48]


def send_with_buttons(text: str, rows: list[list[dict]]) -> None:
    """Through Walter's own Telegram door (lot E6, 2026-11-10: `walter-telegram send`, no longer Hermes' bot): it
    chunks at Telegram's limit, buttons on the last message; their clicks come back as `walter-router button`."""
    r = subprocess.run(["walter-telegram", "send", "--plain", "--buttons", json.dumps(rows or []), "-"], input=text,
                       capture_output=True, text=True, timeout=180)
    try:
        out = json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        out = {"ok": False, "error": (r.stderr or "no answer").strip()[-200:]}
    if r.returncode or not out.get("ok"):
        raise RuntimeError(f"telegram: {out.get('error')}")


def _pin_name(conn, pin: str) -> str:
    mid, _, var = (pin or "").partition("/")
    return f"{_name(conn, mid)} ({var})" if var else _name(conn, mid)


def render_auto(changes: list[dict], conn=None) -> str:
    """Information only, no button (owner 2026-11-16): models whose padlock is open switched by themselves."""
    blocks = []
    for c in changes:
        where = c["label"] + (f' · {c["role"]}' if c.get("role") not in (None, "default") else "")
        blocks.append(f"{where}\n{_pin_name(conn, c['from'])} → {_pin_name(conn, c['to'])}")
    return ("🔓 Changé automatiquement (cadenas ouvert)\n\n" + "\n\n".join(blocks)
            + "\n\nFermer le cadenas dans la bibliothèque des modèles remet la validation par ici.")


def notify_auto(conn, changes: list[dict], dry_run: bool = False) -> dict:
    if not changes:
        return {"sent": 0}
    text = render_auto(changes, conn)
    if dry_run:
        return {"sent": 0, "dry_run": text}
    try:
        send_with_buttons(text, [])
    except Exception as exc:  # noqa: BLE001 — the switch is done and recorded; only the information is missing
        return {"sent": 0, "error": str(exc)[:200]}
    return {"sent": len(changes)}


def _assign_refs(conn, alerts: list[dict]) -> list[dict]:
    """Short numbers the owner can answer with (1, 2, 3…), unique among alerts still awaiting their answer."""
    used = {r["ref"] for r in conn.execute("""select ref from models.alerts where ref is not null
                                              and status = 'notified' and notified_at > now() - interval '30 days'""")}
    out, n, by_group = [], 1, {}
    for a in alerts:
        key = _group_key(conn, a)
        if key not in by_group:
            while n in used:
                n += 1
            used.add(n)
            by_group[key] = n
        conn.execute("update models.alerts set ref = %s where alert_id = %s", (by_group[key], a["alert_id"]))
        out.append({**a, "ref": by_group[key]})
    return out


def notify(conn, dry_run: bool = False) -> dict:
    alerts = pending(conn)
    if not alerts:
        return {"sent": 0}
    alerts = _assign_refs(conn, alerts)
    groups: dict[tuple, list[dict]] = {}
    for a in alerts:
        groups.setdefault(_group_key(conn, a), []).append(a)
    if dry_run:
        return {"sent": 0, "dry_run": [{"text": render_each(g, conn)[0], "buttons": keyboard(conn, g)}
                                       for g in groups.values()]}
    errors = []
    for g in groups.values():   # one Telegram message (and its buttons) per piece of news
        try:
            send_with_buttons(render_each(g, conn)[0], keyboard(conn, g))
        except Exception as exc:  # noqa: BLE001 — the same door, text only (typed answers still work)
            try:
                send_with_buttons(render_each(g, conn, typed=True)[0], [])
            except Exception as again:  # noqa: BLE001
                errors.append(f"buttons: {exc}; text: {again}")
    if errors and len(errors) == len(groups):
        return {"sent": 0, "error": "; ".join(errors)}
    ids = [a["alert_id"] for a in alerts]
    conn.execute("update models.alerts set status = 'notified', notified_at = now() where alert_id = any(%s)", (ids,))
    return {"sent": len(ids)}
