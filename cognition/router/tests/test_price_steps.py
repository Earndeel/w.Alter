"""Lot 3 of docs/PLAN.md (2026-12-22): tiers by price, and a tier planned for a date."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from walter_router.analysis import knowledge, real_usage, tiers
from walter_router.guardian import checks
from walter_router.serve import cards, choose
from walter_router.store import db

AT = datetime(2027, 1, 4, tzinfo=timezone.utc)
NEXT = {"at": "2027-01-04T00:00:00Z", "pin": "gpt-6-3-astra/low", "provider": "codex",
        "fallbacks": ["claude-sonnet-5-6/low", "gemini-4-neon/low"], "description": "après"}


@pytest.fixture
def doc(tmp_path, monkeypatch):
    path = tmp_path / "knowledge.json"
    monkeypatch.setattr(knowledge, "KNOWLEDGE", path)
    monkeypatch.setattr(knowledge.instance, "own_file", lambda name: path)

    def write(**nxt):
        path.write_text(json.dumps({"levels": {"_doc": "x", "general": {"L1": {
            "label": "Économique", "pin": "claude-sonnet-5-6/low", "provider": "claude-pro", "watch": "none",
            "description": "avant", "fallbacks": ["gpt-6-3-astra/low"], "fallback": "gpt-6-3-astra/low",
            "when_quota_spent": "gpt-6-3-astra/low", "next": {**NEXT, **nxt}}}}}))
        return path
    write()
    return write


def l1(now=None):
    return knowledge.load(now)["levels"]["general"]["L1"]


def test_a_planned_tier_starts_at_its_exact_time(doc):
    before, after = l1(AT - timedelta(seconds=1)), l1(AT)
    assert (before["pin"], before["fallback"]) == ("claude-sonnet-5-6/low", "gpt-6-3-astra/low")
    assert (after["pin"], after["provider"], after["description"]) == ("gpt-6-3-astra/low", "codex", "après")
    assert after["fallbacks"] == NEXT["fallbacks"] and after["fallback"] == after["when_quota_spent"] == "claude-sonnet-5-6/low"
    assert "next" not in after


@pytest.mark.parametrize("bad", [{"at": "le 4 janvier"}, {"at": None}, {"pin": "gpt-6-3-astra", "at": "2020-01-01"}])
def test_an_unreadable_plan_keeps_the_tier_and_says_so(doc, bad):
    doc(**bad)
    assert l1(AT)["pin"] == "claude-sonnet-5-6/low"
    assert [f["key"] for f in checks.dated_tiers()] == ["dated_tier:general/L1"]


def test_a_readable_plan_raises_nothing(doc):
    assert checks.dated_tiers() == []


def test_the_call_follows_the_date_even_when_the_cycle_has_not_run(doc):
    doc(at="2026-01-01T00:00:00Z")                  # due, while the database still holds the tier of the last cycle
    with db.connect() as conn:
        d = choose.pick(conn, "general", level="L1")
        conn.rollback()
    assert (d["model_id"], d["variant"]) == ("gpt-6-3-astra", "low")


def test_a_tier_chosen_since_replaces_the_planned_one(doc):
    knowledge.set_level("general", "L1", "gemini-4-neon/low", "test", provider="antigravity")
    assert l1(AT)["pin"] == "gemini-4-neon/low"


def p(model, variant, score, tasks, basis="measured", status="service"):
    return {"model_id": model, "variant": variant, "score": score, "tasks_month": tasks, "basis": basis, "status": status}


POINTS = [p("gpt-6-3-astra", "low", 38.6, 1270), p("claude-sonnet-5-6", "low", 45.9, 874), p("claude-sonnet-5-6", "medium", 49.1, 656),
          p("gpt-6-3-astra", "medium", 53.7, 430), p("claude-sonnet-5-6", "high", 54.2, 341), p("gemini-4-neon", "medium", 50.5, 200),
          p("claude-opus-5-6", "low", 58.7, 414), p("claude-opus-5-6", "high", 61.2, 272), p("claude-opus-5-6", "max", 64.8, 52)]


def test_the_points_of_22_12_give_the_owners_table():
    got = {k: f'{v["model_id"]}/{v["variant"]}' for k, v in tiers.price_steps(POINTS).items()}
    assert got == {"L1": "gpt-6-3-astra/low", "L2": "claude-sonnet-5-6/medium", "L3": "claude-opus-5-6/high"}


def test_a_model_not_measured_or_not_served_never_holds_a_step():
    extra = [p("a", "low", 99, 5000, basis="plan"), p("b", "low", 99, 5000, basis="estimated:x"), p("c", "low", 99, 5000, status="candidate")]
    assert tiers.price_steps(POINTS + extra) == tiers.price_steps(POINTS)
    assert tiers.price_steps(extra) == {"L1": None, "L2": None, "L3": None}


def calls(read, n=25, model="gpt-6-2-sol", provider="codex", gap=30, run="r"):
    return [{"run_id": run, "at": AT + timedelta(seconds=gap * i), "model_id": model, "provider": provider,
             "usage": {"in": 10_000 + i, "cached": read}} for i in range(n)]


def test_a_conversation_that_rereads_far_less_than_its_card_is_a_conflict():
    assert real_usage.gaps(calls(9_500))[0]["conflict"] is False
    bad = real_usage.gaps(calls(3_000))[0]
    assert bad["conflict"] and (bad["steps"], bad["read_percent"]) == (24, 30)


def test_pauses_short_runs_and_models_without_cache_are_not_conflicts():
    pause = cards.card("gpt-6-2-sol", "codex")["cache"]["ttl_s"] + 1
    assert real_usage.gaps(calls(0, gap=pause)) == []
    assert real_usage.gaps([c for i in range(30) for c in calls(0, n=2, run=str(i))]) == []
    assert not any(g["conflict"] for g in real_usage.gaps(calls(0, model="nobody-7", provider="nowhere", gap=5)))
