"""Transactions answered on the VM (2026-12-04): categories read from the merchant, filtered questions, never the
whole statement, internal moves left out, audit of every call."""
import contextlib
from datetime import datetime, timezone

from walter_memory import finances


def row(i, day, amount, desc, nature="achat", cur="EUR", internal=False, cp=None):
    return {"id": f"e{i}", "at": datetime(2025, 1, day, tzinfo=timezone.utc), "inst": "Revolut", "nature": nature,
            "internal": internal, "amount": amount, "fee": 0.0, "cur": cur, "cp": cp, "product": "Current",
            "state": "COMPLETED", "desc": desc}


ROWS = [row(1, 2, -15.99, "Netflix.com"), row(2, 3, -42.10, "Carrefour City"), row(3, 4, -9.5, "Uber Eats"),
        row(4, 5, -100.0, "To pocket EUR", nature="interne", internal=True),
        row(5, 6, -60.0, "Transfer to Jean Dupont FR7630001007941234567890185", nature="virement_sortant",
            cp="Jean Dupont FR7630001007941234567890185"),
        row(6, 7, -12.0, "Cash at ATM", nature="retrait"), row(7, 8, -3.2, "Kiosque Inconnu")]


class FakeConn:
    def __init__(self):
        self.audit = []

    def execute(self, sql, params=None):
        self.audit.append((sql, params))
        return self


def patch(monkeypatch):
    conn = FakeConn()
    monkeypatch.setattr(finances, "load", lambda c: list(ROWS))
    monkeypatch.setattr(finances, "connection", lambda: contextlib.nullcontext(conn))
    return conn


def test_categories_come_from_the_merchant_name_or_stay_unclassified():
    assert finances.category_of(ROWS[0]) == "abonnements et contenus"
    assert finances.category_of(ROWS[1]) == "courses"
    assert finances.category_of(ROWS[2]) == "livraison de repas"        # before « uber » = transport
    assert finances.category_of(ROWS[5]) == "espèces"
    assert finances.category_of(ROWS[6]) == "non classé"


def test_without_a_filter_only_totals_never_the_statement(monkeypatch):
    conn = patch(monkeypatch)
    res = finances.query(group_by="category")
    assert "operations" not in res and "jamais listé" in res["operations_note"]
    assert res["matched"] == 6                                          # the internal move is left out
    assert any(g["key"] == "courses" for g in res["groups"])
    assert conn.audit and "finance_query" in conn.audit[-1][0]
    assert "Netflix" not in str(conn.audit[-1][1])                       # the audit keeps filters and counts, no rows


def test_a_filtered_question_lists_matching_operations_with_numbers_masked(monkeypatch):
    patch(monkeypatch)
    res = finances.query(nature="virement_sortant")
    ops = res["operations"]
    assert len(ops) == 1 and ops[0]["amount"] == -60.0
    assert "7630001007941234567890185" not in str(res)
    assert finances.query(merchant="netflix")["totals"]["EUR"]["spent_or_sent"] == 15.99
    assert finances.query(nature="interne")["matched"] == 1              # own-account moves only when asked
    assert len(finances.query(category="courses", limit=0)["operations"]) == 0


def test_a_month_period_reads_the_bank_sums_only_in_its_local_projection():
    from datetime import datetime, timezone
    from walter_memory import periods
    start, end = datetime(2025, 6, 1, tzinfo=timezone.utc), datetime(2025, 7, 1, tzinfo=timezone.utc)
    base = {"knowledge": [], "observations": [], "episodes": [], "open_commitments": [], "names": {},
            "finance": [{"id": "f1", "attributes": {"by_currency": {"EUR": {"achat": 812.4, "achats_n": 31,
                                                                             "categories": {"courses": 300.0, "transport": 90.0}}}}}]}
    local = periods.render("month", start, end, base, local=True)["details"]
    cloud = periods.render("month", start, end, base, local=False)["details"]
    assert "## Argent" in local and "EUR : 812 d'achats (31 paiements) — courses 300, transport 90" in local
    assert "## Argent" not in cloud


def test_money_questions_bring_the_bank_sums_section_and_others_do_not():
    from walter_memory import context
    for q in ("Combien je dépense par an en livraison de repas ?", "Quels sont mes abonnements en cours ?",
              "Comment ont évolué mes dépenses entre 2024 et 2025 ?"):
        assert context.MONEY_HINT.search(q), q
    for q in ("Parle-moi de ma famille du côté de ma mère", "Qu'est-ce que j'ai écrit dans Notion ?"):
        assert not context.MONEY_HINT.search(q), q
    assert "money" in context.ORDER and context.DEFAULT_BUDGET["money"] > 0


def test_special_views_answer_at_any_depth_and_only_to_a_reader_allowed_local_only(monkeypatch):
    """04/12: the engine read memory_view key="finances" at the default depth and got « no view »; and the finance and
    inventory views (local_only figures) had no gate of their own."""
    from walter_memory import privacy, views
    for key in ("finances", "inventaire", "questions"):
        assert "no view" not in str(views.read({"key": key, "depth": "overview"}).get("error") or "")
    monkeypatch.setattr(privacy, "cloud_readable", lambda c: (c or "local_only") != "local_only")
    for key in ("finances", "inventaire"):
        r = views.read({"key": key, "depth": "overview"})
        assert r.get("error") and not r.get("content")
