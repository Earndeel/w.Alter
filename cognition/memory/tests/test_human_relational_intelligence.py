"""Unit tests for deep human/relational intelligence upgrades:
- Contact extraction human/emotional/boundary prompt (v3 & v4 intact)
- Clean pragmatic communication style (no Beeper/IG/HTML noise + turn bursts, silence initiation, voice share, samples)
- Principled relational context mobilization under discretion gate (respects boundaries without leaking on factual queries)
- L3 deep differential route for investigated views
- Progressive deepening prioritization
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from walter_memory import extract2, investigate, style, understanding


def test_contact_extraction_prompt_v4_builds_cleanly_with_human_signals():
    assert extract2.PROMPT_CONTACT_V4 is not None
    assert extract2.PROMPT_V4 is not None
    assert "Signaux humains, émotionnels et relationnels" in extract2.PROMPT_CONTACT_V4
    assert "jamais de diagnostic psychologique" in extract2.PROMPT_CONTACT_V4


def test_style_strips_beeper_instagram_and_html_noise():
    noisy = [
        "This image can only be replayed once. Use the Instagram app to view it.",
        "You missed an audio call",
        '<blockquote class="mx_Reply">old quote</blockquote><a href="https://example.com">link</a> Haha nooooo!! Really??',
        "LINE rich message. Check LINE for full details.",
        "Yesss!! So happy today 😆",
        "RESTE BRANCHER j'arrive...",
    ]
    assert style.is_noise_message(noisy[0]) is True
    assert style.is_noise_message(noisy[1]) is True
    assert style.is_noise_message(noisy[3]) is True
    st = style._stats(noisy)
    assert st["n"] == 3
    for bad in ("replayed", "once", "instagram", "href", "blockquote", "missed", "line"):
        assert bad not in st["words"]
    assert st["excl_share"] > 0.5
    assert st["stretched_share"] > 0.5
    assert st["ellipsis_share"] > 0.2
    assert st["caps_share"] > 0.2


def test_style_interaction_dynamics_measures_bursts_silence_init_and_voice():
    t0 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    evs = [
        # Contact sends 3-msg burst (including 1 voice note)
        {"event_type": "message.received", "occurred_at": t0, "attachments": [{"isVoiceNote": True}]},
        {"event_type": "message.received", "occurred_at": t0 + timedelta(seconds=20), "attachments": []},
        {"event_type": "message.received", "occurred_at": t0 + timedelta(seconds=45), "attachments": []},
        # Owner replies in 2 min with 1 message
        {"event_type": "message.sent", "occurred_at": t0 + timedelta(minutes=3), "attachments": []},
        # 2 hours later, Owner restarts 4 times
        {"event_type": "message.sent", "occurred_at": t0 + timedelta(hours=3), "attachments": []},
        {"event_type": "message.received", "occurred_at": t0 + timedelta(hours=3, minutes=1), "attachments": []},
        {"event_type": "message.sent", "occurred_at": t0 + timedelta(hours=6), "attachments": []},
        {"event_type": "message.received", "occurred_at": t0 + timedelta(hours=6, minutes=2), "attachments": []},
        {"event_type": "message.sent", "occurred_at": t0 + timedelta(hours=9), "attachments": []},
        {"event_type": "message.received", "occurred_at": t0 + timedelta(hours=9, minutes=1), "attachments": []},
        {"event_type": "message.sent", "occurred_at": t0 + timedelta(hours=12), "attachments": []},
        {"event_type": "message.received", "occurred_at": t0 + timedelta(hours=12, minutes=1), "attachments": []},
    ]
    dyn = style._interaction_dynamics(evs)
    assert dyn["msgs_per_turn_them"] > dyn["msgs_per_turn_me"]
    assert dyn["init_after_1h_me"] == 1.0 and dyn["init_after_1h_them"] == 0.0
    assert dyn["restarts_1h"] == 4
    assert dyn["voice_share_them"] > 0.1
    assert dyn["median_reply_them_min"] <= 2.0


def test_discreet_gate_surfaces_boundaries_on_comm_intent_but_holds_on_factual_queries():
    pts = [
        {"aspect": "profession", "text": "Elle vend des spiritueux à l'aéroport."},
        {"aspect": "tensions et limites", "text": "Elle est en couple officiel et a refusé nettement les provocations sexuelles en octobre."},
        {"aspect": "préparation d'échange", "text": "Un registre strictement amical sans provocation sexuelle respectant son couple est le plus adapté."},
        {"aspect": "vie sentimentale", "text": "Elle accorde de l'importance à l'alchimie émotionnelle avant tout engagement."},
        {"aspect": "intimité", "text": "Détail purement sexuel isolé sans enjeu de bordure."},
    ]
    # 1. Neutral factual query: intimate/affective points MUST stay held back!
    kept_fact, held_fact = understanding._discreet_gate(pts, "Quel est le métier de Primmy ?", comm_context=False)
    assert held_fact == 4
    assert [p["aspect"] for p in kept_fact] == ["profession"]

    # 2. Explicit reply/communication query: relational boundaries, frame & emotional pacing ARE surfaced,
    # while gratuitous sexual detail without boundary/frame relevance stays held back!
    assert understanding.is_comm_intent("Comment répondre à Primmy pour reprendre contact ?") is True
    assert understanding.is_comm_intent("Quel est le métier de Primmy ?") is False
    kept_comm, held_comm = understanding._discreet_gate(pts, "Comment répondre à Primmy pour reprendre contact ?", comm_context=True)
    aspects = [p["aspect"] for p in kept_comm]
    assert "tensions et limites" in aspects
    assert "préparation d'échange" in aspects
    assert "vie sentimentale" in aspects
    assert "intimité" not in aspects and held_comm == 1


def test_deep_differential_route_uses_l3_subscription_only():
    r = understanding.deep_differential_route()
    assert r == {"poste": "memory_synthesis", "priority": "background", "access_policy": "subscription_only"}


def test_course_wait_does_not_starve_drip_fed_evidence(tmp_path, monkeypatch):
    """Drip-feeding 3+3+3 items across consecutive course checks must accumulate to weight >= 8 instead of resetting
    last['seen'] on every code-level weight wait (cures the Zeno starvation bug on active contacts)."""
    from walter_memory import investigate, organic
    from test_understanding import Model, item, point, thing
    from test_understanding_course import course, never

    cur = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**cur, "investigation": {**(cur.get("investigation") or {}), "course": "active"}})
    monkeypatch.setattr(investigate, "_course_dir", lambda: tmp_path)
    e = thing("person", "Drip Test")
    for i in range(6):
        item([e], f"Fait initial {i}")
    key = f"entity:{e}"
    understanding.understand(key, chat=Model(lambda t: {"points": [point("Base.", ["K1", "K2"])], "open_questions": []}), force=True)

    # Batch 1: 1 stated_owner item (w=2 < 8) -> code wait, must NOT advance decision_seen
    item([e], "Nouvel échange lot 1 (0)")
    r1 = understanding.understand(key, chat=Model(lambda t: {}), decide=never)
    assert r1["status"] == "waiting" and r1["by"] == "code"

    # Batch 2: 2 more items (cumulative w=6 < 8) -> still code wait
    for i in range(2):
        item([e], f"Nouvel échange lot 2 ({i})")
    r2 = understanding.understand(key, chat=Model(lambda t: {}), decide=never)
    assert r2["status"] == "waiting" and r2["by"] == "code"

    # Batch 3: 2 more items (cumulative w=10 >= 8!) -> MUST reach Decision and refresh!
    for i in range(2):
        item([e], f"Nouvel échange lot 3 ({i})")
    d = course("refresh")
    m = Model(lambda t: {"points": [point("Mis à jour après accumulation.", ["K1", "K2"])], "open_questions": []})
    r3 = understanding.understand(key, chat=m, decide=d)
    assert r3["status"] == "stored" and len(d.asked) == 1 and len(m.seen) == 1

