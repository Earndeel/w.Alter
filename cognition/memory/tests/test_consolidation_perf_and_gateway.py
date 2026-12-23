"""Regression tests for Memory consolidation: organic merge/defaults, caching, search keywords, bus backoff, warm gateway."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


def test_organic_neutral_defaults_without_instance(monkeypatch, tmp_path):
    import importlib
    from walter_memory import organic
    importlib.reload(organic)
    organic.settings.cache_clear()
    monkeypatch.setattr(organic.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0, "", ""))
    try:
        s = organic.settings()
        assert s["privacy"]["cloud_context"] == "cloud_allowed"
        assert s["privacy"]["pseudonymise"] is True
        assert s["privacy"]["kardex_cloud"] == "policy"
        assert s["periods"]["tz"] == "UTC"
        # Deep merge still preserves shipped keys from config/organic.toml
        assert s["nature"]["extraction"] == "v4"
        assert s["media"]["audio"] == "on"
    finally:
        organic.settings.cache_clear()


def test_organic_instance_override_deep_merges(monkeypatch, tmp_path):
    import importlib
    from walter_memory import organic
    importlib.reload(organic)
    inst_toml = tmp_path / "organic.toml"
    inst_toml.write_text('[privacy]\ncloud_context = "local_only"\npseudonymise = false\n[periods]\ntz = "Asia/Bangkok"\n')
    organic.settings.cache_clear()
    monkeypatch.setattr(organic.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0, str(inst_toml) + "\n", ""))
    try:
        s = organic.settings()
        assert s["privacy"]["cloud_context"] == "local_only"
        assert s["privacy"]["pseudonymise"] is False
        # Unoverridden keys from shipped organic.toml remain intact!
        assert s["privacy"]["kardex_cloud"] == "policy"
        assert s["periods"]["tz"] == "Asia/Bangkok"
        assert s["stages"]["extraction"] == "active"
    finally:
        organic.settings.cache_clear()


def test_owner_profile_is_cached(monkeypatch, tmp_path):
    from walter_memory import context, purge
    calls = []
    context._owner_profile.cache_clear()
    purge._INSTANCE_ROOT_CACHE.clear()
    monkeypatch.setenv("WALTER_INSTANCE", str(tmp_path))

    def fake_run(*a, **k):
        calls.append(a[0])
        return subprocess.CompletedProcess(a[0], 0, str(tmp_path) + "\n", "")

    monkeypatch.setattr(purge.subprocess, "run", fake_run)
    try:
        p1 = context._owner_profile()
        p2 = context._owner_profile()
        p3 = context._owner_profile()
        assert p1 == p2 == p3 == tmp_path / "profile" / "USER.md"
        assert len(calls) == 1
    finally:
        context._owner_profile.cache_clear()
        purge._INSTANCE_ROOT_CACHE.clear()


def test_gateway_warm_runs_and_search_routes(monkeypatch):
    from walter_memory import gateway, runs, search
    monkeypatch.setattr(gateway, "TOKEN", "test-tok")
    monkeypatch.setattr(runs, "find", lambda **kw: {"run_id": kw.get("run_id") or "r1", "status": "open", "privacy_class": "cloud_allowed"})
    monkeypatch.setattr(runs, "show", lambda rid: {"run": {"run_id": rid, "origin": {"channel": "owner"}}})
    monkeypatch.setattr(runs, "update", lambda rid, **kw: {"run_id": rid, "task": "attached"})
    monkeypatch.setattr(search, "search", lambda q, **kw: [
        {"occurred_at": "2026-12-16", "source": "walter", "label": "fact", "actor": "owner",
         "text": "hello world", "kind": "derived", "ref_id": "abc", "generation": "g1", "latency_ms": 12}
    ])

    client = TestClient(gateway.app)
    hdr = {"Authorization": "Bearer test-tok"}
    assert client.get("/v1/runs/find?run_id=r1&open_only=true").status_code == 401
    r_find = client.get("/v1/runs/find?run_id=r1&open_only=true", headers=hdr)
    assert r_find.status_code == 200 and r_find.json()["run_id"] == "r1"
    r_show = client.get("/v1/runs/r1", headers=hdr)
    assert r_show.status_code == 200 and r_show.json()["run"]["run_id"] == "r1"
    r_upd = client.post("/v1/runs/update", json={"run_id": "r1", "level": "L2"}, headers=hdr)
    assert r_upd.status_code == 200 and r_upd.json()["ok"] is True
    r_srch = client.post("/v1/search", json={"query": "hello", "limit": 5}, headers=hdr)
    assert r_srch.status_code == 200 and r_srch.json()[0]["typed_ref"] == "derived:abc"


def test_public_facade_exports():
    from walter_memory import public
    for name in ("bus", "runs", "logs", "llm", "views", "context", "privacy", "search", "organic"):
        assert hasattr(public, name)
