"""Lot 1 (docs/PLAN.md): works read from the bus, and the usage table. The database part runs in a rolled-back transaction."""
import uuid
from datetime import datetime, timezone

import pytest

from walter_router.analysis import real_usage
from walter_router.plan import work

NOW = datetime(2026, 12, 22, 10, tzinfo=timezone.utc)


def uid():
    return str(uuid.uuid4())


def ev(i, root, run=None, **kw):
    return {"id": i, "at": NOW, "payload": {"run_id": run or root, "root_run_id": root, "depth": 0, "channel": "owner",
                                           "level_first": "L2", "level_last": "L2", "outcome": "ok", "steps": 4, **kw}}


@pytest.fixture
def conn():
    from walter_router.store import db
    with db.connect() as c:
        yield c
        c.rollback()


def row(conn, root):
    return conn.execute("select * from models.work_results where root_run_id = %s", (root,)).fetchone()


def test_an_event_read_twice_is_one_work_and_a_wake_turn_continues_it(conn):
    root, big = uid(), 10**15
    assert work.record(conn, ev(big, root)) and not work.record(conn, ev(big, root))
    assert row(conn, root)["steps"] == 4
    assert work.record(conn, ev(big + 1, root, run=uid(), steps=3, level_last="L3", raises=1))
    r = row(conn, root)
    assert (r["steps"], r["level_first"], r["level_last"], r["raises"]) == (7, "L2", "L3", 1)


def test_a_sub_agent_is_not_a_work_and_an_old_event_is_left_out(conn):
    root = uid()
    assert not work.record(conn, ev(10**15, root, run=uid(), depth=1)) and row(conn, root) is None
    assert not work.record(conn, {"id": 1, "at": NOW, "payload": {"run_id": uid(), "outcome": "ok"}})


def test_an_answer_redone_or_corrected_is_not_a_success(conn):
    first, second, third = uid(), uid(), uid()
    work.record(conn, ev(10**15, first))
    assert work.verdict(row(conn, first)) == "ok"
    work.record(conn, ev(10**15 + 1, second, redoes=first))
    work.record(conn, ev(10**15 + 2, third, corrects=second))
    assert [work.verdict(row(conn, x)) for x in (first, second, third)] == ["failed", "failed", "ok"]


def test_a_cancelled_turn_and_a_provider_outage_say_nothing_of_the_model():
    base = {"redone": False, "corrected": False, "why": None}
    assert work.verdict({**base, "outcome": "cancelled"}) == "open"
    assert work.verdict({**base, "outcome": "failed", "why": "http"}) == "unserved"
    assert work.verdict({**base, "outcome": "failed", "why": "budget"}) == "failed"
    assert work.verdict({**base, "outcome": "unknown"}) == "open"


def w(root, **kw):
    return {"root_run_id": root, "outcome": "ok", "why": None, "redone": False, "corrected": False, "raises": 0,
            "subagents": 0, "level_first": "L3", "chosen": False, **kw}


def c(root, model, reasoning, provider, run=None, **kw):
    return {"root_run_id": root, "run_id": run or root, "task": "general/L3", "model_id": model, "reasoning": reasoning,
            "provider": provider, "ok": True, "usage": {"in": 100, "cached": 50, "out": 10}, "seconds": 2, **kw}


def test_a_work_counts_its_sub_agents_in_one_line_under_its_main_model():
    calls = [c("a", "opus", "high", "claude-pro"), c("a", "opus", "high", "claude-pro"),
             c("a", "astra", "low", "codex", run="x"), c("a", "astra", "low", "codex", run="y"),
             c("a", "small", "low", "codex", task="summarization")]
    out = real_usage.summarise([w("a", subagents=2)], calls, lambda k: {"opus": 1.0, "astra": 0.25, "small": 0}[k["model_id"]])
    assert len(out) == 1
    r = out[0]
    assert (r["model_id"], r["reasoning"], r["works"], r["subagents"], r["points_per_success"]) == ("opus", "high", 1, 2, 2.5)
    assert r["cache"] == 0.5 and r["enough"] is False


def test_levels_of_one_model_stay_apart_and_an_unmeasured_model_says_so():
    out = real_usage.summarise([w("a"), w("b")], [c("a", "opus", "low", "claude-pro"), c("b", "opus", None, "claude-pro")],
                               lambda k: None)
    assert {r["reasoning"] for r in out} == {"low", None} and all(r["points_per_success"] is None for r in out)
    assert "non mesuré" in real_usage.text(out)


def test_enough_needs_twenty_finished_works_failures_included():
    works = [w(str(i), outcome="ok" if i < 15 else "failed") for i in range(20)] + [w("z", outcome="cancelled")]
    out = real_usage.summarise(works, [c(x["root_run_id"], "opus", "high", "claude-pro") for x in works], lambda k: 1.0)
    assert out[0]["enough"] and out[0]["success"] == 0.75 and out[0]["open"] == 1


def test_points_of_a_call_leave_cache_reads_out():
    measured = {"s": {"provider": "claude-pro", "models": {"opus": {"usd_per_point": 2.0}}, "plan": None}}
    prices = {"opus": {"input": 5.0, "cache_write": 6.25, "output": 25.0}}
    call = c("a", "opus", "high", "claude-pro", usage={"in": 1_200_000, "cached": 900_000, "cache_write": 200_000, "out": 100_000})
    assert real_usage.call_points(call, measured, prices) == pytest.approx((0.5 + 1.25 + 2.5) / 2)
    assert real_usage.call_points({**call, "provider": "kie"}, measured, prices) is None


def test_the_report_reuses_a_measurement_of_the_hour_and_never_an_old_one(tmp_path, monkeypatch):
    import os
    import time

    from walter_router.plan import measure
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    asked = []
    monkeypatch.setattr(measure, "measure", lambda conn: asked.append(1) or {"openai-plus": {"provider": "codex", "models": {}}})
    assert measure.recent(None) == measure.recent(None) and len(asked) == 1
    path = tmp_path / "walter-router" / "measure.json"
    os.utime(path, (time.time() - 3700,) * 2)
    measure.recent(None)
    path.write_text("{ cut")
    assert measure.recent(None)["openai-plus"]["provider"] == "codex" and len(asked) == 3
