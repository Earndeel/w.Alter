"""The message's elements, each at its own depth (Decision contract « focus », OBSERVATION ONLY since 06/12/2026).

Monsieur, 06/12/2026: « Je valide l'introduction du contrat multi-éléments en observation, sans effet immédiat sur le
contexte de production. Conserve un seul appel initial à D1.2 Ultra. » Each relevant element gets its nature, its
identity or reference, its depth and, when needed, its time span; the spheres he excludes himself are told apart from
what Decision merely left out (that never forbids a later read); privacy rules stay independent and first.

Asked in the turn's single decision call (readings of layer `observation`: context.focus, context.focus_deep,
context.focus_exact, context.exclude, verbatim passages of the message). Everything else here is deterministic and
reuses Memory: the entities Memory already resolved for the plan, the dates the same call read, the owner's dimensions
(walter_memory.understanding.owner_aspect, local embeddings). The result is only written to
@instance/state/context/focus/observe-<day>.jsonl (0600), in the background, after the plan: nothing reads it to build
a pack until Monsieur activates it.

Three scales stay apart: the plan's level L0–L4 is the ceiling of the whole (an element's depth is served at most at
the level's depth), the Router's L1–L3 is the model's power, decision.effort the engine's budget. Observed beside it
(06/12): `served_if_exact_kept` = an element asked word for word keeps its own originals under any level.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

MAX_ELEMENTS = 5          # prepared up front; the model still reads any other element itself (memory_view, memory_search)
FOUND_MIN = 0.5
# Memory's depths (plan.DEPTHS); "synthesis" is what an understanding serves, "sources" = the exact originals
ASKED = {"exact": "sources", "deep": "details", "plain": "overview"}
ORDER = ("index", "overview", "synthesis", "details", "sources")
CEILING = {"L0": "index", "L1": "index", "L2": "overview", "L3": "details", "L4": "sources"}
SIGNALS = {"focus": "context.focus", "deep": "context.focus_deep", "exact": "context.focus_exact",
           "exclude": "context.exclude"}
OWNER_WORDS = re.compile(r"(?i)\b(?:mon|ma|mes|moi|my|mine|j[e']|me)\b")
ENTITY_NATURE = {"person": "person", "project": "project", "component": "project", "tool": "project",
                 "organization": "organisation", "place": "place", "conversation": "conversation"}


def _fold(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", (s or "").lower()) if not unicodedata.combining(c))


def _overlap(a: str, b: str) -> bool:
    fa, fb = _fold(a).strip(), _fold(b).strip()
    return bool(fa and fb) and (fa in fb or fb in fa)


def spans(signals: dict, key: str, message: str) -> list[str]:
    out = []
    for sp in ((signals.get(SIGNALS[key]) or {}).get("spans") or []):
        text = sp.get("text") if isinstance(sp, dict) else None
        found = sp.get("found") if isinstance(sp, dict) else None
        if not isinstance(text, str) or not text.strip() or text not in (message or ""):
            continue                     # an element is a passage of the message, checkable, or it is not one
        if isinstance(found, (int, float)) and found < FOUND_MIN:
            continue
        if not any(_fold(text) == _fold(t) for t in out):
            out.append(text)
    return out


YEARS_ONLY = re.compile(r"(?i)(?:(?:en|de|du|entre|et|à|a|-|–|depuis|jusqu.en|from|to|and|in)\s*)*(?:19[5-9]\d|20\d\d)"
                        r"(?:\s*(?:et|à|a|-|–|and|to)\s*(?:19[5-9]\d|20\d\d))*")


def _before(text: str, message: str, width: int = 8) -> str:
    """The few characters before the element in the message (« ma » carrière: the call may give the noun alone)."""
    at = (message or "").find(text)
    return message[max(0, at - width):at] if at > 0 else ""


def _horizon(text: str, plan, message: str) -> dict | None:
    """The element's own span (a date read inside it, or years written in it), else the message's span, said as such."""
    from .retrieval import period_of
    dates = [d for d in ((plan.get("observations") or {}).get("dates") or []) if _overlap(d.get("text", ""), text)]
    own = period_of(SimpleNamespace(observations={"dates": dates}), text)
    if own:
        return {"since": own[0], "until": own[1], "from": "element"}
    whole = period_of(SimpleNamespace(observations=plan.get("observations") or {}), message)
    return {"since": whole[0], "until": whole[1], "from": "message"} if whole else None


def nature(text: str, plan: dict, message: str = "") -> dict:
    """What the element is and which reference designates it, from what Memory and the call already read."""
    for e in plan.get("entities") or []:
        if e.get("entity_id") and e.get("status") in ("certain", "probable", "ambiguous") and _overlap(e.get("ref", ""), text):
            return {"nature": ENTITY_NATURE.get(e.get("type") or "", "entity"), "ref": e["entity_id"],
                    "name": e.get("name"), "status": e["status"], "by": "memory.entities"}
    obs = plan.get("observations") or {}
    for d in obs.get("dates") or []:             # the element is (part of) a date the call read: a period
        if d.get("text") and _fold(text).strip() in _fold(d["text"]):
            return {"nature": "period", "ref": d.get("date"), "end": d.get("end"), "status": "certain", "by": "dates"}
    if YEARS_ONLY.fullmatch(text.strip()):       # « 2014 et 2021 » without a date read: the years written
        from .retrieval import period_of
        span = period_of(None, text)
        if span:
            return {"nature": "period", "ref": span[0], "end": span[1], "status": "certain", "by": "years"}
    for key, nat in (("people", "person"), ("places", "place")):
        if any(_overlap(o.get("text", ""), text) for o in obs.get(key) or []):
            return {"nature": nat, "ref": None, "status": "unresolved", "by": key}
    if OWNER_WORDS.search(text) or OWNER_WORDS.search(_before(text, message)):
        try:
            from walter_memory.understanding import owner_aspect
            a = owner_aspect(text)
        except Exception as exc:  # noqa: BLE001 — Memory unreadable: the element stays a sphere, said
            a = {"error": f"{type(exc).__name__}"}
        if a and a.get("key"):
            return {"nature": "dimension", "ref": a["key"], "status": a["status"], "by": "owner_aspect",
                    "candidates": [k for k, _ in a.get("candidates") or []][:3]}
    return {"nature": "sphere", "ref": None, "status": "unresolved", "by": "default",
            **({"domain": plan["domains"][0]} if plan.get("domains") else {})}


def elements(signals: dict, message: str, plan: dict) -> dict:
    """{elements, excluded_by_owner, open, level, ceiling}: see the module's docstring."""
    focus, deep, exact = (spans(signals, k, message) for k in ("focus", "deep", "exact"))
    excluded = spans(signals, "exclude", message)
    level = plan.get("level") or "L0"
    ceiling = CEILING.get(level, "index")
    texts = list(focus)
    for t in deep + exact:               # an element asked in depth is an element
        if not any(_overlap(t, x) for x in texts):
            texts.append(t)
    out = []
    for t in texts:
        if any(_overlap(t, x) for x in excluded):
            continue                     # he left it out himself
        asked = ASKED["exact"] if any(_overlap(t, x) for x in exact) else \
            ASKED["deep"] if any(_overlap(t, x) for x in deep) else ASKED["plain"]
        served = min(asked, ceiling, key=ORDER.index)
        # compared in observation (Monsieur 06/12: « une citation exacte peut nécessiter les originaux sans justifier
        # un contexte global volumineux »): the level would cap the whole, not the exactness of one element — its
        # own originals only, whatever the level; the other elements keep the ceiling
        alt = asked if asked == ASKED["exact"] else served
        out.append({"text": t, **nature(t, plan, message), "depth": asked, "served": served,
                    **({"served_if_exact_kept": alt} if alt != served else {}),
                    **({"horizon": h} if (h := _horizon(t, plan, message)) else {})})
    return {"elements": out[:MAX_ELEMENTS], **({"beyond": [e["text"] for e in out[MAX_ELEMENTS:]]} if len(out) > MAX_ELEMENTS else {}),
            "excluded_by_owner": [{"text": t, **nature(t, plan, message)} for t in excluded],
            "open": "anything else stays reachable during the turn (not chosen ≠ forbidden); privacy rules apply first",
            "level": level, "ceiling": ceiling}


_FOLDER: list = []


def _folder() -> Path | None:
    if not _FOLDER:
        import subprocess
        try:
            root = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            root = ""
        _FOLDER.append(Path(root) / "state" / "context" / "focus" if root else None)
    return _FOLDER[0]


def observe(signals: dict, message: str, plan: dict, turn_id: str | None, session: str | None) -> dict | None:
    """Compute the elements and append them to the day's observation file. Never raises (a background task)."""
    t0 = time.perf_counter()
    try:
        asked = any((signals.get(s) or {}).get("spans") for s in SIGNALS.values())
        row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "turn_id": turn_id, "session": session,
               "asked": [s for s in SIGNALS.values() if s in signals], "domains": plan.get("domains"),
               "personal": plan.get("personal"), **(elements(signals, message, plan) if asked else {"elements": []})}
    except Exception as exc:  # noqa: BLE001 — an observation never touches the turn
        row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "turn_id": turn_id,
               "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    row["ms"] = round((time.perf_counter() - t0) * 1000)
    folder = _folder()
    if folder is not None:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.chmod(folder, 0o700)
            path = folder / f"observe-{datetime.now(timezone.utc):%Y-%m-%d}.jsonl"
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass
    return row
