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
import re
import statistics
import unicodedata
from datetime import datetime, timedelta, timezone

from . import entities
from .db import connection
from .flows import _upsert

BUILDER = "flows.finances"
MAX_PROVENANCE = 400
LARGE = {"EUR": 200, "USD": 200, "CAD": 250, "AUD": 300, "GBP": 200, "CHF": 200, "THB": 7000, "TRY": 7000}
SPENDING = ("achat", "retrait", "frais")
MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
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


def day(d: datetime) -> str:
    return f"{d.day} {MOIS[d.month]} {d.year}"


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
    """folded full name → person entity ids (names of two words or more only)."""
    idx = collections.defaultdict(set)
    for r in conn.execute("""select entity_id::text id, canonical_name, aliases from core.entities
                             where entity_type = 'person' and status = 'active'"""):
        for n in [r["canonical_name"], *(r["aliases"] or [])]:
            f = fold(n)
            if f and " " in f:
                idx[f].add(r["id"])
    return {k: sorted(v) for k, v in idx.items()}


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
                        parts.append(f"en {cur} : " + " ; ".join(bits))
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
                    put("finance_recurring", f"{slug}:recurring:{mk}:{cur}{band}",
                        f"Paiement régulier ({rec['cadence']}) chez « {rr[-1]['desc']} » : environ "
                        f"{money(rec['typical'], cur)}{spread}, {rec['count']} fois du {day(rec['first'])} au "
                        f"{day(rec['last'])} ; {state} (relevé {inst} arrêté au {day(end)}). Abonnement, charge fixe ou "
                        "habitude d'achat : à confirmer.",
                        {"institution": inst, "merchant": mk, "label": rr[-1]["desc"], "currency": cur,
                         "total": round(-sum(r["amount"] for r in rr), 2), **rec},
                        _ids(rr), rr[0]["at"].replace(hour=0, minute=0, second=0, microsecond=0))
                if len(ms) >= 4 or tot >= LARGE.get(cur, 200):
                    yrs = collections.Counter(r["at"].year for r in ms)
                    put("finance_merchant", f"{slug}:merchant:{mk}:{cur}",
                        f"Dépenses chez « {label} » ({inst}) : {money(tot, cur)} en {len(ms)} paiements du "
                        f"{day(ms[0]['at'])} au {day(ms[-1]['at'])} ; par an : "
                        + ", ".join(f"{y} {n}" for y, n in sorted(yrs.items())) + ".",
                        {"institution": inst, "merchant": mk, "label": label, "currency": cur, "total": round(tot, 2),
                         "count": len(ms), "first": ms[0]["at"], "last": ms[-1]["at"],
                         "by_year": {str(k): v for k, v in sorted(yrs.items())}},
                        _ids(ms), ms[0]["at"].replace(hour=0, minute=0, second=0, microsecond=0))

            # ── large purchases ──
            for r in rs:
                if r["nature"] == "achat" and -r["amount"] >= LARGE.get(r["cur"], 200):
                    put("finance_purchase", f"{slug}:purchase:{r['id']}",
                        f"Achat important le {day(r['at'])} : {money(-r['amount'], r['cur'])} chez « {r['desc']} » "
                        f"({inst}). Un achat ne prouve ni la possession actuelle ni ce qui a été acheté exactement.",
                        {"institution": inst, "merchant": merchant_key(r["desc"]), "label": r["desc"],
                         "amount": -r["amount"], "currency": r["cur"], "state": r["state"]},
                        [r["id"]], r["at"])

            # ── counterparties (transfers) ──
            cps = collections.defaultdict(list)
            for r in rs:
                if r["nature"] in ("virement_entrant", "virement_sortant") and r["cp"]:
                    cps[fold(r["cp"])].append(r)
            for ck, ms in cps.items():
                sent = collections.defaultdict(float)
                got = collections.defaultdict(float)
                for r in ms:
                    (got if r["amount"] > 0 else sent)[r["cur"]] += abs(r["amount"])
                if len(ms) < 2 and max([*sent.values(), *got.values()], default=0) < 100:
                    continue
                ents = people.get(ck, [])
                ents = ents if len(ents) == 1 else []
                name = ms[-1]["cp"]
                txt = (f"Virements avec « {name} » ({inst}) : "
                       + "; ".join(x for x in (
                           "envoyé " + ", ".join(money(v, c) for c, v in sent.items()) if sent else "",
                           "reçu " + ", ".join(money(v, c) for c, v in got.items()) if got else "") if x)
                       + f" — {len(ms)} virements du {day(ms[0]['at'])} au {day(ms[-1]['at'])}. "
                       "Un virement ne dit rien à lui seul de la nature de la relation.")
                put("finance_counterparty", f"{slug}:counterparty:{ck}", txt,
                    {"institution": inst, "counterparty": name, "sent": {k: round(v, 2) for k, v in sent.items()},
                     "received": {k: round(v, 2) for k, v in got.items()}, "count": len(ms),
                     "first": ms[0]["at"], "last": ms[-1]["at"], "entity_match": bool(ents),
                     "possible_matches": len(people.get(ck, []))},
                    _ids(ms), ms[0]["at"].replace(hour=0, minute=0, second=0, microsecond=0), ents)

            # ── foreign-currency spending spans ──
            home = curs.most_common(1)[0][0]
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
                    f"Dépenses en {s['cur']} du {day(ms[0]['at'])} au {day(ms[-1]['at'])} : {len(ms)} opérations, "
                    f"{money(tot, s['cur'])}" + (f", dont {atm} retraits d'espèces" if atm else "")
                    + f" ({inst}). Indice d'un séjour dans un pays de cette devise (des retraits le rendent probable), "
                      "pas une preuve de présence : un paiement peut se faire en ligne.",
                    {"institution": inst, "currency": s["cur"], "count": len(ms), "atm": atm, "total": round(tot, 2),
                     "first": ms[0]["at"], "last": ms[-1]["at"]},
                    _ids(ms), ms[0]["at"])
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


VIEW_KEYS = ("finances", "finances:owner", "abonnements", "budget", "depenses", "dépenses")


def view(q: dict) -> dict:
    """memory_view key « finances » (abonnements, budget, dépenses): the financial picture computed above, never the raw
    rows — coverage, the regular payments still running and those that stopped, the last months, where the money went
    over the last twelve months, the latest foreign-currency spans."""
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
    out.append("## Dernières périodes de dépenses en devise étrangère")
    out += [f"- {i['content'].split(' (')[0]}" for i in by["finance_currency_period"][-6:]] or ["- aucune"]
    out.append("")
    out.append("Les lignes bancaires brutes restent sur la VM ; un achat ne prouve ni la possession actuelle ni la "
               "présence sur place. Détail : memory_search (finance_month, finance_merchant, finance_purchase, "
               "finance_counterparty).")
    text = "\n".join(out)
    return {"key": "finances", "depth": "state", "version": None, "content": text[:budget],
            "built_at": datetime.now(timezone.utc), "watermark": None, "stale": False,
            "sources": [i["id"] for i in active + by["finance_overview"]], "deeper": [], "at": None}
