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
