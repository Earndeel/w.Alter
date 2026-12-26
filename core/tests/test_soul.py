"""Unit tests for walter-soul (core/identity/bin/walter-soul) rendering, sync, drift protection and check."""
from __future__ import annotations

import subprocess
from pathlib import Path

SOUL_BIN = Path("/walter/core/identity/bin/walter-soul")


def test_walter_soul_exists_and_shows_usage():
    assert SOUL_BIN.is_file()
    r = subprocess.run(["python3", str(SOUL_BIN), "--help"], capture_output=True, text=True, timeout=15)
    out = r.stdout + r.stderr
    assert "render" in out and "sync" in out and "check" in out


def test_walter_soul_render_engine_and_agent():
    for target in ("engine", "engine-conduct", "agent"):
        r = subprocess.run(["python3", str(SOUL_BIN), "render", target], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, f"render {target} failed: {r.stderr}"
        assert len(r.stdout.strip()) > 20
        assert "{{owner." not in r.stdout


def test_walter_soul_path_agent_returns_existing_file():
    r = subprocess.run(["python3", str(SOUL_BIN), "path", "agent"], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0
    p = Path(r.stdout.strip())
    assert p.is_file()
