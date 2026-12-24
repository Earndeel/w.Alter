"""Entity resolution (Kardex organique, 02/12/2026): which entities of the owner's world a message refers to.

One generic, deterministic mechanism for every reader (Context's preflight, the digest Decision reads, the engine's
tools): it finds the references a message makes and, for each, the candidate entities with how sure it is. It never
writes: a probable resolution is never turned into an identity, an alias or a merge (those stay the identity layer's,
traceable and reversible). When it cannot settle, it keeps the candidates and says why, so that Walter Decision (the
`memory.entity_ref` signal, asked only then, in the preflight's own call) or the engine settles it.

References (`references`):
  name        a known name or alias (whole words), or a capitalised word that is not a common word: « Elie »,
              « Eli » (a voice transcript), « Jo », « Malo » — any entity type (people, projects, groups, services,
              places), file paths and door markers excluded (context.owner_words / NOT_A_NAME)
  role        « mon client », « ma comptable », « le fabricant », optionally qualified: « le client pour la joaillerie »
  (pronouns and « il / elle / lui » stay digest.implicit_reference: previous exchange, last contact who wrote)

Candidates (`candidates`), scored from what Memory already holds, cheapest first:
  name        exact name or alias 1.0 · first name 0.9 · same phonetic key (French, accents and silent endings
              dropped: Eli ≡ Elie ≡ Élie) 0.85 · close spelling (≥ 0.84 similarity) · contained in a project's name
  activity    people: messages exchanged (log scale) and the last contact (≤ 7 days, ≤ 30 days)
  thread      named in the previous exchange (the conversation goes on about them)
  role        the entity's current knowledge says the role (« client », « fabricant »…), and the qualifier when given
              (« joaillerie » in its knowledge or in the projects it is involved in, relation `involves`)
Status: certain (one candidate, exact, or far ahead) · probable (ahead, but by spelling, sound or role: say it as an
assumption) · ambiguous (several close: ask, or let Decision choose among them) · impossible (nothing known).
Measured cost: names in memory (refreshed every 10 min), one indexed query per role reference (~60 ms).
"""
from __future__ import annotations

import math
import re
import time
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher

from . import privacy
from .db import connection

TTL_S = 600
MAX_REFS = 4
MAX_CANDIDATES = 4
SIM_MIN = 0.84                     # spelling similarity under which a name is not a candidate
TYPES_FR = {"person": "personne", "project": "projet", "group": "groupe", "service": "service", "place": "lieu",
            "organization": "organisation", "agent": "agent", "bot": "bot"}
# role nouns (singular stem → the regex that finds it in knowledge); the owner's own words, French first
ROLES = {
    "client": r"clients?|clientes?", "fournisseur": r"fournisseurs?", "fabricant": r"fabricants?",
    "prestataire": r"prestataires?", "associé": r"associ[ée]e?s?", "partenaire": r"partenaires?",
    "comptable": r"comptables?|expert[- ]comptable", "avocat": r"avocate?s?", "notaire": r"notaires?",
    "banquier": r"banqui[eè]re?s?|conseill[eè]re? bancaire", "développeur": r"d[ée]v(eloppeu[rs]e?)?s?",
    "graphiste": r"graphistes?", "monteur": r"monteu[rs]e?s?", "designer": r"designers?", "agent": r"agents?",
    "coach": r"coachs?", "médecin": r"m[ée]decins?|docteur", "dentiste": r"dentistes?",
    "propriétaire": r"propri[ée]taires?|proprio", "locataire": r"locataires?", "colocataire": r"colocs?|colocataires?",
    "patron": r"patron(ne)?s?|boss", "collègue": r"coll[eè]gues?", "employé": r"employ[ée]e?s?|salari[ée]e?s?",
    "voisin": r"voisine?s?", "ami": r"ami(e)?s?|pote|copine?|copain", "frère": r"fr[eè]res?|frangin|fr[ée]rot",
    "sœur": r"s(œ|oe)urs?|frangine", "mère": r"m[eè]re|maman", "père": r"p[eè]re|papa", "cousin": r"cousine?s?",
    "oncle": r"oncles?|tontons?", "tante": r"tantes?|tatas?|taties?",
    "grand-père": r"grands?[- ]p[eè]res?|papy|papi", "grand-mère": r"grands?[- ]m[eè]res?|mamie|mamy",
    "neveu": r"neveux?", "nièce": r"ni[eè]ces?", "fils": r"fils", "fille": r"fille", "femme": r"femme|[ée]pouse",
    "mari": r"mari|[ée]poux", "copine": r"copine|petite amie", "investisseur": r"investisseu[rs]e?s?",
}
_ROLE_WORDS = "|".join(f"(?:{rx})" for rx in sorted(ROLES.values(), key=len, reverse=True))
_ROLE_OF_OWNER = {k: re.compile(rf"(?i)\b(?:{rx})\s+(?:de|d'|pour)\s+monsieur\b|\bmonsieur\b.{{0,40}}\b(?:son|sa|ses)\s+(?:{rx})\b")
                  for k, rx in ROLES.items()}
TYPE_CUE = {"project": r"projets?|site|boutique|marque|appli(?:cation)?", "group": r"groupes?|conv(?:ersation)?",
            "service": r"services?|outil|plateforme|compte", "place": r"lieu|endroit|ville|resto|restaurant"}
ROLE_REF = re.compile(rf"(?i)\b(?P<det>mon|ma|mes|notre|nos|le|la|les|au|aux|du|ce|cette|l')\s*(?P<role>{_ROLE_WORDS})\b"
                      r"(?:\s+(?:pour|de|du|des|sur|chez|dans|qui fait|qui fabrique|qui s'occupe de)\s+"
                      r"(?:la |le |l'|les |mes |ma |mon |son |sa |ses )?(?P<qual>[\w'’-]{3,}(?:\s+[\w'’-]{4,})?))?")
QUAL_STOP = {"la", "le", "les", "l", "mon", "ma", "mes", "son", "sa", "ses", "projets", "faire", "fait", "travail", "boulot", "projet", "truc", "chose", "moment", "temps", "semaine", "mois"}


# ───────────────────────────── normalisation ─────────────────────────────
def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def phonetic(s: str) -> str:
    """A French sound key: what a voice transcript or a hasty spelling keeps of a name (Eli = Elie = Élie,
    Mathieu = Matthieu, Kevin = Kévin, Raphaël = Rafael). Coarse on purpose: it only proposes candidates."""
    s = fold(s).replace(" ", "")
    for a, b in (("ph", "f"), ("qu", "k"), ("ck", "k"), ("sch", "ch"), ("sh", "ch"), ("eau", "o"), ("au", "o"), ("ou", "u"),
                 ("ai", "e"), ("ei", "e"), ("ae", "a"), ("oe", "e"), ("y", "i"), ("w", "v"), ("z", "s"), ("th", "t")):
        s = s.replace(a, b)
    s = re.sub(r"c(?=[eiy])", "s", s)
    s = re.sub(r"g(?=[ei])", "j", s)
    s = s.replace("gu", "g").replace("ch", "x").replace("c", "k")
    s = re.sub(r"(?<=[a-z])h", "", s).lstrip("h")
    s = re.sub(r"(.)\1+", r"\1", s)
    s = re.sub(r"(?<=.)[estdx]+$", "", s) or s
    return s


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, fold(a), fold(b)).ratio()


# ───────────────────────────── the names Memory knows ─────────────────────────────
_CACHE: dict = {"at": 0.0, "rows": [], "by_fold": {}, "by_first": {}, "by_phon": {}}
FRESH_S = 5                      # find(fresh=True): the index is read again at most this often
TALK_MIN = 20                    # messages from which someone is « a person Monsieur talks with »


def _index() -> dict:
    """Every active entity's names, with the people's activity (messages, last contact) — refreshed every 10 min."""
    if _CACHE["rows"] and time.time() - _CACHE["at"] < TTL_S:
        return _CACHE
    with connection() as conn:
        rows = conn.execute("""
            select e.entity_id::text id, e.entity_type type, e.canonical_name name, e.aliases, e.status = 'active' as active,
                   e.attributes->'qualification'->>'nature' nature, e.attributes->>'project_key' project_key, e.attributes->>'named_by' named_by,
                   e.privacy_class, e.created_at, coalesce(b.messages, 0) messages, b.last_contact
            from core.entities e left join kardex.relationship_baselines b
              on b.entity_id = e.entity_id and b.window_name = 'all'
            where e.status <> 'merged' and e.entity_type <> 'agent'
              and coalesce(e.attributes->>'is_self', 'false') <> 'true' order by e.created_at""").fetchall()
        me = conn.execute("""select l.entity_id::text from core.identity_links l join core.source_identities s
                             on s.identity_id = l.identity_id where s.is_self limit 1""").fetchone()
        own = conn.execute("select canonical_name, aliases from core.entities where entity_id = %s", (me["entity_id"],)).fetchone() if me else None
    owner = me["entity_id"] if me else None
    owner_raw = [own["canonical_name"], *(own["aliases"] or [])] if own else []
    owner_names = {fold(n) for n in owner_raw if " " in fold(n)}
    owner_first_names = {
        fold(n).split()[0]
        for n in owner_raw
        if fold(n) and len(fold(n).split()[0]) >= 3
        and fold(n).split()[0] not in ("monsieur", "moi", "owner", "apprentissage", "famille", "finances", "repas", "week", "jours")
        and "@" not in n
    }
    by_fold, by_first, by_phon, latent, by_key = {}, {}, {}, {}, {}
    kept = []
    for r in rows:
        if r["id"] == owner:
            continue
        r = dict(r)
        names = {n for n in [r["name"], *(r["aliases"] or [])] if n and not re.match(r"^[@+\d]", n) and len(fold(n)) >= 2}
        r["names"] = sorted(names)
        kept.append(r)
        if r["project_key"]:
            by_key.setdefault(r["project_key"], r["id"])
        if not r["active"] or r["type"] == "topic":     # latent (or a subject, whose name is made of ordinary words): found by
                                                        # its exact name only, behind any active entity
            for n in names:
                latent.setdefault(fold(n), set()).add(r["id"])
            continue
        for n in names:
            f = fold(n)
            by_fold.setdefault(f, set()).add(r["id"])
            if r["type"] == "person":
                first = f.split()[0] if f else ""
                if len(first) >= 2:
                    by_first.setdefault(first, set()).add(r["id"])
                    by_phon.setdefault(phonetic(first), set()).add(r["id"])
                by_phon.setdefault(phonetic(f), set()).add(r["id"])
    _CACHE.update(at=time.time(), rows=kept, by_id={r["id"]: r for r in kept}, by_fold=by_fold, by_first=by_first,
                  by_phon=by_phon, latent=latent, by_key=by_key, owner=owner, owner_names=owner_names,
                  owner_first_names=owner_first_names)
    for k in ("talkers", "ambiguous_talkers", "project_names", "lower_rx", "family"):
        _CACHE.pop(k, None)
    return _CACHE


def warm() -> None:
    _index()


def expire() -> None:
    """The registry changed: read the names again at the next reference."""
    _CACHE["at"] = 0.0


# ───────────────────────────── the lookups every reader shares (one index, 02/12/2026) ─────────────────────────────
def find(name: str, types: tuple | list | None = ("person",), *, first: bool = True, latent: bool = True,
         fresh: bool = False) -> list[dict]:
    """The entities this name designates, the most exchanged with first: exact name or alias (accents, case and
    punctuation ignored) → else, for people, the name as whole words inside a longer one (a first name). A latent
    entity only when no active one bears the exact name. Never merged: each is one entity."""
    f = fold(name)
    if len(f) < 2:
        return []
    for _ in range(2):           # fresh: a name nobody bears is looked up once more in a re-read index (just created)
        idx = _index()
        ok = lambda i: i in idx["by_id"] and (types is None or idx["by_id"][i]["type"] in types)   # noqa: E731
        ids = [i for i in idx["by_fold"].get(f, ()) if ok(i)]
        if not ids and first and (types is None or "person" in types):
            p = f" {f} "
            ids = [r["id"] for r in idx["rows"] if r["active"] and r["type"] == "person" and f" {fold(r['name'])} ".find(p) >= 0]
        if not ids and latent:
            ids = [i for i in idx["latent"].get(f, ()) if ok(i)]
        if ids or not fresh or time.time() - idx["at"] < FRESH_S:
            break
        expire()
    return sorted((idx["by_id"][i] for i in ids), key=lambda r: (-r["messages"], r["created_at"]))


# the owner spoken of by himself, and the part of what is understood of him it calls for (understanding.OWNER_USES)
OWNER_SELF = (
    ("habit", r"mes (habitudes?|rythmes?|horaires?|routines?)|quand est-ce que je (travaille|sors|dors)"),
    ("objective", r"mes (objectifs?|buts?|priorités?|ambitions?)|ce que je (vise|cherche à)"),
    ("decision", r"mes (décisions?|choix)|(ce|qu.est[- ]ce) que j.ai (décidé|tranché|choisi)"),
    ("preference", r"mes (préférences?|goûts?)|ce que (j.aime|je préfère|je veux pas|je refuse)"),
    ("behaviour", r"ma (façon|manière) de( \w+)?|comment je (travaille|décide|fonctionne|demande)"),
    ("problem", r"mes (problèmes?|blocages?|difficultés?)|ce qui (me )?(bloque|coince)"),
    ("", r"ce que tu (sais|comprends|as compris|retiens) (de|sur) moi|que sais[- ]tu (de|sur) moi|ton analyse de moi"),
)


def owner_dimensions(text: str) -> list[str] | None:
    """The dimensions of the owner a message asks about ([] = him as a whole, None = he does not speak of himself)."""
    hits = [u for u, rx in OWNER_SELF if re.search(rf"(?i)\b(?:{rx})(?!\w)", text or "")]
    return None if not hits else [u for u in hits if u]


def is_owner(name: str) -> bool:
    """The owner's own full name: never someone else, even when another account bears it."""
    return fold(name) in _index()["owner_names"]


def get(entity_id: str) -> dict | None:
    return _index().get("by_id", {}).get(str(entity_id))


def talkers() -> list[tuple[str, str]]:
    """(lowercase name, entity_id) of the people Monsieur talks with; a name two of them bear is the most spoken with's."""
    idx = _index()
    if "talkers" not in idx:
        best: dict[str, dict] = {}
        for r in idx["rows"]:
            if r["type"] == "person" and r["messages"] >= TALK_MIN:
                for n in r["names"]:
                    if len(n) >= 3 and (n.lower() not in best or best[n.lower()]["messages"] < r["messages"]):
                        best[n.lower()] = r
        idx["talkers"] = sorted((n, r["id"]) for n, r in best.items())
    return idx["talkers"]


def ambiguous_talkers() -> dict[str, list[dict]]:
    """Folded bare names (>=3 chars) that collide across >=2 talkers OR with the owner's own first name (e.g. 'lucas').
    Callers (context.people_in) must NOT silently auto-bind these bare names to a single contact without disambiguation."""
    idx = _index()
    if "ambiguous_talkers" not in idx:
        by_name: dict[str, dict[str, dict]] = {}
        for r in idx["rows"]:
            if r["type"] == "person" and r["messages"] >= TALK_MIN:
                for n in r["names"]:
                    f = fold(n)
                    if len(f) >= 3:
                        by_name.setdefault(f, {})[r["id"]] = r
                        first = f.split()[0]
                        if len(first) >= 3:
                            by_name.setdefault(first, {})[r["id"]] = r
        own_first = idx.get("owner_first_names") or set()
        amb: dict[str, list[dict]] = {}
        for f, ents in by_name.items():
            # Ambiguous if multiple distinct talkers share this name OR a single-word name collides with the owner
            if len(ents) > 1 or (" " not in f and f in own_first):
                cands = sorted(ents.values(), key=lambda x: -x["messages"])
                if " " not in f and f in own_first:
                    cands = [{"id": idx.get("owner"), "name": "Monsieur (propriétaire)", "messages": 0, "is_owner": True}, *cands]
                amb[f] = cands
        idx["ambiguous_talkers"] = amb
    return idx["ambiguous_talkers"]


LEAD = 0.2                       # on _activity's scale: five times more messages, or kin


def _family() -> list[dict]:
    """The owner's kin as his family tree declares them: [{id, kin}], kept with the index."""
    idx = _index()
    if "family" not in idx:
        from . import entities
        with connection() as conn:
            fam = entities.family(conn, idx["owner"], limit=1000) if idx.get("owner") else []
        idx["family"] = [{"id": f["id"], "kin": f["kin"] or ""} for f in fam]
    return idx["family"]


def _kin() -> dict[str, int]:
    """{entity_id: kinship rank} of the close ones."""
    from .entities import kin_rank
    return {f["id"]: k for f in _family() if (k := kin_rank(f["kin"])) < 45}


def _own_kin(ref: dict) -> dict[str, tuple[float, str]]:
    """« ma sœur », « mon père », « ma tante (maternelle) », « mes cousins »: who the family tree says, when it says it
    ([kardex] drawers = "on"). Several: those in touch with the owner when there are some, the tree being wider than his
    life. A parent's cousin is not « mon cousin »."""
    from . import persona
    from .entities import kin_rank
    rx = ROLES.get(ref["role"])
    if not rx or not re.match(r"(?i)(mon|ma|mes|notre|nos)\b", ref["text"]) or not persona.enabled():
        return {}
    side = next((w for w in ("maternel", "paternel") if w in ref.get("side", "")), None)
    known = _index()["by_id"]
    hits = [f for f in _family() if f["id"] in known and re.fullmatch(
        rf"(?i)(?:{rx})(?: germaine?)?(?: (?:mat|pat)ernel(?:le)?)?", f["kin"]) and (not side or side in f["kin"])]
    if len(hits) > 1:
        met = [f for f in hits if known[f["id"]]["messages"]]
        hits = met or sorted(hits, key=lambda f: kin_rank(f["kin"]))
    return {f["id"]: (1.0, f"{f['kin']} dans l'arbre familial") for f in hits}


def kin_groups(text: str) -> list[tuple[str, list[str]]]:
    """[(« ma tante », ids)] when the tree has several: said with their names rather than guessed."""
    out = []
    for m in ROLE_REF.finditer(text):
        role = next((k for k, rx in ROLES.items() if re.fullmatch(rx, m.group("role"), re.I)), "")
        who = _own_kin({"role": role, "text": m.group(0).strip(), "side": text[m.end("role"):m.end("role") + 14].lower()})
        if len(who) > 1:
            out.append((f"{m.group('det')} {m.group('role')}".strip(), list(who)))
    return out


def kin_named(text: str) -> list[str]:
    """The entity ids « ma sœur », « mon père »… designate in a message, when the family tree has exactly one."""
    out = []
    for m in ROLE_REF.finditer(text):
        role = next((k for k, rx in ROLES.items() if re.fullmatch(rx, m.group("role"), re.I)), "")
        who = _own_kin({"role": role, "text": m.group(0).strip(), "side": text[m.end("role"):m.end("role") + 14].lower()})
        out += [i for i in who if len(who) == 1 and i not in out]
    from . import ties
    for _, ids, _ in ties.named(text) if not out else ():     # « le frère de Tina », « mon associé »: what was said (ties.py)
        out += [i for i in ids if len(ids) == 1 and i not in out]
    return out


def leader(cands: list[dict], now: datetime | None = None) -> dict | None:
    """Among people who share a first name, the one Monsieur most likely means: clearly the closest (exchanges, recent
    contact, close kin). None when two are close, or when the name is also his own. Never more than « probable »."""
    if any(c.get("is_owner") for c in cands):
        return None
    now, kin = now or datetime.now(timezone.utc), _kin()
    rank = sorted(((_activity(c, now) + (0.3 if c["id"] in kin else 0.0), c) for c in cands), key=lambda x: -x[0])
    if not rank or (len(rank) > 1 and rank[0][0] - rank[1][0] < LEAD):
        return None
    return rank[0][1]


PROJECT_TYPES = ("project", "component", "tool", "organization")


def project_names() -> list[tuple[str, str, str]]:
    """(normalized alias, entity_id, type) of the project-like entities, longest first; a name several bear is the
    active project's."""
    from .entities import norm
    idx = _index()
    if "project_names" not in idx:
        best: dict[str, dict] = {}
        rank = lambda r: (r["active"], r["type"] == "project")   # noqa: E731
        for r in idx["rows"]:
            if r["type"] in PROJECT_TYPES:
                for n in r["names"]:
                    k = norm(n)
                    if k and (k not in best or rank(best[k]) < rank(r)):
                        best[k] = r
        idx["project_names"] = sorted(((k, r["id"], r["type"]) for k, r in best.items()), key=lambda x: (-len(x[0]), x[0]))
    return idx["project_names"]


# ───────────────────────────── references ─────────────────────────────
def references(message: str) -> list[dict]:
    """[{text, kind: name | role, role?, qualifier?}] in the order written, at most MAX_REFS."""
    from .context import NOT_A_NAME, owner_words
    from .digest import CAPWORD, NOT_NAMES
    text = NOT_A_NAME.sub(" ", owner_words(message or ""))
    out, seen = [], set()

    def add(ref: dict, at: int):
        key = fold(ref["text"])
        if key and key not in seen:
            seen.add(key)
            ref["cue"] = next((t for t, rx in TYPE_CUE.items()
                               if re.search(rf"(?i)\b(?:{rx})\s*$", text[max(0, at - 24):at])), None)
            out.append((at, ref))
    for m in ROLE_REF.finditer(text):
        qual = " ".join(w for w in (m.group("qual") or "").split() if fold(w) not in QUAL_STOP)
        role = next((k for k, rx in ROLES.items() if re.fullmatch(rx, m.group("role"), re.I)), m.group("role").lower())
        add({"text": m.group(0).strip(), "kind": "role", "role": role, "qualifier": qual or None}, m.start())
    dims = owner_dimensions(text)
    if dims is not None:
        found = [m for _, rx in OWNER_SELF if (m := re.search(rf"(?i)\b(?:{rx})(?!\w)", text))]
        add({"text": " ; ".join(m.group(0) for m in found), "kind": "owner"}, found[0].start())
    idx = _index()
    # 1. Multi-word / case-insensitive active projects & orgs BEFORE CAPWORD (fixes 'Sir edmund' getting hijacked by 'Sir'!)
    from .entities import anchors
    low = fold(text)
    for a in anchors(text):
        af = fold(a["alias"])
        at = low.find(af)
        if a["type"] in ("project", "organization") and at >= 0 and not any(af in fold(r["text"]) or fold(r["text"]) in af for _, r in out):
            add({"text": text[at:at + len(a["alias"])] if len(low) == len(text) else a["alias"], "kind": "name"}, at)
    # 2. Known high-activity names written in lower case (« elie m'a dit ») via ONE precompiled regex (< 0.2 ms vs 250 ms!)
    if "lower_rx" not in idx:
        low_keys = sorted(
            [f for f, ids in idx["by_fold"].items()
             if len(f) >= 3 and any(idx["by_id"][i]["messages"] >= 20 for i in ids if i in idx["by_id"])],
            key=lambda x: (-len(x), x),
        )
        idx["lower_rx"] = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(k) for k in low_keys) + r")(?![a-z0-9])") if low_keys else None
    if idx["lower_rx"] is not None:
        for m in idx["lower_rx"].finditer(low):
            mf = m.group(0)
            if not any(mf in fold(r["text"]) or fold(r["text"]) in mf for _, r in out):
                add({"text": mf, "kind": "name"}, m.start())
    for m in CAPWORD.finditer(text):
        words = m.group(1).split()
        while words and (words[0] in NOT_NAMES or words[0].lower() in _COMMON_START):
            words.pop(0)
        if not words:
            continue
        w = " ".join(words)
        start = m.start() + m.group(1).index(words[0])
        if _sentence_start(text, start) and not _name_candidates(w):
            continue                        # « Réponds », « Analyse » : a capital that only opens the sentence
        if any(fold(w) in fold(r["text"]) or fold(r["text"]) in fold(w) for _, r in out):
            continue
        add({"text": w, "kind": "name"}, start)
    out.sort(key=lambda x: x[0])
    refs = [r for _, r in out]
    # a known name inside a longer reference already taken (« Elie » in « le client d'Elie ») is kept: it is a person
    return refs[:MAX_REFS]


def _fold_rx(f: str) -> str:
    """A folded name back to a pattern over the written text (accents and apostrophes optional)."""
    acc = {"a": "[aàâä]", "e": "[eéèêë]", "i": "[iîï]", "o": "[oôö]", "u": "[uùûü]", "c": "[cç]"}
    return r"[\s'’-]+".join("".join(acc.get(ch, re.escape(ch)) for ch in w) for w in f.split())


def _sentence_start(text: str, at: int) -> bool:
    return not text[:at].strip() or text[:at].rstrip()[-1] in ".!?:;\n«\"("


_COMMON_START = {"salut", "coucou", "hello", "yo", "ok", "okay", "alors", "donc", "bon", "ah", "eh"}


# ───────────────────────────── candidates ─────────────────────────────
def _activity(r: dict, now: datetime) -> float:
    if r["type"] != "person":
        return 0.3
    a = min(1.0, math.log10(1 + (r["messages"] or 0)) / 3.5)
    lc = r.get("last_contact")
    if lc:
        days = (now - lc).total_seconds() / 86400
        a += 0.15 if days <= 7 else 0.07 if days <= 30 else 0.0
    return min(a, 1.15)


def _name_candidates(text: str) -> dict[str, tuple[float, str]]:
    """{entity_id: (name score, basis)} for a written name."""
    idx = _index()
    f = fold(text)
    out: dict[str, tuple[float, str]] = {}

    def put(ids, score, basis):
        for i in ids:
            if i in idx["by_id"] and score > out.get(i, (0, ""))[0]:
                out[i] = (score, basis)
    put(idx["by_fold"].get(f, ()), 1.0, "nom exact")
    if not out and (" " in f or len(f) >= 5):       # someone latent (no exchange, no knowledge yet): the exact name only
        put([i for i in idx["latent"].get(f, ()) if idx["by_id"][i]["type"] != "topic"], 0.95, "nom exact, jamais échangé avec Monsieur")
    if " " not in f:
        put(idx["by_first"].get(f, ()), 0.9, "prénom")
    p = phonetic(f)
    if len(p) >= 2:
        put(idx["by_phon"].get(p, ()), 0.85, "même prononciation")
    if len(f) >= 4:
        first = f.split()[0]
        whole, head = SequenceMatcher(None, f, ""), SequenceMatcher(None, first, "")

        def ratio(sm, b):           # same result as ratio() alone; its two cheap upper bounds skip most names
            sm.set_seq2(b)
            return sm.ratio() if sm.real_quick_ratio() >= SIM_MIN and sm.quick_ratio() >= SIM_MIN else 0.0
        for key, ids in idx["by_fold"].items():
            if abs(len(key) - len(f)) > 3 and abs(len(key.split()[0]) - len(first)) > 2:
                continue
            s = max(ratio(whole, key), ratio(head, key.split()[0]) if " " not in f else 0)
            if s >= SIM_MIN:
                put(ids, round(0.85 * s, 3), "orthographe proche")
    return out


def _role_candidates(conn, role: str, qualifier: str | None) -> dict[str, tuple[float, str]]:
    """People whose current knowledge says the role (and the qualifier), and the people the projects matching the
    qualifier involve."""
    rx = ROLES.get(role) or re.escape(role)
    stems = [w[:6] for w in fold(qualifier or "").split() if len(w) >= 4 and w not in QUAL_STOP][:2]
    rows = conn.execute(rf"""
        select e.entity_id::text id, count(*) n,
               count(*) filter (where %s::text is not null and d.content ~* %s) q
        from core.derived_items d join core.entities e on e.entity_id = any(d.subject_entity_ids)
        where e.entity_type = 'person' and e.status <> 'merged' and d.generation = 'g1'
          and d.status in ('derived', 'verified') and (d.valid_to is null or d.valid_to > now())
          and d.privacy_class = any(%s) and d.content ~* %s
        group by 1 order by 3 desc, 2 desc limit 12""",
        (stems[0] if stems else None, "|".join(stems) or "^$", privacy.allowed_classes("cloud_allowed"), rf"\m({rx})\M")).fetchall()
    out = {}
    for r in rows:
        score = min(0.9, 0.55 + 0.08 * math.log2(1 + r["n"]) + (0.2 if r["q"] else 0))
        out[r["id"]] = (round(score, 3), f"rôle « {role} » dans {r['n']} connaissance(s)"
                        + (f", « {qualifier} » dans {r['q']}" if r["q"] else ""))
    from . import entities
    if stems:      # the projects the qualifier names, and who they involve
        for r in conn.execute("""
                select x.entity_id::text id, count(distinct p.entity_id) n, min(p.canonical_name) project
                from core.entities p
                join core.relationships r on p.entity_id in (r.subject_id, r.object_id) and r.predicate = any(%s)
                  and r.status = 'derived' and r.valid_to is null
                join core.entities x on x.entity_id = case when r.subject_id = p.entity_id then r.object_id else r.subject_id end
                  and x.entity_type = 'person' and x.status <> 'merged'
                where p.entity_type = 'project' and p.status = 'active' and lower(unaccent(p.canonical_name)) ~ %s
                group by 1""", (list(entities.ASSOCIATED), "|".join(stems))).fetchall():
            score = min(0.9, 0.6 + 0.05 * r["n"])
            prev = out.get(r["id"])
            out[r["id"]] = (round(min(1.0, max(score, prev[0]) + 0.1) if prev else score, 3),
                            (f"{prev[1]} ; " if prev else "") + f"impliqué dans « {r['project']} »"
                            + (f" (+{r['n'] - 1} projet(s))" if r["n"] > 1 else ""))
    return out


_DESC: dict[str, tuple[float, str]] = {}


def describe(conn, entity_id: str, now: datetime | None = None) -> str:
    """One line a reader (Decision, the engine) can choose from: type, volume, last contact, networks, the role the
    knowledge gives them toward Monsieur, the projects they are involved in. Cloud-safe: names, counts, dates, role
    nouns — no content. Two indexed queries, kept 10 minutes."""
    hit = _DESC.get(entity_id)
    if hit and time.time() - hit[0] < TTL_S:
        return hit[1]
    idx = _index()
    r = idx["by_id"].get(entity_id)
    if not r:
        from .entities import owner_id
        return "Monsieur lui-même" if entity_id == owner_id(conn) else entity_id[:8]
    bits = [f"{r['name']} — {TYPES_FR.get(r['type'], r['type'])}"]
    if r["type"] == "person":
        if r["messages"]:
            lc = r.get("last_contact")
            bits.append(f"{r['messages']} messages" + (f", dernier échange le {lc:%d/%m/%Y}" if lc else ""))
        else:
            bits.append("aucun échange direct avec Monsieur")
        nets = conn.execute("""select array_agg(distinct si.source) n
                               from core.identity_links l join core.source_identities si on si.identity_id = l.identity_id
                               where l.entity_id = %s and l.status = 'confirmed'
                                 and si.source not like 'kardex%%' and si.source not in ('walter', 'pytest')""",
                            (entity_id,)).fetchone()["n"] or []
        if nets:
            bits.append(", ".join(sorted(nets)[:3]))
        texts = [x["content"] for x in conn.execute(
            """select content from core.derived_items where subject_entity_ids @> array[%s::uuid] and generation = 'g1'
                 and status in ('derived','verified') and privacy_class = any(%s)
               order by valid_from desc nulls last limit 400""", (entity_id, privacy.allowed_classes("cloud_allowed"))).fetchall()]
        roles = sorted(((k, sum(1 for t in texts if rx.search(t))) for k, rx in _ROLE_OF_OWNER.items()),
                       key=lambda kv: -kv[1])
        roles = [k for k, n in roles if n][:2]
        if roles:
            bits.append("rôle connu : " + ", ".join(roles))
    from . import entities
    tied = entities.related_names(conn, entity_id, PROJECT_TYPES if r["type"] == "person" else ("person",))
    if tied:
        bits.append(("projets : " if r["type"] == "person" else "avec : ") + ", ".join(tied))
    line = " ; ".join(bits)
    _DESC[entity_id] = (time.time(), line)
    return line


def resolve(message: str, *, previous: str | None = None, conn=None, now: datetime | None = None,
            describe_top: int = MAX_CANDIDATES) -> list[dict]:
    """→ [{text, kind, status, candidates: [{entity_id, type, name, score, basis, line}]}] for each reference."""
    import contextlib
    now = now or datetime.now(timezone.utc)
    refs = references(message)
    if not refs:
        return []
    idx = _index()
    prev_ids: set[str] = set()
    if previous:
        for r in references(previous):
            if r["kind"] == "name":
                c = _name_candidates(r["text"])
                exact = [i for i, (s, _) in c.items() if s >= 0.9]
                if len(exact) == 1:
                    prev_ids.add(exact[0])
    stack = contextlib.ExitStack()
    if conn is None:
        conn = stack.enter_context(connection())
    out = []
    with stack:
        for ref in refs:
            if ref["kind"] == "owner":
                from .entities import owner_id
                me = owner_id(conn)           # not in the index: he is never a candidate for another name
                if me:
                    out.append({**ref, "status": "certain", "candidates": [{"entity_id": me, "type": "person", "name": "Monsieur",
                                "score": 1.0, "name_score": 1.0, "basis": "il parle de lui-même", "messages": 0, "line": "Monsieur lui-même"}]})
                continue
            kin = _own_kin(ref) if ref["kind"] == "role" else {}
            raw = kin or (_name_candidates(ref["text"]) if ref["kind"] == "name" else
                          _role_candidates(conn, ref["role"], ref.get("qualifier")))
            scored = []
            for eid, (s, basis) in raw.items():
                r = idx["by_id"].get(eid)
                if not r:
                    continue
                if r["type"] == "person" and r["active"] and not r["messages"] and s < 1.0:
                    continue                      # an approximate name never designates someone never talked with
                if r["type"] != "person" and s < 0.9 and ref["kind"] == "name":
                    continue                      # projects, groups, services: their name, not a resemblance
                total = 0.7 * s + 0.2 * _activity(r, now) + (0.15 if eid in prev_ids else 0.0)
                if ref.get("cue"):
                    total += 0.2 if r["type"] == ref["cue"] else -0.1
                scored.append({"entity_id": eid, "type": r["type"], "name": r["name"], "score": round(total, 3),
                               "name_score": s, "basis": basis + (" ; nommé dans l'échange précédent" if eid in prev_ids
                                                                    else ""), "messages": r["messages"]})
            scored.sort(key=lambda x: -x["score"])
            scored = scored[:MAX_CANDIDATES + 2]
            # entities of different types sharing a name (the person « Elie », a project « Élie ») are not confused by a
            # reader: the status is decided among the leading type's candidates, the others are listed after
            lead = [c for c in scored if c["type"] == scored[0]["type"]] if scored else []
            scored = lead + [c for c in scored if c not in lead]
            if not scored and ref["kind"] == "name" and not ASKED.search(message):
                continue                          # a capitalised word that names nobody (« Dit », « les Ads »)
            status = "certain" if len(kin) == 1 else _status(ref, lead)
            if status == "ambiguous" and ref["kind"] == "name" and (best := _closest(ref, lead, now)):
                status, scored = "probable", [best, *(c for c in scored if c is not best)]
            for c in scored[:describe_top]:
                c["line"] = describe(conn, c["entity_id"], now)
            out.append({**ref, "status": status, "candidates": scored[:MAX_CANDIDATES]})
    return out


ASKED = re.compile(r"(?i)\b(qui est|qui sont|c'est qui|connais|qui c'est)\b")   # an unknown name asked about is said


def _closest(ref: dict, c: list[dict], now: datetime) -> dict | None:
    """The same rule as a direct question (context.people): the closest of the people who bear this very first name."""
    from . import persona
    idx = _index()
    same = [x for x in c if x["name_score"] >= 0.9 and x["type"] == "person"]
    if not persona.enabled() or len(same) < 2 or fold(ref["text"]) in idx["owner_first_names"]:
        return None
    best = leader([idx["by_id"][x["entity_id"]] for x in same], now)
    if not best:
        return None
    out = next(x for x in same if x["entity_id"] == best["id"])
    out["basis"] += " ; de loin le plus proche"
    return out


def _status(ref: dict, c: list[dict]) -> str:
    if not c:
        return "impossible"
    top = c[0]
    gap = top["score"] - (c[1]["score"] if len(c) > 1 else 0.0)
    exact = top["name_score"] >= 1.0
    if len(c) == 1:
        return "certain" if exact and ref["kind"] == "name" else "probable"
    if exact and ref["kind"] == "name" and (gap >= 0.25 or (gap >= 0.08 and c[1]["name_score"] < 1.0)):
        return "certain"                  # written exactly; the others only sound or look alike
    if gap >= 0.12:
        return "probable"
    return "ambiguous"


def _short(line: str, n: int = 170) -> str:
    line = line if len(line) <= n else line[:n - 1].rsplit(" ", 1)[0] + "…"
    return line.replace("(…", "…").rstrip(" ;(") if line.endswith("…") else line


def lines(resolved: list[dict]) -> list[str]:
    """The digest's lines for the references that are not certain (the certain ones already have their line)."""
    out = []
    for r in resolved:
        c = r["candidates"]
        if r["status"] == "certain":
            continue
        if r["status"] == "impossible":
            if r["kind"] == "role":
                out.append(f"« {r['text']} » : aucune personne connue n'a ce rôle dans la mémoire")
            continue
        head = {"probable": "désigne probablement", "ambiguous": "peut désigner"}[r["status"]]
        opts = " ou ".join(f"{_short(x.get('line') or x['name'])} [{_short(x['basis'], 80)}]" for x in c[:3])
        out.append(f"« {r['text']} » {head} {opts}"
                   + (" — hypothèse à confirmer" if r["status"] == "probable" else " — préciser lequel"))
    return out
