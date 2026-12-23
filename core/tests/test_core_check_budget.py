"""guardian/check (core watchdog) keeps inside its time budget (2026-12-23).

Incident: under host pressure the slow probes (`walter-telegram check`, `walter deploy check --json`) ran one after
the other with 90 s + 120 s of their own; the supervisor killed the whole watchdog at its 240 s and recorded
`core:guardian:unreachable` (rc 124) instead of any report. The check must answer valid Incident v1 within its
budget, the stuck probes reported as their own incidents.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

CHECK = Path(__file__).resolve().parent.parent / "guardian" / "check"


def _fake_bin(tmp_path: Path, sleepers: dict[str, str]) -> Path:
    b = tmp_path / "bin"
    b.mkdir()
    # systemctl: everything enabled/active, no failed units
    (b / "systemctl").write_text('#!/bin/sh\ncase "$1" in is-enabled) echo enabled;; is-active) echo active;; esac\n')
    for name, body in sleepers.items():
        (b / name).write_text("#!/bin/sh\n" + body + "\n")
    for f in b.iterdir():
        f.chmod(0o755)
    return b


def _run(tmp_path, sleepers, budget):
    b = _fake_bin(tmp_path, sleepers)
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "WALTER_CORE_CHECK_BUDGET_S": str(budget)}
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, str(CHECK)], capture_output=True, text=True, env=env, timeout=60)
    return r, time.monotonic() - t0


def test_stuck_probes_stay_within_budget_and_are_reported(tmp_path):
    r, took = _run(tmp_path, {"walter-telegram": "sleep 300", "walter": "sleep 300"}, budget=4)
    assert r.returncode == 0, r.stderr
    items = json.loads(r.stdout)
    keys = {i["key"]: i for i in items}
    assert took < 15, took                                    # not 90 s + 120 s
    assert keys["door:telegram"]["evidence"]["rc"] == 124
    assert keys["deploy:unreadable"]["evidence"]["rc"] == 124
    for i in items:
        assert i["version"] == 1 and i["module"] == "core" and i["severity"] in ("info", "warning", "high", "critical")


def test_slow_probes_run_side_by_side(tmp_path):
    door = 'sleep 3; echo \'{"bot": "b", "owners": 1, "engine": true, "state": "s"}\''
    deploy = 'sleep 3; echo \'{"services": [], "repair_plan": {}, "repair_enabled": false}\''
    r, took = _run(tmp_path, {"walter-telegram": door, "walter": deploy}, budget=60)
    assert r.returncode == 0, r.stderr
    keys = {i["key"] for i in json.loads(r.stdout)}
    assert "door:telegram" not in keys and "deploy:unreadable" not in keys
    assert took < 5.5, took                                   # 3 s + 3 s in sequence would be ≥ 6 s
