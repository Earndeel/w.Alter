"""Whose birthday is that date, read in the original (24/12/2026).

Monsieur, asked which of two dates was his sister's birthday: « t'es pas censé me demander, t'es censé le savoir ». The
fixed formulas of properties.readings missed half of the dates that were plainly said (« née le 21 janvier 1999 » in
brackets) and could not tell a birthday from the date of a reminder. Here Walter Decision answers, once per statement,
for each person and each date it names: birth, party held another day, something else, unclear — reading the statement
and the message it comes from (signal birth_date). A date that is something else leaves the card; a date said joins it.
When two dates still stand for one person, Monsieur's own birthday messages to her (the day he sent them) are counted
as one more source. Nothing is ever asked of Monsieur. Setting: organic.toml [kardex] births = "off" | "on"."""
from __future__ import annotations

import json
import logging
import re
from datetime import timedelta

from . import properties
from .db import connection

log = logging.getLogger(__name__)
PROCESSOR, VERSION = "properties.birth", "1"
SURE = .6                                  # of the answer given; under it the fixed formulas keep what they read
PEOPLE_MAX, DAYS_MAX = 6, 4                # a longer list is a register, not a statement about someone
WORDS = re.compile(r"anniv|birthday|\bbday\b|naissance|\bnée?s?\b|\bborn\b|\bans\b", re.I)
DAY = re.compile(r"\b(\d{1,2})(?:er)?\s+(" + "|".join(sorted(properties.MONTHS, key=len, reverse=True)) + r")\b(?:\s+((?:19|20)\d{2}))?", re.I)
BORN = re.compile(r"\bnée?(?:\(e\))?\s+(?:à\s+[^,;.()]{2,40}\s+)?le\s*$|\bdate de naissance\s*(?::|est(?: le)?)?\s*(?:le\s*)?$", re.I)
WISH = r"\m(joyeux|joyeuse|bon|happy)\M.{0,12}\m(anniv\w*|birthday|bday)\M|\mhbd\M"
WISHES = "vœux de Monsieur"


def enabled() -> bool:
    from . import organic
    return (organic.settings().get("kardex") or {}).get("births") == "on"


def days(text: str) -> dict[str, int | None]:
    """{« 01-21 »: the year of birth when it is said as one, else None}, in the order of the text."""
    out: dict[str, int | None] = {}
    for m in DAY.finditer(text or ""):
        d = properties._date(int(m[1]), properties.MONTHS[m[2].lower()], None)
        if d:
            year = int(m[3]) if m[3] and BORN.search(text[:m.start()]) else None
            k = d.strftime("%m-%d")
            out[k] = out.get(k) or year
    return out


def wants(item: dict) -> bool:
    text = item.get("content") or ""
    return bool(WORDS.search(text)) and 0 < len(days(text)) <= DAYS_MAX


def _original(conn, item: dict) -> str:
    """What the message itself says around the birth words, with its date (a mail can be long)."""
    out = []
    for r in conn.execute("""select content t, (occurred_at at time zone 'Europe/Paris')::date d from core.events
                             where event_id = any(%s::uuid[]) order by occurred_at limit 2""",
                          ([str(x) for x in (item["source_event_ids"] or [])[:2]],)):
        t = r["t"] or ""
        at, spans = -1, []
        for m in WORDS.finditer(t):
            if m.start() > at:
                spans.append(t[max(0, m.start() - 200):m.start() + 250])
                at = m.start() + 250
        out.append(f"[message du {r['d']}] " + (" […] ".join(spans[:4]) or t[:600]))
    return "\n".join(out)[:2400]


def _read(conn, item_id: str) -> dict | None:
    return conn.execute("""select item_id::text id, content, status, generation, attributes, subject_entity_ids, source_event_ids,
                                  valid_from, created_at, epistemic, privacy_class cls
                           from core.derived_items where item_id = %s""", (item_id,)).fetchone()


def _people(conn, it: dict) -> list[dict]:
    ids = [str(x) for x in it["subject_entity_ids"] or []] + [str(e) for e in (it["attributes"] or {}).get("entities") or []]
    people, _, me = properties._people(conn, list(dict.fromkeys(ids)))
    return [p for p in people if p["id"] != me]


def _hash(it: dict, people: list[dict]) -> str:
    from . import processing
    return processing.inputs_hash({"text": it["content"], "events": [str(x) for x in it["source_event_ids"] or []],
                                   "people": sorted(p["id"] for p in people)})


def answers(conn, item_id: str) -> dict[tuple[str, str], tuple[str, float]]:
    """What was already answered for this statement: {(person, « 01-21 »): (choice, probability)}."""
    r = conn.execute("""select outcome from processing.decisions where processor = %s and version = %s and input_key = %s
                        order by decided_at desc limit 1""", (PROCESSOR, VERSION, item_id)).fetchone()
    return {tuple(k.split("|")): tuple(v) for k, v in ((r or {}).get("outcome") or {}).items()}


def refused(conn, item_id: str) -> set[tuple[str, str]]:
    """The (person, day) this statement was found not to be the birthday of: the formulas must not write them again."""
    return {k for k, (c, p) in answers(conn, item_id).items() if c in ("autre", "fete") and p >= SURE}


def _record(conn, item_id: str, h: str, out: dict, model, cls) -> None:
    conn.execute("""insert into processing.decisions (processor, version, inputs_hash, input_key, refs, outcome, model, privacy_class)
                    values (%s, %s, %s, %s, %s::uuid[], %s, %s, %s) on conflict do nothing""",
                 (PROCESSOR, VERSION, h, item_id, [item_id], json.dumps(out), model, cls))


def judge(item_id: str, *, decide=None) -> dict[tuple[str, str], tuple[str, float]]:
    """Asked once for this very statement; raises when nobody answers (the queue tries again)."""
    from . import llm, privacy
    from .knowledge import _signal
    with connection() as conn:
        it = _read(conn, item_id)
        if not it or it["status"] not in ("derived", "verified") or it["generation"] != "g1" or not wants(it):
            return {}
        people = _people(conn, it)
        if not 0 < len(people) <= PEOPLE_MAX or properties.second_hand(conn, it) or not privacy.model_may_receive(it["cls"]):
            _record(conn, item_id, _hash(it, people), {}, None, it["cls"])      # nothing to ask: not queued again
            return {}
        h = _hash(it, people)
        if conn.execute("select 1 from processing.decisions where processor = %s and version = %s and inputs_hash = %s",
                        (PROCESSOR, VERSION, h)).fetchone():
            return answers(conn, item_id)
        original = _original(conn, it)
    q, ask, keys = _signal("birth_date"), {}, {}
    for n, p in enumerate(people, 1):
        for d in days(it["content"]):
            k = f"P{n}_{d.replace('-', '_')}"
            keys[k] = f"{p['id']}|{d}"
            said = f"{int(d[3:])} {properties.MONTH_NAMES[int(d[:2])]}"
            ask[k] = {"type": "choice", "criteria": q["criteria"],
                      "instructions": q["instructions"].replace("{date}", said).replace("{personne}", p["name"])}
    got = (decide or llm.decide)({"fait": it["content"][:600], "original": original}, ask, processor="memory.reconcile",
                                 privacy_class=it["cls"], budget="recurring", purpose="birth date?", timeout=30)
    out = {}
    for k, who in keys.items():
        a = (got.get("answers") or {}).get(k)
        if not isinstance(a, dict) or not a.get("choice"):
            raise RuntimeError("birth date: incomplete answer")
        p = (a.get("probabilities") or {}).get(a["choice"])
        out[who] = (a["choice"], round(float(1 if p is None else p), 3))
    with connection() as conn:
        _record(conn, item_id, h, out, got.get("model"), it["cls"])
    return {tuple(k.split("|")): v for k, v in out.items()}


def run(item_id: str, *, decide=None) -> dict:
    """One statement: its dates join or leave the cards of the people it names."""
    from . import knowledge
    out = {"set": 0, "removed": 0, "wishes": 0}
    got = judge(item_id, decide=decide)
    if not got:
        return out
    with connection() as conn:
        it = _read(conn, item_id)
        gate = knowledge.Gate(conn, generation="g1", tag=None, segment=None)
        years = days(it["content"])
        for (who, day), (choice, p) in got.items():
            if p < SURE or choice == "flou":
                continue
            if choice != "naissance":
                out["removed"] += properties.drop(gate, who, day, item_id)
                continue
            d = properties._date(int(day[3:]), int(day[:2]), years.get(day))
            common = dict(source="memory", ref=item_id, events=[str(x) for x in (it["source_event_ids"] or [])][:4],
                          said_by=properties.WHO_SAID.get(it["epistemic"] or "", it["epistemic"]),
                          stated_at=it["valid_from"] or it["created_at"])
            said = f"{d.day} {properties.MONTH_NAMES[d.month]}"
            out["set"] += properties.put(gate, who, "anniversaire", day, display=said, precision="jour et mois", **common) == "applied"
            if years.get(day):
                out["set"] += properties.put(gate, who, "naissance", d.isoformat(), display=f"{said} {d.year}", precision="jour",
                                             basis="dit", **common) == "applied"
        for who in {k[0] for k in got}:
            out["wishes"] += wishes(gate, who)
    return out


def wishes(gate, who: str) -> int:
    """Two birthdays stand for this person: the days Monsieur wished it in their own conversation speak. Only a day that
    one of the two names (or its morrow) counts: it settles between them, it never proposes a third."""
    conn = gate.conn
    vals = [e for e in properties.of(conn, who).get("anniversaire") or [] if e.get("status") == "contested"]
    if len({e["value"] for e in vals}) < 2:
        return 0
    rows = conn.execute("""
        with mine as (select distinct e.source, e.thread_id from core.identity_links l
                      join core.events e on e.actor_identity_id = l.identity_id
                      where l.entity_id = %s and l.status = 'confirmed' and e.thread_id is not null)
        select e.event_id::text id, (e.occurred_at at time zone 'Europe/Paris')::date d, e.occurred_at at
        from core.events e join core.source_identities s on s.identity_id = e.actor_identity_id and s.is_self
        where (e.source, e.thread_id) in (select source, thread_id from mine) and e.content ~* %s and length(e.content) < 400
          and (select count(distinct x.actor_identity_id) from core.events x where x.source = e.source and x.thread_id = e.thread_id
               and x.actor_identity_id is not null) <= 2
        order by e.occurred_at desc limit 40""", (who, WISH)).fetchall()
    n = 0
    for r in rows:
        exact = [e for e in vals if e["value"] == r["d"].strftime("%m-%d")]
        eve = [e for e in vals if e["value"] == (r["d"] - timedelta(days=1)).strftime("%m-%d")]
        for e in (exact or eve)[:1]:           # two dates one day apart: the day itself wins over « a day late »
            n += properties.put(gate, who, "anniversaire", e["value"], source=WISHES, ref=f"wish:{r['id']}", events=[r["id"]],
                                stated_at=r["at"], precision="jour et mois", display=e.get("display"),
                                said_by="vœux envoyés ce jour-là") == "applied"
    return n


def backlog() -> int:
    """The statements in force that name a person and a birth word with a date, never read: queued once."""
    from . import processing
    with connection() as conn:
        rows = conn.execute("""select item_id::text id, content from core.derived_items d where generation = 'g1'
            and status in ('derived', 'verified') and kind not in ('summary', 'understanding')
            and content ~* '(anniv|birthday|naissance|\\mnée?\\M|\\mans\\M)' and content ~ '\\d{1,2}(er)? [[:alpha:]]+'
            and not exists (select 1 from processing.decisions p where p.processor = %s and p.version = %s and p.input_key = d.item_id::text)""",
                            (PROCESSOR, VERSION)).fetchall()
        n = 0
        for r in rows:
            if wants(r):
                processing.mark(conn, PROCESSOR, r["id"], reason="backlog", settle=0)
                n += 1
    return n
