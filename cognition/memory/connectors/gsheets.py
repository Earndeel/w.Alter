#!/usr/bin/env python3
"""Google Sheets of the owner → Walter Memory, read-only and deterministic (2026-12-04, mission « données structurées
sans modèle »).

Same door as Notion and the family tree: a record in the instance's state (one file per spreadsheet, one `## ` section
per tab and block of rows, the table as typed in Sheets), declared in documents.toml → `walter_memory.documents` makes
each section a versioned `document.section` event + a `doc_section` row: searchable, cited, re-versioned when the sheet
changes. Nothing is sent to a model, nothing is written in Google.

Which sheets: the instance lists them (`@instance/config/memory/sheets.json`: [{"id", "name", "why"}]) — public
datasets, technical lists and copies of a statement already imported (the Revolut CSV) stay out. Columns whose header
names credentials are never copied (same rule as Notion), cell text goes through the credential scrubber.

Usage: gsheets.py [--dry-run]     (grant google-workspace, renewed by walter-secrets)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

CONNECTOR = "gsheets"
GRANT = "google-workspace"
API = "https://sheets.googleapis.com/v4/spreadsheets/"
BLOCK = 40          # rows per section: a cited piece of evidence stays small
MAX_ROWS = 400      # per tab; beyond, the record says how many rows were left out
CELL = 200


def _get(url: str, **params) -> dict:
    from walter_secrets import grants
    for attempt in range(6):
        r = httpx.get(url, params=params, timeout=60, headers={"Authorization": "Bearer " + grants.access(GRANT)})
        if r.status_code == 429 or r.status_code >= 500:     # 60 reads / minute / user
            time.sleep(15 * (attempt + 1)); continue
        r.raise_for_status()
        time.sleep(1.1)
        return r.json()
    r.raise_for_status()
    return {}


def modified(sid: str) -> str | None:
    """Its last modification in Drive (one call): an unchanged sheet is not read again (06/12/2026, Monsieur: « évite
    les réimports complets lorsque seules quelques données ont changé »)."""
    try:
        return _get("https://www.googleapis.com/drive/v3/files/" + sid, fields="modifiedTime").get("modifiedTime")
    except httpx.HTTPError:
        return None


def read_sheet(sid: str) -> dict:
    meta = _get(API + sid, fields="properties(title),sheets.properties.title")
    tabs = []
    for s in meta.get("sheets", []):
        t = s["properties"]["title"]
        v = _get(API + sid + "/values/" + urllib.parse.quote("'" + t.replace("'", "''") + "'")).get("values", [])
        tabs.append({"title": t, "rows": [r for r in v if any(str(c).strip() for c in r)]})
    return {"id": sid, "title": meta["properties"]["title"], "tabs": tabs}


def _cell(v) -> str:
    from walter_memory import privacy
    import notion
    s = " ".join(str(v).split())
    s = notion.IP.sub("[adresse IP]", privacy.mask_secrets(privacy.scrub_credentials(s)) or "")
    return (s[:CELL] + "…" if len(s) > CELL else s).replace("|", "/")


def record(sheet: dict, name: str, why: str, modified: str | None) -> str:
    import notion
    out = [f"# Google Sheets — « {sheet['title']} » ({name})", "",
           "Copie en lecture seule d'un tableau Google Sheets de Monsieur"
           + (f", modifié dans Drive le {notion.day(modified)}" if modified else "") + ". "
           + (why + ". " if why else "") + "Le tableau fait foi ; la première ligne non vide de chaque onglet sert "
           "d'en-tête. Un tableau peut être une recherche, un brouillon ou un travail : il ne dit pas à lui seul ce que "
           "Monsieur possède, fait ou préfère.", ""]
    for tab in sheet["tabs"]:
        rows = tab["rows"]
        if not rows:
            continue
        head, body = rows[0], rows[1:]
        width = max(len(r) for r in rows)
        head = [h if str(h).strip() else f"col{i + 1}" for i, h in enumerate(head + [""] * (width - len(head)))]
        keep = [i for i, h in enumerate(head) if not notion.secret_prop(str(h))]
        dropped = [head[i] for i in range(width) if i not in keep]
        shown = body[:MAX_ROWS]
        for b in range(0, max(len(shown), 1), BLOCK):
            part = shown[b:b + BLOCK]
            out.append(f"## {tab['title']} — lignes {b + 2} à {b + 1 + len(part)} (sheets {sheet['id'][:12]})"
                       if len(shown) > BLOCK else f"## {tab['title']} (sheets {sheet['id'][:12]})")
            if b == 0 and dropped:
                out.append(f"Colonnes secrètes jamais copiées : {', '.join(map(str, dropped))}.")
            out.append("| " + " | ".join(_cell(head[i]) for i in keep) + " |")
            out.append("|" + "---|" * len(keep))
            for r in part:
                r = r + [""] * (width - len(r))
                out.append("| " + " | ".join(_cell(r[i]) for i in keep) + " |")
            out.append("")
        if len(body) > MAX_ROWS:
            out += [f"({len(body) - MAX_ROWS} lignes suivantes de l'onglet non copiées.)", ""]
    return "\n".join(out)


def run(dry_run: bool, changed_only: bool = False) -> dict:
    from walter_memory import documents, ingestion
    inst = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, check=True).stdout.strip()
    specs = json.loads((Path(inst) / "config" / "memory" / "sheets.json").read_text())
    out_dir = Path(inst) / "state" / "memory" / "tableaux"
    summary = {}
    sheets = []
    unchanged = 0
    for s in specs:
        s = {**s, "modified": modified(s["id"]) or s.get("modified")}
        if changed_only and s["modified"] and ingestion.get_checkpoint(CONNECTOR, s["id"]).get("modified") == s["modified"]:
            unchanged += 1
            continue
        sh = read_sheet(s["id"])
        sheets.append((s, sh))
        summary[s["name"]] = {t["title"]: len(t["rows"]) for t in sh["tabs"]}
    if dry_run:
        return {"sheets": summary, "unchanged": unchanged, "dry_run": True}
    if not sheets:
        return {"sheets": {}, "unchanged": unchanged}
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    for s, sh in sheets:
        if not any(t["rows"] for t in sh["tabs"]):
            continue
        md = out_dir / f"{s['name']}.md"
        md.write_text(record(sh, s["name"], s.get("why", ""), s.get("modified")), encoding="utf-8")
        os.chmod(md, 0o600)
    synced = documents.sync()
    ingestion.register_connector(CONNECTOR, "documents", "import",
                                 "Google Sheets chosen by the instance (read-only, deterministic): one record per sheet")
    from walter_memory.db import connection
    with connection() as conn:
        for s, sh in sheets:
            ingestion.set_checkpoint(CONNECTOR, s["id"], {"tabs": summary[s["name"]], "modified": s["modified"]}, conn=conn)
    ingestion.mark_success(CONNECTOR)
    return {"sheets": summary, "unchanged": unchanged, "documents": {k: v for k, v in synced.items() if isinstance(v, (int, str))}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--changed-only", action="store_true", help="read only the sheets Drive says were modified since the "
                    "last read; the scheduled sync uses it")
    a = ap.parse_args()
    print(json.dumps(run(a.dry_run, a.changed_only), ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
