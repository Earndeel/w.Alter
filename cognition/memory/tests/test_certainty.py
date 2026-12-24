"""Certainty is computed from who said it, how many independent sources, contradictions and age (Monsieur, 22-23/12/2026)
— never from the confidence a model gives itself. Pure rules: no database."""
from datetime import datetime, timedelta, timezone

import pytest

from walter_memory.certainty import Proof, phrase, score

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
SELF, THIRD = Proof("soi", "lea", NOW), Proof("tiers", "marc", NOW)


def test_ten_copies_count_once():
    assert score([Proof("tiers", "p1", NOW)] * 10, now=NOW).score == pytest.approx(.60)


def test_three_independent_third_parties_become_high():
    c = score([Proof("tiers", s, NOW) for s in "abc"], now=NOW)
    assert c.band == "haute" and c.independent == 3


def test_suppositions_never_become_a_fact():
    assert score([Proof("deduit", str(i), NOW) for i in range(9)], now=NOW).score == pytest.approx(.70)


def test_contradiction_lowers_both():
    assert score([SELF], against=[THIRD], now=NOW).band == "moyenne"
    assert score([THIRD], against=[SELF], now=NOW).band == "basse"


def test_two_documents_that_disagree_are_never_high():
    assert score([Proof("document", "a", NOW)], against=[Proof("document", "b", NOW)], now=NOW).band != "haute"


def test_birth_does_not_age_but_mood_does():
    old = [Proof("soi", "p", NOW - timedelta(days=90))]
    assert score(old, speed="J", now=NOW).band == "haute" and score(old, speed="V", now=NOW).band == "basse"


def test_unknown_date_is_never_high_on_what_changes():
    assert score([Proof("soi", "p", None)], speed="V", now=NOW).band == "moyenne"
    assert score([Proof("soi", "p", None)], speed="J", now=NOW).band == "haute"


def test_a_date_in_the_future_does_not_raise_certainty():
    assert score([Proof("soi", "p", NOW + timedelta(days=400))], speed="V", now=NOW).score == pytest.approx(.90)


def test_owner_confirmation_wins():
    assert score([THIRD], against=[SELF], confirmed=True, now=NOW).score == 1.0


def test_no_proof_is_low():
    assert score([], now=NOW).band == "basse"


def test_the_phrase_says_why_and_stays_silent_when_sure():
    assert phrase(score([SELF], now=NOW)) == ""
    assert phrase(score([THIRD], now=NOW)) == " (à confirmer : une seule personne le dit, et ce n'est pas elle-même)"
    assert "autre version" in phrase(score([SELF], against=[THIRD], now=NOW))
    assert phrase(score([Proof("deduit", "x", NOW)], now=NOW)).startswith(" (incertain : déduit")


def test_ten_sources_against_one_are_hardly_touched():
    """Monsieur's own birthday, said by ten sources, stood almost level with one misread sentence (24/12/2026)."""
    many = [Proof("tiers", f"s{i}") for i in range(8)] + [Proof("document", "tree"), Proof("monsieur", "me")]
    stray = [Proof("monsieur", "me-misread")]
    good, bad = score(many, against=stray), score(stray, against=many)
    assert good.score > .75 and bad.score < .2
    even = score([Proof("tiers", "a")], against=[Proof("tiers", "b")])
    assert abs(even.score - .6 * .7) < 1e-6                      # as many on each side: as before
