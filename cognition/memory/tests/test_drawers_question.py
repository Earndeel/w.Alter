"""A question opens the drawers it needs, and nothing else (lot 2)."""
import time

import pytest

from walter_memory.drawers import for_question


@pytest.mark.parametrize("q, key", [
    ("c'est quand l'anniversaire de Léa ?", "identite.naissance"),
    ("une idée de cadeau pour Léa", "gouts.cadeaux_qui_plairaient"),
    ("je dois annoncer une mauvaise nouvelle à Léa", "vie_emotionnelle.soutien_qui_l_aide"),
    ("où en est ma relation avec Léa", "lien_avec_vous.proximite"),
    ("what does Lea like to eat", "gouts.cuisine")])
def test_question_opens_the_drawer(q, key):
    assert key in for_question(q).keys


def test_gift_and_bad_news_do_not_open_the_same():
    a, b = for_question("cadeau pour Léa").keys, for_question("annoncer une mauvaise nouvelle à Léa").keys
    assert a and b and not set(a) & set(b)


def test_birthday_is_one_line():
    assert for_question("anniversaire de Léa").size == "ligne"


@pytest.mark.parametrize("q", ["léa euh tu voi le truc la", "เลอาเป็นยังไงบ้าง", "", "ok", "vas-y continue"])
def test_unclear_question_gives_the_short_card(q):
    assert for_question(q).by == "defaut"


def test_a_name_is_not_a_subject():
    assert for_question("tu as vu Rose Chocolat hier", names=["Rose Chocolat"]).by == "defaut"


def test_two_questions_in_one_open_both():
    keys = for_question("quel cadeau pour l'anniversaire de Léa").keys
    assert {"gouts.cadeaux_qui_plairaient", "identite.naissance"} <= set(keys) and len(keys) <= 6


def test_a_question_is_read_in_a_blink():
    for_question("une première fois pour charger")
    t = time.perf_counter()
    for _ in range(20):
        for_question("est-ce que Léa supporte bien les changements dans son planning")
    assert (time.perf_counter() - t) / 20 < 0.02
