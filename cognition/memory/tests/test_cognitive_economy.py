"""Tests for W.Alter's cumulative cognitive economy (17/12/2026):
- Complexity-driven tier routing (S0_S1 -> L1 -> L2 -> L3 exceptional), NEVER driven by prior L3 origin, volume, or age
- Tier 0 deterministic S0/S1 proof assimilation (0 LLM tokens)
- Surgical delta patching preserving untouched Builder points verbatim + one-hop escalation safety valve
- Cumulative capital guard preventing volume-triggered scratch rewrites on established dossiers
- Query/comm-intent point prioritization under tight token budgets
- Calendar-window statistical reliability in social.BASELINE_SQL."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from walter_memory import social, understanding
from walter_memory.db import connection

from test_understanding import Model, item, point, thing
from test_understanding_course import changed


def _make_established_investigated(n_pts: int = 7):
    e = thing("person", "Capital Test")
    ids = [item([e], f"Aspect stable {i} de Capital Test") for i in range(n_pts)]
    key = f"entity:{e}"
    pts = [
        {"from": None, "aspect": f"dimension_{i}", "text": f"Point établi {i} sur Capital Test.",
         "detail": f"Nuance validée {i}.", "kind": "fait", "duration": "durable", "refs": [f"K{i + 1}"]}
        for i in range(n_pts)
    ]
    understanding.understand(key, chat=Model(lambda t: {"points": pts, "open_questions": []}), force=True)
    with connection() as c:
        c.execute("update views.version set source_refs = source_refs || %s::jsonb where view_key = %s",
                  (json.dumps({"investigated": {"at": "2026-12-06", "model": "claude-opus-5-5"}}), key))
    return e, key, ids


def test_complexity_driven_tier_never_escalates_on_investigated_origin_alone():
    """An L3/Builder-investigated dossier receiving a localized clean update must route to L1 (surgical delta),
    NOT L3; L3 is reserved exclusively for genuine structural ruptures/contradictions."""
    e, key, _ = _make_established_investigated(7)
    item([e], "Capital Test rentre à Paris la semaine prochaine")
    with connection() as c:
        prev = understanding.current(c, key)
        ev, gone = understanding._gather(c, understanding.USES["entity"], e, prev)
        need_clean = understanding.assess_cognitive_need(c, key, prev, ev, gone=0, dp_slice=None)
        need_routine_sup = understanding.assess_cognitive_need(c, key, prev, ev, gone=1, dp_slice=None)
        need_paired = understanding.assess_cognitive_need(
            c, key, prev, ev, gone=0,
            dp_slice={"paired_contradictions": [
                {"a": "x", "b": "y", "fresh": True, "true_conflict": True},
                {"a": "p", "b": "q", "fresh": True, "true_conflict": True},
            ]},
        )
        need_temporal_evol = understanding.assess_cognitive_need(
            c, key, prev, ev, gone=0,
            dp_slice={"paired_contradictions": [
                {"a": "2016: 28m2", "b": "2026: 35m2", "fresh": True, "true_conflict": False},
                {"a": "2025: Taiwan", "b": "2026: Pattaya", "fresh": True, "true_conflict": False},
            ]},
        )
        need_stale_paired = understanding.assess_cognitive_need(
            c, key, prev, ev, gone=0,
            dp_slice={"paired_contradictions": [{"a": "x", "b": "y", "fresh": False, "true_conflict": False}]},
        )
    assert prev["investigated"]["model"] == "claude-opus-5-5"
    assert need_clean["tier"] == "L1"
    assert need_routine_sup["tier"] == "L1"         # routine single supersede does NOT escalate!
    assert need_temporal_evol["tier"] == "L1"       # multi-month temporal evolutions are NOT L3 contradictions!
    assert need_stale_paired["tier"] == "L1"        # ancient historical contradictions do NOT trigger L3!
    assert understanding.route_for_tier("L1")["poste"] == "memory_extraction"
    assert need_paired["tier"] == "L3"
    assert understanding.route_for_tier("L3")["poste"] == "memory_synthesis"


def test_tier0_s0_s1_deterministic_assimilation_zero_llm_tokens(monkeypatch):
    """Pure corroborating fresh items aligning strongly with existing points are assimilated deterministically
    with 0 LLM tokens, preserving Builder prose & investigated metadata byte-for-byte."""
    e, key, _ = _make_established_investigated(6)
    # Add corroborating non-decision facts (stated_third_party)
    f1 = item([e], "Point établi 0 sur Capital Test confirmé encore aujourd'hui.", epistemic="stated_third_party")
    f2 = item([e], "Point établi 1 sur Capital Test confirmé à nouveau.", epistemic="stated_third_party")

    # Force high S1 alignment deterministically so test does not depend on local embedder model latency
    def fake_align(prev_pts, fresh_derived):
        return {
            "matches": {r["id"]: (idx % len(prev_pts), 0.85) for idx, r in enumerate(fresh_derived)},
            "touched": [0, 1],
            "strong_touched": [0, 1],
            "corroborated": {r["id"]: idx % len(prev_pts) for idx, r in enumerate(fresh_derived)},
            "ambiguous_corr": {},
            "novel": [],
        }

    monkeypatch.setattr(understanding, "_align_fresh_to_points", fake_align)
    # Disable course trigger so understand() executes directly to S0_S1 assimilation
    from walter_memory import investigate
    monkeypatch.setattr(investigate, "course_active", lambda: False)
    # Force significance due=True without force=True (since force=True intentionally bypasses S0_S1)
    orig_sig = understanding.significance
    monkeypatch.setattr(understanding, "significance", lambda *a, **k: {**orig_sig(*a, **k), "due": True})
    monkeypatch.setattr(understanding, "_worth", lambda *a, **k: "deepen")

    def forbidden(*a, **k):
        raise AssertionError("LLM must NOT be called when S0/S1 deterministic assimilation applies!")

    r = understanding.understand(key, chat=forbidden)
    assert r["status"] == "stored"
    assert r["tier"] == "S0_S1"
    assert r["llm_tokens"] == 0
    assert r["assimilated"] >= 2
    with connection() as c:
        u = understanding.current(c, key)
    assert u["investigated"]["model"] == "claude-opus-5-5"
    assert f1 in u["points"][0]["items"] or f1 in u["points"][1]["items"]
    assert f2 in u["points"][0]["items"] or f2 in u["points"][1]["items"]
    assert u["points"][0]["text"] == "Point établi 0 sur Capital Test."


def test_l1_delta_patch_preserves_untouched_builder_points_and_escalates_on_flag(monkeypatch):
    """Surgical delta patch preserves untouched Builder points verbatim AND honors one-hop escalation when L1
    explicitly flags `escalate: {needed: true}`."""
    e, key, _ = _make_established_investigated(7)
    item([e], "Capital Test vient d'annoncer un changement d'adresse vers Lyon.")
    calls = []

    def scripted(messages, **kw):
        calls.append({"purpose": kw.get("purpose"), "user": messages[1]["content"]})
        if len(calls) == 1:
            # L1 honestly flags deep ambiguity -> must escalate once to L2
            return {"content": json.dumps({"points": [], "escalate": {"needed": True, "why": "tension subtile"}}),
                    "model": "mock-l1"}
        # Escalated L2 returns ONLY 1 new point; all 7 untouched Builder points must stay verbatim!
        return {"content": json.dumps({
            "points": [{"from": None, "aspect": "mobilité", "text": "Capital Test déménage vers Lyon.",
                        "kind": "évolution", "duration": "tendance", "refs": ["K1"]}],
            "escalate": {"needed": False},
        }), "model": "mock-l2"}

    r = understanding.understand(key, force=True, chat=scripted)
    assert r["status"] == "stored"
    assert r["delta"] is True
    assert r["escalated_from"] == "L1"
    assert r["tier"] == "L2"
    assert len(calls) == 2
    assert "delta-L1" in calls[0]["purpose"]
    assert "delta-L2" in calls[1]["purpose"]
    assert "P1 [" in calls[0]["user"]
    with connection() as c:
        u = understanding.current(c, key)
    assert u["investigated"]["model"] == "claude-opus-5-5"
    texts = {p["text"] for p in u["points"]}
    assert "Capital Test déménage vers Lyon." in texts
    # All 7 original Builder points kept verbatim!
    for i in range(7):
        assert f"Point établi {i} sur Capital Test." in texts


def test_established_dossier_not_rewritten_on_volume_alone():
    """An established typed dossier (>=5 points) must NOT trigger a scratch rewrite solely because of high volume."""
    e = thing("person", "Volume Guard")
    for i in range(6):
        item([e], f"Fait stable {i} sur Volume Guard")
    key = f"entity:{e}"
    pts = [{"from": None, "aspect": f"dim_{i}", "text": f"Point {i}.", "kind": "fait", "refs": [f"K{i + 1}"]} for i in range(6)]
    understanding.understand(key, chat=Model(lambda t: {"points": pts}), force=True)
    for i in range(15):
        item([e], f"Nouvel échange courant {i} sur Volume Guard")
    with connection() as c:
        prev = understanding.current(c, key)
        ev, _ = understanding._gather(c, understanding.USES["entity"], e, prev)
    assert understanding._rewrite(prev, ev) is False


def test_comm_context_prioritizes_posture_and_boundaries_under_tight_budget():
    """Communication queries must bubble posture, boundaries, tensions, and recent evolutions to the top of `_analysis`
    so tight token budgets never truncate them."""
    now_iso = datetime.now(timezone.utc).date().isoformat()
    old_iso = (datetime.now(timezone.utc) - timedelta(days=120)).date().isoformat()
    pts = [
        {"aspect": "origine", "kind": "fait", "text": "Rencontrés à Bangkok en 2025.", "latest": old_iso, "items": ["a"]},
        {"aspect": "travail", "kind": "fait", "text": "Travaille dans le marketing.", "latest": old_iso, "items": ["b"]},
        {"aspect": "loisirs", "kind": "fait", "text": "Aime la course à pied.", "latest": old_iso, "items": ["c"]},
        {"aspect": "posture", "kind": "interprétation",
         "text": "Un registre chaleureux et strictement amical respectant son couple installé est le plus juste.",
         "latest": now_iso, "items": ["d"]},
        {"aspect": "dynamique", "kind": "évolution",
         "text": "La reprise chaleureuse du 12 décembre dément une rupture du lien.",
         "latest": now_iso, "items": ["e"]},
    ]
    ranked = understanding._rank_points_for_view(pts, "Comment lui répondre pour reprendre contact ?", comm_context=True)
    top_aspects = [p["aspect"] for p in ranked[:2]]
    assert "posture" in top_aspects
    assert "dynamique" in top_aspects


def test_social_baseline_calendar_window_sql_uses_first_seen():
    """BASELINE_SQL must normalize msgs_per_day over full calendar window bounded by first_ever (not burst active span)."""
    assert "first_seen" in social.BASELINE_SQL
    assert "least(extract(epoch from %(win)s::interval) / 86400.0" in social.BASELINE_SQL
    assert social.VERSION == "social-3"


def test_zero_drop_chronological_chunking_never_advances_watermark_past_unread_items(monkeypatch):
    """When > DELTA_CHUNK (32) fresh items arrive, understanding processes the oldest 32 chronologically, advances
    watermark ONLY to item #32's timestamp (never jumping past unread items 33..40), and re-queues the remaining chunk."""
    e, key, _ = _make_established_investigated(6)
    base_t = datetime.now(timezone.utc) + timedelta(seconds=5)
    fresh_ids = []
    with connection() as c:
        for i in range(40):
            ts = base_t + timedelta(seconds=i * 10)
            row = c.execute(
                """insert into core.derived_items (kind, content, status, derived_by, subject_entity_ids, generation,
                       epistemic, stage, privacy_class, created_at, valid_from)
                   values ('fact', %s, 'derived', 'l3.extract', %s::uuid[], 'g1', 'stated_third_party', 'stated',
                           'cloud_allowed', %s, %s) returning item_id::text id""",
                (f"Événement distinct chronologique #{i:02d} totalement inédit.", [e], ts, ts),
            ).fetchone()
            fresh_ids.append((row["id"], ts))

    # Avoid near-duplicate collapse or S1 pre-absorption so all 40 count as distinct unabsorbed fresh items
    monkeypatch.setattr(understanding, "_cluster_fresh_s1", lambda xs, **kw: (list(xs), 0))
    monkeypatch.setattr(understanding, "_align_fresh_to_points", lambda pts, fr: {
        "matches": {r["id"]: (0, 0.20) for r in fr}, "touched": [0], "strong_touched": [0],
        "corroborated": {}, "ambiguous_corr": {}, "novel": [r["id"] for r in fr],
    })

    # Wave 1: must read oldest 32, defer 8, stop watermark at item #31 (index 31) — strictly BEFORE item #39!
    m1 = Model(lambda t: {"points": [{"from": None, "aspect": "chronologie", "text": "Vague 1 traitée.", "kind": "fait", "refs": ["K1"]}]})
    r1 = understanding.understand(key, force=True, chat=m1)
    assert r1["status"] == "stored" and r1["deferred"] == 8
    with connection() as c:
        u1 = understanding.current(c, key)
        queued = c.execute("select reason from processing.queue where processor = %s and key = %s",
                           (understanding.PROCESSOR, key)).fetchone()
    assert u1["watermark"] < fresh_ids[-1][1]
    assert queued and "cumulative chunk" in (queued["reason"] or "")

    # Wave 2: picks up the remaining 8 items cleanly, deferred == 0, watermark reaches item #39!
    m2 = Model(lambda t: {"points": [{"from": None, "aspect": "suite", "text": "Vague 2 traitée.", "kind": "fait", "refs": ["K1"]}]})
    r2 = understanding.understand(key, force=True, chat=m2)
    assert r2["status"] == "stored" and r2["deferred"] == 0
    with connection() as c:
        u2 = understanding.current(c, key)
    assert u2["watermark"] >= fresh_ids[-1][1]


def test_decision_verified_gray_zone_corroboration_runs_zero_generative_tokens(monkeypatch):
    """Gray-zone S1 items (0.48-0.60) confirmed by Decision ($0.00005) are assimilated deterministically with 0 LLM tokens."""
    e, key, _ = _make_established_investigated(6)
    f1 = item([e], "Confirmation nuancée du point 0.", epistemic="stated_third_party")

    monkeypatch.setattr(understanding, "_align_fresh_to_points", lambda pts, fr: {
        "matches": {r["id"]: (0, 0.54) for r in fr}, "touched": [0], "strong_touched": [0],
        "corroborated": {}, "ambiguous_corr": {r["id"]: 0 for r in fr}, "novel": [],
    })
    from walter_memory import investigate
    monkeypatch.setattr(investigate, "course_active", lambda: False)
    orig_sig = understanding.significance
    monkeypatch.setattr(understanding, "significance", lambda *a, **k: {**orig_sig(*a, **k), "due": True})
    monkeypatch.setattr(understanding, "_worth", lambda *a, **k: "deepen")

    def fake_decide(state, questions, **kw):
        return {"answers": {"verdict": {"choice": "confirme", "confidence": 0.91}}, "model": "mock-decision"}

    def forbidden(*a, **k):
        raise AssertionError("Generative LLM must NOT be called when Decision confirms gray-zone corroborations!")

    r = understanding.understand(key, chat=forbidden, decide=fake_decide)
    assert r["status"] == "stored" and r["tier"] == "S0_S1" and r["llm_tokens"] == 0 and r["assimilated"] >= 1
    with connection() as c:
        u = understanding.current(c, key)
    assert f1 in u["points"][0]["items"]


def test_partial_pre_absorption_attaches_corroborations_and_shrinks_prompt(monkeypatch):
    """When a batch mixes high-S1 corroborations and a genuinely novel item, corroborations are pre-absorbed into
    existing points and omitted from the LLM prompt, while still persisted in the new version."""
    e, key, _ = _make_established_investigated(6)
    c1 = item([e], "Confirmation forte du point 0 sur Capital Test.", epistemic="stated_third_party")
    n1 = item([e], "Capital Test ouvre une librairie indépendante à Bordeaux.", epistemic="stated_third_party")

    monkeypatch.setattr(understanding, "_align_fresh_to_points", lambda pts, fr: {
        "matches": {c1: (0, 0.78), n1: (1, 0.22)},
        "touched": [0], "strong_touched": [0],
        "corroborated": {c1: 0}, "ambiguous_corr": {}, "novel": [n1],
    })
    seen_prompts = []

    def scripted(messages, **kw):
        seen_prompts.append(messages[1]["content"])
        return {"content": json.dumps({
            "points": [{"from": None, "aspect": "projets", "text": "Capital Test ouvre une librairie à Bordeaux.",
                        "kind": "fait", "refs": ["K1"]}],
            "escalate": {"needed": False},
        }), "model": "mock-l1"}

    r = understanding.understand(key, force=True, chat=scripted)
    assert r["status"] == "stored" and r["pre_absorbed"] == 1
    assert "Confirmation forte du point 0" not in seen_prompts[0]       # omitted from LLM prompt!
    assert "librairie indépendante à Bordeaux" in seen_prompts[0]       # novel item sent cleanly!
    with connection() as c:
        u = understanding.current(c, key)
    assert c1 in u["points"][0]["items"]                                # corroboration 100% persisted!
    assert any("librairie" in p["text"] for p in u["points"])

