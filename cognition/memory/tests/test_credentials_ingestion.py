"""03/12/2026: a key pasted in a message never enters history, even before it is in the vault (an Artificial Analysis
key pasted on 28/10 had no known shape). Names of code, UUIDs, paths and hashes stay."""
import uuid
from datetime import datetime, timezone

import pytest

from walter_memory import events, privacy
from walter_memory.db import connect

MIXED = "Zk3pQ9vL2mX8rT4wB7nY1cF6hJ0sD5gA"
LETTERS = "QwErTyUiOpAsDfGhJkLzXcVbNmQwErTy"


@pytest.mark.parametrize("text", [
    f"voila la clef api aa aa_{LETTERS}", f"voici la clé API Mistral : {MIXED}, merci", f'{{"api_key": "{MIXED}"}}',
    f"la clé : 9f86d081884c7d659a2feaa0c55ad015", "<secret:redacted>", f"token {LETTERS}"])
def test_keys_are_masked(text):
    out = privacy.scrub_credentials(text)
    assert "«secret" in out and MIXED not in out and LETTERS not in out and "9f86d0818" not in out
    assert ("secret", "api_key") in privacy.detect(text) or ("secret", "context_key") in privacy.detect(text)


@pytest.mark.parametrize("text", [
    "la clé de l'événement est 5c36136e-6bdd-4bbb-8fd1-7609c8e46cdc", "la clé est dans /user/Lucas/bootstrap/raw-vault/s3.env",
    "le token walter-memory-gateway-service-name est lent", "la clé de config est maxContextWindowTokens dans le fichier",
    "commit key fix 3107fb8a9e2d4c1b5f6a7e8d9c0b1a2f3e4d5c6b", "la clé max_context_window_tokens_total change",
    "Monsieur préfère les clés de voiture rangées dans l'entrée", "token pour https://example.com/abcdefghijklmnopqrstuvwxyz123"])
def test_ordinary_text_stays(text):
    assert privacy.scrub_credentials(text) == text


def test_the_write_door_masks_a_new_key():
    sid = f"cred-{uuid.uuid4().hex[:8]}"
    ids = events.record_events([{"event_type": "note.recorded", "source": "test", "source_id": sid,
                                 "occurred_at": datetime(2026, 12, 3, tzinfo=timezone.utc),
                                 "content": f"voila la clef api aa aa_{LETTERS}", "payload": {"note": f"clé {MIXED}"},
                                 "privacy_class": "cloud_allowed"}])["event_ids"]
    with connect() as conn:
        r = conn.execute("select content, payload::text p from core.events where event_id = %s", (ids[0],)).fetchone()
    assert LETTERS not in r["content"] and MIXED not in r["p"]
