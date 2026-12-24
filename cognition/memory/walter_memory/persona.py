"""What is served of a person for one question (lot 2, 23/12/2026): the pieces known of them — properties, points of
their understanding and of the relation, plain facts — the ones that answer first, within the size the question asks.

The opened drawers (drawers.py) say how much to show, what is missing, and which subjects matter when the question does not
name them (« comment lui annoncer… »); the order comes from the question itself: every piece is compared with it by the
Router's rerank poste (one short call, no subscription), as the rest of Memory does. Measured on 103 questions about an
invented person of 70 facts (bench/kardex): the fact that answers is in the first 8 for 69 with the drawers' words and the
local vectors, 91 with the rerank. Without it (refused, late) the local order serves. Nothing is written."""
import logging
import os
import re
from dataclasses import dataclass, field

from . import certainty, drawers as _d, privacy
from .drawers import SIZES, Choice, plain, words_in

PROP_DRAWERS = {
    "naissance": "identite.naissance", "anniversaire": "identite.naissance", "lieu_naissance": "identite.naissance",
    "deces": "identite.deces", "lieu_deces": "identite.deces", "langues": "identite.langues",
    "nationalite": "identite.nationalites_et_statut", "surnoms": "identite.surnoms_et_pseudos", "sexe": "identite.genre",
    "telephone": "identite.coordonnees", "email": "identite.coordonnees", "adresse": "mode_de_vie.lieu_de_vie",
    "localisation": "mode_de_vie.position_actuelle", "residence": "mode_de_vie.lieu_de_vie", "pays": "mode_de_vie.lieu_de_vie",
    "metier": "travail_et_competences.metier", "entreprise": "travail_et_competences.employeur_ou_entreprise",
    "acces": "mode_de_vie.logement"}
ALSO = {"mode_de_vie.position_actuelle": ("mode_de_vie.lieu_de_vie",), "mode_de_vie.lieu_de_vie": ("mode_de_vie.position_actuelle",)}
RECENT = "en_ce_moment.dernier_vrai_echange"
NOT_FACTS = ("summary", "doc_section", "visit", "work_session")     # and every finance_*: sums, never someone's trait
MAX_FACTS = 2000
CLOSE = 0.15                  # local order only: below this closeness a piece is not about the question
ANSWERS = 0.10                # rerank: below this share of the best score, a piece is not about the question
RERANK_MIN, RERANK_MAX, RERANK_S = 7, 150, 1.5        # pieces compared, seconds waited
USUAL_MAX = 900               # the usual card (question not understood) stops here


log = logging.getLogger(__name__)


def enabled() -> bool:
    from . import organic
    return (organic.settings().get("kardex") or {}).get("drawers") == "on"


@dataclass
class Piece:
    text: str
    line: str
    source: str
    aspect: str = ""
    near: float = 0.0
    items: list = field(default_factory=list)
    at: str = ""
    drawer: str | None = None         # a property's own drawer
    kind: str = "fact"
    point: dict | None = None
    score: float = 0.0
    hit: bool = False
    cls: str = "cloud_allowed"


def _stems(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z0-9]{4,}", text)}


_POINTS: dict = {}


def _points(conn, key: str, qvec) -> list[Piece]:
    from . import search, understanding
    u = understanding.current(conn, key)
    if not u or not privacy.cloud_readable(u["cls"]) or not u["points"]:
        return []
    k = (key, u["version"], len(u["points"]))
    if k not in _POINTS:
        if len(_POINTS) > 200:
            _POINTS.clear()
        _POINTS[k] = search.embed([f"{p.get('aspect') or ''} : {p.get('text') or ''}" for p in u["points"]])
    near = _POINTS[k] @ qvec
    return [Piece(p.get("text") or "", "", key, p.get("aspect") or "", float(near[i]), list(p.get("items") or []),
                  str(p.get("latest") or ""), drawer=p.get("drawer"), kind="point", point=p, cls=u["cls"]) for i, p in enumerate(u["points"])]


def _facts(conn, entity_id: str, qvec, max_privacy: str) -> list[Piece]:
    from . import search
    return [Piece(r["content"], "", f"item:{r['id']}", near=float(r["near"] or 0), items=[r["id"]],
                  at=f"{r['at']:%Y-%m-%d}" if r["at"] else "", cls=r["cls"]) for r in conn.execute("""
        select d.item_id::text id, d.content, coalesce(d.valid_from, d.created_at) at, d.privacy_class cls, 1 - (c.embedding <=> %s::vector) near
        from core.derived_items d
        left join search.chunks c on c.kind = 'derived' and c.ref_id = d.item_id and c.chunk_no = 0
        where d.subject_entity_ids @> array[%s::uuid] and d.generation = 'g1' and d.status in ('derived', 'verified')
          and (d.valid_to is null or d.valid_to > now()) and d.privacy_class = any(%s)
          and d.kind <> all(%s) and d.kind not like 'finance%%' and not coalesce((d.attributes->>'quarantined')::boolean, false)
        order by at desc nulls last limit %s""",
        (search.vec(qvec), entity_id, privacy.allowed_classes(max_privacy), list(NOT_FACTS), MAX_FACTS))]


def _props(props: dict, *, cloud: bool, keys=None) -> list[Piece]:
    from . import properties
    out = []
    for k in props:
        drawer = PROP_DRAWERS.get(k)
        if keys is not None and drawer not in keys:
            continue
        ls = properties.lines(props, cloud=cloud, keys=(k,), past=3)
        if ls:
            out.append(Piece(" ".join(ls), "\n".join(ls), f"property:{k}", properties.label(k), drawer=drawer, kind="property"))
    return out


def _ordinary(p: Piece) -> bool:
    """Clearly about an ordinary subject. What no drawer recognises is not: no list of words knows every illness."""
    if privacy.discreet(p.aspect, p.text):
        return False
    of = {p.drawer} if p.drawer else set(words_in(plain(f"{p.aspect} {p.text}")))
    return bool(of) and not any(_d.drawers()[k].sensitive for k in of)


def _said(message: str, choice: Choice) -> str:
    """The question, with the subject it opens in plain words (« elle fait quoi dans la vie » → métier)."""
    subject = ", ".join(_d.drawers()[k].label.lower() for k in choice.keys[:3])
    return f"{message} ({subject})" if subject else message


def _order(message: str, pieces: list[Piece]) -> dict[int, float]:
    """{piece index: closeness to the question} by the rerank poste; {} when it cannot answer in time."""
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("WALTER_BENCH_RERANK"):
        return {}
    from . import llm
    cls = "redacted_cloud" if any(p.cls != "cloud_allowed" for p in pieces) else "cloud_allowed"
    try:
        r = llm.rerank(message, [f"{p.aspect} : {p.text}"[:600] if p.aspect else p.text[:600] for p in pieces], top_n=len(pieces),
                       processor="context.person_rerank", privacy_class=cls, budget="recurring", timeout=RERANK_S)
        return {x["index"]: float(x["relevance_score"]) for x in r.get("results") or [] if 0 <= x["index"] < len(pieces)}
    except Exception as e:  # noqa: BLE001 — the local order serves
        log.info("person rerank unavailable: %s", type(e).__name__)
        return {}


def _pick(pieces: list[Piece], choice: Choice, message: str, names) -> tuple[list[Piece], set[str]]:
    """(the pieces that answer, the closest first; the drawers among the opened ones that have something)."""
    asked = _stems(_d._unnamed(message, names))
    held, near = set(), []
    for p in pieces:
        text = plain(f"{p.aspect} {p.text}")
        hit = {p.drawer: 12} if p.drawer in choice.keys else words_in(text, choice.keys) if choice.keys else {}
        held |= set(hit)
        rank = max((min(n, 12) / 12 * (1 - 0.08 * choice.keys.index(k)) for k, n in hit.items()), default=0)
        shared = len(asked & _stems(text))
        p.hit = bool(hit)
        p.score = 0.45 * rank + p.near + 0.12 * min(shared, 3) + (0.06 if p.kind == "point" else 0)
        if p.kind == "property":
            p.score += 2
        near.append(p)
    near.sort(key=lambda p: (-p.score, p.source))
    first = [p for p in near if p.kind == "property" and p.hit]
    rest = [p for p in near if p not in first]
    if choice.size == "ligne" and first:              # a recorded value answers it (birth, address): nothing to order
        return first + [p for p in rest if p.hit], held
    got = _order(_said(message, choice), rest[:RERANK_MAX]) if len(rest) >= RERANK_MIN else {}
    if not got:
        return first + [p for p in rest if p.hit or p.near >= CLOSE], held
    top = max(got.values()) or 1e-9
    place = {i: n for n, i in enumerate(sorted(got, key=lambda i: -got[i]))}
    out = []
    for i, p in enumerate(rest[:RERANK_MAX]):
        x = got.get(i, 0.0)
        if x < ANSWERS * top and not p.hit:
            continue
        # the question decides; the drawers bring in what it implies without saying it
        p.score = 2 / (3 + place.get(i, len(rest))) + (1 / (6 + i) if p.hit else 0)
        out.append(p)
    return first + sorted(out, key=lambda p: (-p.score, p.source)), held


def _fresh(kept: list[Piece], p: Piece) -> bool:
    """Not already said: a fact a kept point rests on, or nearly the same words."""
    a = _stems(plain(p.text))
    for k in kept:
        if p.kind == "fact" and k.kind == "point" and set(p.items) & set(map(str, k.items)):
            return False
        b = _stems(plain(k.text))
        if a and b and len(a & b) / min(len(a), len(b)) >= 0.75:
            return False
    return True


def _lines(conn, picked: list[Piece]) -> None:
    from . import understanding
    pts = [p for p in picked if p.kind == "point"]
    facts = [p for p in picked if p.kind == "fact"]
    corr = understanding._corrections(conn, [p.point for p in pts]) if pts else {}
    for p, doubt in zip(pts, certainty.points_said(conn, [p.point for p in pts], "person")):
        true = understanding.true_said(p.point)
        until = (f", {true}" if true else "") + (f", preuves jusqu'au {p.at}" if p.at else "")
        p.line = f"- {p.text} [{p.point.get('kind', 'interprétation')}{until}]{doubt}{understanding._flag(p.point, corr)}"
    sure = certainty.for_items(conn, [p.items[0] for p in facts]) if facts and certainty.enabled() else {}
    for p in facts:
        p.line = f"- {re.sub(chr(10), ' ', p.text)[:320]} [fait{', ' + p.at if p.at else ''}]{certainty.phrase(sure.get(p.items[0]))}"


def serve(conn, entity_id: str, message: str, choice: Choice, *, name: str = "", names=(), max_privacy: str = "cloud_allowed",
          sure: bool = True, props: dict | None = None, budget: int | None = None) -> dict:
    """{"lines", "sources", "empty": [labels], "others": [domain labels], "tokens"}. `choice` without drawer: only the
    pieces close to the question, to put before the usual card. `sure` False (the person is only probably the right one):
    nothing sensitive or intimate is shown."""
    from . import properties, read_policy, search, understanding
    from .context import tokens
    budget = budget or SIZES[choice.size]
    names = [n for n in {name, *names} if n]
    text = _d._unnamed(message, names)
    qvec = search.embed([text or message or name])[0]
    keys = {*choice.keys, *(a for k in choice.keys for a in ALSO.get(k, ()))}
    cloud = max_privacy != "local_only" and not read_policy._reasoning_full()
    pieces = [*_points(conn, f"entity:{entity_id}", qvec), *_points(conn, f"bond:{entity_id}", qvec),
              *_facts(conn, entity_id, qvec, max_privacy)]
    gate = " ".join([message, *(_d.drawers()[k].label for k in choice.keys if _d.drawers()[k].sensitive)])
    comm = understanding.is_comm_intent(message)
    shown, held = understanding._discreet_gate([{"aspect": p.aspect, "text": p.text, "i": i} for i, p in enumerate(pieces)],
                                               gate, comm_context=comm)
    pieces = [pieces[x["i"]] for x in shown]
    if keys:
        if props is None:
            props = certainty.annotate(conn, properties.of(conn, entity_id))
        pieces += _props(props, cloud=cloud, keys=keys)
        if not cloud:                                 # what the family tree says of them, by calculation (kinship.py)
            from . import kinship
            pieces += [Piece(l, l, "genealogy", drawer=d, kind="property") for d, l in kinship.for_drawers(conn, entity_id, choice.keys)]
    if not sure:
        pieces = [p for p in pieces if _ordinary(p)]
    picked, have = _pick(pieces, choice, message, names)
    kept: list[Piece] = []
    room = {"ligne": 3, "resume": 14, "detail": 36}[choice.size] if choice.keys else 8
    for p in picked:
        if len(kept) >= room:
            break
        if _fresh(kept, p):
            kept.append(p)
    _lines(conn, kept)
    out, used, src = [], 0, []
    if choice.size == "ligne" and not any(p.kind == "property" for p in kept):
        budget = max(budget, 2 * SIZES["ligne"])      # a property says it in one line, plain facts need two or three
    for i, p in enumerate(kept):
        cost = tokens(p.line)
        if used + cost > budget and i:
            continue                                  # a shorter one may still fit
        out.append(p.line)
        used += cost
        src.append(p)
    empty = [] if not choice.keys else [_d.drawers()[k].label for k in choice.keys[:2]
                                       if k not in have and not (ALSO.get(k) and set(ALSO[k]) & have)]
    return {"lines": out, "sources": [p.source for p in src], "empty": empty, "tokens": used, "held": held,
            "known": len(pieces)}


def said_empty(r: dict, choice: Choice, name: str) -> str | None:
    """What was asked for and is not known: said, never filled with something else."""
    if not choice.keys or not r["empty"] or (r["lines"] and len(r["empty"]) < min(2, len(choice.keys))):
        return None
    return f"- rien de connu dans sa fiche sur : {', '.join(x.lower() for x in r['empty'])} (chercher les messages : memory_search)"
