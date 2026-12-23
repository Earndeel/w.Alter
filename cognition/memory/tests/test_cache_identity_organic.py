"""Unit tests for prompt-cache micro-waves, differential Living Dossier rendering, homonym-safe identity resolution,
granular property prioritization, Beeper bot/promo noise filtering, and Router-native multimodal vision."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from walter_memory import context, extract2, media_albums, processing, understanding


def test_differential_know_reduces_input_and_preserves_fresh_and_questions():
    t0 = datetime(2026, 10, 1, tzinfo=timezone.utc)
    watermark = t0 + timedelta(days=30)
    know = []
    # 50 old items + 3 fresh items
    for i in range(50):
        know.append({
            "ref": "derived", "id": f"old-{i}", "at": t0 + timedelta(hours=i),
            "seen": t0 + timedelta(hours=i), "kind": "fact", "who": "Monsieur",
            "text": f"Ancien fait historique numéro {i} sur un sujet varié",
        })
    # Add one specific old item referenced by an open question
    know[3]["text"] = "Le fournisseur italien réclame une confirmation douanière"
    fresh = [
        {"ref": "derived", "id": "new-1", "at": watermark + timedelta(days=1),
         "seen": watermark + timedelta(days=1), "kind": "fact", "who": "Monsieur",
         "text": "Confirmation douanière validée pour le fournisseur italien"},
        {"ref": "derived", "id": "new-2", "at": watermark + timedelta(days=2),
         "seen": watermark + timedelta(days=2), "kind": "decision", "who": "Monsieur",
         "text": "Livraison programmée jeudi"},
    ]
    prev = {"watermark": watermark, "question_refs": {"Douane OK ?": ["old-3"]}}
    kept, omitted = understanding._select_differential_know(know + fresh, watermark, prev, None, sem_k=8, recent_k=4)
    kept_ids = {r["id"] for r in kept}
    assert omitted >= 25
    assert {"new-1", "new-2", "old-3"} <= kept_ids
    # force_ids (from "more" request) must ALWAYS be preserved
    kept2, _ = understanding._select_differential_know(know + fresh, watermark, prev, None, force_ids={"old-0"}, sem_k=4, recent_k=2)
    assert "old-0" in {r["id"] for r in kept2}


def test_beeper_noise_filters_walter_bot_and_line_oa_without_touching_humans():
    bot_msg = {
        "source": "beeper", "event_type": "message.received", "thread_id": "!qBAr:beeper.local",
        "sender_name": "W.Alter", "chat_title": "W.Alter",
        "content": "🛠 Walter Router — réparé tout seul\nUn test a été corrigé.",
    }
    assert extract2._noise(bot_msg) == "walter_bot_notification"

    lock_msg = {
        "source": "beeper", "event_type": "message.received", "thread_id": "!qBAr:beeper.local",
        "sender_name": "W.Alter", "chat_title": "W.Alter",
        "content": "🔓 Changé automatiquement (cadenas ouvert) : general/L1",
    }
    assert extract2._noise(lock_msg) == "walter_bot_notification"

    line_oa = {
        "source": "beeper", "event_type": "message.received", "thread_id": "!tm92:beeper.local",
        "sender_name": "LINE MAN Notice", "chat_title": "LINE MAN Notice",
        "content": "LINE rich message. Check LINE for full details.\n\nPreview:\nOrder [LMF-261119-850]: delivered",
    }
    assert extract2._noise(line_oa) == "automated_notice"

    # Real human message must NEVER be filtered
    human_msg = {
        "source": "beeper", "event_type": "message.received", "thread_id": "!elie:beeper.local",
        "sender_name": "Elie", "chat_title": "Elie",
        "content": "Il manque un onglet bracelet sur le site Sir Edmund",
    }
    assert extract2._noise(human_msg) is None

    # Owner message sent to W.Alter must NEVER be filtered
    owner_msg = {
        "source": "beeper", "event_type": "message.sent", "thread_id": "!qBAr:beeper.local",
        "sender_name": "Monsieur", "chat_title": "W.Alter",
        "content": "Rappelle-moi de vérifier la douane demain",
    }
    assert extract2._noise(owner_msg) is None


def test_homonym_protection_never_silently_binds_bare_lucas(monkeypatch):
    from walter_memory import resolve
    fake_talkers = [
        ("irene hsu", "eid-irene"),
        ("lucas", "eid-lucas-ig"),
        ("lucas thai", "eid-lucas-thai"),
        ("elie", "eid-elie"),
    ]
    fake_amb = {
        "lucas": [
            {"id": "eid-owner", "name": "Monsieur (propriétaire)", "messages": 0, "is_owner": True},
            {"id": "eid-lucas-ig", "name": "lucas", "messages": 1659},
            {"id": "eid-lucas-wa", "name": "Lucas", "messages": 1070},
        ]
    }
    context._PEOPLE_RX_CACHE.clear()
    monkeypatch.setattr(context, "_known_people", lambda: fake_talkers)
    monkeypatch.setattr(resolve, "ambiguous_talkers", lambda: fake_amb)
    monkeypatch.setattr(resolve, "_index", lambda: {"owner_names": {"lucas jouvencon", "lucas jouvenson"}})

    # Bare "Lucas" MUST NOT silently bind to Instagram contact!
    assert context.people_in("Où vit Lucas actuellement ?") == []
    disamb = context.ambiguous_people_in("Où vit Lucas actuellement ?")
    assert len(disamb) == 1 and "Homonymie « lucas »" in disamb[0] and "Monsieur" in disamb[0]

    # Disambiguated full name "Lucas Thai" binds cleanly with no homonym warning!
    matched = context.people_in("Qu'a dit Lucas Thai récemment ?")
    assert matched == ["eid-lucas-thai"]

    # Owner full name "Lucas Jouvençon" triggers neither wrong contact nor homonym warning!
    assert context.people_in("Le passeport de Lucas Jouvençon") == []
    assert context.ambiguous_people_in("Le passeport de Lucas Jouvençon") == []

    # Unambiguous contacts like Irene & Élie still match cleanly!
    assert context.people_in("Quelle est la date d'anniversaire d'Irene ?") == ["eid-irene"]
    assert context.people_in("Qu'a demandé Élie ?") == ["eid-elie"]


def test_wanted_prop_keys_detects_targeted_property_queries():
    assert context._wanted_prop_keys("Où habite Irene et quelle est sa date d'anniversaire ?") == [
        "anniversaire", "naissance", "localisation", "residence", "pays", "adresse"
    ]
    assert context._wanted_prop_keys("Quel est le métier d'Élie ?") == ["metier", "entreprise"]
    assert context._wanted_prop_keys("Raconte-moi ce que tu penses de ce projet") == []


def test_media_albums_vision_route_uses_pure_router_contract(monkeypatch):
    from walter_memory import quota
    monkeypatch.setattr(quota, "gate", lambda poste="memory_extraction": {"ok": True})
    route = media_albums.vision_route()
    assert route == {
        "poste": "memory_vision",
        "priority": "background",
        "access_policy": "subscription_only",
        "cache_key": "media:album:v2",
    }
    assert "model" not in route


def test_processing_mark_align_s_generates_clock_boundary_sql():
    seen_sql = []

    class FakeConn:
        def execute(self, sql, params):
            seen_sql.append((sql, params))

    processing.mark(FakeConn(), "memory.understanding", "entity:abc", settle=900, align_s=900.0)
    assert "to_timestamp(ceil(extract(epoch from" in seen_sql[0][0]
    assert seen_sql[0][1]["a"] == 900.0

    processing.mark(FakeConn(), "memory.understanding", "entity:urgent", settle=0, align_s=0.0)
    assert "to_timestamp(ceil" not in seen_sql[1][0]


def test_privacy_mask_tree_preserves_binary_image_base64_while_masking_text():
    from walter_memory import privacy
    # Base64 payload containing random chars that look like an API key / secret token must NOT be corrupted!
    b64_uri = "data:image/jpeg;base64,fFEv9oXQ5+zRkrCp9z1b9BXsNlY21jax29lbxW0CDCxwoEUfgKs0V61OlCmrsk-proj-abc1234567890XYZ=="
    payload = [
        {"type": "text", "text": "My key is <secret:redacted>"},
        {"type": "image_url", "image_url": {"url": b64_uri}},
    ]
    masked = privacy.mask_tree(payload)
    assert "sk-proj-" not in masked[0]["text"]
    assert masked[1]["image_url"]["url"] == b64_uri
    # Non-base64 smuggling behind a fake data:image prefix MUST still be masked!
    fake = "data:image/jpeg;base64,not base64! <secret:redacted>"
    assert "sk-proj-" not in privacy.mask_tree(fake)
