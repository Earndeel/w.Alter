"""How sure a piece of knowledge is, computed from its proofs (lot 1, 23/12/2026).

Monsieur: « faut que la donnée soit relativement sûre … est-ce qu'elle a été contredite ? ». Four things decide, in code,
never the confidence a model gives itself: who said it, how many independent sources, what contradicts it, its age.
`score` is pure; `proofs_of` / `for_items` / `for_property` read the proofs where they already live (derived_items,
core.provenance, entity properties) and write nothing. Settings: organic.toml [kardex] certainty = "off" | "on".
The numbers are starting conventions, to be calibrated on Monsieur's corrections (lot 4): only the three bands are shown."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone

BASE = {"document": .95, "mesure": .95, "monsieur": .90, "soi": .90, "observe": .85, "carnet": .85, "service": .85,
        "tiers": .60, "suppose": .60, "agent": .50, "deduit": .40}
HALF_LIFE_DAYS = {"J": None, "L": 1095, "V": 45}     # how fast the thing itself changes: never, slowly, quickly
CAP, CAP_DEDUCED, CAP_UNDATED = .98, .70, .84
UNSURE = ("deduit", "suppose")                       # alone, they never make a fact however many they are
APART_DAYS = 30                                      # an older statement is an earlier state, not a contradiction
CHANGED_DAYS = 7                                     # the same voice says otherwise: a change after a week, a doubt before
HIGH, MEDIUM = .85, .50
# acquisition.mode → origin; « déclaration directe » is split below between Monsieur and the person herself
ORIGIN = {"document": "document", "mesure": "mesure", "observation": "observe", "déclaration directe": "soi",
          "déclaration d'un tiers": "tiers", "recherche publique": "tiers", "analyse multimodale": "observe",
          "déduction": "deduit", "interprétation": "deduit"}
AGENT_SOURCES = ("claude_code", "codex", "walter", "hermes", "dsh", "chatgpt", "dot")
LIVE = ("derived", "verified", "legacy_derived")


@dataclass(frozen=True)
class Proof:
    origin: str
    source: str                # who or what speaks: ten messages of one person, or ten copies of one text, are one source
    at: datetime | None = None


@dataclass(frozen=True)
class Certainty:
    score: float
    band: str
    independent: int
    against: int
    why: str


def _independent(proofs) -> list[Proof]:
    """One proof per source: its strongest origin, at its latest date."""
    best: dict[str, Proof] = {}
    for p in proofs:
        k = best.get(p.source)
        if k is None:
            best[p.source] = p
            continue
        at = max((d for d in (k.at, p.at) if d), default=None)
        best[p.source] = Proof(max(k.origin, p.origin, key=lambda o: BASE.get(o, 0)), p.source, at)
    return list(best.values())


def _combined(proofs: list[Proof]) -> float:
    left = 1.0
    for p in proofs:
        left *= 1 - BASE.get(p.origin, .40)
    cap = CAP_DEDUCED if all(p.origin in UNSURE for p in proofs) else CAP
    return min(1 - left, cap)


def _weight(proofs: list[Proof]) -> float:
    """How much stands on this side, without a ceiling: every independent source adds to it."""
    return sum(-math.log(1 - BASE.get(p.origin, .40)) for p in proofs)


def score(proofs, *, against=(), speed: str = "J", confirmed: bool = False, now: datetime | None = None) -> Certainty:
    now = now or datetime.now(timezone.utc)
    ps, cs = _independent(proofs), _independent(against)
    if confirmed:
        return Certainty(1.0, "haute", len(ps), len(cs), "confirmé par Monsieur")
    if not ps:
        return Certainty(0.0, "basse", 0, len(cs), "aucune preuve")
    p = _combined(ps)
    if cs:
        mine, other = _weight(ps), _weight(cs)         # as many proofs on each side: half; ten against one: hardly touched
        p *= 1 - _combined(cs) * other / (mine + other)
    half, age = HALF_LIFE_DAYS.get(speed), None
    if half:
        dates = [x.at for x in ps if x.at]
        if dates:
            age = max(0.0, (now - max(dates)).total_seconds() / 86400)
            p *= .5 ** (age / half)
        else:
            p = min(p, CAP_UNDATED)
    band = "haute" if p >= HIGH - 1e-9 else "moyenne" if p >= MEDIUM - 1e-9 else "basse"
    return Certainty(round(p, 4), band, len(ps), len(cs), _why(ps, cs, half, age))


def _why(ps: list[Proof], cs: list[Proof], half, age) -> str:
    bits = []
    if cs:
        mine, other = [p.at for p in ps if p.at], [p.at for p in cs if p.at]
        newer = mine and other and (min(other) - max(mine)).days > APART_DAYS
        bits.append("une source plus récente dit autre chose" if newer else
                    "il existe une autre version" if len(cs) == 1 else f"{len(cs)} sources disent autre chose")
    if half and age is None:
        bits.append("date inconnue")
    elif half and age > half / 3:
        bits.append(f"dernière preuve il y a {_ago(age)}")
    origins = {p.origin for p in ps}
    if origins == {"deduit"}:
        bits.append("déduit, personne ne l'a dit")
    elif origins <= {"suppose", "deduit"}:
        bits.append("c'est une supposition, pas une affirmation")
    elif origins <= {"agent", *UNSURE}:
        bits.append("seulement rapporté par un agent")
    elif origins <= {"tiers", "agent", *UNSURE}:
        bits.append("une seule personne le dit, et ce n'est pas elle-même" if sum(p.origin == "tiers" for p in ps) == 1
                    else "dit par d'autres, pas par la personne")
    return ", ".join(bits) or f"{len(ps)} source(s) sûre(s)"


def _ago(days: float) -> str:
    if days < 60:
        return f"{round(days)} jours"
    return f"{round(days / 30.4)} mois" if days < 700 else f"{round(days / 365.25)} ans"


def phrase(c) -> str:
    """What the reader is told (a Certainty, or its annotated form): nothing when it is sure, else the doubt and why."""
    band, why = (c.get("band"), c.get("why")) if isinstance(c, dict) else (c.band, c.why) if c else (None, None)
    if band in (None, "haute"):
        return ""
    return f" ({'à confirmer' if band == 'moyenne' else 'incertain'} : {why})"


# ───────────────────────────── the proofs, read where they live ─────────────────────────────
# A confirmation is what the write gate recorded as such (derived_changes op = evidence); the other messages of an item
# are its context, and « supports » alone also carries the steps of a goal: neither is a second witness.
_ITEMS = """
    select d.item_id::text id, d.epistemic, d.derived_by, d.attributes, d.status, d.subject_entity_ids::text[] subjects,
           d.source_event_ids[1]::text ev, d.valid_from, d.source_object_ids::text[] objects
    from core.derived_items d where d.item_id = any(%s::uuid[])"""
_CONFIRMS = """
    select c.change_id, c.item_id::text id, p.value->>'source' ev
    from core.derived_changes c
    cross join lateral jsonb_array_elements(case when jsonb_typeof(c.provenance) = 'array' then c.provenance else '[]' end) p
    where c.item_id = any(%s::uuid[]) and c.op = 'evidence' and c.reverted_at is null and not c.staged
      and p.value->>'source_type' = 'event'"""
_EVENTS = """
    select e.event_id::text id, e.source, e.occurred_at at, e.payload->>'automated' automated, e.actor_identity_id::text actor,
           case when length(e.content) >= 40 then e.content_hash end hash
    from core.events e where e.event_id = any(%s::uuid[])"""
_WHO = """
    select s.identity_id::text id, s.is_self, l.entity_id::text who, w.entity_type speaker from core.source_identities s
    left join lateral (select entity_id from core.identity_links l where l.identity_id = s.identity_id
                       and l.status = 'confirmed' order by confidence desc limit 1) l on true
    left join core.entities w on w.entity_id = l.entity_id where s.identity_id = any(%s::uuid[])"""
# A message never changes (append-only), and finding one crosses every monthly partition: kept once read.
_SEEN: dict[str, dict] = {}
SEEN_MAX = 20000
_AGAINST = """
    select target_id a, source_id b from core.provenance where target_table = 'derived_items' and source_type = 'derived'
      and role = 'contradicts' and (target_id = any(%(i)s) or source_id = any(%(i)s))"""
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _ids(values) -> list[str]:
    return sorted({str(v).lower() for v in values if v and _UUID.fullmatch(str(v).lower())})


def enabled() -> bool:
    from . import organic
    return (organic.settings().get("kardex") or {}).get("certainty") == "on"


def _voice(r: dict) -> str | None:
    """An assistant that writes in a messaging app is an agent; an automatic e-mail (invoice, booking…) is the service's
    own record of what happened with it — neither is « someone who says so »."""
    if r["speaker"] in ("agent", "bot"):
        return "agent"
    return "service" if r["automated"] or r["speaker"] in ("service", "organization") else None


def _origin(r: dict) -> str:
    from . import acquisition
    a = r["attributes"] or {}
    m = acquisition.mode(epistemic=r["epistemic"], derived_by=r["derived_by"], attributes=a, subjects=r["subjects"],
                         source=r["source"])
    voice = _voice(r)
    if r["epistemic"] == "agent_reported" or m is None or voice == "agent":
        return "agent"
    if a.get("act") == "hypothesis":
        return "suppose"                                 # said as a supposition by whoever speaks
    o = ORIGIN.get(m, "agent")
    if o not in ("soi", "tiers"):
        return o
    if r["epistemic"] == "stated_owner":
        return "monsieur"
    if voice:
        return voice
    # « direct » is believed only when the speaker is the one the statement is about
    return "soi" if str(a.get("speaker_id") or "") in (r["subjects"] or []) and a.get("subject") != "owner" else "tiers"


def _about(r: dict, owner: str | None) -> set:
    if (r["attributes"] or {}).get("subject") == "owner":
        return {owner, *(r["subjects"] or [])}
    return {s for s in r["subjects"] or [] if s != owner}


def _opposes(mine: dict, other: dict, owner: str | None) -> bool:
    """Is a recorded contradiction one? Two thirds of a hand-read sample were not (23/12/2026): another person, another
    day, or simply an earlier state (last month's invoice)."""
    a, b = mine["row"], other["row"]
    pa, pb = _about(a, owner), _about(b, owner)
    if pa and pb and not pa & pb:
        return False
    da, db = (str((x["attributes"] or {}).get("on") or "")[:10] for x in (a, b))
    if da and db and da != db:
        return False
    p, q = mine["proofs"][0], other["proofs"][0]
    if a["at"] and b["at"]:
        if p.origin == q.origin == "service" and a["at"].date() != b["at"].date():
            return False                                 # each notice records its own day (one invoice after another)
        if p.source == q.source and (a["at"] - b["at"]).days >= CHANGED_DAYS:
            return False                                 # the same voice, later: it brings its own word up to date
        if (a["at"] - b["at"]).days > APART_DAYS:
            return BASE[q.origin] > BASE[p.origin]
    return True


def _source(r: dict, origin: str) -> str:
    a = r["attributes"] or {}
    if origin == "monsieur":
        return "monsieur"
    if origin == "agent":
        return "agent"                                   # agents read each other and Memory: one voice, never several
    if a.get("speaker_id"):
        return str(a["speaker_id"])
    if origin == "document":
        return f"document:{(r['objects'] or [None])[0] or r['hash'] or r['id']}"
    return f"{r['derived_by']}:{r['source'] or ''}" if origin in ("mesure", "observe") else r["hash"] or r["id"]


def _events(conn, ids) -> dict[str, dict]:
    ids = _ids(ids)
    lack = [i for i in ids if i not in _SEEN]
    if lack:
        if len(_SEEN) > SEEN_MAX:
            _SEEN.clear()
        _SEEN.update({r["id"]: dict(r) for r in conn.execute(_EVENTS, (lack,))})
    return {i: _SEEN[i] for i in ids if i in _SEEN}


def _own_proofs(conn, ids: list[str]) -> dict[str, dict]:
    """{item id: {"proofs", "row"}} — the statement itself, then each confirmation the write gate recorded."""
    rows = {r["id"]: dict(r) for r in conn.execute(_ITEMS, (ids,))}
    confirms = [dict(c) for c in conn.execute(_CONFIRMS, (ids,)) if c["id"] in rows]
    evs = _events(conn, [*(r["ev"] for r in rows.values()), *(c["ev"] for c in confirms)])
    types = {r["id"]: r["t"] for r in conn.execute("select entity_id::text id, entity_type t from core.entities where entity_id = any(%s::uuid[])",
             (_ids((r["attributes"] or {}).get("speaker_id") for r in rows.values()),))}
    for r in rows.values():
        e = evs.get(r["ev"]) or {}
        r.update(source=e.get("source"), automated=e.get("automated"), hash=e.get("hash"), at=e.get("at") or r["valid_from"],
                 speaker=types.get(str((r["attributes"] or {}).get("speaker_id"))))
    who = {w["id"]: w for w in conn.execute(_WHO, (_ids((evs.get(c["ev"]) or {}).get("actor") for c in confirms),))} if confirms else {}
    nobody = {"is_self": False, "who": None, "speaker": None}
    texts: dict[str, dict] = {i: {} for i in rows}
    out = {}
    for i, r in rows.items():
        o = _origin(r)
        p = Proof(o, _source(r, o), r["at"])
        if r["hash"]:
            texts[i][r["hash"]] = p.source
        out[i] = {"proofs": [p], "row": r}
    rounds: dict[tuple, list] = {}
    for c in confirms:
        if c["ev"] in evs:
            e = evs[c["ev"]]
            rounds.setdefault((c["id"], c["change_id"]), []).append({**e, **{k: (who.get(e["actor"]) or nobody)[k] for k in nobody}})
    for (i, _), said in sorted(rounds.items()):
        subs, found = rows[i]["subjects"] or [], []
        for e in said:
            person = e["who"]
            about_him = (rows[i]["attributes"] or {}).get("subject") == "owner"
            o = ("monsieur" if e["is_self"] else "agent" if e["source"] in AGENT_SOURCES or not person
                 else _voice(e) or ("soi" if person in subs and not about_him else "tiers"))
            src = "monsieur" if o == "monsieur" else "agent" if o == "agent" else person
            if e["hash"]:
                src = texts[i].setdefault(e["hash"], src)      # the same text passed on keeps its first source
            found.append(Proof(o, src, e["at"]))
        # one confirmation cites a whole exchange (a question and its answer): only its weakest voice is certain
        out[i]["proofs"].append(min(found, key=lambda p: BASE[p.origin]))
    return out


def _read(conn, item_ids) -> dict[str, dict]:
    """{item id: {"proofs", "against", "confirmed", "contested"}}"""
    ids = _ids(item_ids)
    if not ids:
        return {}
    own = _own_proofs(conn, ids)
    doubted = [i for i, x in own.items() if (x["row"]["attributes"] or {}).get("contested")
               or (x["row"]["attributes"] or {}).get("contested_by")]
    pairs: dict[str, set] = {i: set(_ids([(own[i]["row"]["attributes"] or {}).get("contested_by")])) for i in doubted}
    if doubted:
        for r in conn.execute(_AGAINST, {"i": doubted}):
            for x, y in ((r["a"], r["b"]), (r["b"], r["a"])):
                if x in pairs:
                    pairs[x].add(y)
    others = {j for s in pairs.values() for j in s}
    from . import entities
    owner = entities.owner_id(conn) if others else None
    known = {**own, **(_own_proofs(conn, sorted(others - set(own))) if others - set(own) else {})}
    out = {}
    for i, x in own.items():
        a, against = x["row"]["attributes"] or {}, []
        if i in pairs:
            linked = [known[j] for j in pairs[i] if j in known]
            alive = [k for k in linked if k["row"]["status"] in LIVE and _opposes(x, k, owner)]
            against = [p for k in alive for p in k["proofs"]]
            if not linked:                               # marked contested, and what contests it was not recorded
                against = [Proof("tiers", "?")]
        out[i] = {"proofs": x["proofs"], "against": against, "contested": bool(against),
                  "confirmed": x["row"]["derived_by"] == "owner.correction"}
    return out


def proofs_of(conn, item_ids) -> dict[str, list[Proof]]:
    return {i: x["proofs"] for i, x in _read(conn, item_ids).items()}


def for_items(conn, item_ids, *, speed: str = "J", now=None) -> dict[str, Certainty]:
    return {i: score(x["proofs"], against=x["against"], confirmed=x["confirmed"], speed=speed, now=now)
            for i, x in _read(conn, item_ids).items()}


def for_points(conn, points: list[dict], *, now=None) -> list[Certainty | None]:
    """One certainty per understanding point, from the items it cites, all together. A point whose sound items suffice is
    not made doubtful by one contested item among them; a hypothesis stays a hypothesis whatever it rests on."""
    read = _read(conn, [i for p in points for i in (p.get("items") or [])])
    out = []
    for p in points:
        xs = [read[k] for k in _ids(p.get("items") or []) if k in read]
        if not xs:
            out.append(None)
            continue

        def of(group):
            return score([q for x in group for q in x["proofs"]], against=[q for x in group for q in x["against"]],
                         confirmed=any(x["confirmed"] for x in group), now=now)
        best = max((of(g) for g in (xs, [x for x in xs if not x["contested"]]) if g), key=lambda c: c.score)
        if str(p.get("kind") or "").startswith("hypoth") and best.score > CAP_DEDUCED:
            best = Certainty(CAP_DEDUCED, "moyenne", best.independent, best.against, "hypothèse de Walter")
        out.append(best)
    return out


# ───────────────────────────── the values of a person's card ─────────────────────────────
SOURCES = (("arbre", "document"), ("carnet", "carnet"), ("vœux", "observe"), ("kardex_legacy", "agent"))
REFS = {"genealogy": "document", "contact": "carnet", "wish": "observe"}        # a source named by its reference
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
BIRTH = ("naissance", "anniversaire")
_DATE = re.compile(r"(?:(\d{4}))?-?(?:(\d\d)(?:-(\d\d))?)?")


def _date_parts(v) -> tuple:
    m = _DATE.fullmatch(str(v or "").strip())
    return m.groups() if m else (None, None, None)


def agree(key: str, a, key_b: str, b) -> bool | None:
    """Do two values say the same? None when they cannot be compared (a year alone against a day and month)."""
    from . import properties
    if key in BIRTH and key_b in BIRTH:
        both = [(x, y) for x, y in zip(_date_parts(a), _date_parts(b)) if x and y]
        return all(x == y for x, y in both) if both else None
    return properties.fold(a) == properties.fold(b)


def for_properties(conn, props: dict, *, keys=None, now=None) -> dict[str, list[tuple[dict, Certainty]]]:
    """{key: [(entry, Certainty)…]} for the values still standing, the surest first. Another value of something true once
    and for all is a contradiction; a birth date and a birthday are compared on what both of them say."""
    from . import properties
    live = {k: [e for e in v if e.get("status") in ("current", "contested", "legacy")] for k, v in (props or {}).items()}
    wanted = {k for k in live if live[k] and (keys is None or k in keys)}
    need = wanted | ({k for k in BIRTH if live.get(k)} if wanted & set(BIRTH) else set())
    read = _read(conn, [r for k in need for e in live[k] for r in e.get("refs") or [] if _UUID.fullmatch(str(r))])

    def proofs(e: dict) -> list[Proof]:
        at = _when(e.get("last_confirmed") or e.get("stated_at"))
        # one entry gathers every source that says this value: the first one names it, all of them count
        refs = [str(r) for r in e.get("refs") or []]
        got = [p for r in refs for p in (read.get(r.lower()) or {}).get("proofs", [])]
        if e.get("basis") == "déduction":
            got = [Proof("deduit", p.source, p.at) for p in got]
        if e.get("source") != "memory":
            src = str(e.get("source") or "?")
            got.append(Proof(next((o for w, o in SOURCES if w in src), "agent"), src, at))
        for r in refs:
            origin = REFS.get(r.partition(":")[0]) if ":" in r else None
            if origin and all(p.origin != origin for p in got):
                got.append(Proof(origin, r.partition(":")[0], at))
        return got or [Proof("agent", "agent", at)]
    out = {}
    for k in wanted:
        others = [(k2, e2) for k2 in (BIRTH if k in BIRTH else (k,)) for e2 in live.get(k2) or []]
        rows = []
        for e in live[k]:
            mine, against = proofs(e), []
            if properties.nature(k) == "durable":
                for k2, e2 in others:
                    same = agree(k, e["value"], k2, e2["value"]) if e2 is not e else None
                    if same is False:
                        against += proofs(e2)
                    elif same and (k2 == k or k == "anniversaire"):   # a birthday alone does not prove the year
                        mine = mine + proofs(e2)
            confirmed = any((read.get(str(r).lower()) or {}).get("confirmed") for r in e.get("refs") or [])
            rows.append((e, score(mine, against=against, speed=properties.speed(k), confirmed=confirmed, now=now)))
        out[k] = sorted(rows, key=lambda x: -x[1].score)
    return out


def for_property(conn, entity_id: str, key: str, props: dict | None = None, *, now=None) -> list[tuple[dict, Certainty]]:
    from . import properties
    props = properties.of(conn, entity_id) if props is None else props
    return for_properties(conn, props, keys=(key,), now=now).get(key, [])


def _when(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def annotate(conn, props: dict) -> dict:
    """The same properties, each standing value carrying how sure it is ({"band", "why", "score"}), the surest first —
    what properties.lines and the card's readers show. Setting off: the very same object, nothing read."""
    if not props or not enabled():
        return props
    out = dict(props)
    for k, rows in for_properties(conn, props).items():
        done = {id(e) for e, _ in rows}
        out[k] = [{**e, "certainty": {"band": c.band, "why": c.why, "score": c.score}} for e, c in rows] \
            + [e for e in props[k] if id(e) not in done]
    return out


def points_said(conn, points: list[dict], kind: str | None) -> list[str]:
    """The doubt to add after each point of a person's understanding (nothing on projects and tools: what agents did is
    reported by agents, saying so on every line would teach nothing)."""
    if kind not in ("person", "relation") or not points or not enabled():
        return [""] * len(points)
    return [phrase(c) for c in for_points(conn, points)]
