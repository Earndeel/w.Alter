"""Every model the owner's subscriptions contain, whether the gateway already serves it or not (owner, 2026-12-22).

Learned the hard way: the yield Pareto started from the models already plugged in, so Gemini Helium and Hydrogen,
included in Google AI Pro and scored by AA, stayed invisible until the owner named them. The start is now the account's
own catalogue, read by each cycle (snapshots `codex`, `claude_pro`, `antigravity`). Read-only.

status: `service` = offered to the Router; `candidate` = callable by our tests only; `unverified` = included, never tried."""
from __future__ import annotations

from walter_router import instance
from walter_router.analysis import identity
from walter_router.analysis import select as sel

SOURCES = {"codex": "codex", "claude_pro": "claude-pro", "antigravity": "antigravity"}   # snapshot kind -> route provider
SETTINGS = {"claude-pro": "claude_subscription", "antigravity": "antigravity_subscription"}
OTHER_METER = {"antigravity": ("claude-", "gpt-")}   # these run on a separate quota of the same plan, not measured


def split(key: str) -> tuple[str, str]:
    """A catalogue id -> (model_id, level or ''): `gemini-helium-low` -> (gemini-helium, low), `gpt-6.2-sol` -> gpt-6-2-sol."""
    base = key.replace(".", "-")
    for level in identity.TIERS:
        if base.endswith("-" + level):
            return identity.canon(base[: -len(level) - 1]), level
    return identity.canon(base), ""


def _gateway() -> dict:
    import json
    from pathlib import Path
    path = instance._walter("config", "llm", "gateway.json")
    return json.loads(Path(path).read_text()) if path else {}


def models(conn) -> dict[tuple[str, str], dict]:
    """(provider, model_id) -> {status, levels: set or None when the catalogue does not list them}"""
    from walter_router.plan import subscriptions
    conf = _gateway()
    excluded: dict[str, set] = {}
    for s in subscriptions.load():
        if not s.get("retired"):
            # an exclusion holds for the model's whole line: Fable 5.1 left out of Pro means Fable 5.2 is too, until said otherwise
            excluded.setdefault(s["route_provider"], set()).update(sel._family(m)[0] for m in s.get("excluded") or {})
    offered = {(o["provider"], m) for m, offers in sel.load_offers(conn, sel.latest_snapshots(conn)).items() for o in offers
               if o["access"] == "subscription" and o["interface"] == "chat"}
    out: dict = {}
    for row in conn.execute("""select l.kind, s.raw from models.latest_snapshots l join models.snapshots s using (snapshot_id)
                               where l.kind = any(%s)""", (list(SOURCES),)).fetchall():
        provider = SOURCES[row["kind"]]
        candidates = {split(m)[0] for m in (conf.get(SETTINGS.get(provider, "")) or {}).get("candidate_models") or []}
        for key in row["raw"].get("catalogue_models") or row["raw"].get("models") or []:
            model, level = split(key)
            if key.startswith(OTHER_METER.get(provider, ("\0",))) or sel._family(model)[0] in excluded.get(provider, ()):
                continue
            entry = out.setdefault((provider, model), {"levels": set(), "status": (
                "service" if (provider, model) in offered else "candidate" if model in candidates else "unverified")})
            if level:
                entry["levels"].add(level)
    return out


def to_test(points: list[dict], bench: dict, floor: float, answers: int) -> list[dict]:
    """Included models worth one pass of our benchmark: on or near the overall frontier, or on or near the frontier of
    their OWN subscription (that is where fallbacks come from), and not judged yet. Best-yielding level first."""
    done = {(p, m) for (p, m, _), b in bench.items() if b["answered"] >= answers}
    return [p for p in sorted(points, key=lambda p: -p["per_dollar"])
            if p["score"] >= floor and p["status"] != "service" and (p["provider"], p["model_id"]) not in done
            and (p["frontier"] or p["near"] or p["own_frontier"])]
