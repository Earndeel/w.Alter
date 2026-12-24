"""What Walter is served of a person for one question (lot 2). Test database, one invented person of 70 facts."""
import json
import os
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from test_certainty_sources import fact, person, shipped_vocabulary  # noqa: F401
from walter_memory import drawers, persona, search
from walter_memory.db import connection

BENCH = json.loads((Path(__file__).parents[1] / "bench/kardex/personne-inventee.json").read_text())
LIVE = bool(os.environ.get("WALTER_BENCH_RERANK"))      # the exam with the real postes: decision and rerank
PICK = drawers.choose if LIVE else drawers.for_question
NAMES = ["Karim", "Nora", "Alma", "Mina"]


@pytest.fixture(scope="module")
def known():
    who = person("Karim Benali")
    ids = [str(fact(who, who, re.sub(r"\bK\b", "Karim", t))) for t in BENCH["faits"]]
    search.reindex_derived(ids)
    return who, ids


def ask(who, question, **kw):
    question = re.sub("|".join(NAMES), "Karim", question)
    with connection() as c:
        choice = PICK(question, names=NAMES)
        t = time.perf_counter()
        r = persona.serve(c, who, question, choice, name="Karim Benali", **kw)
        return choice, r, (time.perf_counter() - t) * 1000


# The exam itself needs the rerank poste: WALTER_BENCH_RERANK=1 (0.002 $ a run). Without it, the local order must still
# serve most answers: that is what Walter gives when the poste does not answer.
FLOOR = 0.9 if LIVE else 0.6


@pytest.mark.parametrize("jeu", ["questions", "questions-controle", "questions-final"])
def test_the_fact_that_answers_is_served(known, jeu):
    who, ids = known
    ask(who, "un premier passage")
    todo = [q for q in BENCH["questions"] if q["jeu"] == jeu]
    with ThreadPoolExecutor(5) as ex:
        got = list(ex.map(lambda q: ask(who, q["question"]), todo))
    ok = [any(f"item:{ids[i]}" in r["sources"] for i in q["faits"]) for q, (_, r, _) in zip(todo, got)]
    size, ms = [r["tokens"] for _, r, _ in got], [t for *_, t in got]
    print(f"\n{jeu}: {sum(ok)}/{len(ok)} · médiane {statistics.median(ms):.0f} ms · {statistics.median(size):.0f} jetons, max {max(size)}")
    for q, good, (c, r, _) in zip(todo, ok, got):
        if not good:
            print("  ", c.by, c.name, q["question"], "|", BENCH["faits"][q["faits"][0]], "|", len(r["lines"]))
    assert max(size) <= 900 and sum(ok) / len(ok) >= FLOOR


# ── the switch, and what must never happen ──
@pytest.fixture
def on(monkeypatch):
    from walter_memory import organic
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": {"drawers": "on", "certainty": "off"}})


def view(who, message, **kw):
    from walter_memory import understanding
    return understanding.view(who, ["identity", "analysis"], budget=900, message=message, **kw)["text"]


def test_off_changes_nothing(known, monkeypatch):
    from walter_memory import context, organic
    assert organic.DEFAULTS["kardex"]["drawers"] == "off"
    base = organic.settings()                       # the instance may have it on
    monkeypatch.setattr(organic, "settings", lambda: {**base, "kardex": organic.DEFAULTS["kardex"]})
    assert not persona.enabled()
    monkeypatch.setattr(persona, "serve", lambda *a, **k: pytest.fail("not called when off"))
    assert "Ce qui répond" not in view(known[0], "Karim il habite où")
    monkeypatch.setattr(context, "people_in", lambda q: [known[0]])
    assert "Personnes" in str(context.get_context("Karim il habite où"))


def test_on_the_answer_comes_first_and_the_rest_stays_out(known, on):
    text = view(known[0], "Karim est allergique à quoi ?")
    assert "arachides" in text and "Clio" not in text and "Decathlon" not in text


def test_on_the_context_serves_the_answer_too(known, on, monkeypatch):
    from walter_memory import context
    monkeypatch.setattr(context, "people_in", lambda q: [known[0]])
    text = str(context.get_context("Karim est allergique à quoi ?"))
    assert "arachides" in text


def test_two_questions_do_not_read_the_same_card(known):
    gift = set(ask(known[0], "quel cadeau offrir à Karim")[1]["lines"])
    news = set(ask(known[0], "comment annoncer une mauvaise nouvelle à Karim")[1]["lines"])
    assert gift and news and len(gift & news) <= 0.3 * min(len(gift), len(news)) + 1


def test_what_is_not_known_is_said():
    who = person("Zoé")
    fid = fact(who, who, "Zoé aime les longues promenades en forêt")
    search.reindex_derived([str(fid)])
    choice, r, _ = ask(who, "elle a des allergies Zoé ?")
    assert "allergies" in (persona.said_empty(r, choice, "Zoé") or "")


def test_an_intimate_fact_waits_for_a_question_that_touches_it():
    who = person("Zoé")
    ids = [str(fact(who, who, t)) for t in ("Zoé a parlé de sa vie sexuelle avec son ancien compagnon",
                                            "Zoé travaille comme fleuriste à Nantes")]
    search.reindex_derived(ids)
    assert not any("sexuelle" in l for l in ask(who, "elle fait quoi comme travail Zoé")[1]["lines"])
    assert any("sexuelle" in l for l in ask(who, "que dit Zoé de sa vie sexuelle")[1]["lines"])


def test_a_person_only_probably_right_shows_nothing_sensitive(known):
    who, ids = known
    for q in ("Karim gagne combien", "Karim est malade ?", "Karim croit en Dieu ?", "parle moi de Karim"):
        r = ask(who, q, sure=False)[1]
        assert not any(w in l for l in r["lines"] for w in ("3 200", "grippe", "opérer", "islam", "séduisant")), (q, r["lines"])


def test_sizes(known):
    for q, top in (("Karim a quel âge", 120), ("Karim fume encore ?", 350), ("dis moi tout ce que tu sais sur Karim", 900)):
        assert ask(known[0], q)[1]["tokens"] <= top


def test_a_recorded_value_answers_without_asking_a_model(monkeypatch):
    who = person("Zoé")
    ids = [str(fact(who, who, f"Zoé aime la randonnée numéro {i}")) for i in range(30)]
    search.reindex_derived(ids)
    monkeypatch.setattr(persona, "_order", lambda *a: pytest.fail("the birth date is recorded"))
    props = {"birthday": [{"value": "1999-01-21", "sources": [], "status": "current"}]}
    monkeypatch.setattr(persona, "_props", lambda *a, **k: [persona.Piece("né le 21 janvier 1999", "- naissance : 21 janvier 1999",
                        "property:birthday", "naissance", drawer="identite.naissance", kind="property")])
    with connection() as c:
        r = persona.serve(c, who, "Zoé a quel âge ?", drawers.for_question("Zoé a quel âge ?", names=["Zoé"]), name="Zoé", props=props)
    assert "21 janvier 1999" in r["lines"][0]
