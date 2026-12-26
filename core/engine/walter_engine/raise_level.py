"""Raising the tier during a turn (Router docs/PLAN.md lot 4, Monsieur 22/12/2026: « qu'il puisse, forcément monter
aussi de palier, s'il y a besoin. Automatiquement »).

The sorting (Context's preflight) reads a message; only the work shows how hard it is. Between two steps the engine
asks `next_level`: one notch up (L1 → L2 → L3), never down, nothing redone — the next step simply runs on
`general/<tier>`, whose concrete model stays the Router's choice. The next request is sorted afresh.

Three triggers: the model asks for it (tool `raise_level`, with its reason); `errors` tool errors in a row that are
the work's own (a service that is down, a refusal or an interruption says nothing about the tier); more than
`steps[tier]` steps on a tier, or its step ceiling, whichever comes first (a turn raises instead of being cut).

What it costs is the context read again by a model whose cache holds nothing of it: tokens × the cache write factor
of the Router's card. Above `heavy_tokens` the early step trigger waits for the ceiling, and the model is told once
that an isolated hard point can go to a stronger sub-agent, which reads its mission only."""
from __future__ import annotations

import asyncio
import json
import re
import time

UP = {"L1": "L2", "L2": "L3"}
OWNER_SET = ("chosen", "named", "asked", "pinned")      # a tier or model Monsieur chose is never changed
LIMITS = {"enabled": True, "errors": 3, "steps": {"L1": 15, "L2": 40}, "heavy_tokens": 150_000}

# a tool that failed because a service did not answer: the tier has nothing to do with it
DOWN = re.compile(
    r"Connect(?:ion)?(?:Error|Refused\w*|Timeout|Reset\w*)|ReadTimeout|TimeoutError|RemoteProtocolError|ServiceUnavailable"
    r"|connection (?:refused|reset|timed out)|temporarily unavailable|service unavailable|network is unreachable"
    r"|name or service not known|could not resolve host|tools are starting|rate.?limit|too many requests"
    r"|\b(?:http|status|code|error)\W{0,3}(?:code\W{0,3})?(?:429|50[234])\b", re.I)

CUT = re.compile(r"^\[(?:interrupted|timed out)", re.M)       # stopped (time limit, Monsieur): not a wrong step either

WHY = {"asked": "à ta demande", "errors": "après plusieurs erreurs d'outils de suite",
       "steps": "la tâche demande plus d'étapes que prévu"}


def limits(conf: dict | None) -> dict:
    c = conf or {}
    return {**LIMITS, **c, "steps": {**LIMITS["steps"], **(c.get("steps") or {})}}


def fresh() -> dict:
    """The turn's own record: where it started, how often it rose, what counts towards the next raise."""
    return {"first": None, "count": 0, "since": 0, "errors": 0, "asked": None, "weight": {}, "hinted": False}


def counts(content: str, meta: dict | None) -> bool:
    """Is this failed result an error of the work itself?"""
    m = meta or {}
    tail = (content or "")[-800:]
    return not (m.get("policy") or m.get("interrupted") or m.get("timeout") or CUT.search(tail) or DOWN.search(tail))


def why(level: str | None, stats: dict, asked: str | None = None, conf: dict | None = None) -> str | None:
    c = limits(conf)
    if level not in UP or not c["enabled"]:
        return None
    if asked:
        return "asked"
    if stats.get("errors", 0) >= int(c["errors"]):
        return "errors"
    if stats.get("ceiling") or (stats.get("steps", 0) > int(c["steps"][level]) and not stats.get("heavy")):
        return "steps"
    return None


def next_level(level: str | None, stats: dict, asked: str | None = None, conf: dict | None = None) -> str | None:
    """The tier of the next step when it must rise, else None. `stats`: errors (in a row), steps (on this tier),
    ceiling (its step ceiling is reached), heavy (reading the context again costs too much for the early trigger)."""
    return UP[level] if why(level, stats, asked, conf) else None


def note(to: str, cause: str) -> str:
    return (f"Palier monté à {to} pour la suite de ce tour ({WHY[cause]}). Repars de ce qui est déjà fait et vérifié, sans "
            "le refaire ; si une approche a échoué, cherche d'abord pourquoi au lieu de la retenter à l'identique.")


def hint(to: str) -> str:
    return (f"Ce tour est long et son contexte est lourd à relire par un modèle plus fort. S'il bute sur un point isolé, confie "
            f"ce point seul à un sous-agent plus fort (`subagent` avec level=\"{to}\" et une mission complète) ; si "
            "c'est tout le travail qui dépasse ton palier, appelle `raise_level` avec la raison.")


CARD_TTL_S = 600.0
_cards: dict[str, tuple[float, dict]] = {}


async def card(poste: str, timeout: float = 5.0) -> dict | None:
    """The Router's card of the model behind a poste (`walter-router card`, ~1.6 s), kept ten minutes; None if unknown."""
    hit = _cards.get(poste)
    if hit and time.monotonic() - hit[0] < CARD_TTL_S:
        return hit[1]
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec("walter-router", "card", "--poste", poste, "--json",
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
        d = json.loads(out)
        if not isinstance(d.get("cache"), dict):
            return None
        _cards[poste] = (time.monotonic(), d)
        return d
    except (OSError, ValueError, AttributeError, asyncio.TimeoutError):
        return None
    finally:
        if proc is not None and proc.returncode is None:
            proc.kill()


async def write_factor(poste: str, timeout: float = 5.0) -> float | None:
    """Cache write factor of the model behind a Router poste, from its card."""
    cache = (await card(poste, timeout) or {}).get("cache")
    return float(cache.get("quota_write_factor") or cache.get("write_factor") or 1.0) if cache else None
