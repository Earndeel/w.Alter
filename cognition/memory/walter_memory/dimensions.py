"""Dimensions of understanding: a common base, an organic hierarchy (07/12/2026).

Monsieur (« Dimensions et sous-dimensions ») : the 22 dimensions are a common base, not a limit; the hierarchy is organic,
extensible and of any depth; a free dimension is tied to the existing ones when it is relevant (« jeux vidéo » →
préférences, activités, possessions); knowledge is found and grouped directly by dimension and sub-dimension, attached to
several without being duplicated; no costly campaign to reclassify the past.

- The registry is `views.dimension` (migration 049): the base, plus every aspect name the understandings already use, each
  free one tied to its parents (several, any depth) or recorded as another name of one (same_as).
- A free name is tied once, by the routine understanding's subscription model, reading the names only (never the
  knowledge), in batches, memoized (processing.decide_once): never asked twice. Until then it is a root of its own.
- Knowledge is attached through what already exists, read when asked (nothing copied): the understanding points that name
  a dimension (their proofs), the in-depth aspects (entity:<x>/<aspect>), and the kinds that belong to a dimension by
  nature (a bank month → finances, a visit → géographie et mobilité). A point never understood stays findable by search.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

from .db import connection

log = logging.getLogger("walter.dimensions")

PROCESSOR = "memory.dimensions"
VERSION = "dimensions-3"            # 2: person or subject (07/12/2026); 3: each name with where it is used (08/12/2026)
BATCH = 60                          # names per model call (each with up to three uses in context)

BASE = ("identité", "biographie et parcours", "famille", "entourage", "géographie et mobilité", "formation", "profession",
        "compétences", "personnalité et comportements", "fonctionnement cognitif", "vie émotionnelle",
        "valeurs et convictions", "aspirations et motivations", "préférences et centres d'intérêt",
        "mode de vie et habitudes", "santé", "finances", "patrimoine et possessions", "communication",
        "projets et engagements", "caractéristiques physiques", "apparence et style")
# kinds whose every item belongs to a dimension by nature (SQL LIKE patterns): deterministic, no model
KINDS = {"finances": ["finance\\_%"], "géographie et mobilité": ["visit"],
         "préférences et centres d'intérêt": ["preference"], "projets et engagements": ["commitment"]}
# relation predicates whose cited knowledge belongs to a dimension (the inventory's objects, 04/12/2026)
PREDICATES = {"patrimoine et possessions": ["owns", "wants"], "famille": ["family_of"]}
PREDICATE_OBJECTS = {"patrimoine et possessions": "object", "famille": "person"}   # the other side of those relations
SEP = " › "


def norm(name: str | None) -> str:
    """The registry's spelling of an aspect name (the understanding's aspect_of, lower-cased)."""
    from .understanding import aspect_of
    return " ".join(str(aspect_of(name) or "").split()).strip().lower()


# the aspect names the current understandings use: their points' aspects and their in-depth aspects (entity:<x>/<aspect>)
_NAMES = """
    with cur as (select distinct on (ve.view_key) ve.view_key, ve.source_refs, v.privacy_class
                 from views.version ve join views.view v on v.view_key = ve.view_key and v.status = 'active'
                 where ve.depth = 'overview' and ve.source_refs ? 'points' order by ve.view_key, ve.version desc)
    select p->>'aspect' name, privacy_class cls from cur, jsonb_array_elements(cur.source_refs->'points') p
    where coalesce(btrim(p->>'aspect'), '') <> ''
    union all
    select split_part(view_key, '/', 2), privacy_class from views.view
    where status = 'active' and view_key like 'entity:%%/%%'"""


# what a name is used for: a person (her portrait, a relation, the owner's preferences, habits, decisions…) or a subject
# (a project, a software, a service, an organisation, a place)
SUBJECT_KINDS = ("project", "service", "organization", "place", "group", "subject")
_USES = """
    with cur as (select distinct on (ve.view_key) ve.view_key, ve.source_refs, v.kind
                 from views.version ve join views.view v on v.view_key = ve.view_key and v.status = 'active'
                 where ve.depth = 'overview' and ve.source_refs ? 'points' order by ve.view_key, ve.version desc)
    select p->>'aspect' name, cur.kind from cur, jsonb_array_elements(cur.source_refs->'points') p
    where coalesce(btrim(p->>'aspect'), '') <> ''
    union all
    select split_part(view_key, '/', 2), kind from views.view where status = 'active' and view_key like 'entity:%%/%%'"""


def uses(conn) -> dict[str, str]:
    """name → « personne », « sujet » or « les deux », from the views that name it."""
    seen: dict[str, set] = {}
    for r in conn.execute(_USES):
        seen.setdefault(norm(r["name"]), set()).add("sujet" if r["kind"] in SUBJECT_KINDS else "personne")
    return {n: "les deux" if len(s) > 1 else next(iter(s)) for n, s in seen.items()}


_CONTEXTS = """
    with cur as (select distinct on (ve.view_key) ve.view_key, ve.source_refs, v.kind, v.title
                 from views.version ve join views.view v on v.view_key = ve.view_key and v.status = 'active'
                 where ve.depth = 'overview' and ve.source_refs ? 'points' order by ve.view_key, ve.version desc)
    select lower(btrim(coalesce(nullif(p->>'aspect', ''), split_part(cur.view_key, '/', 2)))) name, cur.kind, cur.title,
           left(p->>'text', 160) example
    from cur, jsonb_array_elements(cur.source_refs->'points') p
    where lower(btrim(coalesce(nullif(p->>'aspect', ''), split_part(cur.view_key, '/', 2)))) = any(%s)"""


def contexts(conn, names: list[str], per: int = 3) -> dict[str, list[dict]]:
    """name → up to `per` uses: the nature and name of the entity whose understanding uses it, and what is said there
    (08/12/2026, Monsieur: « Une dimension doit être comprise dans son contexte »)."""
    out: dict[str, list[dict]] = {}
    seen: dict[str, set] = {}
    for r in conn.execute(_CONTEXTS, (list(names),)):
        n = norm(r["name"])
        k = (r["kind"], r["title"])
        if len(out.get(n, [])) >= per or k in seen.setdefault(n, set()):
            continue
        seen[n].add(k)
        out.setdefault(n, []).append({"nature": NATURE.get(r["kind"], r["kind"] or "?"), "entité": r["title"],
                                      "exemple": " ".join((r["example"] or "").split())})
    return out


NATURE = {"person": "personne", "project": "projet", "service": "service", "organization": "organisation", "place": "lieu",
          "group": "groupe"}


def used_by(conn, ent: str | None, owner: str | None) -> set[str]:
    """The aspect names the understandings of one entity use (the owner: his portrait, facets and owner views)."""
    if not ent:
        return set()
    like = "entity:owner%" if ent == "owner" else f"entity:{ent}%"
    rows = conn.execute("""
        with cur as (select distinct on (ve.view_key) ve.view_key, ve.source_refs
                     from views.version ve join views.view v on v.view_key = ve.view_key and v.status = 'active'
                     where ve.depth = 'overview' and ve.source_refs ? 'points' and v.view_key like %s
                     order by ve.view_key, ve.version desc)
        select coalesce(nullif(p->>'aspect', ''), split_part(cur.view_key, '/', 2)) name
        from cur, jsonb_array_elements(cur.source_refs->'points') p""", (like,)).fetchall()
    return {norm(r["name"]) for r in rows if r["name"]}


def note(conn, names) -> int:
    """Record the aspect names not known yet (free, untied) and queue their tying. → how many were new."""
    seen, n = set(), 0
    for raw in names or []:
        k = norm(raw)
        if not k or k in seen:
            continue
        seen.add(k)
        n += conn.execute("""insert into views.dimension (name, label, origin) values (%s, %s, 'free')
                             on conflict (name) do nothing""", (k, " ".join(str(raw).split()))).rowcount
    if n:
        from . import processing
        processing.mark(conn, "dimensions.attach", "pending", reason="new", settle=900, max_wait=6 * 3600)
    return n


def sync() -> dict:
    """The base (with its kinds), the owner's equivalences (05/12/2026) and every aspect name in use. Idempotent."""
    from .understanding import ASPECT_ALIASES
    with connection() as conn:
        for name in BASE:
            conn.execute("""insert into views.dimension (name, label, origin, kinds, predicates, attached_by, attached_at)
                            values (%s, %s, 'base', %s, %s, 'base', now())
                            on conflict (name) do update set origin = 'base', kinds = excluded.kinds, predicates = excluded.predicates,
                              attached_by = coalesce(views.dimension.attached_by, 'base')""",
                         (name, name, KINDS.get(name, []), PREDICATES.get(name, [])))
        for alias, target in ASPECT_ALIASES.items():          # « réconcilie les dimensions réellement redondantes »
            t = norm(target)
            conn.execute("insert into views.dimension (name, label, origin) values (%s, %s, 'free') on conflict do nothing", (t, target))
            conn.execute("""insert into views.dimension (name, label, origin, same_as, attached_by, attached_at)
                            values (%s, %s, 'free', %s, 'owner', now())
                            on conflict (name) do update set same_as = excluded.same_as, attached_by = 'owner',
                              attached_at = coalesce(views.dimension.attached_at, now())
                            where views.dimension.attached_by is distinct from 'owner'""", (alias.lower(), alias, t))
        new = note(conn, [r["name"] for r in conn.execute(_NAMES)])
        n = conn.execute("select count(*) n, count(*) filter (where attached_by is null) pending from views.dimension").fetchone()
    return {"new": new, "dimensions": n["n"], "pending": n["pending"]}


def graph(conn) -> dict[str, dict]:
    return {r["name"]: r for r in conn.execute(
        "select name, label, parents, same_as, kinds, predicates, origin, attached_by from views.dimension")}


def resolve(g: dict, name: str) -> str:
    seen = set()
    while name in g and g[name]["same_as"] and name not in seen:
        seen.add(name)
        name = g[name]["same_as"]
    return name


def ancestors(g: dict, name: str) -> set[str]:
    out, todo = set(), [resolve(g, name)]
    while todo:
        x = todo.pop()
        for p in (g.get(x) or {}).get("parents") or []:
            p = resolve(g, p)
            if p not in out:
                out.add(p)
                todo.append(p)
    return out


def nearest_base(g: dict, name: str) -> set[str]:
    """The base dimension(s) closest above a name (fewest steps), not every one it reaches far up: « patrimoine » reads
    « patrimoine et possessions », not the geography an intermediate « ancrage et patrimoine » also leads to."""
    level, seen = {resolve(g, name)}, set()
    while level:
        found = {x for x in level if (g.get(x) or {}).get("origin") == "base"}
        if found:
            return found
        seen |= level
        level = {resolve(g, p) for x in level for p in (g.get(x) or {}).get("parents") or []} - seen
    return set()


def descendants(g: dict, name: str) -> set[str]:
    """The dimension, everything that details it (any depth), and every other name of these."""
    root = resolve(g, name)
    kids: dict[str, set] = {}
    for n, r in g.items():
        for p in r["parents"] or []:
            kids.setdefault(resolve(g, p), set()).add(resolve(g, n))
    out, todo = {root}, [root]
    while todo:
        for k in kids.get(todo.pop(), ()):
            if k not in out:
                out.add(k)
                todo.append(k)
    return out | {n for n in g if resolve(g, n) in out}


def paths(g: dict, name: str, limit: int = 3) -> list[str]:
    """« préférences et centres d'intérêt › jeux vidéo »: one line per way up to a root (several parents, several lines)."""
    name = resolve(g, name)
    out = []

    def up(x, trail):
        ps = [resolve(g, p) for p in (g.get(x) or {}).get("parents") or [] if resolve(g, p) not in trail]
        if not ps:
            out.append(SEP.join(reversed([*trail, x])))
            return
        for p in ps:
            if len(out) < limit:
                up(p, [*trail, x])
    up(name, [])
    return out


# ── tying the free names ───────────────────────────────────────────────────────────────────────────────────────────────
PROMPT = """Tu ranges des noms de dimensions de compréhension (des aspects d'une personne, d'une relation ou d'un sujet) dans une
hiérarchie ouverte. Chaque nom « à ranger » vient avec où il est employé : la nature de l'entité (personne, projet, service,
organisation, lieu), son nom, et un exemple de ce qui y est dit. Comprends le nom DANS ce contexte avant de le ranger : un
même mot n'a pas le même sens partout. L'identité d'une marque ou d'un produit n'est pas l'identité d'une personne ; la
fidélité visuelle d'un rendu ou d'une génération d'image n'est pas un trait de personnalité ; les bandes-annonces d'une
application ne sont pas la communication de quelqu'un ; le litige d'une autre personne est un aspect de SA vie, pas de celle
du propriétaire. Pour chaque nom, réponds :
- "same_as" : le nom connu qu'il désigne exactement dans ce contexte (synonyme réel, même périmètre), sinon null ;
- "parents" : le ou les noms connus qu'il précise vraiment dans ce contexte, du plus précis au plus général ; plusieurs quand
  il relève vraiment de plusieurs ; aucun quand aucun ne convient. Les dimensions de la base commune (celles d'une personne :
  identité, famille, personnalité et comportements, communication, apparence et style…) ne reçoivent que ce qui décrit la vie
  d'une personne ; un aspect d'un projet, d'un logiciel, d'un service ou d'une marque va sous un autre nom de sujet ou reste
  une racine. Un nom qui désigne un seul épisode ou nomme une personne précise (« divorce et litige avec X ») est un sujet
  particulier : rattache-le à l'aspect général qu'il illustre pour l'entité concernée, jamais plus haut que nécessaire.
Ne force aucun rattachement, n'invente aucun nom, ne rattache jamais un nom à lui-même. JSON seul :
{"dimensions": {"<nom à ranger>": {"same_as": null, "parents": ["..."]}}}"""


def _ask(names: dict, known: list[str], cls: str, chat=None) -> dict:
    from . import llm, processing, understanding
    text = json.dumps({"connus": known, "à ranger": names}, ensure_ascii=False)

    def call():
        route = {"poste": "memory_extraction"} if chat else understanding.routine_route()   # subscription only
        out = (chat or llm.chat)([{"role": "system", "content": PROMPT}, {"role": "user", "content": text}], **route,
                                 processor=PROCESSOR, privacy_class=cls, budget="recurring", purpose="dimensions attach",
                                 response_format={"type": "json_object"}, max_tokens=8000, timeout=300)
        raw = re.sub(r"^```(json)?|```$", "", (out.get("content") or "").strip())
        return json.loads(raw).get("dimensions") or {}, out.get("model")
    got, _ = processing.decide_once(PROCESSOR, VERSION, {"names": names, "known": known}, call, privacy_class=cls,
                                    input_key="dimensions")
    return got if isinstance(got, dict) else {}


def attach(*, chat=None, limit: int | None = None, again: bool = False, ledger: str | None = None) -> dict:
    """Tie the free names not tied yet: their parents or the name they are another name of. Unknown or circular answers are
    dropped (logged); a name with no fitting parent is a root of its own. quota.Waiting propagates (the key waits).
    again (08/12/2026, Monsieur: « Corrige les rattachements réellement erronés »): ask once more, in context, for every name
    the model tied before contexts were given; what changes is written to `ledger` (JSON lines: name, before, after).
    The owner's equivalences and the base are never asked again."""
    from . import privacy
    done = dropped = changed = 0
    asked: set[str] = set()
    while True:
        with connection() as conn:
            g = graph(conn)
            pending = [n for n, r in g.items() if n not in asked and
                       (r["attached_by"] is None or (again and r["attached_by"] == "model"))][:BATCH]
            asked |= set(pending)
            if limit is not None:
                pending = pending[:max(0, limit - done)]
            if not pending:
                break
            cls = conn.execute(f"select array_agg(distinct cls) c from ({_NAMES}) x where lower(btrim(name)) = any(%s)",
                               (pending,)).fetchone()["c"] or ["cloud_allowed"]
            used = uses(conn)
            ctx = contexts(conn, pending)
        known = sorted(n for n, r in g.items() if r["attached_by"] is not None and not r["same_as"])
        answer = {norm(k): v for k, v in _ask({n: {"nature": used.get(n, "personne"), "employé": ctx.get(n, [])} for n in pending},
                                              known, privacy.strictest(*cls), chat).items() if isinstance(v, dict)}
        with connection() as conn:
            g = graph(conn)
            for n in pending:
                a = answer.get(n) or {}
                same = norm(a.get("same_as")) or None
                if same and (same not in g or same == n or resolve(g, same) == n):
                    log.info("dimension %r: same_as %r dropped (unknown or itself)", n, same)
                    dropped, same = dropped + 1, None
                parents = []
                for p in a.get("parents") or [] if not same else []:
                    p = norm(p)
                    if p not in g or p == n or p in parents or n in ancestors(g, p) | {resolve(g, p)}:
                        log.info("dimension %r: parent %r dropped (unknown, itself or a cycle)", n, p)
                        dropped += 1
                        continue
                    parents.append(p)
                before = {"same_as": g[n]["same_as"], "parents": list(g[n]["parents"] or [])}
                if again and g[n]["attached_by"] == "model" and n not in answer:
                    continue                    # not answered: what it had stays
                r = conn.execute("""update views.dimension set same_as = %s, parents = %s, attached_by = 'model', attached_at = now()
                                    where name = %s and (attached_by is null or (%s and attached_by = 'model'))""",
                                 (same, parents, n, again)).rowcount
                if r and again and (before["same_as"] != same or sorted(before["parents"]) != sorted(parents)):
                    changed += 1
                    if ledger:
                        with open(ledger, "a") as f:
                            f.write(json.dumps({"name": n, "before": before, "after": {"same_as": same, "parents": parents},
                                                "at": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False) + "\n")
                g[n] = {**g[n], "same_as": same, "parents": parents, "attached_by": "model"}
                done += 1
        if limit is not None and done >= limit:
            break
    return {"attached": done, "dropped": dropped, **({"changed": changed} if again else {})}


# ── reading knowledge by dimension ─────────────────────────────────────────────────────────────────────────────────────
def _entity(conn, entity: str | None) -> str | None:
    if not entity:
        return None
    if entity == "owner":
        return "owner"
    if re.fullmatch(r"[0-9a-f-]{36}", entity):
        return entity
    from . import entities
    return entities.resolve_person(entity) or entities.resolve_project(entity)


def knowledge(name: str, *, entity: str | None = None, limit: int = 40) -> dict:
    """The knowledge of a dimension and of everything that details it, each item once with every dimension it is attached
    to. entity: 'owner', an id or a name (only what is about it). Cloud-safe classes only."""
    from . import entities, privacy
    readable = privacy.allowed_classes("cloud_allowed")
    with connection() as conn:
        g = graph(conn)
        k = resolve(g, norm(name))
        if k not in g:
            close = sorted(n for n in g if norm(name) in n or n in norm(name))[:10]
            return {"status": "unknown", "dimension": name, "close": close}
        names = descendants(g, k)
        if g[k].get("origin") == "base":   # 08/12/2026: a name belongs to the base dimension(s) it is closest to, not to every
            names = {n for n in names if n == k or k in nearest_base(g, n)}   # base a long chain of parents reaches
        ent = _entity(conn, entity)
        if entity and not ent:
            return {"status": "unknown_entity", "entity": entity}
        owner = entities.owner_id(conn)
        mine = used_by(conn, ent, owner)
        vfilter, vargs = "", []
        if ent == "owner":
            vfilter = " and (v.view_key like 'entity:owner%%' or %s = any(v.entity_ids))"
            vargs = [owner]
        elif ent:
            vfilter = " and (v.view_key like %s or %s = any(v.entity_ids))"
            vargs = [f"entity:{ent}%", ent]
        by_item: dict[str, set] = {}
        for r in conn.execute(f"""
                with cur as (select distinct on (ve.view_key) ve.view_key, ve.source_refs
                             from views.version ve join views.view v on v.view_key = ve.view_key and v.status = 'active'
                             where ve.depth = 'overview' and ve.source_refs ? 'points' and v.privacy_class = any(%s){vfilter}
                             order by ve.view_key, ve.version desc)
                select coalesce(nullif(btrim(p->>'aspect'), ''), nullif(split_part(cur.view_key, '/', 2), '')) aspect,
                       nullif(split_part(cur.view_key, '/', 2), '') facet, p->'items' items
                from cur, jsonb_array_elements(cur.source_refs->'points') p""", (readable, *vargs)):
            dims = {resolve(g, norm(x)) for x in (r["aspect"], r["facet"]) if x} & {resolve(g, n) for n in names}
            for d in dims:
                for i in r["items"] or []:
                    by_item.setdefault(i, set()).add(d)
        for i, ds in _structured(conn, g, names, ent, owner, readable, limit).items():
            by_item.setdefault(i, set()).update(ds)
        rows = conn.execute("""select item_id::text id, kind, content, coalesce(valid_from, created_at) at, valid_to, status,
                                      (attributes->'contested') = 'true'::jsonb contested
                               from core.derived_items where item_id = any(%s::uuid[]) and status in ('derived', 'verified')
                                 and privacy_class = any(%s)
                               order by coalesce(valid_from, created_at) desc""", (list(by_item), readable)).fetchall()
        from . import acquisition
        appui = acquisition.item_support(conn, [r["id"] for r in rows[:limit]])     # certainty from its proofs (07/12/2026)
        groups: dict[str, list] = {}
        for r in rows[:limit]:
            dims = sorted(by_item[r["id"]], key=lambda d: -len(ancestors(g, d)))       # the most precise first
            groups.setdefault(dims[0], []).append({
                "id": r["id"], "kind": r["kind"], "at": r["at"].date().isoformat(),
                "text": (r["content"] or "") if len(r["content"] or "") <= 400 else r["content"][:400] + " […]",
                **({"full_length": len(r["content"])} if len(r["content"] or "") > 400 else {}),   # cut said, never silent
                "appui": appui.get(r["id"]),
                **({"also": dims[1:]} if dims[1:] else {}),
                **({"until": r["valid_to"].date().isoformat()} if r["valid_to"] and r["valid_to"] < datetime.now(timezone.utc) else {}),
                **({"contested": True} if r["contested"] else {})})
        return {"status": "ok", "dimension": k, "paths": paths(g, k), "entity": entity, "total": len(rows),
                "shown": min(len(rows), limit),
                # 08/12/2026: an entity's own sub-dimensions (Elie's « identité bijoux » is not under his identity)
                "sub_dimensions": sorted(n for n in names if n != k and resolve(g, n) == n and (not ent or n in mine)),
                "groups": [{"dimension": d, "paths": paths(g, d), "items": its} for d, its in
                           sorted(groups.items(), key=lambda x: -len(x[1]))]}


def _structured(conn, g: dict, names, ent, owner, readable: list[str], limit: int) -> dict[str, set]:
    """{item id: dimensions} for what belongs to these dimensions by nature (kinds) or through the relations of their
    predicates (the evidence events those relations cite) — measures, records, inventory, family tree — as opposed to
    what an understanding named."""
    by_item: dict[str, set] = {}
    kinds = {resolve(g, n): g[n]["kinds"] for n in names if g[n]["kinds"]}
    for d, pats in kinds.items():
        efilter, eargs = "", []
        if ent == "owner":
            efilter = (" and (%s = any(subject_entity_ids) or derived_by like 'flows.%%'"     # his flows: his visits name the place
                       " or (coalesce(cardinality(subject_entity_ids), 0) = 0 and epistemic = 'stated_owner'))")
            eargs = [owner]
        elif ent:
            efilter, eargs = " and %s = any(subject_entity_ids)", [ent]
        for r in conn.execute(f"""select item_id::text id from core.derived_items where generation = 'g1'
                                  and status in ('derived', 'verified') and kind like any(%s) and privacy_class = any(%s){efilter}
                                  order by coalesce(valid_from, created_at) desc limit %s""",
                              (pats, readable, *eargs, limit * 5)):
            by_item.setdefault(r["id"], set()).add(d)
    preds = {resolve(g, n): g[n]["predicates"] for n in names if g[n]["predicates"]}
    for d, ps in preds.items():          # what the relations of these predicates cite (their evidence events)
        subj = owner if ent == "owner" else ent
        other = PREDICATE_OBJECTS.get(d, "object")
        if other == "object":            # an object of the inventory: the owner (or the entity) owns or wants it
            side, sargs = ("and r.subject_id = %s", [subj]) if subj else ("", [])
            join = "o.entity_id = r.object_id"
        else:                            # a person (family tree): the relation either way
            side, sargs = ("and (r.subject_id = %s or r.object_id = %s)", [subj, subj]) if subj else ("", [])
            join = "o.entity_id in (r.object_id, r.subject_id)"
        for r in conn.execute(f"""select distinct d.item_id::text id, max(r.valid_from) at from core.relationships r
                                  join core.entities o on {join} and o.entity_type = %s
                                  join core.derived_items d on d.source_event_ids && r.source_event_ids
                                    and (d.kind = 'doc_section' or r.object_id = any(d.subject_entity_ids))
                                  where r.predicate = any(%s) and r.status = 'derived' and r.privacy_class = any(%s) {side}
                                    and d.status in ('derived', 'verified') and d.privacy_class = any(%s)
                                  group by 1 order by 2 desc nulls last limit %s""",
                              (other, ps, readable, *sargs, readable, limit * 5)):
            by_item.setdefault(r["id"], set()).add(d)
    return by_item


def structured(name: str, entity: str | None = "owner", limit: int = 40) -> list[str]:
    """The item ids that belong to a dimension (and what details it) by nature or by relation, most recent first — what
    an understanding of that aspect reads beside the statements of conversations (07/12/2026)."""
    from . import entities, privacy
    readable = privacy.allowed_classes("cloud_allowed")
    with connection() as conn:
        g = graph(conn)
        k = resolve(g, norm(name))
        if k not in g:
            return []
        names = set(descendants(g, k)) | nearest_base(g, k)      # an aspect reads what its nearest base dimension holds
        ent = _entity(conn, entity) if entity else None
        found = _structured(conn, g, names, ent, entities.owner_id(conn), readable, limit)
        if not found:
            return []
        rows = conn.execute("""select item_id::text id from core.derived_items where item_id = any(%s::uuid[])
                               order by coalesce(valid_from, created_at) desc limit %s""", (list(found), limit)).fetchall()
    return [r["id"] for r in rows]


def tree(*, root: str | None = None, max_depth: int = 6) -> list[str]:
    """The hierarchy as indented lines (a dimension with several parents appears under each)."""
    with connection() as conn:
        g = graph(conn)
    kids: dict[str, list] = {}
    for n, r in g.items():
        if r["same_as"]:
            continue
        for p in r["parents"] or []:
            kids.setdefault(resolve(g, p), []).append(n)
    roots = [resolve(g, norm(root))] if root else sorted(
        (n for n, r in g.items() if not r["same_as"] and not r["parents"] and (r["origin"] == "base" or n in kids)),
        key=lambda n: (g[n]["origin"] != "base", n))
    aliases: dict[str, list] = {}
    for n, r in g.items():
        if r["same_as"]:
            aliases.setdefault(resolve(g, n), []).append(n)
    out = []

    def walk(n, depth, trail):
        al = f" (= {', '.join(sorted(aliases[n]))})" if aliases.get(n) else ""
        out.append("  " * depth + n + al)
        if depth < max_depth:
            for c in sorted(kids.get(n, [])):
                if c not in trail:
                    walk(c, depth + 1, trail | {c})
    for r in roots:
        walk(r, 0, {r})
    loose = sum(1 for n, r in g.items() if not r["same_as"] and not r["parents"] and r["origin"] == "free" and n not in kids)
    pending = sum(1 for r in g.values() if r["attached_by"] is None)
    out.append(f"({loose} dimensions libres sans parent ni enfant, {pending} pas encore rangées)")
    return out
