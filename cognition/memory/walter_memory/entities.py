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
from datetime import datetime, timezone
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
                   coalesce(attributes->>'author', 'human') author from core.source_identities order by first_seen""")]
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
        by_id = {i["identity_id"]: i for i in ids}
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
            twin = conn.execute(f"""select relationship_id::text id, source_event_ids::text[] ev, valid_from from core.relationships
                                    where {col} = %s and {other} = %s and predicate = %s
                                      and derived_by is not distinct from %s and generation is not distinct from %s""",
                                (keep, r["o"], r["predicate"], r["derived_by"], r["generation"])).fetchone()
            if twin:
                g.alter("relationships", twin["id"], {"source_event_ids": sorted({*twin["ev"], *r["ev"]}),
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
known as (       -- whom or what current knowledge says something about (said or extracted, not a computed flow)
    select distinct s id from core.derived_items d, unnest(d.subject_entity_ids) s
    where d.generation = 'g1' and d.derived_by = 'l3.extract' and d.kind <> 'summary'
      and d.status in ('derived', 'verified', 'contested') and coalesce(d.attributes->>'named_only', 'false') <> 'true'),
related as (select object_id id from core.relationships where status in ('derived', 'confirmed') and derived_by = 'entities.stated'
            union select subject_id from core.relationships where status in ('derived', 'confirmed') and derived_by = 'entities.stated'),
spoke as (       -- the groups the owner writes in
    select distinct e.entity_id id from core.entities e join core.events ev on ev.thread_id = e.attributes->>'thread_id'
      and ev.source = 'beeper' and ev.event_type = 'message.sent' where e.entity_type = 'group'),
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
    when e.attributes->'qualification'->>'nature' in ('topic', 'none') then null
    when e.entity_id in (select id from known) or e.attributes ? 'path' or e.attributes ? 'module' then 'connaissances'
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
NATURES = {"project_owner": ("project", "personal"), "project_client": ("project", "client"), "idea": ("project", "idea"),
           "abandoned": ("project", "abandoned"), "external": ("project", "external"), "component": ("component", "component"),
           "tool": ("tool", "tool"), "service": ("service", "service"), "organization": ("organization", "organization"),
           "person": ("person", "person"), "place": ("place", "place"), "topic": ("topic", "topic")}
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
            done.append((r, "component" if a["kind"] == "walter_module" else "project_owner", 1.0, "deterministic:walter_module"))
        elif a.get("path"):
            done.append((r, "project_owner" if a.get("client") in (None, r["canonical_name"], "walter", "lucas", "perso")
                         else "project_client", 0.7, "deterministic:projects_folder"))
        elif r["ev"]["n"]:
            todo.append(r)
    out["rules"] = len(done)
    q = _question("entity_nature")
    for b in range(0, len(todo), QUALIFY_BATCH):
        part = todo[b:b + QUALIFY_BATCH]
        state = {"entities": {f"e{i + 1}": {"names": [r["canonical_name"], *[x for x in (r["aliases"] or [])[:4]]],
                                            "knowledge_items": r["ev"]["n"], "latest": r["ev"]["lines"]} for i, r in enumerate(part)}}
        questions = {f"e{i + 1}": {"type": "choice", "criteria": q["criteria"],
                                   "instructions": f"{q['instructions']} Entity e{i + 1}."} for i in range(len(part))}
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
            o = got.get(f"e{i + 1}") or {}
            if o.get("choice") in NATURES and (o.get("confidence") or 0) >= 0.5:
                done.append((r, o["choice"], o["confidence"], "decision:memory.reconcile"))
                out["decided"] += 1
            else:
                out["unsure"] += 1
                done.append((r, None, o.get("confidence") or 0, "decision:memory.reconcile"))
    with connection() as conn:
        g = gate(conn, tag)
        for r, nature, conf, by in done:
            out["natures"][nature or "unsure"] = out["natures"].get(nature or "unsure", 0) + 1
            out["done"].append({"id": r["id"], "name": r["canonical_name"], "nature": nature, "confidence": conf, "n": r["ev"]["n"]})
            if not apply:
                continue
            etype, sub = NATURES.get(nature, (r["entity_type"], "unsure"))
            if etype in ("person", "place", "service"):
                etype = r["entity_type"]           # its accounts or stays make a person, a place or a service: a name
                                                   # alone says the nature, it does not build the entity
            attrs = {**(r["attributes"] or {}), "qualification": {"nature": sub, "by": by, "confidence": round(conf, 2),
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
COMMON_ALIASES = {"llm", "ops", "bus", "lab", "logs", "soul", "core", "arena", "memory", "backup", "browse", "skills",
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


def anchors(text: str) -> list[dict]:
    """The owner's projects and organisations a message names (whole words, distinctive aliases of 3+ chars), one
    per entity. Deterministic and local, no model: walter-context uses it so a named project always reaches the
    owner's memory, whatever a decision model guessed (« Le site EDGEWISE, c'est où ? » planned as a web question,
    07/11). Names only, never content."""
    from . import resolve
    n = f" {norm(_NOT_MENTIONS.sub(' ', text or ''))} "
    out, seen = [], set()
    for a, eid, etype in resolve.project_names():
        if eid in seen or etype == "tool" or not resolve.get(eid)["active"] or len(a) < 3 or a in COMMON_ALIASES:
            continue
        if _alias_rx(a).search(n):
            seen.add(eid)
            out.append({"alias": a, "entity_id": eid, "type": etype})
    return out


def resolve_person(name: str) -> str | None:
    from . import resolve
    rows = resolve.find(name, ("person",), first=False)
    return rows[0]["id"] if len(rows) == 1 else None      # ambiguous: no link (a wrong link is worse)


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
                        changed()
                elif kind == "person":
                    eid = resolve_person(name)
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
