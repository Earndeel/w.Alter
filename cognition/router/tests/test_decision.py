"""AA Decision Index (2026-10-13): page parsing, identities, decision chain order."""
import json

from walter_router.analysis import parse
from walter_router.research.benchmarks import aa_decision
from walter_router.analysis import identity

ROWS = [{"slug": "typesafe_jev-1-13", "kind": "decisionModel", "name": "Jev 1.13", "hostName": "TypeSafe",
         "indexScore": 57.5, "costPerTaskUsd": 4.2e-05, "timePerTaskMs": 127, "scores": {"when2callAccuracy": 81}},
        {"slug": "openai_gpt-6-luna-decisions", "kind": "decisionModel", "name": "GPT-6 Luna (Decisions)",
         "indexScore": 48.5, "costPerTaskUsd": 7.9e-05},
        {"slug": "anthropic_claude-haiku-5-5-low", "kind": "llm", "name": "Claude Haiku 5.5 (Low)", "indexScore": 60.6,
         "costPerTaskUsd": 0.000184},
        {"slug": "anthropic_claude-opus-5-5", "kind": "llm", "name": "Claude Opus 5.5 (Max, Default Fallback)",
         "indexScore": 79.0, "costPerTaskUsd": 0.0513}]


def test_rsc_page_is_decoded():
    payload = json.dumps('3a:["$","$L3e",null,{"contestants":' + json.dumps(ROWS) + '}]')[1:-1]
    page = f'<script>self.__next_f.push([1,"{payload}"])</script>'
    assert [r["slug"] for r in aa_decision.aa_decision_rows(page)] == [r["slug"] for r in ROWS]


def test_rows_identities_and_costs():
    rows = {r["external_key"]: r for r in parse.parse_benchmarks("aa_decision", {"rows": ROWS})}
    jev = rows["typesafe_jev-1-13"]
    assert (jev["model_id"], jev["variant"], jev["task"]) == ("jev-1-13", "", "decision")
    assert round(jev["cost"]) == 42 and jev["cost_unit"] == "usd_per_1m_tasks"
    assert (rows["openai_gpt-6-luna-decisions"]["model_id"], rows["openai_gpt-6-luna-decisions"]["variant"]) == \
        ("gpt-6-luna-decisions", "")
    assert (rows["anthropic_claude-haiku-5-5-low"]["model_id"], rows["anthropic_claude-haiku-5-5-low"]["variant"]) == \
        ("claude-haiku-5-5", "low")
    assert rows["anthropic_claude-opus-5-5"]["variant"] == "max"


def test_renamed_slug_field_still_read():
    """AA 2026-11-27: `slug` became `contestantSlug` (+ `modelSlug`); the board went empty while only `slug` was read."""
    renamed = [{**{k: v for k, v in r.items() if k != "slug"}, "contestantSlug": r["slug"],
                "modelSlug": r["slug"].split("_", 1)[1]} for r in ROWS]
    keys = [r["external_key"] for r in parse.parse_benchmarks("aa_decision", {"rows": renamed})]
    assert keys == [r["slug"] for r in ROWS]


def test_namespace_registered():
    assert "aa_decision" in identity.BENCHMARK_NAMESPACES


def test_pareto_three_axes():
    from walter_router.analysis import decision_pareto as dp
    a = {"model_id": "a", "index": 65, "ms": 93, "cost": 31.8}
    b = {"model_id": "b", "index": 57.5, "ms": 127, "cost": 41.5}
    c = {"model_id": "c", "index": 52, "ms": 500, "cost": 15}
    assert dp.dominates(a, b) and not dp.dominates(a, c) and not dp.dominates(c, a)
    assert [p["model_id"] for p in dp.frontier([a, b, c])] == ["a", "c"]
    v = dp.verdict(a, b, [a, b, c])
    assert v["beats_current_all"] and v["on_frontier"] and [p["model_id"] for p in v["dominates"]] == ["b"]


def test_fallback_recommendation_without_l1():
    from walter_router.analysis import recommend
    a = {"model_id": "a", "name": "A", "index": 65, "ms": 93, "cost": 31.8}
    b = {"model_id": "b", "name": "B", "index": 57.5, "ms": 127, "cost": 41.5}
    c = {"model_id": "c", "name": "C", "index": 53, "ms": 170, "cost": 16.5}
    assert recommend.fallback_text(a, b).startswith("Passer à A")
    assert recommend.fallback_text(a, c).startswith("Garder C")
