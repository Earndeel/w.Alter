"""What the reader is told about certainty (lot 1, 23/12/2026): nothing when off, nothing more when sure, else the doubt
and its reason. Test database, invented people."""
import json
from datetime import date

import pytest

from test_certainty_sources import BOOK, contradict, entry, fact, person, shipped_vocabulary  # noqa: F401
from walter_memory import certainty, organic, properties, understanding
from walter_memory.db import connection

PROPS = {"naissance": [entry("1990-03-21", BOOK)], "anniversaire": [entry("03-21", BOOK, status="contested"),
                                                                    entry("03-06", "x", status="contested")],
         "metier": [entry("boulangère", "x", stated_at="2019-01-01T00:00:00+00:00")]}


@pytest.fixture
def switch(monkeypatch):
    base = organic.settings()

    def to(value):
        monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": {"certainty": value}})
    return to


def shown(props, **kw):
    with connection() as c:
        return properties.lines(certainty.annotate(c, props), cloud=False, **kw)


def test_off_changes_nothing(switch):
    switch("off")
    assert shown(PROPS) == properties.lines(PROPS, cloud=False)
    assert certainty.annotate(None, PROPS) is PROPS


def test_shipped_setting_is_off():
    assert organic.DEFAULTS["kardex"]["certainty"] == "off"


def test_a_weak_value_is_shown_only_when_asked_for(switch):
    switch("on")
    assert not any("boulangère" in l for l in shown(PROPS))
    asked = shown(PROPS, keys=["metier"])
    assert len(asked) == 1 and "boulangère" in asked[0] and "incertain" in asked[0]


def test_a_contradicted_value_comes_with_the_other_version_and_its_source(switch):
    switch("on")
    line = next(l for l in shown(PROPS, keys=["anniversaire"]) if "anniversaire" in l)
    assert line.index("03-21") < line.index("03-06") and BOOK in line and "autre version" in line


def test_age_comes_from_the_birth_date_and_carries_its_doubt(switch):
    switch("on")
    t = date.today()
    age = t.year - 1990 - ((t.month, t.day) < (3, 21))
    line = next(l for l in shown(PROPS, keys=["naissance"]) if "naissance" in l)
    assert f"{age} ans" in line and "à confirmer" in line
    sure = shown({"naissance": [entry("1990-03-21", BOOK)]})[0]
    assert f"{age} ans" in sure and "confirmer" not in sure


def test_no_age_for_someone_who_died_or_for_a_year_alone(switch):
    switch("on")
    assert not any(" ans" in l for l in shown({"naissance": [entry("1920-03-21", BOOK)], "deces": [entry("1999-01-02", BOOK)]}))
    assert not any(" ans" in l for l in shown({"naissance": [entry("1990", BOOK)]}))


def _view(monkeypatch, points, etype="person"):
    from datetime import datetime, timezone
    monkeypatch.setattr(understanding, "current", lambda c, k: {
        "points": points, "cls": "cloud_allowed", "at": datetime.now(timezone.utc), "evidence": 3, "stale": False,
        "open_questions": [], "title": "Léa", "kind": etype})


def test_a_point_says_its_doubt_once(switch, monkeypatch):
    lea, marc = person(), person("Marc")
    a, b = fact(lea, lea, "Léa nage"), fact(lea, marc, "Léa court")
    _view(monkeypatch, [{"text": "Elle nage", "kind": "fait", "items": [a]}, {"text": "Elle court", "kind": "fait", "items": [b]}])
    for value, n in (("off", 0), ("on", 1)):
        switch(value)
        with connection() as c:
            served = understanding.served_understanding(c, f"entity:{lea}", "Léa", 900)["text"]
            block = json.dumps(understanding._analysis(c, lea, "Léa"), ensure_ascii=False)
        assert served.count("à confirmer") == n and block.count("à confirmer") == n


def test_a_project_is_left_as_it_was(switch, monkeypatch):
    lea, marc = person(), person("Marc")
    b = fact(lea, marc, "Léa court")
    _view(monkeypatch, [{"text": "Le site est en ligne", "kind": "fait", "items": [b]}], etype="project")
    switch("on")
    with connection() as c:
        assert "à confirmer" not in understanding.served_understanding(c, f"entity:{lea}", "le site", 900)["text"]
