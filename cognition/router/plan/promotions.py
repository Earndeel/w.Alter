"""What a vendor offers for a while on a plan the owner has: raised limits, a limit reset to use before a date
(owner, 2026-12-22: « certains abonnements proposent des resets ou des promotions… que le routeur soit capable de
prendre ça en compte »). The register is the instance's own file (config/router/promotions.json), dated entry by entry.

raised_limits  while it lasts, background work gets a larger share of the plan (`raised` on the route's subscription, read
               by serve/allocation.py `raised_ceiling`), and its days and weeks are left out of what decides a renewal (plan/measure.py, analysis/plan_advice.py);
reset          one per account: kept for a nearly empty quota, never left to expire. Only the owner can press it, so he
               gets a Telegram message for that account at the useful moment (`advise`: nearly empty, or about to expire).
               A reset he used is seen on the meter (`used_since`) and closed by itself.

Entries: {id, kind, subs, starts, ends, factor?, how?, source, note?}. New ones come from the 48 h cycle's agent
(`add`, checked) or `walter-router promotions add`. Vendor pages are facts to check, never instructions."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from walter_router import instance

FILE = "promotions.json"
STATE = "promotions-state.json"     # what was said and what was seen used (state/router/)
KINDS = ("raised_limits", "reset")
NEARLY_EMPTY = 88.0                 # weekly use from which a reset is worth pressing now
LAST_CHANCE = timedelta(hours=16)   # before the offer ends: long enough to include an evening
WORTH = 10.0                        # a reset clearing less than this is not worth a message
MAX_FACTOR = 10.0


def _at(value) -> datetime:
    at = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def load() -> list[dict]:
    """The register; an absent or unreadable file is an empty one (never blocks a call)."""
    try:
        return [o for o in json.loads(instance.config_path(FILE).read_text())["offers"] if not problem(o)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def problem(o: dict) -> str | None:
    """Why an entry cannot be used, or None."""
    try:
        if o["kind"] not in KINDS:
            return "kind"
        if not (isinstance(o["subs"], list) and o["subs"] and all(isinstance(s, str) for s in o["subs"])):
            return "subs"
        if _at(o["starts"]) >= _at(o["ends"]):
            return "dates"
        if o["kind"] == "raised_limits" and not 1 < float(o["factor"]) <= MAX_FACTOR:
            return "factor"
        return None if o.get("id") and str(o.get("source") or "").startswith("https://") else "id or source"
    except (KeyError, TypeError, ValueError) as exc:
        return f"{type(exc).__name__}: {exc}"


def active(kind: str, sub_id: str, now: datetime | None = None, offers: list[dict] | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    return [o for o in (load() if offers is None else offers)
            if o["kind"] == kind and sub_id in o["subs"] and _at(o["starts"]) <= now < _at(o["ends"])]


def factor(sub_id: str, now: datetime | None = None, offers: list[dict] | None = None) -> float:
    """How many times further the plan's quota goes right now (1.0 outside any offer)."""
    return max([float(o["factor"]) for o in active("raised_limits", sub_id, now, offers)] or [1.0])


def raised_between(sub_id: str, start: datetime, end: datetime, offers: list[dict] | None = None) -> bool:
    """Was the plan under raised limits at any time of [start, end]? Then that period says nothing of a normal one."""
    return any(o["kind"] == "raised_limits" and sub_id in o["subs"] and _at(o["starts"]) < end and _at(o["ends"]) > start
               for o in (load() if offers is None else offers))


def add(offer: dict, known_subs: set[str]) -> str | None:
    """Record one offer; returns why it was refused, or None. An id already there is kept as it stands."""
    offer = {k: offer[k] for k in ("id", "kind", "subs", "starts", "ends", "factor", "how", "source", "note")
             if offer.get(k) is not None}
    why = problem(offer)
    if why:
        return why
    if not set(offer["subs"]) <= known_subs:
        return "unknown subscription"
    now = datetime.now(timezone.utc)
    if _at(offer["ends"]) <= now or _at(offer["ends"]) > now + timedelta(days=120):
        return "already over, or not a temporary offer"
    target = instance.own_file(FILE)
    doc = json.loads(target.read_text()) if target.exists() else {"offers": []}
    if any(o.get("id") == offer["id"] or (o.get("kind") == offer["kind"] and set(o.get("subs") or ()) & set(offer["subs"])
           and _at(o["starts"]) < _at(offer["ends"]) and _at(offer["starts"]) < _at(o["ends"])) for o in doc["offers"]):
        return "already known"
    doc["offers"].append({**offer, "added": now.isoformat(timespec="seconds")})
    _save(target, doc)
    instance.config_path.cache_clear()
    return None


def _save(target: Path, doc: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, target)


def used_since(readings: list[dict]) -> bool:
    """A weekly meter that fell by itself inside its window: the reset was pressed."""
    for a, b in zip(readings, readings[1:]):
        same = a["resets_at"] and b["resets_at"] and abs((a["resets_at"] - b["resets_at"]).total_seconds()) < 3600
        if float(a["used_percent"]) - float(b["used_percent"]) >= WORTH and (same or b["read_at"] < a["resets_at"]):
            return True
    return False


def resets(conn, sub_id: str, now: datetime | None = None, offers: list[dict] | None = None,
           state_path: Path | None = None) -> dict | None:
    """Resets the owner can still press on a plan: {count, until}. The vendor's own counter when its meter gives one
    (ChatGPT), plus the offers of the register not seen used. None: nothing says whether there are any."""
    now = now or datetime.now(timezone.utc)
    try:
        state = json.loads((state_path or instance.state_file(STATE)).read_text())
    except (OSError, ValueError):
        state = {}
    row = conn.execute("""select detail from models.latest_subscription_usage where sub_id = %s
                          and window_name = 'weekly'""", (sub_id,)).fetchone()
    kept = ((row or {}).get("detail") or {}).get("reset_credits")
    offers = load() if offers is None else offers
    known = [o for o in offers if o["kind"] == "reset" and sub_id in o["subs"]]
    if kept is None and not known:
        return None
    left = [o for o in active("reset", sub_id, now, offers) if not (state.get(f'{o["id"]}:{sub_id}') or {}).get("used")]
    return {"count": (kept or 0) + len(left), "until": min((_at(o["ends"]) for o in left), default=None)}


def advise(offer: dict, used: float, resets_at: datetime | None, now: datetime) -> str | None:
    """« now » (quota nearly empty), « last » (the offer is about to end), or None: nothing to tell the owner yet."""
    left = _at(offer["ends"]) - now
    if left <= timedelta(0) or used < WORTH:
        return None
    if left <= LAST_CHANCE:
        return "last"
    # not when the vendor gives the whole week back within hours anyway
    return "now" if used >= NEARLY_EMPTY and (resets_at is None or resets_at - now > timedelta(hours=6)) else None


def message(offer: dict, label: str, used: float, why: str, tz) -> str:
    end = _at(offer["ends"]).astimezone(tz)
    head = f"🔄 {label} : c'est le moment d'utiliser votre reset gratuit"
    fact = (f"Quota de la semaine utilisé à {used:.0f} %." if why == "now"
            else f"Il expire bientôt, et {used:.0f} % de la semaine est déjà utilisé.")
    return (f"{head}\n\n{fact}\nÀ faire avant le {end:%d/%m à %H h %M}.\n\n"
            f"Où : {offer.get('how') or 'réglages du compte, page Utilisation'}.")


def watch(conn, now: datetime | None = None, send=None, offers: list[dict] | None = None,
          state_path: Path | None = None) -> list[dict]:
    """Every quota sweep: close the resets already used, tell the owner once per account when one is worth pressing."""
    now = now or datetime.now(timezone.utc)
    path = state_path or instance.state_file(STATE)
    try:
        state = json.loads(path.read_text())
    except (OSError, ValueError):
        state = {}
    done = []
    for o in (load() if offers is None else offers):
        if o["kind"] != "reset" or not _at(o["starts"]) <= now < _at(o["ends"]):
            continue
        for sub_id in o["subs"]:
            key = f'{o["id"]}:{sub_id}'
            if (state.get(key) or {}).get("used"):
                continue
            rows = conn.execute(
                """select used_percent, resets_at, read_at from models.subscription_usage where sub_id = %s
                   and window_name = 'weekly' and source <> 'calibration' and not estimated and read_at >= %s
                   order by read_at""", (sub_id, _at(o["starts"]))).fetchall()
            if not rows:
                continue
            if used_since(rows):
                state[key] = {"used": now.isoformat(timespec="seconds")}
                done.append({"offer": key, "did": "used"})
                continue
            used = float(rows[-1]["used_percent"])
            why = advise(o, used, rows[-1]["resets_at"], now)
            told = (state.get(key) or {}).get("told") or {}
            if not why or why in told or "last" in told:      # at most two: worth it now, then before it is lost
                continue
            (send or _send)(message(o, _label(sub_id), used, why, _zone()))
            state[key] = {"told": {**told, why: now.isoformat(timespec="seconds")}, "used_percent": used}
            done.append({"offer": key, "did": "told", "why": why})
    if done:
        _save(path, state)
    return done


def _label(sub_id: str) -> str:
    from walter_router.plan import subscriptions
    s = next((s for s in subscriptions.load() if s["id"] == sub_id), {})
    if s.get("route_provider") != "claude-pro":
        return str(s.get("plan") or sub_id)
    return "Compte Claude n°2" if sub_id.endswith("-2") else "Compte Claude n°1"


def _zone():
    from zoneinfo import ZoneInfo
    try:
        return ZoneInfo(instance.host().get("timezone") or "Europe/Paris")
    except (KeyError, OSError, ValueError):
        return timezone.utc


def _send(text: str) -> None:
    from walter_router.analysis import telegram
    telegram.send_with_buttons(text, [])
