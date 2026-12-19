"""Call policy (pure): who may call Walter, whom Walter may call, when, and how often.

Incoming: only the owner's numeric Telegram ids are answered; anyone else is refused and noted.
Outgoing: a trigger (`owner_request` he asked now, `scheduled` he asked for a time, `autonomous` Walter decided) is
allowed by its switch; autonomous calls and third parties are OFF by default; quiet hours, a per hour / per day cap
and a run of unanswered calls stop calls that are not his own request. Every decision says why (logged, never
silent)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

TRIGGERS = ("owner_request", "scheduled", "autonomous")


@dataclass
class Decision:
    allowed: bool
    reason: str

    def __bool__(self) -> bool:
        return self.allowed


def _hm(s: str) -> dtime:
    h, m = str(s).split(":")
    return dtime(int(h), int(m))


def in_quiet_hours(now: datetime, start: str, end: str) -> bool:
    t, a, b = now.timetz().replace(tzinfo=None), _hm(start), _hm(end)
    return (a <= t or t < b) if a > b else (a <= t < b)


def incoming(caller_id: int, owner_ids: list[int], pol: dict, *, enabled: bool, busy: bool) -> Decision:
    if not enabled:
        return Decision(False, "disabled")
    if int(caller_id) not in owner_ids:
        return Decision(False, "unknown_caller")
    if not pol.get("answer_owner", True):
        return Decision(False, "owner_calls_off")
    if busy:
        return Decision(False, "busy")
    return Decision(True, "owner")


def outgoing(target_id: int, trigger: str, owner_ids: list[int], pol: dict, history: list[dict], *, enabled: bool,
             busy: bool, now: datetime | None = None) -> Decision:
    """history: past outgoing calls [{at: epoch s, answered: bool}], most recent last."""
    if not enabled:
        return Decision(False, "disabled")
    if trigger not in TRIGGERS:
        return Decision(False, "unknown_trigger")
    if int(target_id) not in owner_ids and not pol.get("allow_third_parties", False):
        return Decision(False, "third_party_refused")
    if not pol.get(f"allow_{trigger}", trigger != "autonomous"):
        return Decision(False, f"{trigger}_calls_off")
    if busy:
        return Decision(False, "busy")
    tz = ZoneInfo(pol.get("timezone") or "UTC")
    now = (now or datetime.now(tz)).astimezone(tz)
    stamp = now.timestamp()
    if trigger in ("owner_request", "scheduled"):
        # his own calls — asked now or for a time he chose (« réveille-moi à 8h »): no cap, no quiet hours, no
        # « ignored calls » rule (29/11, Monsieur: no arbitrary limits on calls he asked for)
        return Decision(True, trigger)
    # Walter's own initiative (autonomous, off by default): the frequency rules below are its policy
    last_hour = [h for h in history if stamp - h["at"] < 3600 and h.get("trigger") == "autonomous"]
    last_day = [h for h in history if stamp - h["at"] < 86400 and h.get("trigger") == "autonomous"]
    if len(last_hour) >= int(pol.get("max_per_hour", 3)):
        return Decision(False, "hourly_cap")
    if len(last_day) >= int(pol.get("max_per_day", 10)):
        return Decision(False, "daily_cap")
    ignored = 0
    for h in reversed(history):
        if h.get("answered"):
            break
        ignored += 1
    if ignored >= int(pol.get("max_ignored", 2)):
        return Decision(False, "ignored_calls")
    if in_quiet_hours(now, pol.get("quiet_start", "22:30"), pol.get("quiet_end", "07:30")):
        return Decision(False, "quiet_hours")
    return Decision(True, trigger)


def prune(history: list[dict], now_s: float, keep_s: float = 7 * 86400) -> list[dict]:
    return [h for h in history if now_s - h["at"] < keep_s][-200:]


def next_allowed(now: datetime, pol: dict) -> datetime:
    """When quiet hours end (for messages that say « je t'appellerai à … »)."""
    end = _hm(pol.get("quiet_end", "07:30"))
    cand = now.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    return cand if cand > now else cand + timedelta(days=1)
