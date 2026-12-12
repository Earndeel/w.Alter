"""The owner's spend kinds (06/12/2026): subscriptions, specialised services, paid fallbacks, historical work, tests."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from walter_router.plan import spend


def _w(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def test_each_paid_call_lands_in_its_kind(tmp_path):
    at = "2026-12-06T10:00:00+00:00"
    sub_plan = [{"position": 0, "provider": "codex", "state": "subscription_spent"},
                {"position": 1, "provider": "openrouter", "state": "paid"}]
    rows = [
        {"at": at, "agent": "m", "task": "general/L1", "provider": "codex", "ok": True, "usage": {"in": 10, "out": 2}},
        {"at": at, "event": "selection", "agent": "m", "task": "memory_extraction", "plan": sub_plan},
        {"at": at, "agent": "m", "task": "memory_extraction", "provider": "openrouter", "ok": True, "cost_usd": 0.5},
        {"at": at, "agent": "m", "task": "memory_extraction", "provider": "openrouter", "ok": True, "cost_usd": 0.25,
         "budget": "backfill"},
        {"at": at, "event": "selection", "agent": "m", "task": "decision",
         "plan": [{"position": 0, "provider": "liquid", "state": "liquid"}]},
        {"at": at, "agent": "m", "task": "decision", "provider": "liquid", "ok": True, "cost_usd": 0.01},
        {"at": at, "agent": "e", "task": "coding/L3", "provider": "kie", "ok": True, "cost_usd": 1.0, "channel": "test"},
        {"at": at, "agent": "e", "task": "coding/L3", "provider": "kie", "ok": False, "cost_usd": 9.0},
        {"at": at, "agent": "m", "task": "general/L1", "provider": "antigravity", "ok": True,
         "substitute_for": "gpt-6-2-sol/low", "cost_usd": 0.2}]
    j = tmp_path / "walter-llm.jsonl"
    _w(j, rows)
    r = spend.report(j, days=1, now=datetime(2026, 12, 6, 12, tzinfo=timezone.utc))
    k = {name: (v["calls"], v["usd"]) for name, v in r["kinds"].items()}
    assert k == {"subscription": (2, 0.0), "fallback": (1, 0.5), "exceptional": (1, 0.25),
                 "specialised": (1, 0.01), "tests": (1, 1.0)}
    assert r["paid_usd"] == 1.76
    assert "pour gpt-6-2-sol/low" in spend.text(r)
