"""Gmail quality gate (decision 2026-10-02): only human correspondence enters PG.

Gmail stays the archive for everything else (notifications, newsletters, promotions, receipts) and is queried live.
An e-mail is kept when:
  - Monsieur sent it, or it belongs to a thread where he wrote;
  - the sender is someone Monsieur has written to (to/cc of any sent e-mail);
  - the sender uses a personal mailbox (gmail, free, icloud…) and is not an automated / relayed address.
OTP / verification-code mails are never kept, whatever the sender.

07/12/2026 (Monsieur: « Les e-mails automatiques pertinents, notamment les achats, factures, réservations, abonnements et
documents administratifs, doivent pouvoir être assimilés au-delà de leurs seuls en-têtes »): those are kept too, read
like correspondence (body, attachments to the vault, extraction), marked `automated: <kind>`. Never a security or code
message, never Gmail's promotions or social notifications; gmail_commerce still lists them by headers.
"""
from __future__ import annotations

import re

ME = "lucas.jouvencon@gmail.com"
PERSONAL = re.compile(r"@(gmail\.com|googlemail\.com|free\.fr|icloud\.com|me\.com|mac\.com|hotmail\.[a-z.]+|outlook\.[a-z.]+|"
                      r"live\.[a-z.]+|msn\.com|yahoo\.[a-z.]+|orange\.fr|wanadoo\.fr|sfr\.fr|neuf\.fr|laposte\.net|"
                      r"proton\.me|protonmail\.com|pm\.me|gmx\.[a-z]+|aol\.com)$")
AUTOMATED = re.compile(r"(no-?reply|do-?not-?reply|notification|newsletter|mailer|bounce|_at_|privaterelay)")
RELAYED_NAME = re.compile(r"(?i)( on instagram| via |instagram|facebook|linkedin)")
OTP = re.compile(r"(?i)(code de (vérification|connexion|confirmation|sécurité)|verification code|one[- ]time (pass|code)|"
                 r"\bOTP\b|security code|login code|sign[- ]in code|is your .{0,30}code|votre code|mot de passe à usage unique)")


SECURITY = re.compile(r"(?i)(mot de passe|password|réinitialis|reset|nouvelle connexion|new (sign[- ]in|login|device)|"
                      r"connexion (à|a) votre compte|alerte de sécurité|security alert|vérifi\w* (votre|ton) (adresse|e-?mail|"
                      r"identité)|verify your (email|account|identity)|two[- ]factor|2fa|double authentification)")
USEFUL = {   # what an automatic e-mail establishes about Monsieur's life, from its subject (first match wins)
    "commandes": re.compile(r"(?i)(\bcommande\b|\border\b|confirmation de commande|order confirmation)"),
    "livraisons": re.compile(r"(?i)(expédié|expédiée|shipped|livraison|\blivré|delivered)"),
    "factures": re.compile(r"(?i)(facture|invoice|receipt|\breçu\b|avis d'échéance|échéancier|relevé de (compte|situation))"),
    "reservations": re.compile(r"(?i)(réservation|booking|reservation|e-?ticket|boarding|carte d'embarquement|itinéraire|"
                               r"itinerary|check-?in|billet)"),
    "abonnements": re.compile(r"(?i)(abonnement|subscription|renouvel|renewal|résiliation|cancel(l)?ation|membership|adhésion|"
                              r"forfait|essai gratuit|free trial|contrat)"),
}
ADMIN = re.compile(r"@([\w.-]+\.)?(impots\.gouv\.fr|ameli\.fr|caf\.fr|ants\.gouv\.fr|service-public\.fr|francetravail\.fr|"
                   r"pole-emploi\.fr|urssaf\.fr|laposte\.fr|assurance-maladie\.fr|interieur\.gouv\.fr|diplomatie\.gouv\.fr|"
                   r"[\w-]+\.gouv\.fr|[\w-]+\.gc\.ca|[\w-]+\.gouv\.qc\.ca)$")


def useful(*, labels: list[str], from_header: str | None, subject: str | None, snippet: str | None = None) -> str | None:
    """The kind of an automatic e-mail worth reading in full, or None (07/12/2026)."""
    subj = subject or ""
    if OTP.search(f"{subj} {(snippet or '')[:300]}") or SECURITY.search(subj):
        return None
    if {"CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "SPAM", "TRASH"} & set(labels or []):
        return None
    if ADMIN.search(addr_of(from_header)):
        return "administratif"
    return next((k for k, rx in USEFUL.items() if rx.search(subj)), None)


def addr_of(from_header: str | None) -> str:
    m = re.search(r"([^<\s\"]+@[^>\s\"]+)", from_header or "")
    return m.group(1).lower() if m else ""


def keep(*, labels: list[str], from_header: str | None, subject: str | None, snippet: str | None,
         human_thread: bool, correspondents: set[str]) -> bool:
    if OTP.search(f"{subject or ''} {(snippet or '')[:300]}") and "SENT" not in labels:
        return False
    if "SENT" in labels or human_thread:
        return True
    a = addr_of(from_header)
    if not a:
        return False
    if a in correspondents:
        return True
    if PERSONAL.search(a) and not AUTOMATED.search(a) and not RELAYED_NAME.search(from_header or ""):
        return True
    return useful(labels=labels, from_header=from_header, subject=subject, snippet=snippet) is not None
