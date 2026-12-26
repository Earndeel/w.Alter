"""Bank statements read deterministically (2026-12-04): nature of each row, idempotent keys, recurring payments."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import revolut  # noqa: E402
from walter_memory import finances  # noqa: E402

OWNER = ["paul durand"]


def row(t, desc, amount, product="Current", cur="EUR", started="2026-01-05 10:00:00"):
    return {"Type": t, "Product": product, "Started Date": started, "Completed Date": started, "Description": desc,
            "Amount": str(amount), "Fee": "0.00", "Currency": cur, "State": "COMPLETED", "Balance": "100"}


def test_a_transfer_between_the_owners_own_accounts_is_internal_not_spending():
    assert revolut.read(None, row("Transfer", "To Paul Durand", -500), OWNER)["nature"] == "interne"
    assert revolut.read(None, row("Topup", "Payment from PAUL DURAND", 800), OWNER)["internal"]
    assert revolut.read(None, row("Transfer", "To EUR", 20, product="Savings"), OWNER)["nature"] == "interne"
    assert revolut.read(None, row("Exchange", "Exchanged to THB", -100), OWNER)["nature"] == "conversion"


def test_a_relative_with_the_same_surname_is_not_the_owner():
    r = revolut.read(None, row("Topup", "Payment from Anne Durand", 300), OWNER)
    assert r["nature"] == "virement_entrant" and r["counterparty"] == "Anne Durand" and not r["internal"]


def test_purchases_refunds_cash_and_fees():
    assert revolut.read(None, row("Card Payment", "Netflix.com", -13.49), OWNER) == \
        {"nature": "achat", "internal": False, "counterparty": "Netflix.com"}
    assert revolut.read(None, row("Card Refund", "Amazon", 20), OWNER)["nature"] == "remboursement"
    assert revolut.read(None, row("ATM", "Cash withdrawal at X", -200), OWNER)["nature"] == "retrait"
    assert revolut.read(None, row("Fee", "Metal plan fee", -13.99), OWNER)["nature"] == "frais"


def test_account_numbers_never_stay_in_the_counterparty():
    r = revolut.read(None, row("Transfer", "Transfer to FR76 3000 4000 5000 6000 7000 123", -50), OWNER)
    assert "3000" not in (r["counterparty"] or "")


def test_identical_rows_get_distinct_stable_keys():
    a = row("Card Payment", "Coffee", -3)
    assert revolut.key_of(a, 0) != revolut.key_of(a, 1)
    assert revolut.key_of(a, 0) == revolut.key_of(dict(a, State="PENDING", Balance=""), 0)   # state is not identity


def test_merchant_key_drops_references():
    assert finances.merchant_key("Uber *Trip 1234") == "uber"
    assert finances.merchant_key("APPLE.COM/BILL") == "apple com bill"


def _tx(day, amount):
    return {"id": str(day), "at": datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=day), "amount": -amount}


def test_one_merchant_several_subscriptions_are_found_by_amount_band():
    rows = sorted([_tx(30 * i, 0.99) for i in range(8)] + [_tx(30 * i + 3, 9.99) for i in range(8)]
                  + [_tx(11 * i + 5, 25 + i) for i in range(5)], key=lambda r: r["at"])
    end = rows[-1]["at"] + timedelta(days=5)
    found = sorted(r["typical"] for r in finances.recurrences(rows, end))
    assert found == [0.99, 9.99]


def test_a_price_change_does_not_break_a_steady_series():
    rows = [_tx(30 * i, 8.99 if i < 6 else 12.99) for i in range(12)]
    rec = finances.recurrences(rows, rows[-1]["at"] + timedelta(days=10))
    assert len(rec) == 1 and rec[0]["cadence"] == "mensuel" and rec[0]["active"] and rec[0]["basis"] == "series"
