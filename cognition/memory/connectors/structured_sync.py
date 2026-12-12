#!/usr/bin/env python3
"""Daily incremental sync of the structured sources (06/12/2026, Monsieur: « programme les synchronisations
incrémentales de Notion, Google Sheets, contacts et gmail_commerce. Évite les réimports complets lorsque seules
quelques données ont changé. Revolut reste un export CSV historique. »).

No new connector: it runs the existing ones, each with its own incremental rule, one after the other:
- Notion inventory (`notion.py --objects --changed-only`) and the other bases (`notion.py <list> --changed-only`):
  two cheap calls per base say whether a row changed; unchanged bases are not read; a full read at least weekly;
- Notion pages (`notion_pages.py`): page bodies are cached by last edit, only edited pages are fetched;
- Google Sheets (`gsheets.py --changed-only`): Drive's modification time, an unchanged sheet is not read;
- address books (`contacts.py --changed-only`): read (seconds), nothing written when no card changed;
- Gmail purchases (`gmail_commerce.py`): headers already read are never fetched again; a year file is rewritten only
  when its content changed.
Each writes through the documents door, which versions only the sections that changed. Nothing is sent to a model.
The Notion token comes from the grant `notion` (reader memory), never a file. One source failing never stops the
others; its failure is recorded in `ingestion.failures` and the run exits non-zero.

Usage: structured_sync.py [--only notion,pages,sheets,contacts,commerce]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

HERE = Path(__file__).resolve().parent
CONNECTOR = "structured_sync"
NOTION = ["walter-secret", "grant", "exec", "notion", "--as", "memory", "--"]


def instance() -> Path:
    return Path(subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, check=True).stdout.strip())


def steps(inst: Path) -> list[tuple[str, list[str]]]:
    cfg = json.loads((inst / "config" / "memory" / "notion.json").read_text())
    bases = Path(tempfile.mkdtemp(prefix="notion-bases-")) / "bases.json"
    bases.write_text(json.dumps(cfg["bases"]))
    py = ["walter-python"]
    inv = cfg["inventory"]
    pages = [*py, str(HERE / "notion_pages.py"), "--budget", "900"]
    for d in cfg.get("pages_exclude_db", []):
        pages += ["--exclude-db", d]
    return [
        ("notion", [*NOTION, *py, str(HERE / "notion.py"), inv["id"], "--name", inv["name"], "--objects", "--changed-only"]),
        ("notion", [*NOTION, *py, str(HERE / "notion.py"), str(bases), "--changed-only"]),
        ("pages", [*NOTION, *pages]),
        ("sheets", [*py, str(HERE / "gsheets.py"), "--changed-only"]),
        ("contacts", [*py, str(HERE / "contacts.py"), "--changed-only"]),
        ("commerce", [*py, str(HERE / "gmail_commerce.py")]),
    ]


def short(out: str) -> dict | str:
    """The connector's JSON summary without long lists (the journal keeps counts, never contents)."""
    try:
        d = json.loads(out[out.index("{"):])
    except ValueError:
        return out.strip()[-300:]
    return {k: v for k, v in d.items() if isinstance(v, (int, float, bool, str)) or k in ("documents", "by_kind")}


def main() -> int:
    from walter_memory import ingestion, privacy
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", help="comma-separated: notion,pages,sheets,contacts,commerce")
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else None
    report, failed = {}, 0
    for name, argv in steps(instance()):
        if only and name not in only:
            continue
        r = subprocess.run(argv, capture_output=True, text=True, timeout=3600, cwd=str(HERE.parent))
        if r.returncode:
            failed += 1
            ingestion.record_failure(CONNECTOR, f"{name} exited {r.returncode}", stream=name,
                                     details={"stderr": privacy.mask_secrets(privacy.scrub_credentials((r.stderr or "")[-400:]))})
            report.setdefault(name, []).append({"error": r.returncode})
        else:
            report.setdefault(name, []).append(short(r.stdout))
    if not failed:
        ingestion.register_connector(CONNECTOR, "documents", "import", "daily incremental sync of the structured sources")
        ingestion.mark_success(CONNECTOR)
    print(json.dumps(report, ensure_ascii=False, default=str))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
