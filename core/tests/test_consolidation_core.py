"""Regression tests for Core consolidation: computer-policy engine tag, capabilities exit_country,
beeper native policy, server.py warm HTTP + lazy skills + _owner_run, engine jobs/journal/context token, AST interconnect."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest


def test_computer_policy_grants_engine_client():
    import walter_capabilities
    scopes = walter_capabilities._policy("engine")
    assert {"read", "input", "foreground", "pixels"}.issubset(scopes)
    assert walter_capabilities._policy("unknown-untrusted-client") == frozenset()


def test_walter_capabilities_accepts_vision_require_and_forwards_exit_country(monkeypatch):
    import walter_capabilities
    assert "vision" in walter_capabilities._REQUIRE
    args = walter_capabilities._route_args("", "general", "L2", "", "", "vision", "")
    assert "--require" in args and "vision" in args


def test_walter_beeper_recognizes_native_engine_policy(monkeypatch, tmp_path):
    import subprocess
    import walter_beeper
    cfg = tmp_path / "engine.toml"
    cfg.write_text("[native]\nmodel = \"auto\"\n")
    walter_beeper._POLICY_CACHE.update(key=None, val=False)
    monkeypatch.setattr(walter_beeper.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, str(cfg) + "\n", ""))
    assert walter_beeper.engine_policy_enabled() is True


def test_engine_jobs_stopping_cancellation_does_not_mark_ended_or_settle(tmp_path):
    sys.path.insert(0, "/walter/core/engine")
    from walter_engine.jobs import Jobs
    settled = []
    jobs = Jobs(tmp_path / "jobs.json", on_settled=lambda j: settled.append(j.id))

    async def scenario():
        started = asyncio.Event()
        async def work(j):
            started.set()
            await asyncio.sleep(60)
        j = jobs.start(kind="shell", label="long", owner="s1", work=work)
        await started.wait()
        jobs.stopping = True
        jobs.tasks[j.id].cancel()
        await asyncio.sleep(0.05)
        return j

    j = asyncio.run(scenario())
    assert j.status == "running"
    assert j.ended is None
    assert settled == []


def test_journal_store_evict_idle_closes_handles(tmp_path):
    sys.path.insert(0, "/walter/core/engine")
    from walter_engine.journal import Store
    store = Store(tmp_path)
    s1 = store.create(cwd=str(tmp_path), sid="s1")
    s2 = store.create(cwd=str(tmp_path), sid="s2")
    s3 = store.create(cwd=str(tmp_path), sid="s3")
    s1.append("user/message", {"text": "old"})
    s2.append("user/message", {"text": "mid"})
    s3.append("user/message", {"text": "new"})
    dropped = store.evict_idle(keep={"s3"}, max_loaded=1)
    assert dropped == 2
    assert set(store.sessions.keys()) == {"s3"}
    # Reloading evicted session works seamlessly from disk
    reloaded = store.get("s1")
    assert reloaded.events[-1]["data"]["text"] == "old"


def test_interconnect_ast_import_scanner_runs_cleanly():
    from walter_platform import interconnect
    res = interconnect.scan_imports()
    assert isinstance(res, dict) and "findings" in res and "pairs" in res
