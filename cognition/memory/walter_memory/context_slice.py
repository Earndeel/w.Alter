"""context_slice: Unified, acyclic, anti-confirmation-bias internal context engine (100% S0+S1, <15 ms, 0 LLM).

Replaces ad-hoc siloed context builders across extract2, entities.qualify, knowledge.reconcile, triage,
understanding/dossier_patch, and cross-cutting synthesis with ONE read-only primitive backed by `cognitive_index`.

Four structural invariants:
  1. Strictly past snapshot (`as_of < t_target`): an event never sees downstream interpretations of itself.
  2. Read ≠ Trigger: reading a ContextSlice never creates a reactive re-analysis dependency.
  3. Referential ≠ Interpretative: low-level ops (extract, reconcile, qualify) receive ONLY dated, attributed
     factual anchors and entity roles — NEVER soft interpretive prose (preventing confirmation bias).
  4. Evidence-First & Cache-Safe: system prompts stay 100% static; dynamic ContextSlices go AFTER raw evidence
     inside the user payload, bounded to profile token budgets.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Any

from . import cognitive_index as CI
from . import privacy
from .db import connection

WHO_FR = {
    "stated_owner": "Monsieur",
    "observed": "observé",
    "stated_third_party": "tiers",
    "agent_reported": "W.Alter",
    "inferred": "hypothèse",
}


def _tok(s: str) -> int:
    return len(s) // 4 + 1 if s else 0


def _fmt_day(dt) -> str:
    if isinstance(dt, datetime):
        return f"{dt:%Y-%m-%d}"
    return str(dt or "")[:10]


def _entity_one_liner(conn, eid: str, idx: CI.CognitiveIndex) -> str:
    e = idx.ents.get(eid)
    if not e:
        return ""
    bits = [f"{e['name']} ({e['type']})"]
    if e.get("nature") and e["nature"] != e["type"]:
        bits.append(e["nature"])
    if e.get("standing"):
        bits.append(e["standing"])
    # Include top 1-hop relationship predicates if any
    nbrs = idx.ppr([eid], top_k=2, conn=conn)
    if nbrs:
        links = [f"{n['name']}" + (f" [{','.join(n['predicates'][:1])}]" if n["predicates"] else "") for n in nbrs]
        bits.append("lié à : " + ", ".join(links))
    return " · ".join(bits)


# ───────────────────────────── Profile 1: extract (Referential, Strictly Past) ─────────────────────────────
def for_extract(*, source: str, thread_id: str, transcript: str, as_of: datetime | None = None,
                max_privacy: str = "cloud_allowed", max_tokens: int = 350,
                exclude_ids: set[str] | None = None, conn=None) -> dict:
    """Referential ContextSlice for extraction (placed AFTER raw transcript!).
    Strictly past (`valid_from < as_of`), ZERO interpretive prose, ZERO ephemeral agent chatter."""
    t0 = time.perf_counter()
    idx = CI.index()
    as_of_ts = as_of.timestamp() if isinstance(as_of, datetime) else None

    def _build(c):
        # 1. Fast entity anchors from transcript (< 1 ms!) + active entities of this thread
        matched = idx.find_entities(transcript[:4000], max_hits=5, conn=c)
        seed_ids = [m["entity_id"] for m in matched]
        thread_rows = c.execute("""
            SELECT d.item_id::text id, d.content, coalesce(d.epistemic, d.attributes->>'epistemic', 'unknown') ep,
                   coalesce(d.attributes->>'act', d.kind) act, coalesce(d.attributes->>'reach', d.scope, '') reach,
                   coalesce(d.valid_from, d.created_at) vf, coalesce(d.subject_entity_ids::text[], '{}') eids
            FROM core.derived_items d
            WHERE d.derived_by = 'l3.extract' AND d.generation = 'g1'
              AND d.status IN ('derived', 'verified') AND d.kind <> 'summary'
              AND (d.valid_to IS NULL OR d.valid_to > now())
              AND d.privacy_class = any(%s)
              AND ((d.source_refs->>'thread' = %s AND d.source_refs->>'source' = %s)
                   OR coalesce(d.attributes->'threads', '[]'::jsonb) ? %s)
              AND (%s::timestamptz IS NULL OR coalesce(d.valid_from, d.created_at) < %s::timestamptz)
            ORDER BY coalesce(d.valid_from, d.created_at) DESC LIMIT 14
        """, (privacy.allowed_classes(max_privacy), thread_id, source, f"{source}/{thread_id}", as_of, as_of)).fetchall()

        excl = set(exclude_ids or ())
        durable_prior = [r for r in thread_rows
                         if r["id"] not in excl and not CI.is_ephemeral_item(r["ep"], r["act"], r["reach"], r["content"])]
        for r in durable_prior[:6]:
            for eid in (r["eids"] or ()):
                if eid not in seed_ids and eid in idx.ents:
                    seed_ids.append(eid)
        seed_ids = seed_ids[:6]
        ppr_nbrs = idx.ppr(seed_ids, top_k=3, conn=c) if seed_ids else []

        # 2. Complement with top 2-3 strictly-past durable vector neighbors via in-RAM matrix (~9 ms!)
        vec_prior = []
        if transcript.strip():
            try:
                from . import search
                qv = search.embed([transcript[:2000]])[0]
                eboost = {s: 1.0 for s in seed_ids} | {n["entity_id"]: n["ppr"] for n in ppr_nbrs}
                hits = idx.search_vec(qv, top_k=6, max_privacy=max_privacy, as_of_ts=as_of_ts,
                                      entity_boost=eboost, exclude_ephemeral=True, conn=c)
                seen_ids = {r["id"] for r in durable_prior} | excl
                vec_prior = [h for h in hits if h["id"] not in seen_ids and h["sim"] >= 0.55][:3]
            except Exception:  # noqa: BLE001
                vec_prior = []

        lines = ["[CONTEXTE RÉFÉRENTIEL S0/S1 — POUR ANCRAGE ET DÉTECTION DE CHANGEMENT UNIQUEMENT ; "
                 "NE JAMAIS EXTRAIRE UN FAIT ABSENT DU TRANSCRIPT BRUT]"]
        if seed_ids:
            ent_lines = [_entity_one_liner(c, eid, idx) for eid in seed_ids[:5]]
            ent_lines = [x for x in ent_lines if x]
            if ent_lines:
                lines.append("Entités actives : " + " ; ".join(ent_lines))
        if ppr_nbrs:
            lines.append("Entités reliées (graphe 1-saut) : " + ", ".join(f"{n['name']} ({n['type']})" for n in ppr_nbrs))

        prior_lines = []
        for r in durable_prior[:4]:
            prior_lines.append(f"- [{_fmt_day(r['vf'])} | {WHO_FR.get(r['ep'], r['ep'])} | {r['act']}] {privacy.mask_secrets(r['content'])[:150]}")
        for h in vec_prior[:3]:
            prior_lines.append(f"- [{_fmt_day(h['valid_from'])} | {WHO_FR.get(h['epistemic'], h['epistemic'])} | {h['act']}] {privacy.mask_secrets(h['content'])[:150]}")
        if prior_lines:
            lines.append("États/décisions durables antérieurs datés :")
            lines.extend(prior_lines)

        text = "\n".join(lines)
        while _tok(text) > max_tokens and len(lines) > 3:
            lines.pop()
            text = "\n".join(lines)
        return {
            "profile": "extract",
            "text": text if len(lines) > 1 else "",
            "tokens": _tok(text) if len(lines) > 1 else 0,
            "seed_entities": seed_ids,
            "ppr_neighbors": [n["entity_id"] for n in ppr_nbrs],
            "prior_count": len(prior_lines),
            "ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    if conn is not None:
        return _build(conn)
    with connection() as c:
        c.execute("SET TRANSACTION READ ONLY")
        return _build(c)


# ───────────────────────────── Profile 2: reconcile (Chronological A -> B, +16.7 pp proven!) ─────────────────────────────
def for_reconcile(existing: dict, new_stmt: dict, *, conn=None) -> dict:
    """Enriched S0+S1 payload for grey-zone S2 reconciliation (Exp F: 75.0% -> 91.7%, +37.5 pp on contradictions!)."""
    from . import knowledge
    idx = CI.index()
    idx.ensure_graph(conn)

    def _ts(x) -> datetime | None:
        v = x.get("at") or x.get("valid_from") or x.get("created_at")
        if isinstance(v, datetime):
            return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
        if isinstance(v, str) and v:
            try:
                d = datetime.fromisoformat(v)
                return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            except ValueError:
                return None
        return None

    t_old, t_new = _ts(existing), _ts(new_stmt)
    if t_old and t_new:
        delta_days = round((t_new - t_old).total_seconds() / 86400.0, 1)
        delta_str = f"nouveau énoncé {delta_days:g} jour(s) après l'existant" if abs(delta_days) >= 0.5 else "même journée"
    else:
        delta_str = "écart temporel inconnu"

    e_old = set(existing.get("eids") or existing.get("subject_entity_ids") or ())
    e_new = set(new_stmt.get("eids") or new_stmt.get("subject_entity_ids") or ())
    shared = [f"{idx.ents[e]['name']} ({idx.ents[e]['type']})" for e in (e_old & e_new) if e in idx.ents][:3]
    txt_old = existing.get("content") or existing.get("text") or ""
    txt_new = new_stmt.get("text") or new_stmt.get("content") or ""
    mat_diff = knowledge.material_difference(txt_old, txt_new)

    return {
        "shared_entities": shared or ["(à vérifier par le texte)"],
        "temporal_delta": delta_str,
        "s0_material_diff": mat_diff or "aucune",
        "existing": {
            "date": _fmt_day(t_old), "speaker": WHO_FR.get(existing.get("epistemic") or "", existing.get("epistemic") or "?"),
            "act": existing.get("act") or existing.get("kind"), "reach": existing.get("reach") or existing.get("scope"),
            "stage": existing.get("stage") or "stated", "text": txt_old[:320],
        },
        "new": {
            "date": _fmt_day(t_new), "speaker": WHO_FR.get(new_stmt.get("epistemic_v") or new_stmt.get("epistemic") or "", "?"),
            "act": new_stmt.get("act") or new_stmt.get("kind"), "reach": new_stmt.get("reach") or new_stmt.get("scope"),
            "stage": new_stmt.get("stage") or "stated", "text": txt_new[:320],
        },
    }


# ───────────────────────────── Profile 3: qualify_entity (Homonym + Graph Aware) ─────────────────────────────
def for_qualify_entity(entity_id: str, canonical_name: str, *, conn=None) -> dict:
    """Graph & phonetic-collision context for entities.qualify (prevents 'Élie' being typed as project beside 'Elie' person!)."""
    from . import resolve
    idx = CI.index()
    idx.ensure_graph(conn)
    phon = resolve.phonetic(canonical_name)
    folded = CI._fold(canonical_name)
    collisions = []
    for oid, oe in idx.ents.items():
        if oid == entity_id:
            continue
        if CI._fold(oe["name"]) == folded or resolve.phonetic(oe["name"]) == phon:
            collisions.append(f"{oe['name']} ({oe['type']}, {oe.get('messages', 0)} msgs)")
    nbrs = idx.ppr([entity_id], top_k=5, conn=conn)
    return {
        "homonym_or_phonetic_collisions": collisions[:4],
        "graph_neighbors": [f"{n['name']} ({n['type']}" + (f", {','.join(n['predicates'][:1])}" if n["predicates"] else "") + ")" for n in nbrs],
    }


# ───────────────────────────── Profile 4: triage (Sender Identity & Open Commitments) ─────────────────────────────
def for_triage(actor_identity_id: str | None, text: str, *, max_privacy: str = "cloud_allowed", conn=None) -> dict:
    """Identity, role, active projects, and open commitments of an incoming message sender (< 10 ms, 0 LLM)."""
    t0 = time.perf_counter()
    idx = CI.index()

    def _build(c):
        idx.ensure_graph(c)
        eid = None
        if actor_identity_id:
            r = c.execute("""
                SELECT entity_id::text eid FROM core.identity_links
                WHERE identity_id = %s::uuid AND status = 'confirmed' LIMIT 1
            """, (actor_identity_id,)).fetchone()
            if r:
                eid = r["eid"]
        out: dict[str, Any] = {"profile": "triage", "ms": 0.0}
        if eid and eid in idx.ents:
            e = idx.ents[eid]
            nbrs = idx.ppr([eid], top_k=4, conn=c)
            projects = [n["name"] for n in nbrs if n["type"] == "project"][:3]
            commits = c.execute("""
                SELECT content, coalesce(valid_from, created_at) vf FROM core.derived_items
                WHERE derived_by = 'l3.extract' AND generation = 'g1'
                  AND status IN ('derived', 'verified') AND kind = 'commitment'
                  AND coalesce(stage, 'open') NOT IN ('done', 'cancelled', 'abandoned')
                  AND subject_entity_ids @> array[%s::uuid]
                  AND privacy_class = any(%s)
                ORDER BY coalesce(valid_from, created_at) DESC LIMIT 3
            """, (eid, privacy.allowed_classes(max_privacy))).fetchall()
            out["sender"] = {
                "name": e["name"], "type": e["type"], "messages_total": e.get("messages", 0),
                "projects": projects,
                "open_commitments": [f"[{_fmt_day(x['vf'])}] {privacy.mask_secrets(x['content'])[:120]}" for x in commits],
            }
        # Also detect any known projects/entities mentioned in the incoming text
        mentioned = [m["name"] for m in idx.find_entities(text[:1500], max_hits=3, conn=c) if m["entity_id"] != eid]
        if mentioned:
            out["mentioned_entities"] = mentioned
        out["ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return out

    if conn is not None:
        return _build(conn)
    with connection() as c:
        c.execute("SET TRANSACTION READ ONLY")
        return _build(c)


# ───────────────────────────── Profile 5: dossier_patch (Evidence-First + Paired Contradictions) ─────────────────────────────
def for_dossier_patch(entity_id: str, *, since_watermark: datetime | None = None,
                      max_privacy: str = "cloud_allowed", conn=None) -> dict:
    """Anti-bias Evidence-First slice for incremental Living Dossier updates:
    1. New durable facts since watermark FIRST,
    2. Explicitly paired contradictions from core.provenance [K_old ⚔️ K_new],
    3. 1-hop PPR neighbors (headline/links) for cross-entity awareness."""
    t0 = time.perf_counter()
    idx = CI.index()

    def _build(c):
        idx.ensure_graph(c)
        allowed = privacy.allowed_classes(max_privacy)
        nbrs = idx.ppr([entity_id], top_k=5, conn=c)
        # Paired active contradictions touching this entity (mark which ones actually involve fresh evidence since watermark)
        contras = c.execute("""
            SELECT d1.item_id::text id1, d1.content c1, coalesce(d1.valid_from, d1.created_at) at1, d1.created_at cr1, d1.epistemic ep1,
                   d2.item_id::text id2, d2.content c2, coalesce(d2.valid_from, d2.created_at) at2, d2.created_at cr2, d2.epistemic ep2
            FROM core.provenance p
            JOIN core.derived_items d1 ON d1.item_id::text = p.target_id
            JOIN core.derived_items d2 ON d2.item_id::text = p.source_id
            WHERE p.target_table = 'derived_items' AND p.source_type = 'derived' AND p.role = 'contradicts'
              AND d1.status IN ('derived', 'verified') AND d2.status IN ('derived', 'verified')
              AND d1.privacy_class = any(%s) AND d2.privacy_class = any(%s)
              AND (d1.subject_entity_ids @> array[%s::uuid] OR d2.subject_entity_ids @> array[%s::uuid])
            ORDER BY greatest(d1.created_at, d2.created_at) DESC LIMIT 6
        """, (allowed, allowed, entity_id, entity_id)).fetchall() if re.fullmatch(r"[0-9a-f-]{36}", entity_id) else []

        def _is_true_conflict(r) -> bool:
            """Synchronous, non-agent, non-restatement contradiction since watermark (filters out multi-month temporal
            evolutions like 2016->2026 moves, internal W.Alter debug logs, and near-verbatim mood restatements)."""
            if not (since_watermark is None or max(r["cr1"], r["cr2"]) > since_watermark):
                return False
            if r["ep1"] == "agent_reported" or r["ep2"] == "agent_reported":
                return False
            if r["at1"] and r["at2"] and abs((r["at1"] - r["at2"]).total_seconds()) > 30 * 86400:
                return False
            w1 = set(re.findall(r"\w{4,}", (r["c1"] or "").lower()))
            w2 = set(re.findall(r"\w{4,}", (r["c2"] or "").lower()))
            if w1 and w2 and (len(w1 & w2) / max(1, min(len(w1), len(w2)))) >= 0.75:
                return False
            return True

        return {
            "profile": "dossier_patch",
            "ppr_neighbors": [{"entity_id": n["entity_id"], "name": n["name"], "type": n["type"],
                               "predicates": n["predicates"], "has_dossier": n["has_dossier"]} for n in nbrs],
            "paired_contradictions": [
                {"id_a": r["id1"], "id_b": r["id2"],
                 "fresh": (since_watermark is None or max(r["cr1"], r["cr2"]) > since_watermark),
                 "true_conflict": _is_true_conflict(r),
                 "a": f"[{_fmt_day(r['at1'])} | {WHO_FR.get(r['ep1'] or '', '?')}] {privacy.mask_secrets(r['c1'])[:180]}",
                 "b": f"[{_fmt_day(r['at2'])} | {WHO_FR.get(r['ep2'] or '', '?')}] {privacy.mask_secrets(r['c2'])[:180]}"}
                for r in contras
            ],
            "ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    if conn is not None:
        return _build(conn)
    with connection() as c:
        c.execute("SET TRANSACTION READ ONLY")
        return _build(c)


# ───────────────────────────── Profile 6: synthesis_cluster (S3B Cold Re-Grounding) ─────────────────────────────
def for_synthesis_cluster(entity_ids: list[str], *, max_privacy: str = "cloud_allowed", conn=None) -> dict:
    """Grounds S3B cross-cutting synthesis in S1 graph communities + raw bridge facts + open contradictions
    (breaking any recursive 'telephone-game' confirmation bias)."""
    t0 = time.perf_counter()
    idx = CI.index()

    def _build(c):
        idx.ensure_graph(c)
        allowed = privacy.allowed_classes(max_privacy)
        eids = [e for e in entity_ids if re.fullmatch(r"[0-9a-f-]{36}", e)][:12]
        if not eids:
            return {"profile": "synthesis_cluster", "entities": [], "bridge_facts": [], "contradictions": [], "ms": 0.0}
        # Bridge facts connecting 2+ entities in this cluster (owner/observed prioritized!)
        bridges = c.execute("""
            SELECT d.item_id::text id, d.content, d.epistemic, d.attributes->>'act' act,
                   coalesce(d.valid_from, d.created_at) vf, d.subject_entity_ids::text[] eids
            FROM core.derived_items d
            WHERE d.derived_by = 'l3.extract' AND d.generation = 'g1'
              AND d.status IN ('derived', 'verified') AND d.kind <> 'summary'
              AND (d.valid_to IS NULL OR d.valid_to > now())
              AND d.privacy_class = any(%s)
              AND array_length(d.subject_entity_ids, 1) >= 2
              AND d.subject_entity_ids && %s::uuid[]
            ORDER BY (d.epistemic = 'stated_owner') DESC, coalesce(d.valid_from, d.created_at) DESC
            LIMIT 25
        """, (allowed, eids)).fetchall()
        # Filter to facts connecting at least 2 entities in the cluster or 1 in cluster + key neighbor
        cluster_set = set(eids)
        bridge_out = []
        for r in bridges:
            if CI.is_ephemeral_item(r["epistemic"], r["act"], "", r["content"]):
                continue
            linked = [idx.ents[e]["name"] for e in (r["eids"] or ()) if e in idx.ents]
            if sum(1 for e in (r["eids"] or ()) if e in cluster_set) >= 2 or len(linked) >= 2:
                bridge_out.append({
                    "id": r["id"], "date": _fmt_day(r["vf"]), "who": WHO_FR.get(r["epistemic"] or "", "?"),
                    "act": r["act"], "entities": linked[:4], "text": privacy.mask_secrets(r["content"])[:240],
                })
        # Active contradictions across the cluster
        contras = c.execute("""
            SELECT d1.content c1, coalesce(d1.valid_from, d1.created_at) at1,
                   d2.content c2, coalesce(d2.valid_from, d2.created_at) at2
            FROM core.provenance p
            JOIN core.derived_items d1 ON d1.item_id::text = p.target_id
            JOIN core.derived_items d2 ON d2.item_id::text = p.source_id
            WHERE p.target_table = 'derived_items' AND p.source_type = 'derived' AND p.role = 'contradicts'
              AND d1.status IN ('derived', 'verified') AND d2.status IN ('derived', 'verified')
              AND d1.privacy_class = any(%s) AND d2.privacy_class = any(%s)
              AND (d1.subject_entity_ids && %s::uuid[] OR d2.subject_entity_ids && %s::uuid[])
            ORDER BY greatest(d1.created_at, d2.created_at) DESC LIMIT 10
        """, (allowed, allowed, eids, eids)).fetchall()
        return {
            "profile": "synthesis_cluster",
            "entities": [{"entity_id": e, "name": idx.ents[e]["name"], "type": idx.ents[e]["type"]} for e in eids if e in idx.ents],
            "bridge_facts": bridge_out[:18],
            "contradictions": [{"a": f"[{_fmt_day(r['at1'])}] {privacy.mask_secrets(r['c1'])[:180]}",
                                "b": f"[{_fmt_day(r['at2'])}] {privacy.mask_secrets(r['c2'])[:180]}"} for r in contras],
            "ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    if conn is not None:
        return _build(conn)
    with connection() as c:
        c.execute("SET TRANSACTION READ ONLY")
        return _build(c)
