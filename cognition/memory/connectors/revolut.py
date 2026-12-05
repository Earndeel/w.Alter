#!/usr/bin/env python3
"""Revolut statement (CSV export) → Walter Memory, deterministic, no model (2026-12-04).

One `transaction.recorded` event per row (source `revolut`, local_only, empty content: never indexed for search, and
the source is in organic.toml [privacy] raw_local_sources, so a cloud reader never receives raw bank rows). The payload
keeps every field of the export as exported (dates as written, amount, fee and currency of origin, product, state,
balance) plus a deterministic reading:
  nature        achat | remboursement | retrait | frais | revenu | virement_sortant | virement_entrant |
                interne (between the owner's own pockets/accounts) | conversion (currency exchange, both legs) |
                investissement | cashback | blocage | autre
  internal      true for interne / conversion / investissement moves: never counted as spending or income
  counterparty  merchant or person as written in the description (the owner's own name → internal)
The original CSV goes to the Raw Vault (encrypted zone) once; each event names it (payload.source_object).

Idempotent: the key of a row is the hash of its stable fields (type, product, start date, description, amount, fee,
currency) plus its rank among identical rows of the same export, so a later export that overlaps this one adds only
the new rows. A row's state (pending → completed) is not part of the key; a changed state is reported, not rewritten.
What it never does: assume the statement covers all the owner's finances, convert a currency silently, create an
entity for a merchant or a person (counterparties stay text; finances.py aggregates them).

Usage: revolut.py FILE.csv [--account NAME] [--dry-run]
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CONNECTOR = SOURCE = "revolut"
EVENT = "transaction.recorded"
FIELDS = ("Type", "Product", "Started Date", "Completed Date", "Description", "Amount", "Fee", "Currency", "State",
          "Balance")
INTERNAL = {"interne", "conversion", "investissement"}
LONG_NUMBER = re.compile(r"\b(?:[A-Z]{2}\d{2})?\d[\d ]{7,}\d\b")   # account / reference numbers: masked in the payload


def fold(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()).strip()


def owner_names(conn) -> list[str]:
    from walter_memory import entities
    oid = entities.owner_id(conn)
    if not oid:
        return []
    r = conn.execute("select canonical_name, aliases from core.entities where entity_id = %s", (oid,)).fetchone()
    names = {fold(n) for n in [r["canonical_name"], *(r["aliases"] or [])] if n and len(n) >= 5 and " " in n}
    return sorted(names)


def is_owner(name: str, owners: list[str]) -> bool:
    f = fold(name)
    return bool(f) and any(f == o or f.startswith(o + " ") or o.startswith(f + " ") and len(f) >= 8 for o in owners)


def read(conn, row: dict, owners: list[str]) -> dict:
    """The deterministic reading of one row (nature, internal, counterparty)."""
    t, product, desc = row["Type"], row["Product"], row["Description"].strip()
    amount = float(row["Amount"] or 0)
    d = fold(desc)
    cp = None
    m = re.match(r"(?i)^(?:transfer to|transfer from|to|payment from|from|international transfer to)\s+(.+)$", desc)
    if m:
        cp = m.group(1).strip()
    if t == "Card Payment":
        nature = "achat" if amount <= 0 else "remboursement"
        cp = desc
    elif t in ("Card Refund", "Refund", "FEE_REVERSAL"):
        nature, cp = "remboursement", desc
    elif t == "Exchange":
        nature = "conversion"
    elif t == "ATM":
        nature = "retrait"
    elif t in ("Fee", "Charge"):
        nature = "frais"
    elif t == "CASHBACK":
        nature = "cashback"
    elif t == "TEMP_BLOCK":
        nature = "blocage"
    elif t == "TRADE":
        nature = "revenu" if d.startswith("dividends") else "frais" if "tax" in d else "investissement"
    elif t in ("Transfer", "Topup", "Rev Payment", "REVX_TRANSFER"):
        if product != "Current" or re.match(r"^(to|from) [a-z]{3}$", d) or "pocket" in d or "savings" in d \
                or "vault" in d or t == "REVX_TRANSFER" or d.startswith(("top-up by", "top up", "apple pay")):
            nature = "interne"
        elif cp and is_owner(cp, owners):
            nature = "interne"
        else:
            nature = "virement_entrant" if amount > 0 else "virement_sortant"
    else:
        nature = "autre"
    if nature in INTERNAL:
        cp = None          # the owner's own pocket or account: not a counterparty
    return {"nature": nature, "internal": nature in INTERNAL, "counterparty": LONG_NUMBER.sub("[numéro masqué]", cp) if cp else None}


def ts(s: str) -> datetime:
    return datetime.strptime(s.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def rows_of(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows or tuple(rows[0].keys())[:len(FIELDS)] != FIELDS:
        raise SystemExit(f"unexpected header: {list(rows[0].keys()) if rows else 'empty file'}")
    return rows


def key_of(row: dict, rank: int) -> str:
    stable = [row[k] for k in ("Type", "Product", "Started Date", "Description", "Amount", "Fee", "Currency")]
    return hashlib.sha256(json.dumps(stable + [rank], ensure_ascii=False).encode()).hexdigest()[:32]


def register() -> None:
    from walter_memory import ingestion, types
    from walter_memory.db import connection
    types.register(EVENT, "One bank/payment transaction as exported by its institution (amount and currency of origin, "
                          "nature read deterministically; local_only, raw rows never reach a cloud reader).",
                   {"type": "object", "required": ["amount", "currency", "nature"]}, version=1)
    with connection() as conn:
        conn.execute("""insert into core.sources(source,kind,description,privacy_default)
                        values ('revolut','finance','Revolut statements (CSV exports, imported on demand)','local_only')
                        on conflict(source) do nothing""")
    ingestion.register_connector(CONNECTOR, SOURCE, "import",
                                 "Revolut CSV statement (on demand, deterministic): transactions → core.events, local_only")


def run(path: Path, account: str, dry_run: bool) -> dict:
    from walter_memory import events, ingestion, objects
    from walter_memory.db import connection
    rows = rows_of(path)
    seen = collections.Counter()
    out = collections.Counter()
    with connection() as conn:
        owners = owner_names(conn)
        if not dry_run:
            register()
            obj = objects.put_object(path, SOURCE, source_ref={"kind": "statement", "account": account},
                                     original_name=f"revolut-{account}-{path.stem}.csv", privacy_class="local_only",
                                     zone="secure", conn=conn)
        batch = []
        for row in rows:
            stable = tuple(row[k] for k in ("Type", "Product", "Started Date", "Description", "Amount", "Fee", "Currency"))
            rank = seen[stable]
            seen[stable] += 1
            r = read(conn, row, owners)
            out["nature:" + r["nature"]] += 1
            out["state:" + row["State"]] += 1
            payload = {
                "institution": "Revolut", "account": account, "product": row["Product"], "type": row["Type"],
                "started": row["Started Date"], "completed": row["Completed Date"] or None,
                "time_basis": "as exported (time zone not stated by the export)",
                "description": LONG_NUMBER.sub("[numéro masqué]", row["Description"].strip()),
                "amount": row["Amount"], "fee": row["Fee"], "currency": row["Currency"], "state": row["State"],
                "balance": row["Balance"] or None, **r,
                "source_object": None if dry_run else str(obj["id"]),
            }
            batch.append(dict(event_type=EVENT, source=SOURCE, source_account=account, source_id=key_of(row, rank),
                              occurred_at=ts(row["Started Date"]), privacy_class="local_only", content=None,
                              payload=payload))
        if dry_run:
            return {"rows": len(rows), "owner_names": len(owners), **out}
        res = {"inserted": 0, "duplicates": 0}
        for i in range(0, len(batch), 1000):
            got = events.record_events(batch[i:i + 1000], conn=conn)
            res["inserted"] += got["inserted"]
            res["duplicates"] += got["duplicates"]
        conn.execute("update ingestion.connectors set last_success_at = now() where connector = %s", (CONNECTOR,))
    ingestion.mark_success(CONNECTOR)
    return {"rows": len(rows), **res, "object": str(obj["id"]), "object_created": bool(obj.get("created")), **out}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file", type=Path)
    ap.add_argument("--account", default="principal")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    print(json.dumps(run(a.file, a.account, a.dry_run), ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
