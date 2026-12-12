"""Two entries of the same full name on two accounts (entities.hypotheses, `name_match`): a name alone is no proof.

What else is known of each is compared (07/12/2026, Monsieur: « exploite les autres indices déjà disponibles — entourage,
conversations, parcours, documents, lieux et identités — avant de considérer qu'un nom identique constitue la seule preuve
exploitable. Ne fusionne pas les identités ambiguës. »):
- deterministic first: the entourage they share (a third person, place or group, never the owner);
- then, when both are known by something, the routine subscription model reads their facts and entourage side by side,
  once for those exact inputs (processing.decide_once), and must cite the facts it relies on.
Outcome: merged (entities.merge, one reversible group) only on at least two precise converging facts, cited on both
sides, and no incompatibility; the proposal is set aside (rejected, reversible) only on a cited incompatibility; anything
else stays a hypothesis. A pair whose only clue is the name is not asked about. Re-examined when what is known of one of
them changes (assimilation `registry.hypotheses`, queued by the understanding write)."""
from __future__ import annotations

import json
import re

from .db import connection

PROCESSOR = "registry.hypotheses"
VERSION = "hypotheses-1"
FACTS = 30
ENTOURAGE = 30

PROMPT = """Tu compares deux fiches qui portent le même nom complet, venues de comptes différents de la mémoire de Monsieur.
Le nom identique n'est PAS une preuve : beaucoup de gens partagent un nom, et une même famille partage souvent un nom.
Décide seulement à partir des faits et de l'entourage fournis.

Réponds en JSON :
{"verdict": "même personne" | "deux personnes" | "indéterminé",
 "concordances": [{"a": "<id d'un fait ou entourage de A>", "b": "<id de B>", "pourquoi": "<en quoi ils désignent la même personne>"}],
 "incompatibilites": [{"a": "<id A>", "b": "<id B>", "pourquoi": "<pourquoi ils ne peuvent pas être vrais d'une même personne>"}],
 "raison": "<une phrase>"}

Règles :
- Une concordance est un fait précis et identifiant partagé : même date de naissance, même employeur à la même époque, même
  ville et même métier, même parent ou conjoint nommé, même événement vécu, même adresse… Pas un trait banal (« aime le sport »,
  « vit en France », « parle français »), ni le nom lui-même.
- Une incompatibilité est une contradiction qui ne peut pas s'expliquer par le temps qui passe : âges incompatibles, deux
  parents différents nommés pour le même lien, l'une est l'enfant de l'autre, deux personnes présentes ensemble…
  Un déménagement ou un changement de travail n'est pas une incompatibilité.
- « même personne » exige au moins deux concordances précises et aucune incompatibilité ; « deux personnes » exige au
  moins une incompatibilité. Dans le doute : « indéterminé ».
- Cite uniquement des identifiants présents dans les données."""


def pairs(conn, entity: str | None = None) -> list[tuple[str, str]]:
    rows = conn.execute("""
        select distinct least(a.entity_id, p.entity_id)::text x, greatest(a.entity_id, p.entity_id)::text y
        from core.identity_links p
        join core.identity_links a on a.identity_id = p.identity_id and a.status = 'confirmed' and a.entity_id <> p.entity_id
        join core.entities ea on ea.entity_id = a.entity_id and ea.status not in ('merged', 'retracted')
        join core.entities eb on eb.entity_id = p.entity_id and eb.status not in ('merged', 'retracted')
        where p.status = 'proposed' and p.method = 'name_match'
          and (%(e)s::uuid is null or %(e)s::uuid in (a.entity_id, p.entity_id))""", {"e": entity}).fetchall()
    return [(r["x"], r["y"]) for r in rows]


def known(conn, entity: str, owner: str | None, readable: list[str], tag: str) -> dict:
    """What is known of an entry: its facts (live knowledge about it) and its entourage (relations to others than the
    owner), each with a short id the model cites."""
    facts = [{"id": f"{tag}f{i}", "item": r["id"], "kind": r["kind"], "date": r["at"], "cls": r["cls"],
              "texte": " ".join(str(r["t"]).split())[:500]}
             for i, r in enumerate(conn.execute("""
                 select item_id::text id, kind, to_char(coalesce(valid_from, created_at), 'YYYY-MM-DD') at,
                        content t, privacy_class cls
                 from core.derived_items
                 where %s = any(subject_entity_ids) and status in ('derived', 'verified', 'legacy_derived')
                   and coalesce((attributes->>'contested')::boolean, false) = false and privacy_class = any(%s)
                 order by coalesce(valid_from, created_at) desc limit %s""", (entity, readable, FACTS)).fetchall())]
    ent = [{"id": f"{tag}e{i}", "lien": r["p"], "sens": r["dir"], "autre": r["n"], "type": r["t"]}
           for i, r in enumerate(conn.execute("""
               select r.predicate p, case when r.subject_id = %(e)s then 'vers' else 'depuis' end dir, o.canonical_name n,
                      o.entity_type t, o.entity_id::text o
               from core.relationships r
               join core.entities o on o.entity_id = case when r.subject_id = %(e)s then r.object_id else r.subject_id end
               where (r.subject_id = %(e)s or r.object_id = %(e)s) and r.status not in ('retracted', 'superseded')
                 and o.entity_id is distinct from %(o)s::uuid and r.privacy_class = any(%(c)s)
               order by r.valid_from desc nulls last limit %(n)s""",
               {"e": entity, "o": owner, "c": readable, "n": ENTOURAGE}).fetchall())]
    others = {r["o"] for r in conn.execute("""
        select case when subject_id = %(e)s then object_id else subject_id end::text o from core.relationships
        where (subject_id = %(e)s or object_id = %(e)s) and status not in ('retracted', 'superseded')""", {"e": entity})}
    nets = sorted({f"{r['source']}:{(r['account'] or '').split('.')[0]}" for r in conn.execute("""
        select s.source, s.account from core.identity_links l join core.source_identities s using (identity_id)
        where l.entity_id = %s and l.status = 'confirmed'""", (entity,))})
    return {"facts": facts, "entourage": ent, "others": others - {owner, entity}, "networks": nets}


def _ask(a: dict, b: dict, name: str, cls: str, chat=None) -> dict:
    from . import llm, processing, understanding
    data = {"nom": name,
            "A": {"comptes": a["networks"], "faits": [{k: f[k] for k in ("id", "kind", "date", "texte")} for f in a["facts"]],
                  "entourage": a["entourage"]},
            "B": {"comptes": b["networks"], "faits": [{k: f[k] for k in ("id", "kind", "date", "texte")} for f in b["facts"]],
                  "entourage": b["entourage"]}}

    def call():
        route = {"poste": "memory_extraction"} if chat else understanding.routine_route()   # subscription only
        out = (chat or llm.chat)([{"role": "system", "content": PROMPT},
                                  {"role": "user", "content": json.dumps(data, ensure_ascii=False)}], **route,
                                 processor=PROCESSOR, privacy_class=cls, budget="recurring", purpose="identity hypothesis",
                                 response_format={"type": "json_object"}, max_tokens=3000, timeout=300)
        raw = re.sub(r"^```(json)?|```$", "", (out.get("content") or "").strip())
        return json.loads(raw), out.get("model")
    got, _ = processing.decide_once(PROCESSOR, VERSION, data, call, privacy_class=cls, input_key="identity")
    return got if isinstance(got, dict) else {}


def _valid(rows, ida: set, idb: set) -> list[dict]:
    return [r for r in rows or [] if isinstance(r, dict) and r.get("a") in ida and r.get("b") in idb]


def weigh(entity: str | None = None, *, chat=None, apply: bool = True, tag: str | None = None) -> dict:
    """Each name-only pair (involving `entity`, or all): merged, set aside or kept, from what else is known."""
    from . import entities, privacy
    out = {"pairs": 0, "name_only": 0, "asked": 0, "merged": 0, "set_aside": 0, "kept": 0, "shared_entourage": 0}
    readable = privacy.allowed_classes("cloud_allowed")
    with connection() as conn:
        owner = entities.owner_id(conn)
        todo = pairs(conn, entity)
    out["pairs"] = len(todo)
    for x, y in todo:
        with connection() as conn:
            ex = {r["id"]: dict(r) for r in conn.execute("""
                select entity_id::text id, canonical_name, entity_type, kardex_contact_id, attributes, status
                from core.entities where entity_id = any(%s::uuid[])""", ([x, y],))}
            if len(ex) < 2 or any(e["status"] in ("merged", "retracted") for e in ex.values()):
                continue
            a, b = known(conn, x, owner, readable, "A"), known(conn, y, owner, readable, "B")
        shared = a["others"] & b["others"]
        out["shared_entourage"] += bool(shared)
        if not (a["facts"] or a["entourage"]) or not (b["facts"] or b["entourage"]):
            out["name_only"] += 1                 # nothing but the name on one side: never asked, waits for evidence
            continue
        cls = privacy.strictest(*{f["cls"] for f in a["facts"] + b["facts"]} or {"cloud_allowed"})
        verdict = _ask(a, b, ex[x]["canonical_name"], cls, chat)
        out["asked"] += 1
        ida = {f["id"] for f in a["facts"]} | {e["id"] for e in a["entourage"]}
        idb = {f["id"] for f in b["facts"]} | {e["id"] for e in b["entourage"]}
        agree, clash = _valid(verdict.get("concordances"), ida, idb), _valid(verdict.get("incompatibilites"), ida, idb)
        same = verdict.get("verdict") == "même personne" and len(agree) >= 2 and not clash
        apart = verdict.get("verdict") == "deux personnes" and clash
        if not apply or not (same or apart):
            out["kept"] += 1
            continue
        with connection() as conn:
            if same and entities.conflict(ex[x], ex[y], [], []) is None:
                ids = {e: conn.execute("select count(*) n from core.identity_links where entity_id = %s and status = 'confirmed'",
                                       (e,)).fetchone()["n"] for e in (x, y)}
                keep, drop = sorted((x, y), key=lambda e: (ex[e]["kardex_contact_id"] is not None, ids[e]), reverse=True)
                why = "; ".join(str(c.get("pourquoi", ""))[:160] for c in agree[:4])
                entities.merge(conn, keep, drop, by="model:identity_clues", reason=f"même nom et {len(agree)} faits concordants : {why}",
                               tag=tag)
                out["merged"] += 1
            elif apart:
                g = entities.gate(conn, tag)
                why = "; ".join(str(c.get("pourquoi", ""))[:160] for c in clash[:3])
                for r in conn.execute("""select p.identity_id::text i, p.entity_id::text e from core.identity_links p
                                         where p.status = 'proposed' and p.method = 'name_match'
                                           and p.entity_id = any(%s::uuid[]) and exists (select 1 from core.identity_links c
                                             where c.identity_id = p.identity_id and c.status = 'confirmed'
                                               and c.entity_id = any(%s::uuid[]))""", ([x, y], [x, y])).fetchall():
                    g.identify(r["i"], [{**l, "status": "rejected", "provenance": {**(l.get("provenance") or {}), "why": why}}
                                        if l["entity_id"] == r["e"] and l["status"] == "proposed" else l for l in g.links(r["i"])],
                               key=f"apart:{r['i']}:{r['e']}", verdict="rejected", decided_by="model:identity_clues", reason=why)
                out["set_aside"] += 1
            else:
                out["kept"] += 1
    if apply and out["merged"]:
        entities.changed()
    return out


def note(conn, entity: str) -> None:
    """Something new is known of `entity`: if it is one side of a name-only pair, the pair is weighed again."""
    if conn.execute("""select 1 from core.identity_links p join core.identity_links a on a.identity_id = p.identity_id
                       and a.status = 'confirmed' and a.entity_id <> p.entity_id
                       where p.status = 'proposed' and p.method = 'name_match' and %s::uuid in (a.entity_id, p.entity_id)
                       limit 1""", (entity,)).fetchone():
        from . import processing
        processing.mark(conn, PROCESSOR, entity, reason="known", settle=600, max_wait=6 * 3600)
