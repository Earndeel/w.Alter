"""« Fournisseurs » tab (owner 2026-12-01: « un onglet pour les providers avec les crédits restants pour chaque »):
balance per prepaid provider, 7-day spend from the gateway journal, days left at that pace, an honest « non lisible »
where the provider exposes no balance, and the page carries the tab and its data without reading any endpoint."""
from __future__ import annotations

import json
import time

import pytest

from walter_router.interface import page, providers
from walter_router.store import db


@pytest.fixture
def conn():
    with db.connect() as c:
        yield c
        c.rollback()  # the real database is left untouched


def test_state_is_low_only_when_small_and_running_out():
    assert providers._state(3.8, True, None, 16) == "low"
    assert providers._state(4.4, True, None, 366) == "ok"          # small but barely used: lasts more than a year
    assert providers._state(3.8, True, None, None) == "low"        # no pace known: small is small
    assert providers._state(-0.2, True, None, None) == "empty"
    assert providers._state(None, False, None) == "unreadable"
    assert providers._state(None, True, "HTTP 401") == "unknown"
    assert providers._state(40, True, None, 3) == "ok"


def test_spend_sums_known_costs_over_the_window(tmp_path):
    now = time.time()
    lines = [
        {"at": now - 3600, "provider": "openrouter", "cost_usd": 0.5},
        {"at": now - 7200, "provider": "kie", "model": "gpt-6-2", "cost_usd": 0.25},   # Kie Codex counted apart
        {"at": now - 7200, "provider": "kie", "model": "claude-sonnet-5", "cost_usd": 0.1},
        {"at": now - 9 * 86400, "provider": "openrouter", "cost_usd": 9.0},            # older than the window
        {"at": now - 60, "provider": "openrouter", "cost_usd": 1.0, "event": "route"},  # not a call
        {"at": now - 60, "provider": "liquid", "cost_status": "unknown"},              # no cost: counts 0
    ]
    path = tmp_path / "journal.jsonl"
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
    out = providers.spend(7, path)
    assert out == {"openrouter": 0.5, "kie-codex": 0.25, "kie": 0.1}


def test_items_without_live_reads_no_endpoint(conn, monkeypatch):
    monkeypatch.setattr(providers, "spend", lambda *a, **k: {"openrouter": 7.0, "kie": 0.7})

    def boom():
        raise AssertionError("live read during a page build")
    monkeypatch.setattr(providers, "READERS", {k: boom for k in providers.READERS})
    d = providers.items(conn, live=False)
    ids = [p["id"] for p in d["providers"]]
    assert ids[:2] == ["openrouter", "kie"] and "liquid" in ids
    liquid = next(p for p in d["providers"] if p["id"] == "liquid")
    assert liquid["state"] == "unreadable" and liquid["left_usd"] is None and "solde" in liquid["note"]
    orr = d["providers"][0]
    assert orr["spent_7d_usd"] == 7.0
    if orr["left_usd"] is not None and orr["left_usd"] > 0:
        assert orr["days_left"] == min(round(orr["left_usd"] / 1.0, 1), providers.MAX_DAYS)


def test_a_failing_provider_never_hides_the_others(monkeypatch):
    monkeypatch.setattr(providers, "spend", lambda *a, **k: {})

    def down():
        raise TimeoutError

    monkeypatch.setattr(providers, "READERS", {"openrouter": down, "kie": lambda: {"left_usd": 2.0},
                                               "nanogpt": lambda: {"left_usd": 0.0}, "nace": lambda: {"left_usd": 9.0}})
    d = providers.items(None, live=True)
    by = {p["id"]: p for p in d["providers"]}
    assert by["openrouter"]["state"] == "unknown" and by["openrouter"]["error"] == "TimeoutError"
    assert by["kie"]["state"] == "low" and by["nanogpt"]["state"] == "empty" and by["nace"]["state"] == "ok"
    assert d["subscriptions"] == []


def test_the_library_page_has_the_tab_and_its_data(conn, monkeypatch):
    monkeypatch.setattr(providers, "spend", lambda *a, **k: {})
    html, n = page._providers(conn)
    assert n == len(providers.PREPAID)
    assert 'id="pv-rows"' in html and 'id="pv-data"' in html
    data = json.loads(html.split('id="pv-data">', 1)[1].split("</script>", 1)[0].replace("<\\/", "</"))
    assert [p["id"] for p in data["providers"]] == [p[0] for p in providers.PREPAID]
    assert ("providers", "🔌", "Fournisseurs") in page.TABS
