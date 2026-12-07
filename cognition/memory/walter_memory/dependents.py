"""What rests on a piece of knowledge, re-examined when it falls (07/12/2026, Monsieur: « L'absence de réexamen des
connaissances dérivées constitue une lacune importante … Une correction ne doit pas invalider automatiquement tout ce qui
lui est associé »).

No new store: the dependencies are the existing links of core.provenance between items — `enriches`, `supports` (and
`derives_from` for a deduction that names its premises) are dependencies; `contradicts` and `supersedes` are not (an
association or a newer version is not a premise). Understandings depend on their proofs through views.evidence.

When an item falls — retracted, contested, or superseded by a correction — (assimilation marks `knowledge.dependents`):
  - a dependent item that still has other support (its own messages beyond the fallen one's, or another live premise)
    stays as it is: its understandings are reconsidered (understanding.mark_changed), nothing else;
  - a contested item is doubted, not false: what rests on it is only reconsidered;
  - a dependent item whose only support was a retracted or corrected one is marked contested (attributes.contested, as knowledge.py marks a contradiction; reversible, through the knowledge gate, the
    reason says which source fell); its own dependents follow by the same path (its change is an event like any other);
  - an item merely replaced by a newer version (an update, not a correction) or past its validity is HISTORY, not an
    error: nothing that rests on it is invalidated;
  - the understanding points that cite the fallen item lose that proof, point by point, without a model
    (understanding.amend): a point with other proofs stays, a point left without any is marked « à réexaminer » — so a
    Builder's deep understanding benefits from the correction without a new investigation, and the routine
    understandings are reconsidered as before."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from .db import connection

log = logging.getLogger("walter.dependents")
DEPENDS = ("enriches", "supports", "derives_from")
FALLEN = ("retracted", "superseded")         # statuses; « contested » is attributes.contested (knowledge.py)
DECIDED = "deterministic:dependents"


def why_fallen(conn, item_id: str) -> str | None:
    """« retirée » | « contestée » | « corrigée » — or None when the item stands, or was only replaced by a newer
    version (history, not error)."""
    r = conn.execute("select status, attributes from core.derived_items where item_id = %s", (item_id,)).fetchone()
    if not r:
        return None
    if r["status"] == "retracted":
        return "retirée"
    if (r["attributes"] or {}).get("contested") and r["status"] != "superseded":   # contested = a mark, not a status
        return "contestée"
    if r["status"] != "superseded":
        return None
    by = conn.execute("""
        select d.kind, d.attributes from core.provenance p join core.derived_items d on d.item_id::text = p.target_id
        where p.target_table = 'derived_items' and p.source_type = 'derived' and p.source_id = %s and p.role = 'supersedes'
        order by p.created_at desc limit 1""", (item_id,)).fetchone()
    a = (by or {}).get("attributes") or {}
    if by and (by["kind"] == "correction" or a.get("act") == "correction" or str(a.get("corrects")).lower() == "true"):
        return "corrigée"
    return None


def recheck(item_id: str, *, apply: bool = True) -> dict:
    """Re-examine what rests on one item. → counts {kept, contested, points, views}."""
    from . import knowledge, understanding
    out = {"item": item_id, "why": None, "kept": 0, "contested": 0, "views": 0, "points": 0}
    with connection() as conn:
        why = why_fallen(conn, item_id)
        out["why"] = why
        if not why:
            return out
        src = conn.execute("select source_event_ids::text[] ev from core.derived_items where item_id = %s", (item_id,)).fetchone()
        fallen_ev = set((src or {}).get("ev") or [])
        deps = conn.execute("""
            select d.item_id::text id, d.source_event_ids::text[] ev, d.attributes, p.role
            from core.provenance p join core.derived_items d on d.item_id::text = p.target_id
            where p.target_table = 'derived_items' and p.source_type = 'derived' and p.source_id = %s
              and p.role = any(%s) and d.status in ('derived', 'verified')
              and not coalesce((d.attributes->>'contested')::boolean, false)""", (item_id, list(DEPENDS))).fetchall()
        gate = knowledge.Gate(conn, generation="g1", tag=f"dependents-{datetime.now(timezone.utc):%Y-%m-%d}", segment=None)
        for d in deps:
            other_premise = conn.execute("""
                select 1 from core.provenance p join core.derived_items s on s.item_id::text = p.source_id
                where p.target_table = 'derived_items' and p.target_id = %s and p.source_type = 'derived' and p.source_id <> %s
                  and p.role = any(%s) and s.status in ('derived', 'verified') limit 1""", (d["id"], item_id, list(DEPENDS))).fetchone()
            own = set(d["ev"] or []) - fallen_ev
            if other_premise or own or why == "contestée":     # a contested premise is doubted, not false: re-read only
                out["kept"] += 1
                understanding.mark_changed(conn, d["id"])
                continue
            out["contested"] += 1
            if apply:
                a = {**(d["attributes"] or {}), "contested": True,
                     "contested_by": {"source": item_id, "why": why, "link": d["role"],
                                      "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}}
                gate.change(d["id"], {"attributes": a}, op="contest", key=f"dependents:{item_id}:{d['id']}",
                            decided_by=DECIDED, reason=f"sa seule base ({d['role']}) a été {why}")
    if apply and why != "contestée":
        r = revise_points(item_id, why)
        out["views"], out["points"] = r["views"], r["points"]
    return out


def revise_points(item_id: str, why: str) -> dict:
    """Every understanding citing the fallen item: that proof leaves the points and connections that cite it, no model."""
    from . import understanding
    with connection() as conn:
        r = conn.execute("""select p.target_id from core.provenance p where p.target_table = 'derived_items'
                            and p.source_type = 'derived' and p.source_id = %s and p.role = 'supersedes'
                            order by p.created_at desc limit 1""", (item_id,)).fetchone()
        by = r["target_id"] if r and why == "corrigée" else None
        keys = [r["view_key"] for r in conn.execute("""
            select distinct e.view_key from views.evidence e join views.view v using (view_key)
            where e.ref_kind = 'derived' and e.ref_id = %s and v.status = 'active' and v.generation = 'g1' and v.attributes ? 'use'""",
            (item_id,))]
    n_points, n_views = 0, 0
    for key in keys:
        hit = {"n": 0}

        def change(refs, hit=hit):
            refs, notes, n = drop_proof(refs, item_id, why, by)
            hit["n"] += n
            return refs, notes
        r = understanding.amend(key, change, reason=f"une preuve a été {why}", decided_by=DECIDED)
        if r.get("status") not in ("unchanged", "missing"):
            n_views += 1
            n_points += hit["n"]
    return {"views": n_views, "points": n_points}


def drop_proof(refs: dict, item_id: str, why: str, by: str | None = None) -> tuple[dict, list[str], int]:
    """The fallen item leaves the points and connections citing it (07/12/2026, Monsieur: « préserve les nuances et les
    informations encore soutenues par d'autres preuves. Une modification déterministe ne doit pas introduire une nouvelle
    interprétation non vérifiée »): texts, nuances, kinds and a connection's basis are never rewritten; the point or
    connection says which proof fell (understanding.fallen_note), and what corrected it is named for the next reading,
    never added as a proof. → (refs, notes, points touched)."""
    notes, n = [], 0
    fell = {"item": item_id, "why": why, **({"by": by} if by else {})}
    for p in refs.get("points") or []:
        for c in p.get("connects") or []:
            if item_id in (c.get("items") or []):
                c["items"] = [i for i in c["items"] if i != item_id]
                c["fallen"] = [*(c.get("fallen") or []), fell]
                if not c["items"]:
                    c["to_review"] = f"la seule preuve de ce lien a été {why}"
                notes.append(f"lien « {str(c.get('label') or '')[:80]} » : une preuve {why}")
        if item_id not in (p.get("items") or []):
            continue
        p["items"] = [i for i in p["items"] if i != item_id]
        p["fallen"] = [*(p.get("fallen") or []), fell]
        n += 1
        if not p["items"] and not p.get("events"):
            p["to_review"] = f"sa seule preuve a été {why}"
            notes.append(f"« {str(p.get('text') or '')[:120]} » : à réexaminer, sa seule preuve a été {why}")
        else:
            notes.append(f"« {str(p.get('text') or '')[:120]} » : une preuve {why}, d'autres le fondent encore")
    return refs, notes, n
