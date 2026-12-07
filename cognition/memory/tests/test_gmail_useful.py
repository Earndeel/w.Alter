"""Useful automatic e-mails are read in full; security, codes, promotions never (07/12/2026, gmail_filter.useful)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors"))
from gmail_filter import keep, useful  # noqa: E402


def _keep(subject, sender, labels=()):
    return keep(labels=list(labels), from_header=sender, subject=subject, snippet="", human_thread=False, correspondents=set())


def test_orders_invoices_bookings_administrations_and_subscriptions_are_kept():
    assert useful(labels=[], from_header="Amazon <ship@amazon.fr>", subject="Votre commande a été expédiée") == "commandes"
    assert useful(labels=[], from_header="Free <noreply@free-mobile.fr>", subject="Votre facture du mois") == "factures"
    assert useful(labels=[], from_header="DGFiP <x@dgfip.finances.gouv.fr>", subject="Votre avis est disponible") == "administratif"
    assert useful(labels=[], from_header="Booking <noreply@booking.com>", subject="Confirmation de réservation") == "reservations"
    assert useful(labels=[], from_header="Canal <x@canal.fr>", subject="Renouvellement de votre abonnement") == "abonnements"
    assert _keep("Votre facture du mois", "Free <noreply@free-mobile.fr>")


def test_codes_security_promotions_and_social_are_never_kept():
    assert not _keep("Votre code de vérification est 123456", "X <no-reply@x.com>")
    assert not _keep("Réinitialisez votre mot de passe de commande", "X <no-reply@x.com>")
    assert not _keep("-50% sur votre prochaine commande", "Shop <news@shop.com>", ["CATEGORY_PROMOTIONS"])
    assert not _keep("Nouvelle commande de likes", "Insta <no-reply@mail.instagram.com>", ["CATEGORY_SOCIAL"])
    assert not _keep("Bienvenue sur Netflix", "Netflix <info@netflix.com>")
