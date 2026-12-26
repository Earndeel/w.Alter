#!/usr/bin/env python3
"""The text of every Notion page → Walter Memory, read-only and deterministic (2026-12-04, mission « assimilation
globale »: « importe et indexe les 701 pages restantes »).

The databases' rows already came in as their properties (notion.py); this reads what is written INSIDE the pages —
standalone pages and database rows alike — through the same door: records in the instance's state, one `## ` section
per page (title, place in the workspace, created / edited, body as text), declared in documents.toml (source
`notion-pages`, local_only) → `walter_memory.documents` makes each section a versioned `document.section` event and a
searchable, cited `doc_section` row; a page edited in Notion gives a new version. One record per top-level page of the
workspace (its whole tree), so a record stays readable.

Never written in Notion. Credentials, IP addresses and long numbers are masked by the same scrubbers as the databases;
rows of a base given with `--exclude-db` (today « Junk ») and archived pages stay out. Block bodies are cached by page and last edit (`@instance/cache/memory/notion_pages.json`, 0600): a
re-run reads only what changed. Nothing is sent to a model.

Usage: walter-secret exec --timeout 300 --bind "NOTION_TOKEN=…" -- walter-python notion_pages.py --budget 240 --out FILE
       [--dry-run] [--exclude-db ID …]   (repeat until the summary has no « deferred »: the cache keeps what is read)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import notion  # noqa: E402

CONNECTOR = "notion_pages"
MAX_DEPTH = 6          # nested blocks (toggles, lists) read this deep
MAX_PAGE_CHARS = 12000  # beyond, the section says how much was left out
LONG_NUMBER = re.compile(r"\b(?:[A-Z]{2}\d{2})?\d[\d ]{9,}\d\b")


def api(path: str, body: dict | None = None) -> dict:
    for attempt in range(6):
        try:
            d = notion.call(path, body)
            time.sleep(0.35)             # 3 requests / second
            return d
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2 * (attempt + 1))
                continue
            raise
    return notion.call(path, body)


def all_pages() -> list[dict]:
    out, cursor = [], None
    while True:
        d = api("search", {"page_size": 100, "filter": {"property": "object", "value": "page"},
                           **({"start_cursor": cursor} if cursor else {})})
        out += d["results"]
        if not d.get("has_more"):
            return out
        cursor = d["next_cursor"]


def title_of(p: dict) -> str:
    for v in (p.get("properties") or {}).values():
        if v.get("type") == "title":
            return "".join(x.get("plain_text", "") for x in v["title"]).strip() or "Sans titre"
    return "Sans titre"


def text(rich: list) -> str:
    return "".join(x.get("plain_text", "") for x in rich or [])


def block_lines(b: dict, depth: int) -> list[str]:
    t = b.get("type")
    v = b.get(t) or {}
    pad = "  " * depth
    if t in ("paragraph", "quote", "callout"):
        s = text(v.get("rich_text"))
        return [pad + ("> " if t == "quote" else "") + s] if s.strip() else []
    if t in ("heading_1", "heading_2", "heading_3"):
        s = text(v.get("rich_text"))
        return [pad + "#" * (int(t[-1]) + 2) + " " + s] if s.strip() else []   # never `## `: it would split the record
    if t in ("bulleted_list_item", "numbered_list_item", "toggle"):
        return [pad + "- " + text(v.get("rich_text"))]
    if t == "to_do":
        return [pad + ("- [x] " if v.get("checked") else "- [ ] ") + text(v.get("rich_text"))]
    if t == "code":
        return [pad + "(code) " + text(v.get("rich_text"))[:1500]]
    if t == "table_row":
        return [pad + "| " + " | ".join(text(c) for c in v.get("cells") or []) + " |"]
    if t in ("bookmark", "embed", "link_preview"):
        return [pad + "lien : " + (v.get("url") or "")]
    if t in ("image", "file", "pdf", "video", "audio"):
        name = v.get("name") or text(v.get("caption")) or t
        return [pad + f"[{t} : {name}]"]
    if t == "child_page":
        return [pad + f"→ sous-page « {v.get('title', '')} »"]
    if t == "child_database":
        return [pad + f"→ base « {v.get('title', '')} »"]
    if t == "equation":
        return [pad + (v.get("expression") or "")]
    return []


def read_blocks(block_id: str, depth: int = 0) -> list[str]:
    lines, cursor = [], None
    while True:
        d = api(f"blocks/{block_id}/children?page_size=100" + (f"&start_cursor={cursor}" if cursor else ""))
        for b in d["results"]:
            lines += block_lines(b, depth)
            if b.get("has_children") and depth < MAX_DEPTH and b["type"] not in ("child_page", "child_database"):
                lines += read_blocks(b["id"], depth + 1)
        if not d.get("has_more"):
            return lines
        cursor = d["next_cursor"]


def clean(s: str) -> str:
    from walter_memory import privacy
    s = privacy.mask_secrets(privacy.scrub_credentials(s)) or ""
    return LONG_NUMBER.sub("[numéro masqué]", notion.IP.sub("[adresse IP]", s))


def masked(lines: list[str]) -> list[str]:
    return clean("\n".join(lines)).split("\n")              # together: a password can stand on the line under its label


def kept(p: dict) -> dict:
    """A page as the cache keeps it: its title, masked, and no other property (the columns « mdp », « code »… of a base came
    along in clear until 24/12/2026)."""
    return {**{k: p.get(k) for k in ("id", "parent", "created_time", "last_edited_time", "archived", "in_trash")},
            "properties": {"title": {"type": "title", "title": [{"plain_text": clean(title_of(p))}]}}}


def save(path: Path, cache: dict, meta: dict) -> None:
    """The read cache, never in clear and readable by root only from its first byte."""
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as h:
        json.dump({**cache, "_meta": meta}, h, ensure_ascii=False)
    os.replace(tmp, path)


def slug(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:50] or "sans-titre"


def run(dry_run: bool, exclude_db: list[str], budget: float = 0, from_cache: bool = False) -> dict:
    from walter_memory import documents, ingestion
    inst = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, check=True).stdout.strip()
    cache_p = Path(inst) / "cache" / "memory" / "notion_pages.json"
    cache_p.parent.mkdir(parents=True, exist_ok=True)
    cache = json.loads(cache_p.read_text()) if cache_p.exists() else {}
    meta = cache.pop("_meta", {})
    if from_cache:            # build the records from what the last complete read kept: no token, no API call
        pages, dbs = meta["pages"], meta["dbs"]
    else:
        pages = [p for p in all_pages() if not p.get("archived") and not p.get("in_trash")]
        dbs = dict(meta.get("dbs") or {})
    pages = [kept(p) for p in pages]
    cache = {k: {**v, "lines": masked(v["lines"])} for k, v in cache.items()}      # what an older run kept in clear
    excl = {x.replace("-", "") for x in exclude_db}
    info = {p["id"]: p for p in pages}

    def parent_of(p: dict) -> tuple[str | None, str]:
        par = p.get("parent") or {}
        k = par.get("type")
        return (par.get(k) if k in ("page_id", "database_id", "block_id") else None), k

    def db_title(dbid: str) -> str:
        if dbid not in dbs and not from_cache:
            try:
                meta = api("databases/" + dbid)
                dbs[dbid] = "".join(x.get("plain_text", "") for x in meta.get("title") or []) or "base sans titre"
            except urllib.error.HTTPError:
                dbs[dbid] = "base"
        return dbs.get(dbid, "base")

    def chain(p: dict) -> list[str]:
        out, seen, cur = [], set(), p
        while True:
            pid, kind = parent_of(cur)
            if not pid or pid in seen:
                return out
            seen.add(pid)
            if kind == "database_id":
                out.insert(0, "base « " + db_title(pid) + " »")
                nxt = None
            else:
                nxt = info.get(pid)
            if nxt is None:
                return out
            out.insert(0, title_of(nxt))
            cur = nxt

    stats = defaultdict(int)
    t0 = time.monotonic()
    groups: dict[str, list[str]] = defaultdict(list)
    for p in sorted(pages, key=lambda p: p["created_time"]):
        pid, kind = parent_of(p)
        if kind == "database_id" and pid and pid.replace("-", "") in excl:
            stats["excluded"] += 1
            cache.pop(p["id"], None)
            continue
        key = p["id"]
        if cache.get(key, {}).get("edited") != p["last_edited_time"]:
            if from_cache:
                stats["missing_from_cache"] += 1
                continue
            if budget and time.monotonic() - t0 > budget:
                stats["deferred"] += 1      # read by the next run (the cache keeps what is done)
                continue
            try:
                body = read_blocks(p["id"])
            except urllib.error.HTTPError as e:
                stats[f"unreadable_{e.code}"] += 1
                continue
            cache[key] = {"edited": p["last_edited_time"], "lines": masked(body)}
            stats["read"] += 1
            if stats["read"] % 10 == 0:
                save(cache_p, cache, {"pages": [], "dbs": dbs})
        else:
            stats["cached"] += 1
        lines = [ln for ln in cache[key]["lines"] if ln.strip()]
        path = chain(p)
        root = path[0] if path else title_of(p)
        if not lines and kind == "database_id":
            stats["empty_rows"] += 1        # a row with no body: its properties are already in the base's record
            continue
        body = clean("\n".join(lines))
        cut = ""
        if len(body) > MAX_PAGE_CHARS:
            cut = f"\n({len(body) - MAX_PAGE_CHARS} caractères suivants non copiés ; la page Notion fait foi.)"
            body = body[:MAX_PAGE_CHARS]
        head = [f"## {clean(title_of(p))} (notion {notion.short(p['id'])})"]
        if path:
            head.append("Emplacement : " + " › ".join(clean(x) for x in path))
        head.append(f"Page créée le {notion.day(p['created_time'])}, modifiée le {notion.day(p['last_edited_time'])}"
                    + (" — ligne d'une base (ses propriétés sont dans le relevé de la base)." if kind == "database_id"
                       else "."))
        sec = head + ["", body or "(page sans texte : un titre seul ou des sous-pages)"] + ([cut.strip()] if cut else [])
        groups[root].append("\n".join(x for x in sec if x) + "\n")
        stats["sections"] += 1
    save(cache_p, cache, {"pages": pages, "dbs": dbs, "at": datetime.now(timezone.utc).isoformat()})     # an API read cache, not memory
    out_dir = Path(inst) / "state" / "memory" / "notion-pages"
    summary = {"pages": len(pages), **stats, "records": len(groups)}
    if dry_run or stats.get("deferred") or stats.get("missing_from_cache"):
        return {**summary, "dry_run": True}
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    now = datetime.now(timezone.utc).isoformat()
    written = set()
    for root, secs in groups.items():
        md = out_dir / f"{slug(root)}.md"
        n = 2
        while md.name in written:
            md = out_dir / f"{slug(root)}-{n}.md"; n += 1
        written.add(md.name)
        md.write_text(f"# Notion — « {clean(root)} » et ses pages (texte des pages)\n\n"
                      "Texte des pages Notion de Monsieur, lu en lecture seule. La page Notion fait "
                      "foi ; secrets, adresses IP et longs numéros masqués. Une page peut être une note, une recherche, un "
                      "brouillon ou un modèle copié : elle ne dit pas à elle seule ce que Monsieur pense, possède ou a "
                      "fait.\n\n" + "\n".join(secs), encoding="utf-8")
        os.chmod(md, 0o600)
    synced = documents.sync()
    ingestion.register_connector(CONNECTOR, "documents", "import",
                                 "Notion pages' text (read-only, deterministic): one record per top-level page")
    ingestion.mark_success(CONNECTOR)
    return {**summary, "documents": {k: v for k, v in synced.items() if isinstance(v, (int, str))}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--exclude-db", action="append", default=[], help="database id whose rows stay out (e.g. Junk)")
    ap.add_argument("--budget", type=float, default=0, help="seconds of reading, then stop (the next run continues); "
                    "records are written only by a run that read everything")
    ap.add_argument("--from-cache", action="store_true", help="write the records from the last complete read, without "
                    "the token (the sync can then take its time)")
    ap.add_argument("--out", help="also write the summary to this file (walter-secret exec discards the output)")
    a = ap.parse_args()
    try:
        res = run(a.dry_run, a.exclude_db, a.budget, a.from_cache)
    except Exception as e:   # noqa: BLE001 — the summary file says why, the output is discarded under walter-secret
        res = {"error": type(e).__name__, "detail": str(e)[:300]}
    text = json.dumps(res, ensure_ascii=False, indent=1, default=str)
    if a.out:
        Path(a.out).write_text(text)
    print(text)
    if "error" in res:
        sys.exit(1)


if __name__ == "__main__":
    main()
