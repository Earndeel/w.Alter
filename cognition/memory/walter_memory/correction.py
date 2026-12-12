"""The owner corrects his memory from a conversation (Monsieur, 05/12/2026: « Je valide la capacité de corriger
directement ma compréhension depuis une conversation avec Walter »).

Nothing new is stored beside what exists: the correction is one more piece of knowledge through the knowledge write
gate (stated by him, sourced by his own message), and each kind of target is changed by the mechanism that owns it —
  item:<uuid>          a piece of knowledge, a preference, a relation, an obsolete fact, a wrong attribution written
                       as knowledge → knowledge.apply(« corrects »): a new version in its lineage, the old one superseded
                       (kept, dated, revertible)
  event:<uuid>         a misread or misattributed event → the knowledge derived from it is contested by the correction
                       (knowledge.apply « contradicts » semantics, the event itself never changes: append-only)
  <view key>#<n>       a point of an understanding (an interpretation, a hypothesis, a connection, a deep reading) →
  <view key>#<words>   understanding.amend: a new version where that point says what he said, its former text kept in
                       the point and in the earlier version
  (none)               the correction is recorded; the reconciliation of existing knowledge links it to what it
                       corrects (knowledge.reconcile_existing), like any statement
What rests on the corrected element is found through the existing evidence links (views.evidence) and marked for a
targeted reconsideration (understanding.mark → processing queue): never a full rebuild of the portrait. Until it is
reconsidered, readers show the correction next to the point it touches (understanding._proof).
Guard: `said` must be his own words, found verbatim in one of his messages (core.events message.sent) — an agent
cannot correct his memory in his name.
"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime, timezone

from . import knowledge, privacy
from .db import connection

DECIDED_BY = "owner:conversation"
PROCESSOR = "owner.correction"
LOOKBACK_DAYS = 14
WAIT_S = 30                          # his message may still be on its way into core.events (~20 s after it is sent)


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[«»\"“”'’]", " ", s or "").lower().split())


def owner_message(conn, said: str) -> dict | None:
    """The owner's message that contains `said` (normalised), the most recent of the last LOOKBACK_DAYS."""
    want = _norm(said)
    if len(want) < 8:
        return None
    words = [w for w in want.split() if len(w) >= 4][:6] or want.split()[:3]
    like = "%" + "%".join(words) + "%"
    rows = conn.execute("""
        select event_id::text id, occurred_at, source, thread_id, privacy_class, content, payload::text p
        from core.events where event_type = 'message.sent' and occurred_at > now() - make_interval(days => %s)
          and (content ilike %s or payload::text ilike %s)
          and coalesce(payload->>'role', 'user') = 'user'
        order by occurred_at desc limit 50""", (LOOKBACK_DAYS, like, like)).fetchall()
    for r in rows:
        if want in _norm(r["content"]) or want in _norm(r["p"]):
            return r
    return None


def _owner_said(said: str) -> dict | None:
    t0 = time.monotonic()
    while True:
        with connection() as conn:
            m = owner_message(conn, said)
        if m or time.monotonic() - t0 > WAIT_S:
            return m
        time.sleep(3)


def _row(text: str, kind: str, msg: dict, said: str, target: str | None, extra_events: list[str] = (),
         ref: str = "") -> dict:
    return {"kind": kind, "content": text, "status": "derived", "derived_by": PROCESSOR, "processor_version": "1",
            "model": None, "prompt_hash": None, "source_event_ids": [msg["id"], *extra_events],
            "source_refs": {"ref": ref or f"correction:{msg['id']}", "said": said[:500]},
            "attributes": {"corrects": True, "quote": said[:500], "pipeline": "owner-correction", "act": "correction",
                           "epistemic": "stated_owner", **({"target": target} if target else {})},
            "valid_from": msg["occurred_at"], "confidence": 1.0, "privacy_class": msg["privacy_class"] or "cloud_allowed",
            "generation": "g1", "epistemic": "stated_owner", "stage": None, "scope": None, "valid_to": None}


def _st(text: str, kind: str, at) -> dict:
    return {"kind": kind, "act": "correction", "stage": None, "by_owner": True, "text": text,
            "epistemic_v": "stated_owner", "at": at}


def _dependents(conn, item_ids: list[str], exclude: str | None = None) -> list[str]:
    if not item_ids:
        return []
    return [r["view_key"] for r in conn.execute("""
        select distinct e.view_key from views.evidence e join views.view v using (view_key)
        where e.ref_kind = 'derived' and e.ref_id = any(%s) and v.status = 'active' and v.generation = 'g1'
          and v.attributes ? 'use'""", (list(item_ids),)) if r["view_key"] != exclude]


def _find_point(points: list[dict], which: str) -> tuple[int, int | None] | None:
    """(point index, connection index or None) for « P3 » / « 3 » or words of the point (or of one of its connections)."""
    m = re.fullmatch(r"(?i)p?(\d+)", which.strip())
    if m:
        i = int(m.group(1)) - 1
        return (i, None) if 0 <= i < len(points) else None
    want = set(re.findall(r"\w{4,}", which.lower()))
    best, score = None, 0
    for i, p in enumerate(points):
        cands = [(None, f"{p.get('aspect') or ''} {p.get('text') or ''} {p.get('detail') or ''}")]
        cands += [(j, f"{c.get('label') or ''} {c.get('why') or ''} {c.get('to') or ''}") for j, c in enumerate(p.get("connects") or [])]
        for j, t in cands:
            sc = len(want & set(re.findall(r"\w{4,}", t.lower())))
            if sc > score:
                best, score = (i, j), sc
    return best if best and score >= max(2, len(want) // 2) else None


def correct(said: str, correction: str, *, target: str | None = None, kind: str = "correction") -> dict:
    """Apply one correction of the owner. `said` = his words verbatim (the guard); `correction` = what is true now, in a
    sentence that stands alone; `target` = what it corrects (see the module doc), or None."""
    from . import entities, understanding
    correction = " ".join((correction or "").split())
    if len(correction) < 6:
        return {"status": "refused", "why": "la correction doit dire en une phrase ce qui est vrai"}
    if kind not in knowledge.RELATE_KINDS:
        kind = "correction"
    msg = _owner_said(said)
    if not msg:
        return {"status": "refused", "why": "ces mots ne se trouvent dans aucun message récent de Monsieur : cite-les "
                                            "exactement comme il les a dits (une correction ne se fait qu'en son nom)"}
    key = f"correction:{msg['id']}:{hashlib.sha1(f'{target}|{correction}'.encode()).hexdigest()[:10]}"
    out: dict = {"status": "applied", "source_event": msg["id"], "target": target}
    with connection() as conn:
        gate = knowledge.Gate(conn, generation="g1", tag=None, segment=None, where=f"{msg['source']}/{msg['thread_id']}")
        at = msg["occurred_at"]
        if target and target.startswith("item:"):
            from .extract2 import _target
            t = _target(conn, target[5:], ["g1", "g0"])
            if not t:
                return {"status": "refused", "why": "cette connaissance n'existe pas ou n'est plus en vigueur"}
            kind = t["kind"] if kind == "correction" and t["kind"] in knowledge.RELATE_KINDS else kind   # a preference stays one
            r = knowledge.apply(gate, _st(correction, kind, at), "corrects", t, row=_row(correction, kind, msg, said, target, ref=key),
                                key=key, decided_by=DECIDED_BY, confidence=1.0, note="owner_correction")
            out.update(op=r.get("op"), item=r.get("item"), replaced=t["item_id"])
            out["dependents"] = _dependents(conn, [t["item_id"]])
        elif target and target.startswith("event:"):
            ev = target[6:]
            new = gate.create(_row(correction, kind, msg, said, target, [ev], ref=key), key=f"{key}:create", verdict="corrects",
                              decided_by=DECIDED_BY, confidence=1.0, reason="owner_correction")
            hit = [r["id"] for r in conn.execute("""select item_id::text id from core.derived_items
                     where %s::uuid = any(source_event_ids) and status in ('derived', 'verified') and item_id <> %s::uuid""",
                                                 (ev, new or "00000000-0000-0000-0000-000000000000"))]
            for tid in hit:
                cur = gate._row(tid)
                gate.change(tid, {"attributes": {**(cur["attributes"] or {}), "contested": True, "contested_by": new}},
                            op="contest", key=f"{key}:contest:{tid}", links=[(new, tid, "contradicts")] if new else None,
                            verdict="contradicts", decided_by=DECIDED_BY, confidence=1.0, reason="owner_correction")
            out.update(op="contested", item=new, contested=hit, dependents=_dependents(conn, hit))
        elif target and "#" in target:
            vkey, _, which = target.partition("#")
            u = understanding.current(conn, vkey)
            if not u:
                return {"status": "refused", "why": f"aucune compréhension en vigueur pour {vkey}"}
            found = _find_point(u["points"], which)
            if not found:
                return {"status": "refused", "why": "point introuvable : donne son numéro (P3) ou ses mots",
                        "points": [f"P{i + 1} {p['text'][:90]}" for i, p in enumerate(u["points"][:40])]}
            new = gate.create(_row(correction, kind, msg, said, target, ref=key), key=f"{key}:create", verdict="corrects",
                              decided_by=DECIDED_BY, confidence=1.0, reason="owner_correction")
            old_items = list(u["points"][found[0]].get("items") or [])
            out.update(item=new, dependents=_dependents(conn, old_items, exclude=vkey))
        else:
            new = gate.create(_row(correction, kind, msg, said, None, ref=key), key=f"{key}:create", verdict="new",
                              decided_by=DECIDED_BY, confidence=1.0, reason="owner_correction")
            out.update(op="recorded", item=new, dependents=[],
                       note="sans cible : la réconciliation des connaissances la reliera à ce qu'elle corrige")
        if out.get("dependents"):
            understanding.mark(conn, out["dependents"], reason="owner correction")
    if target and "#" in target and out.get("item"):
        vkey, _, which = target.partition("#")
        i, j = found
        stamp = {"at": at.astimezone(timezone.utc).isoformat(timespec="seconds"), "by": "Monsieur", "said": said[:300],
                 "event": msg["id"], "item": out["item"]}

        def change(refs):
            pts = refs.get("points") or []
            p = pts[i]
            if j is None:
                p["corrected"] = [*(p.get("corrected") or []), {**stamp, "before": p.get("text")}]
                p.update(text=correction, kind="fait", items=[out["item"]], events=[msg["id"]], latest=stamp["at"][:10])
                p.pop("detail", None)
                what = "point"
            else:
                c = p["connects"][j]
                p["connects"][j] = {**c, "why": correction, "basis": "solide", "items": [out["item"]], "events": [msg["id"]],
                                    "corrected": [*(c.get("corrected") or []), {**stamp, "before": c.get("why")}]}
                what = "connexion"
            return refs, [f"{what} corrigé(e) par Monsieur le {at:%d/%m/%Y} : {correction}"]
        r = understanding.amend(vkey, change, reason="owner correction", decided_by=DECIDED_BY)
        out.update(op="amended", view=vkey, version=r.get("version"))
        if vkey.startswith("entity:owner"):      # the portrait and its aspect read the same points: the other one too
            other = "entity:owner" if "/" in vkey else None
            if other:
                with connection() as conn:
                    understanding.mark(conn, [other], reason="owner correction")
                out["dependents"] = [*out.get("dependents", []), other]
    out["correction"] = privacy.mask_secrets(correction)
    return out


# ───────────────────────── learning while working (Monsieur, 06/12/2026) ─────────────────────────
# « Walter enregistre ce qu'il découvre dans un original en référençant la preuve, sans attendre qu'on le lui demande. »
# The engine (and any authorised agent) reads an original — a message, an e-mail, a document section — and finds a
# durable fact Memory does not hold yet: learn() writes it as knowledge through the same gate as extraction (privacy
# scrub, properties, history in core.derived_changes, revert by tag), with the original events as its proof. Its
# reconciliation is the extraction's: the same deterministic rule first (same statement already known → a
# confirmation, no second copy), else a new statement whose later conflicts the reconciliation pass settles.
LEARN_KINDS = ("fact", "preference", "commitment", "decision", "goal", "constraint")


def learn(statement: str, proof: list[str], *, kind: str = "fact", caller: str = "walter", note: str = "",
          subjects: list[str] | None = None, acquisition: str | None = None, objects: list[str] | None = None) -> dict:
    """A durable fact found in an original → knowledge citing it. `proof` = event ids it was read in (at least one,
    existing, not retracted); `statement` = one sentence that stands alone (who, what, when). Agent-reported: never
    presented as the owner's word.
    07/12/2026 (media assimilation, Monsieur: « Walter doit savoir … comment il le connaît »): `subjects` = the entities
    the statement is about when the caller knows them better than « the senders of the proof » (a photo Monsieur
    received may show something of HIS); `acquisition` = how it was acquired (« analyse multimodale »…), `objects` =
    the Raw Vault objects read (the photo itself), both kept on the item beside its proof events."""
    statement = " ".join((statement or "").split())
    if len(statement) < 12:
        return {"status": "refused", "why": "une phrase autonome est nécessaire (qui, quoi, quand)"}
    kind = kind if kind in LEARN_KINDS else "fact"
    ids = [str(x).removeprefix("event:") for x in proof or [] if str(x).strip()]
    if not ids:
        return {"status": "refused", "why": "la preuve est obligatoire : les event_id de l'original lu"}
    with connection() as conn:
        rows = conn.execute("""select e.event_id::text id, e.occurred_at, e.privacy_class, e.source, e.thread_id,
                                      e.event_type, l.entity_id::text actor
                               from core.events e
                               left join core.identity_links l on l.identity_id = e.actor_identity_id and l.status = 'confirmed'
                               where e.event_id = any(%s::uuid[])
                                 and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                                                 and r.payload->>'target_event_id' = e.event_id::text)""",
                            (ids,)).fetchall()
        found = {r["id"] for r in rows}
        if missing := [i for i in ids if i not in found]:
            return {"status": "refused", "why": "preuve introuvable ou retirée", "missing": missing}
        at = max(r["occurred_at"] for r in rows)
        cls = privacy.strictest(*(r["privacy_class"] or "cloud_allowed" for r in rows))
        subjects = sorted(set(subjects)) if subjects is not None else \
            sorted({r["actor"] for r in rows if r["actor"] and r["event_type"] != "message.sent"})
        key = f"learn:{hashlib.sha1(('|'.join(sorted(ids)) + '|' + statement).encode()).hexdigest()[:16]}"
        # 07/12/2026 (Monsieur: « Une analyse multimodale ne doit pas être simplement considérée comme rapportée par un agent :
        # il s'agit d'une observation réalisée à partir d'un média original ») — the agent is the one who looked, not the source
        epi = "observed" if (acquisition or "").startswith("analyse multimodale") else "agent_reported"
        st = {"kind": kind, "act": kind, "stage": None, "by_owner": False, "text": statement,
              "epistemic_v": epi, "at": at}
        row = {"kind": kind, "content": statement, "status": "derived", "derived_by": knowledge.PROCESSOR,
               "processor_version": "learn-1", "model": None, "prompt_hash": None, "source_event_ids": sorted(found),
               "source_refs": {"ref": key, "learned_by": caller, **({"objects": sorted(map(str, objects))} if objects else {})},
               "attributes": {"act": kind, "pipeline": "agent-learn", "learned_by": caller, "epistemic": epi,
                              **({"note": note[:300]} if note else {}),
                              **({"acquisition": acquisition} if acquisition else {}),
                              **({"objects": sorted(map(str, objects))} if objects else {})},
               "valid_from": at, "confidence": 0.8, "privacy_class": cls, "generation": "g1",
               "epistemic": epi, "stage": None, "scope": "durable", "valid_to": None,
               "subject_entity_ids": subjects}
        first = rows[0]
        gate = knowledge.Gate(conn, generation="g1", tag=None, segment=None, where=f"{first['source']}/{first['thread_id']}")
        cands = knowledge.candidates(conn, {**st, "subject": None}, [], ["g1", "g0"], 6)
        det = knowledge.deterministic(st, cands) or ("new", None, "needs_reconciliation")
        target = next((c for c in cands if c["item_id"] == det[1]), None)
        r = knowledge.apply(gate, st, det[0], target, row=row, key=key, decided_by=f"agent:{caller}", confidence=0.8,
                            note=det[2])
    return {"status": "recorded", "op": r.get("op"), "item": r.get("item"), "rule": det[2], "privacy_class": cls,
            "proof": sorted(found)}
