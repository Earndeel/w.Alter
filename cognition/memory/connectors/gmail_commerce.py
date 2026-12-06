#!/usr/bin/env python3
"""Purchases, deliveries, invoices, bookings and administrative mail from Gmail → Walter Memory, by their headers only
(2026-12-04, mission « documents officiels, e-mails » and « habitudes de consommation »). No model, no body read.

Gmail keeps only human correspondence as events (gmail_filter, decision 2026-10-02); the rest stays in Gmail. Order
confirmations, shipping notices, invoices, bookings and letters from administrations say a lot about what Monsieur
buys, owns, travels to and deals with, in their sender, date and subject alone (« Votre commande de « X » a été
expédiée »). They go through the documents door: one record per kind and year, one `## ` section per sender and month
listing the subjects (order numbers and credentials masked) — searchable, cited, local_only, re-read idempotently.
A subject says an order was placed or shipped: not that the object is still owned (inventory stays with its own
sources; the bank statement and the inventory can be crossed with it later).

06/12/2026 (Monsieur validated « Gmail en quatre couches »): the same reader covers the whole mailbox, still by
headers only, so nothing Gmail holds is out of Walter's sight:
1. references — every e-mail that is not human correspondence gets a line (date, sender, subject, its Gmail id; the
   original opens at https://mail.google.com/mail/u/0/#all/<id>);
2. index — those lines are searchable through the documents door; security and code messages never keep their subject:
   « code ou message de sécurité de <expéditeur> à <heure> » only;
3. deterministic classification — Gmail searches for orders, shipping, invoices, bookings and administrations, then
   rules on the subject and Gmail's own categories for accounts and subscriptions, social notifications, newsletters
   and the rest. A subscription e-mail says it existed then, not that it is still active;
4. model extraction stays with the human correspondence (gmail.py + gmail_filter → events → l3.extract): e-mails already
   kept as events are not listed again here.

Usage: gmail_commerce.py [--dry-run]        (grant google-memory, gmail.readonly)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

CONNECTOR = "gmail_commerce"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
KINDS = {
    "commandes": ('subject:(commande OR order OR "your order" OR "votre commande" OR "order confirmation" OR '
                  '"confirmation de commande") -in:sent -in:chats'),
    "livraisons": ('subject:(expédié OR expédiée OR shipped OR livraison OR livré OR delivered OR "has shipped") '
                   '-in:sent -in:chats'),
    "factures": "subject:(facture OR invoice OR receipt OR reçu) -in:sent -in:chats",
    "reservations": ('subject:(réservation OR booking OR reservation OR "e-ticket" OR boarding OR itinéraire OR '
                     'itinerary) -in:sent -in:chats'),
    "administratif": ("from:(impots.gouv.fr OR ameli.fr OR caf.fr OR ants.gouv.fr OR service-public.fr OR "
                      "francetravail.fr OR pole-emploi.fr OR urssaf.fr OR laposte.fr OR assurance-maladie.fr OR "
                      "interieur.gouv.fr OR diplomatie.gouv.fr) -in:sent"),
}
TITLES = {"commandes": "Commandes", "livraisons": "Expéditions et livraisons", "factures": "Factures et reçus",
          "reservations": "Réservations et voyages", "administratif": "Courriers d'administrations",
          "securite": "Codes et messages de sécurité", "abonnements": "Comptes et abonnements",
          "reseaux": "Notifications des réseaux sociaux", "promotions": "Lettres d'information et promotions",
          "autres": "Autres e-mails automatiques"}
CAVEAT = {
    "commandes": "Une commande ne dit pas que l'objet est encore possédé.",
    "livraisons": "Une expédition ne dit pas que l'objet est encore possédé.",
    "reservations": "Une réservation ne dit pas que le voyage a eu lieu.",
    "abonnements": "Un e-mail de compte ou d'abonnement dit qu'il existait à cette date, pas qu'il est encore actif.",
    "securite": "Le contenu et l'objet de ces messages ne sont jamais copiés : seulement l'expéditeur et l'heure.",
}
# rules on the headers of the mail no Gmail search above named (06/12/2026), first match wins; security comes first
import gmail_filter  # noqa: E402
SECURITY = re.compile(r"(?i)(mot de passe|password|réinitialis|reset|nouvelle connexion|new (sign[- ]in|login|device)|"
                      r"connexion (à|a) votre compte|alerte de sécurité|security alert|vérifi\w* (votre|ton) (adresse|e-?mail|"
                      r"identité)|verify your (email|account|identity)|two[- ]factor|2fa|double authentification)")
ACCOUNT = re.compile(r"(?i)(abonnement|subscription|renouvel|renewal|essai gratuit|free trial|trial|bienvenue|welcome|"
                     r"votre compte|your account|membership|adhésion|résiliation|cancel(l)?ation|plan |forfait)")
NEWSLETTER = re.compile(r"(?i)(newsletter|news@|info@|marketing|promo|digest|hello@|team@)")


def classify(m: dict) -> str:
    """The kind of an e-mail no Gmail search named, from its headers only."""
    subj, labels = m.get("subject") or "", m.get("labels") or []
    if gmail_filter.OTP.search(subj) or SECURITY.search(subj):
        return "securite"
    if ACCOUNT.search(subj):
        return "abonnements"
    if "CATEGORY_SOCIAL" in labels:
        return "reseaux"
    if "CATEGORY_PROMOTIONS" in labels or NEWSLETTER.search(m.get("domain", "") + " " + (m.get("sender") or "")):
        return "promotions"
    return "autres"
MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
NUMBER = re.compile(r"(?<![\w-])[#nN°]*\s?[A-Z]{0,4}[-\s]?\d[\d\s-]{5,}\d\b")


def list_ids(g, q: str) -> list[str]:
    out, page = [], None
    while True:
        d = g.get(API + "/messages", q=q, maxResults=500, pageToken=page)
        out += [m["id"] for m in d.get("messages", [])]
        page = d.get("nextPageToken")
        if not page:
            return out


def headers(g, mid: str) -> dict | None:
    d = g.get(f"{API}/messages/{mid}", format="metadata", metadataHeaders=["From", "Subject", "Date"])
    h = {x["name"].lower(): x["value"] for x in d.get("payload", {}).get("headers", [])}
    try:
        at = parsedate_to_datetime(h["date"]).astimezone(timezone.utc)
    except Exception:          # noqa: BLE001 — Gmail's own receive time
        at = datetime.fromtimestamp(int(d.get("internalDate", 0)) / 1000, timezone.utc)
    name, addr = parseaddr(h.get("from", ""))
    domain = addr.split("@")[-1].lower() if "@" in addr else ""
    return {"id": mid, "at": at, "sender": (name or domain or "?").strip('" '), "domain": domain,
            "subject": h.get("subject", "").strip(), "labels": d.get("labelIds", [])}


def subject(s: str) -> str:
    from walter_memory import privacy
    s = NUMBER.sub("[n°]", " ".join(s.split()))
    return (privacy.mask_secrets(privacy.scrub_credentials(s)) or "")[:200]


def sender_key(m: dict) -> str:
    """One sender = its mail domain without the usual sub-domains (« mail.amazon.fr » → « amazon.fr »)."""
    parts = m["domain"].split(".")
    return ".".join(parts[-3:] if len(parts) > 2 and parts[-2] in ("co", "com", "gouv") else parts[-2:]) or m["sender"]


def record(kind: str, year: int, msgs: list[dict]) -> str:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for m in msgs:
        groups[(sender_key(m), m["at"].month)].append(m)
    out = [f"# Gmail — {TITLES[kind]} {year} (en-têtes seulement)", "",
           f"Expéditeur, date et objet des e-mails « {TITLES[kind].lower()} » reçus par Monsieur en {year}. Les "
           "corps ne sont pas lus ; numéros et identifiants masqués. L'original s'ouvre dans Gmail à "
           "https://mail.google.com/mail/u/0/#all/<identifiant gmail>. " + CAVEAT.get(kind, ""), ""]
    for (key, month), ms in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        names = sorted({m["sender"] for m in ms})
        out.append(f"## {names[0]} — {MOIS[month]} {year} ({kind} {key})")
        seen = set()
        for m in sorted(ms, key=lambda m: m["at"]):
            if kind == "securite":      # never the subject: a code or a reset link may sit in it
                out.append(f"- {m['at']:%d/%m %H:%M} : code ou message de sécurité (gmail {m['id']})")
                continue
            s = subject(m["subject"])
            if (m["at"].date(), s) in seen:
                continue
            seen.add((m["at"].date(), s))
            out.append(f"- {m['at']:%d/%m} : {s} (gmail {m['id']})")
        out.append("")
    return "\n".join(out)


def run(dry_run: bool) -> dict:
    from google_api import Google
    from walter_memory import documents, ingestion
    from walter_memory.db import connection
    g = Google()
    ids = {k: list_ids(g, q) for k, q in KINDS.items()}
    kind_of: dict[str, str] = {}
    for k in KINDS:                    # one message in one kind: the first that names it (order before shipping…)
        for i in ids[k]:
            kind_of.setdefault(i, k)
    # the rest of the mailbox (06/12/2026): every e-mail not kept as human correspondence gets its reference
    with connection() as conn:
        kept = {r["source_id"] for r in conn.execute("select source_id from core.events where source = 'gmail'")}
    rest = [i for i in list_ids(g, "-in:chats -in:spam -in:trash") if i not in kind_of and i not in kept]
    summary = {"messages": len(kind_of) + len(rest), "kept_as_correspondence": len(kept)}
    if dry_run:
        return {**summary, "searched_kinds": len(kind_of), "rest": len(rest), "dry_run": True}
    inst = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, check=True).stdout.strip()
    cache = Path(inst) / "cache" / "memory" / "gmail_commerce.json"   # headers already read: never fetched twice
    cache.parent.mkdir(parents=True, exist_ok=True)
    seen = json.loads(cache.read_text()) if cache.exists() else {}
    from concurrent.futures import ThreadPoolExecutor

    def one(i: str):
        try:
            return i, headers(g, i)
        except Exception:              # noqa: BLE001 — a message deleted meanwhile: the next run lists it no more
            return i, None
    todo = [i for i in dict.fromkeys([*kind_of, *rest]) if i not in seen]
    # ~0.4 s of latency per call from the VM: 8 at a time (≈ 20 / s, under Gmail's 50 metadata reads / s per user)
    with ThreadPoolExecutor(8) as pool:
        for n, (i, m) in enumerate(pool.map(one, todo), 1):
            if m:
                seen[i] = {**m, "at": m["at"].isoformat()}
            if n % 1000 == 0:
                cache.write_text(json.dumps(seen)); os.chmod(cache, 0o600)
    cache.write_text(json.dumps(seen)); os.chmod(cache, 0o600)
    for i in rest:
        if i in seen:
            kind_of[i] = classify(seen[i])
    by: dict[tuple, list[dict]] = defaultdict(list)
    for i, k in kind_of.items():
        if i not in seen:
            continue
        m = dict(seen[i], at=datetime.fromisoformat(seen[i]["at"]))
        if "SPAM" in m.get("labels", []) or "TRASH" in m.get("labels", []):
            continue
        if k != "securite" and (gmail_filter.OTP.search(m["subject"] or "") or SECURITY.search(m["subject"] or "")):
            k = "securite"             # a code mail an order search also matched: never its subject
        by[(k, m["at"].year)].append(m)
    summary["by_kind"] = {k: sum(len(v) for (kk, _), v in by.items() if kk == k) for k in TITLES}
    out_dir = Path(inst) / "state" / "memory" / "achats"
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    written = 0
    for (k, y), ms in by.items():       # 06/12/2026: a year file is rewritten only when its content changed
        md = out_dir / f"gmail-{k}-{y}.md"
        text = record(k, y, ms)
        if md.exists() and md.read_text(encoding="utf-8") == text:
            continue
        md.write_text(text, encoding="utf-8")
        os.chmod(md, 0o600)
        written += 1
    synced = documents.sync() if written else {}
    ingestion.register_connector(CONNECTOR, "documents", "import",
                                 "Gmail purchases, deliveries, invoices, bookings, administrations: headers only")
    ingestion.mark_success(CONNECTOR)
    return {**summary, "files": len(by), "rewritten": written, "documents": {k: v for k, v in synced.items() if isinstance(v, (int, str))}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    print(json.dumps(run(ap.parse_args().dry_run), ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
