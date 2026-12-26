"""What Memory knows of the things of the owner's world — people, projects, organisations, places, services, groups —:
which ones exist, which accounts are theirs, what they are, how they relate (Memory's common mechanism, 02/12/2026: the
Kardex reads it, it decides nothing).

Three states, never confused:
  observed     an account seen in a source (core.source_identities) and the entity that stands for it
  hypothesis   core.identity_links status 'proposed': it may be someone already known; never acted on as if it were
  reconciled   status 'confirmed' by a strong key (same account id on a network, phone, e-mail, the owner's own accounts)
               or the owner's word; two entities reconciled = one merged into the other (status 'merged', merged_into)
Everything asserted here — an entity created, qualified, merged, put to sleep or woken, a relation — goes through the
write gate (knowledge.Gate): recorded with its reason, its decider and its former state, undone by knowledge.revert.

  reconcile_identities   every account has one entity; entities sharing a strong key are merged, under constraints
  merge / unmerge        reversible as one decision (change_group)
  relevance              active = part of the owner's world (he writes to them, works on it, knows something of it);
                         inactive = latent: kept, found by its name, woken by the first evidence. Deterministic.
  qualify                what a thing is (project of the owner / of a client, idea, abandoned, component, tool, someone
                         else's…): rules first, else Walter Decision, in batches, remembered
  link                   the entities a statement is about or names → core.derived_items.subject_entity_ids
  resolve                names → entities: one index for every reader (resolve.py)
"""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import re
import subprocess
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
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




# ───────────────────────────── the registry, through the gate ─────────────────────────────
def gate(conn, tag: str | None = None, group: str | None = None):
    from .knowledge import Gate
    g = Gate(conn, generation="g1", tag=tag, segment=None)
    g.group = group
    return g


def live(conn, entity_id: str) -> str | None:
    """The entity that stands for this one now (merges followed); None when unknown."""
    for _ in range(8):
        r = conn.execute("select status, merged_into::text m from core.entities where entity_id = %s", (entity_id,)).fetchone()
        if not r:
            return None
        if r["status"] != "merged" or not r["m"]:
            return entity_id
        entity_id = r["m"]
    return None


def ensure(conn, entity_type: str, name: str, *, aliases=(), attributes: dict | None = None,
           privacy_class: str | None = None, status: str = "active", decided_by: str = "deterministic:ensure",
           reason: str | None = None, tag: str | None = None, only_new: bool = False) -> str:
    """The entity of that type whose name or alias matches (normalized), else a new one. Aliases are added, never
    removed; attributes merged. A latent entity found again keeps its state: relevance() decides."""
    keys = {norm(name), *(norm(a) for a in aliases)} - {""}
    types = list(PROJECT_TYPES) if entity_type in PROJECT_TYPES else [entity_type]
    row = conn.execute("""select entity_id::text, aliases, attributes from core.entities where entity_type = any(%s)
                          and status <> 'merged'
                          and (lower(canonical_name) = any(%s) or exists (select 1 from unnest(aliases) a
                                                                           where lower(a) = any(%s)))
                          order by status, created_at limit 1""", (types, list(keys), list(keys))).fetchone()
    g = gate(conn, tag)
    if row:
        if only_new:
            return row["entity_id"]
        new = sorted(keys - {a.lower() for a in row["aliases"] or []})
        g.alter("entities", row["entity_id"], {"aliases": sorted({*(row["aliases"] or []), *new}),
                                                  "attributes": {**(row["attributes"] or {}), **(attributes or {})}},
                op="qualify", key=f"ensure:{row['entity_id']}:{_digest([sorted(keys), attributes])}", decided_by=decided_by,
                reason=reason)
        return row["entity_id"]
    return g.add("entities", {"entity_type": entity_type, "canonical_name": name, "aliases": sorted(keys),
                              "attributes": attributes or {}, "privacy_class": privacy_class, "status": status},
                 key="entity:create", verdict="new", decided_by=decided_by, reason=reason)


def _digest(v) -> str:
    return hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()[:16]


def seed() -> dict:
    with connection() as conn:
        ids = [ensure(conn, "project", s["name"], aliases=s["aliases"], attributes={**s["attributes"], "confirmed": True},
                      decided_by="deterministic:seed") for s in seeds()]
    changed()
    return {"projects": len(ids)}


def changed() -> None:
    """The registry moved: the name index is read again at the next reference (this process)."""
    from . import resolve
    resolve.expire()


# ───────────────────────────── identities → entities ─────────────────────────────
WA_PHONE = re.compile(r"^@whatsapp_(\d{8,15}):")
RAW_ID_NAME = re.compile(r"^@[\w.-]+:[\w.-]+$")
MASKED = re.compile(r"[*\[\]]|redacted|masked", re.I)          # an id hidden by the secret mask identifies nothing
PLACEHOLDER = re.compile(r"(?i)^(unknown user|(instagram|facebook|whatsapp|telegram|line|beeper) user|utilisateur inconnu|"
                         r"deleted (account|user)|user)$")      # what a network shows when it knows no name


def _norm_phone(p: str) -> str | None:
    d = re.sub(r"\D", "", p or "")
    return f"+{d}" if 8 <= len(d) <= 15 else None


def _good_name(n: str | None) -> str | None:
    if not n or RAW_ID_NAME.match(n) or n.startswith("+") and n[1:].isdigit() or PLACEHOLDER.match(n.strip()):
        return None
    return n.strip()


def strong_keys(i: dict) -> set[str]:
    """What makes two accounts the same person or thing beyond doubt. A name never does."""
    keys = {f"phone:{p}" for p in map(_norm_phone, i["phones"] or []) if p}
    m = WA_PHONE.match(i["external_id"] or "")
    if m:
        keys.add(f"phone:+{m.group(1)}")
    keys |= {f"email:{e.lower()}" for e in i["emails"] or []}
    if i["is_self"]:
        keys.add("self:monsieur")
    if i["author"] == "walter":              # W.Alter on any runtime or network (authors.py, 27/11)
        keys.add("self:walter")
    if i["external_id"] and not MASKED.search(i["external_id"]) and not i["external_id"].startswith("kardex_contact:"):
        # the same id on a network, seen through another account of the owner: Beeper renamed its accounts on 29/10
        # (instagramgo → instagramgo.<id>), and every correspondent had become two entities (241, 02/12)
        keys.add(f"account:{i['source']}:{i['external_id']}")
    return keys


def _kind(members: list[dict]) -> str:
    """An entry stands for a person unless none of its identities is human: W.Alter and other agents → agent, bots →
    bot, network and automatic accounts → service."""
    kinds = {m["author"] for m in members}
    if any(m["is_self"] for m in members):
        return "person"
    if any(m["author"] == "walter" for m in members) or kinds <= {"agent", "walter"}:
        return "agent"
    return "bot" if kinds == {"bot"} else "service" if kinds == {"service"} else "person" if "human" in kinds else "agent"


def reconcile_identities(*, tag: str | None = None, apply: bool = True) -> dict:
    """Every account has one entity; accounts sharing a strong key have the same one. Incremental by nature: an account
    already linked and alone with its keys is not written. Runs when an account appears or learns something new
    (assimilation `registry.identities`), and as a 6 h reconciliation."""
    out = {"identities": 0, "created": 0, "linked": 0, "merged": 0, "held": 0, "retyped": 0, "pairs": []}
    with connection() as conn:
        conn.execute("select pg_advisory_xact_lock(hashtext('entities.reconcile_identities'))")
        ids = [dict(r) for r in conn.execute("""
            select identity_id::text, source, account, external_id, display_name, phones, emails, is_self, first_seen,
                   coalesce(attributes->>'author', 'human') author from core.source_identities
            where not attributes ? 'test_fixture' order by first_seen""")]      # a test account is nobody (06/12)
        out["identities"] = len(ids)
        parent: dict[str, str] = {}

        def find(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        by_key: dict[str, list[str]] = {}
        why: dict[str, str] = {}
        for i in ids:
            find(i["identity_id"])
            for k in strong_keys(i):
                by_key.setdefault(k, []).append(i["identity_id"])
        for k, members in by_key.items():
            for other in members[1:]:
                parent[find(members[0])] = find(other)
                why[other] = why[members[0]] = k.split(":")[0]
        # a Kardex contact ↔ the counterpart of its mapped Beeper conversation (kardex.channels.platform_id = chat id)
        for p in conn.execute("""
                select distinct ki.identity_id::text a, e.actor_identity_id::text b
                from kardex.channels ch
                join core.source_identities ki on ki.source = 'kardex_legacy' and ki.external_id = 'kardex_contact:' || ch.contact_id
                join core.events e on e.source = 'beeper' and e.thread_id = ch.platform_id
                                   and e.event_type = 'message.received' and (e.payload->'chat'->>'type') = 'single'
                where ch.platform_id is not null""").fetchall():
            if p["b"]:
                parent[find(p["a"])] = find(p["b"]); why[p["a"]] = why[p["b"]] = "kardex_channel"
        clusters: dict[str, list[dict]] = {}
        for i in ids:
            clusters.setdefault(find(i["identity_id"]), []).append(i)
        linked: dict[str, str] = {}
        for r in conn.execute("""select identity_id::text i, entity_id::text e from core.identity_links
                                 where status = 'confirmed' order by confidence desc, created_at"""):
            linked.setdefault(r["i"], r["e"])
        refused = {(r["i"], r["e"]) for r in conn.execute(
            "select identity_id::text i, entity_id::text e from core.identity_links where status = 'rejected'")}
        ents = {r["id"]: dict(r) for r in conn.execute("""
            select e.entity_id::text id, e.entity_type, e.canonical_name, e.aliases, e.status, e.merged_into::text,
                   e.kardex_contact_id, e.attributes, e.created_at, coalesce(b.messages, 0) messages
            from core.entities e left join kardex.relationship_baselines b
              on b.entity_id = e.entity_id and b.window_name = 'all'""")}

        def alive(e):
            for _ in range(8):
                if e in ents and ents[e]["status"] == "merged" and ents[e]["merged_into"]:
                    e = ents[e]["merged_into"]
            return e
        for members in clusters.values():
            held = list(dict.fromkeys(alive(linked[m["identity_id"]]) for m in members if m["identity_id"] in linked))
            held = [e for e in held if e in ents]
            names = Counter(n for n in (_good_name(m["display_name"]) for m in members) if n)
            etype = _kind(members)
            if not apply:
                out["pairs"] += [(held[0], d) for d in held[1:]]
                out["created"] += not held
                continue
            g = gate(conn, tag)
            if not held:
                phones = [p for m in members for p in ([f"+{WA_PHONE.match(m['external_id']).group(1)}"]
                                                       if WA_PHONE.match(m["external_id"] or "") else []) + list(m["phones"] or [])]
                self_ = any(m["is_self"] for m in members)
                name = ("Monsieur" if self_ else "W.Alter" if any(m["author"] == "walter" for m in members) else
                        names.most_common(1)[0][0] if names else phones[0] if phones else
                        (members[0]["display_name"] or members[0]["external_id"]))
                # an account seen is not yet someone of the owner's world: relevance() wakes the entry on evidence
                ent = g.add("entities", {"entity_type": etype, "canonical_name": name, "aliases": sorted(set(names) - {name}),
                                         "attributes": {"is_self": True} if self_ else {"origin": "account"},
                                         "status": "active" if self_ or etype == "agent" else "inactive"},
                            key="entity:create", verdict="new", decided_by="deterministic:observed_account")
                out["created"] += 1
                ents[ent] = {"id": ent, "entity_type": etype, "canonical_name": name, "aliases": [], "status": "inactive",
                             "merged_into": None, "kardex_contact_id": None, "attributes": {}, "messages": 0,
                             "created_at": datetime.now(timezone.utc)}
            else:
                held.sort(key=lambda e: (bool((ents[e]["attributes"] or {}).get("is_self")), ents[e]["kardex_contact_id"] is not None,
                                         ents[e]["messages"], -ents[e]["created_at"].timestamp()), reverse=True)
                ent = held[0]
                for d in held[1:]:
                    keys = sorted({why.get(m["identity_id"], "account") for m in members
                                   if alive(linked.get(m["identity_id"], "")) in (ent, d)})
                    note = conflict(ents[ent], ents[d], [m for m in members if alive(linked.get(m["identity_id"], "")) == ent],
                                    [m for m in members if alive(linked.get(m["identity_id"], "")) == d])
                    if note or any((m["identity_id"], ent) in refused for m in members):
                        out["held"] += 1             # a strong key and a contradiction: a hypothesis, never a merge
                        _propose(g, d, ent, note or "refusé", conn)
                        continue
                    merge(conn, ent, d, by="deterministic:strong_key", reason=", ".join(keys), tag=tag)
                    ents[d]["status"], ents[d]["merged_into"] = "merged", ent
                    out["merged"] += 1
                cur = conn.execute("select canonical_name, aliases, entity_type from core.entities where entity_id = %s", (ent,)).fetchone()
                fields = {"aliases": sorted({*(cur["aliases"] or []), *names} - {cur["canonical_name"]} | set(cur["aliases"] or []))}
                if names and (cur["canonical_name"].startswith("@") or PLACEHOLDER.match(cur["canonical_name"])):
                    fields["canonical_name"] = names.most_common(1)[0][0]
                if cur["entity_type"] == "person" and etype != "person":
                    fields["entity_type"] = etype      # its accounts' nature was learnt since; its history stays
                    out["retyped"] += 1
                g.alter("entities", ent, fields, op="qualify", key=f"names:{ent}:{_digest(fields)}",
                        decided_by="deterministic:accounts")
            for m in members:
                if alive(linked.get(m["identity_id"], "")) in ents and m["identity_id"] in linked:
                    continue
                how = why.get(m["identity_id"], "single_identity")
                keep = [l for l in g.links(m["identity_id"]) if l["entity_id"] != ent]
                g.identify(m["identity_id"], [*keep, {"entity_id": ent, "status": "confirmed", "method": how,
                                                      "confidence": 1.0 if how != "single_identity" else 0.9,
                                                      "provenance": {"processor": BUILDER}}],
                           key=f"identify:{m['identity_id']}:{ent}", verdict="reconciled" if how != "single_identity" else "observed",
                           decided_by=f"deterministic:{how}")
                linked[m["identity_id"]] = ent
                out["linked"] += 1
        if apply:
            for r in conn.execute("""select en.entity_id::text e, substr(si.external_id, 16)::int k
                                     from core.source_identities si join core.identity_links l on l.identity_id = si.identity_id
                                       and l.status = 'confirmed' join core.entities en on en.entity_id = l.entity_id
                                     where si.source = 'kardex_legacy' and si.external_id ~ '^kardex_contact:[0-9]+$'
                                       and en.kardex_contact_id is null""").fetchall():
                gate(conn, tag).alter("entities", r["e"], {"kardex_contact_id": r["k"]}, op="qualify",
                                      key=f"contact:{r['e']}:{r['k']}", decided_by="deterministic:kardex_contact")
    if apply and (out["created"] or out["merged"] or out["linked"]):
        changed()
    return out


def conflict(a: dict, b: dict, ia: list[dict], ib: list[dict]) -> str | None:
    """Why two entities sharing a strong key must not be merged by a rule (integrity): different natures, two people
    the owner keeps apart (two Kardex contacts), or the owner with someone else."""
    self_a, self_b = bool((a["attributes"] or {}).get("is_self")), bool((b["attributes"] or {}).get("is_self"))
    if self_a != self_b and not (any(i["is_self"] for i in ia) and any(i["is_self"] for i in ib)):
        return "le compte de Monsieur et celui de quelqu'un d'autre"
    if a["entity_type"] != b["entity_type"]:
        return f"natures différentes ({a['entity_type']} / {b['entity_type']})"
    if a["kardex_contact_id"] and b["kardex_contact_id"] and a["kardex_contact_id"] != b["kardex_contact_id"]:
        return "deux fiches de contact distinctes"
    return None


def _propose(g, entity_id: str, maybe: str, why: str, conn) -> None:
    for r in conn.execute("select identity_id::text i from core.identity_links where entity_id = %s and status = 'confirmed'",
                          (entity_id,)).fetchall():
        links = g.links(r["i"])
        if any(l["entity_id"] == maybe for l in links):
            continue
        g.identify(r["i"], [*links, {"entity_id": maybe, "status": "proposed", "confidence": 0.5, "method": "strong_key_held",
                                     "provenance": {"why": why}}], key=f"propose:{r['i']}:{maybe}", verdict="hypothesis",
                   decided_by="deterministic:integrity", confidence=0.5, reason=why)


def merge(conn, keep: str, drop: str, *, by: str, reason: str, tag: str | None = None) -> dict:
    """`drop` becomes part of `keep`: its accounts, names, relations, knowledge links and view links follow; `drop` stays
    readable (status merged, merged_into). One decision (change_group): unmerge(group) puts everything back."""
    if keep == drop:
        return {"group": None}
    group = f"merge:{drop}>{keep}:{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}"
    g = gate(conn, tag, group)
    k, d = (conn.execute("""select canonical_name, aliases, kardex_contact_id, attributes, status from core.entities
                            where entity_id = %s for update""", (x,)).fetchone() for x in (keep, drop))
    if not k or not d or d["status"] == "merged" or k["status"] == "merged":
        return {"group": None}
    n = {"accounts": 0, "relations": 0, "items": 0, "views": 0}
    for r in conn.execute("select identity_id::text i from core.identity_links where entity_id = %s", (drop,)).fetchall():
        links = g.links(r["i"])
        moved = next(l for l in links if l["entity_id"] == drop)
        others = [l for l in links if l["entity_id"] not in (drop, keep)]
        had = next((l for l in links if l["entity_id"] == keep), None)
        new = {**moved, "entity_id": keep, "provenance": {**(moved["provenance"] or {}), "merged_from": drop}}
        if had and (had["status"] == "confirmed" or moved["status"] != "confirmed"):
            new = had
        g.identify(r["i"], [*others, new], key=f"{group}:id:{r['i']}", verdict="reconciled", decided_by=by, reason=reason)
        n["accounts"] += 1
    for col, other in (("subject_id", "object_id"), ("object_id", "subject_id")):
        for r in conn.execute(f"""select relationship_id::text id, {other}::text o, predicate, derived_by, generation,
                                         source_event_ids::text[] ev, valid_from, attributes from core.relationships
                                  where {col} = %s""", (drop,)).fetchall():
            if r["o"] in (keep, drop):
                g.alter("relationships", r["id"], {"status": "retracted"}, op="relate", key=f"{group}:rel:{r['id']}:{col}",
                        decided_by=by, reason="relation d'une entité avec elle-même")
                continue
            twin = conn.execute(f"""select relationship_id::text id, source_event_ids::text[] ev, valid_from, attributes from core.relationships
                                    where {col} = %s and {other} = %s and predicate = %s
                                      and derived_by is not distinct from %s and generation is not distinct from %s""",
                                (keep, r["o"], r["predicate"], r["derived_by"], r["generation"])).fetchone()
            if twin:
                says = {**((r["attributes"] or {}).get("says") or {}), **((twin["attributes"] or {}).get("says") or {})}
                g.alter("relationships", twin["id"], {"source_event_ids": sorted({*twin["ev"], *r["ev"]}),
                                                      **({"attributes": {**twin["attributes"], "says": says}} if says else {}),
                                                      "valid_from": min(filter(None, (twin["valid_from"], r["valid_from"])), default=None)},
                        op="relate", key=f"{group}:rel:{twin['id']}:from:{r['id']}", decided_by=by, reason=reason)
                g.alter("relationships", r["id"], {"status": "retracted"}, op="relate", key=f"{group}:rel:{r['id']}:{col}",
                        decided_by=by, reason=f"reprise par {twin['id']}")
            else:
                g.alter("relationships", r["id"], {col: keep}, op="relate", key=f"{group}:rel:{r['id']}:{col}",
                        decided_by=by, reason=reason)
            n["relations"] += 1
    for r in conn.execute("""select item_id::text id, subject_entity_ids::text[] s from core.derived_items
                             where generation in ('g0', 'g1') and subject_entity_ids @> array[%s::uuid]""", (drop,)).fetchall():
        g.change(r["id"], {"subject_entity_ids": sorted({keep if x == drop else x for x in r["s"]})}, op="link",
                 key=f"{group}:item:{r['id']}", decided_by=by, reason="fusion")
        n["items"] += 1
    for r in conn.execute("select view_key, entity_ids::text[] s from views.view where entity_ids @> array[%s::uuid]", (drop,)).fetchall():
        conn.execute("update views.view set entity_ids = %s::uuid[] where view_key = %s",
                     (sorted({keep if x == drop else x for x in r["s"]}), r["view_key"]))
        n["views"] += 1
    conn.execute("delete from kardex.relationship_baselines where entity_id = %s", (drop,))     # measures, computed again
    g.alter("entities", keep, {"aliases": sorted({*(k["aliases"] or []), *(d["aliases"] or []), d["canonical_name"]}
                                                  - {k["canonical_name"]}),
                               **({"kardex_contact_id": d["kardex_contact_id"]} if k["kardex_contact_id"] is None
                                  and d["kardex_contact_id"] is not None else {}),
                               **({"status": "active"} if d["status"] == "active" else {})},
            op="merge", key=f"{group}:keep", decided_by=by, reason=reason)
    g.alter("entities", drop, {"status": "merged", "merged_into": keep,
                               **({"kardex_contact_id": None} if k["kardex_contact_id"] is None else {})},
            op="merge", key=f"{group}:drop", decided_by=by, reason=reason)
    return {"group": group, **n}


def unmerge(group: str, *, confirm: bool = False) -> dict:
    """Undo one merge exactly (views' links excepted: they are rebuilt)."""
    from . import knowledge
    r = knowledge.revert(group=group, confirm=confirm)
    if confirm:
        changed()
    return r


def weak_hypotheses(*, tag: str | None = None, apply: bool = False) -> dict:
    """The proposals of « same display name » that say nothing: a first name alone, or a name several other people
    bear (« Michael », « Unknown user »). They are dropped (recorded, reversible); the others stay hypotheses."""
    with connection() as conn:
        rows = conn.execute("""
            select l.identity_id::text i, l.entity_id::text e, en.canonical_name n,
                   (select count(*) from core.entities x where x.entity_type = 'person' and x.status <> 'merged'
                      and lower(x.canonical_name) = lower(en.canonical_name)) homonyms
            from core.identity_links l join core.entities en on en.entity_id = l.entity_id
            where l.status = 'proposed' and l.method = 'name_match'""").fetchall()
        weak = [r for r in rows if PLACEHOLDER.match(r["n"].strip()) or " " not in r["n"].strip() or r["homonyms"] > 3]
        gone = conn.execute("""select l.identity_id::text i, l.entity_id::text e from core.identity_links l
                               where l.status = 'proposed' and exists (select 1 from core.identity_links c
                                 where c.identity_id = l.identity_id and c.entity_id = l.entity_id and c.status = 'confirmed')""").fetchall()
        if apply:
            g = gate(conn, tag)
            for r in [*weak, *gone]:
                g.identify(r["i"], [l for l in g.links(r["i"]) if not (l["entity_id"] == r["e"] and l["status"] == "proposed")],
                           key=f"weak:{r['i']}:{r['e']}", verdict="dropped", decided_by="deterministic:weak_name",
                           reason="un prénom ou un nom partagé ne désigne personne")
    return {"proposed": len(rows), "weak": len(weak), "kept": len(rows) - len(weak)}


def hypotheses(*, tag: str | None = None) -> int:
    """Same full name (two words or more), other network, borne by those two only: a hypothesis, never a merge."""
    with connection() as conn:
        rows = conn.execute("""
            with p as (select lower(canonical_name) n, array_agg(entity_id::text order by created_at) ids from core.entities
                       where entity_type = 'person' and status <> 'merged' and canonical_name ~ '\\S\\s+\\S'
                         and canonical_name !~ '^@' group by 1 having count(*) = 2)
            select ids from p""").fetchall()
        g, n = gate(conn, tag), 0
        for r in rows:
            a, b = r["ids"]
            for i in conn.execute("""select identity_id::text i from core.identity_links where entity_id = %s
                                     and status = 'confirmed'""", (b,)).fetchall():
                links = g.links(i["i"])
                if any(l["entity_id"] == a for l in links):
                    continue
                n += g.identify(i["i"], [*links, {"entity_id": a, "status": "proposed", "confidence": 0.4, "method": "name_match",
                                                  "provenance": {"rule": "same full name, other network"}}],
                                key=f"hyp:{i['i']}:{a}", verdict="hypothesis", confidence=0.4,
                                decided_by="deterministic:full_name") == "applied"
    return n


def reconcile_projects(*, tag: str | None = None, apply: bool = True) -> dict:
    """One project, one entity: the entity carries the key of its knowledge (projection: project:x, with the owner's own
    list of names, projects.toml), and two project-like entities with the same key are merged."""
    from . import projection
    out = {"keyed": 0, "merged": 0, "held": 0, "pairs": []}
    with connection() as conn:
        cat = projection.catalog(conn, fresh=True)
        rows = [dict(r) for r in conn.execute("""
            select entity_id::text id, entity_type, canonical_name, aliases, attributes, status, kardex_contact_id,
                   (select count(*) from core.derived_items d where d.generation = 'g1'
                      and d.subject_entity_ids @> array[e.entity_id]) n
            from core.entities e where entity_type = any(%s) and status <> 'merged' order by created_at""",
            (list(PROJECT_TYPES),)).fetchall()]
        by_key: dict[str, list[dict]] = {}
        for r in rows:
            k = projection.resolve(r["canonical_name"])
            if k in cat:
                by_key.setdefault(k, []).append(r)
        g = gate(conn, tag)
        for k, es in by_key.items():
            es.sort(key=lambda r: ("path" in (r["attributes"] or {}) or "module" in (r["attributes"] or {}), r["n"]), reverse=True)
            for d in es[1:]:
                if conflict(es[0], d, [], []):
                    out["held"] += 1
                    continue
                out["pairs"].append((es[0]["canonical_name"], d["canonical_name"]))
                if apply:
                    merge(conn, es[0]["id"], d["id"], by="deterministic:same_project_key", reason=k, tag=tag)
                    out["merged"] += 1
            if apply and (es[0]["attributes"] or {}).get("project_key") != k:
                cur = conn.execute("select attributes from core.entities where entity_id = %s", (es[0]["id"],)).fetchone()["attributes"]
                g.alter("entities", es[0]["id"], {"attributes": {**(cur or {}), "project_key": k}}, op="qualify",
                        key=f"project_key:{es[0]['id']}:{k}", decided_by="deterministic:project_key")
                out["keyed"] += 1
    if apply and (out["keyed"] or out["merged"]):
        changed()
    return out


def world() -> dict:
    """What an event of the world may change in the registry, in order (assimilation `registry.world`): a new account,
    a project's name, what becomes part of the owner's world. Deterministic, ~1 s, writes only differences."""
    r = {"identities": reconcile_identities(), "projects": reconcile_projects(), "relevance": relevance()}
    r["changed"] = (r["identities"]["created"] + r["identities"]["linked"] + r["identities"]["merged"] + r["projects"]["merged"]
                    + r["projects"]["keyed"] + r["relevance"]["woken"] + r["relevance"]["latent"])
    r["identities"].pop("pairs", None); r["projects"].pop("pairs", None); r["relevance"].pop("by_type", None)
    return r


# ───────────────────────────── relevance: part of the owner's world, or latent ─────────────────────────────
PROJECT_TYPES = ("project", "component", "tool", "organization", "topic")
RELEVANT_SQL = """
with conv as (   -- whom the owner answered one to one, or whose e-mail he answered
    select distinct coalesce(x.merged_into, x.entity_id) id
    from core.derived_items d, jsonb_array_elements_text(d.attributes->'participants') p
      join core.entities x on x.entity_id = p::uuid
    where d.derived_by = 'flows.conversations' and d.status = 'derived' and (d.attributes->>'owner_messages')::int > 0
      and coalesce(d.attributes->>'chat_type', 'single') <> 'group'),
base as (select entity_id id from kardex.relationship_baselines where window_name = 'all' and from_me > 0),
known as (       -- whom or what current knowledge is about, or names in two conversations (not a computed flow)
    select s id, count(*) n, count(distinct coalesce(d.valid_from, d.created_at)::date) days from core.derived_items d, unnest(d.subject_entity_ids) s
    where d.generation = 'g1' and d.derived_by = 'l3.extract' and d.kind <> 'summary'
      and d.status in ('derived', 'verified', 'contested') and (%(ids)s::uuid[] is null or s = any(%(ids)s::uuid[]))
    group by 1 having bool_or(not coalesce(d.attributes->'mentions' ? s::text, false)) or count(distinct d.source_refs->>'segment') >= 2),
related as (select object_id id from core.relationships where status in ('derived', 'confirmed') and derived_by = 'entities.stated'
              and attributes->>'epistemic' <> 'agent_reported'
            union select subject_id from core.relationships where status in ('derived', 'confirmed') and derived_by = 'entities.stated'
              and attributes->>'epistemic' <> 'agent_reported'),
spoke as (       -- the groups the owner writes in
    select distinct e.entity_id id from core.entities e join core.events ev on ev.thread_id = e.attributes->>'thread_id'
      and ev.source = 'beeper' and ev.event_type = 'message.sent' where e.entity_type = 'group'),
held as (        -- the objects he owns, ordered or wants (inventory, 2026-12-04)
    select object_id id from core.relationships where predicate in ('owns', 'wants') and status in ('derived', 'confirmed')
      and valid_to is null),
stays as (       -- the places he comes back to, or stays at
    select (attributes->>'place_id')::uuid id, count(distinct valid_from::date) days,
           sum(extract(epoch from (attributes->>'end')::timestamptz - (attributes->>'start')::timestamptz)) / 3600 hours
    from core.derived_items where derived_by = 'flows.visits' and status = 'derived' group by 1)
select e.entity_id::text id, e.status, e.entity_type, case
    when coalesce((e.attributes->>'is_self')::boolean, false) or e.entity_type = 'agent' then 'soi ou agent'
    when e.attributes->'qualification'->>'by' = 'owner' then 'dit par Monsieur'
    when e.kardex_contact_id is not null then 'contact'
    when e.entity_type in ('person', 'service', 'bot') then
        case when e.entity_id in (select id from base) or e.entity_id in (select id from conv) then 'échanges'
             when e.entity_id in (select id from known) then 'connaissances'
             when e.entity_id in (select id from related) then 'relation' end
    when e.entity_type = 'group' then case when e.entity_id in (select id from spoke) then 'Monsieur y écrit'
                                           when e.entity_id in (select id from known) then 'connaissances' end
    when e.entity_type = 'place' then case when e.attributes ? 'home' then 'domicile probable'
         when e.entity_id in (select id from stays where days >= 2 or hours >= 4) then 'il y revient ou y reste'
         when e.entity_id in (select id from known) then 'connaissances' end
    when e.entity_type = 'topic' then case when e.attributes->>'origin' = 'entities.cited@1'      -- a subject followed over time
         and e.entity_id in (select id from known where n >= 4 and days >= 2) then 'sujet suivi' end
    when e.entity_type = 'object' and e.entity_id in (select id from held) then 'possédé, commandé ou envisagé'
    when e.attributes ? 'path' or e.attributes ? 'module' then 'connaissances'
    when e.entity_id in (select id from known where n >= 3 or not e.attributes ? 'candidate') then 'connaissances'
    when e.entity_id in (select id from related) then 'relation'
    end why
from core.entities e where e.status <> 'merged' and (%(ids)s::uuid[] is null or e.entity_id = any(%(ids)s::uuid[]))"""


def relevance(ids: list[str] | None = None, *, tag: str | None = None, apply: bool = True) -> dict:
    """active ↔ inactive by what Memory holds about each; nothing is deleted, and one piece of evidence wakes a latent
    entity (assimilation marks it)."""
    out = {"seen": 0, "woken": 0, "latent": 0, "by_type": {}}
    with connection() as conn:
        rows = conn.execute(RELEVANT_SQL, {"ids": ids}).fetchall()
        g = gate(conn, tag)
        for r in rows:
            out["seen"] += 1
            want = "active" if r["why"] else "inactive"
            t = out["by_type"].setdefault(r["entity_type"], {"active": 0, "inactive": 0})
            t[want] += 1
            if want == r["status"]:
                continue
            out["woken" if want == "active" else "latent"] += 1
            if apply:
                g.alter("entities", r["id"], {"status": want}, op="qualify",
                        key=f"relevance:{r['id']}:{want}:{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}",
                        decided_by="deterministic:relevance", reason=r["why"] or "aucun échange de Monsieur ni connaissance")
    if apply and (out["woken"] or out["latent"]):
        changed()
    return out


# ───────────────────────────── qualification: what a thing is ─────────────────────────────
NATURES = {"project": "project", "component": "component", "tool": "tool", "organization": "organization", "other": "topic"}
STANDINGS = ("owner", "client", "idea", "abandoned", "external")
QUALIFY_BATCH = 10
QUALIFY_SAMPLE = 8


def _question(signal: str) -> dict:
    p = Path(__file__).resolve().parent.parent / "manifest" / "decisions.json"
    return json.loads(p.read_text())["signals"][signal]["question"]


def _evidence(conn, entity_id: str) -> dict:
    rows = conn.execute("""select kind, content, epistemic, stage, attributes->>'act' act, coalesce(valid_from, created_at) at,
                                  item_id::text id, privacy_class
                           from core.derived_items where subject_entity_ids @> array[%s::uuid] and generation = 'g1'
                             and status in ('derived', 'verified') and kind <> 'summary' and derived_by = 'l3.extract'
                           order by coalesce(valid_from, created_at) desc limit 200""", (entity_id,)).fetchall()
    from .knowledge import WHO
    return {"n": len(rows), "rows": rows, "lines": [f"{r['at']:%d/%m} [{r['kind']}, {WHO.get(r['epistemic'] or '', '?')}"
                                                    f"{', ' + r['stage'] if r['stage'] else ''}] {r['content'][:220]}"
                                                    for r in rows[:QUALIFY_SAMPLE]]}


def qualify(ids: list[str] | None = None, *, limit: int = 60, tag: str | None = None, budget: str = "recurring",
            apply: bool = True, decide=None) -> dict:
    """What each project-like entity is. Rules: a Walter module is a component, a folder of /projects is a project. Else
    Walter Decision, in batches, on its names and latest knowledge, remembered on these exact inputs. Never against the
    owner's own qualification; below 0.5 nothing is written."""
    from . import llm, processing
    out = {"seen": 0, "rules": 0, "decided": 0, "unsure": 0, "calls": 0, "natures": {}, "done": []}
    with connection() as conn:
        rows = [dict(r) for r in conn.execute("""
            select entity_id::text id, entity_type, canonical_name, aliases, attributes, status from core.entities
            where entity_type = any(%s) and status <> 'merged' and (%s::uuid[] is null or entity_id = any(%s::uuid[]))
              and coalesce(attributes->'qualification'->>'by', '') <> 'owner'
              and (%s::uuid[] is not null or not attributes ? 'qualification')
            order by updated_at desc limit %s""", (list(PROJECT_TYPES), ids, ids, ids, limit)).fetchall()]
        for r in rows:
            r["ev"] = _evidence(conn, r["id"])
        # asked again only when what is known has grown: twice the evidence of the last answer
        rows = [r for r in rows if not (r["attributes"] or {}).get("qualification")
                or r["ev"]["n"] >= 2 * (r["attributes"]["qualification"].get("items") or 0) + 4]
    todo, done = [], []
    for r in rows:
        out["seen"] += 1
        a = r["attributes"] or {}
        if a.get("kind") in ("walter_module", "umbrella"):
            done.append((r, *(("component", "owner") if a["kind"] == "walter_module" else ("project", "owner")), 1.0, "deterministic:walter_module"))
        elif a.get("path"):
            done.append((r, "project", None, 1.0, "deterministic:projects_folder"))
        elif r["ev"]["n"]:
            todo.append(r)
    out["rules"] = len(done)
    q, qs = _question("entity_nature"), _question("entity_standing")
    for b in range(0, len(todo), QUALIFY_BATCH):
        part = todo[b:b + QUALIFY_BATCH]
        ent_state = {}
        for i, r in enumerate(part):
            entry = {"names": [r["canonical_name"], *[x for x in (r["aliases"] or [])[:4]]],
                     "knowledge_items": r["ev"]["n"], "latest": r["ev"]["lines"]}
            try:
                from . import context_slice
                qctx = context_slice.for_qualify_entity(r["id"], r["canonical_name"])
                if qctx.get("homonym_or_phonetic_collisions"):
                    entry["homonym_or_phonetic_collisions"] = qctx["homonym_or_phonetic_collisions"]
                if qctx.get("graph_neighbors"):
                    entry["graph_neighbors"] = qctx["graph_neighbors"]
            except Exception:  # noqa: BLE001
                pass
            ent_state[f"e{i + 1}"] = entry
        state = {"entities": ent_state}
        questions = {f"e{i + 1}{suffix}": {"type": "choice", "criteria": x["criteria"],
                                           "instructions": f"{x['instructions']} Entity e{i + 1}."}
                     for i in range(len(part)) for suffix, x in (("", q), ("_standing", qs))}
        from . import privacy
        cls = privacy.strictest("cloud_allowed", *(x["privacy_class"] for r in part for x in r["ev"]["rows"][:QUALIFY_SAMPLE]))

        def call():
            res = (decide or llm.decide)(state, questions, processor="memory.reconcile", privacy_class=cls, budget=budget,
                                         purpose=f"qualify {len(part)} entities", timeout=60)
            from .knowledge import _answer_conf
            ans = res.get("answers") or {}
            return {k: {"choice": (ans.get(k) or {}).get("choice"), "confidence": _answer_conf(ans.get(k))} for k in questions}, res.get("model")
        got, reused = processing.decide_once("entities.qualify", "1", {"state": state, "questions": questions}, call,
                                             privacy_class=cls, refs=[x["id"] for r in part for x in r["ev"]["rows"][:QUALIFY_SAMPLE]])
        out["calls"] += not reused
        for i, r in enumerate(part):
            o, s = got.get(f"e{i + 1}") or {}, got.get(f"e{i + 1}_standing") or {}
            nature = o.get("choice") if o.get("choice") in NATURES and (o.get("confidence") or 0) >= 0.5 else None
            standing = s.get("choice") if s.get("choice") in STANDINGS and (s.get("confidence") or 0) >= 0.5 else None
            out["decided" if nature else "unsure"] += 1
            done.append((r, nature, standing, o.get("confidence") or 0, "decision:memory.reconcile"))
    with connection() as conn:
        g = gate(conn, tag)
        for r, nature, standing, conf, by in done:
            out["natures"][nature or "unsure"] = out["natures"].get(nature or "unsure", 0) + 1
            out["done"].append({"id": r["id"], "name": r["canonical_name"], "nature": nature, "standing": standing, "confidence": conf, "n": r["ev"]["n"]})
            if not apply:
                continue
            etype, sub = NATURES.get(nature, r["entity_type"]), nature or "unsure"
            attrs = {**(r["attributes"] or {}), "qualification": {"nature": sub, "standing": standing, "by": by, "confidence": round(conf, 2),
                                                                  "at": datetime.now(timezone.utc).isoformat()[:19],
                                                                  "items": r["ev"]["n"]}}
            g.alter("entities", r["id"], {"entity_type": etype, "attributes": attrs}, op="qualify",
                    key=f"qualify:{r['id']}:{sub}:{r['ev']['n']}", verdict=sub, decided_by=by, confidence=conf,
                    proof={"items": [x["id"] for x in r["ev"]["rows"][:QUALIFY_SAMPLE]]})
    if apply and done:
        changed()
    return out


def resolve_project(name: str) -> str | None:
    """A project name as written → its entity: exact alias, the owner's own list of names (projects.toml, through the
    projection's key), else an alias contained as whole words."""
    from . import projection, resolve
    n = norm(name)
    if not n or PHASE.match(n):
        return None
    al = resolve.project_names()
    for a, eid, _ in al:
        if a == n:
            return eid
    eid = resolve._index()["by_key"].get(projection.resolve(name))
    if eid:
        return eid
    for a, eid, _ in al:          # "walter memory v1" → walter memory; whole words only, aliases of 4+ chars
        if len(a) >= 4 and re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", n):
            return eid
    return None


# Project names that are also everyday words: alone they say nothing about the owner's memory.
COMMON_ALIASES = {"sauvegarde", "llm", "ops", "bus", "lab", "logs", "soul", "core", "arena", "memory", "backup", "browse", "skills",
                  "secrets", "context", "runtime", "computer", "guardian", "paysages"}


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


_ANCHOR_RX_CACHE: dict[int, tuple[re.Pattern | None, dict[str, tuple[str, str]]]] = {}


def anchors(text: str) -> list[dict]:
    """The owner's projects and organisations a message names (whole words, distinctive aliases of 3+ chars), one
    per entity. Deterministic and local, no model: walter-context uses it so a named project always reaches the
    owner's memory, whatever a decision model guessed (« Le site EDGEWISE, c'est où ? » planned as a web question,
    07/11). Names only, never content. Uses one precompiled regex (< 0.5 ms vs 200 ms linear scan)."""
    from . import resolve
    n = f" {norm(_NOT_MENTIONS.sub(' ', text or ''))} "
    pnames = resolve.project_names()
    # Prevent single-word misqualified project homonyms (e.g. ghost 'Élie' project) from shadowing a well-known person
    famous_people = {resolve.fold(nm) for nm, _ in resolve.talkers() if " " not in resolve.fold(nm)}
    cache_k = (id(pnames), len(pnames), len(famous_people))
    cached = _ANCHOR_RX_CACHE.get(cache_k)
    if cached is None:
        valid: dict[str, tuple[str, str]] = {}
        keys: list[str] = []
        for a, eid, etype in pnames:
            if etype == "tool" or len(a) < 3 or a in COMMON_ALIASES:
                continue
            if " " not in a and a in famous_people:
                continue
            info = resolve.get(eid)
            if not info or not info.get("active"):
                continue
            if a not in valid:
                valid[a] = (eid, etype)
                keys.append(a)
        keys.sort(key=lambda x: (-len(x), x))
        rx = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(k) for k in keys) + r")(?![a-z0-9])") if keys else None
        if len(_ANCHOR_RX_CACHE) > 8:
            _ANCHOR_RX_CACHE.clear()
        _ANCHOR_RX_CACHE[cache_k] = (rx, valid)
    else:
        rx, valid = cached
    if rx is None:
        return []
    out, seen = [], set()
    # Note: finditer finds longest non-overlapping matches; also check substrings of multi-word matches so
    # "walter router" yields both "walter router" and "walter" (preserving test_anchor_mentions contract).
    for m in rx.finditer(n):
        a = m.group(0)
        eid, etype = valid[a]
        if eid not in seen:
            seen.add(eid)
            out.append({"alias": a, "entity_id": eid, "type": etype})
        if " " in a:
            for tok in a.split():
                if tok in valid:
                    teid, tetype = valid[tok]
                    if teid not in seen:
                        seen.add(teid)
                        out.append({"alias": tok, "entity_id": teid, "type": tetype})
    return out


def resolve_person(name: str) -> str | None:
    from . import resolve
    rows = resolve.find(name, ("person",), first=False)
    return rows[0]["id"] if len(rows) == 1 else None      # ambiguous: no link (a wrong link is worse)


# ───────────────────────────── what statements cite: every name, and the links they state ─────────────────────────────
CITED = "entities.cited@1"
STATED = "entities.stated"
CITED_TYPES = {"personne": "person", "projet": "project", "composant": "component", "organisation": "organization",
               "outil": "tool", "lieu": "place", "sujet": "topic"}
LINKS = {"client_de": "client_of", "fournisseur_de": "supplier_of", "travaille_avec": "works_with", "travaille_sur": "works_on",
         "famille_de": "family_of", "ami_de": "friend_of", "membre_de": "member_of", "possede": "owns", "situe_a": "located_in",
         "utilise": "uses", "fait_partie_de": "part_of"}
OWNER_WORDS = {"monsieur", "moi", "owner", "le proprietaire"}
SELF_WORDS = {"walter", "w alter", "assistant", "l assistant", "ia", "hermes"}
MAX_ASKED = 8                    # names asked to Decision for one segment; the others stay unlinked, said so
MIN_CITED = 0.5


def _bad_name(name: str, etype: str) -> str | None:
    from . import resolve
    n = norm(name)
    if len(resolve.fold(name)) < 2 or len(name) > 60:
        return "longueur"
    if re.search(r"[/\\@]|https?:|\w\.\w{2,4}$|^[\d\W]+$|_\w", name) or PHASE.match(n):
        return "chemin, identifiant ou étape"
    if etype == "person" and (n in SELF_WORDS or any(re.fullmatch(rf"(?:(?:un|une|le|la|les|mon|ma|mes|son|sa)\s+)?(?:{rx})", n)
                                                     for rx in resolve.ROLES.values())):
        return "rôle sans nom"
    if n in OWNER_WORDS or etype == "person" and resolve.is_owner(name):
        return "Monsieur"
    return None


def cited(conn, data: dict, kept: list[dict], seg: list[dict], *, chan: str) -> dict:
    """Who and what one segment's statements are about, resolved (reads only): {map: {(type, folded name): {id | new |
    unknown}}, asks: [names several entities may bear, for the segment's decision]}. Sure: a full name or alias one entity
    bears, a project's name, the person of the conversation. A first name alone is never proof of an identity: unless it
    is how the owner names someone he talks with, or the person of this conversation, Decision chooses — or says none."""
    from . import resolve
    text = " ".join(resolve.fold(m.get("content") or "") for m in seg) + " " + " ".join(resolve.fold(k["text"]) for k in kept)
    text = f" {text} "
    here = [m["speaker_id"] for m in seg if m.get("speaker_id")]           # the contact(s) of this conversation
    named_by = here[0] if chan == "contact" and here else "owner"
    out = {"map": {}, "asks": [], "named_by": named_by, "touched": set(),
           "stats": {"cited": 0, "sure": 0, "asked": 0, "chosen": 0, "new": 0, "unclear": 0, "refused": 0}}
    wanted: dict[tuple, str] = {}
    for e in data.get("entities") or []:
        if not isinstance(e, dict) or not isinstance(e.get("name"), str):
            continue
        t = CITED_TYPES.get((e.get("type") or "").strip().lower())
        name = " ".join(e["name"].split())
        said = f" {resolve.fold(name)} " in text or t == "topic" and all(w in text for w in resolve.fold(name).split() if len(w) > 3)
        if not t or not said or _bad_name(name, t):
            out["stats"]["refused"] += 1
            continue
        wanted.setdefault((t, resolve.fold(name)), name)
    for k in kept:                                    # the subjects the statements already carry
        kind, _, name = (k.get("subject") or "").partition(":")
        if kind == "person" and name and not k.get("about_entities") and not _bad_name(name, "person"):
            wanted.setdefault(("person", resolve.fold(name)), name)
        if k.get("project"):
            wanted.setdefault(("project", resolve.fold(k["project"])), k["project"])
    for (t, f), name in wanted.items():
        out["stats"]["cited"] += 1
        hit = {"name": name, "type": t}
        out["map"][(t, f)] = hit
        if t in PROJECT_TYPES:
            subj = resolve.find(name, ("topic",), first=False, fresh=True) if t == "topic" else []
            eid = subj[0]["id"] if subj else resolve_project(name)
            hit.update({"id": eid, "why": "nom"} if eid else {"new": True})
        else:
            rows = resolve.find(name, (t,), first=t == "person", fresh=True)
            rows = [r for r in rows if r["named_by"] in (None, named_by) or " " in f or r["active"]]
            one = rows[0] if len(rows) == 1 else None
            mine = [r for r in rows if r["id"] in here]
            if mine:
                hit.update(id=mine[0]["id"], why="personne de la conversation")
            elif one and (t != "person" or " " in f or one["named_by"] == named_by
                          or (one["messages"] >= resolve.TALK_MIN and resolve.fold(one["name"]) == f)):
                hit.update(id=one["id"], why="nom")
            elif not rows:
                hit["new"] = True
            elif len(out["asks"]) >= MAX_ASKED:
                hit["unclear"] = True
            else:
                crit = {f"e{i + 1}": _who(conn, r["id"], resolve) for i, r in enumerate(rows[:4])}
                q = _question("entity_cited")["criteria"]
                out["asks"].append({"id": f"name{len(out['asks']) + 1}", "name": name, "key": (t, f),
                                    "ids": {f"e{i + 1}": r["id"] for i, r in enumerate(rows[:4])},
                                    "criteria": {**crit, **q},
                                    "said_in": [k["text"][:240] for k in kept if f" {f} " in f" {resolve.fold(k['text'])} "][:4]})
                out["stats"]["asked"] += 1
        if hit.get("id"):
            out["stats"]["sure"] += 1
    return out


def _who(conn, entity_id: str, resolve) -> str:
    """What tells this entity from a namesake: its card line and its latest knowledge."""
    rows = conn.execute("""select content from core.derived_items where subject_entity_ids @> array[%s::uuid] and generation = 'g1'
                             and status in ('derived', 'verified') and derived_by = 'l3.extract' and kind <> 'summary'
                             and privacy_class = 'cloud_allowed'
                           order by coalesce(valid_from, created_at) desc limit 2""", (entity_id,)).fetchall()
    return (resolve.describe(conn, entity_id) + "".join(f" · {r['content'][:110]}" for r in rows))[:400]


def settle(named: dict, ask: dict, choice, confidence) -> None:
    """Decision's answer about one ambiguous name: an entity, someone new, or nothing (never a guess)."""
    hit = named["map"][ask["key"]]
    if choice in ask["ids"] and (confidence or 0) >= MIN_CITED:
        hit.update(id=ask["ids"][choice], why="decision", confidence=round(confidence, 2))
        named["stats"]["chosen"] += 1
    elif choice == "other" and (confidence or 0) >= MIN_CITED:
        hit.update(new=True, why="decision", confidence=round(confidence, 2))
    else:
        hit["unclear"] = True
        named["stats"]["unclear"] += 1


def _hit(gate_, named: dict, types: tuple, name: str) -> dict | None:
    """The resolved name; someone or something nobody knew becomes a latent entity (its evidence will wake it)."""
    from . import resolve
    f = resolve.fold(name)
    hit = next((named["map"][(t, f)] for t in types if (t, f) in named["map"]), None)
    if not hit or hit.get("unclear"):
        return hit
    if not hit.get("id") and hit.get("new"):
        a = {"origin": CITED, "candidate": True}
        if hit["type"] == "person" and " " not in f:
            a["named_by"] = named["named_by"]       # a first name is worth something only in the mouth of who says it
        hit["id"] = gate_.add("entities", {"entity_type": hit["type"], "canonical_name": hit["name"], "aliases": [norm(hit["name"])],
                                           "attributes": a, "privacy_class": None, "status": "inactive"},
                              key="entity:cited", verdict="new", decided_by=f"deterministic:{CITED}" if hit.get("why") != "decision"
                              else "decision:memory.reconcile", confidence=hit.get("confidence"), reason="nommé par un énoncé")
        named["stats"]["new"] += 1
        named["created"] = True
    return hit


ANY = ("person", "project", "component", "organization", "tool", "place", "topic")


def attach(gate_, item_id: str, st: dict, named: dict, *, key: str, at, cls: str) -> int:
    """Link a written statement to its entities: those it is about (its subject) and those it only names
    (attributes.mentions). Through the gate, in the segment's transaction."""
    row = gate_._row(item_id)
    if not row:
        return 0
    kind, _, name = (st.get("subject") or "").partition(":")
    about, names = list(st.get("about_entities") or []), []
    for types, n in ([(("person",), name)] if kind == "person" and name else []) + \
                    ([(PROJECT_TYPES, st["project"])] if st.get("project") else []):
        h = _hit(gate_, named, types, n)
        if h and h.get("id"):
            about.append(h["id"])
    unclear = []
    for n in st.get("names") or []:
        h = _hit(gate_, named, ANY, n)
        if h and h.get("id"):
            (about if h.get("type") == "topic" else names).append(h["id"])     # a subject is what the statement is about
        elif h and h.get("unclear"):
            unclear.append(h["name"])
    have = list(map(str, row["subject_entity_ids"] or []))
    ids = [x for x in dict.fromkeys([*about, *names]) if x not in have]
    if not ids and not unclear:
        return 0
    a = dict(row["attributes"] or {})
    subj = set(about) | {x for x in have if x not in (a.get("mentions") or [])}
    mentions = sorted({*(a.get("mentions") or []), *names} - subj)
    if mentions:
        a["mentions"] = mentions
    elif "mentions" in a:
        a.pop("mentions")
    if unclear:
        a["unclear_names"] = sorted({*(a.get("unclear_names") or []), *unclear})[:8]
    r = gate_.change(item_id, {"subject_entity_ids": sorted({*have, *ids}), "attributes": a}, op="link",
                     key=f"{key}:entities:{item_id}", verdict="cited", decided_by=f"deterministic:{CITED}")
    if r == "applied":
        named["touched"].update(ids, have)
    return len(ids)


@functools.lru_cache(maxsize=1)
def _ordinary_words_of(day: str) -> frozenset:
    low, cap = Counter(), Counter()
    with connection() as conn:
        for r in conn.execute("select content from core.derived_items where generation = 'g0' and content is not null"):
            for w in set(re.findall(r"(?<![\w./@-])[A-Za-zÀ-ÿ]{2,}(?![\w/@-])", r["content"])):
                (cap if w[0].isupper() else low)[norm(w)] += 1
    return frozenset(w for w, n in low.items() if n >= 5 and 3 * n >= cap[w])


def _ordinary_words() -> frozenset:
    """The words this stock writes without a capital as often as a name would not (cached for the day)."""
    return _ordinary_words_of(datetime.now(timezone.utc).date().isoformat())


def link_stock(limit: int = 1000, *, apply: bool = False, tag: str | None = None, after_id: str | None = None) -> dict:
    """Knowledge written without any entity (before V1, imports): linked to what its own text names, by the resolver of
    the extraction, sure names only — no model, nobody created, an ambiguous name left alone; a one-word name that is also
    an ordinary word of this stock designates nobody, and a project only when capitalised; the umbrella project is everywhere,
    so it says nothing. Read by slices of `limit` (continue with `last`); an ordinary gate change, undone by its tag."""
    from . import resolve
    out = {"seen": 0, "linked": 0, "links": 0, "ambiguous": 0, "by_type": Counter(), "last": None, "sample": []}
    memo: dict[tuple, dict] = {}
    with connection() as conn:
        rows = conn.execute("""select item_id::text id, content, privacy_class cls, coalesce(valid_from, created_at) at
                               from core.derived_items where (subject_entity_ids is null or cardinality(subject_entity_ids) = 0)
                                 and status in ('derived', 'verified', 'legacy_derived', 'contested') and content is not null
                                 and kind <> 'understanding' and (%s::uuid is null or item_id > %s::uuid)
                               order by item_id limit %s""", (after_id, after_id, limit)).fetchall()
        g, me, common = gate(conn, tag), owner_id(conn), _ordinary_words()
        umbrella = {x["id"] for x in conn.execute("select entity_id::text id from core.entities where attributes->>'kind' = 'umbrella'")}
        plain = lambda n: " " not in resolve.fold(n) and resolve.fold(n) in common   # noqa: E731
        for r in rows:
            out["seen"] += 1
            out["last"] = r["id"]
            text = r["content"][:4000]
            names = [("personne", x["text"]) for x in resolve.references(text) if x["kind"] == "name" and not plain(x["text"])]
            hits = {}
            for t, n in names:
                k = (t, resolve.fold(n))
                if k not in memo:
                    memo[k] = next(iter(cited(conn, {"entities": [{"type": t, "name": n}]}, [{"text": n}], [], chan="agent")["map"].values()), {})
                h = memo[k]
                if h.get("id"):
                    hits[h["id"]] = h["name"]
                elif h.get("key") or (h and not h.get("new")):
                    out["ambiguous"] += 1
            for x in anchors(text):
                if not plain(x["alias"]) or re.search(rf"(?<=[\w,;)] ){re.escape(x['alias'].capitalize())}\b(?! [A-Z])", text):
                    hits[x["entity_id"]] = x["alias"]
            for x in (me, *umbrella):
                hits.pop(x, None)
            if not hits:
                continue
            out["linked"] += 1
            out["links"] += len(hits)
            out["by_type"].update(resolve.get(i)["type"] for i in hits)
            out["sample"].append((r["id"], dict(hits)))
            if apply:
                named = {"map": {}, "touched": set(), "stats": Counter(), "named_by": "owner"}
                for i, n in hits.items():
                    named["map"][(resolve.get(i)["type"], resolve.fold(n))] = {"id": i, "name": n, "type": resolve.get(i)["type"]}
                attach(g, r["id"], {"names": list(hits.values())}, named, key="stock", at=r["at"], cls=r["cls"])
    out["by_type"] = dict(out["by_type"])
    return out


def links(gate_, data: dict, seg: list[dict], named: dict, *, key: str, chan: str, cls: str) -> int:
    """The links between entities the messages state (never deduced from two names cited together): both ends
    resolved, the quote found in a cited message, who says it kept; a past link is closed, a wished one says so."""
    from .extract2 import quote_found
    me, n = owner_id(gate_.conn), 0
    for l in data.get("links") or []:
        if not isinstance(l, dict):
            continue
        pred = LINKS.get((l.get("link") or "").strip().lower())
        nums = [x for x in l.get("msgs") or [] if isinstance(x, int) and 1 <= x <= len(seg)]
        msgs = [seg[x - 1] for x in sorted(set(nums))]
        if not pred or not msgs or not quote_found(l.get("quote") or "", [m["content"] or "" for m in msgs]):
            continue
        ends = []
        for side in ("from", "to"):
            nm = l.get(side) if isinstance(l.get(side), str) else ""
            if norm(nm) in OWNER_WORDS:
                ends.append(me)
                continue
            h = _hit(gate_, named, ANY, nm)
            ends.append(h.get("id") if h else None)
        if None in ends or ends[0] == ends[1]:
            continue
        owner = any(m["event_type"] == "message.sent" for m in msgs)
        third = chan == "contact" and not owner
        when = (l.get("when") or "actuel").strip().lower().replace("é", "e")
        at = msgs[-1]["occurred_at"]
        attrs = {"quote": (l.get("quote") or "")[:300], "epistemic": "stated_owner" if owner else "stated_third_party" if third
                 else "agent_reported", "segment": key, **({"stage": "proposed"} if when.startswith("envisag") else {})}
        n += relate(gate_.conn, ends[0], pred, ends[1], [m["event_id"] for m in msgs], cls, at, derived_by=STATED,
                    attributes=attrs, gate_=gate_, ended=when.startswith("pass"))
        named["touched"].update(ends)
    return n


def after(named: dict) -> None:
    """Once the segment is written: the names index, the state of what it touched (latent → active by its evidence),
    and the questions its evidence may now answer (what a thing is; an understanding to reconsider)."""
    ids = sorted(x for x in named.get("touched") or () if x)
    if not ids:
        return
    relevance(ids)
    if named.get("created"):
        changed()
    from . import kinship, processing
    with connection() as conn:
        if named.get("created"):
            kinship.note(conn, "created")
        for r in conn.execute("""select entity_id::text id from core.entities where entity_id = any(%s::uuid[])
                                 and entity_type = any(%s) and status = 'active'""", (ids, list(PROJECT_TYPES))).fetchall():
            processing.mark(conn, "registry.qualify", r["id"], reason="knowledge", settle=300, max_wait=3600)


def relate(conn, subject_id: str, predicate: str, object_id: str, event_ids, privacy_class: str, at, *,
           derived_by: str, attributes: dict | None = None, gate_=None, ended: bool = False, decided_by: str | None = None) -> int:
    """One relation per (subject, predicate, object, builder), through the gate: evidence accumulates, the window widens,
    the class can only tighten; ended = said to be over (kept, dated). 1 when it is new."""
    from . import privacy
    from .properties import AGENT_SAID
    g = gate_ or gate(conn)
    row = conn.execute("""select relationship_id::text id, privacy_class, valid_from, valid_to, attributes, source_event_ids::text[] ev
                          from core.relationships where subject_id = %s and predicate = %s and object_id = %s and derived_by = %s
                            and generation = 'g1'""", (subject_id, predicate, object_id, derived_by)).fetchone()
    ids = sorted({str(e) for e in event_ids or []})
    by = decided_by or f"deterministic:{derived_by}"
    if row:
        seen = _ts((row["attributes"] or {}).get("last_at"))
        last = max(at, seen) if seen else at
        if (attributes or {}).get("epistemic") in AGENT_SAID and (row["attributes"] or {}).get("epistemic") not in (None, *AGENT_SAID):
            attributes = {k: v for k, v in attributes.items() if k not in ("epistemic", "quote", "segment")}   # said by a person before
        fields = {"source_event_ids": sorted({*row["ev"], *ids}), "privacy_class": privacy.strictest(row["privacy_class"], privacy_class),
                  "attributes": {**(row["attributes"] or {}), **(attributes or {} if last == at else {}), "last_at": last.isoformat()}}
        if row["valid_from"] is None or at < row["valid_from"]:
            fields["valid_from"] = at
        if last == at and derived_by == STATED:            # what is said last says whether it still holds
            fields["valid_to"] = at if ended else None
        g.alter("relationships", row["id"], fields, op="relate", decided_by=by,
                key=f"relate:{row['id']}:{_digest([fields['source_event_ids'], str(last), ended])}")
        return 0
    g.add("relationships", {"subject_id": subject_id, "predicate": predicate, "object_id": object_id, "valid_from": at,
                            "valid_to": at if ended else None, "confidence": 1.0, "status": "derived", "derived_by": derived_by,
                            "source_event_ids": ids, "privacy_class": privacy_class, "generation": "g1",
                            "attributes": {**(attributes or {}), "last_at": at.isoformat()}},
          key="relation:create", verdict="new", decided_by=by, op="relate")
    if predicate == "family_of" and derived_by != "genealogy":
        from . import kinship
        kinship.note(conn, "relation")
    return 1


ASSOCIATED = ("client_of", "supplier_of", "works_with", "works_on", "family_of", "friend_of", "owns", "part_of", "involves")


def related(conn, entity_id: str, *, types: tuple | None = None, limit: int = 12) -> list[dict]:
    """The entities this one is tied to, in either direction, as said or understood with evidence (never co-occurrence):
    {id, name, type, predicate, out (this one is the subject), stage, epistemic, at}. The one reader of these links."""
    return [dict(r) for r in conn.execute("""
        select o.entity_id::text id, o.canonical_name name, o.entity_type type, r.predicate, r.subject_id = %(e)s as out,
               r.attributes->>'stage' stage, r.attributes->>'epistemic' epistemic, r.attributes->>'last_at' as at,
               coalesce(array_length(r.source_event_ids, 1), 0) n
        from core.relationships r join core.entities o on o.entity_id = case when r.subject_id = %(e)s then r.object_id else r.subject_id end
        where (r.subject_id = %(e)s or r.object_id = %(e)s) and r.predicate = any(%(p)s) and r.status = 'derived'
          and r.valid_to is null and o.status <> 'merged' and not coalesce((o.attributes->>'is_self')::boolean, false)
          and (%(t)s::text[] is null or o.entity_type = any(%(t)s))
        order by r.attributes->>'last_at' desc nulls last limit %(l)s""",
        {"e": entity_id, "p": list(ASSOCIATED), "t": list(types) if types else None, "l": limit}).fetchall()]


def family(conn, entity_id: str, limit: int = 30, *, only: str | None = None) -> list[dict]:
    """This person's kin as a family tree declares it (builder `genealogy`), subject's view: {id, name, kin (what the
    other is to this one), generation, branch, born, birth_place, died}. Kinship, never closeness: how close they are is
    read from their exchanges (Kardex), not from here. `only`: what that one person is to this one, wherever they stand."""
    rows = conn.execute("""
        select o.entity_id::text id, o.canonical_name name, r.attributes->>'kin' kin, (r.attributes->>'generation')::int generation,
               r.attributes->>'branch' branch, o.attributes->'genealogy' g
        from core.relationships r join core.entities o on o.entity_id = r.object_id
        where r.subject_id = %s and r.predicate = 'family_of' and r.derived_by = 'genealogy' and r.status = 'derived'
          and o.status <> 'merged' and (%s::uuid is null or o.entity_id = %s::uuid)
        order by coalesce((r.attributes->>'generation')::int, 0) desc, o.attributes->'genealogy'->>'born' limit %s""",
        (entity_id, only, only, limit)).fetchall()
    return [{**{k: r[k] for k in ("id", "name", "kin", "generation", "branch")},
             **{k: (r["g"] or {}).get(k) for k in ("sex", "born", "birth_place", "died")}} for r in rows]


KIN_RANK = ["mère", "père", "sœur", "frère", "fille", "fils", "grand-mère", "grand-père", "tante", "oncle", "cousine germaine",
            "cousin germain", "nièce", "neveu", "arrière-grand", "grand-tante", "grand-oncle", "cousin"]
MOIS_NUM = {m: i for i, m in enumerate(["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
                                         "octobre", "novembre", "décembre"], 1)}


def kin_rank(kin: str | None) -> int:
    """Closer kin first (parents, siblings, grandparents, aunts and uncles, first cousins…), in-laws and distant last."""
    k = (kin or "").lower()
    if "alliance" in k or "conjoint" in k:
        return 90
    if " d'un " in k or k.count("arrière-") > 1:            # a cousin of an ancestor, a great-great-… ancestor
        return 45
    return next((i for i, w in enumerate(KIN_RANK) if k.startswith(w)), 50)


def day_month(s) -> tuple[int, int, int | None] | None:
    """(day, month, year) of « 12 mars 1962 », « 1962-03-12 » or a contact card {day, month, year}; None when only a
    year (or nothing) is known."""
    import re as _re
    if isinstance(s, dict):
        return (int(s["day"]), int(s["month"]), s.get("year")) if s.get("day") and s.get("month") else None
    s = str(s or "")
    m = _re.search(r"(\d{4})-(\d\d)-(\d\d)", s)
    if m:
        return int(m[3]), int(m[2]), int(m[1])
    m = _re.search(r"(\d{1,2})(?:er)?\s+([a-zéû]+)(?:\s+(\d{4}))?", s.lower())
    if m and m[2] in MOIS_NUM:
        return int(m[1]), MOIS_NUM[m[2]], int(m[3]) if m[3] else None
    return None


def upcoming_birthdays(conn, days: int = 60, today=None) -> list[dict]:
    """Birthdays in the next `days` days of living people Monsieur knows: his address books (attributes.contact) and
    his family tree (attributes.genealogy, deceased left out). {id, name, day, month, age, in_days, kin, source}."""
    from datetime import date as _date
    today = today or _date.today()
    out = []
    for r in conn.execute("""select e.entity_id::text id, e.canonical_name name, e.attributes->'contact'->'birthday' cb,
                                    e.attributes->'genealogy' g
                             from core.entities e where e.status <> 'merged' and e.entity_type = 'person'
                               and not coalesce((e.attributes->>'is_self')::boolean, false)
                               and (e.attributes->'contact' ? 'birthday' or e.attributes->'genealogy' ? 'born')""").fetchall():
        g = r["g"] or {}
        if g.get("died"):
            continue
        dm = day_month(r["cb"]) or day_month(g.get("born"))
        if not dm:
            continue
        d, m, y = dm
        try:
            nxt = _date(today.year, m, d)
            if nxt < today:
                nxt = _date(today.year + 1, m, d)
        except ValueError:                                     # 29 February
            continue
        n = (nxt - today).days
        if n <= days and not (y and today.year - y > 105):
            out.append({"id": r["id"], "name": r["name"], "day": d, "month": m, "in_days": n,
                        "age": nxt.year - y if y else None, "kin": g.get("kin_to_owner"),
                        "source": "carnet d'adresses" if r["cb"] else "arbre généalogique"})
    return sorted(out, key=lambda x: x["in_days"])


def kin_line(f: dict) -> str:
    """« mère : Anne Martin (née 12 mars 1962, Lyon) »."""
    life = ", ".join(x for x in (f"{'née' if f.get('sex') == 'F' else 'né'} {f['born']}" if f.get("born") else None,
                                   f.get("birth_place"), f"décès {f['died']}" if f.get("died") else None) if x)
    from .kinship import said
    return f"{said(f['kin'])} : {f['name']}" + (f" ({life})" if life else "")


def related_names(conn, entity_id: str, types: tuple | None = None, limit: int = 3) -> list[str]:
    return list(dict.fromkeys(r["name"] for r in related(conn, entity_id, types=types)))[:limit]


def about_thread(conn, source: str, thread_id: str, *, since=None, until=None, least: int = 2) -> dict | None:
    """The project a conversation is mostly about, by its own knowledge (about, not merely citing; never the umbrella
    project): {id, name, n} or None. What a session works on is read from what it taught, not decided a second time."""
    return conn.execute("""
        select e.entity_id::text id, e.canonical_name name, count(*) n
        from core.derived_items d, unnest(d.subject_entity_ids) s join core.entities e on e.entity_id = s
        where d.derived_by = 'l3.extract' and d.generation = 'g1' and d.kind <> 'summary' and d.status <> 'retracted'
          and d.source_refs->>'thread' = %s and d.source_refs->>'source' = %s
          and (%s::timestamptz is null or coalesce(d.valid_from, d.created_at) >= %s)
          and (%s::timestamptz is null or coalesce(d.valid_from, d.created_at) < %s)
          and not coalesce(d.attributes->'mentions' ? s::text, false)
          and e.entity_type = 'project' and e.status = 'active' and coalesce(e.attributes->>'kind', '') <> 'umbrella'
        group by 1, 2 having count(*) >= %s order by 3 desc limit 1""",
        (thread_id, source, since, since, until, until, least)).fetchone()


def threads_about(conn, entity_id: str, window: timedelta, limit: int = 4) -> list[tuple[str, str]]:
    """The conversations that taught the most about it lately."""
    return [(r["s"], r["t"]) for r in conn.execute("""
        select source_refs->>'source' s, source_refs->>'thread' t, count(*) n from core.derived_items
        where subject_entity_ids @> array[%s::uuid] and generation = 'g1' and derived_by = 'l3.extract' and kind <> 'summary'
          and coalesce(valid_from, created_at) > now() - %s and not coalesce(attributes->'mentions' ? %s, false)
          and source_refs->>'thread' is not null
        group by 1, 2 having count(*) >= 2 order by max(created_at) desc limit %s""", (entity_id, window, entity_id, limit))]


def _ts(s):
    return datetime.fromisoformat(s) if isinstance(s, str) else s
