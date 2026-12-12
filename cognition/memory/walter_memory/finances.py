"""Financial understanding computed on the VM, without any model (2026-12-04).

Reads `transaction.recorded` events (any institution; today Revolut, local_only raw rows that never reach a cloud reader)
and writes V1 observations through flows._upsert (derived_by `flows.finances`, generation g1, epistemic observed,
local_only). These aggregates — not the raw rows — are what a cloud reader receives (« les modèles interprètent des
ensembles », Monsieur 2026-12-04):

  finance_overview         coverage: institutions, products, currencies, period, counts — and what it does NOT cover
  finance_month            per month and currency: purchases, cash, fees, income, transfers to/from others; internal
                           moves (pockets, own accounts, conversions, investments) never counted as spending or income
  finance_recurring        recurring payments (same merchant, steady amount, weekly/monthly/quarterly/yearly) — active
                           or ended, first and last date
  finance_merchant         where the money goes: merchants with a meaningful total or frequency, by currency
  finance_counterparty     money exchanged with a person or organisation by transfer (sent / received, period); tied
                           to an existing person entity only when exactly one bears that full name — never a new entity
  finance_purchase         large purchases (a purchase is not proof of current ownership)
  finance_currency_period  spans of card spending in a foreign currency (a hint of travel, never proof of presence:
                           online payments exist)

Amounts stay in their currency of origin; nothing is converted. Recomputing gives the same rows and writes nothing;
items that no longer exist are retracted. Refs are stable: `<institution>:<kind>:<key>`.
"""
from __future__ import annotations

import collections
import functools
import json
import re
import statistics
import subprocess
import tomllib
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import entities
from .db import connection
from .flows import _upsert

BUILDER = "flows.finances"
MAX_PROVENANCE = 400
LARGE = {"EUR": 200, "USD": 200, "CAD": 250, "AUD": 300, "GBP": 200, "CHF": 200, "THB": 7000, "TRY": 7000}
SPENDING = ("achat", "retrait", "frais")
MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
# where a currency is spent (04/12): named in the texts so a question about a country finds its spending spans
CURRENCY_LAND = {"CAD": "Canada", "AUD": "Australie", "USD": "États-Unis ou zone dollar", "THB": "Thaïlande", "GBP": "Royaume-Uni",
                 "CHF": "Suisse", "JPY": "Japon", "NZD": "Nouvelle-Zélande", "SGD": "Singapour", "HKD": "Hong Kong",
                 "IDR": "Indonésie", "VND": "Viêt Nam", "MXN": "Mexique", "BRL": "Brésil", "MAD": "Maroc", "TRY": "Turquie"}
CADENCES = (("hebdomadaire", 7, 2), ("mensuel", 30.4, 5), ("trimestriel", 91, 10), ("annuel", 365, 20))


def fold(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()).strip()


def merchant_key(desc: str) -> str:
    """« Uber *Trip 1234 » → « uber »; « AMAZON.FR Marketplace » → « amazon fr marketplace » (first three words)."""
    s = fold(desc).split("*")[0]
    s = re.sub(r"[^a-z ]+", " ", re.sub(r"\d+", " ", s))
    return " ".join(s.split()[:3]) or fold(desc)[:30]


def money(x: float, cur: str) -> str:
    v = f"{abs(x):,.2f}".replace(",", " ").replace(".", ",")
    return f"{'-' if x < 0 else ''}{v} {cur}"


def land(cur: str) -> str:
    """« AUD (Australie) » — the currency with the country it points to, when known."""
    return f"{cur} ({CURRENCY_LAND[cur]})" if cur in CURRENCY_LAND else cur


def day(d: datetime) -> str:
    return f"{d.day} {MOIS[d.month]} {d.year}"


@functools.lru_cache(maxsize=1)
def category_rules() -> tuple:
    """(category, words) in reading order: the instance's own merchants first, then the neutral defaults
    (config/finance_categories.toml). Read from the merchant's name only: deterministic, no model."""
    paths = []
    try:
        inst = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, timeout=20).stdout.strip()
        if inst:
            paths.append(Path(inst) / "config" / "memory" / "finance_categories.toml")
    except (OSError, subprocess.SubprocessError):
        pass
    paths.append(Path(__file__).resolve().parent.parent / "config" / "finance_categories.toml")
    out = []
    for p in paths:
        if p.exists():
            for cat, words in tomllib.loads(p.read_text()).get("categories", {}).items():
                out.append((cat, tuple(fold(w) for w in words)))
    return tuple(out)


def category_of(row: dict) -> str:
    """The spending category of one operation: cash and fees by their nature, purchases by the merchant's words;
    « non classé » when no word matches (never guessed)."""
    if row["nature"] == "retrait":
        return "espèces"
    if row["nature"] == "frais":
        return "frais bancaires"
    padded = f" {merchant_key(row['desc'])} "
    for cat, words in category_rules():
        if any(f" {w} " in padded for w in words):
            return cat
    return "non classé"


def load(conn) -> list[dict]:
    rows = conn.execute("""select event_id::text id, occurred_at at, source, payload p from core.events
                           where event_type = 'transaction.recorded'
                             and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                                             and r.payload->>'target_event_id' = core.events.event_id::text)
                           order by occurred_at""").fetchall()
    out = []
    for r in rows:
        p = r["p"]
        if p.get("state") == "REVERTED" or p.get("nature") == "blocage":
            continue
        out.append({"id": r["id"], "at": r["at"], "inst": p.get("institution") or r["source"], "nature": p["nature"],
                    "internal": bool(p.get("internal")), "amount": float(p["amount"]), "fee": float(p.get("fee") or 0),
                    "cur": p["currency"], "cp": p.get("counterparty"), "product": p.get("product"),
                    "state": p.get("state"), "desc": p.get("description") or ""})
    return out


def _ids(rows: list[dict]) -> list[str]:
    return [r["id"] for r in rows[-MAX_PROVENANCE:]]


def _people(conn) -> dict[str, list[str]]:
    """full name, as party() keys it (titles dropped, words in any order) → person entity ids (two words or more)."""
    idx = collections.defaultdict(set)
    for r in conn.execute("""select entity_id::text id, canonical_name, aliases from core.entities
                             where entity_type = 'person' and status = 'active'"""):
        for n in [r["canonical_name"], *(r["aliases"] or [])]:
            f = party(n)[0]
            if f and " " in f:
                idx[f].add(r["id"])
    return {k: sorted(v) for k, v in idx.items()}


TITLES = {"m", "mr", "mme", "mle", "mlle", "monsieur", "madame", "mademoiselle", "dr", "me"}


def party(cp: str) -> tuple[str, bool]:
    """A transfer label → (key, joint). The bank writes one person several ways (« OLIVIER JOUVENCON », « MR JOUVENCON
    OLIVIER », « M JOUVENCON OLIVIER »): titles dropped, words in any order → one key. « MR OU MME X » is a joint
    account: its own key, flagged, never one person's (audit 06/12/2026)."""
    f = re.sub(r"^\d+/", "", fold(cp))
    w = re.sub(r"[^a-z ]+", " ", f).split()
    joint = len(w) > 2 and w[0] in TITLES and w[1] == "ou" and w[2] in TITLES
    w = w[3:] if joint else w[1:] if w and w[0] in TITLES else w
    return ("joint:" if joint else "") + " ".join(sorted(w)), joint


def _same_party(a: str, b: str) -> bool:
    """« jouvencon j paul » and « jean jouvencon paul »: same words, an initial standing for one of them."""
    if a.startswith("joint:") != b.startswith("joint:"):
        return False
    x, y = a.removeprefix("joint:").split(), b.removeprefix("joint:").split()
    if len(x) != len(y) or len(x) < 2:
        return False
    rest = list(y)
    for t in sorted(x, key=len, reverse=True):
        hit = next((u for u in rest if u == t or (len(t) == 1 and u.startswith(t)) or (len(u) == 1 and t.startswith(u))), None)
        if hit is None:
            return False
        rest.remove(hit)
    return True


def recurrences(rows: list[dict], end: datetime) -> list[dict]:
    """Recurring payments at one merchant: the whole series when its rhythm is steady (a price change or an exchange
    rate does not break it), otherwise each band of similar amounts on its own (one merchant, several subscriptions:
    Apple, Google, OpenAI…)."""
    whole = recurring(rows, end, same_amount=False)
    if whole:
        return [whole | {"rows": rows, "basis": "series"}]
    bands: list[list[dict]] = []
    for r in sorted(rows, key=lambda r: abs(r["amount"])):
        a = abs(r["amount"])
        if bands and a - abs(bands[-1][0]["amount"]) <= max(0.5, abs(bands[-1][0]["amount"]) * 0.15):
            bands[-1].append(r)
        else:
            bands.append([r])
    out = []
    for b in bands:
        b.sort(key=lambda r: r["at"])
        rec = recurring(b, end) if len(b) >= 4 else None
        if rec:
            out.append(rec | {"rows": b, "basis": "amount_band"})
    return out


def recurring(rows: list[dict], end: datetime, same_amount: bool = True) -> dict | None:
    if len(rows) < 3:
        return None
    dates = [r["at"] for r in rows]
    gaps = [(b - a).total_seconds() / 86400 for a, b in zip(dates, dates[1:])]
    med = statistics.median(gaps)
    cad = next(((n, c) for n, c, tol in CADENCES if abs(med - c) <= tol), None)
    if not cad:
        return None
    steady = sum(abs(g - cad[1]) <= max(3, cad[1] * 0.25) for g in gaps) / len(gaps)
    amts = [abs(r["amount"]) for r in rows]
    m = statistics.median(amts)
    same = sum(abs(a - m) <= max(1, m * 0.2) for a in amts) / len(amts)
    if steady < 0.6 or (same_amount and same < 0.6):
        return None
    active = (end - dates[-1]).days <= cad[1] * 1.6 + 3
    return {"cadence": cad[0], "typical": round(m, 2), "min": round(min(amts), 2), "max": round(max(amts), 2),
            "steady": round(steady, 2), "same_amount": round(same, 2),
            "active": active, "count": len(rows), "first": dates[0], "last": dates[-1]}


def build(dry_run: bool = False) -> dict:
    keep, changed, stats = set(), [], collections.Counter()
    with connection() as conn:
        rows = load(conn)
        if not rows:
            return {"transactions": 0}
        owner = entities.owner_id(conn)
        subj = [owner] if owner else []
        people = _people(conn)
        end = max(r["at"] for r in rows)
        start = min(r["at"] for r in rows)
        at0 = start.replace(hour=0, minute=0, second=0, microsecond=0)

        def put(kind, ref, content, attrs, ev, at, ents=None):
            keep.add(ref)
            stats[kind] += 1
            if not dry_run:
                _upsert(conn, kind=kind, builder=BUILDER, ref=ref, content=content, attributes=attrs, event_ids=ev,
                        privacy_class="local_only", at=at, entities=(ents or []) + subj, changed=changed)

        recurring_found: list[tuple[str, dict]] = []
        by_inst = collections.defaultdict(list)
        for r in rows:
            by_inst[r["inst"]].append(r)
        for inst, rs in by_inst.items():
            slug = fold(inst).replace(" ", "-")
            nat = collections.Counter(r["nature"] for r in rs)
            curs = collections.Counter(r["cur"] for r in rs)
            prods = collections.Counter(r["product"] for r in rs)
            years = collections.Counter(r["at"].year for r in rs)
            content = (f"Relevé {inst} : {len(rs)} opérations du {day(rs[0]['at'])} au {day(rs[-1]['at'])} "
                       f"(annulées exclues). Produits : {', '.join(f'{k} {v}' for k, v in prods.most_common())}. "
                       f"Devises : {', '.join(f'{k} {v}' for k, v in curs.most_common())}. Natures : "
                       f"{', '.join(f'{k} {v}' for k, v in nat.most_common())}. Ce relevé ne couvre qu'un compte : "
                       f"d'autres banques, espèces ou cartes peuvent exister (des virements viennent de comptes à son nom "
                       f"ailleurs). Les montants restent dans leur devise d'origine ; les mouvements internes (poches, "
                       f"épargne, conversions, investissements, comptes à lui) ne sont ni des dépenses ni des revenus.")
            put("finance_overview", f"{slug}:overview", content,
                {"institution": inst, "count": len(rs), "natures": dict(nat), "currencies": dict(curs),
                 "products": dict(prods), "by_year": {str(k): v for k, v in sorted(years.items())},
                 "first": rs[0]["at"], "last": rs[-1]["at"], "provenance": "sample of the latest events"},
                _ids(rs), at0)

            home = curs.most_common(1)[0][0]
            # ── months ──
            months = collections.defaultdict(list)
            for r in rs:
                months[(r["at"].year, r["at"].month)].append(r)
            for (y, mo), ms in sorted(months.items()):
                parts, attrs = [], {"institution": inst, "month": f"{y}-{mo:02d}", "by_currency": {}}
                for cur in sorted({r["cur"] for r in ms if not r["internal"]}):
                    cs = [r for r in ms if r["cur"] == cur and not r["internal"]]
                    tot = collections.defaultdict(float)
                    for r in cs:
                        tot[r["nature"]] += r["amount"]
                        tot["frais_operations"] += -r["fee"] if r["fee"] else 0
                    buys = [r for r in cs if r["nature"] == "achat"]
                    top = collections.Counter()
                    for r in buys:
                        top[merchant_key(r["desc"])] += -r["amount"]
                    attrs["by_currency"][cur] = {k: round(v, 2) for k, v in tot.items() if v}
                    attrs["by_currency"][cur]["achats_n"] = len(buys)
                    cats = collections.Counter()
                    for r in cs:
                        if r["nature"] in SPENDING and r["amount"] < 0:
                            cats[category_of(r)] += -r["amount"]
                    attrs["by_currency"][cur]["categories"] = {k: round(v, 2) for k, v in cats.most_common()}
                    attrs["by_currency"][cur]["top"] = {k: round(v, 2) for k, v in top.most_common(5)}
                    bits = []
                    if buys:
                        bits.append(f"achats {money(-tot['achat'], cur)} ({len(buys)} paiements ; principaux : "
                                    + ", ".join(f"{k} {money(v, cur)}" for k, v in top.most_common(4)) + ")")
                    for nat_, label, sign in (("remboursement", "remboursements", 1), ("retrait", "retraits", -1),
                                              ("frais", "frais", -1), ("revenu", "revenus", 1), ("cashback", "cashback", 1),
                                              ("virement_entrant", "reçu de tiers", 1),
                                              ("virement_sortant", "envoyé à des tiers", -1)):
                        if tot.get(nat_):
                            bits.append(f"{label} {money(sign * tot[nat_], cur)}")
                    if bits:
                        parts.append(f"en {cur if cur == home else land(cur)} : " + " ; ".join(bits))
                inside = sum(1 for r in ms if r["internal"])
                content = (f"{inst}, {MOIS[mo]} {y} — " + (" | ".join(parts) or "aucune dépense ni entrée externe")
                           + (f". {inside} mouvements internes non comptés." if inside else ".")
                           + (" Mois en cours, incomplet." if (y, mo) == (end.year, end.month) else ""))
                attrs["internal_moves"] = inside
                put("finance_month", f"{slug}:month:{y}-{mo:02d}", content, attrs, _ids(ms),
                    datetime(y, mo, 1, tzinfo=timezone.utc))

            # ── merchants and recurring payments ──
            merch = collections.defaultdict(list)
            for r in rs:
                if r["nature"] in ("achat", "frais") and r["amount"] < 0:
                    merch[(merchant_key(r["desc"]) if r["nature"] == "achat" else "frais " + merchant_key(r["desc"]),
                           r["cur"])].append(r)
            for (mk, cur), ms in merch.items():
                tot = -sum(r["amount"] for r in ms)
                label = ms[-1]["desc"]
                for rec in recurrences(ms, end):
                    rr = rec.pop("rows")
                    state = "toujours actif" if rec["active"] else f"arrêté (dernier le {day(rec['last'])})"
                    spread = (f" (de {money(rec['min'], cur)} à {money(rec['max'], cur)})"
                              if rec["max"] - rec["min"] > max(0.5, rec["typical"] * 0.15) else "")
                    band = "" if rr is ms else f":{rec['typical']:.0f}"
                    rref = f"{slug}:recurring:{mk}:{cur}{band}"
                    rtext = (f"Paiement régulier ({rec['cadence']}) chez « {rr[-1]['desc']} » : environ "
                             f"{money(rec['typical'], cur)}{spread}, {rec['count']} fois du {day(rec['first'])} au "
                             f"{day(rec['last'])} ; {state} (relevé {inst} arrêté au {day(end)}). Abonnement, charge "
                             f"fixe ou habitude d'achat : à confirmer. Catégorie : {category_of(rr[-1])}.")
                    rattrs = {"institution": inst, "merchant": mk, "label": rr[-1]["desc"], "currency": cur,
                              "category": category_of(rr[-1]), "total": round(-sum(r["amount"] for r in rr), 2), **rec}
                    recurring_found.append((rref, dict(rattrs, _content=rtext, _ev=_ids(rr))))
                if len(ms) >= 4 or tot >= LARGE.get(cur, 200):
                    yrs = collections.Counter(r["at"].year for r in ms)
                    cat = category_of(ms[-1])
                    put("finance_merchant", f"{slug}:merchant:{mk}:{cur}",
                        f"Dépenses chez « {label} » ({inst}) : {money(tot, cur)} en {len(ms)} paiements du "
                        f"{day(ms[0]['at'])} au {day(ms[-1]['at'])} ; par an : "
                        + ", ".join(f"{y} {n}" for y, n in sorted(yrs.items())) + f". Catégorie : {cat}"
                        + (f" ; payé en {land(cur)}" if cur != home else "") + ".",
                        {"institution": inst, "merchant": mk, "label": label, "currency": cur, "total": round(tot, 2),
                         "count": len(ms), "first": ms[0]["at"], "last": ms[-1]["at"], "category": cat,
                         "by_year": {str(k): v for k, v in sorted(yrs.items())}},
                        _ids(ms), ms[0]["at"].replace(hour=0, minute=0, second=0, microsecond=0))

            # ── large purchases ──
            for r in rs:
                if r["nature"] == "achat" and -r["amount"] >= LARGE.get(r["cur"], 200):
                    put("finance_purchase", f"{slug}:purchase:{r['id']}",
                        f"Achat important le {day(r['at'])} : {money(-r['amount'], r['cur'])} chez « {r['desc']} » "
                        f"({inst} ; catégorie : {category_of(r)}"
                        + (f" ; payé en {land(r['cur'])}" if r["cur"] != home else "") + "). Un achat ne prouve ni la possession actuelle ni ce qui a été acheté exactement.",
                        {"institution": inst, "merchant": merchant_key(r["desc"]), "label": r["desc"],
                         "amount": -r["amount"], "currency": r["cur"], "state": r["state"], "category": category_of(r)},
                        [r["id"]], r["at"])

            # ── counterparties (transfers) ──
            cps = collections.defaultdict(list)
            for r in rs:
                if r["nature"] in ("virement_entrant", "virement_sortant") and r["cp"]:
                    cps[party(r["cp"])[0]].append(r)
            for k in sorted(cps, key=len):          # « j paul » joins « jean paul »: the shorter key into the fuller one
                twin = next((o for o in cps if o != k and len(o) > len(k) and _same_party(k, o)), None)
                if twin:
                    cps[twin].extend(cps.pop(k))
            for ck, ms in list(cps.items()):
                ms.sort(key=lambda r: r["at"])
                joint = ck.startswith("joint:")
                labels = sorted({r["cp"] for r in ms})
                sent = collections.defaultdict(float)
                got = collections.defaultdict(float)
                for r in ms:
                    (got if r["amount"] > 0 else sent)[r["cur"]] += abs(r["amount"])
                if len(ms) < 2 and max([*sent.values(), *got.values()], default=0) < 100:
                    continue
                cands = people.get(ck.removeprefix("joint:"), [])
                ents = cands if len(cands) == 1 else []
                holders = ""
                if joint and ents:            # a joint account: the named person and, if the tree says so, the spouse
                    sp = [f for f in entities.family(conn, ents[0], 200) if f["kin"] in ("épouse", "époux", "conjoint", "conjointe")]
                    ents = ents + [sp[0]["id"]] if len(sp) == 1 else ents
                    nm = " ".join(w.capitalize() for w in party(ms[-1]["cp"])[0].removeprefix("joint:").split()[::-1])
                    holders = (" Compte joint (« M. ou Mme ») : titulaires probables "
                               + (f"{nm} et {sp[0]['name']} ({sp[0]['kin']} selon l'arbre)" if len(sp) == 1
                                  else f"{nm} et son conjoint") + " ; les virements ne sont attribuables à aucun des deux "
                               "en particulier.")
                elif joint:
                    holders = " Compte joint (« M. ou Mme ») : non attribuable à une seule personne."
                name = ms[-1]["cp"]
                txt = (f"Virements avec « {name} » ({inst}"
                       + (f" ; libellés : {', '.join('« ' + x + ' »' for x in labels)}" if len(labels) > 1 else "") + ") : "
                       + "; ".join(x for x in (
                           "envoyé " + ", ".join(money(v, c) for c, v in sent.items()) if sent else "",
                           "reçu " + ", ".join(money(v, c) for c, v in got.items()) if got else "") if x)
                       + f" — {len(ms)} virements du {day(ms[0]['at'])} au {day(ms[-1]['at'])}. "
                       "Un virement ne dit rien à lui seul de la nature de la relation." + holders)
                put("finance_counterparty", f"{slug}:counterparty:{ck}", txt,
                    {"institution": inst, "counterparty": name, "sent": {k: round(v, 2) for k, v in sent.items()},
                     "received": {k: round(v, 2) for k, v in got.items()}, "count": len(ms),
                     "first": ms[0]["at"], "last": ms[-1]["at"], "entity_match": bool(ents),
                     "possible_matches": len(cands), "joint": joint, "labels": labels},
                    _ids(ms), ms[0]["at"].replace(hour=0, minute=0, second=0, microsecond=0), ents)

            # ── foreign-currency spending spans ──
            spans = []
            for r in (x for x in rs if x["nature"] in ("achat", "retrait") and x["cur"] != home):
                if spans and spans[-1]["cur"] == r["cur"] and r["at"] - spans[-1]["rows"][-1]["at"] <= timedelta(days=10):
                    spans[-1]["rows"].append(r)
                else:
                    spans.append({"cur": r["cur"], "rows": [r]})
            for s in spans:
                ms = s["rows"]
                if len(ms) < 3:
                    continue
                atm = sum(1 for r in ms if r["nature"] == "retrait")
                tot = -sum(r["amount"] for r in ms)
                put("finance_currency_period", f"{slug}:currency:{s['cur']}:{ms[0]['at']:%Y-%m-%d}",
                    f"Dépenses en {land(s['cur'])} du {day(ms[0]['at'])} au {day(ms[-1]['at'])} : {len(ms)} opérations, "
                    f"{money(tot, s['cur'])}" + (f", dont {atm} retraits d'espèces" if atm else "")
                    + f" ({inst}). Indice d'un séjour dans un pays de cette devise (des retraits le rendent probable), "
                      "pas une preuve de présence : un paiement peut se faire en ligne.",
                    {"institution": inst, "currency": s["cur"], "count": len(ms), "atm": atm, "total": round(tot, 2),
                     "first": ms[0]["at"], "last": ms[-1]["at"]},
                    _ids(ms), ms[0]["at"])
            # ── years: spending by category and its evolution ──
            years_cur = collections.defaultdict(list)
            for r in rs:
                if not r["internal"]:
                    years_cur[(r["at"].year, r["cur"])].append(r)
            for (y, cur), ys in sorted(years_cur.items()):
                spend = [r for r in ys if r["nature"] in SPENDING and r["amount"] < 0]
                if len(spend) < 20:
                    continue
                cats = collections.Counter()
                for r in spend:
                    cats[category_of(r)] += -r["amount"]
                prev = collections.Counter()
                for r in years_cur.get((y - 1, cur), []):
                    if r["nature"] in SPENDING and r["amount"] < 0:
                        prev[category_of(r)] += -r["amount"]
                total = sum(cats.values())
                income = sum(r["amount"] for r in ys if r["nature"] in ("revenu", "virement_entrant", "cashback"))
                sent = -sum(r["amount"] for r in ys if r["nature"] == "virement_sortant")
                evo = []
                if sum(prev.values()) >= total * 0.2:
                    for k, v in cats.most_common(8):
                        if prev.get(k, 0) >= 20 and abs(v - prev[k]) >= max(50, prev[k] * 0.25):
                            evo.append(f"{k} {'+' if v > prev[k] else '-'}{abs(round((v - prev[k]) / prev[k] * 100))} %")
                partial = y == end.year
                content = (f"{inst}, année {y} en {cur}"
                           + (f" (jusqu'au {day(end)}, incomplète)" if partial else "")
                           + f" : dépenses {money(total, cur)} en {len(spend)} opérations — "
                           + ", ".join(f"{k} {money(v, cur)}" for k, v in cats.most_common(10))
                           + (f" ; reçu de tiers et revenus {money(income, cur)}" if income else "")
                           + (f" ; envoyé à des tiers {money(sent, cur)}" if sent else "")
                           + (f". Évolution sur {y - 1} : " + ", ".join(evo) if evo else "")
                           + ". Catégories lues sur le nom du marchand (« non classé » quand aucun mot ne correspond) ; "
                             "mouvements entre ses comptes exclus.")
                put("finance_year", f"{slug}:year:{y}:{cur}", content,
                    {"institution": inst, "year": y, "currency": cur, "total": round(total, 2), "count": len(spend),
                     "categories": {k: round(v, 2) for k, v in cats.most_common()},
                     "previous": {k: round(v, 2) for k, v in prev.most_common()}, "income": round(income, 2),
                     "sent": round(sent, 2), "partial": partial},
                    _ids(spend), datetime(y, 1, 1, tzinfo=timezone.utc))

        # ── recurring payments reconciled with what he declared (Notion, Sheets) and his invoices (Gmail) ──
        docs = conn.execute("""select item_id::text id, content, attributes->>'source' src, attributes->>'path' path,
                                      source_event_ids::text[] ev
                               from core.derived_items where kind = 'doc_section' and status = 'derived'
                                 and attributes->>'source' in ('notion', 'achats', 'tableaux')""").fetchall()
        heads = [(d, fold(d["content"].split("\n", 1)[0])) for d in docs]
        recs = [(ref, a) for ref, a in recurring_found]
        seen_declared = set()
        for ref, a in recs:
            words = [w for w in a["merchant"].split() if len(w) >= 4][:1]
            w = words[0] if words else None
            hits = [d for d, h in heads if w and f" {w} " in f" {re.sub(r'[^a-z ]+', ' ', h)} "]
            if not hits:
                put("finance_recurring", ref, a["_content"], {k: v for k, v in a.items() if k not in ("_ev", "_content")},
                    a["_ev"], a["first"].replace(hour=0, minute=0, second=0, microsecond=0))
                continue
            declared = [d for d in hits if d["src"] in ("notion", "tableaux")]
            mails = [d for d in hits if d["src"] == "achats"]
            seen_declared.update(d["id"] for d in declared)
            bits = []
            if declared:
                bits.append("déclaré par lui dans " + ", ".join(sorted({Path(d["path"] or "").stem or d["src"]
                                                                          for d in declared})))
            if mails:
                bits.append(f"{len(mails)} section(s) d'e-mails d'achat/facture à ce nom")
            a2 = dict(a, seen_in=[{"item_id": d["id"], "source": d["src"]} for d in hits[:20]],
                      declared=bool(declared), invoices=len(mails))
            put("finance_recurring", ref, a["_content"] + " Vu aussi : " + " ; ".join(bits) + ".",
                {k: v for k, v in a2.items() if k not in ("_ev", "_content")}, a["_ev"],
                a["first"].replace(hour=0, minute=0, second=0, microsecond=0))
        for d in docs:
            if d["path"] and Path(d["path"]).stem == "base-recurring-payment" and d["id"] not in seen_declared:
                title = d["content"].split("\n", 1)[0].lstrip("# ").split(" (notion")[0]
                body = [ln for ln in d["content"].split("\n")[1:] if ln.startswith("- ") and "Ligne créée" not in ln]
                put("finance_declared", f"declared:{d['id']}",
                    f"Abonnement « {title} » déclaré dans sa base Notion des paiements récurrents ("
                    + "; ".join(b[2:] for b in body) + "). Aucun paiement régulier à ce nom dans les relevés lus : "
                    "payé par un autre moyen, partagé, arrêté ou facturé sous un autre nom — à confirmer.",
                    {"declared_item": d["id"], "title": title}, d["ev"] or [], at0)

        retracted = 0
        if not dry_run:
            gone = conn.execute("""update core.derived_items set status = 'retracted',
                                       attributes = attributes || '{"retracted_reason": "not found again on rebuild"}'
                                   where derived_by = %s and status = 'derived' and not (source_refs->>'ref' = any(%s))
                                   returning 1""", (BUILDER, sorted(keep))).fetchall()
            retracted = len(gone)
    if changed and not dry_run:
        from . import search
        search.reindex_derived(changed)
    return {"transactions": len(rows), "items": dict(stats), "changed": len(changed), "retracted": retracted}


if __name__ == "__main__":
    import json
    import sys
    print(json.dumps(build(dry_run="--dry-run" in sys.argv), ensure_ascii=False, indent=1, default=str))


LONG_NUMBER = re.compile(r"\b(?:[A-Z]{2}\d{2})?\d[\d ]{7,}\d\b")
GROUPS = ("month", "year", "category", "merchant", "currency", "nature")
MAX_LINES = 100


def query(merchant: str = "", category: str = "", text: str = "", since: str = "", until: str = "", nature: str = "",
          currency: str = "", min_amount: float | None = None, max_amount: float | None = None, group_by: str = "",
          limit: int = 30, actor: str = "cli") -> dict:
    """Precise questions on the owner's transactions, answered on the VM (Monsieur 2026-12-04: « interroger précisément
    mes données transactionnelles par des outils locaux sécurisés, sans transmettre mon relevé brut »).

    The statement itself never leaves: the answer is computed here — totals per currency, groups (month, year, category,
    merchant…) and, only when at least one filter narrows the question, the matching operations (date, amount, merchant
    as written, category, nature; at most 100, newest first). No balance, no account or card number (masked at import
    and again here), no unfiltered listing. Internal moves (pockets, own accounts, conversions, investments) are left
    out unless `nature` asks for them. Each call is written to system.audit_log (filters and counts, never rows)."""
    filtered = any(x not in (None, "") for x in (merchant, category, text, since, until, nature, currency, min_amount,
                                                  max_amount))
    m, cat, tx = fold(merchant), fold(category), fold(text)
    lo = datetime.fromisoformat(since).replace(tzinfo=timezone.utc) if since else None
    hi = datetime.fromisoformat(until).replace(tzinfo=timezone.utc) if until else None
    if hi and len(until) <= 10:
        hi += timedelta(days=1)
    with connection() as conn:
        rows = load(conn)
        out = []
        for r in rows:
            if r["internal"] and nature not in ("interne", "conversion", "investissement"):
                continue
            if nature and r["nature"] != nature:
                continue
            if currency and r["cur"] != currency.upper():
                continue
            if lo and r["at"] < lo or hi and r["at"] >= hi:
                continue
            d = fold(r["desc"])
            if m and m not in d and m not in merchant_key(r["desc"]):
                continue
            if tx and tx not in d and tx not in fold(r["cp"] or ""):
                continue
            c = category_of(r) if r["nature"] in SPENDING else r["nature"]
            if cat and cat not in fold(c):
                continue
            a = abs(r["amount"])
            if min_amount is not None and a < float(min_amount) or max_amount is not None and a > float(max_amount):
                continue
            out.append((r, c))
        totals = collections.defaultdict(lambda: {"out": 0.0, "in": 0.0, "count": 0})
        groups = collections.defaultdict(lambda: {"total": 0.0, "count": 0})
        for r, c in out:
            t = totals[r["cur"]]
            t["out" if r["amount"] < 0 else "in"] += abs(r["amount"])
            t["count"] += 1
            if group_by in GROUPS:
                k = {"month": f"{r['at']:%Y-%m}", "year": str(r["at"].year), "category": c,
                     "merchant": merchant_key(r["desc"]), "currency": r["cur"], "nature": r["nature"]}[group_by]
                g = groups[(k, r["cur"])]
                g["total"] += r["amount"]
                g["count"] += 1
        lines = []
        if filtered:
            for r, c in sorted(out, key=lambda x: x[0]["at"], reverse=True)[:max(0, min(int(30 if limit is None else limit), MAX_LINES))]:
                lines.append({"date": f"{r['at']:%Y-%m-%d}", "amount": round(r["amount"], 2), "currency": r["cur"],
                              "merchant": LONG_NUMBER.sub("[n°]", r["desc"])[:80], "category": c,
                              "nature": r["nature"], **({"counterparty": LONG_NUMBER.sub("[n°]", r["cp"])[:60]}
                                                        if r["cp"] and r["nature"].startswith("virement") else {})})
        conn.execute("""insert into system.audit_log (actor, action, target, details)
                        values (%s, 'finance_query', 'transaction.recorded', %s)""",
                     (f"finances:{actor}", json.dumps({"filters": {k: v for k, v in dict(
                         merchant=merchant, category=category, text=text, since=since, until=until, nature=nature,
                         currency=currency, min_amount=min_amount, max_amount=max_amount, group_by=group_by).items() if v},
                         "matched": len(out), "lines": len(lines)}, ensure_ascii=False)))
    first, last = (rows[0]["at"], rows[-1]["at"]) if rows else (None, None)
    res = {"matched": len(out),
           "totals": {k: {"spent_or_sent": round(v["out"], 2), "received": round(v["in"], 2), "count": v["count"]}
                      for k, v in totals.items()},
           "coverage": (f"relevés lus : {', '.join(sorted({r['inst'] for r in rows}))} du {day(first)} au {day(last)} ; "
                        "un seul compte : d'autres banques, cartes ou espèces peuvent exister. Montants dans leur devise "
                        "d'origine, mouvements entre ses comptes exclus.") if rows else "aucun relevé",
           "categories_note": "catégorie lue sur le nom du marchand ; « non classé » quand aucun mot ne correspond"}
    if group_by in GROUPS:
        res["groups"] = [{"key": k, "currency": cur, "total": round(v["total"], 2), "count": v["count"]}
                         for (k, cur), v in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0]))][:400]
    if filtered:
        res["operations"] = lines
        if len(out) > len(lines):
            res["operations_note"] = f"{len(out) - len(lines)} opérations plus anciennes non listées (totaux complets)"
    else:
        res["operations_note"] = "aucun filtre : seulement les totaux (le relevé n'est jamais listé en entier)"
    return res


VIEW_KEYS = ("finances", "finances:owner", "abonnements", "budget", "depenses", "dépenses")


def view(q: dict) -> dict:
    """memory_view key « finances » (abonnements, budget, dépenses): the financial picture computed above, never the raw
    rows — coverage, the regular payments still running and those that stopped, the last months, where the money went
    over the last twelve months, the latest foreign-currency spans."""
    from . import privacy
    if not privacy.cloud_readable("local_only"):   # local_only figures: shown only to a reader allowed them (04/12)
        return {"key": "finances", "depth": "state", "version": None, "error": "Finances : données local_only, lecteur non autorisé",
                "content": "", "built_at": None}
    budget = int(q.get("max_tokens") or 2500) * 4
    with connection() as conn:
        items = conn.execute("""select item_id::text id, kind, content, attributes a, valid_from from core.derived_items
                                where derived_by = %s and status = 'derived' order by valid_from""", (BUILDER,)).fetchall()
    by = collections.defaultdict(list)
    for i in items:
        by[i["kind"]].append(i)
    out = ["# Finances de Monsieur — ce que disent ses relevés (calculé sur la VM, sans modèle)"]
    out += [i["content"] for i in by["finance_overview"]] + [""]
    rec = sorted(by["finance_recurring"], key=lambda i: str(i["a"].get("last")), reverse=True)
    active = [i for i in rec if i["a"].get("active")]
    ended = [i for i in rec if not i["a"].get("active")][:12]
    out.append(f"## Paiements réguliers en cours ({len(active)})")
    out += [f"- {i['a']['label']} : ~{i['a']['typical']} {i['a']['currency']} ({i['a']['cadence']}), depuis le "
            f"{str(i['a']['first'])[:10]}" for i in active] or ["- aucun"]
    out.append("## Arrêtés récemment")
    out += [f"- {i['a']['label']} : ~{i['a']['typical']} {i['a']['currency']} ({i['a']['cadence']}), "
            f"{str(i['a']['first'])[:10]} → {str(i['a']['last'])[:10]}" for i in ended] or ["- aucun"]
    out.append("## Derniers mois")
    out += [f"- {i['content']}" for i in by["finance_month"][-6:]]
    if by["finance_month"]:
        last = by["finance_month"][-1]["valid_from"]
        cut = last.replace(year=last.year - 1)
        top = collections.Counter()
        months = [i for i in by["finance_month"] if i["valid_from"] > cut]
        for m in months:
            for cur, d in (m["a"].get("by_currency") or {}).items():
                for k, v in (d.get("top") or {}).items():
                    top[(k, cur)] += v
        out.append("## Où va l'argent (12 derniers mois, achats carte, principaux)")
        out.append("- " + " ; ".join(f"{k} {round(v)} {cur}" for (k, cur), v in top.most_common(15)))
    years = [i for i in by["finance_year"] if i["a"].get("count", 0) >= 50]
    if years:
        out.append("## Par année (catégories lues sur le nom du marchand)")
        out += [f"- {i['content'].split(' — ')[0].split(', ', 1)[-1]} — "
                + ", ".join(f"{k} {round(v)}" for k, v in sorted((i['a'].get('categories') or {}).items(),
                                                             key=lambda kv: -kv[1])[:7])
                for i in years[-8:]]
    if by["finance_declared"]:
        out.append("## Déclarés par lui, sans paiement régulier dans le relevé")
        out += [f"- {i['a']['title']}" for i in by["finance_declared"]]
    out.append("## Dernières périodes de dépenses en devise étrangère")
    out += [f"- {i['content'].split(' (')[0]}" for i in by["finance_currency_period"][-6:]] or ["- aucune"]
    out.append("")
    out.append("Les lignes bancaires brutes restent sur la VM ; un achat ne prouve ni la possession actuelle ni la "
               "présence sur place. Question précise (montant, marchand, période, catégorie) : finance_query, calculé sur la "
               "VM ; détail : memory_search (finance_year, finance_month, finance_merchant, finance_purchase).")
    text = "\n".join(out)
    return {"key": "finances", "depth": "state", "version": None, "content": text[:budget],
            "built_at": datetime.now(timezone.utc), "watermark": None, "stale": False,
            "sources": [i["id"] for i in active + by["finance_overview"]], "deeper": [], "at": None}
