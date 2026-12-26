"""Regression tests for Router & LLM Gateway consolidation: vision require, HTTP run metadata, single load_offers, agents cache."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, "/walter/cognition/router/llm")


def test_choose_supports_vision_requirement():
    from walter_router.serve import choose
    assert "vision" in choose.REQUIREMENTS
    assert choose.INPUTS["vision"] == ["image"]


def test_planned_task_forwards_vision_requirement(monkeypatch):
    import gateway
    monkeypatch.setattr(gateway, "owner_tasks", lambda: ["general", "coding"])
    task, plan = gateway.planned_task("auto", {"task": "general", "level": "L2", "require": ["vision"]})
    assert task == "general/L2?require=vision"
    assert plan == "task+level"

    # Without require, task format is unchanged
    task2, plan2 = gateway.planned_task("auto", {"task": "coding", "level": "L3"})
    assert task2 == "coding/L3"
    assert plan2 == "task+level"


def test_run_metadata_prefers_warm_http_and_falls_back_to_cli(monkeypatch):
    import gateway
    calls = []
    monkeypatch.setattr(gateway, "_memory_http_get", lambda path, params: {"run_id": params["run_id"], "status": "open", "privacy_class": "cloud_allowed"})
    monkeypatch.setattr(gateway.subprocess, "run", lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("CLI should not be called")))
    res = gateway._run_metadata("01a27e21-2607-7c74-9fb9-f2d5af2cc46b")
    assert res["status"] == "open" and calls == []

    # Fallback to CLI when HTTP returns None
    monkeypatch.setattr(gateway, "_memory_http_get", lambda path, params: None)
    class FakeCP:
        returncode = 0
        stdout = json.dumps({"run_id": "abc", "status": "open"})
    monkeypatch.setattr(gateway.subprocess, "run", lambda *a, **k: FakeCP())
    res2 = gateway._run_metadata("abc")
    assert res2["run_id"] == "abc"


def test_execution_routes_loads_offers_only_once(monkeypatch):
    from walter_router.serve import execution
    load_calls = []
    monkeypatch.setattr(execution.sel, "latest_snapshots", lambda conn: {"openrouter": 1})
    def fake_load_offers(conn, snaps):
        load_calls.append(1)
        return {"m1": []}
    monkeypatch.setattr(execution.sel, "load_offers", fake_load_offers)
    monkeypatch.setattr(execution, "subscription_accounts", lambda conn: {})
    class FakeConn:
        def execute(self, sql, params=None):
            class R:
                def __iter__(self): return iter([])
                def fetchall(self): return []
            return R()
    execution.routes(FakeConn(), "m1")
    assert len(load_calls) == 1
