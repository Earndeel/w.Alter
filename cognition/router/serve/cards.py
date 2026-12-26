"""The card of a model at a provider: how to use it (docs/PLAN.md lot 2, 22/12/2026).

One place for cache rules (config/model_cards.json), read by the gateway's allocation and, through `walter-router card`,
by Walter Context. Image, video, voice and music cards are assembled from the media files, never copied. Standard
library only: the gateway loads this file by path. An unreadable file gives the prudent default, never an error."""
from __future__ import annotations

import fnmatch
import json
from datetime import datetime, timezone
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1] / "config"
SAFE = {"source": "model_cards.json unreadable", "at": None, "status": "assumed",
        "cache": {"mode": "none", "ttl_s": 0, "min_tokens": 1024, "read_factor": 1.0, "write_factor": 1.0,
                  "shared_prefix": "none"}, "context": {"effective": 64000, "hard": 100000}}
_READ: dict[str, tuple] = {}


def _load(name: str) -> dict:
    path = CONFIG / name
    try:
        stamp = path.stat().st_mtime_ns
        if _READ.get(str(path), (None,))[0] != stamp:
            _READ[str(path)] = (stamp, json.loads(path.read_text()))
        out = _READ[str(path)][1]
        return out if isinstance(out, dict) else {}
    except (OSError, ValueError):
        return {}


def norm(model: str) -> str:
    """`anthropic/claude-opus-5.5` and `claude-opus-5-5` are one model."""
    return str(model or "").lower().rsplit("/", 1)[-1].replace(".", "-")


def _put(out: dict, entry: dict, now: datetime) -> None:
    layers = [entry]
    for c in entry.get("changes") or []:
        try:
            due = datetime.fromisoformat(str(c["at"]).replace("Z", "+00:00")) <= now
        except (KeyError, ValueError, TypeError):
            continue
        layers += [c] if due else []
    for layer in layers:
        for part in ("cache", "context"):
            for k, v in (layer.get(part) or {}).items():
                out[part][k] = v
                fact = {"source": entry.get("source"), "at": entry.get("at"), "status": entry.get("status", "assumed")}
                out["facts"][f"{part}.{k}"] = {**fact, **((entry.get("facts") or {}).get(f"{part}.{k}") or {})}


def _media(model: str, provider: str) -> dict | None:
    m = next((v for k, v in (_load("media_models.json").get("models") or {}).items() if norm(k) == model), None)
    if not m:
        return None
    paths = m.get(provider)
    paths = {k: v for k, v in paths.items() if isinstance(v, str) and "/" in v} if isinstance(paths, dict) else \
        {"id": paths} if isinstance(paths, str) else {}
    schemas = (_load("kie_media_schemas.json").get("models") or {}) if provider == "kie" else {}
    return {"kind": m.get("kind"), "paths": paths, "prompt_style": m.get("prompt_style"), "defaults": m.get("defaults") or {},
            "settings": {p: (schemas[p].get("properties") or {}) for p in dict.fromkeys(paths.values()) if p in schemas},
            "required": {p: (schemas[p].get("required") or []) for p in dict.fromkeys(paths.values()) if p in schemas}}


def card(model: str, provider: str, now: datetime | None = None) -> dict:
    name, provider = norm(model), str(provider or "").split(":", 1)[0]
    now, book = now or datetime.now(timezone.utc), _load("model_cards.json")
    out: dict = {"model_id": name, "provider": provider, "kind": "text", "cache": {}, "context": {}, "facts": {}}
    family = next((f for f in book.get("families") or []
                   if any(fnmatch.fnmatchcase(name, p) for p in f.get("match") or [])), {})
    for entry in (SAFE, book.get("default") or {}, family, (book.get("providers") or {}).get(provider) or {},
                  (book.get("models") or {}).get(f"{name}@{provider}") or {}):
        _put(out, entry, now)
    media = _media(name, provider)
    if media:
        out["kind"], out["media"] = media.pop("kind"), media
    return out


def text_card(c: dict) -> str:
    k = c["cache"]
    lines = [f"{c['model_id']} chez {c['provider']} ({c['kind']})"]
    if c["kind"] == "text":
        lines += [f"cache : {k['mode']}, gardé {k['ttl_s']} s, dès {k['min_tokens']} jetons, relu à {k['read_factor']} × le prix, "
                  f"écrit à {k['write_factor']} ×" + (f" ; dans le quota : relu {k['quota_read_factor']} ×" if "quota_read_factor" in k else ""),
                  f"texte commun à plusieurs demandes : {k['shared_prefix']}",
                  f"contexte : confortable jusqu'à {c['context']['effective']}, maximum {c['context']['hard']}"]
    else:
        m = c["media"]
        lines += [f"chemins : {m['paths']}", f"style de demande : {m['prompt_style']}", f"réglages : {json.dumps(m['settings'], ensure_ascii=False)}"]
    weak = sorted(f for f, v in c["facts"].items() if v["status"] in ("assumed", "conflict"))
    return "\n".join(lines + ([f"à confirmer : {', '.join(weak)}"] if weak and c["kind"] == "text" else []))


def for_target(conn, target: str | None, poste: str | None) -> dict:
    """The card of `model@provider`, or of the route a poste is served by now, completed with the model's own limits."""
    if not target and not poste:
        raise ValueError("model@provider or --poste")
    if poste and poste.startswith("exact:"):
        target, poste = poste[len("exact:"):], None
    if poste or "@" not in target:
        from walter_router.serve import named
        from walter_router.serve.routes import route
        task, _, level = (poste or "").partition("/")
        d = route(conn, "", task, level or None, None) if poste else named.named(conn, target, None, None)
        first = next(iter(d.get("execution") or []), None)
        if not first:
            raise ValueError(f"no route for {poste or target}")
        target, reasoning = f"{first.get('model') or d.get('model_id')}@{first['provider']}", first.get("reasoning")
    else:
        reasoning = None
    model, provider = target.rsplit("@", 1)
    out = card(model, provider)
    row = conn.execute("""select context_length, max_output_tokens, input_modalities, output_modalities, reasoning_efforts
                          from models.model_details where model_id = %s""", (out["model_id"],)).fetchone()
    if row:
        out["context"]["window"], out["context"]["max_output"] = row["context_length"], row["max_output_tokens"]
        out["inputs"], out["reasoning"] = row["input_modalities"], row["reasoning_efforts"] or []
    if poste:
        out["poste"], out["poste_reasoning"] = poste, reasoning
    return out
