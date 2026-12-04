"""28/11/2026 (Monsieur): a consigne of a stopped project is suspended (kept as history, never applied), a durable
personal preference is not universal, and a rule applies because the message is about its scope — never because its
wording resembles the message. Plus: no day view without content, and a message the conversation already answered is
not presented as still to do."""
import json
import uuid
from datetime import datetime, timedelta, timezone

from walter_memory import nature, periods, projection, working
from walter_memory.db import connection


def test_universal_is_for_walters_behaviour_only():
    assert nature.door("preference", "universal", channel="contact")[1] == "domain"
    assert nature.door("opinion", "universal", channel="owner", privacy_class="local_only")[1] == "domain"
    assert nature.door("preference", "universal", channel="owner", privacy_class="cloud_allowed")[1] == "universal"
    assert nature.door("instruction", "universal", channel="owner", privacy_class="local_only")[1] == "universal"
    assert "jamais universel" in nature.REACHES["universal"][2]          # the extraction prompt reads this text


def test_a_rule_applies_by_its_scope_not_by_its_wording():
    proj = {"reach": "project", "reach_on": "Webtop"}
    assert not nature.applicable(proj, "je cherche un matelas", sim=0.9, threshold=0.35)
    assert nature.applicable(proj, "relance le webtop", sim=0.0, threshold=0.35)
    dom = {"reach": "domain", "reach_on": "le nouveau GTA"}
    assert not nature.applicable(dom, "je cherche un nouveau matelas", sim=0.9, threshold=0.35, scope_sim=0.27)
    assert nature.applicable(dom, "mes réglages dans GTA", scope_sim=0.1) is False   # one word of two
    assert nature.applicable(dom, "j'ai repris le nouveau GTA", scope_sim=0.1)
    sit = {"reach": "situation", "reach_on": "lorsque Monsieur demande de vérifier une conversation"}
    assert nature.scope_words(sit["reach_on"]) == "vérifier une conversation"
    assert nature.applicable(sit, "vérifie ma conversation avec Paul", scope_sim=0.44)
    assert not nature.applicable(sit, "je cherche un matelas", scope_sim=0.30)
    person = {"reach": "person", "reach_on": "Alina"}
    assert not nature.applicable(person, "je cherche un matelas", scope_sim=0.9)   # a first name is not embedded
    assert nature.applicable(person, "réponds à Alina", scope_sim=0.0)


def test_a_sub_project_takes_its_parents_place_in_the_catalogue():
    cat = {"project:hermes": {"parent": None}, "project:webtop": {"parent": None}}
    assert projection.home("Hermes cmux", cat) == "project:hermes"
    assert projection.home("Webtop", cat) == "project:webtop"
    assert projection.home("matelas", cat) is None


def test_a_consigne_of_a_stopped_project_is_suspended_not_applied(monkeypatch):
    tag = uuid.uuid4().hex[:8]
    name = f"Projet{tag}"
    with connection() as conn:
        item = conn.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, privacy_class,
                                   stage, epistemic, scope, attributes, source_refs, valid_from)
                               values ('constraint', %s, 'derived', 'l3.extract', 'g1', 'cloud_allowed', 'stated',
                                       'stated_owner', 'durable', %s, '{}'::jsonb, now()) returning item_id::text id""",
                            (f"Monsieur veut que {name} redémarre la nuit.",
                             json.dumps({"act": "instruction", "reach": "project", "reach_on": name}))).fetchone()["id"]
    try:
        state = {"status": "arrêté"}
        monkeypatch.setattr(projection, "catalog", lambda conn=None: {})
        monkeypatch.setattr(projection, "lifecycle", lambda on, conn=None, cat=None:
                            {"key": f"project:{on.lower()}", "status": state["status"]} if on == name else None)
        r = working._applicable_rules(f"où en est {name} ?", audience="cloud_model", budget=4000, exclude=set(),
                                      limit=200, exclude_universal=True)
        assert item not in r["consignes"] and item in r["preferences"]["ids"]
        assert "suspendue : projet" in r["preferences"]["text"] and r["suspended"] == [f"project:{name.lower()}"]
        other = working._applicable_rules("je cherche un matelas", audience="cloud_model", budget=4000, exclude=set(),
                                          limit=200, exclude_universal=True)
        assert item not in other["ids"]                       # not about that project: not shown at all
        state["status"] = "actif"                             # relaunched: it applies again by itself
        r = working._applicable_rules(f"où en est {name} ?", audience="cloud_model", budget=4000, exclude=set(),
                                      limit=200, exclude_universal=True)
        assert item in r["consignes"] and not r["suspended"]
    finally:
        with connection() as conn:
            conn.execute("delete from core.derived_items where item_id = %s", (item,))


def test_no_period_view_is_built_for_an_empty_period(monkeypatch):
    empty = {"knowledge": [], "observations": [], "open_commitments": [], "episodes": [], "work": [], "flows": []}
    monkeypatch.setattr(periods, "inputs", lambda conn, start, end, allowed, **kw: {**empty})
    monkeypatch.setattr(periods, "render", lambda kind, start, end, data, local: {
        "index": "x", "overview": "x", "details": "# Journée\n\n" + periods.EMPTY})
    out = periods.build("day", (datetime.now(timezone.utc) + timedelta(days=4000)).date())
    assert out["cloud"]["empty"] and out["local"]["empty"]
    with connection() as conn:
        assert not conn.execute("select 1 from views.view where view_key = %s", (out["cloud"]["key"],)).fetchone()


def test_related_views_never_reach_day_views():
    from walter_memory import consolidate
    lines = consolidate.related_views("qu'ai-je fait cette journée", limit=20, min_sim=0.0)
    assert not any("Journée" in l and "sessions de travail" in l for l in lines)
