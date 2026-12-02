"""Entities beyond people and V1 relations (Memory V1 P1.3): projects, places, organisations — resolved without a model.

Anchors live in core.entities (people already there, from identities); this module adds the other kinds and links
V1 knowledge to them:
  seeds      the projects the instance actually has: Walter's modules (`walter modules`) and /projects/<client>/<name>
             (+ the umbrella W.Alter), each with its aliases; a place is created by flows (GPS, local_only)
  resolve    a mention ("project:Walter Memory V1", "person:Hani") → an entity, in this order: exact alias (accents,
             case, punctuation ignored) → alias contained as whole words → a person with that exact unique name. A
             phase label ("P1.1") belongs to the project it is spoken of with. Anything else stays an unconfirmed
             candidate (attributes.confirmed = false), never merged into an existing entity.
  link       core.derived_items.subject_entity_ids + V1 relations in core.relationships (owner works_on project,
             dated by the knowledge's evidence, privacy = the knowledge's class), idempotent.
"""
from __future__ import annotations

import json
import logging
import functools
import re
import subprocess
import unicodedata
from functools import lru_cache
from pathlib import Path

from .db import connection

log = logging.getLogger("walter.entities")
BUILDER = "entities@1"
PHASE = re.compile(r"^(p|lot|phase|step|étape|etape)\s*\d+(\.\d+)*$", re.I)
SYNONYMS = {   # what the owner and the agents call a module, beyond its id (2026-11-03, from V1 knowledge)
    "memory": ["walter memory", "memory", "organic memory", "memory v1", "walter memory v1", "mémoire organique",
               "memoire organique", "kardex", "walter-memory"],
    "context": ["walter context", "walter-context", "context"],
    "router": ["walter router", "walter-router", "walter-llm", "router"],
    "skills": ["walter skills", "walter-skills"],
    "soul": ["walter soul", "walter-soul"],
    "browse": ["walter browse", "walter-browse"],
    "secrets": ["walter secrets", "walter-secrets"],
    "ops": ["walter ops", "walter-ops", "walter backup"],
}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9.]+", " ", s).strip()


def owner_id(conn) -> str | None:
    r = conn.execute("""select l.entity_id::text from core.identity_links l join core.source_identities s
                        on s.identity_id = l.identity_id where s.is_self limit 1""").fetchone()
    return r["entity_id"] if r else None


def _modules() -> list[dict]:
    try:
        out = json.loads(subprocess.run(["walter", "modules"], capture_output=True, text=True, timeout=30).stdout)
        return [{"id": m["id"], "root": m.get("root")} for m in out.get("modules", [])]
    except Exception as e:  # the registry is the source; without it only /projects seeds
        log.warning("walter modules unavailable: %s", e)
        return []


def seeds() -> list[dict]:
    out = [{"name": "W.Alter", "aliases": ["walter", "w.alter", "w alter"], "attributes": {"kind": "umbrella"}}]
    for m in _modules():
        mid = m["id"]
        out.append({"name": f"Walter {mid.capitalize()}", "aliases": [mid, f"walter {mid}", f"walter-{mid}",
                                                                   *SYNONYMS.get(mid, [])],
                    "attributes": {"kind": "walter_module", "module": mid, "root": m.get("root")}})
    for d in sorted(Path("/projects").glob("*/*")):
        if d.is_dir() and not d.name.endswith(".bundle"):
            out.append({"name": d.name, "aliases": [d.name, d.name.replace("-", " ")],
                        "attributes": {"kind": "project", "client": d.parent.name, "path": str(d)}})
    return out


def ensure(conn, entity_type: str, name: str, *, aliases=(), attributes: dict | None = None,
           privacy_class: str | None = None) -> str:
    """The entity of that type whose name or alias matches (normalized), else a new one. Aliases are added, never
    removed; attributes merged."""
    keys = {norm(name), *(norm(a) for a in aliases)} - {""}
    row = conn.execute("""select entity_id::text, aliases from core.entities where entity_type = %s and status = 'active'
                          and (lower(canonical_name) = any(%s) or exists (select 1 from unnest(aliases) a
                                                                           where lower(a) = any(%s)))
                          order by created_at limit 1""", (entity_type, list(keys), list(keys))).fetchone()
    if row:
        new = sorted(keys - {a.lower() for a in row["aliases"] or []})
        conn.execute("""update core.entities set aliases = array(select distinct unnest(aliases || %s::text[])),
                          attributes = attributes || %s, updated_at = now() where entity_id = %s""",
                     (new, json.dumps(attributes or {}), row["entity_id"]))
        return row["entity_id"]
    return conn.execute("""insert into core.entities (entity_type, canonical_name, aliases, attributes, privacy_class)
                           values (%s, %s, %s, %s, %s) returning entity_id::text""",
                        (entity_type, name, sorted(keys), json.dumps(attributes or {}), privacy_class)).fetchone()["entity_id"]


def seed() -> dict:
    with connection() as conn:
        ids = [ensure(conn, "project", s["name"], aliases=s["aliases"], attributes={**s["attributes"], "confirmed": True})
               for s in seeds()]
    _aliases.cache_clear()
    return {"projects": len(ids)}


@lru_cache(maxsize=1)
def _aliases() -> list[tuple[str, str, str]]:
    """(normalized alias, entity_id, type) of projects/organisations, longest first (for containment)."""
    with connection() as conn:
        rows = conn.execute("""select entity_id::text, entity_type, canonical_name, aliases from core.entities
                               where entity_type in ('project', 'organization') and status = 'active'""").fetchall()
    out = []
    for r in rows:
        for a in {r["canonical_name"], *(r["aliases"] or [])}:
            if norm(a):
                out.append((norm(a), r["entity_id"], r["entity_type"]))
    return sorted(out, key=lambda x: -len(x[0]))


def resolve_project(name: str) -> str | None:
    n = norm(name)
    if not n or PHASE.match(n):
        return None
    al = _aliases()
    for a, eid, _ in al:
        if a == n:
            return eid
    for a, eid, _ in al:          # "walter memory v1" → walter memory; whole words only, aliases of 4+ chars
        if len(a) >= 4 and re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", n):
            return eid
    return None


# Project names that are also everyday words: alone they say nothing about the owner's memory.
COMMON_ALIASES = {"llm", "ops", "bus", "lab", "logs", "soul", "core", "arena", "memory", "backup", "browse", "skills",
                  "secrets", "context", "runtime", "computer", "guardian", "paysages"}
ANCHOR_TTL_S = 600
_ANCHOR_AT = [0.0]


# What names a thing without mentioning the project: a URL, a file path (« /walter/docs »), a file name, a code
# identifier (« walter_browse », a tool). Until 18/11 they matched (« walter » in « /walter/docs »), and the owner's
# memory was added to a plain file count or a web lookup through a tool named after the project.
_NOT_MENTIONS = re.compile(r"https?://\S+|\S*[/\\]\S*|\b[\w.-]+\.(?:md|py|json|toml|ya?ml|txt|sh|js|ts|html|css|sql|log|db|"
                           r"jsonl|csv|pdf)\b|\b\w+_\w+\b|`[^`]*`", re.I)


@functools.lru_cache(maxsize=8192)
def _alias_rx(alias: str) -> re.Pattern:
    """One compiled pattern per alias, kept: the aliases outnumber re's own cache (512), which then recompiled every
    one of them on each message (02/12/2026)."""
    return re.compile(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])")


def anchors(text: str) -> list[dict]:
    """The owner's projects and organisations a message names (whole words, distinctive aliases of 3+ chars), one
    per entity. Deterministic and local, no model: walter-context uses it so a named project always reaches the
    owner's memory, whatever a decision model guessed (« Le site EDGEWISE, c'est où ? » planned as a web question,
    07/11). Names only, never content."""
    import time
    if time.time() - _ANCHOR_AT[0] > ANCHOR_TTL_S:     # long-lived callers see new projects within minutes
        _aliases.cache_clear()
        _ANCHOR_AT[0] = time.time()
    n = f" {norm(_NOT_MENTIONS.sub(' ', text or ''))} "
    out, seen = [], set()
    for a, eid, etype in _aliases():
        if eid in seen or len(a) < 3 or a in COMMON_ALIASES:
            continue
        if _alias_rx(a).search(n):
            seen.add(eid)
            out.append({"alias": a, "entity_id": eid, "type": etype})
    return out


def resolve_person(conn, name: str) -> str | None:
    n = (name or "").strip().lower()
    if len(n) < 3:
        return None
    rows = conn.execute("""select entity_id::text from core.entities where entity_type = 'person' and status = 'active'
                           and (lower(canonical_name) = %s or %s = any(select lower(a) from unnest(aliases) a))
                           limit 2""", (n, n)).fetchall()
    return rows[0]["entity_id"] if len(rows) == 1 else None      # ambiguous: no link (a wrong merge is worse)


def mentions_of(item: dict) -> list[tuple[str, str]]:
    """(type, name) mentioned by a V1 knowledge item: its subject and the projects of its segment."""
    attrs = item.get("attributes") or {}
    out = [("entity", e) for e in attrs.get("entities") or [] if isinstance(e, str)]   # resolved by the extraction
    subj = attrs.get("subject") or ""
    if ":" in subj and not out:      # a contact's statement names its entity: never resolved again by name
        kind, _, name = subj.partition(":")
        out.append((kind.strip(), name.strip()))
    out += [("project", p) for p in attrs.get("projects") or [] if isinstance(p, str)]
    return out


def link_items(item_ids: list[str] | None = None, *, limit: int = 5000) -> dict:
    """Resolve the mentions of V1 knowledge (extract2) and record subject_entity_ids + owner works_on project."""
    stats = {"items": 0, "linked": 0, "relations": 0, "candidates": 0, "project_ids": []}
    with connection() as conn:
        me = owner_id(conn)
        rows = conn.execute("""select item_id::text, kind, attributes, privacy_class, source_event_ids, valid_from,
                                      created_at, subject_entity_ids
                               from core.derived_items where generation = 'g1' and derived_by = 'l3.extract'
                                 and kind <> 'summary' and status in ('derived', 'verified')
                                 and (%s::uuid[] is null or item_id = any(%s::uuid[]))
                               order by created_at desc limit %s""", (item_ids, item_ids, limit)).fetchall()
        for r in rows:
            stats["items"] += 1
            ents: list[str] = []
            for kind, name in mentions_of(r):
                eid = None
                if kind == "project":
                    eid = resolve_project(name)
                    if eid is None and name and not PHASE.match(norm(name)) and len(norm(name)) >= 3:
                        eid = ensure(conn, "project", name, attributes={"confirmed": False, "origin": BUILDER})
                        stats["candidates"] += 1
                        _aliases.cache_clear()
                elif kind == "person":
                    eid = resolve_person(conn, name)
                elif kind == "entity":
                    eid = name
                if eid and eid not in ents:
                    ents.append(eid)
            if not ents:
                continue
            if set(ents) - set(map(str, r["subject_entity_ids"] or [])):
                conn.execute("""update core.derived_items set subject_entity_ids = array(select distinct unnest(
                                  coalesce(subject_entity_ids, '{}') || %s::uuid[])) where item_id = %s""", (ents, r["item_id"]))
                stats["linked"] += 1
            if me:
                for eid in ents:
                    t = conn.execute("select entity_type from core.entities where entity_id = %s", (eid,)).fetchone()
                    if t and t["entity_type"] == "project":
                        if eid not in stats["project_ids"]:
                            stats["project_ids"].append(eid)
                        stats["relations"] += relate(conn, me, "works_on", eid, r["source_event_ids"],
                                                     r["privacy_class"], r["valid_from"] or r["created_at"])
    return stats


def relate(conn, subject_id: str, predicate: str, object_id: str, event_ids, privacy_class: str, at, *,
           derived_by: str = BUILDER, attributes: dict | None = None) -> int:
    """One V1 relation per (subject, predicate, object, builder): evidence accumulates, the window widens, the class
    can only tighten."""
    from . import privacy
    row = conn.execute("""select relationship_id, privacy_class, valid_from, attributes from core.relationships
                          where subject_id = %s and predicate = %s and object_id = %s and derived_by = %s
                            and generation = 'g1'""", (subject_id, predicate, object_id, derived_by)).fetchone()
    ids = [str(e) for e in event_ids or []]
    if row:
        seen = (row["attributes"] or {}).get("last_at")
        last = max(at, _ts(seen)) if seen else at
        conn.execute("""update core.relationships set source_event_ids = array(select distinct unnest(source_event_ids
                          || %s::uuid[])), valid_from = least(valid_from, %s), privacy_class = %s,
                          attributes = attributes || %s where relationship_id = %s""",
                     (ids, at, privacy.strictest(row["privacy_class"], privacy_class),
                      json.dumps({**(attributes or {}), "last_at": last.isoformat()}), row["relationship_id"]))
        return 0
    conn.execute("""insert into core.relationships (subject_id, predicate, object_id, valid_from, confidence, status,
                        derived_by, processor_version, source_event_ids, privacy_class, attributes, generation)
                    values (%s, %s, %s, %s, 1.0, 'derived', %s, '1', %s::uuid[], %s, %s, 'g1')""",
                 (subject_id, predicate, object_id, at, derived_by, ids, privacy_class,
                  json.dumps({**(attributes or {}), "last_at": at.isoformat()})))
    return 1


def _ts(s):
    from datetime import datetime
    return datetime.fromisoformat(s) if isinstance(s, str) else s


def card(entity_id: str, *, max_privacy: str = "cloud_allowed", limit: int = 12) -> dict:
    """A project's (or any entity's) current V1 knowledge and relations, for views and Context."""
    from . import privacy
    allowed = privacy.allowed_classes(max_privacy)
    with connection() as conn:
        e = conn.execute("""select entity_id::text, entity_type, canonical_name, aliases, attributes, privacy_class
                            from core.entities where entity_id = %s""", (entity_id,)).fetchone()
        items = conn.execute("""select item_id::text, kind, stage, scope, content, coalesce(valid_from, created_at) at
                                from core.derived_items where %s = any(subject_entity_ids) and generation = 'g1'
                                  and status in ('derived','verified') and (valid_to is null or valid_to > now())
                                  and privacy_class = any(%s) order by created_at desc limit %s""",
                             (entity_id, allowed, limit)).fetchall()
        rels = conn.execute("""select r.predicate, s.canonical_name subj, r.valid_from, r.attributes->>'last_at' last_at
                               from core.relationships r join core.entities s on s.entity_id = r.subject_id
                               where r.object_id = %s and r.generation = 'g1' and r.privacy_class = any(%s)""",
                            (entity_id, allowed)).fetchall()
    return {"entity": e, "knowledge": items, "relations": rels}


INVOLVES = "entities.involves@1"


def involve(project_ids: list[str] | None = None) -> dict:
    """Project → person `involves` relations, deterministic and idempotent (Kardex organique, 02/12/2026): who a project
    is for or with, so that « le client pour la joaillerie » or « le projet d'Elie » reach the person, and a person's
    view lists their projects. Only people Monsieur actually talks with (≥ 20 messages), whose name is unambiguous
    among them. Kept when the evidence says so, by one of:
      name        the person's name is in the project's name (« Boutique de joaillerie d'Elie »)
      co_linked   a knowledge item is linked to both, and the person is also named in the project's knowledge
      mention     the person is named in ≥ 2 of the project's knowledge items and in ≥ 25 % of them (a person named
                  once in a big project — W.Alter — is not involved in it)
    `attributes` = {basis: {signal: n}, n: total, items}; derived_by = INVOLVES, so the whole layer is removable at
    once and rebuilt the same way. Never touches identities."""
    stats = {"projects": 0, "pairs": 0, "relations": 0}
    with connection() as conn:
        talkers = conn.execute("""
            select e.entity_id::text id, e.canonical_name name from core.entities e
            join kardex.relationship_baselines b on b.entity_id = e.entity_id and b.window_name = 'all'
              and b.messages >= 20
            where e.entity_type = 'person' and e.status = 'active'
              and coalesce(e.attributes->>'is_self', 'false') <> 'true'""").fetchall()
        me = owner_id(conn)
        by_name: dict[str, list[str]] = {}
        for t in talkers:
            f = _fold(t["name"])
            if t["id"] != me and len(re.sub(r"[^a-z]", "", f)) >= 3:
                by_name.setdefault(f, []).append(t["id"])
        names = {f: ids[0] for f, ids in by_name.items() if len(ids) == 1}
        firsts: dict[str, set[str]] = {}       # « la boutique de Kalia » for « Kalia Martin »: a first name that only
        for f, ids in by_name.items():         # one of the people he talks with carries (02/12)
            if " " in f and len(f.split()[0]) >= 4:
                firsts.setdefault(f.split()[0], set()).update(ids)
        names |= {f: next(iter(ids)) for f, ids in firsts.items() if len(ids) == 1 and f not in by_name}
        if not names:
            return stats
        rx = re.compile(r"(?<![a-z0-9])(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + r")(?![a-z0-9])")
        projects = conn.execute("""select entity_id::text id, canonical_name from core.entities
                                   where entity_type = 'project' and status = 'active'
                                     and (%s::uuid[] is null or entity_id = any(%s::uuid[]))""",
                                (project_ids, project_ids)).fetchall()
        items = conn.execute("""
            select p id, d.content, d.subject_entity_ids::text[] subj, d.source_event_ids, d.privacy_class,
                   coalesce(d.valid_from, d.created_at) at
            from core.derived_items d cross join lateral unnest(d.subject_entity_ids) p
            where d.generation = 'g1' and d.status in ('derived', 'verified')
              and (d.valid_to is null or d.valid_to > now()) and d.kind <> 'summary'
              and p = any(%s::uuid[])""", ([p["id"] for p in projects],)).fetchall()
        by_project: dict[str, list] = {}
        for it in items:
            by_project.setdefault(str(it["id"]), []).append(it)
        from . import privacy
        named_after: dict[str, set[str]] = {}   # project → the people its name carries (all projects, one read)
        for q in conn.execute("""select entity_id::text id, canonical_name from core.entities
                                 where entity_type = 'project' and status = 'active'""").fetchall():
            hit = {names[m.group(1)] for m in rx.finditer(_fold(q["canonical_name"]))}
            if hit:
                named_after[q["id"]] = hit
        kept: set[tuple[str, str]] = set()
        done: list[str] = []
        for p in projects:
            stats["projects"] += 1
            its = by_project.get(p["id"], [])
            sig: dict[str, dict[str, int]] = {}
            done.append(p["id"])
            for m in rx.finditer(_fold(p["canonical_name"])):
                sig.setdefault(names[m.group(1)], {})["name"] = 1
            for it in its:
                found = {names[m.group(1)] for m in rx.finditer(_fold(it["content"] or ""))}
                # a mention in an item that is also about a project named after that person belongs to that project
                # (« la landing d'Irene via Kie »: Irene's project, not the provider's), 02/12
                found -= {x for s_ in (it["subj"] or []) if s_ != p["id"] for x in named_after.get(s_, ())}
                for x in found:
                    sig.setdefault(x, {}).setdefault("mention", 0)
                    sig[x]["mention"] += 1
                for x in set(it["subj"] or []) & set(names.values()):
                    sig.setdefault(x, {}).setdefault("co_linked", 0)
                    sig[x]["co_linked"] += 1
            for x, b in sig.items():
                men, co, n_items = b.get("mention", 0), b.get("co_linked", 0), max(len(its), 1)
                if not (b.get("name") or (men >= 2 and men / n_items >= 0.25)
                        or (co and men and (men + co) / n_items >= 0.1)):
                    continue
                kept.add((p["id"], x))
                stats["pairs"] += 1
                ev = [e for it in its if x in (it["subj"] or []) or x in {names[m.group(1)] for m in
                      rx.finditer(_fold(it["content"] or ""))} for e in (it["source_event_ids"] or [])][:50]
                cls = "cloud_allowed"
                for it in its:
                    cls = privacy.strictest(cls, it["privacy_class"])
                at = max([it["at"] for it in its], default=None)
                if at is None:
                    from datetime import datetime, timezone
                    at = datetime.now(timezone.utc)
                stats["relations"] += relate(conn, p["id"], "involves", x, ev, cls, at, derived_by=INVOLVES,
                                             attributes={"basis": b, "n": sum(b.values()), "items": len(its)})
        # the evidence moves: a pair that qualifies again comes back, one that no longer does is retracted (kept, dated)
        rows = conn.execute("""select relationship_id, subject_id::text s, object_id::text o, status
                               from core.relationships where derived_by = %s and subject_id = any(%s::uuid[])""",
                            (INVOLVES, done)).fetchall()
        for r in rows:
            if (r["s"], r["o"]) in kept and r["status"] == "retracted":
                conn.execute("update core.relationships set status = 'derived', valid_to = null where relationship_id = %s",
                             (r["relationship_id"],))
            elif (r["s"], r["o"]) not in kept and r["status"] == "derived":
                conn.execute("update core.relationships set status = 'retracted', valid_to = now() where relationship_id = %s",
                             (r["relationship_id"],))
                stats["retracted"] = stats.get("retracted", 0) + 1
    return stats


def _fold(s: str) -> str:
    s = re.sub(r"[’'ʼ`]", " ", s or "")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
