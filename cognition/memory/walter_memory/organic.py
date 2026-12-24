"""Memory V1 switches (`config/organic.toml`, instance override first) — read once per process, safe defaults."""
from __future__ import annotations

import subprocess
import tomllib
from functools import lru_cache
from pathlib import Path

DEFAULTS = {"generations": {"enforce": True}, "extraction": {"mode": "active"}, "working_memory": {"mode": "shadow"},
            "consolidation": {"mode": "shadow", "poste": "general/L3"},
            "episodes": {"mode": "active", "every_s": 600, "plans_every_s": 1800, "plans_per_run": 20, "attest": True},
            "periods": {"tz": "UTC"},
            "history": {"sources": [], "events": 160, "workers": 3, "subscription": "openai-plus", "ceiling": 75, "margin": 10},
            "tranches": {"understand": "manual"},
            "initial": {}, "investigation": {}, "understanding": {}, "extraction_pace": {}, "media": {},
            "privacy": {"cloud_context": "cloud_allowed", "pseudonymise": True, "kardex_cloud": "policy"},
            "stages": {},
            "quota_share": {},     # subscription -> points of its week Memory's background work may use (quota.memory_share)
            "rules": {"always": "all", "relevance_only_channels": ["contact"], "relevance_only_subjects": ["project:"]},
            "kardex": {"certainty": "off",       # 23/12: how sure a fact is, said to the reader (certainty.py)
                       "drawers": "off"},        # 23/12: a person served by what the question opens (persona.py)
            "nature": {"extraction": "v3", "restitution": "rules"},
            "reconcile": {"mode": "decision", "candidates": 5, "batch": 12, "min_confidence": 0.5,
                          "state_ttl_days": 7}}

# The model-driven stages of the organic chain, each with its own switch (A2, 2026-11-19). A stage absent from
# [stages] follows [extraction] mode (the single switch of 2026-11-14), so an older config keeps its meaning.
STAGES = ("extraction", "catchup", "reconcile_existing", "retype", "episode_summaries",
          "reconsolidation_universal", "understanding", "investigation", "history")


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


@lru_cache(maxsize=1)
def settings() -> dict:
    shipped = Path(__file__).resolve().parent.parent / "config" / "organic.toml"
    try:
        base_data = tomllib.loads(shipped.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        base_data = {}
    inst_path = None
    try:
        inst_path = subprocess.run(["walter", "instance", "config", "memory", "organic.toml"], capture_output=True,
                                   text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    inst_data: dict = {}
    if inst_path and Path(inst_path).resolve() != shipped.resolve():
        try:
            inst_data = tomllib.loads(Path(inst_path).read_text())
        except (OSError, tomllib.TOMLDecodeError):
            inst_data = {}
    merged = _deep_merge(base_data, inst_data)
    return {k: _deep_merge(v, merged.get(k) or {}) for k, v in DEFAULTS.items()}


def stage(name: str) -> dict:
    """{"mode": "active" | "paused", "from": "stages" | "extraction"}: [stages] <name>, else [extraction] mode
    (owner, 2026-11-14: one pause for L3 extraction and run-episode summaries). Raw events
    keep being ingested and indexed under any pause; what a paused stage would have done is taken up on resume."""
    if name not in STAGES:
        raise KeyError(f"unknown stage {name!r} (one of {', '.join(STAGES)})")
    own = (settings().get("stages") or {}).get(name)
    if own is None and name == "investigation":     # the deep readings follow the cards unless they have their own word
        return stage("understanding")
    mode = own if own is not None else settings().get("extraction", {}).get("mode", "active")
    return {"mode": "paused" if str(mode) == "paused" else "active", "from": "stages" if own is not None else "extraction"}


def paused(name: str) -> bool:
    return stage(name)["mode"] == "paused"


def stages() -> dict:
    return {n: stage(n) for n in STAGES}


def extraction_paused() -> bool:
    """The L3 extraction stage (kept name: callers and tests of the 2026-11-14 switch)."""
    return paused("extraction")


def enabled(section: str, key: str = "enforce") -> bool:
    return bool(settings().get(section, {}).get(key, False))
