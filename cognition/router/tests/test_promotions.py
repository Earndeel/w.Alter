"""Temporary offers of the vendors (plan/promotions.py) and the owner's declared order of subscriptions (22/12/2026)."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from walter_router.analysis import knowledge, plan_advice
from walter_router.plan import promotions as P
from walter_router.serve import allocation, routes

T = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
SRC = "https://vendor.example/offer"
TWICE = {"id": "x2", "kind": "raised_limits", "subs": ["a"], "starts": "2026-12-21T00:00:00Z", "ends": "2027-01-03T00:00:00Z",
         "factor": 2, "source": SRC}
RESET = {"id": "r", "kind": "reset", "subs": ["a", "b"], "starts": "2026-12-21T00:00:00Z", "ends": "2026-12-25T08:00:00Z", "source": SRC}


def test_raised_limits_loosen_the_background_share_only_while_they_last():
    assert P.factor("a", T, [TWICE]) == 2 and P.factor("b", T, [TWICE]) == 1
    assert P.factor("a", T + timedelta(days=20), [TWICE]) == 1
    rule = {"background_surplus": {"max_weekly_percent": 75, "max_session_percent": 55}}
    ask = lambda weekly, **sub: allocation.background_surplus_allowed({"subscription": {
        "quota_used_percent": weekly, "session_used_percent": 10, "resets_at": (T + timedelta(days=4)).isoformat(), **sub}}, rule, T)[0]
    assert ask(74) and not ask(80) and ask(80, raised=2) and not ask(88, raised=2)


def test_a_period_under_an_offer_does_not_decide_a_renewal():
    raised = lambda s, e: P.raised_between("a", s, e, [TWICE])
    ends = [datetime(2026, 12, d, tzinfo=timezone.utc) for d in (12, 19, 26)]
    readings = [{"used_percent": u, "resets_at": e, "read_at": e - timedelta(hours=1)} for u, e in zip((90, 100, 40), ends)]
    later = datetime(2026, 12, 28, tzinfo=timezone.utc)
    assert plan_advice.peaks(readings, later) == [90, 100, 40] and plan_advice.peaks(readings, later, raised) == [90, 100]


def test_a_reset_is_kept_then_never_left_to_expire():
    far = T + timedelta(days=4)
    assert P.advise(RESET, 40, far, T) is None and P.advise(RESET, 92, far, T) == "now"
    assert P.advise(RESET, 92, T + timedelta(hours=3), T) is None          # the week comes back by itself
    eve = datetime(2026, 12, 24, 18, tzinfo=timezone.utc)
    assert P.advise(RESET, 40, far, eve) == "last" and P.advise(RESET, 4, far, eve) is None


def test_watch_tells_once_and_closes_a_used_reset(tmp_path):
    week = datetime(2026, 12, 27, tzinfo=timezone.utc)
    rows = {"a": [(92, T)], "b": [(80, T - timedelta(hours=2)), (3, T)]}
    conn = SimpleNamespace(execute=lambda q, args: SimpleNamespace(fetchall=lambda: [
        {"used_percent": u, "resets_at": week, "read_at": at} for u, at in rows[args[0]]]))
    sent, state = [], tmp_path / "s.json"
    go = lambda now: P.watch(conn, now, sent.append, [RESET], state)
    assert [(d["offer"], d["did"]) for d in go(T)] == [("r:a", "told"), ("r:b", "used")]
    assert go(T + timedelta(hours=1)) == [] and len(sent) == 1 and "92 %" in sent[0]
    assert [d["why"] for d in go(datetime(2026, 12, 24, 18, tzinfo=timezone.utc))] == ["last"]
    assert go(datetime(2026, 12, 24, 19, tzinfo=timezone.utc)) == [] and len(sent) == 2


def test_an_offer_is_checked_before_it_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(P.instance, "own_file", lambda name: tmp_path / name)
    monkeypatch.setattr(P.instance, "config_path", SimpleNamespace(cache_clear=lambda: None))
    now = datetime.now(timezone.utc)
    good = {**TWICE, "starts": now.isoformat(), "ends": (now + timedelta(days=9)).isoformat(), "command": "rm"}
    assert P.add({**good, "factor": 1}, {"a"}) == "factor" and P.add({**good, "source": "http://x"}, {"a"}) == "id or source"
    assert P.add(good, {"b"}) == "unknown subscription" and P.add(good, {"a"}) is None
    assert P.add({**good, "id": "same, other name"}, {"a"}) == "already known"
    (kept,) = json.loads((tmp_path / P.FILE).read_text())["offers"]
    assert "command" not in kept


# ---- the declared order ----

def test_declared_fallbacks_are_followed_in_their_order(monkeypatch):
    monkeypatch.setattr(knowledge, "load", lambda: {"levels": {"general": {"L3": {
        "pin": "opus/high", "fallbacks": ["astra/high", "neon/high"], "when_quota_spent": "old/high"}}},
        "subscription_substitutes": {"enabled": True, "max_models": 1}, "specialists": {"enabled": True}})
    seen = {}
    monkeypatch.setattr(routes, "_subscription_routes", lambda conn, out, tier, cands, level, usage, modes, n: seen.update(
        order=[c["model_id"] for c in cands], n=n) or [])
    routes.subscription_substitutes(None, {"model_id": "opus"}, "L3", "", [])
    assert seen == {"order": ["astra", "neon"], "n": 2}
    routes.subscription_substitutes(None, {"model_id": "opus-old"}, "L3", "", [], special=True)
    assert seen["order"] == ["opus", "astra", "neon"]                   # a speciality: the tier's own model first
    assert knowledge.level_fallback("general", "L3") == "astra/high"


def test_a_chosen_relay_leads_the_declared_list(tmp_path, monkeypatch):
    doc = {"levels": {"general": {"L1": {"pin": "s/low", "fallbacks": ["neon/low", "sol/low"]}}}}
    target = tmp_path / "knowledge.json"
    target.write_text(json.dumps(doc))
    monkeypatch.setattr(knowledge.instance, "own_file", lambda name: target)
    monkeypatch.setattr(knowledge, "load", lambda: json.loads(target.read_text()))
    chain = lambda: json.loads(target.read_text())["levels"]["general"]["L1"]["fallbacks"]
    knowledge.set_level("general", "L1", "s/low", "t", fallback="sol/low", when_quota_spent="sol/low")
    assert chain() == ["sol/low", "neon/low"]
    knowledge.set_level("general", "L1", "neon/medium", "t")
    assert chain() == ["sol/low"]


def test_a_speciality_gets_the_subscriptions_only_when_its_model_is_in_one(monkeypatch):
    from walter_router.analysis import select as sel
    monkeypatch.setattr(knowledge, "load", lambda: {"specialists": {"enabled": True, "fallback_level": "L3"}})
    monkeypatch.setattr(sel, "latest_snapshots", lambda conn: {})
    monkeypatch.setattr(sel, "load_offers", lambda conn, snaps: {
        "opus": [{"interface": "chat", "access": "subscription"}], "paid": [{"interface": "chat", "access": "paid"}]})
    conn = lambda internal=False, objective="quality": SimpleNamespace(execute=lambda *a: SimpleNamespace(
        fetchone=lambda: {"internal": internal, "default_objective": objective}))
    rule = lambda out, c=conn(): bool(routes.specialised(c, out))
    assert rule({"task": "legal", "model_id": "opus"})
    assert not rule({"task": "cybersecurity", "model_id": "paid"})      # chosen because clearly better: served, paid
    assert not rule({"task": "general", "model_id": "opus"}) and not rule({"task": "legal", "model_id": "opus", "source": "named"})
    assert not rule({"task": "triage", "model_id": "opus"}, conn(internal=True))


def test_resets_left_counts_the_vendor_counter_and_the_unused_offers(tmp_path):
    now = datetime(2026, 12, 23, 8, tzinfo=timezone.utc)
    offer = {"id": "gift", "kind": "reset", "subs": ["a", "b"], "starts": "2026-12-21T00:00:00Z", "ends": "2026-12-25T00:00:00Z",
             "source": "https://vendor.example/x"}

    class Conn:
        def __init__(self, detail): self.detail = detail
        def execute(self, *_): return self
        def fetchone(self): return {"detail": self.detail}
    state = tmp_path / "s.json"
    state.write_text('{"gift:b": {"used": "2026-12-22T00:00:00+00:00"}}')
    left = lambda sub, detail, at=now: P.resets(Conn(detail), sub, at, [offer], state)  # noqa: E731
    assert left("a", {}) == {"count": 1, "until": datetime(2026, 12, 25, tzinfo=timezone.utc)}
    assert left("b", {}) == {"count": 0, "until": None}                     # already pressed
    assert left("a", {}, datetime(2026, 12, 26, tzinfo=timezone.utc))["count"] == 0     # over
    assert left("c", {"reset_credits": 2}) == {"count": 2, "until": None}   # the vendor's own counter
    assert left("c", {}) is None                                            # nothing says: never « none »


def test_the_weekly_meter_follows_a_pressed_reset():
    """The card showed the week's highest reading: it would have stayed at 89 % after a reset."""
    from walter_router.plan import consumption
    end = datetime(2026, 12, 24, 1, tzinfo=timezone.utc)

    def windows(*used):
        rows = [{"resets_at": end, "used_percent": u, "read_at": end - timedelta(hours=20 - i)} for i, u in enumerate(used)]
        return consumption._windows(SimpleNamespace(execute=lambda *_: SimpleNamespace(fetchall=lambda: rows)), "a", 1)[0]
    w = windows(80, 89, 2, 5)
    assert (w["now_percent"], w["spent_percent"], w["used_percent"]) == (5, 94, 89)
    w = windows(7, 11.5, 8.9)          # Google recounts by small steps: not a reset
    assert (w["now_percent"], w["spent_percent"]) == (8.9, 11.5)
