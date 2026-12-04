"""Gmail purchases and bookings by headers only (2026-12-04): grouped by sender and month, order numbers masked."""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gmail_commerce as G  # noqa: E402


def msg(day, subj, sender="Amazon.fr", domain="marketplace.amazon.fr", month=3):
    return {"id": f"{day}{subj}", "at": datetime(2024, month, day, 9, tzinfo=timezone.utc), "sender": sender,
            "domain": domain, "subject": subj, "labels": []}


def test_one_section_per_sender_and_month_numbers_masked_duplicates_once():
    md = G.record("commandes", 2024, [msg(2, "Votre commande n° 402-1234567-7654321 de « Sony WH-1000XM5 »"),
                                      msg(2, "Votre commande n° 402-1234567-7654321 de « Sony WH-1000XM5 »"),
                                      msg(9, "Commande expédiée : Lampe frontale"),
                                      msg(4, "Votre réservation", sender="Booking.com", domain="booking.com")])
    assert md.count("\n## ") == 2 and "## Amazon.fr — mars 2024 (commandes amazon.fr)" in md
    assert "1234567" not in md and "Sony WH-1000XM5" in md and md.count("Sony") == 1


def test_sender_key_keeps_the_registrable_domain():
    assert G.sender_key(msg(1, "x", domain="mail.impots.gouv.fr")) == "impots.gouv.fr"
    assert G.sender_key(msg(1, "x", domain="email.uber.com")) == "uber.com"
