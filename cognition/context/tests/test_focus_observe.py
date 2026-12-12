"""The message's elements at their own depth (06/12/2026, observation only): walter_context.focus."""
import json
import sys
import types
from pathlib import Path

from walter_context import focus as F


def sp(*texts):
    return {"spans": [{"text": t, "found": 0.9} for t in texts]}


def fake_memory(monkeypatch, table):
    mod = types.ModuleType("walter_memory.understanding")
    mod.owner_aspect = lambda text: table.get(text)
    monkeypatch.setitem(sys.modules, "walter_memory.understanding", mod)


def test_each_element_its_own_depth_ceiling_and_exclusion(monkeypatch):
    fake_memory(monkeypatch, {
        "ma carrière": {"key": "entity:owner/parcours professionnel", "status": "certain", "candidates": []},
        "mes finances": {"key": "entity:owner/situation financière", "status": "certain", "candidates": []},
        "ma santé": {"key": "entity:owner/santé", "status": "certain", "candidates": []}})
    msg = "Parle-moi de ma carrière en profondeur, de mes finances en gros, sans parler de ma santé."
    sig = {"context.focus": sp("ma carrière", "mes finances", "ma santé"), "context.focus_deep": sp("ma carrière"),
           "context.exclude": sp("ma santé")}
    out = F.elements(sig, msg, {"level": "L4", "domains": ["profile"]})
    by = {e["text"]: e for e in out["elements"]}
    assert set(by) == {"ma carrière", "mes finances"}                  # excluded by him: not an element
    assert by["ma carrière"]["depth"] == "details" and by["mes finances"]["depth"] == "overview"
    assert by["ma carrière"]["nature"] == "dimension" and by["ma carrière"]["ref"].endswith("parcours professionnel")
    assert [x["text"] for x in out["excluded_by_owner"]] == ["ma santé"]
    assert "not chosen ≠ forbidden" in out["open"]
    low = F.elements(sig, msg, {"level": "L2"})                          # the level is the ceiling of the whole
    assert {e["served"] for e in low["elements"]} == {"overview"}
    assert not any("served_if_exact_kept" in e for e in low["elements"])


def test_a_word_for_word_element_keeps_its_originals_under_a_low_level_in_the_comparison(monkeypatch):
    fake_memory(monkeypatch, {})
    msg = "Cite le message exact de Hani sur Sagora."
    plan = {"level": "L1", "entities": [{"ref": "Hani", "entity_id": "e1", "status": "certain", "type": "person",
                                         "name": "Hani"}]}
    out = F.elements({"context.focus": sp("Hani", "Sagora"), "context.focus_exact": sp("message exact de Hani")}, msg, plan)
    by = {e["text"]: e for e in out["elements"]}
    assert by["Hani"]["served"] == "index"                   # today's rule: capped by L1
    assert by["Hani"]["served_if_exact_kept"] == "sources"   # compared: its originals only
    assert "served_if_exact_kept" not in by["Sagora"]                          # the rest keeps the ceiling


def test_entities_dates_and_spans_not_in_the_message(monkeypatch):
    fake_memory(monkeypatch, {})
    msg = "Que disait Hani sur mes études entre 2014 et 2021 ? Cite le message exact de Hani."
    plan = {"level": "L4", "entities": [{"ref": "Hani", "entity_id": "e1", "status": "certain", "type": "person",
                                         "name": "Hani"}],
            "observations": {"dates": [{"text": "entre 2014 et 2021", "date": "2014-01-01", "end": "2021-12-31"}]}}
    sig = {"context.focus": sp("Hani", "mes études entre 2014 et 2021", "invented elsewhere"),
           "context.focus_exact": sp("message exact de Hani")}
    out = F.elements(sig, msg, plan)
    by = {e["text"]: e for e in out["elements"]}
    assert "invented elsewhere" not in by                                 # a passage the message does not hold
    assert by["Hani"]["nature"] == "person" and by["Hani"]["ref"] == "e1" and by["Hani"]["depth"] == "sources"
    h = by["mes études entre 2014 et 2021"]["horizon"]
    assert (h["since"], h["until"], h["from"]) == ("2014-01-01", "2022-01-01", "element")


def test_observe_writes_a_private_line_and_never_raises(monkeypatch, tmp_path):
    fake_memory(monkeypatch, {})
    monkeypatch.setattr(F, "_FOLDER", [tmp_path])
    row = F.observe({"context.focus": sp("Sagora")}, "Où en est Sagora ?", {"level": "L3"}, "t1", "s1")
    assert row["elements"][0]["text"] == "Sagora"
    line = json.loads(next(tmp_path.glob("observe-*.jsonl")).read_text().splitlines()[0])
    assert line["turn_id"] == "t1" and oct(next(tmp_path.glob("observe-*.jsonl")).stat().st_mode)[-3:] == "600"
    bad = F.observe(None, "x", {}, "t2", None)                             # broken input: said, not raised
    assert "error" in bad


def test_manifest_declares_the_four_readings():
    d = json.loads((Path(__file__).resolve().parents[1] / "manifest" / "decisions.json").read_text())["signals"]
    for k in ("focus", "focus_deep", "focus_exact", "exclude"):
        assert d[k]["layer"] == "observation" and d[k]["question"]["type"] == "spans"


def test_bare_noun_after_a_possessive_and_years_alone(monkeypatch):
    fake_memory(monkeypatch, {"carrière": {"key": "entity:owner/parcours professionnel", "status": "certain",
                                           "candidates": []}})
    msg = "Retrace ma carrière entre 2014 et 2021."
    out = F.elements({"context.focus": sp("carrière", "2014 et 2021")}, msg, {"level": "L4"})
    by = {e["text"]: e for e in out["elements"]}
    assert by["carrière"]["nature"] == "dimension"                       # « ma » is just before it in the message
    assert by["2014 et 2021"]["nature"] == "period" and by["2014 et 2021"]["ref"] == "2014-01-01"
    assert F.nature("2000 €", {}, "moins de 2000 €")["nature"] == "sphere"   # an amount is not a period
