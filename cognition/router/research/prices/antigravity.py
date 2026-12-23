"""Google AI Pro through the official Antigravity CLI: the account's model list, as offers the instance qualified."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

from walter_router import instance
from walter_router.research.web import now


def settings() -> dict:
    """Runtime bindings live in the active instance's llm gateway settings."""
    path = instance._walter("config", "llm", "gateway.json")
    return (json.loads(Path(path).read_text()).get("antigravity_subscription") or {}) if path else {}


def _path(value: str) -> str:
    return str(instance._expand(value))


def base_id(cli_id: str) -> str:
    """Offer key of a CLI id: the reasoning level is a route parameter (same rule as walter-llm's adapter)."""
    import re
    return re.sub(r"-(low|medium|high|xhigh)$", "", re.sub(r"-thinking$", "", cli_id))


def source_antigravity():
    """`agy models` (the CLI's own read of the account); only instance-qualified models become executable offers."""
    conf = settings()
    if not conf.get("enabled"):
        return {"models": [], "catalogue_models": [], "enabled": False}, now(), "Antigravity CLI (disabled)"
    home = _path(conf["home"])
    out = subprocess.run([_path(conf["cli"]), "models"], capture_output=True, text=True, timeout=120, cwd=home,
                         env={"HOME": home, "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, stdin=subprocess.DEVNULL)
    ids = [line.split("\t", 1)[0].strip() for line in out.stdout.splitlines() if "\t" in line]
    if out.returncode or not ids:
        raise ValueError("antigravity_catalogue_unavailable")   # signed out, or CLI changed: never an empty catalogue
    verified = set(conf.get("verified_models") or [])
    models = sorted({base_id(i) for i in ids if i in verified})
    return {"models": models, "catalogue_models": ids,
            "efforts": {m: sorted({i.rsplit("-", 1)[1] for i in ids if i in verified and base_id(i) == m
                                   and i.rsplit("-", 1)[1] in ("low", "medium", "high", "xhigh")}) for m in models}}, \
        now(), "agy models (Antigravity CLI)"


def read_usage() -> list[dict]:
    """Live quota windows of the account (`agy usage --json`, the CLI's own read; no token is ever read here).
    The Gemini group (Neon, Carbon, Hydrogen, Orchestrator) is the meter the Router routes on: weekly + 5-hour
    (window `session`); the Claude/GPT group, a separate pair of windows, rides along in `detail`."""
    from datetime import datetime
    conf = settings()
    home = _path(conf["home"])
    out = subprocess.run([_path(conf["cli"]), "usage", "--json"], capture_output=True, text=True, timeout=60, cwd=home,
                         env={"HOME": home, "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, stdin=subprocess.DEVNULL)
    groups = ((json.loads(out.stdout or "{}").get("command") or {}).get("data") or {}).get("groups") or []
    if out.returncode or not groups:
        raise ValueError("antigravity_usage_unavailable")   # signed out, or CLI changed: no reading rather than a fake 0 %

    def bucket(group: dict, window: str) -> dict | None:
        return next((b for b in group.get("buckets") or [] if b.get("window") == window), None)

    def reset(b: dict):
        t = b.get("reset_time") or ""
        return None if not t or t.startswith("1970") else datetime.fromisoformat(t.replace("Z", "+00:00"))

    gemini = next((g for g in groups if g.get("name", "").lower().startswith("gemini")), None)
    if not gemini:
        raise ValueError("antigravity_usage_no_gemini_group")
    others = {g.get("name"): {b.get("window"): round(100 * (1 - float(b.get("remaining_fraction", 1))), 2)
                              for b in g.get("buckets") or []} for g in groups if g is not gemini}
    rows = []
    for window, name in (("weekly", "weekly"), ("5h", "session")):
        b = bucket(gemini, window)
        if b is None:
            continue
        rows.append({"window": name, "used_percent": round(100 * (1 - float(b.get("remaining_fraction", 1))), 2),
                     "resets_at": reset(b), "detail": {"group": gemini.get("name"), "other_groups": others}})
    if not rows:
        raise ValueError("antigravity_usage_no_windows")
    return rows
