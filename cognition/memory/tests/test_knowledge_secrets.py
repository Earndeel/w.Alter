"""05/12/2026: a credential value never enters knowledge; the sentence and its fact stay (synthetic values)."""
from walter_memory import privacy

S = privacy.scrub_knowledge


def test_credentials_masked_fact_kept():
    cases = [
        ("Son mot de passe Wi-Fi est Kx7-pq92mZ.", "Wi-Fi est «secret»"),
        ("Monsieur communique à Slim le code 4821 pour l'application.", "le code «secret» pour"),
        ("Le support a fourni un jeton de restauration (AB.1f2e3d4c-aa11-4bb2-9cc3-112233445566) hier.", "restauration («secret»)"),
        ("Il lui communique son identifiant Free Mobile (12345678).", "Free Mobile («secret»)"),
        ("Accessible avec les identifiants par défaut abc/abc.", "par défaut «secret»"),
        ("Monsieur communique l'IBAN FR76 3000 6000 0112 3456 7890 189 pour le compte.", "IBAN «secret» pour"),
        ("Identifiants admin/Passw0rd!) pour le panneau.", "Identifiants «secret»)"),
    ]
    for text, kept in cases:
        out = S(text)
        assert kept in out, (text, out)


def test_ordinary_sentences_untouched():
    for text in ["Monsieur habite au code postal 75016 à Paris.", "Le code source 2024 du projet est sur GitHub.",
                 "Monsieur a changé son mot de passe hier.", "Le mot de passe est stocké dans Bitwarden.",
                 "Monsieur a reçu un token de 2000 crédits.", "Il faut les identifiants IMAP/SMTP ou lancer l'assistant.",
                 "Le code BIC/SWIFT du compte est REVOLT21.", "Monsieur a payé 120 € en 2025."]:
        assert S(text) == text, (text, S(text))


def test_idempotent_and_readers_superset():
    t = "Mot de passe Wi-Fi est Kx7-pq92mZ et IBAN FR76 3000 6000 0112 3456 7890 189."
    assert S(S(t)) == S(t)
    assert "Kx7" not in privacy.mask_secrets(t) and "3000 6000" not in privacy.mask_secrets(t)


def test_view_false_positives_untouched():
    for text in ["Un mot de passe incorrect est refusé.", "Pour les utilisateurs ; un code PIN est facultatif.",
                 "Monsieur demande à W.Alter de retenir le code PIVOINE-k4821m.",
                 "La voix, dont l’identifiant est a1234567-edd6-4591-bd98-b68dafd31aaa, répond."]:
        assert S(text) == text, (text, S(text))


def test_mail_logins_and_entity_ids_are_not_secrets():
    for text in ["Envoyé sous l'identifiant Gmail jean.dupont1987@gmail.com hier.", "Son identifiant d’entité est 4f2a91bc33.",
                 "Il se connecte avec l'identifiant lucas1987@gmail.com."]:
        assert S(text) == text, (text, S(text))


def test_a_cloud_reader_never_receives_a_credential_from_an_original(monkeypatch):
    """05/12/2026: originals keep their text, but what leaves for a model is masked first (rows, payloads, chat, decide)."""
    from walter_memory import privacy
    row = {"content": "Le code de la porte est 482913.", "payload": {"text": "mot de passe : Zq8!kLm2pW"}, "n": 3}
    out = privacy.mask_tree(row)
    assert "482913" not in str(out) and "Zq8!kLm2pW" not in str(out) and out["n"] == 3
    from walter_memory import llm
    sent = {}
    class R:
        status_code = 200
        headers = {}
        def json(self): return {"choices": [{"message": {"content": "ok"}}], "usage": {}}
    monkeypatch.setattr(llm, "budget_status", lambda b: None)
    monkeypatch.setattr(llm, "_gateway_token", lambda: "t")
    monkeypatch.setattr(llm, "_log", lambda **k: None)
    import walter_memory.quota as quota
    monkeypatch.setattr(quota, "require", lambda k: None)
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: sent.update(k["json"]) or R())
    llm.chat([{"role": "user", "content": row["content"]}], poste="summarization", processor="t", privacy_class="cloud_allowed")
    assert "482913" not in str(sent["messages"])
