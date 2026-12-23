"""The cards of the models (docs/PLAN.md lot 2): one place for cache rules, media included."""
import json
from datetime import datetime, timezone

from walter_router.serve import allocation, cards

DAY = datetime(2026, 12, 22, tzinfo=timezone.utc)


def test_an_unknown_model_gets_the_prudent_default_without_error():
    c = cards.card("nobody-7", "nowhere", DAY)
    assert c["cache"]["mode"] == "none" and c["cache"]["ttl_s"] == 0 and c["kind"] == "text"
    assert {f["status"] for f in c["facts"].values()} == {"assumed"}


def test_one_model_at_two_providers_has_two_cards_and_its_names_are_one():
    sub, api = cards.card("claude-opus-5-6", "claude-pro:2", DAY), cards.card("anthropic/claude-opus-5.6", "openrouter", DAY)
    assert sub["model_id"] == api["model_id"] and sub["provider"] == "claude-pro"
    assert "quota_read_factor" in sub["cache"] and "quota_read_factor" not in api["cache"]
    assert api["cache"]["read_factor"] == 0.05 and api["facts"]["cache.read_factor"]["status"] == "documented"


def test_every_value_says_where_it_comes_from():
    book = json.loads((cards.CONFIG / "model_cards.json").read_text())
    for name in [f["match"][0].replace("*", "x") for f in book["families"]]:
        for provider in [*book["providers"], "openrouter"]:
            c = cards.card(name, provider, DAY)
            for part in ("cache", "context"):
                assert all(c["facts"][f"{part}.{k}"]["source"] for k in c[part])
            assert {f["status"] for f in c["facts"].values()} <= {"documented", "measured", "assumed", "conflict"}


def test_a_dated_change_applies_from_its_date():
    at = lambda *d: cards.card("gemini-4-neon", "openrouter", datetime(*d, tzinfo=timezone.utc))["cache"]["write_factor"]
    assert at(2027, 1, 11, 23, 59) == 1.0 and at(2027, 1, 12) == 1.25


def test_a_video_card_gives_its_settings_and_how_to_ask():
    c = cards.card("wan-3", "kie", DAY)
    p = c["media"]["settings"]["wan/3-0-video"]
    assert c["kind"] == "video" and p["duration"]["maximum"] == 30 and "720P" in p["resolution"]["enum"]
    assert c["media"]["prompt_style"]


def test_an_unreadable_file_is_a_prudent_default_never_an_outage(tmp_path, monkeypatch):
    monkeypatch.setattr(cards, "CONFIG", tmp_path)
    monkeypatch.setattr(allocation.CARDS, "CONFIG", tmp_path)
    (tmp_path / "model_cards.json").write_text("{ not json")
    assert cards.card("claude-opus-5-6", "claude-pro", DAY)["cache"]["mode"] == "none"
    assert allocation.provider_cache_spec("claude-pro")["ttl_s"] == 0.0


def test_the_allocation_reads_the_values_it_had():
    assert allocation.provider_cache_spec("claude-pro") == {"ttl_s": 290.0, "ttl_1h_s": 3540.0, "min_tokens": 1024,
                                                           "read_factor": 0.05, "write_factor": 1.25}
    assert allocation.provider_cache_spec("antigravity") == {"ttl_s": 0.0, "min_tokens": 1_000_000, "read_factor": 1.0,
                                                            "write_factor": 1.0}
    codex = allocation.provider_cache_spec("codex")
    assert codex["ttl_s"] >= 480.0 and (codex["min_tokens"], codex["read_factor"], codex["write_factor"]) == (1024, 0.15, 1.0)
    assert allocation.provider_cache_spec("kie")["ttl_s"] == 0.0


def test_the_card_of_a_poste_is_the_card_of_its_first_route():
    from walter_router.serve.routes import route
    from walter_router.store import db
    with db.connect() as conn:
        first = route(conn, "", "general", "L3")["execution"][0]
        c = cards.for_target(conn, None, "general/L3")
        exact = cards.for_target(conn, None, "exact:claude-opus-5-5@claude-pro")
    assert c["model_id"] == cards.norm(first["model"]) and c["provider"] == first["provider"]
    assert c["poste"] == "general/L3" and c["poste_reasoning"] == first.get("reasoning")
    assert (exact["model_id"], exact["provider"]) == ("claude-opus-5-5", "claude-pro")
