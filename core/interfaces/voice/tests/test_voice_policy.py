"""Unit — call policy: who may call, whom Walter may call, when, how often."""
from datetime import datetime
from zoneinfo import ZoneInfo

from walter_voice import policy as P

OWNER, STRANGER = 1146774717, 42
POL = {"answer_owner": True, "allow_owner_request": True, "allow_scheduled": True, "allow_autonomous": False,
       "allow_third_parties": False, "quiet_start": "22:30", "quiet_end": "07:30", "timezone": "Asia/Bangkok",
       "max_per_hour": 3, "max_per_day": 10, "max_ignored": 2}
TZ = ZoneInfo("Asia/Bangkok")
NOON = datetime(2026, 11, 29, 12, 0, tzinfo=TZ)
NIGHT = datetime(2026, 11, 29, 23, 30, tzinfo=TZ)


def test_incoming_only_the_owner_is_answered():
    assert P.incoming(OWNER, [OWNER], POL, enabled=True, busy=False)
    assert P.incoming(STRANGER, [OWNER], POL, enabled=True, busy=False).reason == "unknown_caller"
    assert P.incoming(OWNER, [OWNER], POL, enabled=False, busy=False).reason == "disabled"
    assert P.incoming(OWNER, [OWNER], POL, enabled=True, busy=True).reason == "busy"
    assert P.incoming(OWNER, [], POL, enabled=True, busy=False).reason == "unknown_caller"


def test_outgoing_defaults_refuse_third_parties_and_autonomous_calls():
    assert P.outgoing(STRANGER, "owner_request", [OWNER], POL, [], enabled=True, busy=False,
                      now=NOON).reason == "third_party_refused"
    assert P.outgoing(OWNER, "autonomous", [OWNER], POL, [], enabled=True, busy=False,
                      now=NOON).reason == "autonomous_calls_off"
    assert P.outgoing(OWNER, "owner_request", [OWNER], POL, [], enabled=True, busy=False, now=NOON)
    assert P.outgoing(OWNER, "nope", [OWNER], POL, [], enabled=True, busy=False, now=NOON).reason == "unknown_trigger"
    assert P.outgoing(OWNER, "owner_request", [OWNER], POL, [], enabled=False, busy=False, now=NOON).reason == "disabled"


def test_caps_limit_only_walters_own_initiative_never_the_calls_he_asked_for():
    t = NOON.timestamp()
    many = [{"at": t - 60 * i, "answered": i % 2 == 0, "trigger": "owner_request"} for i in range(1, 40)]
    assert P.outgoing(OWNER, "owner_request", [OWNER], POL, many, enabled=True, busy=False, now=NOON)
    assert P.outgoing(OWNER, "scheduled", [OWNER], POL, many, enabled=True, busy=False, now=NOON)
    pol = {**POL, "allow_autonomous": True}
    auto = [{"at": t - 60 * i, "answered": True, "trigger": "autonomous"} for i in range(1, 4)]
    assert P.outgoing(OWNER, "autonomous", [OWNER], pol, auto, enabled=True, busy=False, now=NOON).reason == "hourly_cap"
    assert P.outgoing(OWNER, "autonomous", [OWNER], pol, many, enabled=True, busy=False, now=NOON)   # his don't count
    day = [{"at": t - 3600 * (i + 2), "answered": True, "trigger": "autonomous"} for i in range(10)]
    assert P.outgoing(OWNER, "autonomous", [OWNER], pol, day, enabled=True, busy=False, now=NOON).reason == "daily_cap"


def test_quiet_hours_and_ignored_calls():
    pol = {**POL, "allow_autonomous": True}
    assert P.outgoing(OWNER, "autonomous", [OWNER], pol, [], enabled=True, busy=False, now=NIGHT).reason == "quiet_hours"
    assert P.outgoing(OWNER, "autonomous", [OWNER], pol, [], enabled=True, busy=False, now=NOON)
    # a time he chose himself, and a call he asks for now, ring even at night
    assert P.outgoing(OWNER, "scheduled", [OWNER], POL, [], enabled=True, busy=False, now=NIGHT)
    assert P.outgoing(OWNER, "owner_request", [OWNER], POL, [], enabled=True, busy=False, now=NIGHT)
    t = NOON.timestamp()
    ignored = [{"at": t - 7200, "answered": False}, {"at": t - 5000, "answered": False}]
    pol_auto = {**POL, "allow_autonomous": True}
    assert P.outgoing(OWNER, "autonomous", [OWNER], pol_auto, ignored, enabled=True, busy=False, now=NOON).reason == "ignored_calls"
    assert P.outgoing(OWNER, "scheduled", [OWNER], POL, ignored, enabled=True, busy=False, now=NOON)   # his wake-up call
    assert P.outgoing(OWNER, "owner_request", [OWNER], POL, ignored, enabled=True, busy=False, now=NOON)
    answered_after = ignored + [{"at": t - 4000, "answered": True}]
    assert P.outgoing(OWNER, "autonomous", [OWNER], pol_auto, answered_after, enabled=True, busy=False, now=NOON)


def test_quiet_window_across_midnight():
    assert P.in_quiet_hours(datetime(2026, 1, 1, 23, 0), "22:30", "07:30")
    assert P.in_quiet_hours(datetime(2026, 1, 1, 7, 0), "22:30", "07:30")
    assert not P.in_quiet_hours(datetime(2026, 1, 1, 7, 30), "22:30", "07:30")
    assert P.in_quiet_hours(datetime(2026, 1, 1, 13, 0), "12:00", "14:00")
