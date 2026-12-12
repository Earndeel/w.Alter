"""A sub-agent follows Decision's L1/L2/L3 on its own mission (06/12/2026): a specialist poste only for L3."""
from types import SimpleNamespace

from walter_engine.engine import Engine
from walter_engine.tools import agents


def model_for(model, level, parent="p1"):
    eng = SimpleNamespace(s=SimpleNamespace(model="auto"))
    a = SimpleNamespace(model=model, parent_sid=parent, last={"plan": {"model_level": level}} if level else {})
    return Engine._model_for(eng, a)


def test_specialist_poste_serves_only_an_l3_mission():
    assert model_for("coding", "L1") == "auto" and model_for("coding", "L2") == "auto"
    assert model_for("coding", "L3") == "coding"
    assert model_for("coding", None) == "coding"          # no plan (preflight degraded): what the parent named


def test_default_and_main_engine_unchanged():
    assert model_for(None, "L3") == "auto"
    assert model_for("coding", "L1", parent=None) == "coding"   # the main session's own choice is not touched
    assert model_for("coding/L3", "L1") == "coding/L3"          # an exact tier asked stays exact


def test_tool_says_omit_model_as_a_rule():
    reg = SimpleNamespace(tools={}, add=lambda t: reg.tools.__setitem__(t.name, t))
    agents.register(reg)
    assert "Omit model as a rule" in reg.tools["subagent"].description
