"""Settings of the voice door: shipped defaults (core/config/voice.toml) overridden key by key by the instance
(@instance/config/core/voice.toml). Paths written `@instance/...` are resolved through `walter instance`, never
hardcoded."""
from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path

SHIPPED = Path(__file__).resolve().parents[3] / "config" / "voice.toml"


def _walter(*args: str) -> str:
    return subprocess.run(["walter", *args], check=True, capture_output=True, text=True, timeout=20).stdout.strip()


def merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = {**out.get(k, {}), **v} if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(shipped: Path = SHIPPED, instance_file: Path | None = None, instance_root: Path | None = None) -> dict:
    cfg = tomllib.loads(shipped.read_text()) if shipped.is_file() else {}
    if instance_file is None:
        try:
            instance_file = Path(_walter("instance", "config", "core", "voice.toml"))
        except (OSError, subprocess.SubprocessError):
            instance_file = None
    if instance_file and instance_file.is_file() and instance_file.resolve() != shipped.resolve():
        cfg = merge(cfg, tomllib.loads(instance_file.read_text()))
    root = instance_root or Path(_walter("instance", "path"))

    def expand(v):
        if isinstance(v, str) and v.startswith("@instance/"):
            return str(root / v[len("@instance/"):])
        if isinstance(v, dict):
            return {k: expand(x) for k, x in v.items()}
        if isinstance(v, list):
            return [expand(x) for x in v]
        return v
    cfg = expand(cfg)
    cfg["_instance_root"] = str(root)
    owner = cfg.setdefault("owner", {})
    owner["ids"] = [int(x) for x in owner.get("ids", [])]
    owner["chat"] = int(owner.get("chat") or (owner["ids"][0] if owner["ids"] else 0))
    return cfg


def read_token(path: str, name: str | None = None) -> str:
    """A loopback token from a 0600 instance file: either the bare token or `NAME=value` lines."""
    text = Path(path).read_text()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            if name is None or k.strip() == name:
                return v.strip().strip('"')
        elif name is None:
            return line
    raise KeyError(f"no token in {path}")
