"""The Router's card of the model a conversation runs on (Router docs/PLAN.md lot 2, 22/12/2026): cache rules and
budgets come from `walter-router card`, kept `router_ttl_s` on disk. The `[[model]]` profiles stay the fallback:
Router absent or slower than TIMEOUT_S = the decision of before. Past the TTL the copy in hand serves and a detached
process refreshes it, so the Router is on a message's path only the first time a model is seen."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .config import Config, Profile, preflight_settings

TIMEOUT_S = 2.0
RETRY_S = 60.0        # after a failure, the fallback serves this long before the Router is asked again


def _path() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "walter-context" / "cards.json"


def _read() -> dict:
    try:
        out = json.loads(_path().read_text())
        return out if isinstance(out, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(key: str, row: dict) -> None:
    path = _path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({**_read(), key: row}, ensure_ascii=False))
        tmp.replace(path)
    except OSError:
        pass


def ask(key: str, timeout: float = TIMEOUT_S) -> dict | None:
    """`route:<provider>/<model>` or `poste:<task>/<level>` → the card, kept on disk; None when the Router cannot say."""
    kind, _, name = key.partition(":")
    if kind == "route":
        provider, _, model = name.partition("/")
        target = [f"{model}@{provider}"]
    else:
        target = ["--poste", name]
    try:
        out = subprocess.run(["walter-router", "card", *target, "--json"], capture_output=True, text=True, timeout=timeout)
        found = json.loads(out.stdout) if out.returncode == 0 else None
        found = found if isinstance(found, dict) and found.get("cache") else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        found = None
    old = _read().get(key) or {}
    if found:
        _write(key, {"at": time.time(), "card": found})
    else:                                             # a card already known outlives a Router outage
        _write(key, {"at": old.get("at", 0), "card": old.get("card"), "failed": time.time()})
    return found or old.get("card")


def get(key: str) -> dict | None:
    row, now = _read().get(key) or {}, time.time()
    waiting = now - float(row.get("failed") or 0) < RETRY_S
    if not row.get("card"):
        return None if waiting else ask(key)
    if now - float(row["at"]) > float(preflight_settings()["router_ttl_s"]) and not waiting:
        root = Path(__file__).resolve().parents[1]
        try:
            subprocess.Popen([sys.executable, "-m", "walter_context.cards", key], cwd=root,
                             env={**os.environ, "PYTHONPATH": str(root)}, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass
    return row["card"]


def profile_for(cfg: Config, model: str, poste: str | None = None, route: str | None = None,
                route_poste: str | None = None) -> tuple[Profile, str, bool]:
    """(profile, the card it comes from, may the cache still be warm). Same tier as the last answer = the card of the
    route that gave it; another tier = the card of the model about to serve, whose cache holds nothing of this."""
    same = not poste or not route_poste or poste == route_poste
    key = f"route:{route}" if route and same else f"poste:{poste}" if poste else None
    fallback = cfg.profile(model)
    c = get(key) if key else None
    try:
        cache, context = c["cache"], c["context"]
        return Profile(match=f"{c['model_id']}@{c['provider']}", effective_budget=int(context["effective"]),
                       hard_budget=int(context["hard"]), cache=cache["mode"], cache_ttl_s=float(cache["ttl_s"]),
                       cached_cost=float(cache.get("quota_read_factor", cache["read_factor"])),
                       write_cost=float(cache.get("quota_write_factor", cache["write_factor"]))), \
            f"{c['model_id']}@{c['provider']}", same
    except (TypeError, KeyError, ValueError):
        return fallback, f"fallback:{fallback.match}", same


if __name__ == "__main__":
    ask(sys.argv[1], timeout=20.0)
