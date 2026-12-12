#!/usr/bin/env python3
"""Address books of the owner → Walter Memory, read-only and deterministic (2026-12-04, mission « données structurées
sans modèle »): Google Contacts (People API, grant google-workspace) and the Mac's Contacts (its AddressBook database,
read over `ssh mac` in read-only mode). Nothing is written back, nothing is sent to a model.

No system of its own — the existing doors:
1. each card is an account of source `contacts` in `core.source_identities` (name, phones, e-mails, author human):
   `entities.reconcile_identities` then ties it to the Beeper, Gmail and Calendar accounts sharing a phone number or an
   e-mail (strong keys only: a name never merges two people) — the phone-only correspondents get their name;
2. a record in the instance's state, one `## ` section per card (documents.toml, local_only) = the cited evidence;
3. what a card states (birthday, organisation, job, nickname, city, named relations) goes on the person's entity under
   `attributes.contact`, through the gate (`knowledge.revert(tag)`), and the relation card reads the birthday as a date
   to come. A card says what Monsieur typed, sometimes years ago: not that it is still true.

Usage: contacts.py [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

CONNECTOR = "contacts"
SOURCE = "contacts"
BUILDER = "address_book"
GRANT = "google-workspace"
FIELDS = "names,nicknames,emailAddresses,phoneNumbers,birthdays,relations,organizations,addresses,metadata"
MAC_SQL = """
select r.Z_PK pk, r.ZUNIQUEID uid, r.ZFIRSTNAME first, r.ZLASTNAME last, r.ZNICKNAME nick, r.ZORGANIZATION org,
       r.ZJOBTITLE job, r.ZBIRTHDAY bday, r.ZBIRTHDAYYEAR byear, r.ZMODIFICATIONDATE modified,
       (select json_group_array(ZFULLNUMBER) from ZABCDPHONENUMBER where ZOWNER = r.Z_PK) phones,
       (select json_group_array(ZADDRESS) from ZABCDEMAILADDRESS where ZOWNER = r.Z_PK) emails,
       (select json_group_array(json_object('name', ZNAME, 'label', ZLABEL)) from ZABCDRELATEDNAME where ZOWNER = r.Z_PK) rel,
       (select json_group_array(json_object('city', ZCITY, 'country', ZCOUNTRYNAME)) from ZABCDPOSTALADDRESS where ZOWNER = r.Z_PK) addr
from ZABCDRECORD r where r.ZFIRSTNAME is not null or r.ZLASTNAME is not null or r.ZORGANIZATION is not null"""
RAW_NAME = re.compile(r"^(\+?[\d\s().-]{6,}|[^\s@]+@[^\s@]+|@.+)$")   # a number, an e-mail, a handle
CORE_DATA_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)


def _clean_label(s: str | None) -> str | None:
    if not s:
        return None
    s = s.strip("_$!<>")
    return {"Mother": "mère", "Father": "père", "Parent": "parent", "Brother": "frère", "Sister": "sœur",
            "Child": "enfant", "Spouse": "conjoint·e", "Partner": "partenaire", "Friend": "ami·e"}.get(s, s.lower())


def google_cards() -> list[dict]:
    from walter_secrets import grants
    out, page = [], None
    while True:
        r = httpx.get("https://people.googleapis.com/v1/people/me/connections", timeout=60,
                      params={"personFields": FIELDS, "pageSize": 1000, **({"pageToken": page} if page else {})},
                      headers={"Authorization": "Bearer " + grants.access(GRANT)})
        r.raise_for_status()
        d = r.json()
        out += d.get("connections", [])
        page = d.get("nextPageToken")
        if not page:
            break
    cards = []
    for p in out:
        name = ((p.get("names") or [{}])[0]).get("displayName")
        b = ((p.get("birthdays") or [{}])[0]).get("date") or {}
        orgs = p.get("organizations") or [{}]
        cards.append({
            "book": "google", "id": "google:" + p["resourceName"], "name": name,
            "nickname": ((p.get("nicknames") or [{}])[0]).get("value"),
            "phones": [x.get("canonicalForm") or x.get("value") for x in p.get("phoneNumbers") or [] if x.get("value")],
            "emails": [x["value"].lower() for x in p.get("emailAddresses") or [] if x.get("value")],
            "birthday": _birthday(b.get("year"), b.get("month"), b.get("day")),
            "organization": orgs[0].get("name"), "job": orgs[0].get("title"),
            "relations": [{"name": x.get("person"), "label": _clean_label(x.get("type"))} for x in p.get("relations") or []],
            "city": next((a.get("city") for a in p.get("addresses") or [] if a.get("city")), None),
            "country": next((a.get("country") for a in p.get("addresses") or [] if a.get("country")), None),
            "modified": max((s.get("updateTime", "") for s in p.get("metadata", {}).get("sources", [])), default=None),
        })
    return cards


def mac_cards() -> list[dict]:
    cmd = ("D=$(ls ~/Library/Application\\ Support/AddressBook/Sources/*/AddressBook-v22.abcddb | head -1); "
           f"sqlite3 -readonly -json \"$D\" \"{' '.join(MAC_SQL.split())}\"")
    raw = subprocess.run(["ssh", "-o", "ConnectTimeout=15", "mac", cmd], capture_output=True, text=True, timeout=120,
                         check=True).stdout
    cards = []
    for r in json.loads(raw or "[]"):
        bday = None
        if r["bday"] is not None:
            d = (CORE_DATA_EPOCH + timedelta(seconds=r["bday"])).date()      # stored at noon UTC: its date is the day
            bday = _birthday(r["byear"] if r["byear"] and r["byear"] != 1604 else None, d.month, d.day)
        name = " ".join(x for x in (r["first"], r["last"]) if x) or r["org"]
        cards.append({
            "book": "mac", "id": "mac:" + r["uid"], "name": name, "nickname": r["nick"],
            "phones": [p for p in json.loads(r["phones"]) if p], "emails": [e.lower() for e in json.loads(r["emails"]) if e],
            "birthday": bday, "organization": r["org"] if name != r["org"] else None, "job": r["job"],
            "relations": [{"name": x["name"], "label": _clean_label(x["label"])} for x in json.loads(r["rel"]) if x["name"]],
            "city": next((a["city"] for a in json.loads(r["addr"]) if a.get("city")), None),
            "country": next((a["country"] for a in json.loads(r["addr"]) if a.get("country")), None),
            "modified": (CORE_DATA_EPOCH + timedelta(seconds=r["modified"])).isoformat() if r["modified"] else None,
        })
    return cards


def _birthday(year, month, day) -> dict | None:
    if not (month and day):
        return None
    return {"month": int(month), "day": int(day), **({"year": int(year)} if year else {})}


DEFAULT_CC = "33"     # the owner's country: a national number typed without its prefix (« 06 12 … ») is French


def intl(p: str) -> str:
    d = re.sub(r"[^\d+]", "", p or "")
    if d.startswith("00"):
        return "+" + d[2:]
    if d.startswith("0") and len(d) == 10:
        return f"+{DEFAULT_CC}{d[1:]}"
    return d


def phones(card: dict) -> list[str]:
    from walter_memory import entities
    return sorted({p for p in (entities._norm_phone(intl(x)) for x in card["phones"]) if p})


def unshare(cards: list[dict]) -> int:
    """A number or an e-mail on the cards of two different people (a family landline, a shared box) is not a strong
    key: kept on neither card's account, or the reconciliation would make them one person. Two cards of the same
    person in both books (a name word in common) keep it."""
    from collections import defaultdict
    from walter_memory import entities
    words = lambda c: set(entities.norm(c["name"] or "").split())   # noqa: E731
    owners = defaultdict(list)
    for c in cards:
        for k in [("p", p) for p in phones(c)] + [("e", e) for e in c["emails"]]:
            owners[k].append(c)
    dropped = 0
    for (kind, v), cs in owners.items():
        if len(cs) > 1 and any(not (words(a) & words(b)) for a in cs for b in cs if a is not b):
            for c in cs:
                if kind == "p":
                    c["phones"] = [p for p in c["phones"] if entities._norm_phone(intl(p)) != v]
                else:
                    c["emails"] = [e for e in c["emails"] if e != v]
                c["shared"] = c.get("shared", 0) + 1
            dropped += 1
    return dropped


def facts(card: dict) -> dict:
    """What the card states, as kept on the entity (attributes.contact)."""
    f = {"birthday": card["birthday"], "nickname": card["nickname"], "organization": card["organization"],
         "job": card["job"], "city": card["city"], "country": card["country"],
         "relations": [r for r in card["relations"] if r["name"]] or None, "books": [card["book"]]}
    return {k: v for k, v in f.items() if v not in (None, "", [])}


def _day(b: dict) -> str:
    import notion
    return f"{b['day']} {notion.MOIS[b['month']]}" + (f" {b['year']}" if b.get("year") else "")


def record(cards: list[dict]) -> str:
    out = ["# Carnets d'adresses de Monsieur (Google Contacts et Contacts du Mac)", "",
           "Copie en lecture seule des fiches de contact, lue le " + datetime.now(timezone.utc).strftime("%d/%m/%Y")
           + ". Une fiche dit ce que Monsieur a saisi, parfois il y a longtemps : pas que c'est encore vrai. Les "
           "numéros et adresses servent à relier les comptes de messagerie à la bonne personne ; ils ne sont pas recopiés ici.",
           ""]
    for c in sorted(cards, key=lambda c: (c["name"] or "").lower()):
        out.append(f"## {c['name']} (contact {c['book']} {c['id'].split(':', 1)[1][-12:]})")
        if c["nickname"]:
            out.append(f"- Surnom : {c['nickname']}")
        if c["birthday"]:
            out.append(f"- Anniversaire : {_day(c['birthday'])}")
        if c["organization"] or c["job"]:
            out.append("- Travail : " + ", ".join(x for x in (c["job"], c["organization"]) if x))
        for r in c["relations"]:
            out.append(f"- Relation notée : {r['name']}" + (f" ({r['label']})" if r["label"] else ""))
        if c["city"] or c["country"]:
            out.append("- Adresse : " + ", ".join(x for x in (c["city"], c["country"]) if x) + " (ville seulement)")
        out.append(f"- {len(phones(c))} numéro(s), {len(c['emails'])} e-mail(s) ; carnet {c['book']}"
                   + (f" ; {c['shared']} coordonnée(s) partagée(s) avec une autre fiche, non utilisée(s) pour relier"
                      if c.get("shared") else "")
                   + (f", fiche modifiée le {c['modified'][:10]}" if c.get("modified") else ""))
        out.append("")
    return "\n".join(out)


def run(dry_run: bool, changed_only: bool = False) -> dict:
    from walter_memory import documents, entities, events, ingestion
    from walter_memory.db import connection
    cards, errors = [], {}
    for book, read in (("google", google_cards), ("mac", mac_cards)):
        try:
            cards += read()
        except Exception as e:          # the Mac may be off: the other book still goes in, the next run completes it
            errors[book] = str(e)[:160]
    shared = unshare(cards)
    summary = {"shared_keys_dropped": shared, "cards": len(cards), "by_book": {b: sum(c["book"] == b for c in cards) for b in ("google", "mac")},
               "with_phone": sum(bool(phones(c)) for c in cards), "with_email": sum(bool(c["emails"]) for c in cards),
               "birthdays": sum(bool(c["birthday"]) for c in cards), "errors": errors}
    # 06/12/2026 (Monsieur: « évite les réimports complets lorsque seules quelques données ont changé »): the two books
    # are read (a few seconds), but nothing is written or reconciled when no card changed since the last complete run
    digest = entities._digest(sorted(json.dumps(c, sort_keys=True, default=str) for c in cards))
    if changed_only and not errors and ingestion.get_checkpoint(CONNECTOR, "all").get("digest") == digest:
        return {**summary, "unchanged": True}
    summary["digest"] = digest if not errors else None
    if dry_run or not cards:
        return {**summary, "dry_run": dry_run}
    inst = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, check=True).stdout.strip()
    out_dir = Path(inst) / "state" / "memory" / "contacts"
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    for book in summary["by_book"]:
        if book in errors:
            continue           # keep that book's last record as it was
        md = out_dir / f"carnet-{book}.md"
        md.write_text(record([c for c in cards if c["book"] == book]), encoding="utf-8")
        os.chmod(md, 0o600)
    synced = documents.sync()
    ingestion.register_connector(CONNECTOR, "documents", "import",
                                 "Address books (Google Contacts, Mac Contacts), read-only: accounts + card record")
    with connection() as conn:
        conn.execute("""insert into core.sources (source, kind, description, privacy_default) values (%s, 'contacts',
                        'Address books (Google Contacts, Mac Contacts), read-only', 'local_only')
                        on conflict (source) do nothing""", (SOURCE,))
        for c in cards:
            events.upsert_identity(conn, SOURCE, {
                "account": c["book"], "external_id": c["id"], "display_name": c["name"], "phones": phones(c),
                "emails": c["emails"], "attributes": {"author": "human", "address_book": c["book"], "contact": facts(c)}})
            # a card's numbers and addresses are the card's as it is now (the upsert only adds)
            conn.execute("""update core.source_identities set phones = %s, emails = %s
                            where source = %s and account = %s and external_id = %s""",
                         (phones(c), c["emails"], SOURCE, c["book"], c["id"]))
    tag = f"contacts-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}"
    rec = entities.reconcile_identities(tag=tag)
    qualified = renamed = 0
    with connection() as conn:
        g = entities.gate(conn, tag)
        rows = conn.execute("""select l.entity_id::text eid, si.attributes->'contact' c, e.attributes ea,
                                      si.display_name card_name, e.canonical_name, e.aliases
                               from core.source_identities si join core.identity_links l on l.identity_id = si.identity_id
                               join core.entities e on e.entity_id = l.entity_id
                               where si.source = %s and l.status = 'confirmed' and e.status <> 'merged'""",
                            (SOURCE,)).fetchall()
        merged: dict[str, dict] = {}
        for r in rows:                     # one person in both books: the two cards' statements together
            m = merged.setdefault(r["eid"], {"ea": dict(r["ea"] or {}), "c": {}, "name": r["canonical_name"],
                                             "aliases": r["aliases"] or [], "card": r["card_name"]})
            for k, v in (r["c"] or {}).items():
                if k == "books":
                    m["c"]["books"] = sorted(set(m["c"].get("books", [])) | set(v))
                elif k not in m["c"] or (k == "birthday" and v.get("year") and not m["c"][k].get("year")):
                    m["c"][k] = v
        for eid, m in merged.items():
            if m["ea"].get("contact") != m["c"]:
                g.alter("entities", eid, {"attributes": {**m["ea"], "contact": m["c"]}}, op="qualify",
                        key=f"{tag}:entity:{eid}:{entities._digest(m['c'])}", decided_by=f"deterministic:{BUILDER}",
                        reason="fiche du carnet d'adresses de Monsieur")
                qualified += 1
            if m["card"] and RAW_NAME.match(m["name"] or "") and m["card"] != m["name"]:
                g.alter("entities", eid, {"canonical_name": m["card"],
                                          "aliases": sorted(set(m["aliases"]) | {m["name"]})}, op="qualify",
                        key=f"{tag}:name:{eid}", decided_by=f"deterministic:{BUILDER}",
                        reason="nom d'un numéro ou d'une adresse : le nom de la fiche de Monsieur")
                renamed += 1
        ingestion.set_checkpoint(CONNECTOR, "all", summary, conn=conn)
    entities.relevance(list(merged), tag=tag)
    ingestion.mark_success(CONNECTOR)
    return {**summary, "documents": {k: v for k, v in synced.items() if isinstance(v, (int, str))},
            "reconcile": {k: v for k, v in rec.items() if k != "pairs"}, "people_with_card": len(merged),
            "qualified": qualified, "renamed": renamed, "tag": tag, "undo": f"knowledge.revert({tag!r}, confirm=True)"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--changed-only", action="store_true", help="write nothing when no card changed since the last "
                    "complete run; the scheduled sync uses it")
    a = ap.parse_args()
    print(json.dumps(run(a.dry_run, a.changed_only), ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
