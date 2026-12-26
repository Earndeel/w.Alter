"""Entity properties — a readable, sourced, dated index of what Memory knows about an entity (06/12/2026, audit § 4).

Why. Memory held its knowledge as free statements: « Où est Irene ? » or « quand est l'anniversaire de X ? » needed a
search, and found the wrong rows (the old Hermes card, frozen since August, answered instead). Each entity now carries
its properties in core.entities.attributes.properties, written only through the write gate (knowledge.Gate.alter:
history in core.derived_changes, undone by revert(tag)):

    attributes.properties = {key: [entry, …]}           key from config/properties.toml (extensible, no code)
    entry = {value, display?, precision?, source, refs: [item ids or source keys], events: [event ids],
             said_by, stated_at, on?, acquired_at, last_confirmed, status, until?, note?, entity?}
    status: current | past (a state replaced by a more recent one, kept dated) | contested (two sources disagree on a
            durable property: both kept, never chosen) | legacy (only the old Hermes card says it: dated, below
            Memory) | withdrawn (the knowledge that said it was replaced or retracted)

Not a second truth: every value cites the knowledge (derived item) or the structured source (address book, family
tree, old card) it reads; when that knowledge is superseded or retracted, its value is withdrawn (observe()).

Who feeds it — the write gate, for every writer (extraction, reconciliation, investigations, corrections):
  - a statement carrying `attributes.property` ({key, value}: the model said it) → that property;
  - deterministic readings of the statement's words (no model): a birthday, a birth date, an age at a date, where a
    person is or lives (only toward a place Memory knows), a stated nickname (aliases(): never a term of endearment,
    never a name another entity already bears);
  - structured sources (sync_structured()): the owner's address books (each card its own source: two cards that
    disagree make a contradiction, never a choice), the family tree, the old Kardex card (legacy, dated).
Nothing is inferred beyond the words: no meeting from a GPS stop, no loan from a transfer, no trip from a currency.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import time
import tomllib
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

log = logging.getLogger("walter.properties")

DECIDED = "deterministic:properties"
_VOCAB: tuple[float, dict] = (0.0, {})
MONTHS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
          "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}
MONTH_NAMES = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
               "novembre", "décembre"]
M = "(?P<m>" + "|".join(sorted(MONTHS, key=len, reverse=True)) + ")"
CLEARLY = 2                                # one version is the one to give when it is twice as sure (two good sources against one)
WHO_SAID = {"stated_owner": "Monsieur", "stated_third_party": "la personne ou un tiers", "observed": "observé",
            "agent_reported": "W.Alter", "inferred": "déduit"}
PRONOUNS = {"elle", "il", "la", "le", "l'", "l’", "lui", "celle-ci", "celui-ci", "la personne", "le contact"}
# terms of address that are never an alias (kardex.corrections alias_rule, kept as a rule of Memory, + common ones)
ENDEARMENTS = {"babe", "baby", "bb", "bby", "darling", "dear", "miss", "sir", "daddy", "mommy", "honey", "hun", "love",
               "lover", "sweetie", "sweetheart", "cutie", "boo", "bae", "princess", "princesse", "queen", "king",
               "chéri", "chérie", "cheri", "cherie", "bébé", "bebe", "amour", "chou", "choupette", "poupée", "poupee",
               "cœur", "coeur", "minou", "chaton", "puce", "biche", "doudou", "belle", "beauté", "beaute", "mignonne",
               "monsieur", "madame", "mademoiselle", "patron", "boss", "bro", "frère", "frere", "sis", "soeur", "sœur"}


# ───────────────────────────── vocabulary ─────────────────────────────
def _config_path() -> Path:
    try:
        p = subprocess.run(["walter", "instance", "config", "memory", "properties.toml"], capture_output=True,
                           text=True, timeout=5).stdout.strip()
        if p and Path(p).exists():
            return Path(p)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return Path(__file__).resolve().parent.parent / "config" / "properties.toml"


def vocab() -> dict:
    global _VOCAB
    if time.monotonic() - _VOCAB[0] < 300 and _VOCAB[1]:
        return _VOCAB[1]
    try:
        data = tomllib.loads(_config_path().read_text())
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    _VOCAB = (time.monotonic(), data)
    return data


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def key_of(name: str) -> str:
    """A key as the vocabulary names it; an unknown one is kept as x.<name> (never lost, flagged as not normalised)."""
    n = fold(name).replace(" ", "_")
    v = vocab()
    if n in v:
        return n
    for k, d in v.items():
        if n in {fold(a).replace(" ", "_") for a in d.get("aliases", [])}:
            return k
    return f"x.{n}" if n else ""


def nature(key: str) -> str:
    return (vocab().get(key) or {}).get("nature", "state")


def speed(key: str) -> str:
    """How fast the thing itself changes (certainty.HALF_LIFE_DAYS): J never, L over years, V over weeks."""
    return (vocab().get(key) or {}).get("speed") or ("L" if nature(key) == "state" else "J")


def applies(key: str, entity_type: str) -> bool:
    if key.startswith("x."):
        return True
    t = (vocab().get(key) or {}).get("types", ["*"])
    return "*" in t or entity_type in t


def sensitive(key: str) -> bool:
    return bool((vocab().get(key) or {}).get("sensitive"))


def label(key: str) -> str:
    return (vocab().get(key) or {}).get("label") or key.removeprefix("x.").replace("_", " ")


# ───────────────────────────── values ─────────────────────────────
def _norm_value(key: str, value) -> str:
    return fold(value)


def _iso(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


def _settle(entries: list[dict], nat: str) -> list[dict]:
    """Statuses from the entries themselves (recomputed on every write: no hidden state)."""
    live = [e for e in entries if e.get("status") != "withdrawn"]
    legacy = [e for e in live if e.get("source") == "kardex_legacy" and not e.get("confirmed_by")]
    real = [e for e in live if e not in legacy]
    for e in legacy:
        e["status"] = "legacy"
    if nat == "durable":
        distinct = {_norm_value("", e["value"]) for e in real}
        # « 2000 » and « 2000-05-23 » say the same, one more precisely: no contradiction between them
        same = lambda a, b: a == b or (a[:4].isdigit() and b[:4].isdigit() and (a.startswith(b) or b.startswith(a)))
        apart = any(not same(a, b) for a in distinct for b in distinct)
        for e in real:
            e["status"] = "contested" if apart else "current"
    elif nat == "many":
        for e in real:
            e["status"] = "current"
    else:                                  # state: the most recently said is current, the others are past, dated
        real.sort(key=lambda e: e.get("stated_at") or "")
        for i, e in enumerate(real):
            if i == len(real) - 1:
                e["status"] = "current"
                e.pop("until", None)
            else:
                e["status"] = "past"
                e["until"] = real[i + 1].get("stated_at")
    return entries


def put(gate, entity_id: str, key: str, value, *, source: str, ref: str, events=(), said_by: str | None = None,
        stated_at=None, on=None, precision: str | None = None, display: str | None = None, note: str | None = None,
        entity: str | None = None, basis: str | None = None) -> str:
    """One value of one property of one entity, from one source → 'applied' | 'unchanged' | 'skipped'."""
    key = key if key.startswith("x.") or key in vocab() else key_of(key)
    if not key or value in (None, "", [], {}):
        return "skipped"
    row = gate.conn.execute("select entity_type, attributes, status from core.entities where entity_id = %s",
                            (entity_id,)).fetchone()
    if row is None or row["status"] == "merged" or not applies(key, row["entity_type"]):
        return "skipped"
    attrs = dict(row["attributes"] or {})
    props = {k: [dict(e) for e in v] for k, v in (attrs.get("properties") or {}).items()}
    entries = props.get(key, [])
    now = _iso(datetime.now(timezone.utc))
    nv = _norm_value(key, value)
    same = next((e for e in entries if _norm_value(key, e["value"]) == nv and e.get("status") != "withdrawn"
                 and (e.get("source") == source or source != "kardex_legacy")), None)
    if same is not None:
        refs = list(dict.fromkeys([*(same.get("refs") or []), ref]))
        evs = list(dict.fromkeys([*(same.get("events") or []), *[str(e) for e in events]]))[:6]
        changed = refs != same.get("refs") or evs != same.get("events")
        same["refs"], same["events"] = refs, evs
        if stated_at and _iso(stated_at) > (same.get("last_confirmed") or ""):
            same["last_confirmed"] = _iso(stated_at)
            changed = True
        if same.get("source") == "kardex_legacy" and source != "kardex_legacy":
            same["confirmed_by"], changed = source, True        # Memory confirms what the old card said
        if ref in (same.get("refs") or [])[:1]:                  # its own source read again: how it is known may sharpen
            for f, v in (("precision", precision), ("note", note), ("basis", basis)):
                if v and same.get(f) != v:
                    same[f], changed = v, True
        if not changed:
            return "unchanged"
    else:
        e = {"value": str(value), "source": source, "refs": [ref], "events": [str(x) for x in events][:6],
             "said_by": said_by, "stated_at": _iso(stated_at), "on": _iso(on), "acquired_at": now,
             "last_confirmed": _iso(stated_at), "precision": precision, "display": display, "note": note,
             "entity": entity, "basis": basis}
        entries.append({k: v for k, v in e.items() if v not in (None, [], "")})
    props[key] = _settle(entries, nature(key))
    attrs["properties"] = props
    # how a value is known (basis) is part of the write: a requalified reading is a new write, not a replay
    h = hashlib.sha1(json.dumps([entity_id, key, nv, ref, _iso(stated_at), *([basis] if basis else [])],
                                default=str).encode()).hexdigest()[:16]
    done = gate.alter("entities", entity_id, {"attributes": attrs}, op="attribute", key=f"prop:{h}",
                      verdict="enriches", decided_by=DECIDED, reason=f"propriété {key} ({source})")
    if done == "applied" and key in ("anniversaire", "naissance"):       # may say who this entry is
        from . import kinship
        kinship.note(gate.conn, key)
    return done


def withdraw(gate, ref: str) -> int:
    """The knowledge `ref` no longer holds (replaced, retracted): its values lose that source; a value with no source
    left is kept as withdrawn (history), and the statuses are settled again."""
    rows = gate.conn.execute("""select entity_id::text id, attributes from core.entities
                                where attributes->'properties' is not null
                                  and jsonb_path_exists(attributes->'properties', '$.*[*].refs[*] ? (@ == $r)',
                                                        jsonb_build_object('r', %s::text))""", (ref,)).fetchall()
    n = 0
    for r in rows:
        attrs = dict(r["attributes"])
        props = {k: [dict(e) for e in v] for k, v in attrs["properties"].items()}
        for k, entries in props.items():
            hit = False
            for e in entries:
                if ref in (e.get("refs") or []):
                    e["refs"] = [x for x in e["refs"] if x != ref]
                    if not e["refs"]:
                        e["status"] = "withdrawn"
                    hit = True
            if hit:
                props[k] = _settle(entries, nature(k))
        attrs["properties"] = props
        n += gate.alter("entities", r["id"], {"attributes": attrs}, op="attribute", key=f"prop-withdraw:{ref}:{r['id']}",
                        verdict="corrects", decided_by=DECIDED, reason="connaissance remplacée ou retirée") == "applied"
    return n


def drop(gate, entity_id: str, day: str, ref: str) -> int:
    """`ref` was read again in its original and does not say this birthday (births.py): that value of this person loses
    that source; without another one it is kept as withdrawn. The knowledge itself, and its other readings, stay."""
    row = gate.conn.execute("select attributes from core.entities where entity_id = %s and status <> 'merged'", (entity_id,)).fetchone()
    attrs = dict((row or {}).get("attributes") or {})
    props = {k: [dict(e) for e in v] for k, v in (attrs.get("properties") or {}).items()}
    hit = False
    for k in ("anniversaire", "naissance"):
        for e in props.get(k) or []:
            if ref in (e.get("refs") or []) and str(e.get("value") or "")[-5:] == day:
                e["refs"], hit = [x for x in e["refs"] if x != ref], True
                if not e["refs"]:
                    e["status"] = "withdrawn"
        if props.get(k):
            props[k] = _settle(props[k], nature(k))
    if not hit:
        return 0
    attrs["properties"] = props
    return int(gate.alter("entities", entity_id, {"attributes": attrs}, op="attribute", key=f"prop-drop:{ref}:{entity_id}:{day}",
                          verdict="corrects", decided_by=DECIDED, reason="relu dans l'original : une autre date que celle de sa naissance") == "applied")


# ───────────────────────────── reading the words of a statement (no model) ─────────────────────────────
D = r"(?P<d>\d{1,2})(?:er)?"
Y = r"(?P<y>(?:19|20)\d{2})"
BIRTHDAY = re.compile(r"(?:anniversaire\s+(?:de\s+|d['’]\s*)?(?P<who>[^,;.]{1,70}?)|(?P<pro>\bson|\bsa)\s+anniversaire)"
                      r"\s+(?:est|tombe)\s+le\s+" + D + r"\s+" + M, re.I)
BORN = re.compile(r"(?P<who>[^,;.]{1,70}?)\s+est\s+n[ée]e?(?:\(e\))?\s+le\s+" + D + r"\s+" + M + r"\s+" + Y, re.I)
BORN_YEAR = re.compile(r"(?P<who>[^,;.]{1,70}?)\s+est\s+n[ée]e?(?:\(e\))?\s+en\s+" + Y + r"\b", re.I)
AGE_ON = re.compile(r"(?P<who>[^,;.]{0,70}?)\s*(?:a eu|a fêté ses|fête ses|a fêté son|fête son)\s+(?P<n>\d{1,3})\s*(?:e|ème|eme)?"
                    r"\s+(?:ans|anniversaire)\s+le\s+" + D + r"\s+" + M + r"\s+" + Y, re.I)
CAP = r"(?P<n>[A-ZÀ-ÖØ-Ý][\w'’\-]{1,24})"
NICKS = [re.compile(r"\b(?P<who>l['’]|la|le|les)\s*surnomm(?:e|ent)\s+«?\s*\"?" + CAP, re.U),
         re.compile(r"surnomm(?:e|ent)\s+(?P<who>[^«»\",;.]{1,40}?)\s+[«\"]\s*" + CAP, re.U),
         re.compile(r"(?P<who>[^,;.]{0,60}?)\s*(?:est\s+)?surnommée?s?\s+«?\s*\"?" + CAP, re.U),
         re.compile(r"(?P<who>[^,;.]{0,60}?)\s*,?\s*(?:dont le|son|leur)\s+surnom\s+(?:est|:)\s+«?\s*\"?" + CAP, re.U),
         re.compile(r"appell?e(?:nt)?\s+(?:affectueusement\s+|souvent\s+)?(?P<who>[^«»\",;.]{1,40}?)\s+[«\"]\s*" + CAP, re.U)]
NEG = re.compile(r"\b(?:n['’]|ne\s|pas\b|plus\b|jamais\b)", re.I)
FUTURE = re.compile(r"\b(?:va|vont|ira|iront|prévoi\w*|compte\w*|veut|voudrait|aimerait|pourrait|devrait|envisag\w*|"
                    r"pense|souhait\w*|projet\w*|si\b|dès que|quand|sera|seront|serai|serait|seraient)\b", re.I)
LOC_VERB = re.compile(r"\b(?:est(?:\s+(?:actuellement|maintenant|encore|toujours|déjà|bien|de nouveau))?"
                      r"(?:\s+(?:arrivée?|rentrée?|revenue?|de retour|retournée?|installée?|partie?))?|se trouve|séjourne)"
                      r"\s+(?:à|au|aux|en|dans|sur|chez)\s+", re.I)
RELATIVE = {"qui", "que", "qu", "dont", "ou", "de", "du", "des", "d", "avec", "a", "ont", "sa", "son", "ses", "leur",
            "leurs", "mere", "pere", "soeur", "frere", "fille", "fils", "ami", "amie", "copain", "copine", "mari", "femme"}
RES_VERB = re.compile(r"\b(?:vit|habite|réside|demeure|s['’]est installée?|a emménagé)\s+(?:à|au|aux|en|dans|sur)\s+", re.I)


def _date(d: int, m: int, y: int | None) -> date | None:
    try:
        return date(y or 2000, m, d)
    except ValueError:
        return None


def _who(conn, span: str, people: list[dict], self_id: str | None) -> str | None:
    """Which person of the statement a span names: a name or alias of one of its subjects (whole words), the owner
    only as « Monsieur » alone, a pronoun only when the statement is about exactly one other person."""
    s = fold(span)
    if not s:
        return None
    hits = []
    for p in people:
        names = [p["name"], *(p["aliases"] or [])]
        firsts = [fold(n).split()[0] for n in names if fold(n)]
        if any(re.search(rf"\b{re.escape(fold(n))}\b", s) for n in names if len(fold(n)) >= 2) or \
                any(re.search(rf"\b{re.escape(f)}\b", s) for f in firsts if len(f) >= 3):
            hits.append(p["id"])
    if len(hits) == 1:
        return hits[0]
    if hits:
        return None
    others = [p["id"] for p in people if p["id"] != self_id]
    words = s.split()
    if s == "monsieur" and self_id:
        return self_id
    if words and words[-1] in {fold(x) for x in PRONOUNS} and len(others) == 1:
        return others[0]
    return None


def readings(conn, item: dict, people: list[dict], places: list[dict], self_id: str | None) -> list[dict]:
    """What the words of one statement give as properties → [{entity, key, value, …}]."""
    text = item["content"] or ""
    out = []
    act = (item.get("attributes") or {}).get("act")
    if act in ("hypothesis", "proposal", "goal", "cancel") or item["kind"] in ("goal", "decision", "constraint"):
        return out
    for m in BIRTHDAY.finditer(text):
        who = _who(conn, m["who"] if m["who"] else "elle", people, self_id)
        d = _date(int(m["d"]), MONTHS[m["m"].lower()], None)
        if who and d:
            out.append({"entity": who, "key": "anniversaire", "value": d.strftime("%m-%d"),
                        "display": f"{d.day} {MONTH_NAMES[d.month]}", "precision": "jour et mois"})
    for m in BORN.finditer(text):
        who = _who(conn, m["who"], people, self_id)
        d = _date(int(m["d"]), MONTHS[m["m"].lower()], int(m["y"]))
        if who and d:
            out.append({"entity": who, "key": "naissance", "value": d.isoformat(),
                        "display": f"{d.day} {MONTH_NAMES[d.month]} {d.year}", "precision": "jour", "basis": "dit"})
            out.append({"entity": who, "key": "anniversaire", "value": d.strftime("%m-%d"),
                        "display": f"{d.day} {MONTH_NAMES[d.month]}", "precision": "jour et mois"})
    for m in BORN_YEAR.finditer(text):
        who = _who(conn, m["who"], people, self_id)
        if who:
            out.append({"entity": who, "key": "naissance", "value": m["y"], "display": m["y"], "precision": "année"})
    for m in AGE_ON.finditer(text):
        span = re.split(r"[;:]|\bet\b", m["who"] or "")[-1].strip()
        who = _who(conn, span or "elle", people, self_id)
        y, n = int(m["y"]), int(m["n"])
        d = _date(int(m["d"]), MONTHS[m["m"].lower()], y - n)
        if who and d and 0 < n < 120:
            # the day and month are said; the year is a deduction from the age (Monsieur 06/12/2026: « distinguer le
            # jour et le mois déclarés de l'année déduite » — usable, but it stays a deduction)
            out.append({"entity": who, "key": "naissance", "value": d.isoformat(),
                        "display": f"{d.day} {MONTH_NAMES[d.month]} {d.year}",
                        "precision": "jour et mois dits, année déduite", "basis": "déduction",
                        "note": f"année déduite de « {n} ans le {int(m['d'])} {m['m']} {y} »"})
            out.append({"entity": who, "key": "anniversaire", "value": d.strftime("%m-%d"),
                        "display": f"{d.day} {MONTH_NAMES[d.month]}", "precision": "jour et mois"})
    # where a person is / lives: only toward a place Memory knows and the statement names
    for rx, key in ((RES_VERB, "residence"), (LOC_VERB, "localisation")):
        for m in rx.finditer(text):
            before, after = text[:m.start()], text[m.end():m.end() + 60]
            clause = re.split(r"[;.!?]|, (?:mais|et|puis)\b", before)[-1]
            if NEG.search(clause[-25:] + text[m.start():m.end()]) or FUTURE.search(clause):
                continue
            who = None
            segs = clause.split(",")
            # the subject ends right before the verb; or it opens the sentence before an apposition
            # (« Irene, en procédure de divorce avec Kevin, est rentrée à Taïwan »)
            for seg in ([segs[-1], segs[0]] if len(segs) > 2 else [segs[-1]]):
                tail = fold(seg).split()[-3:]
                if not tail or set(tail) & RELATIVE:             # « une sœur qui vit à… », « la mère d'Irene vit… »
                    continue
                who = _who(conn, " ".join(tail), people, self_id)
                if who:
                    break
            if not who:
                continue
            fa = fold(after)
            place = next((p for p in sorted(places, key=lambda p: -len(p["name"])) for n in [p["name"], *(p["aliases"] or [])]
                          if len(fold(n)) >= 3 and re.match(rf"(?:(?:la|le|les|l|chez)\s+)?{re.escape(fold(n))}\b", fa)), None)
            if place:
                out.append({"entity": who, "key": key, "value": place["name"], "place": place["id"]})
        if out and out[-1]["key"] == key:
            break                          # « vit à X » said: no second reading of the same clause as a position
    for rx in NICKS:
        for m in rx.finditer(text):
            n = m["n"].strip("«»\" ")
            if fold(n) in {fold(x) for x in ENDEARMENTS} or len(n) < 2:
                continue
            span = (m["who"] or "").strip()
            who = _who(conn, span if span and fold(span) not in {"l", "la", "le", "les"} else "elle", people, self_id)
            if who and who != self_id and not any(fold(n) == fold(x) for p in people if p["id"] == who
                                                   for x in [p["name"], *(p["aliases"] or [])]) \
                    and not any(g.get("nickname") and g["value"] == n for g in out):
                out.append({"entity": who, "key": "surnoms", "value": n, "nickname": True})
    return out


# ───────────────────────────── the gate's hook ─────────────────────────────
def _people(conn, ids: list[str]) -> tuple[list[dict], list[dict], str | None]:
    rows = conn.execute("""select entity_id::text id, entity_type, canonical_name name, aliases,
                                  coalesce((attributes->>'is_self')::boolean, false) me
                           from core.entities where entity_id = any(%s::uuid[]) and status <> 'merged'""",
                        (ids,)).fetchall()
    people = [dict(r) for r in rows if r["entity_type"] == "person"]
    places = [dict(r) for r in rows if r["entity_type"] == "place"]
    me = next((r["id"] for r in rows if r["me"]), None)
    if me is None:
        r = conn.execute("""select entity_id::text id from core.entities where (attributes->>'is_self')::boolean
                            and status <> 'merged' limit 1""").fetchone()
        me = r["id"] if r else None
        if me and not any(p["id"] == me for p in people):
            people.append({"id": me, "name": "Monsieur", "aliases": [], "entity_type": "person", "me": True})
    return people, places, me


AGENT_SOURCES = ("claude_code", "codex", "dsh", "hermes", "walter", "claude")
AGENT_SAID = ("agent_reported", "inferred")


def second_hand(conn, it: dict) -> bool:
    """A statement an agent made in its own session (« selon W.Alter, elle est rentrée à Taïwan », said by a Claude Code
    session reading Memory) repeats or interprets Memory; it is not an original. It never sets a property — a fact an agent
    found in an original is recorded with that original as its proof (correction.learn), and that one counts. Monsieur's
    own words in those sessions (stated_owner) still count."""
    if (it.get("epistemic") or "") not in AGENT_SAID:
        return False
    evs = [str(x) for x in it.get("source_event_ids") or []]
    if not evs:
        return True
    srcs = {r["source"] for r in conn.execute("select distinct source from core.events where event_id = any(%s::uuid[])", (evs,))}
    return bool(srcs) and srcs <= set(AGENT_SOURCES)


def observe(gate, item_id: str) -> dict:
    """The write gate's hook: the properties one statement gives (or no longer gives). Never raises."""
    out = {"set": 0, "withdrawn": 0, "aliases": 0}
    try:
        with gate.conn.transaction():
            it = gate.conn.execute("""select item_id::text, kind, content, status, attributes, subject_entity_ids,
                                             source_event_ids, valid_from, created_at, epistemic, generation, privacy_class
                                      from core.derived_items where item_id = %s""", (item_id,)).fetchone()
            if it is None or it["generation"] != "g1":
                return out
            if it["status"] not in ("derived", "verified"):
                out["withdrawn"] = withdraw(gate, item_id)
                return out
            if second_hand(gate.conn, it):     # an agent's own claim in its session: not an original, no property
                out["withdrawn"] = withdraw(gate, item_id)
                out["second_hand"] = True
                return out
            ids = [str(x) for x in it["subject_entity_ids"] or []]
            for e in ((it["attributes"] or {}).get("entities") or []):
                ids.append(str(e))
            if not ids:
                return out
            people, places, me = _people(gate.conn, list(dict.fromkeys(ids)))
            got = readings(gate.conn, dict(it), people, places, me)
            prop = (it["attributes"] or {}).get("property")
            if isinstance(prop, dict) and prop.get("key") and prop.get("value"):
                who = _who(gate.conn, str(prop.get("entity") or prop.get("who") or "elle"), people, me) \
                    or (ids[0] if len(ids) == 1 else None)
                if who:
                    got.append({"entity": who, "key": key_of(str(prop["key"])), "value": str(prop["value"])})
            if ACCESS_WORD.search(it["content"] or ""):
                out["access"] = secure_access(gate, item_id).get("stored", 0)
            from . import births, processing
            if births.enabled() and births.wants(it):       # whose birthday is it: read in the original, right after
                no = births.refused(gate.conn, item_id)
                got = [g for g in got if g["key"] not in ("anniversaire", "naissance") or (g["entity"], str(g["value"])[-5:]) not in no]
                processing.mark(gate.conn, births.PROCESSOR, item_id, reason="knowledge", settle=0)
            from . import ties
            if ties.enabled() and ties.wants(it):           # what the people it names are to each other (ties.py)
                processing.mark(gate.conn, ties.PROCESSOR, item_id, reason="knowledge", settle=0)
            stated = it["valid_from"] or it["created_at"]
            on = (it["attributes"] or {}).get("on")
            on_d = None
            try:
                on_d = date.fromisoformat(str(on)[:10]) if on else None
            except ValueError:
                pass
            for g in got:
                # a state is dated by when it was said, or by the earlier day it is about; a date ahead of the
                # statement (« elle sera à Bali le 1er janvier ») is no current position: not a property
                if nature(g["key"]) == "state" and on_d and on_d > stated.date():
                    continue
                when = on if on_d and on_d <= stated.date() else stated
                if g.get("nickname"):
                    out["aliases"] += add_alias(gate, g["entity"], g["value"], ref=item_id) == "applied"
                r = put(gate, g["entity"], g["key"], g["value"], source="memory", ref=item_id,
                        events=[str(x) for x in (it["source_event_ids"] or [])][:4],
                        said_by=WHO_SAID.get(it["epistemic"] or "", it["epistemic"]), stated_at=when,
                        precision=g.get("precision"), display=g.get("display"), note=g.get("note"), entity=g.get("place"),
                        basis=g.get("basis"))
                out["set"] += r == "applied"
    except Exception as e:                  # a property never stops a write of knowledge
        log.warning("properties.observe %s: %s", item_id, e)
        out["error"] = str(e)[:200]
    return out


# ───────────────────────────── aliases ─────────────────────────────
def _threads(conn, entity_id: str) -> set:
    return {r["th"] for r in conn.execute(
        """select distinct coalesce(e.thread_id::text, e.payload->>'chat_id') th from core.derived_items d
           join core.events e on e.event_id = any(d.source_event_ids)
           where d.subject_entity_ids @> array[%s::uuid] and d.generation in ('g0', 'g1')""", (entity_id,)) if r["th"]}


def _name_only(conn, entity_id: str, name: str, target: str) -> bool:
    """An entity that is nothing but this name, cited in the target's own conversations: a person created from a
    mention (« Rourou ») before Memory knew whose nickname it was. No account, no card, no family tree, no relation;
    every conversation it appears in is one of the target's → the same person, merged (reversible: entities.unmerge)."""
    r = conn.execute("""select e.entity_type, e.canonical_name, e.aliases, e.attributes, e.kardex_contact_id,
                               (select count(*) from core.identity_links l where l.entity_id = e.entity_id) links,
                               (select count(*) from core.relationships x where (x.subject_id = e.entity_id
                                 or x.object_id = e.entity_id) and x.status <> 'retracted') rels,
                               (select entity_type from core.entities where entity_id = %s) ttype
                        from core.entities e where e.entity_id = %s""", (target, entity_id)).fetchone()
    a = (r or {}).get("attributes") or {}
    if not r or r["entity_type"] != r["ttype"] or not a.get("candidate") or r["kardex_contact_id"] is not None \
            or r["links"] or r["rels"] or a.get("contact") or a.get("genealogy") \
            or any(fold(x) != fold(name) for x in r["aliases"] or []) \
            or fold(r["canonical_name"]) != fold(name):
        return False
    mine = _threads(conn, entity_id)
    return bool(mine) and mine <= _threads(conn, target)


def add_alias(gate, entity_id: str, name: str, *, ref: str) -> str:
    """A stated nickname becomes an alias — only when it is no term of address and no other entity bears that name,
    except an entity that is only this name, mentioned in the same conversations (merged into the person: the
    nickname was hers). Any other bearer → "ambiguous": nothing merged, nothing added."""
    n = name.strip()
    if fold(n) in {fold(x) for x in ENDEARMENTS} or len(fold(n)) < 2:
        return "skipped"
    others = [r["id"] for r in gate.conn.execute(
        """select entity_id::text id from core.entities where entity_id <> %s and status <> 'merged'
             and (lower(canonical_name) = lower(%s) or exists (select 1 from unnest(aliases) a where lower(a) = lower(%s)))""",
        (entity_id, n, n)).fetchall()]
    if others:
        if len(others) > 1 or not _name_only(gate.conn, others[0], n, entity_id):
            return "ambiguous"
        from . import entities
        res = entities.merge(gate.conn, entity_id, others[0], by=DECIDED, tag=getattr(gate, "tag", None),
                             reason=f"« {n} » est le surnom énoncé (connaissance {ref[:8]}) ; l'entité « {n} » n'était "
                                    f"que ce nom, citée dans les mêmes conversations")
        log.info("properties.add_alias merged %s into %s: %s", others[0], entity_id, res)
        return "applied" if res.get("group") else "ambiguous"
    row = gate.conn.execute("select canonical_name, aliases from core.entities where entity_id = %s",
                            (entity_id,)).fetchone()
    if row is None or fold(n) in {fold(x) for x in [row["canonical_name"], *(row["aliases"] or [])]}:
        return "unchanged"
    return gate.alter("entities", entity_id, {"aliases": sorted({*(row["aliases"] or []), n})}, op="attribute",
                      key=f"alias:{entity_id}:{fold(n)}", verdict="enriches", decided_by=DECIDED,
                      reason=f"surnom énoncé dans la connaissance {ref[:8]}")


# ───────────────────────────── access codes: in the vault, referenced here ─────────────────────────────
# Monsieur, 06/12/2026: « protège-les, mais garde-les utilisables par Walter » — a door code, an entry code, an access
# code stated in a message is no knowledge value (scrub_knowledge masks it) but is not lost either: it goes to his
# Bitwarden (walter-secret store, the existing write door of the vault: a secure note, never printed), and the place,
# project or person it opens gets an `acces` property naming the vault item (never the value).
ACCESS_WHAT = (r"digicode|code\s+(?:d['’]\s*acc[èe]s|d['’]\s*entr[ée]e|de\s+l['’]\s*entr[ée]e|de\s+(?:la\s+)?porte|du\s+portail|"
               r"de\s+l['’]\s*immeuble|du\s+b[âa]timent|du\s+garage|du\s+cadenas|de\s+la\s+r[ée]sidence)|door\s+code|gate\s+code")
ACCESS_WORD = re.compile(ACCESS_WHAT, re.I)
ACCESS = re.compile(r"(?i)(?P<what>" + ACCESS_WHAT + r")\s*(?:est|:|=)?\s*(?:le\s+|la\s+)?[«\"*]*\s*"
                    r"(?P<v>(?=[A-Za-z0-9#]*(?:\d|(?-i:[a-z][A-Z])))[A-Za-z0-9#]{3,20})(?![\w@.])")


def _vault_note(name: str, value: str, fields: dict) -> dict | None:
    cmd = ["walter-secret", "store", name, "--kind", "note", "--update"]
    for k, v in fields.items():
        cmd += ["--field", f"{k}={v}"]
    try:
        r = subprocess.run(cmd, input=value, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("properties.vault %s: %s", name, e)
        return None
    if r.returncode != 0:
        log.warning("properties.vault %s: %s", name, (r.stderr or "")[-200:])
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def _opens(conn, item: dict) -> dict | None:
    """What an access code opens, as the statement names it: a place, object or project among its subjects, else a
    place Memory knows that the text names (longest name, one entity only), else a tool or service among its
    subjects (an app's code), else its single person. Nothing sure → None (the code stays in the message only)."""
    t = fold(item["content"])
    ids = [str(x) for x in [*(item["subject_entity_ids"] or []), *((item["attributes"] or {}).get("entities") or [])]]
    rows = [dict(r) for r in conn.execute("""select entity_id::text id, entity_type, canonical_name name from core.entities
                                             where entity_id = any(%s::uuid[]) and status <> 'merged'""", (ids,)).fetchall()]

    def named(rs, types):
        rs = [r for r in rs if r["entity_type"] in types and len(fold(r["name"])) >= 3
              and re.search(rf"\b{re.escape(fold(r['name']))}\b", t)]
        if not rs:
            return None
        top = max(len(fold(r["name"])) for r in rs)
        best = [r for r in rs if len(fold(r["name"])) == top]
        return best[0] if len(best) == 1 else None
    hit = named(rows, ("place", "object", "project"))
    if not hit:
        places = [dict(r) for r in conn.execute(
            """select entity_id::text id, entity_type, canonical_name name from core.entities
               where entity_type in ('place', 'object') and status <> 'merged' and length(canonical_name) >= 6
                 and %s like '%%' || regexp_replace(lower(unaccent(canonical_name)), '[^a-z0-9]+', ' ', 'g') || '%%'""",
            (t,)).fetchall()]
        hit = named(places, ("place", "object"))
    hit = hit or named(rows, ("tool", "service"))
    if hit:
        return hit
    people = [r for r in rows if r["entity_type"] == "person"]
    return people[0] if len(people) == 1 else None


def secure_access(gate, item_id: str) -> dict:
    """An access code a statement speaks of → the vault (value from the original message, local) + an `acces`
    property + the statement's text pointing to the vault item. Idempotent (one vault item per entity and kind)."""
    out = {"stored": 0}
    it = gate.conn.execute("""select item_id::text, content, attributes, subject_entity_ids, source_event_ids, valid_from,
                                     status from core.derived_items where item_id = %s""", (item_id,)).fetchone()
    if not it or it["status"] not in ("derived", "verified") or not ACCESS_WORD.search(it["content"] or "") \
            or "→ coffre «" in (it["content"] or ""):
        return out
    found = None
    for e in gate.conn.execute("select event_id::text id, content, occurred_at from core.events where event_id = any(%s)",
                               (list(it["source_event_ids"] or []),)).fetchall() + [
            {"id": None, "content": it["content"], "occurred_at": it["valid_from"]}]:
        m = ACCESS.search(e["content"] or "")
        if m:
            found = (m, e)
            break
    if not found:
        return out
    m, ev = found
    target = _opens(gate.conn, dict(it))
    if not target:
        out["unplaced"] = True
        return out
    what = re.sub(r"\s+", " ", m["what"].lower())
    name = f"W.Alter · accès · {target['name'][:60]} · {what}"
    res = _vault_note(name, m["v"], {"entity": target["id"], "memory_item": item_id,
                                     **({"source_event": ev["id"]} if ev["id"] else {}),
                                     "said_on": str(ev["occurred_at"] or "")[:10]})
    if not res:
        out["vault_failed"] = True
        return out
    put(gate, target["id"], "acces", f"{what} → coffre « {name} »", source="memory", ref=item_id,
        events=[ev["id"]] if ev["id"] else [], said_by="Monsieur", stated_at=ev["occurred_at"],
        note=f"valeur dans Bitwarden, référence {res.get('reference')}")
    text = it["content"]
    if m["v"] in text:
        text = text.replace(m["v"], f"«secret:code → coffre « {name} »»")
    else:
        text = re.sub(r"«secret(?::code)?»", f"«secret:code → coffre « {name} »»", text, count=1)
    if text != it["content"]:
        gate.change(item_id, {"content": text}, op="qualify", key=f"access:{item_id}", verdict="corrects",
                    decided_by=DECIDED, reason="code d'accès rangé dans le coffre (Bitwarden), référencé ici")
    out["stored"] = 1
    return out


# ───────────────────────────── structured sources ─────────────────────────────
def _born(text: str) -> tuple[str, str, str] | None:
    """« 19 avril 1965 », « avril 1965 », « 1965 », « ABT 1965 » → (value, display, precision)."""
    t = (text or "").strip().lower()
    m = re.search(r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(\d{4})", t)
    if m:
        d = _date(int(m[1]), MONTHS[m[2]], int(m[3]))
        if d:
            return d.isoformat(), f"{d.day} {MONTH_NAMES[d.month]} {d.year}", "jour"
    m = re.search(r"(" + "|".join(MONTHS) + r")\s+(\d{4})", t)
    if m:
        return f"{m[2]}-{MONTHS[m[1]]:02d}", f"{m[1]} {m[2]}", "mois"
    m = re.search(r"\b(\d{4})\b", t)
    if m:
        return m[1], m[1], "année" if not re.search(r"abt|vers|env|about|bef|aft", t) else "approximative"
    return None


def sync_structured(*, tag: str = "properties-structured", entity: str | None = None) -> dict:
    """Address books, family tree and the old Kardex card → properties, each card its own source (idempotent)."""
    from . import knowledge
    from .db import connection
    out = {"entities": 0, "set": 0}
    with connection() as conn:
        gate = knowledge.Gate(conn, generation="g1", tag=tag, segment=None)
        rows = conn.execute("""select e.entity_id::text id, coalesce(e.merged_into::text, e.entity_id::text) target,
                                      e.attributes, e.updated_at, e.status, e.kardex_contact_id
                               from core.entities e
                               where (e.attributes ? 'contact' or e.attributes ? 'genealogy' or e.kardex_contact_id is not null)
                                 and (e.status <> 'merged' or e.merged_into is not null)
                                 and (%s::uuid is null or e.entity_id = %s::uuid or e.merged_into = %s::uuid)""",
                            (entity, entity, entity)).fetchall()
        for r in rows:
            tgt, a, src_id = r["target"], r["attributes"] or {}, r["id"]
            out["entities"] += 1
            c = a.get("contact") or {}
            book = f"carnet ({', '.join(c.get('books') or []) or '?'})"
            ref = f"contact:{src_id}"
            if c.get("birthday"):
                b = c["birthday"]
                d = _date(b["day"], b["month"], b.get("year"))
                if d:
                    out["set"] += put(gate, tgt, "anniversaire", d.strftime("%m-%d"), source=book, ref=ref,
                                      said_by="Monsieur (carnet)", display=f"{d.day} {MONTH_NAMES[d.month]}",
                                      precision="jour et mois") == "applied"
                    if b.get("year"):
                        out["set"] += put(gate, tgt, "naissance", d.isoformat(), source=book, ref=ref,
                                          said_by="Monsieur (carnet)", precision="jour",
                                          display=f"{d.day} {MONTH_NAMES[d.month]} {d.year}") == "applied"
            for k, ck in (("residence", "city"), ("pays", "country"), ("surnoms", "nickname")):
                if c.get(ck):
                    out["set"] += put(gate, tgt, k, c[ck], source=book, ref=ref, said_by="Monsieur (carnet)") == "applied"
            g = a.get("genealogy") or {}
            gref = f"genealogy:{src_id}"
            if g.get("born"):
                b = _born(g["born"])
                if b:
                    out["set"] += put(gate, tgt, "naissance", b[0], source="arbre généalogique", ref=gref,
                                      said_by="arbre généalogique", display=b[1], precision=b[2]) == "applied"
                    if b[2] == "jour":
                        d = date.fromisoformat(b[0])
                        out["set"] += put(gate, tgt, "anniversaire", d.strftime("%m-%d"), source="arbre généalogique",
                                          ref=gref, said_by="arbre généalogique", display=f"{d.day} {MONTH_NAMES[d.month]}",
                                          precision="jour et mois") == "applied"
            for k, gk in (("lieu_naissance", "birth_place"), ("lieu_deces", "death_place"), ("sexe", "sex")):
                if g.get(gk):
                    out["set"] += put(gate, tgt, k, g[gk], source="arbre généalogique", ref=gref,
                                      said_by="arbre généalogique") == "applied"
            if g.get("died"):
                b = _born(g["died"])
                out["set"] += put(gate, tgt, "deces", b[0] if b else g["died"], source="arbre généalogique", ref=gref,
                                  said_by="arbre généalogique", display=b[1] if b else g["died"],
                                  precision=b[2] if b else None) == "applied"
            if r["kardex_contact_id"] is not None and r["status"] != "merged":
                k = conn.execute("""select location_current, location_home, occupation, languages, nationality,
                                           updated_at from kardex.contacts where id = %s""",
                                 (r["kardex_contact_id"],)).fetchone()
                if k:
                    kref = f"kardex_contact:{r['kardex_contact_id']}"
                    for key, col in (("localisation", "location_current"), ("residence", "location_home"),
                                     ("metier", "occupation")):
                        if k[col]:
                            out["set"] += put(gate, tgt, key, str(k[col])[:160], source="kardex_legacy", ref=kref,
                                              said_by="ancienne fiche Kardex (Hermes)", stated_at=k["updated_at"],
                                              note="ancienne fiche, jamais revue depuis") == "applied"
                    for key, col in (("langues", "languages"), ("nationalite", "nationality")):
                        vals = k[col] if isinstance(k[col], list) else [k[col]] if k[col] else []
                        for v in vals:
                            out["set"] += put(gate, tgt, key, str(v)[:60], source="kardex_legacy", ref=kref,
                                              said_by="ancienne fiche Kardex (Hermes)", stated_at=k["updated_at"]) == "applied"
    return out


def backfill(*, tag: str = "properties-backfill", limit: int | None = None, entity: str | None = None) -> dict:
    """The current g1 knowledge read once through observe() (no model): what its words already establish."""
    from . import knowledge
    from .db import connection
    out = {"items": 0, "set": 0, "aliases": 0, "errors": 0}
    rx = r"(anniversaire|n[ée]e? (le|en)|ans le|surnom|vit |habite|réside|demeure|est (actuellement |maintenant |encore |toujours |déjà |bien |de nouveau )?((arrivée?|rentrée?|revenue?|de retour|retournée?|installée?|partie?) )?(à|au|aux|en|dans|sur|chez) |se trouve|séjourne)"
    with connection() as conn:
        ids = [r["item_id"] for r in conn.execute(
            """select item_id::text from core.derived_items
               where generation = 'g1' and status in ('derived', 'verified') and content ~* %s
                 and (%s::uuid is null or subject_entity_ids @> array[%s::uuid])
               order by coalesce(valid_from, created_at)""" + (f" limit {int(limit)}" if limit else ""),
            (rx, entity, entity)).fetchall()]
        gate = knowledge.Gate(conn, generation="g1", tag=tag, segment=None)
        for i in ids:
            r = observe(gate, i)
            out["items"] += 1
            out["set"] += r["set"]
            out["aliases"] += r["aliases"]
            out["errors"] += "error" in r
    return out


# ───────────────────────────── reading ─────────────────────────────
def of(conn, entity_id: str) -> dict:
    r = conn.execute("select attributes->'properties' p from core.entities where entity_id = %s", (entity_id,)).fetchone()
    return (r or {}).get("p") or {}


def _d(v) -> str:
    if not v:
        return "?"
    try:
        return datetime.fromisoformat(str(v)).strftime("%d/%m/%Y")
    except ValueError:
        return str(v)[:10]


def _age(born, props: dict) -> str:
    """« , 36 ans » from a full birth date; nothing for a year alone or for someone who died."""
    if any(e.get("status") != "withdrawn" for e in props.get("deces") or []):
        return ""
    try:
        b, t = date.fromisoformat(str(born)), date.today()
    except ValueError:
        return ""
    n = t.year - b.year - ((t.month, t.day) < (b.month, b.day))
    return f", {n} ans" if 0 <= n < 120 else ""


def lines(props: dict, *, cloud: bool = True, keys=None, past: int = 1) -> list[str]:
    """Properties as lines a reader (person card, Context, a model) reads: current values first, contradictions
    said as such, the last past value of a state, the old card's values only where Memory has none.
    cloud=True: a sensitive key says only that it is known (callers pass cloud=False when read_policy lets the cloud
    model reason on everything, organic.toml [privacy] kardex_cloud = "full"); shown, it is marked never to repeat."""
    from . import certainty
    out = []
    order = list(vocab()) + sorted(k for k in props if k not in vocab())
    for k in order:
        entries = props.get(k)
        if not entries or (keys and k not in keys):
            continue
        if cloud and sensitive(k):
            out.append(f"- {label(k)} : connu (local, non transmis)")
            continue
        if not (keys and k in keys):               # certainty.annotate: a weak value is said only when it is asked for
            entries = [e for e in entries if (e.get("certainty") or {}).get("band") != "basse"]
        cur = [e for e in entries if e.get("status") == "current"]
        con = [e for e in entries if e.get("status") == "contested"]
        old = [e for e in entries if e.get("status") == "past"]
        leg = [e for e in entries if e.get("status") == "legacy"]

        def one(e):
            v = e.get("display") or e["value"]
            if e.get("certainty") and k == "naissance":
                v = f"{v}{_age(e['value'], props)}"
            doubt = certainty.phrase(e.get("certainty"))
            if e.get("status") == "legacy":            # the line already says where it comes from
                return f"{v} (fiche du {_d(e.get('stated_at'))}){doubt}"
            src = e.get("source")
            bits = [e.get("said_by") or src, f"le {_d(e.get('stated_at'))}" if e.get("stated_at") else None,
                    e.get("precision"), e.get("note"),
                    f"réf. {e['refs'][0][:8]}" if e.get("refs") and src == "memory" else src
                    if src not in ("memory", e.get("said_by")) else None]
            return f"{v} ({' · '.join(str(b) for b in dict.fromkeys(bits) if b)}){doubt}"
        ranked = sorted(con, key=lambda e: -((e.get("certainty") or {}).get("score") or 0))
        if len(con) > 1 and all(e.get("certainty") for e in con):     # the proofs decide what is said first, and how
            best, rest = ranked[0], ranked[1:]
            near = best["certainty"]["score"] < CLEARLY * rest[0]["certainty"]["score"]
            out.append(f"- {label(k)} : " + ("le plus probable : " if near else "") + one(best) + " ; autre version, "
                       + ("presque aussi appuyée : " if near else "bien moins appuyée : ") + " ; ".join(one(e) for e in rest))
        elif con:
            out.append(f"- {label(k)} : CONTRADICTION entre les sources, non tranchée — " + " ; ".join(one(e) for e in con))
        if cur:
            out.append(f"- {label(k)} : " + " ; ".join(one(e) for e in cur)
                       + (" — sensible : ne jamais le transmettre à un tiers" if sensitive(k) else ""))
        if old and past and nature(k) == "state":
            last = sorted(old, key=lambda e: e.get("stated_at") or "")[-past:]
            out.append(f"  avant : " + " ; ".join(f"{one(e)} jusqu'au {_d(e.get('until'))}" for e in last))
        if leg and not (cur or con):
            out.append(f"- {label(k)} (ancienne fiche Kardex, Hermes, jamais revue) : " + " ; ".join(one(e) for e in leg))
    return out
