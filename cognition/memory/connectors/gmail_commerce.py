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
          "reservations": "Réservations et voyages", "administratif": "Courriers d'administrations"}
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
           f"Expéditeur, date et objet des e-mails « {TITLES[kind].lower()} » reçus par Monsieur en {year}, lus le "
           f"{datetime.now(timezone.utc):%d/%m/%Y}. Les corps ne sont pas lus ; numéros de commande masqués. Une "
           "commande ou une expédition ne dit pas que l'objet est encore possédé ; une réservation ne dit pas que le "
           "voyage a eu lieu.", ""]
    for (key, month), ms in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        names = sorted({m["sender"] for m in ms})
        out.append(f"## {names[0]} — {MOIS[month]} {year} ({kind} {key})")
        seen = set()
        for m in sorted(ms, key=lambda m: m["at"]):
            s = subject(m["subject"])
            if (m["at"].date(), s) in seen:
                continue
            seen.add((m["at"].date(), s))
            out.append(f"- {m['at']:%d/%m} : {s}")
        out.append("")
    return "\n".join(out)


def run(dry_run: bool) -> dict:
    from google_api import Google
    from walter_memory import documents, ingestion
    g = Google()
    ids = {k: list_ids(g, q) for k, q in KINDS.items()}
    kind_of: dict[str, str] = {}
    for k in KINDS:                    # one message in one kind: the first that names it (order before shipping…)
        for i in ids[k]:
            kind_of.setdefault(i, k)
    summary = {"messages": len(kind_of), "by_kind": {k: sum(v == k for v in kind_of.values()) for k in KINDS}}
    if dry_run:
        return {**summary, "dry_run": True}
    inst = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, check=True).stdout.strip()
    cache = Path(inst) / "cache" / "memory" / "gmail_commerce.json"   # headers already read: never fetched twice
    cache.parent.mkdir(parents=True, exist_ok=True)
    seen = json.loads(cache.read_text()) if cache.exists() else {}
    for i in kind_of:
        if i not in seen:
            m = headers(g, i)
            seen[i] = {**m, "at": m["at"].isoformat()}
            if len(seen) % 200 == 0:
                cache.write_text(json.dumps(seen)); os.chmod(cache, 0o600)
    cache.write_text(json.dumps(seen)); os.chmod(cache, 0o600)
    by: dict[tuple, list[dict]] = defaultdict(list)
    for i, k in kind_of.items():
        m = dict(seen[i], at=datetime.fromisoformat(seen[i]["at"]))
        if "SPAM" in m.get("labels", []) or "TRASH" in m.get("labels", []):
            continue
        by[(k, m["at"].year)].append(m)
    out_dir = Path(inst) / "state" / "memory" / "achats"
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    for (k, y), ms in by.items():
        md = out_dir / f"gmail-{k}-{y}.md"
        md.write_text(record(k, y, ms), encoding="utf-8")
        os.chmod(md, 0o600)
    synced = documents.sync()
    ingestion.register_connector(CONNECTOR, "documents", "import",
                                 "Gmail purchases, deliveries, invoices, bookings, administrations: headers only")
    ingestion.mark_success(CONNECTOR)
    return {**summary, "files": len(by), "documents": {k: v for k, v in synced.items() if isinstance(v, (int, str))}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    print(json.dumps(run(ap.parse_args().dry_run), ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
