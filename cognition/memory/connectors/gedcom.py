#!/usr/bin/env python3
"""Family tree (GEDCOM) → Walter Memory, with no model and no system of its own (2026-12-03).

A GEDCOM export (MyHeritage, Geneanet, Ancestry…) is read deterministically, then goes through the existing doors:
1. a family record, one `## ` section per person (birth, death, marriages, parents, spouses, children, kinship to the
   owner), written in the instance's state and declared in documents.toml → `walter_memory.documents` turns each section
   into a `document.section` event (the evidence) and a `doc_section` knowledge row: searchable, cited, versioned;
2. the people and their kinship in the registry, through the gate (`entities.relate`, predicate `family_of`, builder
   `genealogy`): subject family_of object, attributes.kin = what the object is to the subject (« mère »,
   « grand-père maternel »), generation and branch. Every change carries the run's tag → `knowledge.revert(tag)`.

What it never does: merge identities. A tree person is tied to an existing entity only when exactly one person entity
bears that full name (accents and case ignored), or when it is the owner (his full name among his aliases); several
candidates → a new entity that lists them as possible matches, for a later decision. Kinship is not closeness: the
relation says « parenté (arbre) » and nothing about how close they are — that stays with the exchanges (Kardex).
A truncated export (MyHeritage sometimes stops mid-file) is read as far as it goes; families missing from it are rebuilt
from the people's FAMS/FAMC pointers. Re-running on a fuller export of the same tree only adds and refines.

Usage: gedcom.py FILE.ged [--tree NAME] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import deque
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CONNECTOR = "gedcom"
BUILDER = "genealogy"
LINE = re.compile(r"^\s*(\d+)\s+(@[^@]+@\s+)?(\S+)(?:\s(.*))?$")
MONTHS = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre"]
QUAL = {"ABT": "vers", "EST": "vers", "CAL": "vers", "BEF": "avant", "AFT": "après", "FROM": "de", "TO": "à",
        "BET": "entre", "AND": "et", "INT": ""}


# ───────────────────────────── reading the file ─────────────────────────────
def parse(text: str) -> dict:
    """GEDCOM text → {people: {xref: {...}}, families: {xref: {husb, wife, children, marriage}}, meta}. Pure."""
    people, fams, meta = {}, {}, {}
    rec = sub = None
    for raw in text.splitlines():
        m = LINE.match(raw.rstrip("\r"))
        if not m:
            continue
        level, xref, tag, val = int(m.group(1)), (m.group(2) or "").strip(), m.group(3), (m.group(4) or "").strip()
        if level == 0:
            sub = None
            if tag == "INDI" and xref:
                rec = people.setdefault(xref, {"id": xref, "names": [], "famc": [], "fams": [], "events": []})
            elif tag == "FAM" and xref:
                rec = fams.setdefault(xref, {"id": xref, "husb": None, "wife": None, "children": [], "events": []})
            elif tag == "HEAD":
                rec = meta
            else:
                rec = None
            continue
        if rec is None:
            continue
        if rec is meta:
            if level == 1 and tag in ("SOUR", "DATE"):
                meta.setdefault(tag.lower(), val)
            continue
        if level == 1:
            sub = None
            if "names" in rec:                                    # a person
                if tag == "NAME":
                    rec["names"].append({"full": val.replace("/", " ").split(), "surname": _between(val, "/")})
                    sub = rec["names"][-1]
                elif tag == "SEX":
                    rec["sex"] = val[:1].upper() or None
                elif tag == "FAMC" and val:
                    rec["famc"].append(val)
                elif tag == "FAMS" and val:
                    rec["fams"].append(val)
                elif tag in ("BIRT", "DEAT", "BURI", "RESI", "EVEN", "OCCU", "EDUC", "TITL", "BAPM", "CHR", "GRAD"):
                    sub = {"tag": tag, "value": val}
                    rec["events"].append(sub)
            else:                                                 # a family
                if tag in ("HUSB", "WIFE"):
                    rec[tag.lower()] = val or None
                elif tag == "CHIL" and val:
                    rec["children"].append(val)
                elif tag in ("MARR", "DIV", "ENGA"):
                    sub = {"tag": tag, "value": val}
                    rec["events"].append(sub)
        elif level == 2 and sub is not None:
            if "full" in sub:                                     # a name's parts
                if tag in ("GIVN", "SURN", "_MARNM"):
                    sub[tag.lower().lstrip("_")] = val
            elif tag in ("DATE", "PLAC", "TYPE", "NOTE"):
                sub[tag.lower()] = val
    _rebuild_families(people, fams)
    return {"people": {k: _person(v) for k, v in people.items() if v["names"]}, "families": fams, "meta": meta}


def _between(s: str, ch: str) -> str | None:
    p = s.split(ch)
    return p[1].strip() or None if len(p) >= 3 else None


def _person(p: dict) -> dict:
    n = p["names"][0]
    given = n.get("givn") or " ".join(w for w in n["full"] if w != (n.get("surname") or n.get("surn") or ""))
    surname = n.get("surn") or n.get("surname") or ""
    out = {**p, "given": given.strip(), "surname": surname.strip(), "married_name": n.get("marnm"),
           "name": " ".join(x for x in (given.strip(), surname.strip()) if x)}
    for e in p["events"]:
        if e["tag"] in ("BIRT", "DEAT") and e["tag"].lower() not in out:
            out[e["tag"].lower()] = {"date": e.get("date"), "place": e.get("place") or e.get("plac")}
    out.pop("names")
    return out


def _rebuild_families(people: dict, fams: dict) -> None:
    """Families the file lost (truncated export): spouses from FAMS, children from FAMC. Recorded ones are kept."""
    for x, p in people.items():
        for f in p["fams"]:
            fam = fams.setdefault(f, {"id": f, "husb": None, "wife": None, "children": [], "events": [], "rebuilt": True})
            role = "wife" if p.get("sex") == "F" else "husb"
            if fam[role] is None:
                fam[role] = x
            elif fam[role] != x and fam["wife" if role == "husb" else "husb"] is None:
                fam["wife" if role == "husb" else "husb"] = x
        for f in p["famc"]:
            fam = fams.setdefault(f, {"id": f, "husb": None, "wife": None, "children": [], "events": [], "rebuilt": True})
            if x not in fam["children"]:
                fam["children"].append(x)


def gdate(s: str | None) -> str | None:
    """« 12 MAR 1967 » → « 12 mars 1967 », « ABT 1950 » → « vers 1950 »."""
    if not s:
        return None
    out = []
    for w in s.split():
        u = w.upper()
        out.append(MOIS[MONTHS[u]] if u in MONTHS else QUAL.get(u, w))
    return " ".join(x for x in out if x) or None


def year_of(s: str | None) -> int | None:
    m = re.search(r"\b(\d{4})\b", s or "")
    return int(m.group(1)) if m else None


def when(s: str | None) -> datetime | None:
    """The first day the GEDCOM date allows (a year → 1 January), for valid_from."""
    if not s:
        return None
    m = re.search(r"(?:(\d{1,2})\s+)?(?:([A-Z]{3})\s+)?(\d{4})", s.upper())
    if not m:
        return None
    d, mo, y = int(m.group(1) or 1), MONTHS.get(m.group(2) or "", 1), int(m.group(3))
    try:
        return datetime(y, mo, d, tzinfo=timezone.utc)
    except ValueError:
        return datetime(y, 1, 1, tzinfo=timezone.utc)


# ───────────────────────────── kinship ─────────────────────────────
def graph(tree: dict) -> dict[str, list[tuple[str, str]]]:
    """xref → [(step, xref)]: U = to a parent, D = to a child, S = to a spouse."""
    g: dict[str, list[tuple[str, str]]] = {x: [] for x in tree["people"]}
    for f in tree["families"].values():
        par = [p for p in (f["husb"], f["wife"]) if p in g]
        if len(par) == 2:
            g[par[0]].append(("S", par[1]))
            g[par[1]].append(("S", par[0]))
        for c in f["children"]:
            if c not in g:
                continue
            for p in par:
                g[c].append(("U", p))
                g[p].append(("D", c))
    return g


def kinship(tree: dict, ego: str) -> dict[str, dict]:
    """xref → {kin, generation, branch, path} for everyone reachable from ego by the shortest path (blood first)."""
    g, people = graph(tree), tree["people"]
    best: dict[str, tuple[str, str | None]] = {ego: ("", None)}     # xref → (path, the first person stepped to)
    q = deque([ego])
    while q:                                                     # breadth first: the shortest path wins
        x = q.popleft()
        for step, y in g.get(x, []):
            if y not in best and len(best[x][0]) < 8:
                best[y] = (best[x][0] + step, best[x][1] or y)
                q.append(y)
    out = {}
    for x, (path, first) in best.items():
        if x == ego:
            continue
        branch = {"M": "paternelle", "F": "maternelle"}.get(people[first].get("sex")) \
            if path.startswith("U") and len(path) > 1 else None
        out[x] = {"kin": label(path, people[x].get("sex"), branch), "path": path,
                  "generation": path.count("U") - path.count("D"), "branch": branch}
    return out


def label(path: str, sex: str | None, branch: str | None) -> str:
    f = sex == "F"
    g = lambda m, w: w if f else m                               # noqa: E731
    side = f" {branch if f else branch.removesuffix('le')}" if branch else ""      # paternel / paternelle
    ups = len(path) - len(path.lstrip("U"))
    if path == "S":
        return g("mari", "épouse") if sex else "conjoint"
    if set(path) == {"U"}:
        if ups == 1:
            return g("père", "mère")
        return "arrière-" * (ups - 2) + g("grand-père", "grand-mère") + side
    if set(path) == {"D"}:
        if len(path) == 1:
            return g("fils", "fille")
        return "arrière-" * (len(path) - 2) + g("petit-fils", "petite-fille")
    if path == "UD":
        return g("frère", "sœur")
    if path == "UUD":
        return g("oncle", "tante") + side
    if path == "UDD":
        return g("neveu", "nièce")
    if path == "UUDD":
        return g("cousin germain", "cousine germaine") + side
    if path in ("SU",):
        return g("beau-père", "belle-mère")
    if path in ("US",):
        return g("beau-père", "belle-mère") + " (conjoint d'un parent)"
    if path in ("UDS", "SUD"):
        return g("beau-frère", "belle-sœur")
    if path == "DS":
        return g("gendre", "belle-fille")
    downs = len(path) - ups
    if path == "U" * ups + "D" * downs and ups >= 2 and downs >= 1:     # through a common ancestor, no in-law
        if downs == 1:                                                  # a sibling of one of the owner's ancestors
            return "arrière-" * (ups - 3) + g("grand-oncle", "grand-tante") + side
        level = min(ups, downs)
        cousin = (g("cousin", "cousine") + {2: g(" germain", " germaine"), 3: g(" issu de germain", " issue de germain")}
                  .get(level, g(" éloigné", " éloignée")))
        if ups == downs:
            return cousin + side
        if ups > downs:                                                 # a cousin of one of the owner's ancestors
            k = ups - downs
            return cousin + " d'un " + ("parent" if k == 1 else "arrière-" * (k - 2) + "grand-parent") + side
        k = downs - ups                                                 # a descendant of one of the owner's cousins
        return ("enfant" if k == 1 else "arrière-" * (k - 2) + "petit-enfant") + " d'un " + \
            {2: "cousin germain", 3: "cousin issu de germain"}.get(level, "cousin éloigné") + \
            (f" {branch.removesuffix('le')}" if branch else "")
    if "S" in path:                                                     # through a marriage somewhere on the way
        return f"{g('apparenté', 'apparentée')} par alliance ({path.count('U')} génération(s) en amont, " \
               f"{path.count('D')} en aval)" + side
    return f"parent{'e' if f else ''} ({path.count('U')} génération(s) en amont, {path.count('D')} en aval)" + side


# ───────────────────────────── the family record (documents) ─────────────────────────────
def record(tree: dict, kin: dict, ego: str | None, name: str) -> str:
    """The family record in Markdown: one `## ` section per person, plain facts and where they come from."""
    P, F = tree["people"], tree["families"]
    who = lambda x: f"{P[x]['name']} ({x.strip('@')})" if x in P else f"personne absente de l'export ({x.strip('@')})"   # noqa: E731
    lines = [f"# Arbre généalogique « {name} »", "",
             f"Export GEDCOM {tree['meta'].get('sour') or ''} du {tree['meta'].get('date') or '?'} : {len(P)} personnes. "
             "Liens de parenté déclarés dans l'arbre ; ils ne disent rien de la proximité ni de la fréquence des échanges.", ""]
    for x in sorted(P, key=lambda x: (year_of((P[x].get("birt") or {}).get("date")) or 9999, x)):
        p = P[x]
        lines.append(f"## {who(x)}")
        if x == ego:
            lines.append("- C'est Monsieur.")
        elif x in kin:
            k = kin[x]
            lines.append(f"- Lien avec Monsieur : {k['kin']}" + (f" (branche {k['branch']})" if k.get("branch") else ""))
        else:
            lines.append("- Lien avec Monsieur : non relié dans cet export")
        if p.get("sex"):
            lines.append(f"- Sexe : {'femme' if p['sex'] == 'F' else 'homme' if p['sex'] == 'M' else p['sex']}")
        if p.get("married_name"):
            lines.append(f"- Nom d'usage : {p['married_name']}")
        for tag, lab in (("birt", "Naissance"), ("deat", "Décès")):
            e = p.get(tag)
            if e and (e.get("date") or e.get("place")):
                lines.append(f"- {lab} : " + ", ".join(v for v in (gdate(e.get("date")), e.get("place")) if v))
        for e in p["events"]:
            if e["tag"] in ("RESI", "EVEN", "OCCU", "EDUC", "GRAD") and (e.get("date") or e.get("place") or e.get("value")):
                what = {"RESI": "Résidence", "EVEN": e.get("type") or "Événement", "OCCU": "Profession",
                        "EDUC": "Études", "GRAD": "Diplôme"}[e["tag"]]
                lines.append(f"- {what} : " + ", ".join(v for v in (e.get("value"), gdate(e.get("date")), e.get("place")) if v))
        for f in p["famc"]:
            fam = F.get(f) or {}
            par = [who(y) for y in (fam.get("husb"), fam.get("wife")) if y]
            if par:
                lines.append(f"- Enfant de : {', '.join(par)}")
        for f in p["fams"]:
            fam = F.get(f) or {}
            other = fam.get("wife") if fam.get("husb") == x else fam.get("husb")
            marr = next((e for e in fam.get("events", []) if e["tag"] == "MARR"), None)
            if other:
                lines.append(f"- Conjoint : {who(other)}" + (f", mariage {gdate(marr.get('date'))}" if marr and marr.get("date") else ""))
            kids = [who(c) for c in fam.get("children", [])]
            if kids:
                lines.append(f"- Enfants : {', '.join(kids)}")
        lines.append("")
    return "\n".join(lines)


# ───────────────────────────── the registry (people and kinship, through the gate) ─────────────────────────────
def match(conn, p: dict, owner: dict, tree_name: str | None = None) -> tuple[str | None, list[str]]:
    """(entity id, possible matches): the entity this tree person already is (same tree, same xref: a re-run); the owner
    by his full name among his aliases; another person when exactly one person entity bears the full name (or married
    name). Never a first name alone, never a merge."""
    from walter_memory import resolve
    if tree_name:
        r = conn.execute("""select entity_id::text id from core.entities where status <> 'merged'
                            and attributes->'genealogy'->>'tree' = %s and attributes->'genealogy'->>'xref' = %s
                            order by created_at limit 1""", (tree_name, p["id"])).fetchone()
        if r:
            return r["id"], [m for m in match(conn, p, owner)[1] if m != r["id"]]
    names = {resolve.fold(p["name"])}
    if p.get("married_name") and p.get("given"):
        names.add(resolve.fold(f"{p['given']} {p['married_name']}"))
    names.discard("")
    if names & {resolve.fold(a) for a in owner["aliases"] + [owner["canonical_name"]]}:
        return owner["id"], []
    hits: dict[str, dict] = {}
    for n in names:
        if len(n.split()) < 2:
            continue
        for r in resolve.find(n, ("person",), first=False):
            hits[r["id"]] = r
    hits.pop(owner["id"], None)
    if len(hits) == 1:
        return next(iter(hits)), []
    return None, sorted(hits)


def same_birthday(tree_born, card) -> bool:
    """A tree date (« 28 septembre 1967 ») and a contact card's birthday ({day, month, year?}) name the same day: day
    and month equal, and the year too when both give one."""
    from walter_memory import entities
    a, b = entities.day_month(tree_born), entities.day_month(card)
    return bool(a and b and a[:2] == b[:2] and (a[2] is None or b[2] is None or int(a[2]) == int(b[2])))


def reconcile_by_birthday(conn, tree_name: str, tag: str, *, dry_run: bool = False) -> dict:
    """A living person of the tree and a person already known from his address books and conversations are one person
    when BOTH their full name and their birth date agree, and exactly one known person does (2026-12-04). Then the tree
    person is merged into the known one (`entities.merge`, undone by `entities.unmerge(group)`) and its genealogy goes
    with it. A name without the same date, two candidates with that date, or a deceased person: nothing is merged —
    the candidates stay in `genealogy.possible_matches` for Monsieur's answer."""
    from walter_memory import entities, resolve
    rows = conn.execute("""select entity_id::text id, canonical_name n, aliases a, attributes at from core.entities
                           where status <> 'merged' and attributes->'genealogy'->>'tree' = %s""", (tree_name,)).fetchall()
    out = {"checked": 0, "merged": [], "held": 0}
    for t in rows:
        gen = (t["at"] or {}).get("genealogy") or {}
        if gen.get("died") or not entities.day_month(gen.get("born")) or (t["at"] or {}).get("is_self"):
            continue
        names = {resolve.fold(x) for x in [t["n"], *(t["a"] or [])] if x and len(resolve.fold(x).split()) >= 2}
        cands = {}
        for n in names:
            for r in resolve.find(n, ("person",), first=False):
                if r["id"] != t["id"]:
                    cands[r["id"]] = r
        if not cands:
            continue
        out["checked"] += 1
        same = []
        for cid in cands:
            c = conn.execute("""select attributes->'contact'->'birthday' b, attributes->'genealogy' g, status
                                from core.entities where entity_id = %s""", (cid,)).fetchone()
            if c and c["status"] != "merged" and not (c["g"] or {}).get("xref") and same_birthday(gen.get("born"), c["b"]):
                same.append(cid)
        if len(same) != 1:
            out["held"] += 1
            continue
        keep = same[0]
        out["merged"].append({"kin": gen.get("kin_to_owner"), "keep": keep, "drop": t["id"]})
        if dry_run:
            continue
        res = entities.merge(conn, keep, t["id"], by=f"deterministic:{BUILDER}", tag=tag,
                             reason="même nom complet et même date de naissance (arbre ↔ carnet d'adresses), un seul candidat")
        if res.get("group"):
            k = conn.execute("select attributes from core.entities where entity_id = %s", (keep,)).fetchone()
            g = entities.gate(conn, tag, res["group"])
            g.alter("entities", keep, {"attributes": {**(k["attributes"] or {}), "genealogy": {
                        **gen, "possible_matches": [x for x in gen.get("possible_matches") or [] if x != keep],
                        "merged_by": "même nom et même date de naissance"}}},
                    op="qualify", key=f"{res['group']}:genealogy", decided_by=f"deterministic:{BUILDER}",
                    reason="la généalogie suit la personne")
            out["merged"][-1]["group"] = res["group"]
    return out


def run(path: str, tree_name: str | None = None, *, dry_run: bool = False) -> dict:
    from walter_memory import documents, entities, ingestion, knowledge
    from walter_memory.db import connection
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    tree = parse(text)
    name = tree_name or Path(path).stem
    tag = f"genealogie-{name}-{date.today():%Y-%m-%d}"
    P = tree["people"]
    with connection() as conn:
        o = conn.execute("""select entity_id::text id, canonical_name, aliases from core.entities where entity_type = 'person'
                            and status <> 'merged' and (attributes->>'is_self')::boolean""").fetchone()
        owner = {"id": o["id"], "canonical_name": o["canonical_name"], "aliases": list(o["aliases"] or [])}
        matched = {x: match(conn, p, owner, name) for x, p in P.items()}
    ego = next((x for x, (eid, _) in matched.items() if eid == owner["id"]), None)
    kin = kinship(tree, ego) if ego else {}
    summary = {"tree": name, "people": len(P), "families": len(tree["families"]),
               "rebuilt_families": sum(bool(f.get("rebuilt")) for f in tree["families"].values()),
               "truncated": not text.rstrip().endswith("0 TRLR"), "owner_found": bool(ego),
               "linked_to_existing": sum(1 for x, (e, _) in matched.items() if e and e != owner["id"]),
               "ambiguous": sum(1 for _, (e, c) in matched.items() if not e and c),
               "related_to_owner": len(kin), "tag": tag}
    if dry_run:
        return {**summary, "dry_run": True}
    # 1. the family record, through the documents door (evidence + knowledge, no model)
    state = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, check=True).stdout.strip()
    out_dir = Path(state) / "state" / "memory" / "genealogie"
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    md = out_dir / f"{name}.md"
    md.write_text(record(tree, kin, ego, name), encoding="utf-8")
    os.chmod(md, 0o600)
    declared = [s for s in documents.config() if any(Path(m).resolve() == md.resolve()
                                                     for m in __import__("glob").glob(s["path"]))]
    if not declared:
        raise SystemExit(f"{md} is not declared in documents.toml (a [[source]] with privacy = \"local_only\", split = \"h2\")")
    documents.sync()
    ingestion.register_connector(CONNECTOR, "documents", "import",
                                 "Family tree (GEDCOM, one-shot, deterministic): family record + people and kinship in the registry")
    # 2. people and kinship in the registry, citing their sections
    created = linked = relations = 0
    with connection() as conn:
        ev = {}
        for r in conn.execute("""select attributes->>'doc_key' k, source_event_ids[1]::text e from core.derived_items
                                 where kind = 'doc_section' and status = 'derived' and attributes->>'path' = %s""",
                              (str(md),)).fetchall():
            m = re.search(r"\((@?[^()]+@?)\)\s*$", r["k"] or "")
            if m:
                ev["@" + m.group(1).strip("@") + "@"] = r["e"]
        g = entities.gate(conn, tag)
        ids: dict[str, str] = {}
        for x, p in P.items():
            eid, maybe = matched[x]
            k = kin.get(x, {})
            gen = {"tree": name, "xref": x, "sex": p.get("sex"),
                   "born": gdate((p.get("birt") or {}).get("date")), "birth_place": (p.get("birt") or {}).get("place"),
                   "died": gdate((p.get("deat") or {}).get("date")), "death_place": (p.get("deat") or {}).get("place"),
                   "kin_to_owner": "lui-même" if x == ego else k.get("kin"), "generation": k.get("generation"),
                   "branch": k.get("branch"), **({"possible_matches": maybe} if maybe else {})}
            gen = {a: b for a, b in gen.items() if b not in (None, "", [])}
            if eid:
                row = conn.execute("select attributes from core.entities where entity_id = %s", (eid,)).fetchone()
                attrs = dict(row["attributes"] or {})
                if attrs.get("genealogy") != gen:
                    g.alter("entities", eid, {"attributes": {**attrs, "genealogy": gen}}, op="qualify",
                            key=f"{tag}:entity:{eid}:{entities._digest(gen)}", decided_by=f"deterministic:{BUILDER}",
                            reason="arbre généalogique : correspondance du nom complet")
                linked += eid != owner["id"]
            else:
                aliases = sorted({entities.norm(p["name"])} | ({entities.norm(f"{p['given']} {p['married_name']}")}
                                                                if p.get("married_name") else set()))
                eid = g.add("entities", {"entity_type": "person", "canonical_name": p["name"], "aliases": aliases,
                                         "attributes": {"genealogy": gen}, "privacy_class": "local_only", "status": "inactive"},
                            key=f"{tag}:entity", verdict="new", decided_by=f"deterministic:{BUILDER}",
                            reason="personne de l'arbre généalogique" + (" (homonymes : aucune fusion)" if maybe else ""))
                created += 1
            ids[x] = eid
        at0 = datetime.now(timezone.utc)

        def tie(a: str, b: str, kin_word: str, at, extra: dict | None = None) -> int:
            evs = [e for e in (ev.get(a), ev.get(b)) if e]
            old = conn.execute("""select relationship_id::text id from core.relationships where subject_id = %s
                                  and object_id = %s and predicate = 'family_of' and derived_by = %s and status = 'retracted'""",
                               (ids[a], ids[b], BUILDER)).fetchone()
            if old:                                              # undone by an earlier revert, stated again by the tree
                g.alter("relationships", old["id"], {"status": "derived"}, op="relate", decided_by=f"deterministic:{BUILDER}",
                        key=f"{tag}:revive:{old['id']}:{at0.isoformat()}", reason="relation de l'arbre établie à nouveau")
            return entities.relate(conn, ids[a], "family_of", ids[b], evs, "local_only", at or at0, derived_by=BUILDER,
                                   attributes={"kin": kin_word, "nature": "parenté (arbre généalogique)", "tree": name,
                                               **(extra or {})}, gate_=g)
        for f in tree["families"].values():
            par = [y for y in (f["husb"], f["wife"]) if y in ids]
            for c in f["children"]:
                if c in ids:
                    for y in par:
                        relations += tie(c, y, label("U", P[y].get("sex"), None), when((P[c].get("birt") or {}).get("date")))
            if len(par) == 2:
                marr = next((e for e in f["events"] if e["tag"] == "MARR"), None)
                relations += tie(par[0], par[1], label("S", P[par[1]].get("sex"), None),
                                 when(marr.get("date")) if marr else None)
        if ego:
            for x, k in kin.items():
                relations += tie(ego, x, k["kin"], when((P[x].get("birt") or {}).get("date")),
                                 {"generation": k["generation"], **({"branch": k["branch"]} if k.get("branch") else {})})
        births = reconcile_by_birthday(conn, name, tag)
        ingestion.set_checkpoint(CONNECTOR, str(Path(path).resolve()), {"summary": summary}, conn=conn)
    ingestion.mark_success(CONNECTOR)
    summary["merged_by_birthday"] = len(births["merged"])
    entities.relevance(list(ids.values()), tag=tag)
    return {**summary, "record": str(md), "sections": len(ev), "entities_created": created, "entities_linked": linked,
            "relations_created": relations, "undo": f"knowledge.revert({tag!r}, confirm=True)"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file")
    ap.add_argument("--tree")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    print(json.dumps(run(a.file, a.tree, dry_run=a.dry_run), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
