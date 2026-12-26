"""Private benchmark, own quota measurement, yield Pareto and route proposal (2026-12-22)."""
from datetime import datetime, timedelta, timezone

import pytest

from walter_router.analysis import included, plan_advice, route_plan, yield_pareto
from walter_router.benchmark import graders, run
from walter_router.plan import measure

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)


def reading(day, used, reset):
    return {"read_at": NOW + timedelta(days=day), "used_percent": used, "resets_at": NOW + timedelta(days=reset)}


def test_exact_reads_the_last_answer_line_and_nothing_else():
    q = {"judge": "exact", "answers": ["K7,Odile"]}
    assert graders.judge(q, "RÉPONSE : K8,Marc\nnon\n**RÉPONSE : k7,odile**")[0]
    assert not graders.judge(q, "Je pense à K7,Odile")[0]


def test_fields_refuses_a_guess_where_null_is_expected():
    q = {"judge": "fields", "expected": {"a": None, "b": ["Lou", "Karim"], "n": 610, "m": {"any": ["x", "y"]}}}
    assert graders.judge(q, '```json\n{"a": null, "b": ["Karim", "Lou"], "n": 610, "m": "Y"}\n```')[0]
    assert graders.judge(q, '{"a": "chat", "b": ["Karim", "Lou"], "n": 610, "m": "x"}') == (False, "wrong: a")
    assert not graders.judge(q, '{"a": null, "b": ["Karim", "Lou"], "n": 610, "m": "x", "z": 1}')[0]
    assert not graders.judge(q, "rien")[0]


def test_rules_check_shape_letters_and_words():
    q = {"judge": "rules", "rules": {"lines": 2, "words_per_line": 3, "initials": "ab", "line_ends": ".",
                                     "forbidden_words": ["mer"], "no_digits": True}}
    assert graders.judge(q, "Avec l'aube claire.\nBeaucoup de vent.")[0]
    assert not graders.judge(q, "Avec la mer.\nBeaucoup de vent.")[0]
    assert "u" and not graders.judge({"judge": "rules", "rules": {"forbidden_letters": "u"}}, "où")[0]


def test_tool_question_loops_on_the_files_and_counts_steps():
    q = {"id": "t", "judge": "exact", "answers": ["42"], "prompt": "?", "files": {"a.txt": "valeur 42"}}
    replies = iter([
        {"ok": True, "usage": {"in": 10, "out": 5}, "message": {"role": "assistant", "tool_calls": [
            {"id": "1", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'}}]}},
        {"ok": True, "usage": {"in": 20, "out": 5}, "message": {"content": "RÉPONSE : 42"}}])
    seen = []
    r = run.ask({}, q, lambda route, messages, tools: seen.append(list(messages)) or next(replies))
    assert (r["passed"], r["steps"], r["input_tokens"], r["output_tokens"]) == (True, 2, 30, 10)
    assert seen[1][-1]["content"] == "valeur 42"


def test_a_refusal_is_never_a_wrong_answer():
    r = run.ask({}, {"judge": "exact", "answers": ["1"], "prompt": "?"},
                lambda *a: {"ok": False, "error": "test_budget", "detail": "test_reserve:weekly_quota"})
    assert r["answered"] is False and r["passed"] is None


def test_points_by_day_counts_rises_and_the_new_window():
    rows = [reading(0, 10, 5), reading(0.1, 14, 5), reading(1, 12, 5), reading(2, 6, 12)]
    assert sum(measure.points_by_day(rows).values()) == 10


def test_rates_leave_out_days_used_elsewhere_and_mixed_days(monkeypatch):
    monkeypatch.setattr(measure.S, "priced", lambda acc, prices: {"api_value_usd": sum(acc.values())})
    tokens = {"d1": {"a": 10.0}, "d2": {"a": 0.1}, "d3": {"a": 5.0, "b": 5.0}}
    got = measure.rates({"d1": 10, "d2": 5, "d3": 10}, tokens, {})
    assert got["models"] == {"a": {"usd_per_point": 1.0, "month_usd": 435, "points": 10}}
    assert got["plan"]["points"] == 20


def row(model, score, per_dollar, provider="p", variant="low"):
    return {"model_id": model, "variant": variant, "provider": provider, "score": score, "per_dollar": per_dollar,
            "basis": "measured"}


def test_pareto_keeps_the_frontier_and_what_is_close_to_it():
    got = {r["model_id"]: (r["frontier"], r["near"]) for r in yield_pareto.pareto(
        [row("smart", 60, 5), row("cheap", 40, 30), row("close", 59, 4.5), row("far", 45, 3)])}
    assert got == {"smart": (True, False), "cheap": (True, False), "close": (False, True), "far": (False, False)}


@pytest.mark.parametrize("used,hours,session,expected", [(30, 20, 0, True), (90, 20, 0, False), (30, 100, 0, False),
                                                         (30, 20, 95, False)])
def test_surplus_needs_quota_left_a_near_reset_and_a_free_session(used, hours, session, expected):
    assert route_plan.surplus({"weekly_used": used, "session_used": session,
                               "resets_at": NOW + timedelta(hours=hours)}, NOW) is expected


def test_surplus_moves_background_work_only_and_never_below_the_level():
    points = [row("sol", 48, 17, "codex"), row("neon", 50, 9, "google"), row("tiny", 20, 900, "google")]
    meters = {"google": {"weekly_used": 20, "session_used": 0, "resets_at": NOW + timedelta(hours=10)}}
    conf = {"levels": {"L2": {"first": 46, "fallback": 46}}, "avoid": []}
    l2 = route_plan.order(points, meters, now=NOW, conf=conf)["L2"]
    assert [p["model_id"] for p in l2["live"]] == ["sol", "neon"]
    assert [p["model_id"] for p in l2["background"]] == ["neon", "sol"]


def test_a_model_our_benchmark_shows_weaker_is_left_out():
    points = [row("a", 60, 9, "x"), row("b", 58, 5, "y")]
    bench = {("x", "a", "low"): {"share": 0.5, "answered": 15}, ("y", "b", "low"): {"share": 0.9, "answered": 15}}
    assert [p["model_id"] for p in route_plan.order(points, {}, bench, NOW)["L3"]["live"]] == ["b"]


def test_a_controlled_run_wins_and_counts_even_when_small(monkeypatch):
    # 2026-12-22: read on the session meter, a controlled run is precise below three weekly points
    class Rows(list):
        fetchall = lambda self: self

    class Conn:
        def execute(self, sql, args=()):
            return Rows([{"model_id": "m", "p": 2.75, "v": 5.5}]) if "quota_runs" in sql else Rows()
    monkeypatch.setattr(measure.S, "list_prices", lambda conn: {})
    monkeypatch.setattr(measure.S, "load", lambda: [{"id": "a", "route_provider": "claude-pro", "price_usd_month": 20}])
    monkeypatch.setattr(measure, "_claude_tokens", lambda start: {})
    figure = measure.measure(Conn(), now=NOW)["a"]["models"]["m"]
    assert figure["usd_per_point"] == 2.0 and figure["controlled"]


def test_a_smarter_model_at_the_same_price_wins_and_fallbacks_are_other_plans():
    # the owner's own reasoning, 2026-12-22: Sonnet before Sol at the same price; the fallback carries the volume
    points = [row("sonnet", 46, 44, "claude"), row("opus", 59, 21, "claude"), row("sol", 36, 41, "codex"),
              row("astra", 39, 64, "codex"), row("helium", 40, 48, "google")]
    conf = {"levels": {"L1": {"first": 35, "fallback": 35}},
            "avoid": [{"level": "L1", "model_id": "astra", "variant": "low", "why": "blind test"}]}
    assert [p["model_id"] for p in route_plan.order(points, {}, conf=conf)["L1"]["live"]] == ["sonnet", "helium", "sol"]
    points[-1]["status"] = "unverified"     # never judged: listed to test, not proposed
    assert [p["model_id"] for p in route_plan.order(points, {}, conf=conf)["L1"]["live"]] == ["sonnet", "sol"]


def test_catalogue_ids_split_into_model_and_level():
    assert included.split("gemini-helium-xhigh") == ("gemini-helium", "xhigh")
    assert included.split("gpt-6.3-astra") == ("gpt-6-3-astra", "")


def test_an_included_model_good_only_inside_its_own_plan_is_found_once_not_judged():
    # Gemini Hydrogen, 2026-12-22: far from the overall frontier, first of its own subscription
    base = {"frontier": False, "near": False, "own_frontier": True}
    points = [{**row("hydrogen", 36, 48, "google"), **base, "status": "unverified"},
              {**row("carbon", 50, 5, "google"), **base, "own_frontier": False, "status": "unverified"},
              {**row("neon", 39, 43, "google"), **base, "status": "service"}]
    assert [p["model_id"] for p in included.to_test(points, {}, 35, 10)] == ["hydrogen"]
    assert included.to_test(points, {("google", "hydrogen", "low"): {"answered": 15, "share": 1}}, 35, 10) == []


def test_peaks_keep_only_weeks_that_ran_to_their_end():
    rows = [reading(-9, 40, -8), reading(-8.5, 97, -8), reading(-7, 30, -2), reading(-1, 10, 6)]
    assert plan_advice.peaks(rows, NOW) == [97.0]      # the second was reset early, the third is still running


def test_plan_advice_says_which_plan_to_add_and_waits_when_the_weeks_were_filled_by_older_models():
    points = [{**row("opus", 60, 20, "claude"), "tasks_month": 400}, {**row("astra", 54, 4, "codex"), "tasks_month": 80}]
    conf = {"levels": {"L2": {"first": 50, "fallback": 50}}, "avoid": []}
    plans = {"claude": {"accounts": ["a"], "price": 20, "buy_price": 20, "weeks": [[100, 96]]},
             "codex": {"accounts": ["b"], "price": 20, "buy_price": 20, "weeks": [[10, 20]]}}
    got = plan_advice.advise(points, conf, plans, {"L2": "opus/low"})
    assert (got["claude"]["verdict"], got["codex"]["verdict"]) == ("add", "stop")
    assert plan_advice.advise(points, conf, plans, {"L2": "old/high"})["claude"]["verdict"] == "add_if_still_full"


def test_next_renewal_is_the_monthly_anniversary():
    from datetime import date
    assert plan_advice.next_renewal("2026-09-26", date(2026, 12, 22)) == "2026-12-26"
    assert plan_advice.next_renewal("2026-08-31", date(2027, 2, 1)) == "2027-02-28"
    assert plan_advice.next_renewal(None, date(2027, 2, 1)) is None


def test_an_estimated_quota_never_outranks_a_measured_one_of_the_same_plan():
    neon, helium = row("neon", 38.8, 43, "google"), {**row("helium", 39.9, 48, "google"), "basis": "plan"}
    conf = {"levels": {"L1": {"first": 35, "fallback": 35}}, "avoid": []}
    assert [p["model_id"] for p in route_plan.order([neon, helium], {}, conf=conf)["L1"]["live"]] == ["neon"]
    assert [p["model_id"] for p in route_plan.order([helium], {}, conf=conf)["L1"]["live"]] == ["helium"]


def test_a_model_scored_by_artificial_analysis_is_not_tested_again(monkeypatch):
    from walter_router.analysis import select as sel
    monkeypatch.setattr(sel, "latest_snapshots", lambda conn: {"aa": 1})
    conn = type("C", (), {"execute": lambda self, *a: [{"model_id": "opus", "variant": "low", "score": 58.7}]})()
    assert run.already_judged(conn, ["opus/low@claude-pro", "opus/new@claude-pro"]) == {"opus/low@claude-pro": 58.7}
