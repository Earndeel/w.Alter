"""A sub-agent follows Decision's L1/L2/L3 on its own mission (06/12/2026): a light one keeps the general tier.
22/12/2026 (Monsieur): the specialities run on his subscriptions and serve from L2; coding still waits for L3.
23/12/2026 (Router docs/PLAN.md lot 5): the delegating model may name the tier itself, above or below its own."""
import asyncio
from types import SimpleNamespace

import pytest

from walter_engine.engine import Engine
from walter_engine.tools import agents


def model_for(model, level, parent="p1", asked=None):
    eng = SimpleNamespace(s=SimpleNamespace(model="auto"))
    a = SimpleNamespace(model=model, pick=None, parent_sid=parent, asked_level=asked,
                        last={"plan": {"model_level": level}} if level else {})
    return Engine._model_for(eng, a)


def test_coding_serves_only_an_l3_mission():
    assert model_for("coding", "L1") == "auto" and model_for("coding", "L2") == "auto"
    assert model_for("coding", "L3") == "coding"
    assert model_for("coding", None) == "coding"          # no plan (preflight degraded): what the parent named


def test_a_speciality_serves_from_l2():
    assert model_for("medical", "L1") == "auto"
    assert model_for("medical", "L2") == "medical" and model_for("frontend", "L3") == "frontend"


def test_default_and_main_engine_unchanged():
    assert model_for(None, "L3") == "auto"
    assert model_for("coding", "L1", parent=None) == "coding"   # the main session's own choice is not touched
    assert model_for("coding/L3", "L1") == "coding/L3"          # an exact tier asked stays exact


def test_tool_names_the_specialities():
    reg = SimpleNamespace(tools={}, add=lambda t: reg.tools.__setitem__(t.name, t))
    agents.register(reg)
    text = reg.tools["subagent"].description
    assert all(t in text for t in ("medical", "legal", "frontend", "Omit model for anything else"))


# ── lot 5: the tier asked by the parent ──

def test_the_tier_asked_is_served_whatever_decision_judged():
    assert model_for(None, "L1", asked="L3") == "general/L3"
    assert model_for(None, "L3", asked="L1") == "general/L1"
    assert model_for(None, None, asked="L2") == "general/L2"           # no plan (preflight degraded)
    assert model_for("general", "L3", asked="L1") == "general/L1"


def test_a_speciality_with_a_tier():
    assert model_for("medical", "L1", asked="L3") == "medical/L3"      # its own model, though the mission reads light
    assert model_for("medical", "L3", asked="L1") == "general/L1"      # asked light: the general tier, as when judged light
    assert model_for("coding", "L1", asked="L3") == "coding/L3"
    assert model_for("coding", "L3", asked="L2") == "general/L2"       # coding serves L3 missions only
    assert model_for("coding", "L2") == "auto"                         # without a tier: unchanged


@pytest.fixture
def engine(tmp_path, monkeypatch):
    from walter_engine import engine as E
    from test_native_engine import _settings
    eng = E.Engine(_settings(tmp_path))

    async def postes():
        return {"general", "coding", "medical"}
    monkeypatch.setattr(eng.llm, "postes", postes)
    yield eng
    asyncio.run(eng.doors.close())
    asyncio.run(eng.llm.close())


def _delegate(eng, monkeypatch, parent, **args):
    """The tool as the model calls it; returns (result, the children it started)."""
    started = []

    async def run_child(child, prompt, cancel=None):
        started.append(child)
        return {"status": "ok", "text": "fait", "reason": None, "tools": 0}
    monkeypatch.setattr(eng, "run_child", run_child)
    ex = SimpleNamespace(engine=eng, agent=parent, cancel=None)
    res = asyncio.run(agents.subagent({"description": "essai", "prompt": "mission complète", **args}, ex))
    return res, started


def _parent(eng, level="L1"):
    a = eng.create(cwd="/w", door="web", principal={"kind": "owner", "id": "monsieur"})
    a.plan = {"model_level": level, "channel": "owner", "tier_by": "decision"}
    return a


def test_parent_asks_above_or_below_itself(engine, monkeypatch):
    for mine, asked in (("L1", "L3"), ("L3", "L1")):
        p = _parent(engine, mine)
        res, (child,) = _delegate(engine, monkeypatch, p, level=asked)
        assert not res.is_error and engine._model_for(child) == f"general/{asked}"
        assert p.plan["model_level"] == mine                           # the parent keeps its own


def test_a_child_never_gets_more_than_its_parent(engine, monkeypatch):
    p = _parent(engine)
    _, (child,) = _delegate(engine, monkeypatch, p, level="L3")
    assert child.principal == p.principal and child.door == p.door and child.depth == p.depth + 1
    assert child.channel() == "machine" and not child.meta.get("level")   # not a tier pinned by Monsieur
    child.depth = engine.s.max_depth                                   # a stronger one delegates no deeper
    res, started = _delegate(engine, monkeypatch, child, level="L3")
    assert res.is_error and not started


def test_general_slash_tier_is_the_same_request(engine, monkeypatch):
    _, (child,) = _delegate(engine, monkeypatch, _parent(engine), model="general/L3")
    assert child.asked_level == "L3" and not child.model and engine._model_for(child) == "general/L3"


def test_the_tier_asked_survives_a_restart(engine, monkeypatch):
    from walter_engine.engine import Agent
    _, (child,) = _delegate(engine, monkeypatch, _parent(engine), level="L3")
    assert engine._model_for(Agent(engine, child.session)) == "general/L3"


def test_a_wrong_tier_is_refused(engine, monkeypatch):
    for bad in ({"level": "L4"}, {"level": "L1", "model": "coding/L3"}):
        res, started = _delegate(engine, monkeypatch, _parent(engine), **bad)
        assert res.is_error and not started and "L1" in res.content


def test_the_plan_of_a_child_carries_the_tier_asked(engine, monkeypatch):
    _, (child,) = _delegate(engine, monkeypatch, _parent(engine), level="L3")
    plan = engine._delegated(child, {"model_level": "L1", "effort": "L1", "channel": "machine", "tier_by": "decision"})
    assert (plan["model_level"], plan["effort"], plan["tier_by"]) == ("L3", "L3", "delegated")
    assert engine._delegated(child, None)["model_level"] == "L3"
    plain = {"model_level": "L1"}
    assert engine._delegated(_parent(engine), plain) is plain and plain == {"model_level": "L1"}


def test_a_child_given_a_tier_may_still_rise_a_speciality_not(engine, monkeypatch):
    p = _parent(engine)
    _, (light,) = _delegate(engine, monkeypatch, p, level="L1")
    light.plan = engine._delegated(light, {"model_level": "L2", "channel": "machine"})
    assert engine._may_raise(light) is None and engine._tier(light) == "L1"
    _, (doctor,) = _delegate(engine, monkeypatch, p, model="medical", level="L3")
    doctor.plan = engine._delegated(doctor, {"model_level": "L2", "channel": "machine"})
    assert engine._may_raise(doctor) == "fixed"


def test_siblings_share_the_start_of_their_context(engine, monkeypatch):
    engine.s.system_order, engine.s.system_blocks = "socle_first", True
    p = _parent(engine)
    kids = [_delegate(engine, monkeypatch, p, level="L1", prompt=f"mission {i}")[1][0] for i in range(3)]
    for k in kids:
        engine._system(k)
        k._sys_parts = [("soul", "S"), ("walter_doc", "D"), *[x for x in k._sys_parts if x[0] in ("environment", "journal_line")]]
    monkeypatch.setattr(engine, "_system", lambda a: "")
    first = [engine._system_content(k)[0] for k in kids]
    assert first[0] == first[1] == first[2] and first[0]["cache_control"]
    assert len({engine._system_content(k)[-1]["text"] for k in kids}) == 3   # what is their own comes after


def test_the_tool_says_when_to_delegate_and_at_which_tier():
    reg = SimpleNamespace(tools={}, add=lambda t: reg.tools.__setitem__(t.name, t))
    agents.register(reg)
    t = reg.tools["subagent"]
    assert t.parameters["properties"]["level"]["enum"] == ["L1", "L2", "L3"]
    assert all(x in t.description for x in ("one or two actions", "check", "level"))


def _together(engine, monkeypatch, shared, kids, slow=0.05):
    """The first call of several sub-agents at the same time: (start, end) of each, in order."""
    import time
    from walter_engine import raise_level as R
    from walter_engine.llm import Answer
    spans = []

    async def card(poste, timeout=5.0):
        return {"cache": {"shared_prefix": shared}}

    async def chat(**kw):
        t = time.monotonic()
        await asyncio.sleep(slow)
        spans.append((t, time.monotonic()))
        return Answer(text="ok", model="m", route="p/m", usage={})
    monkeypatch.setattr(R, "card", card)
    monkeypatch.setattr(engine.llm, "chat", chat)

    async def go():
        await asyncio.gather(*(engine._call_model(k, [], None) for k in kids))
    asyncio.run(go())
    return sorted(spans)


def test_siblings_wait_for_the_first_to_write_the_shared_start(engine, monkeypatch):
    p = _parent(engine)
    kids = [_delegate(engine, monkeypatch, p, level="L1")[1][0] for _ in range(3)]
    first, second, third = _together(engine, monkeypatch, "marker", kids)
    assert second[0] >= first[1] and third[0] >= first[1]              # after the first answer began…
    assert third[0] < second[1]                                        # …then together
    assert not engine._warming


def test_no_wait_when_the_card_shares_nothing_or_on_another_tier(engine, monkeypatch):
    p = _parent(engine)
    kids = [_delegate(engine, monkeypatch, p, level="L1")[1][0] for _ in range(2)]
    first, second = _together(engine, monkeypatch, "anchor", kids)
    assert second[0] < first[1]
    mixed = [_delegate(engine, monkeypatch, p, level=x)[1][0] for x in ("L1", "L3")]
    first, second = _together(engine, monkeypatch, "marker", mixed)
    assert second[0] < first[1]


def test_a_failed_first_call_frees_its_siblings(engine, monkeypatch):
    from walter_engine import raise_level as R
    from walter_engine.llm import Answer, LLMError
    p, n = _parent(engine), []
    kids = [_delegate(engine, monkeypatch, p, level="L1")[1][0] for _ in range(2)]

    async def card(poste, timeout=5.0):
        return {"cache": {"shared_prefix": "marker"}}

    async def chat(**kw):
        n.append(1)
        if len(n) == 1:
            raise LLMError("http", 503, "")
        return Answer(text="ok", model="m", route="p/m", usage={})
    monkeypatch.setattr(R, "card", card)
    monkeypatch.setattr(engine.llm, "chat", chat)

    async def go():
        return await asyncio.wait_for(asyncio.gather(*(engine._call_model(k, [], None) for k in kids),
                                                     return_exceptions=True), 2)
    out = asyncio.run(go())
    assert isinstance(out[0], LLMError) and out[1].text == "ok" and not engine._warming


def test_a_stopped_turn_is_not_started_again_by_its_own_sub_agent(engine, monkeypatch):
    """23/12/2026: Stop interrupted the background sub-agent too, whose « cancelled » woke the parent, which relaunched it."""
    p, told = _parent(engine), []
    monkeypatch.setattr(engine, "notice", lambda a, text, kind, origin=None: told.append(kind))

    async def nothing(*a, **k):
        return {}
    monkeypatch.setattr(engine, "state_event", nothing)

    async def run_child(child, prompt, cancel=None):
        child.task = asyncio.current_task()
        await child.cancel.wait()
        return {"status": "cancelled", "text": "", "reason": "aborted", "tools": 0}
    monkeypatch.setattr(engine, "run_child", run_child)

    async def go(stop):
        p.task = asyncio.ensure_future(asyncio.sleep(30))
        p.cancel.clear()
        ex = SimpleNamespace(engine=engine, agent=p, cancel=None)
        r = await agents.subagent({"description": "essai", "prompt": "m", "level": "L1", "run_in_background": True}, ex)
        await asyncio.sleep(0.02)
        stop(engine.agents[r.value["agent_id"]])
        await asyncio.sleep(0.05)
        p.task.cancel()
    asyncio.run(go(lambda child: engine.interrupt(p, "owner")))
    assert told == []
    asyncio.run(go(lambda child: engine.interrupt(child, "alone")))      # the sub-agent alone: its parent is told
    assert told == ["subagent-settled"]


def test_sub_agents_prepare_their_context_one_at_a_time_the_owner_never_waits(engine, monkeypatch):
    """23/12/2026 (guardian-context): 3 preflights or more in the same second were all degraded, 1 or 2 almost never."""
    p, now, seen = _parent(engine), [0, 0], []
    kids = [_delegate(engine, monkeypatch, p, level="L1")[1][0] for _ in range(4)]

    async def preflight(body, timeout_s=8.0):
        machine = body.get("channel") == "machine"
        now[machine] += 1
        seen.append((machine, now[1]))
        await asyncio.sleep(0.03)
        now[machine] -= 1
        return {"plan": {"level": "L1", "model_profile": {"level": "L1"}, "decision": {}}, "text": ""}

    async def nothing(*a, **k):
        return {}
    monkeypatch.setattr(engine.doors, "preflight", preflight)
    monkeypatch.setattr(engine.doors, "run_start", nothing)
    monkeypatch.setattr(engine.doors, "skills", nothing)
    order = []

    async def go(a):
        await engine._intake(a, 1, "vérifie ce point", None)
        order.append(a)
    async def main():
        jobs = [asyncio.ensure_future(go(k)) for k in kids]
        await asyncio.sleep(0.005)
        await asyncio.gather(go(p), *jobs)
    asyncio.run(main())
    assert max(n for m, n in seen if m) == 1 and len(seen) == 5
    assert order.index(p) <= 1                                          # his message did not queue behind them
