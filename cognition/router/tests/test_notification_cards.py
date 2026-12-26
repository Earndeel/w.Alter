"""Decision cards (owner 2026-12-01: « plus synthétique, avec des informations claires pour aider à une décision
éclairée lorsque je clique sur les boutons proposés »): the question, quality / cost / usable, one verdict, what each
button does; an overtaken proposal says so and offers « Vu » only; « Vu » never puts an old model back."""
from __future__ import annotations

import pytest

from walter_router.analysis import alerts, telegram
from walter_router.store import db


@pytest.fixture
def conn():
    with db.connect() as c:
        if c.execute("select to_regclass('models.latest_dossiers') as t").fetchone()["t"] is None:
            pytest.skip("schema not migrated")
        yield c
        c.rollback()  # the real database is left untouched


def test_verdict_weighs_quality_against_cost():
    assert telegram._verdict(13, 0, True, None).startswith("✅ Recommandé : +13 points")
    assert telegram._verdict(2, 1, True, None).startswith("⛔ Déconseillé")      # « 1 point de mieux, 3× plus cher »
    assert telegram._verdict(14, 1, True, None).startswith("⚖️ À peser")
    assert telegram._verdict(0.4, -1, True, None).startswith("✅ Recommandé : même qualité pour moins cher")
    assert telegram._verdict(20, -1, False, None).startswith("⛔ Pas encore utilisable")
    assert telegram._verdict(9, 0, True, "re-vectoriser").startswith("⚖️ À peser")


def test_cost_line_says_subscriptions_first():
    sub = {"name": "A", "subscriptions": ["codex"], "price_in_1m": 2.4, "price_out_1m": 12, "prices": {}, "interface": "chat"}
    paid = {"name": "B", "subscriptions": [], "price_in_1m": 0.8, "price_out_1m": 4, "prices": {}, "interface": "chat"}
    assert telegram._cost(sub, {**sub, "name": "C"})[1] == 0
    assert telegram._cost(sub, paid)[1] == -1
    line, sign = telegram._cost(paid, sub)
    assert sign == 1 and "payé à l'usage" in line
    line, sign = telegram._cost(paid, {**paid, "name": "D", "price_in_1m": 1.6, "price_out_1m": 8})
    assert sign == -1 and "2,0× moins cher" in line


def test_short_keeps_whole_sentences():
    text = "Première phrase assez longue pour compter. Deuxième phrase qui ne tiendra pas dans la limite fixée ici."
    assert telegram._short(text, 60) == "Première phrase assez longue pour compter."


def _overtaken(conn):
    task = conn.execute("select task from models.preferences where role = 'default' and pinned_model_id is not null "
                        "and task <> 'general' limit 1").fetchone()["task"]
    now = conn.execute("select pinned_model_id from models.preferences where task = %s and role = 'default'",
                       (task,)).fetchone()["pinned_model_id"]
    old, new = (r["model_id"] for r in conn.execute(
        "select model_id from models.canonical where model_id <> %s limit 2", (now,)))
    a = conn.execute("""insert into models.alerts (kind, task, subject, evidence, status, role)
                        values ('new_best', %s, %s, %s, 'notified', '') returning *""",
                     (task, new, __import__("json").dumps({"previous": old, "previous_name": old, "score": 80,
                                                           "previous_score": 70, "why": []}))).fetchone()
    return task, now, a


def test_an_overtaken_proposal_offers_vu_only_and_vu_changes_nothing(conn):
    task, now, a = _overtaken(conn)
    text = telegram.render_each([a], conn)[0]
    assert "Plus d'actualité" in text and "✅ Passer" not in text
    assert [b["text"] for b in telegram.keyboard(conn, [a])[0]] == ["👁️ Vu"]
    out = alerts.verdict(conn, a["alert_id"], "dismissed")
    assert out.get("overtaken")
    assert conn.execute("select pinned_model_id from models.preferences where task = %s and role = 'default'",
                        (task,)).fetchone()["pinned_model_id"] == now          # the old model is not put back
