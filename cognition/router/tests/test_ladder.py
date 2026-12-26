"""The benchmark of adjustable difficulty (benchmark/ladder.py): questions written and graded by a program."""
import random

import pytest

from walter_router.benchmark import ladder as L, run as bench


@pytest.mark.parametrize("family", L.FAMILIES)
def test_a_question_is_new_per_seed_reproducible_and_graded_by_program(family):
    q = L.question(family, 4, 7)
    assert q == L.question(family, 4, 7) and q["prompt"] != L.question(family, 4, 8)["prompt"]
    assert len(L.question(family, 12, 7)["prompt"]) > len(L.question(family, 1, 7)["prompt"])
    assert bench.graders.judge(q, f"Donc…\nRÉPONSE : {q['answers'][0]}")[0]
    assert not bench.graders.judge(q, "RÉPONSE : 999999")[0]


def test_optimum_is_the_true_minimum():
    import itertools, re
    q = L.question("optimum", 2, 5)
    d = {(line[0], c): int(v) for line in re.findall(r"^[A-N] : .+$", q["prompt"], re.M) for c, v in re.findall(r"([A-N]) (\d+)", line[3:])}
    waits = lambda t: sum(itertools.accumulate(d[p] for p in zip(("A", *t), t)))
    assert q["answers"] == [str(min(map(waits, itertools.permutations(sorted({c for _, c in d} - {"A"})))))]


def fake(level_of):
    """A model that solves everything up to a level."""
    def ask(q):
        lv = int(q["id"].split(":")[1])
        return {"answered": True, "passed": lv <= level_of, "output_tokens": 100, "seconds": 1}
    return ask


def test_the_climb_finds_where_a_model_breaks():
    for true in (5, 8, 11):
        rows = [r for f in L.FAMILIES for r in L.climb(fake(true), f, 1)]
        found, error = L.ability([(lv, r["passed"]) for lv, r in rows])
        assert abs(found - true - 0.5) <= 1 and error < 1
    assert [lv for lv, _ in L.climb(fake(99), "rules", 1)] == [9, 12, 15, 16, 16]
    assert [lv for lv, _ in L.climb(fake(99), "deduction", 1)] == [9, 12, 12]             # nothing left to learn: it stops
    assert len(L.climb(lambda q: {"answered": False, "passed": None}, "code", 1)) == 1   # an outage stops the climb


def test_a_tie_goes_to_the_one_that_uses_the_least():
    s = {"big": {"level": 9.0, "error": 0.6, "tokens_per_question": 900}, "small": {"level": 8.5, "error": 0.6, "tokens_per_question": 200},
         "weak": {"level": 5.0, "error": 0.6, "tokens_per_question": 50}}
    v = L.verdict(s)
    assert v["best"] == "big" and set(v["tied"]) == {"big", "small"} and v["choose"] == "small"
