"""Raising the tier during a turn (Router docs/PLAN.md lot 4, 23/12/2026): the triggers, what never rises, and the
engine carrying the new tier to the next step, the ceilings, a wake-up turn, a restart and the usage event. Offline."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walter_engine import engine as E  # noqa: E402
from walter_engine import raise_level as R  # noqa: E402
from walter_engine.llm import Answer, LLMError  # noqa: E402
from walter_engine.tools import Exec, Result  # noqa: E402

from test_native_engine import _settings  # noqa: E402

BUDGET = {"max_steps": 80, "max_turn_min": 45, "grace_steps": 3, "grace_min": 5,
          "levels": {"L1": {"checkpoint": 8, "max_steps": 20, "max_turn_min": 10},
                     "L2": {"checkpoint": 14, "max_steps": 36, "max_turn_min": 20},
                     "L3": {"checkpoint": 24, "max_steps": 60, "max_turn_min": 35}},
          "raise": {"errors": 3, "steps": {"L1": 15, "L2": 40}, "heavy_tokens": 150000}}


@pytest.fixture
def engine(tmp_path, monkeypatch):
    eng = E.Engine(_settings(tmp_path, budget=BUDGET))

    async def factor(poste, timeout=5.0):
        return 1.25

    async def nothing(*a, **k):
        return {}
    monkeypatch.setattr(R, "write_factor", factor)
    monkeypatch.setattr(eng, "_reassess", nothing)
    monkeypatch.setattr(eng, "state_event", nothing)
    monkeypatch.setattr(eng, "_live_observe", nothing)
    monkeypatch.setattr(eng.doors, "run_end", nothing)
    yield eng
    asyncio.run(eng.doors.close())
    asyncio.run(eng.llm.close())


def _agent(engine, level="L1", tier_by="decision", cwd="/w"):
    a = engine.create(cwd=cwd, door="web", principal={"kind": "owner", "id": "monsieur"})
    a.plan = {"model_level": level, "effort": level, "level": level, "channel": "owner", "tier_by": tier_by}
    a.last = {"run_id": "r", "channel": "owner", "plan": a.plan, "open": True}
    a.run_id = a.work = "r"
    a.turn_no, a.step_no = 1, 0
    a.session.append("turn/start", {"turn": 1})
    return a


def _play(engine, a, monkeypatch, script, tokens=1000):
    """Run the step loop on a scripted model: one item per step, a list of (tool, result) or the final text."""
    asked, results = [], iter([])

    async def chat(**kw):
        nonlocal results
        asked.append(kw["model"])
        item = script(len(asked))
        if isinstance(item, Exception):
            raise item
        if isinstance(item, str):
            return Answer(text=item, model="m", route="p/m", usage={"prompt_tokens": tokens})
        results = iter([r for _, r in item])
        return Answer(text="", model="m", route="p/m", usage={"prompt_tokens": tokens},
                      tool_calls=[{"id": f"c{len(asked)}-{i}", "name": n, "arguments": "{}"} for i, (n, _) in enumerate(item)])

    async def execute(ag, name, args, **kw):
        r = next(results)
        return r if isinstance(r, Result) else Result(*r)
    monkeypatch.setattr(engine.llm, "chat", chat)
    monkeypatch.setattr(engine, "execute_tool", execute)
    stats = {"steps": 0, "tool_calls": 0, "tool_errors": 0}

    async def go():
        import time
        return await engine._steps(a, 1, a.plan, stats, time.monotonic())
    out = asyncio.run(go())
    raised = [e["data"] for e in a.session.events if e["type"] == "model/raised"]
    return out, asked, raised, stats


BAD, GOOD = [("bash", ("Traceback… ValueError: x", True))], [("bash", ("ok", False))]


# ── the decision alone ──
@pytest.mark.parametrize("level,stats,asked,to", [
    ("L1", {"errors": 2, "steps": 15}, None, None),
    ("L1", {"errors": 3}, None, "L2"), ("L2", {"errors": 3}, None, "L3"),
    ("L1", {"steps": 16}, None, "L2"), ("L2", {"steps": 40}, None, None), ("L2", {"steps": 41}, None, "L3"),
    ("L2", {"steps": 30, "ceiling": True}, None, "L3"),
    ("L1", {"steps": 16, "heavy": True}, None, None), ("L1", {"steps": 16, "heavy": True, "ceiling": True}, None, "L2"),
    ("L1", {}, "trop difficile", "L2"), ("L2", {}, "trop difficile", "L3"),
    ("L3", {"errors": 9, "steps": 99, "ceiling": True}, "encore", None), (None, {"errors": 9}, "x", None)])
def test_one_notch_when_the_work_shows_it(level, stats, asked, to):
    assert R.next_level(level, stats, asked) == to
    assert R.next_level(level, stats, asked, {"enabled": False}) is None


@pytest.mark.parametrize("content,meta,own", [
    ("KeyError: 'x'", {}, True), ("[exit code: 1]", {}, True), ("ligne 503 du fichier : SyntaxError", {}, True),
    ("httpx.ConnectError: All connection attempts failed", {}, False), ("curl: (7) Connection refused", {}, False),
    ("HTTP 503", {}, False), ("status: 429", {}, False), ("tools are starting; try again", {}, False),
    ("refusé par la politique", {"policy": "x"}, False), ("[interrupted]", {"interrupted": True}, False),
    ("trop long", {"timeout": True}, False), ("a\n[interrupted: the cell exceeded 5 s]", {}, False),
    ("a\n[timed out after 120 s — use run_in_background=true]\n[exit code: None]", {}, False)])
def test_a_service_down_or_a_refusal_is_not_an_error_of_the_work(content, meta, own):
    assert R.counts(content, meta) is own


# ── in the engine's loop ──
def test_three_errors_in_a_row_raise_the_next_step_only(engine, monkeypatch):
    a = _agent(engine)
    out, asked, raised, _ = _play(engine, a, monkeypatch, lambda n: BAD if n <= 3 else "fini")
    assert out[0] == "ok" and asked == ["auto"] * 3 + ["general/L2"]
    assert [(r["from"], r["to"], r["why"], r["step"], r["reread_cost"]) for r in raised] == [("L1", "L2", "errors", 4, 1250)]
    assert engine._served(a, 1)["level"] == "L2" and engine._served(a, 1)["tier_by"] == "raised"


def test_a_success_between_errors_starts_the_count_again(engine, monkeypatch):
    a = _agent(engine)
    _, asked, raised, _ = _play(engine, a, monkeypatch, lambda n: "fini" if n == 7 else GOOD if n == 3 else BAD if n < 6 else GOOD)
    assert not raised and set(asked) == {"auto"}


def test_errors_of_a_service_down_do_not_raise(engine, monkeypatch):
    a = _agent(engine)
    down = [("bash", ("httpx.ConnectError: refused", True))]
    _, _, raised, stats = _play(engine, a, monkeypatch, lambda n: down if n <= 6 else "fini")
    assert not raised and stats["tool_errors"] == 6


def test_a_long_turn_rises_instead_of_being_cut_and_gets_the_new_ceilings(engine, monkeypatch):
    a = _agent(engine)
    out, asked, raised, _ = _play(engine, a, monkeypatch, lambda n: GOOD if n < 50 else "fini")
    assert out[0] == "ok" and len(asked) == 50              # L1's own ceiling is 20, L2's 36
    assert [(r["from"], r["to"], r["step"], r["why"]) for r in raised] == [("L1", "L2", 17, "steps"), ("L2", "L3", 36, "steps")]
    assert asked.count("general/L3") == 15


def test_a_heavy_context_waits_for_the_ceiling_and_the_model_is_told_of_a_stronger_sub_agent_once(engine, monkeypatch):
    a = _agent(engine)
    _, _, raised, _ = _play(engine, a, monkeypatch, lambda n: GOOD if n < 22 else "fini", tokens=140_000)
    assert [(r["step"], r["why"]) for r in raised] == [(20, "steps")]
    hints = [e for e in a.session.events if e["type"] == "user/message" and 'level="L2"' in e["data"]["text"]]
    assert len(hints) == 1


def test_the_model_asks_for_it_with_its_reason(engine, monkeypatch):
    a = _agent(engine, "L2")
    tool = engine.registry.tools["raise_level"] if "raise_level" in engine.registry.tools else None
    if tool is None:
        from walter_engine.tools import agents
        agents.register(engine.registry)
        tool = engine.registry.tools["raise_level"]
    ex = Exec(engine=engine, agent=a, call_id="c", name="raise_level", cancel=a.cancel, turn=1, step=1, parent_call=None, via="model")
    res = asyncio.run(tool.run({"reason": "la panne m'échappe"}, ex))
    assert not res.is_error and a.rise["asked"] == "la panne m'échappe"
    _, asked, raised, _ = _play(engine, a, monkeypatch, lambda n: "fini")
    assert asked == ["general/L3"] and raised[0]["reason"] == "la panne m'échappe" and raised[0]["why"] == "asked"
    asyncio.run(tool.run({"reason": "encore"}, ex))         # already at the top
    assert a.rise["asked"] is None


@pytest.mark.parametrize("how", ["chosen", "named", "asked", "pinned"])
def test_what_the_owner_chose_never_changes(engine, monkeypatch, how):
    a = _agent(engine, "L1", tier_by=how)
    a.rise["asked"] = "x"
    _, asked, raised, _ = _play(engine, a, monkeypatch, lambda n: BAD if n <= 5 else "fini")
    assert not raised and set(asked) == {"auto"}


def test_a_pinned_conversation_a_named_poste_and_a_module_s_own_work_do_not_rise(engine):
    a = _agent(engine, "L2")
    a.meta["level"] = "L2"
    assert engine._may_raise(a) == "owner"
    a = _agent(engine)
    a.pick = E.OWNER_PICKS["opus"]
    assert engine._may_raise(a) == "owner"
    a = _agent(engine)
    a.model = "coding/L3"
    assert engine._may_raise(a) == "fixed"
    m = engine.create(cwd="/w", door="command", principal={"kind": "machine", "id": "guardian"})
    m.plan = {"model_level": "L1", "tier_by": "decision"}
    assert engine._may_raise(m) == "fixed"
    assert engine._may_raise(_agent(engine, "L3")) == "top" and engine._may_raise(_agent(engine)) is None


def test_a_provider_failure_is_not_a_raise(engine, monkeypatch):
    a = _agent(engine)
    out, _, raised, _ = _play(engine, a, monkeypatch, lambda n: LLMError(503, "unavailable"))
    assert out[0] == "error" and not raised


def test_the_tier_reached_is_kept_by_a_wake_up_turn_and_a_restart_and_counted_once(engine, monkeypatch):
    a = _agent(engine)
    _play(engine, a, monkeypatch, lambda n: BAD if n <= 3 else "fini")
    engine._track_run(a, "r", 1, carry=a.last)              # what the engine writes when it stops during a turn
    kept = json.loads(Path(engine.runs_file).read_text())[a.key]["last"]["plan"]
    assert kept["model_level"] == "L2" and kept["raised"] is True
    sent = []

    async def emit(type_, subject, payload, dedupe_key=None):
        sent.append(payload)

    async def open_run(ag, body, turn):
        sent.append(body)
        return {"run_id": "r2"}
    monkeypatch.setattr(engine.doors, "emit", emit)
    monkeypatch.setattr(engine, "_open_run", open_run)
    asyncio.run(engine._end_run(a, 1, "ok", {"steps": 4, "tool_calls": 3, "tool_errors": 3}, None))
    assert (sent[0]["level_first"], sent[0]["level_last"], sent[0]["raises"], sent[0]["tier_by"]) == ("L1", "L2", 1, "decision")
    b = engine.create(cwd="/w", door="web", principal={"kind": "owner", "id": "monsieur"})      # after the restart
    b.last = {"run_id": "r", "channel": "owner", "plan": kept, "open": False}
    _, b.plan = asyncio.run(engine._wake(b, 2, "le moteur a redémarré", ["engine-restart"]))
    assert engine._model_for(b) == "general/L2" and sent[1]["routing"]["requested"]["level"] == "L2"


def test_the_next_request_is_sorted_afresh(engine, monkeypatch):
    a = _agent(engine)
    _play(engine, a, monkeypatch, lambda n: BAD if n <= 3 else "fini")
    a.plan = {"model_level": "L1", "effort": "L1", "channel": "owner", "tier_by": "decision"}      # what _intake does
    a.last = {**a.last, "plan": a.plan}
    assert engine._model_for(a) == "auto"


def test_a_sub_agent_rises_from_the_tier_it_really_runs_on(engine, monkeypatch):
    """Context judges a mission L2 and asks it at L1 (SUBTASK_TIER): three errors lead to L2, not straight to L3."""
    a = _agent(engine)
    child = engine.spawn_child(a, description="v", model=None, effort=None)
    child.plan = {"model_level": "L2", "effort": "L2", "channel": "machine", "tier_by": "decision"}
    child.last = {"run_id": "c", "channel": "machine", "plan": child.plan, "open": True}
    child.run_id, child.turn_no, child.step_no = "c", 1, 0
    child.session.append("turn/start", {"turn": 1})
    calls = []

    async def chat(**kw):
        calls.append(kw["model"])
        poste = "general/L1" if kw["model"] == "auto" else kw["model"]
        if len(calls) == 4:
            return Answer(text="fini", model="m", route="p/m", poste=poste)
        return Answer(text="", model="m", route="p/m", poste=poste, tool_calls=[{"id": f"c{len(calls)}", "name": "bash", "arguments": "{}"}])

    async def execute(ag, name, args, **kw):
        return Result("ValueError: x", True)
    monkeypatch.setattr(engine.llm, "chat", chat)
    monkeypatch.setattr(engine, "execute_tool", execute)
    asyncio.run(engine._steps(child, 1, child.plan, {"steps": 0, "tool_calls": 0, "tool_errors": 0}, __import__("time").monotonic()))
    assert calls == ["auto"] * 3 + ["general/L2"]
    assert [(e["data"]["from"], e["data"]["to"]) for e in child.session.events if e["type"] == "model/raised"] == [("L1", "L2")]


def test_a_failed_cell_is_an_error_whatever_it_printed_first(engine, monkeypatch, tmp_path):
    """23/12/2026, live check: three failed cells in a row did not raise, they were recorded as successes. Real kernel."""
    from walter_engine.tools.python import PythonHost
    a = _agent(engine, cwd=str(tmp_path))
    host = PythonHost(engine, engine.s)
    monkeypatch.setattr(host, "mode_for", lambda ag: "full")

    async def go():
        out = []
        for i, code in enumerate(("raise ValueError('x')", "print('avant')\nraise KeyError('y')", "print('[interrupted ? non')", "1+1")):
            ex = Exec(engine=engine, agent=a, call_id=f"c{i}", name="python", cancel=a.cancel, turn=1, step=1, parent_call=None, via="model")
            out.append(await host.run({"code": code}, ex))
        await host.stop_all("test")
        return out
    res = asyncio.run(go())
    assert [r.is_error for r in res] == [True, True, False, False]
    assert R.counts(res[1].content, res[1].meta) and "avant" in res[1].content


def test_no_raise_at_the_general_ceiling_which_a_stronger_tier_does_not_move(engine, monkeypatch):
    """23/12/2026, found by Walter itself: at step 80 a raise paid for the whole context again, only to conclude."""
    a = _agent(engine, "L2")
    a.plan["effort"] = "L4"                      # no level L4 here: the general ceilings, 80 steps whatever the tier
    c = engine._ceilings(a.plan)
    a.rise["weight"]["L3"] = 1.25
    a.session.append("assistant/message", {"text": "", "usage": {"prompt_tokens": 140_000}})
    assert not asyncio.run(engine._raise(a, 1, c["max_steps"], c)) and a.plan["model_level"] == "L2"


def test_back_to_auto_gives_the_choice_back_to_the_system(engine):
    a = _agent(engine, "L1", tier_by="named")
    assert engine._may_raise(a) == "owner"
    a.plan["tier_asked"] = "auto"
    assert engine._may_raise(a) is None
