"""What people are to each other, read in what was said (24/12/2026, Monsieur, of a card he wants for everyone: « la
connexion avec d'autres … faut que ça puisse être fonctionnel sur tout plein de connexions »).

The family tree gives kinship by calculation (kinship.py). Everyone else is tied by a sentence: « Marc est le frère de
Léa », « l'associé de Monsieur ». For each statement in force that names two people and a tie word, Walter Decision is
asked once, in both directions, what one is to the other (signal person_tie) — a tie is written only when the two answers
agree. One row per pair (predicate `tied_to`, builder `ties`) keeps which statement says what; what it means today is
computed when it is read: a statement withdrawn stops counting, kinship goes to the best supported, a couple or a job to
the latest, and the tree has the last word on the family. What Walter said itself proves nothing.
Setting: organic.toml [kardex] ties = "off" | "on"."""
from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from itertools import combinations

from . import properties
from .db import connection

log = logging.getLogger(__name__)
PROCESSOR, VERSION, BUILDER, PREDICATE = "properties.tie", "1", "ties", "tied_to"
SURE, AT_LEAST = .7, .4                    # the surer of the two answers, and the other one (measured on 714 statements)
PEOPLE_MAX = 4                             # a longer list is a group, not a statement about a tie
KIN, COUPLE, FRIEND, WORK, TRADE, HOME = "famille", "couple", "amitié", "travail", "commerce", "logement"
# answer: (what is written on the card, group, drawer, the answers the other direction may give)
TIES = {
    "pere": ("père", KIN, "parents", "fils fille"), "mere": ("mère", KIN, "parents", "fils fille"),
    "fils": ("fils", KIN, "enfants", "pere mere"), "fille": ("fille", KIN, "enfants", "pere mere"),
    "frere": ("frère", KIN, "freres_et_soeurs", "frere soeur"), "soeur": ("sœur", KIN, "freres_et_soeurs", "frere soeur"),
    "grand_parent": ("grand-parent", KIN, "famille_elargie", "petit_enfant"),
    "petit_enfant": ("petit-enfant", KIN, "famille_elargie", "grand_parent"),
    "oncle_tante": ("oncle ou tante", KIN, "famille_elargie", "neveu_niece"),
    "neveu_niece": ("neveu ou nièce", KIN, "famille_elargie", "oncle_tante"),
    "cousin": ("cousin ou cousine", KIN, "famille_elargie", "cousin"),
    "belle_famille": ("belle-famille", KIN, "famille_elargie", "belle_famille"),
    "autre_famille": ("de la famille", KIN, "famille_elargie", "autre_famille"),
    "conjoint": ("en couple", COUPLE, "couple_actuel", "conjoint"),
    "ex": ("ex", COUPLE, "histoire_amoureuse", "ex"),
    "ami": ("ami ou amie", FRIEND, "amis_proches", "ami"),
    "collegue": ("collègue", WORK, "collegues_et_reseau", "collegue"),
    "associe": ("associé ou associée", WORK, "collegues_et_reseau", "associe"),
    "responsable": ("responsable", WORK, "collegues_et_reseau", "employe"),
    "employe": ("employé ou employée", WORK, "collegues_et_reseau", "responsable"),
    "client": ("client ou cliente", TRADE, "collegues_et_reseau", "fournisseur"),
    "fournisseur": ("fournisseur", TRADE, "collegues_et_reseau", "client"),
    "colocataire": ("colocataire", HOME, "amis_proches", "colocataire"),
    "voisin": ("voisin ou voisine", HOME, "amis_proches", "voisin"),
}
WORD = (r"amie?s?|potes?|copain|copine|copains|copines|petite? amie?|compagnon|compagne|conjointe?|mari|marié(?:e|s|es)?|épou(?:x|se)|"
        r"femme de|couple|ex|frères?|frangin|frangine|s(?:œ|oe)urs?|jumeaux?|jumelles?|cousine?s?|oncle|tante|tonton|tata|neveux?|nièces?|"
        r"mère|père|maman|papa|parents?|fils|filles?|enfants?|grand[- ](?:mère|père|parents)|beau[- ]\w+|belle[- ]\w+|gendre|"
        r"collègues?|patronn?e?|responsable|manager|chef|associée?s?|employée?s?|salariée?s?|cliente?s?|fournisseu(?:r|se)|"
        r"colocataires?|colocs?|voisine?s?|famille")
WORDS = re.compile(rf"(?<!\w)(?:{WORD})(?!\w)", re.I)
OWNER = re.compile(r"\bmonsieur\b", re.I)


def enabled() -> bool:
    from . import organic
    return (organic.settings().get("kardex") or {}).get("ties") == "on"


def wants(item: dict) -> bool:
    return bool(WORDS.search(item.get("content") or ""))


# ───────────────────────────── one statement, read once ─────────────────────────────
def _read(conn, item_id: str) -> dict | None:
    return conn.execute("""select item_id::text id, kind, content, status, generation, attributes, subject_entity_ids, source_event_ids,
                                  valid_from, created_at, epistemic, privacy_class cls
                           from core.derived_items where item_id = %s""", (item_id,)).fetchone()


def _people(conn, it: dict) -> list[dict]:
    """Who the statement names; Monsieur only when it names him."""
    ids = [str(x) for x in it["subject_entity_ids"] or []] + [str(e) for e in (it["attributes"] or {}).get("entities") or []]
    people, _, me = properties._people(conn, list(dict.fromkeys(ids)))
    return sorted(({"id": p["id"], "name": "Monsieur" if p["id"] == me else p["name"], "me": p["id"] == me} for p in people
                   if p["id"] != me or OWNER.search(it["content"] or "")), key=lambda p: (p["me"], p["id"]))


def _original(conn, it: dict) -> str:
    out = []
    for r in conn.execute("""select e.content t, (e.occurred_at at time zone 'Europe/Paris')::date d, s.is_self me, s.display_name n
                             from core.events e left join core.source_identities s on s.identity_id = e.actor_identity_id
                             where e.event_id = any(%s::uuid[]) order by e.occurred_at limit 3""",
                          ([str(x) for x in (it["source_event_ids"] or [])[:3]],)):
        t = r["t"] or ""
        m = WORDS.search(t)
        a = max(0, m.start() - 300) if m else 0
        out.append(f"[{r['d']}, écrit par {'Monsieur' if r['me'] else r['n'] or 'quelqu’un'}] {t[a:a + 700]}")
    return "\n".join(out)[:2000]


def _hash(it: dict, people: list[dict]) -> str:
    from . import processing
    return processing.inputs_hash({"text": it["content"], "events": [str(x) for x in it["source_event_ids"] or []],
                                   "people": [p["id"] for p in people]})


def _record(conn, item_id: str, h: str, out: dict, model, cls) -> None:
    conn.execute("""insert into processing.decisions (processor, version, inputs_hash, input_key, refs, outcome, model, privacy_class)
                    values (%s, %s, %s, %s, %s::uuid[], %s, %s, %s) on conflict do nothing""",
                 (PROCESSOR, VERSION, h, item_id, [item_id], json.dumps(out), model, cls))


def ask(it: dict, people: list[dict], original: str, *, decide=None) -> tuple[dict, str | None]:
    """{« a|b »: [what a is to b, probability]} in both directions; raises when nobody answers (the queue tries again)."""
    from . import llm
    from .knowledge import _signal
    q, asked, keys = _signal("person_tie"), {}, {}
    for (i, a), (j, b) in ((x, y) for p in combinations(enumerate(people, 1), 2) for x, y in (p, p[::-1])):
        keys[f"P{i}_P{j}"] = f"{a['id']}|{b['id']}"
        asked[f"P{i}_P{j}"] = {"type": "choice", "criteria": q["criteria"],
                               "instructions": q["instructions"].replace("{a}", a["name"]).replace("{b}", b["name"])}
    got = (decide or llm.decide)({"fait": (it["content"] or "")[:600], "original": original}, asked, processor="memory.reconcile",
                                 privacy_class=it["cls"], budget="recurring", purpose="person tie?", timeout=30)
    out = {}
    for k, pair in keys.items():
        r = (got.get("answers") or {}).get(k)
        if not isinstance(r, dict) or not r.get("choice"):
            raise RuntimeError("person tie: incomplete answer")
        p = (r.get("probabilities") or {}).get(r["choice"])
        out[pair] = [r["choice"], round(float(1 if p is None else p), 3)]
    return out, got.get("model")


def agreed(out: dict) -> list[tuple[str, str, str, str]]:
    """[(a, b, what a is to b, what b is to a)]: both answers sure, and each the other's reverse."""
    res = []
    for k, (ab, p) in out.items():
        a, b = k.split("|")
        ba, p2 = out.get(f"{b}|{a}") or ("", 0)
        if a < b and ab in TIES and max(p, p2) >= SURE and min(p, p2) >= AT_LEAST and ba in TIES[ab][3].split():
            res.append((a, b, ab, ba))
    return res


def run(item_id: str, *, decide=None) -> int:
    """One statement: the ties it says join the pairs it names. How many were written."""
    from . import knowledge, privacy
    with connection() as conn:
        it = _read(conn, item_id)
        if not it or it["status"] not in ("derived", "verified") or it["generation"] != "g1" or not wants(it):
            return 0
        people = _people(conn, it)
        h = _hash(it, people)
        done = conn.execute("select outcome from processing.decisions where processor = %s and version = %s and inputs_hash = %s",
                            (PROCESSOR, VERSION, h)).fetchone()
        if done is None and (not 2 <= len(people) <= PEOPLE_MAX or properties.second_hand(conn, it)
                             or not privacy.model_may_receive(it["cls"])):
            _record(conn, item_id, h, {}, None, it["cls"])                # nothing to ask: not queued again
            return 0
        original = _original(conn, it) if done is None else ""
    out, model = (done["outcome"] or {}, None) if done else ask(it, people, original, decide=decide)
    with connection() as conn:
        if done is None:
            _record(conn, item_id, h, out, model, it["cls"])
        gate = knowledge.Gate(conn, generation="g1", tag=None, segment=None)
        return sum(put(gate, a, b, ab, ba, it) for a, b, ab, ba in agreed(out))


def put(gate, a: str, b: str, ab: str, ba: str, it: dict) -> int:
    """This statement joins the row of the pair; « ab » is always what the row's subject is to its object (a merge keeps the sides)."""
    from . import privacy
    at = it["valid_from"] or it["created_at"]
    say = {it["id"]: {"ab": ab, "ba": ba, "at": at.isoformat(), "by": it["epistemic"]}}
    evs = [str(x) for x in it["source_event_ids"] or []][:4]
    row = gate.conn.execute("""select relationship_id::text id, subject_id::text s, attributes, privacy_class, valid_from, source_event_ids::text[] ev
                               from core.relationships where derived_by = %s and predicate = %s and status = 'derived'
                                 and (subject_id, object_id) in ((%s, %s), (%s, %s)) order by created_at limit 1""", (BUILDER, PREDICATE, a, b, b, a)).fetchone()
    if row is None:
        gate.add("relationships", {"subject_id": a, "predicate": PREDICATE, "object_id": b, "valid_from": at, "confidence": 1.0,
                                   "status": "derived", "derived_by": BUILDER, "source_event_ids": evs, "privacy_class": it["cls"],
                                   "generation": "g1", "attributes": {"says": say}},
                 key=f"tie:{it['id']}", verdict="new", decided_by="decision:person_tie", op="relate")
    else:
        old = row["attributes"] or {}
        if row["s"] != a:
            say[it["id"]].update(ab=ba, ba=ab)
        r = gate.alter("relationships", row["id"], {
            "attributes": {**old, "says": {**(old.get("says") or {}), **say}}, "source_event_ids": sorted({*row["ev"], *evs}),
            "valid_from": min(row["valid_from"] or at, at), "privacy_class": privacy.strictest(row["privacy_class"], it["cls"])},
            op="relate", key=f"tie:{row['id']}:{it['id']}:{ab}", decided_by="decision:person_tie")
        if r != "applied":
            return 0
    if TIES[ab][1] == KIN:
        from . import kinship
        kinship.note(gate.conn, "relation")
    return 1


# ───────────────────────────── what stands today ─────────────────────────────
def of(conn, entity_id: str) -> list[dict]:
    """Who this person is tied to, by what is still in force: [{id, name, me, tie (what the other is to this one), label,
    group, drawer, n (statements), at, by}], the best supported first."""
    from . import entities, kinship
    rows = conn.execute("""
        select r.subject_id::text s, r.object_id::text o, r.attributes->'says' says, p.entity_id::text id,
               p.canonical_name name, coalesce((p.attributes->>'is_self')::boolean, false) me
        from core.relationships r join core.entities p on p.entity_id = case when r.subject_id = %(e)s then r.object_id else r.subject_id end
        where %(e)s::uuid in (r.subject_id, r.object_id) and r.derived_by = %(b)s and r.predicate = %(p)s and r.status = 'derived'
          and p.status <> 'merged' and p.entity_id <> %(e)s""", {"e": entity_id, "b": BUILDER, "p": PREDICATE}).fetchall()
    ids = [i for r in rows for i in r["says"] or {}]
    live = {r["i"] for r in conn.execute("""select item_id::text i from core.derived_items where item_id = any(%s::uuid[])
                                            and status in ('derived', 'verified')""", (ids,))} if ids else set()
    tree = {r["id"] for r in kinship.circle(conn, entity_id)} if rows else set()
    mine = {r["id"] for r in entities.family(conn, next((r["o"] if r["s"] == entity_id else r["s"] for r in rows if r["me"]), entity_id),
                                             limit=2000)} if rows else set()                       # Monsieur's whole tree
    out = []
    who, said = {}, defaultdict(dict)
    for r in rows:                                       # a merge can leave two rows for one pair
        who[r["id"]] = r
        for i, s in (r["says"] or {}).items():
            tie = s["ba"] if r["s"] == entity_id else s["ab"]                 # what the OTHER is to this one
            if i in live and tie in TIES:
                said[r["id"]][i] = {**s, "tie": tie}
    for other, says in said.items():
        r, by = who[other], defaultdict(lambda: defaultdict(list))
        for s in says.values():
            by[TIES[s["tie"]][1]][s["tie"]].append(s)
        for group, ties in by.items():
            if group == KIN and (r["id"] in tree or (entity_id if r["me"] else r["id"]) in mine):
                continue                                  # the tree already says it
            last = {t: max(x["at"] for x in s) for t, s in ties.items()}
            tie = max(ties, key=lambda t: (len(ties[t]), last[t]) if group == KIN else (last[t], len(ties[t])))
            label, _, drawer, _ = TIES[tie]
            out.append({"id": r["id"], "name": "Monsieur" if r["me"] else r["name"], "me": r["me"], "tie": tie, "label": label,
                        "group": group, "drawer": drawer, "n": len(ties[tie]), "at": last[tie][:10],
                        "sure": group != KIN or len(ties[tie]) > 1 or any(s.get("by") == "stated_owner" for s in ties[tie])})
    return sorted(out, key=lambda t: (-t["n"], t["at"]))


def _drawer(name: str) -> str | None:
    from . import drawers as d
    return next((k for k in d.drawers() if k.split(".")[-1] == name), None)


def lines(conn, entity_id: str) -> list[tuple[str, str]]:
    """[(drawer, line)] for a person's card, one line per kind of tie."""
    if not enabled():
        return []
    by = defaultdict(list)
    for t in of(conn, entity_id):
        by["nature_du_lien" if t["me"] else t["drawer"], "" if t["me"] else t["label"]].append(t)
    out = []
    for (drawer, label), ts in by.items():
        if not (key := _drawer(drawer)):
            continue
        said = " ; ".join(t["label"] if t["me"] else t["name"] for t in ts[:12])
        n, at = sum(t["n"] for t in ts), max(t["at"] for t in ts)
        doubt = "" if any(t["sure"] for t in ts) else ", à vérifier"
        how = f"dit {n} fois, la dernière le {at}" if n > 1 else f"dit une fois, le {at}"
        out.append((key, f"- {'lien avec Monsieur' if not label else label} : {said} ({how}{doubt})"))
    return out


# ───────────────────────────── « le frère de Léa », « mon associé » ─────────────────────────────
ASKED = [(re.compile(rf"(?:{rx})", re.I), set(t.split())) for rx, t in (
    (r"parents", "pere mere"), (r"p[èe]re|papa", "pere"), (r"m[èe]re|maman", "mere"), (r"enfants?|gosses?", "fils fille"),
    (r"fils", "fils"), (r"filles?", "fille"), (r"fr[èe]res? et s(?:œ|oe)urs?", "frere soeur"), (r"fr[èe]res?|frangins?", "frere"),
    (r"s(?:œ|oe)urs?|frangines?", "soeur"), (r"grands?[- ](?:p[èe]re|m[èe]re|parent)s?|papi|mamie", "grand_parent"),
    (r"oncles?|tantes?|tontons?|tatas?", "oncle_tante"), (r"neveux?|ni[èe]ces?", "neveu_niece"), (r"cousine?s?", "cousin"),
    (r"famille", " ".join(k for k, v in TIES.items() if v[1] == KIN)),
    (r"copine|copain|petite? amie?|compagne|compagnon|conjointe?|mari|femme|[ée]pou(?:x|se)", "conjoint"), (r"ex", "ex"),
    (r"amie?s?|potes?|copains|copines", "ami"), (r"coll[èe]gues?", "collegue"), (r"associ[ée]e?s?", "associe"),
    (r"patronn?e?|boss|chef|manager|responsable", "responsable"), (r"employ[ée]e?s?|salari[ée]e?s?", "employe"),
    (r"cliente?s?", "client"), (r"fournisseurs?", "fournisseur"), (r"colocs?|colocataires?", "colocataire"), (r"voisine?s?", "voisin"))]
_ROLE = "|".join(f"(?:{rx.pattern})" for rx, _ in ASKED)
REF = re.compile(rf"(?<!\w)(?P<det>mon|ma|mes|le|la|les|l['’]|un|une|des|au|aux|du)\s*(?:(?:meilleure?s?|petite?s?(?!\s+ami)|"
                 rf"grande?s?(?!\s+(?:p[èe]re|m[èe]re|parent)))\s+)?(?P<role>{_ROLE})(?!\w)"
                 rf"(?:\s+(?:de\s+|d['’]\s*)(?P<of>[\w'’-]+(?:\s+[\w'’-]+){{0,2}}))?", re.I)


def _bearers(text: str) -> list[str]:
    """Who « Léa », « Léa Martin est » designates: the longest start of it that is somebody's name."""
    from . import resolve
    words = text.split()
    for n in range(len(words), 0, -1):
        idx = resolve._index()["by_id"]
        got = [i for i, (score, _) in resolve._name_candidates(" ".join(words[:n])).items()
               if score >= .9 and idx.get(i, {}).get("type") == "person"]
        if got:
            return got[:6]
    return []


def named(text: str) -> list[tuple[str, list[str], str]]:
    """[(as written, the people it designates, whose)]: « le frère de Léa », « mon associé ». Kinship to Monsieur is left to
    the tree when it knows it (resolve._own_kin)."""
    if not enabled() or not REF.search(text or ""):
        return []
    from . import entities, kinship
    out = []
    with connection() as conn:
        for m in list(REF.finditer(text))[:3]:
            own = m["det"].lower() in ("mon", "ma", "mes")
            if not own and not m["of"]:
                continue
            want = next(t for rx, t in ASKED if rx.fullmatch(m["role"]))
            whose = [w for w in [entities.owner_id(conn)] if w] if own and not m["of"] else _bearers(m["of"]) if m["of"] else []
            for w in whose:
                # his own kin said once by somebody else, and not in his tree: on the card « à vérifier », never the answer
                got = [t["id"] for t in of(conn, w) if t["tie"] in want and (t["sure"] or not own or m["of"])]
                if not (own and not m["of"]):
                    got += [r["id"] for r in kinship.circle(conn, w) if _tree_tie(r) in want]
                if got:
                    out.append((m[0].strip(), list(dict.fromkeys(got)), w))
                    break
    return out


def group_lines(text: str) -> list[str]:
    """« mes amis », « les collègues de Léa » when several answer: who, and how it is known."""
    from . import resolve
    out = []
    for said, ids, whose in named(text):
        if len(ids) < 2:
            continue
        by = resolve._index()["by_id"]
        out.append(f"- « {said} », plusieurs personnes d'après ce qui a été dit ou l'arbre familial : "
                   + " ; ".join(by[i]["name"] for i in ids[:15] if i in by))
    return out


def _tree_tie(r: dict) -> str:
    f = r["sex"] == "F"
    return {"mère": "mere", "père": "pere", "frère ou sœur": "soeur" if f else "frere", "enfant": "fille" if f else "fils",
            "conjoint": "conjoint"}.get(r["link"], "")


def backlog() -> int:
    """The statements in force that hold a tie word, never read: queued once."""
    from . import processing
    with connection() as conn:
        rows = conn.execute(r"""select item_id::text id, content from core.derived_items d where generation = 'g1'
            and status in ('derived', 'verified') and kind not in ('summary', 'understanding') and content ~* %s
            and cardinality(subject_entity_ids) + case when jsonb_typeof(attributes->'entities') = 'array'
                then jsonb_array_length(attributes->'entities') else 0 end between 1 and 12
            and not exists (select 1 from processing.decisions p where p.processor = %s and p.version = %s and p.input_key = d.item_id::text)""",
                            (rf"\m(?:{WORD})\M", PROCESSOR, VERSION)).fetchall()
        for n, r in enumerate(rows):          # spread out: every answer costs the Router's gateway a few processes (24/12/2026)
            processing.mark(conn, PROCESSOR, r["id"], reason="backlog", settle=3 * n)
        return len(rows)
