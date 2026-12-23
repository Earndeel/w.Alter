"""Projects of the command center (2026-12-14): Walter itself + every folder `<client>/<projet>` under the instance's
project roots (`project_roots`, e.g. /projects). Read from disk without a model; a folder that disappears is marked,
never dropped (its missions keep their project). The owner may also name a project of his own (origin 'owner')."""
from __future__ import annotations

import re
import subprocess
import unicodedata
from pathlib import Path

from . import db

WALTER = "walter"
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv"}


def pretty(folder: str) -> str:
    """« sir-edmund » → « Sir Edmund », « irene-laoshi » → « Irene Laoshi », « RevP » kept."""
    if re.search(r"[A-Z]", folder):
        return folder.replace("-", " ").replace("_", " ")
    words = re.split(r"[-_ ]+", folder)
    return " ".join(w[:1].upper() + w[1:] for w in words if w)


def slugify(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60] or "projet"


def _cut(text: str, n: int = 200) -> str:
    text = " ".join(text.split())
    if len(text) <= n:
        return text
    head = text[:n]
    end = max(head.rfind(". "), head.rfind(" : "), head.rfind(" ; "))
    return head[:end + 1].rstrip(" :;") if end > n // 2 else head[:head.rfind(" ")].rstrip(",;:( ") + "…"


def _description(folder: Path) -> str | None:
    """The README's title subtitle (« # Nom — ce que c'est »), else its first prose sentence (not a heading, table,
    badge, label or continued line), ≤ 200 characters."""
    for name in ("README.md", "readme.md", "README.MD", "README"):
        f = folder / name
        if f.is_file():
            try:
                lines = f.read_text(errors="replace").splitlines()[:60]
            except OSError:
                return None
            for i, line in enumerate(lines):
                s = line.strip()
                if s.startswith("# ") and re.search(r"\s[—–-]\s", s):
                    sub = re.split(r"\s[—–-]\s", s, maxsplit=1)[1].strip()
                    return _cut(sub[:1].upper() + sub[1:])
                if not s or s[0] in "#|<![>-`*=" or s.startswith("---") or not s[0].isupper():
                    continue
                for more in lines[i + 1:]:                     # the paragraph goes on over several lines
                    m = more.strip()
                    if not m or m[0] in "#|<![>-`*=":
                        break
                    s += " " + m
                s = re.sub(r"\*\*|`|\[([^\]]+)\]\([^)]+\)", lambda m: m.group(1) or "", s)
                return _cut(s)
    return None


def scan(roots: list[str]) -> list[dict]:
    """Every `<root>/<client>/<projet>` folder (and `<root>/<projet>` holding a README or a .git directly)."""
    out: list[dict] = []
    for root in roots:
        r = Path(root)
        if not r.is_dir():
            continue
        if (r / ".git").exists() or (r / "README.md").is_file():          # a root that is itself one project
            out.append({"slug": slugify(r.name), "name": pretty(r.name), "client": None, "path": str(r),
                        "description": _description(r)})
            continue
        for client in sorted(p for p in r.iterdir() if p.is_dir() and not p.name.startswith(".")):
            if (client / ".git").exists() or (client / "README.md").is_file():
                out.append({"slug": slugify(client.name), "name": pretty(client.name), "client": None,
                            "path": str(client), "description": _description(client)})
                continue
            for proj in sorted(p for p in client.iterdir() if p.is_dir() and p.name not in SKIP
                               and not p.name.startswith(".")):
                out.append({"slug": f"{slugify(client.name)}/{slugify(proj.name)}", "name": pretty(proj.name),
                            "client": pretty(client.name), "path": str(proj), "description": _description(proj)})
    return out


def sync(conn, roots: list[str]) -> dict:
    found = scan(roots)
    seen = {p["slug"] for p in found}
    added = 0
    for p in found:
        row = conn.execute("""insert into devboard.projects (slug, name, client, path, description, origin)
                              values (%(slug)s, %(name)s, %(client)s, %(path)s, %(description)s, 'folder')
                              on conflict (slug) do update set path = excluded.path, removed_at = null,
                                description = coalesce(excluded.description, devboard.projects.description)
                              returning (xmax = 0) as inserted""", p).fetchone()
        added += bool(row and row["inserted"])
    gone = conn.execute("""update devboard.projects set removed_at = now()
                           where origin = 'folder' and removed_at is null and not (slug = any(%s))
                           returning slug""", (list(seen),)).fetchall()
    if added or gone:
        db.notify(conn, "projects")
    return {"projects": len(found), "added": added, "removed": [r["slug"] for r in gone]}


def known(conn) -> dict[str, str]:
    """slug → « Client · Nom » of the live projects (what a reading may name)."""
    rows = conn.execute("""select slug, name, client from devboard.projects where removed_at is null
                           order by slug""").fetchall()
    return {r["slug"]: (f"{r['client']} · {r['name']}" if r["client"] and r["client"] != r["name"] else r["name"])
            for r in rows}


def create(conn, name: str, client: str | None = None) -> dict:
    """A project named by the owner (no folder yet)."""
    name = " ".join((name or "").split())[:80]
    if not name:
        raise ValueError("nom de projet vide")
    client = " ".join((client or "").split())[:80] or None
    slug = (slugify(client) + "/" if client else "") + slugify(name)
    row = conn.execute("""insert into devboard.projects (slug, name, client, origin) values (%s, %s, %s, 'owner')
                          on conflict (slug) do update set removed_at = null returning *""",
                       (slug, name, client)).fetchone()
    db.notify(conn, "projects")
    return dict(row)


def git_remote(path: str | None) -> str | None:
    """The GitHub page of a project folder, when its origin is on GitHub (https only, no credentials)."""
    if not path or not Path(path, ".git").exists():
        return None
    try:
        url = subprocess.run(["git", "-C", path, "remote", "get-url", "origin"], capture_output=True, text=True,
                             timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(r"(?:git@github\.com:|https://(?:[^@/]+@)?github\.com/)([\w.-]+/[\w.-]+?)(?:\.git)?$", url)
    return f"https://github.com/{m.group(1)}" if m else None
