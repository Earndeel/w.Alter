#!/usr/bin/env python3
"""Notion databases → Walter Memory, read-only and deterministic (2026-12-04; Monsieur validated the Notion import).

A Notion database is read through the API (never written) and goes through the existing doors, like the family tree:
1. a record in the instance's state, one `## ` section per row with its native properties (checkboxes, numbers, dates,
   tags, links, file counts, created / last edited), declared in documents.toml → `walter_memory.documents` turns each
   section into a versioned `document.section` event (the evidence) and a `doc_section` knowledge row: searchable, cited,
   a new version when the row changes in Notion;
2. with `--objects` (an inventory): each row is a physical object in the registry (entity_type `object`, never a file of
   the Raw Vault, never merged with a software `tool`) tied to the owner through the gate, citing its section:
     owns   « possédé » ticked → current as declared at the row's last edit; « prêté » → owned and lent
     owns   « commandé » ticked, not « possédé » → ordered, reception not confirmed
     wants  neither → considered, a need or something to buy again: the base does not say which
   Quantities, condition, price, purchase date, brand, model, tags and links stay as attributes of the relation and the
   object. An object already in the registry is reused only when exactly one `object` entity bears that name.
Every change carries the run's tag → `knowledge.revert(tag, confirm=True)`. Nothing is sent to a model.

Usage: NOTION_TOKEN=… notion.py DATABASE_ID --name inventaire [--objects] [--dry-run]
       (token: walter-secret exec --bind "NOTION_TOKEN=walter-secret://…" -- walter-python notion.py …)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CONNECTOR = "notion"
BUILDER = "notion"
API = "https://api.notion.com/v1/"
MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre"]


def call(path: str, body: dict | None = None) -> dict:
    h = {"Authorization": "Bearer " + os.environ["NOTION_TOKEN"], "Notion-Version": "2022-06-28",
         "Content-Type": "application/json"}
    r = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                               method="POST" if body is not None else "GET", headers=h)
    with urllib.request.urlopen(r, timeout=60) as fh:
        return json.load(fh)


def value(p: dict):
    t = p.get("type")
    v = p.get(t)
    if t in ("title", "rich_text"):
        return "".join(x.get("plain_text", "") for x in v).strip()
    if t in ("select", "status"):
        return (v or {}).get("name")
    if t == "multi_select":
        return [x["name"] for x in v]
    if t in ("number", "checkbox", "url", "email", "phone_number", "created_time", "last_edited_time"):
        return v
    if t == "date":
        return (v or {}).get("start")
    if t == "formula":
        return (v or {}).get((v or {}).get("type"))
    if t == "relation":
        return [x["id"] for x in v]
    if t == "files":
        return [x.get("name") or "fichier" for x in v]
    if t == "people":
        return [x.get("name") or x.get("id") for x in v]
    return None


def read_database(db_id: str) -> dict:
    meta = call("databases/" + db_id)
    rows, cursor = [], None
    while True:
        body = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
        d = call(f"databases/{db_id}/query", body)
        rows += d["results"]
        if not d.get("has_more"):
            break
        cursor = d["next_cursor"]
    title = "".join(x.get("plain_text", "") for x in meta.get("title") or []) or "Sans titre"
    schema = {k: p["type"] for k, p in meta["properties"].items()}
    items = []
    for r in rows:
        props = {k: value(p) for k, p in r["properties"].items()}
        name_key = next(k for k, t in schema.items() if t == "title")
        items.append({"id": r["id"], "name": props.pop(name_key) or "(sans nom)", "props": props,
                      "created": r["created_time"], "edited": r["last_edited_time"], "archived": r.get("archived", False),
                      "url": r.get("url")})
    return {"id": db_id, "title": title, "schema": schema, "items": items, "edited": meta.get("last_edited_time")}


FULL_EVERY_S = 7 * 86400   # a deleted row leaves no edit time behind: one full read a week catches it


def stamp(db_id: str) -> str:
    """What changed in a base, in two cheap calls: its own edit time and its most recently edited row (06/12/2026,
    Monsieur: « évite les réimports complets lorsque seules quelques données ont changé »)."""
    meta = call("databases/" + db_id)
    top = call(f"databases/{db_id}/query", {"page_size": 1,
                                             "sorts": [{"timestamp": "last_edited_time", "direction": "descending"}]})
    rows = top.get("results") or []
    return f"{meta.get('last_edited_time')}|{rows[0]['last_edited_time'] if rows else ''}"


def unchanged(db_id: str, st: str) -> bool:
    from walter_memory import ingestion
    cp = ingestion.get_checkpoint(CONNECTOR, db_id)
    read = cp.get("read_at")
    fresh = read and (datetime.now(timezone.utc) - datetime.fromisoformat(read)).total_seconds() < FULL_EVERY_S
    return bool(fresh and cp.get("stamp") == st)


def day(iso: str | None) -> str:
    if not iso:
        return ""
    d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return f"{d.day} {MOIS[d.month]} {d.year}"


SECRET_PROP = re.compile(r"(?i)\b(mdp|psw|pwd|pw|mots? ?de ?passe|password|passwd|pass|pin|code|token|secret|cl[ée]s?|key|api|login|"
                         r"identifiants?|2fa|otp|seed|iban|rib)\b|ip ?ad+ress")
IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")


def secret_prop(k: str) -> bool:
    """A property that holds credentials or account numbers is never copied (credentials live in Bitwarden only)."""
    return bool(SECRET_PROP.search(k.strip()))


def fmt(k: str, v, schema: dict, titles: dict | None = None) -> str | None:
    t = schema.get(k)
    if secret_prop(k) or v in (None, "", []) or (t == "checkbox" and v is False and k not in ("Possédé",)):
        return None
    if t == "checkbox":
        return f"- {k} : {'oui' if v else 'non'}"
    if t == "files":
        return f"- {k} : {len(v)} fichier(s) dans Notion"
    if t == "multi_select":
        return f"- {k} : {', '.join(v)}"
    if t == "relation":
        named = [titles[x] for x in v if titles and x in titles]
        return f"- {k} : " + (", ".join(named) + (f" (+{len(v) - len(named)} autre(s))" if len(named) < len(v) else "")
                              if named else f"{len(v)} lien(s) vers d'autres pages Notion")
    if t in ("rich_text", "title"):
        from walter_memory import privacy
        v = IP.sub("[adresse IP]", privacy.mask_secrets(privacy.scrub_credentials(v)) or "")
    if t == "date":
        return f"- {k} : {day(v) if 'T' in v else v}"
    if t == "number":
        return f"- {k} : {str(v).replace('.', ',')}"
    return f"- {k} : {v}"


def short(i: str) -> str:
    return i.replace("-", "")


def record(db: dict, label: str, titles: dict | None = None) -> str:
    items = [i for i in db["items"] if not i["archived"]]
    hidden = [k for k in db["schema"] if secret_prop(k)]
    out = [f"# Notion — base « {db['title']} » ({label})", "",
           f"Copie en lecture seule de la base Notion de Monsieur « {db['title']} » ({len(items)} lignes). "
           "Chaque section = une ligne avec ses propriétés telles que "
           "saisies dans Notion ; Notion fait foi. Une case non cochée ne prouve rien : la base peut ne pas être à jour."
           + (f" Propriétés secrètes jamais copiées : {', '.join(hidden)}." if hidden else ""), ""]
    for i in sorted(items, key=lambda i: i["name"].lower()):
        out.append(f"## {i['name']} (notion {short(i['id'])})")
        out += [x for x in (fmt(k, v, db["schema"], titles) for k, v in i["props"].items()) if x]
        out.append(f"- Ligne créée le {day(i['created'])}, modifiée le {day(i['edited'])}")
        out.append("")
    return "\n".join(out)


def stage(p: dict) -> tuple[str, str, str]:
    """(predicate, statut, certainty) of an inventory row."""
    if p.get("Possédé") or p.get("Prêté"):
        return ("owns", "possédé, prêté à quelqu'un" if p.get("Prêté") else "possédé",
                "déclaré par Monsieur dans Notion, vrai à la date de dernière modification de la ligne")
    if p.get("Commandé"):
        return ("owns", "commandé, réception non confirmée", "incertain : une commande n'est pas une possession confirmée")
    return ("wants", "non possédé : envisagé, besoin ou à racheter", "la base ne dit pas lequel ; à confirmer")


def tags(p: dict) -> list[str]:
    out = []
    for k, v in p.items():
        if isinstance(v, list) and (k.startswith("Tags") or k.startswith("Étiquettes")):
            out += [x for x in v if x not in out]
    return out


def objects(conn, db: dict, md: Path, tag: str) -> dict:
    from walter_memory import entities
    owner = entities.owner_id(conn)
    ev = {}
    for r in conn.execute("""select attributes->>'doc_key' k, source_event_ids[1]::text e from core.derived_items
                             where kind = 'doc_section' and status = 'derived' and attributes->>'path' = %s""", (str(md),)):
        m = re.search(r"\(notion ([0-9a-f]{32})\)\s*$", r["k"] or "")
        if m:
            ev[m.group(1)] = r["e"]
    g = entities.gate(conn, tag)
    by = f"deterministic:{BUILDER}"
    created = reused = relations = 0
    ids = []
    for i in db["items"]:
        if i["archived"]:
            continue
        p = i["props"]
        pred, statut, certainty = stage(p)
        inv = {"notion_id": i["id"], "base": db["title"], "tags": tags(p), "brand": p.get("Brand") or None,
               "model": p.get("Model") or None, "url": p.get("URL") or None, "created": i["created"], "edited": i["edited"]}
        inv = {k: v for k, v in inv.items() if v not in (None, "", [])}
        found = conn.execute("""select entity_id::text id, attributes from core.entities where entity_type = 'object'
                                and status = 'active' and (attributes->'inventaire'->>'notion_id' = %s
                                  or lower(canonical_name) = lower(%s))""", (i["id"], i["name"])).fetchall()
        mine = [f for f in found if ((f["attributes"] or {}).get("inventaire") or {}).get("notion_id") == i["id"]]
        found = mine or found
        if len(found) == 1:
            eid = found[0]["id"]
            attrs = dict(found[0]["attributes"] or {})
            if attrs.get("inventaire") != inv:
                g.alter("entities", eid, {"attributes": {**attrs, "inventaire": inv}}, op="qualify",
                        key=f"{tag}:entity:{eid}:{entities._digest(inv)}", decided_by=by, reason="ligne d'inventaire Notion")
            reused += 1
        else:
            eid = g.add("entities", {"entity_type": "object", "canonical_name": i["name"], "aliases": [entities.norm(i["name"])],
                                     "attributes": {"inventaire": inv, "physical": True}, "privacy_class": "local_only",
                                     "status": "active"},
                        key=f"{tag}:entity", verdict="new", decided_by=by, reason="objet de l'inventaire Notion")
            created += 1
        ids.append(eid)
        at = datetime.fromisoformat(i["edited"].replace("Z", "+00:00"))
        rel = {"statut": statut, "certitude": certainty, "source": f"Notion « {db['title']} »",
               "quantite": p.get("Quantité"), "etat": p.get("Etat"), "prix_achat": p.get("Prix d'achat"),
               "date_achat": p.get("Date d'achat"), "commande": bool(p.get("Commandé")), "prete": bool(p.get("Prêté")),
               "factures": len(p.get("Factures") or []), "epistemic": "stated_owner"}
        rel = {k: v for k, v in rel.items() if v not in (None, "", [])}
        evs = [ev[short(i["id"])]] if short(i["id"]) in ev else []
        other = "wants" if pred == "owns" else "owns"
        prev = conn.execute("""select relationship_id::text id from core.relationships where subject_id = %s and object_id = %s
                               and predicate = %s and derived_by = %s and status = 'derived' and valid_to is null""",
                            (owner, eid, other, BUILDER)).fetchone()
        if prev:                         # the row changed side (bought, or no longer owned): the old relation ends
            g.alter("relationships", prev["id"], {"valid_to": at}, op="relate", decided_by=by,
                    key=f"{tag}:end:{prev['id']}:{at.isoformat()}", reason=f"Notion : désormais « {statut} »")
        relations += entities.relate(conn, owner, pred, eid, evs, "local_only", at, derived_by=BUILDER, attributes=rel, gate_=g)
    return {"objects_created": created, "objects_reused": reused, "relations_created": relations, "sections": len(ev),
            "ids": ids}


def reconcile_purchases(conn, tag: str) -> dict:
    """Inventory ↔ bank transactions, deterministic: a card purchase at the shop of the row's link (its domain in the
    merchant's name), within 5 % of the row's price (30 or more), and the only such purchase → recorded on the owner's
    relation as `achat_possible` (date, amount, currency, merchant, event). A hint, never a change of status: a past
    purchase is not current ownership, and a « wants » row with a purchase may be bought, replaced or returned."""
    from urllib.parse import urlparse
    from walter_memory import entities, finances
    buys = [t for t in finances.load(conn) if t["nature"] == "achat"]
    rows = conn.execute("""select r.relationship_id::text rid, r.predicate, r.attributes ra, e.attributes->'inventaire' inv
                           from core.relationships r join core.entities e on e.entity_id = r.object_id
                           where r.derived_by = %s and r.status = 'derived' and r.valid_to is null
                             and e.entity_type = 'object'""", (BUILDER,)).fetchall()
    g = entities.gate(conn, tag)
    out = {"checked": 0, "matched": 0, "ambiguous": 0}
    for r in rows:
        price, url = (r["ra"] or {}).get("prix_achat"), (r["inv"] or {}).get("url")
        if not price or price < 30 or not url:
            continue
        out["checked"] += 1
        host = urlparse(url).netloc.lower().removeprefix("www.")
        shop = (host.split(".")[-2] if "." in host else host)[:8]
        m = [t for t in buys if len(shop) >= 4 and shop in finances.merchant_key(t["desc"]).replace(" ", "")
             and abs(-t["amount"] - price) <= max(1, price * 0.05)]
        if len(m) != 1:
            out["ambiguous"] += len(m) > 1
            continue
        t = m[0]
        hint = {"date": t["at"].date().isoformat(), "montant": -t["amount"], "devise": t["cur"], "marchand": t["desc"],
                "event_id": t["id"], "regle": "même boutique que le lien Notion, montant à 5 % du prix, achat unique",
                "portee": "indice d'achat, pas une preuve de possession actuelle"}
        if (r["ra"] or {}).get("achat_possible") != hint:
            g.alter("relationships", r["rid"], {"attributes": {**(r["ra"] or {}), "achat_possible": hint}}, op="relate",
                    decided_by=f"deterministic:{BUILDER}", key=f"{tag}:purchase:{r['rid']}:{t['id']}",
                    reason="rapprochement inventaire ↔ relevé bancaire")
        out["matched"] += 1
    return out


STOP = set("de du des la le les un une et en pour avec au aux sur the of and for with".split())


def reconcile_orders(conn, tag: str) -> dict:
    """Inventory ↔ order and shipping e-mails (gmail_commerce sections), deterministic: every significant word of the
    object's name (up to four; a single word only when it has seven letters or more) appears in the subject of an
    order or shipping e-mail, all from one sender → recorded on the owner's relation as `commande_possible` (sender,
    dates, section). A hint, never a change of status: an order is not current ownership."""
    from walter_memory import entities, finances
    secs = conn.execute("""select item_id::text id, content from core.derived_items
                           where kind = 'doc_section' and status = 'derived' and attributes->>'source' = 'achats'
                             and (content like '%%(commandes %%' or content like '%%(livraisons %%')""").fetchall()
    lines = []
    for sct in secs:
        head = sct["content"].split("\n", 1)[0].lstrip("# ")
        sender = head.split(" — ")[0]
        year = re.search(r"(\d{4}) \(", head)
        for ln in sct["content"].split("\n")[1:]:
            if ln.startswith("- "):
                lines.append((sct["id"], sender, (ln[2:7] + "/" + year.group(1)) if year else ln[2:7],
                              " " + re.sub(r"[^a-z0-9 ]", " ", finances.fold(ln)) + " "))
    rows = conn.execute("""select r.relationship_id::text rid, r.attributes ra, e.canonical_name name
                           from core.relationships r join core.entities e on e.entity_id = r.object_id
                           where r.derived_by = %s and r.status = 'derived' and r.valid_to is null
                             and e.entity_type = 'object'""", (BUILDER,)).fetchall()
    g = entities.gate(conn, tag)
    out = {"checked": 0, "matched": 0, "several_senders": 0}
    for r in rows:
        words = [w for w in re.sub(r"[^a-z0-9 ]", " ", finances.fold(r["name"])).split() if w not in STOP and len(w) >= 3][:4]
        if not words or (len(words) == 1 and len(words[0]) < 7):
            continue
        out["checked"] += 1
        m = [ln for ln in lines if all(f" {w} " in ln[3] for w in words)]
        if not m:
            continue
        if len({ln[1] for ln in m}) > 1:
            out["several_senders"] += 1
            continue
        hint = {"expediteur": m[0][1], "dates": sorted({ln[2] for ln in m})[:6], "sections": sorted({ln[0] for ln in m})[:6],
                "regle": "tous les mots du nom de l'objet dans l'objet d'un e-mail de commande ou d'expédition, un seul expéditeur",
                "portee": "indice de commande, pas une preuve de possession actuelle"}
        if (r["ra"] or {}).get("commande_possible") != hint:
            g.alter("relationships", r["rid"], {"attributes": {**(r["ra"] or {}), "commande_possible": hint}}, op="relate",
                    decided_by=f"deterministic:{BUILDER}", key=f"{tag}:order:{r['rid']}",
                    reason="rapprochement inventaire ↔ e-mails de commande")
        out["matched"] += 1
    return out


def run(db_id: str, label: str, as_objects: bool, dry_run: bool, changed_only: bool = False) -> dict:
    from walter_memory import documents, entities, ingestion
    from walter_memory.db import connection
    st = stamp(db_id)
    if changed_only and unchanged(db_id, st):
        return {"database": db_id, "unchanged": True}
    db = read_database(db_id)
    preds = {}
    for i in db["items"]:
        k = stage(i["props"])[1] if as_objects else "row"
        preds[k] = preds.get(k, 0) + 1
    summary = {"database": db["title"], "rows": len(db["items"]), "archived": sum(i["archived"] for i in db["items"]),
               "properties": len(db["schema"]), "stages": preds}
    if dry_run:
        return {**summary, "dry_run": True}
    state = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, check=True).stdout.strip()
    out_dir = Path(state) / "state" / "memory" / "notion"
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    md = out_dir / f"{label}.md"
    md.write_text(record(db, label), encoding="utf-8")
    os.chmod(md, 0o600)
    if not any(Path(m).resolve() == md.resolve() for s in documents.config() for m in __import__("glob").glob(s["path"])):
        raise SystemExit(f"{md} is not declared in documents.toml (a [[source]] with privacy = \"local_only\", split = \"h2\")")
    synced = documents.sync()
    ingestion.register_connector(CONNECTOR, "documents", "import",
                                 "Notion databases (read-only, deterministic): one record per base + objects of the inventory")
    out = {**summary, "record": str(md), "documents": {k: v for k, v in synced.items() if isinstance(v, (int, str))}}
    if as_objects:
        tag = f"notion-{label}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}"
        with connection() as conn:
            res = objects(conn, db, md, tag)
            res["purchases"] = reconcile_purchases(conn, tag)
            res["orders"] = reconcile_orders(conn, tag)
            ingestion.set_checkpoint(CONNECTOR, db_id, {"summary": summary, "edited": db["edited"], "stamp": st,
                                                        "read_at": datetime.now(timezone.utc).isoformat()}, conn=conn)
        entities.relevance(res.pop("ids"), tag=tag)
        out |= res | {"tag": tag, "undo": f"knowledge.revert({tag!r}, confirm=True)"}
    else:
        ingestion.set_checkpoint(CONNECTOR, db_id, {"summary": summary, "edited": db["edited"], "stamp": st,
                                                    "read_at": datetime.now(timezone.utc).isoformat()})
    ingestion.mark_success(CONNECTOR)
    return out


SKIP_DATABASES = re.compile(r"(?i)^(junk)$")   # a list of accounts and their passwords: nothing to learn, all to leak


def run_batch(specs: list[dict], dry_run: bool, changed_only: bool = False) -> dict:
    """Several databases at once (records only): relations between them are shown by the related row's title. With
    changed_only, nothing is read when no base changed; when one did, all are re-read (the titles of related rows come
    from the others) and the documents door writes a new version only of the sections that changed."""
    from walter_memory import documents, ingestion
    stamps = {s["id"]: stamp(s["id"]) for s in specs}
    if changed_only and all(unchanged(i, st) for i, st in stamps.items()):
        return {"databases": len(specs), "unchanged": True}
    dbs = [(s, read_database(s["id"])) for s in specs]
    dbs = [(s, d) for s, d in dbs if not SKIP_DATABASES.match(d["title"].strip()) and d["items"]]
    titles = {i["id"]: i["name"] for _, d in dbs for i in d["items"]}
    summary = {d["title"]: {"rows": len(d["items"]), "secret_properties_dropped": [k for k in d["schema"] if secret_prop(k)]}
               for _, d in dbs}
    if dry_run:
        return {"databases": summary, "dry_run": True}
    state = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, check=True).stdout.strip()
    out_dir = Path(state) / "state" / "memory" / "notion"
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    for s, d in dbs:
        md = out_dir / f"{s['name']}.md"
        md.write_text(record(d, s["name"], titles), encoding="utf-8")
        os.chmod(md, 0o600)
    synced = documents.sync()
    with __import__("walter_memory.db", fromlist=["connection"]).connection() as conn:
        for s, d in dbs:
            ingestion.set_checkpoint(CONNECTOR, s["id"], {"rows": len(d["items"]), "edited": d["edited"], "stamp": stamps[s["id"]],
                                                          "read_at": datetime.now(timezone.utc).isoformat()}, conn=conn)
    ingestion.mark_success(CONNECTOR)
    return {"databases": summary, "documents": {k: v for k, v in synced.items() if isinstance(v, (int, str))}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("database", help="a database id, or a JSON file [{id, name}] for several (records only)")
    ap.add_argument("--name", help="label of the record (file name), e.g. inventaire")
    ap.add_argument("--objects", action="store_true", help="rows are physical objects (an inventory)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--changed-only", action="store_true", help="skip a base whose rows did not change since the last read "
                    "(a full read at least weekly); the scheduled sync uses it")
    a = ap.parse_args()
    if a.database.endswith(".json"):
        res = run_batch(json.loads(Path(a.database).read_text()), a.dry_run, a.changed_only)
    else:
        res = run(a.database, a.name, a.objects, a.dry_run, a.changed_only)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
