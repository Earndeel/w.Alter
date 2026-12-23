"""When a card is read again (lot 3, 23/12/2026, Monsieur: « des analyses profondes n'ont pas besoin d'être refaites »).

The gate stands before the understanding step (assimilation._understand_round) and costs no model call:
    a person's aspect  never by default (her card holds the same facts, sorted by drawer);
    person, relation   enough new facts AND enough time since the last reading AND calm; at once when Monsieur corrects
                       something or when life changes (a move, a birth, a new job…); someone quiet for a month is read
                       again on a few facts;
    project            only an active one, at most once per `hours`;
    anything else      never by default: what is known stays searchable, and the next reading asked for sees it all;
    Monsieur himself   unchanged.
Nothing is lost while a card waits: the facts are already served one by one, only their summary is older.
Switch: organic.toml [kardex.refresh] mode ("off" = every marked card is read, as before)."""
from __future__ import annotations

import tomllib
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from .db import connection
from .drawers import CONFIG, _rx, plain

DEFAULTS = {"mode": "off", "facts": 20, "hours": 8, "calm_min": 60, "quiet_days": 30, "quiet_facts": 5, "same_change_days": 14}
AGAIN_H = 6                      # a card that waits is looked at again at the latest then (a new fact brings it back sooner)
CORRECTION = "owner correction"
NOT_FACTS = ("summary", "understanding")


def settings() -> dict:
    from . import organic
    return {**DEFAULTS, **((organic.settings().get("kardex") or {}).get("refresh") or {})}


def enabled() -> bool:
    return settings()["mode"] == "on"


@lru_cache(maxsize=1)
def _changes() -> list[tuple[str, object, object]]:
    return [(c["nom"], _rx(c["mots"]), _rx(c["sauf"]) if c.get("sauf") else None)
            for c in tomllib.loads((CONFIG / "kardex-map.toml").read_text()).get("changement") or []]


def life_changes(text: str) -> list[str]:
    """The changes of life a fact states (« a déménagé », « est enceinte »); a wish or a plan is not one."""
    t = plain(text)
    return [name for name, rx, but in _changes() if rx.search(t) and not (but and but.search(t))]


def decide(kind: str, facts: list[dict], last: datetime | None, now: datetime, *, reason: str = "", active: bool = True,
           cfg: dict | None = None) -> dict:
    """{"do": "read" | "wait" | "drop", "why", "until", "urgent"} for one card. `facts` = [{"seen", "text"}] about its
    subject, any order; `last` = when it was last read."""
    c = cfg or settings()
    if kind != "other" and CORRECTION in (reason or ""):
        return {"do": "read", "why": "correction de Monsieur", "urgent": True}
    if kind in ("other", "aspect"):
        return {"do": "drop", "why": "lu seulement à la demande"}
    again = now + timedelta(hours=AGAIN_H)
    if kind == "project":
        if not active:
            return {"do": "drop", "why": "projet à l'arrêt"}
        free = last + timedelta(hours=c["hours"]) if last else now
        return {"do": "read", "why": "projet actif"} if free <= now else {"do": "wait", "why": "lu récemment", "until": min(free, again)}
    fresh = [f for f in facts if last is None or f["seen"] > last]
    if not fresh:
        return {"do": "wait", "why": "aucun fait nouveau", "until": again}
    known = {n for f in facts if last is not None and last - timedelta(days=c["same_change_days"]) < f["seen"] <= last
             for n in life_changes(f["text"])}
    new = sorted({n for f in fresh for n in life_changes(f["text"])} - known)
    if new:
        return {"do": "read", "why": "changement de vie : " + ", ".join(new), "urgent": True}
    n, start = len(fresh), last or min(f["seen"] for f in fresh)
    quiet = now - start >= timedelta(days=c["quiet_days"]) and n >= c["quiet_facts"]
    if n < c["facts"] and not quiet:
        return {"do": "wait", "why": f"{n} fait(s) nouveau(x)", "until": again}
    free = max(start + timedelta(hours=c["hours"]) if last else now, max(f["seen"] for f in fresh) + timedelta(minutes=c["calm_min"]))
    if free > now:
        return {"do": "wait", "why": "lu récemment ou échange en cours", "until": min(free, again)}
    return {"do": "read", "why": f"{n} faits nouveaux" + (" après un mois calme" if n < c["facts"] else "")}


def kind_of(use: str, base: str, types: dict[str, str]) -> str:
    """owner | person | aspect (of a person) | project | other"""
    base, _, aspect = base.partition("/")
    ids = base.split("+")
    if base == "owner":
        return "owner"
    if aspect and types.get(base) == "person":
        return "aspect"
    if use == "bond" or any(types.get(i) == "person" for i in ids):
        return "person"
    return "project" if any(types.get(i) == "project" for i in ids) else "other"


def facts_of(conn, ids: list[str], since: datetime | None = None) -> dict[str, list[dict]]:
    """{entity_id: [{seen, text, ents, bond}]}, what is known of each person, as it was learnt; bond = it bears on the
    relation with Monsieur."""
    from .understanding import BOND_ABOUT
    out: dict[str, list[dict]] = {i: [] for i in ids}
    for r in conn.execute(f"""
            select s.id::text id, d.created_at seen, left(d.content, 400) text, d.subject_entity_ids::text[] ents, {BOND_ABOUT} bond
            from core.derived_items d cross join lateral unnest(d.subject_entity_ids) s(id)
            where d.subject_entity_ids && %s::uuid[] and s.id = any(%s::uuid[]) and d.generation = 'g1' and d.status in ('derived', 'verified')
              and d.kind <> all(%s) and (%s::timestamptz is null or d.created_at > %s)""",
            (ids, ids, list(NOT_FACTS), since, since)):
        out[r["id"]].append({k: r[k] for k in ("seen", "text", "ents", "bond")})
    return out


def own_facts(use: str, base: str, facts: dict[str, list[dict]]) -> list[dict]:
    """The facts a card is about: a person's; for the relation with Monsieur, those that bear on it; between two people,
    those about both."""
    ids = base.split("+")
    got = next((facts[i] for i in ids if facts.get(i)), [])
    if len(ids) > 1:
        return [f for f in got if set(ids) <= set(f["ents"])]
    return [f for f in got if f["bond"]] if use == "bond" else got


def gate(rows: list[dict], now: datetime | None = None) -> tuple[list[dict], dict]:
    """(the cards to read now, {"wait": n, "drop": n}). The others leave the queue or come back later."""
    from . import processing, understanding as U
    if not rows or not enabled():
        return rows, {}
    now = now or datetime.now(timezone.utc)
    split = {r["key"]: (U.split(r["key"])[0], U.facet(U.split(r["key"])[1])[0]) for r in rows}
    ids = sorted({i for _, b in split.values() for i in b.split("+") if len(i) == 36})
    with connection() as conn:
        types = {r["id"]: r for r in conn.execute("""select entity_id::text id, entity_type t, status from core.entities
                                                     where entity_id = any(%s::uuid[])""", (ids,))} if ids else {}
        kinds = {k: kind_of(u, k.partition(":")[2], {i: r["t"] for i, r in types.items()}) for k, (u, b) in split.items()}
        people = sorted({i for k, (_, b) in split.items() if kinds[k] == "person" for i in b.split("+") if (types.get(i) or {}).get("t") == "person"})
        facts = facts_of(conn, people) if people else {}
        read = {r["k"]: r["at"] for r in conn.execute("""
            select w.view_key k, greatest(max(v.built_at), max((w.attributes->>'looked_at')::timestamptz)) at
            from views.view w join views.version v using (view_key) where w.view_key = any(%s) and w.status = 'active' group by 1""",
            (list(split),))}
    go, n = [], {"wait": 0, "drop": 0}
    for r in rows:
        u, b = split[r["key"]]
        if kinds[r["key"]] == "owner":
            go.append(r)
            continue
        ids_ = b.split("+")
        d = decide(kinds[r["key"]], own_facts(u, b, facts), read.get(r["key"]), now, reason=r.get("reason") or "",
                   active=all((types.get(i) or {}).get("status") == "active" for i in ids_))
        if d["do"] == "read":
            go.append({**r, "urgent": d["why"] if d.get("urgent") else None})
        elif d["do"] == "drop":
            processing.done(r)
            n["drop"] += 1
        else:
            processing.wait(r, d["until"], d["why"])
            n["wait"] += 1
    return go, n
