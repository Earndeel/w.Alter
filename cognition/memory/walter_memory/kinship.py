"""The family tree joined to the living people (24/12/2026, Monsieur: « avoir une vision la plus complète possible … de
chaque personne et la connexion avec d'autres »).

A tree is a fixed source: read once, by calculation (connectors/gedcom.py). What moves is the other side: a birthday read
in a message, a name, « ton cousin ». So:
- said / to_owner / circle: what a person is to the owner and who is around them, computed from the tree's own edges;
- candidates: the entries that are one person of the tree under another entry. A name alone proves nothing (a family shares
  its names): it takes a second clue — the same birthday, the kinship said, or the same place in the family. No model.
- run / backlog: compared again when something new is known of an entry ([kardex] kin = "on" joins the sure ones, one
  reversible group each; "observe" only counts; probable ones are never joined alone)."""
from __future__ import annotations

import re
from collections import defaultdict

from .db import connection
from .properties import AGENT_SAID

PROCESSOR, ALL = "registry.kin", "all"
BY = "deterministic:kinship"
DRAWERS = {"mère": "parents", "père": "parents", "frère ou sœur": "freres_et_soeurs", "enfant": "enfants"}
SAID = {"cousin": r"cousins?|cousines?", "oncle": r"oncle|tonton", "tante": r"tante|tata|tatie",
        "grand-père": r"grand[- ]p[èe]re|papy|papi|p[ée]p[ée]", "grand-mère": r"grand[- ]m[èe]re|mamie|mamy|m[ée]m[ée]",
        "neveu": r"neveu", "nièce": r"ni[èe]ce", "frère": r"fr[èe]re", "sœur": r"s(?:œ|oe)ur", "père": r"p[èe]re|papa",
        "mère": r"m[èe]re|maman"}


STRENGTH = {"complet": 3, "prénom": 2, "abrégé": 2, "autre nom": 1, "proche": 1}      # what a name says, two rivals compared


def mode() -> str:
    from . import organic
    return (organic.settings().get("kardex") or {}).get("kin") or "off"


# ───────────────────────────── what the tree says ─────────────────────────────
def said(kin: str | None) -> str:
    """« cousine germaine d'un parent maternelle » → « cousine germaine de la mère de Monsieur »."""
    k = re.sub(r" d'un parent maternel(le)?$", " de la mère de Monsieur", kin or "")
    return re.sub(r" d'un parent paternel(le)?$", " du père de Monsieur", k)


def circle(conn, entity_id: str) -> list[dict]:
    """Parents, brothers and sisters, spouse, children of a person of the tree: [{id, name, link, born, died}]."""
    rows = conn.execute("""
        with e as (select subject_id s, object_id o, attributes->>'kin' k from core.relationships
                   where derived_by = 'genealogy' and predicate = 'family_of' and status = 'derived'
                     and attributes->>'kin' in ('mère', 'père', 'épouse', 'mari', 'conjoint')),
             mine as (select o, k from e where s = %(e)s and k in ('mère', 'père')),
             near as (select o id, k link from mine
                      union select e.s, 'frère ou sœur' from e join mine on mine.o = e.o where e.k in ('mère', 'père') and e.s <> %(e)s
                      union select s, 'enfant' from e where o = %(e)s and k in ('mère', 'père')
                      union select case when s = %(e)s then o else s end, 'conjoint' from e
                            where %(e)s in (s, o) and k in ('épouse', 'mari', 'conjoint'))
        select n.id::text id, n.link, p.canonical_name name, p.attributes->'genealogy'->>'born' born,
               p.attributes->'genealogy'->>'died' died, p.attributes->'genealogy'->>'sex' sex,
               coalesce((p.attributes->>'is_self')::boolean, false) me
        from near n join core.entities p on p.entity_id = n.id where p.status <> 'merged' order by n.link, born""",
        {"e": entity_id}).fetchall()
    return [dict(r) for r in rows]


def lines(conn, entity_id: str) -> list[tuple[str, str]]:
    """[(drawer, line)] for a person's card: what they are to the owner, then who is around them."""
    from . import entities
    out = []
    me = entities.owner_id(conn)
    own = entities.family(conn, me, only=entity_id) if me and me != entity_id else []
    if own:
        out.append(("lien_avec_vous.nature_du_lien", f"- lien de famille : {said(own[0]['kin'])} (arbre généalogique)"))
    by = defaultdict(list)
    for r in circle(conn, entity_id):
        word = {"frère ou sœur": {"F": "sœur", "M": "frère"}, "enfant": {"F": "fille", "M": "fils"}}.get(r["link"], {}).get(
            r["sex"], r["link"])
        who = "Monsieur" if r["me"] else r["name"]
        by[DRAWERS.get(r["link"], "couple_actuel")].append(f"{word} : {who}" + (f" (décès {r['died']})" if r["died"] else ""))
    out += [(f"famille_et_entourage.{d}", f"- {' ; '.join(x[:12])} (arbre généalogique)") for d, x in by.items()]
    from . import ties
    return out + ties.lines(conn, entity_id)                  # what was said, for whoever the tree does not know


def for_drawers(conn, entity_id: str, keys) -> list[tuple[str, str]]:
    """The lines the opened drawers ask for. « sa famille » opens the wide drawers only: parents, brothers, children too."""
    wide = next((k for k in keys if k in ("famille_et_entourage.famille_elargie", "famille_et_entourage.ambiance_familiale")), None)
    if not wide and not any(k.startswith(("famille_et_entourage.", "lien_avec_vous.nature")) or k.endswith(".collegues_et_reseau") for k in keys):
        return []
    return [(d if d in keys else wide, l) for d, l in lines(conn, entity_id) if d in keys or (wide and d.startswith("famille"))]


# ───────────────────────────── the same person under two entries ─────────────────────────────
def _words(s) -> tuple[str, ...]:
    from .resolve import fold
    return tuple(re.findall(r"[a-z]{2,}", fold(s or "")))


def _day(v) -> tuple[int, int, int | None] | None:
    """(day, month, year) of any written date, « 03-09 » (month-day) included."""
    from .entities import day_month
    m = re.fullmatch(r"(\d\d)-(\d\d)", str(v or ""))
    return (int(m[2]), int(m[1]), None) if m else day_month(v)


def _dates(a: dict) -> list[tuple]:
    p = a.get("properties") or {}
    got = [_day(x.get("value")) for k in ("naissance", "anniversaire") for x in p.get(k) or [] if x.get("status") != "retracted"]
    return [d for d in [*got, _day((a.get("contact") or {}).get("birthday"))] if d]


def _known(conn) -> tuple[list[dict], list[dict], str | None]:
    from .entities import owner_id
    rows = conn.execute("""select e.entity_id::text id, canonical_name n, aliases, attributes a,
            exists (select 1 from core.identity_links l where l.entity_id = e.entity_id and l.status = 'confirmed') linked
        from core.entities e where entity_type = 'person' and status not in ('merged', 'retracted')
          and not coalesce((attributes->>'is_self')::boolean, false)""").fetchall()
    tree, others = [], []
    for r in rows:
        a, g = r["a"] or {}, (r["a"] or {}).get("genealogy")
        x = {"id": r["id"], "names": list(dict.fromkeys(w for w in map(_words, [r["n"], *(r["aliases"] or [])]) if w)),
             "linked": r["linked"], "a": a, "g": g}
        if g and x["names"]:
            tree.append({**x, "born": _day(g.get("born")), "kin": g.get("kin_to_owner") or ""})
        elif x["names"]:
            others.append({**x, "dates": _dates(a)})
    return tree, others, owner_id(conn)


def _name(t: dict, o: dict) -> str | None:
    """« complet »: at least two words, all those of the shorter name; « prénom »: the same first name, and no family name
    that says otherwise is known; « abrégé »: every word is the start of one of theirs (« Lén Bou »); « proche »: a first
    name written another way (« Lenny »); « autre nom »: the family name differs (married name, pseudonym)."""
    from .resolve import phonetic
    best = None
    for a in t["names"]:
        for b in o["names"]:
            if len(b) >= 2 and len(a) >= 2 and (set(a) <= set(b) or set(b) <= set(a)):
                return "complet"
            if a[0] == b[0] and len(a[0]) >= 3:
                best = "prénom" if len(b) == 1 or b[-1] in a[1:] or a[-1] in b[1:] else best or "autre nom"     # « Jean Louis »: no family name
            elif len(b) >= 2 and len(a) >= 2 and a[0][:3] == b[0][:3] and all(
                    len(w) >= 3 and any(x.startswith(w) for x in a) for w in b):
                best = "abrégé"
            elif not best and len(b) == 1 and len(b[0]) >= 4 and phonetic(a[0]) == phonetic(b[0]):
                best = "proche"
    return best


def _steps(conn, people: set[str], far: int = 4) -> dict[str, dict[str, int]]:
    """{person: {relative: number of parent, child or spouse steps}} up to `far`, over the tree's own edges."""
    edges = defaultdict(set)
    for r in conn.execute("""select subject_id::text s, object_id::text o from core.relationships
                             where derived_by = 'genealogy' and predicate = 'family_of' and status = 'derived'
                               and attributes->>'kin' in ('mère', 'père', 'épouse', 'mari', 'conjoint')""").fetchall():
        edges[r["s"]].add(r["o"])
        edges[r["o"]].add(r["s"])
    out = {}
    for p in people:
        seen, edge = {p: 0}, {p}
        for n in range(1, far + 1):
            edge = {y for x in edge for y in edges[x]} - set(seen)
            seen.update(dict.fromkeys(edge, n))
        out[p] = {k: v for k, v in seen.items() if v}
    return out


def candidates(conn, entity: str | None = None) -> list[dict]:
    """[{tree, other, sure, clues, against, kin}] — `entity` limits it to that entry (either side)."""
    tree, others, me = _known(conn)
    tree = [t for t in tree if not t["g"].get("died")]
    if entity and any(o["id"] == entity for o in others):
        others = [o for o in others if o["id"] == entity]
    elif entity:
        tree = [t for t in tree if t["id"] == entity]
    first = defaultdict(list)
    for t in tree:
        for w in {w[:3] for n in t["names"] for w in n}:
            first[w].append(t)
    pairs = []
    for o in others:
        near = {t["id"]: t for n in o["names"] for w in n for t in first.get(w[:3], ())}
        pairs += [(t, o, n) for t in near.values() if (n := _name(t, o))]
    if not pairs:
        return []
    ids = list({o["id"] for _, o, _ in pairs})
    echo = list(AGENT_SAID)                      # Walter's own words repeat what it read: they prove nothing
    family = defaultdict(set)                    # who each entry is said to be family of
    for r in conn.execute("""select subject_id::text s, object_id::text o from core.relationships
                             where predicate = 'family_of' and derived_by <> 'genealogy' and status = 'derived'
                               and coalesce(attributes->>'epistemic', '') <> all(%(a)s)
                               and (subject_id = any(%(i)s::uuid[]) or object_id = any(%(i)s::uuid[]))""", {"i": ids, "a": echo}).fetchall():
        family[r["s"]].add(r["o"])
        family[r["o"]].add(r["s"])
    words = defaultdict(set)                     # « le cousin de Monsieur », « son oncle », in what is known of them
    for r in conn.execute("""select s::text i, d.content c from core.derived_items d, unnest(d.subject_entity_ids) s
                             where s = any(%s::uuid[]) and d.subject_entity_ids && %s::uuid[] and d.generation = 'g1'
                               and d.status in ('derived', 'verified') and d.kind <> 'doc_section'
                               and coalesce(d.epistemic, '') <> all(%s)""", (ids, ids, echo)).fetchall():
        for k, rx in SAID.items():
            if re.search(rf"(?i)\b(?:{rx})\b[^.;]{{0,30}}\bde monsieur\b|\bmonsieur\b[^.;]{{0,60}}\b(?:son|sa|ses)\s+(?:{rx})\b", r["c"] or ""):
                words[r["i"]].add(k)
    around: dict[str, dict] = {}
    near = _steps(conn, {t["id"] for t, _, _ in pairs})
    met = defaultdict(set)                       # small groups they are in, statements they share: with whom
    for r in conn.execute("""with g as (select object_id g, array_agg(distinct subject_id::text) m from core.relationships
                                        where predicate = 'member_of' and status = 'derived' group by 1 having count(distinct subject_id) <= 15)
                             select m from g where m && %s::text[]""", (ids,)).fetchall():
        for i in set(r["m"]) & set(ids):
            met[i] |= set(r["m"]) - {i}
    cited = defaultdict(set)
    for r in conn.execute("""select subject_entity_ids::text[] m from core.derived_items where subject_entity_ids && %s::uuid[]
                             and generation = 'g1' and status in ('derived', 'verified') and cardinality(subject_entity_ids) between 2 and 6
                               and coalesce(epistemic, '') <> all(%s)""", (ids, echo)).fetchall():
        for i in set(r["m"]) & set(ids):
            cited[i] |= set(r["m"]) - {i}
    out = []
    for t, o, name in pairs:
        clues, against = [f"nom {name}" if name != "prénom" else "même prénom"], []
        same = [d for d in o["dates"] if t["born"] and d[:2] == t["born"][:2] and (not d[2] or not t["born"][2] or d[2] == t["born"][2])]
        if same:
            clues.append("même date de naissance" if any(d[2] and t["born"][2] for d in same) else "même anniversaire")
        elif t["born"] and o["dates"]:
            against.append("autre date de naissance")
        kin = any(re.match(rf"(?i)(?:{SAID[k]})\b", t["kin"]) for k in words[o["id"]])
        if kin:
            clues.append("lien de parenté dit")
        stated = me in family[o["id"]]
        if stated:
            clues.append("dit de la famille")
        place = None
        for rel in family[o["id"]] - {me}:       # said to be family of someone whose own parent, brother… bears that name
            if rel not in around:
                around[rel] = {x["id"]: x["link"] for x in circle(conn, rel)}
            place = around[rel].get(t["id"]) or place
        if place:
            clues.append("même place dans la famille")
        group = any(near[t["id"]].get(x, 9) <= 2 for x in met[o["id"]])          # a parent, a brother, a sister, a spouse
        if group:
            clues.append("groupe avec ses proches")
        together = any(near[t["id"]].get(x, 9) <= 4 for x in cited[o["id"]])
        if together:
            clues.append("cité avec sa famille")
        full_date = "même date de naissance" in clues
        sure = not against and (
            (name == "complet" and (same or kin or stated or place or group)) or (name in ("prénom", "autre nom") and full_date)
            or (name == "prénom" and (place or (same and (kin or stated)))) or (name in ("autre nom", "abrégé") and same and (kin or stated))
            or (name == "abrégé" and kin and (group or place)))
        if sure or name == "complet" or (same and name) or (name in ("prénom", "proche", "abrégé") and (place or together)):
            out.append({"tree": t["id"], "other": o["id"], "sure": bool(sure), "clues": clues, "against": against,
                        "kin": t["kin"], "tree_linked": t["linked"], "strength": STRENGTH[name]})
    fits = [(c, (c["strength"], len(c["clues"]))) for c in out if not c["against"]]
    for c, much in fits:                         # two people of the tree fit the same entry: the better proven, or none
        if c["sure"] and any(x["other"] == c["other"] and x["tree"] != c["tree"] and m >= much for x, m in fits):
            c["sure"], c["against"] = False, ["une autre personne de l'arbre convient aussi"]
    return sorted(out, key=lambda c: (not c["sure"], -len(c["clues"]), c["tree"]))


def _together(a: dict, b: dict) -> dict:
    """What each entry recorded, under one: the same value gathers both sources, nothing is lost."""
    from . import properties as P
    out = dict(a)
    for k, vals in b.items():
        mine = [dict(e) for e in out.get(k) or []]
        have = {(e.get("value"), e.get("source"), e.get("ref")) for e in mine}
        mine += [dict(e) for e in vals if (e.get("value"), e.get("source"), e.get("ref")) not in have]
        out[k] = P._settle(mine, P.nature(k))
    return out


def join(conn, tree_id: str, other_id: str, *, reason: str, tag: str | None = None) -> str | None:
    """One entry for both; the genealogy goes with it. Returns the group (entities.unmerge puts everything back)."""
    from . import entities
    rows = {r["id"]: r["a"] or {} for r in conn.execute("""select entity_id::text id, attributes a from core.entities
                                                            where entity_id = any(%s::uuid[])""", ([tree_id, other_id],)).fetchall()}
    linked = conn.execute("select 1 from core.identity_links where entity_id = %s and status = 'confirmed' limit 1",
                          (tree_id,)).fetchone()
    keep, drop = (tree_id, other_id) if linked else (other_id, tree_id)
    group = entities.merge(conn, keep, drop, by=BY, tag=tag, reason=reason).get("group")
    if not group:
        return None
    a = conn.execute("select attributes from core.entities where entity_id = %s", (keep,)).fetchone()["attributes"] or {}
    gen, other = rows[tree_id]["genealogy"], rows[drop]
    new = {**{k: v for k, v in other.items() if k == "contact"}, **a, "genealogy": {
        **gen, "possible_matches": [x for x in gen.get("possible_matches") or [] if x not in (keep, drop)], "merged_by": reason},
        "properties": _together(a.get("properties") or {}, other.get("properties") or {})}
    entities.gate(conn, tag, group).alter("entities", keep, {"attributes": new}, op="qualify", key=f"{group}:genealogy",
                                          decided_by=BY, reason="la généalogie et les valeurs suivent la personne")
    return group


def note(conn, why: str) -> None:
    """Something that can tell who an entry is just changed (a birth date, a tie said between two people, a new entry):
    the whole comparison runs again shortly, once for the burst (half a second, no model)."""
    if mode() != "off":
        from . import processing
        processing.mark(conn, PROCESSOR, ALL, reason=why, settle=300, max_wait=3600)


def run(entity: str | None = None, *, tag: str = "kinship") -> dict:
    how = mode()
    if how == "off":
        return {"joined": 0, "probable": 0}
    from . import entities
    joined = 0
    with connection() as conn:
        found = candidates(conn, entity)
        sure = [c for c in found if c["sure"]]
        if how == "on":
            gone: dict[str, str] = {}
            for c in sure:
                t = gone.get(c["tree"], c["tree"])
                if t == c["other"] or c["other"] in gone:
                    continue
                if join(conn, t, c["other"], reason=", ".join(c["clues"]), tag=tag):
                    joined += 1
                    if not c["tree_linked"] and t == c["tree"]:
                        now = conn.execute("select status from core.entities where entity_id = %s", (t,)).fetchone()
                        if now["status"] == "merged":
                            gone[c["tree"]] = c["other"]
                    gone.setdefault(c["other"], t)
    if joined:
        entities.changed()
    return {"joined": joined, "sure": len(sure), "probable": len(found) - len(sure)}
