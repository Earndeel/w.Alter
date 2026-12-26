#!/bin/sh
"""exec" "$(dirname "$(readlink -f "$0")")/venv/bin/python3" "$0" "$@"  # sh: run on the module venv
walter-llm — W.Alter's model gateway (P8.5 + P8.7): one OpenAI-compatible endpoint for every agent runtime.

    agent (DeepSeek Harness, Codex, scripts…) ──token──▶ walter-llm (127.0.0.1:8894)
        model = a Walter Router task ("coding", "document"…) or "auto"
        ├─ Walter Router  → ordered routes (provider, model, reasoning) for the task      [choice]
        ├─ walter-secrets → provider key read from the instance's vault, kept in RAM here [secrets]
        └─ LiteLLM        → provider protocol (Anthropic, Responses, OpenAI-compatible)   [adapters]

Agents never hold a provider key: they get a local per-agent token (sha256 in agents.json, 0600) that only allows
model calls through here (DeepSeek Harness' own docs: file permissions cannot keep keys away from an agent whose
tools run as the same user — a gateway can). Every attempt is logged (no content) to
the instance's log (config gateway.json) and to Walter Router's models.exec_log, so the router learns from these runs too.
A route that fails before its first token falls through to the next one.

Run:   gateway.py serve                 (127.0.0.1:8894)
       gateway.py web  < JSON           POST /v1/web/converse in process (local callers: walter-router web)
       gateway.py add-agent NAME FILE   new token for NAME, written into a dsh credentials YAML or env:FILE[:VAR] (never printed)
"""
from __future__ import annotations

import functools
from collections import Counter
import hashlib
import json
import re
import math
import os
import secrets
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Request  # module level: FastAPI resolves endpoint annotations from module globals

HERE = Path(__file__).resolve().parent
ROUTER = "walter-router"   # Walter Router CLI on the PATH


def _walter(*args: str) -> str:
    """Walter's public interface (`walter` on the PATH): module roots and the active instance."""
    out = subprocess.run(["walter", *args], capture_output=True, text=True, timeout=30)
    if out.returncode or not out.stdout.strip():
        raise RuntimeError(f"walter {' '.join(args)} failed")
    return out.stdout.strip()


def _instance_path(value: str) -> Path:
    if value == "@instance" or value.startswith("@instance/"):
        return Path(_walter("instance", "path")) / value[len("@instance"):].lstrip("/")
    return Path(value).expanduser()


# Settings: the instance's config/llm/gateway.json, else the shipped default (log file, agent token hashes).
_CONF_PATH = Path(_walter("instance", "config", "llm", "gateway.json"))
_CONF = json.loads(_CONF_PATH.read_text())
AGENTS = _instance_path(_CONF["agents"])
LOG = _instance_path(_CONF["log"])
sys.path.insert(0, _walter("path", "secrets"))   # walter-secrets public library (vault, mapping)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
DEFAULT_TASK = "coding"
# Codex routes = W.Alter's OWN Codex subscription session (grant `codex-subscription` of walter-secrets, also used by
# walter-skills), never Hermes' session. walter-secrets serves the access token and has the Codex CLI — the single
# writer of its rotating refresh token — renew it before expiry.
CODEX_GRANT = "codex-subscription"
CHATGPT_DIR = HERE / "chatgpt"                      # LiteLLM wants a token dir; nothing is ever stored there
os.environ.setdefault("CHATGPT_TOKEN_DIR", str(CHATGPT_DIR))
# LiteLLM prepends the Codex CLI's coding-agent prompt (~1.7k tokens) to every call: a neutral one for module jobs
os.environ.setdefault("CHATGPT_DEFAULT_INSTRUCTIONS", "You are a precise assistant for W.Alter's background jobs. Follow "
                      "the system and user instructions exactly; answer in the language of the request.")
KEY_TTL, ROUTE_TTL = 600, 180
KIE_GPT = ("gpt-",)
PAID = {"kie", "openrouter", "nanogpt", "arnict", "venice"}   # providers billed per call (subscriptions are not)
# A subscription's rate-limit refusal is a burst limit (two parallel DSH calls, 2026-10-28), not an empty quota: wait
# and retry it before any paid route. The refusal is then logged skipped='rate_limit' (not counted as unreliability).
RATE_LIMIT_WAITS = (4, 12)
# Tests (walter-scenario, walter-lab: runs of channel `test`) may spend at most this on paid providers per window;
# above it every paid route is refused to them until the owner approves more (owner, 2026-10-30: « au-dessus de
# 2 € les tests doivent être validés manuellement »). Ledger = the tests' paid calls and the owner's approvals.
# `accounts`: the engine accounts that are tests. The scenarios drive the engine through its real doors as such an
# account, on the owner's path (channel `owner`, so that what they prove is the path the owner uses): their runs,
# and the sub-agents of those runs, spend on this budget all the same (2026-11-13: the validation passes of the
# 12th and 13th spent about 14 $ on paid routes unseen by this cap, and emptied the OpenRouter credit).
# Production reserve (owner, 2026-11-26: « les tests ne doivent pas épuiser les quotas ou crédits nécessaires à Walter
# en production ; prévois une réserve ou un mécanisme d'arrêt préventif »). Production uses each subscription up to its
# real limit (2026-11-20, no artificial reserve) and OpenRouter to the last cent (2026-11-21); tests stop before. The
# night of 2026-11-25 → 26 benches emptied the Codex weekly quota (production memory fell over to paid Kie) and the
# last OpenRouter cents (memory rerank had no route for 7 h). For a call of channel `test` only (see test_reserve):
# `subscription_stop_weekly_percent` / `subscription_stop_session_percent`: a subscription route is left to production
# once its weekly meter / its session window reads that much (meters read every 30 min and after agent turns);
# `limit_hold_minutes`: and for that long after a test call met its real limit (429 / usage limit), the meters lag;
# `openrouter_reserve_usd`: a paid OpenRouter route is left below that credit (production spent 0.02–0.25 $ a day on
# it from 19 to 26/11, rerank and STT: 2 $ ≈ 8 days or more, while the Router's guardian warns at each credit step);
# structured calls (decisions, rerank) count in the paid budget like chat calls and stop with it.
TEST_BUDGET = {"paid_limit_eur": 2.0, "usd_per_eur": 1.10, "window_hours": 24, "accounts": ["e2e"],
               "ledger": "@instance/state/llm/test-spend.jsonl", "subscription_stop_weekly_percent": 75.0,
               "subscription_stop_session_percent": 70.0, "limit_hold_minutes": 60, "openrouter_reserve_usd": 2.0,
               **(_CONF.get("test_budget") or {})}
STRUCTURED_PAID = PAID | {"liquid", "nace"}          # structured routes billed per call (Workers AI is free)
_test_holds: dict[str, float] = {}                    # subscription route -> until when tests leave it (this process)


# ───────────────────────── secrets (Bitwarden through walter-secrets) ─────────────────────────
_keys: dict[str, tuple[float, str]] = {}
_keys_lock = threading.Lock()
_reading: dict[str, threading.Event] = {}   # a first read in flight (start-up warm or a call): one Bitwarden read per key
KEY_WAIT_S = 60


def provider_key(env_name: str) -> str:
    """The provider key the walter-llm component is granted under `env_name` (walter_secrets.grants: the instance's
    accounts/<id>.toml, Bitwarden only, no file fallback), cached in this process only. A stale value is served while
    it is re-read in the background (a Bitwarden read takes seconds; a phone call cannot wait)."""
    with _keys_lock:
        hit = _keys.get(env_name)
        if hit and time.time() - hit[0] < KEY_TTL:
            return hit[1]
        if hit:
            _keys[env_name] = (time.time(), hit[1])   # one background re-read per TTL
            threading.Thread(target=_read_key, args=(env_name,), daemon=True).start()
            return hit[1]
        reading = _reading.get(env_name)
        if reading is None:                       # this caller reads it; a second caller waits for the same read
            reading = _reading[env_name] = threading.Event()
            mine = True
        else:
            mine = False
    if mine:
        try:
            return _read_key(env_name)
        finally:
            with _keys_lock:
                _reading.pop(env_name, None)
            reading.set()
    reading.wait(KEY_WAIT_S)
    with _keys_lock:
        hit = _keys.get(env_name)
    return hit[1] if hit else _read_key(env_name)     # the other read failed: this caller says why


def _read_key(env_name: str) -> str:
    from walter_secrets import grants   # audits grant, field and reader (llm), never the value
    value = grants.env_value(env_name, "llm")
    with _keys_lock:
        _keys[env_name] = (time.time(), value)
    return value


# ───────────────────────── test budget ─────────────────────────
def _ledger() -> Path:
    return _instance_path(TEST_BUDGET["ledger"])


def _ledger_add(entry: dict) -> None:
    import fcntl
    path = _ledger()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps({"ts": time.time(), "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            **entry}, ensure_ascii=False) + "\n")


def test_budget() -> dict:
    """Paid spend of test runs over the window against the cap (+ the owner's approvals in the same window), USD."""
    since = time.time() - float(TEST_BUDGET["window_hours"]) * 3600
    spent = approved = 0.0
    notified = False
    try:
        lines = _ledger().read_text().splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if float(e.get("ts") or 0) < since:
            continue
        if e.get("kind") == "approval":
            approved += float(e.get("usd") or 0)
        elif e.get("kind") == "notice":
            notified = True
        else:
            spent += float(e.get("usd") or 0)
    rate = float(TEST_BUDGET["usd_per_eur"])
    limit = float(TEST_BUDGET["paid_limit_eur"]) * rate + approved
    return {"spent_usd": round(spent, 4), "limit_usd": round(limit, 4), "approved_usd": round(approved, 4),
            "spent_eur": round(spent / rate, 2), "limit_eur": round(limit / rate, 2),
            "window_hours": TEST_BUDGET["window_hours"], "notified": notified,
            "reserve": {k: TEST_BUDGET.get(k) for k in ("subscription_stop_weekly_percent",
                                                         "subscription_stop_session_percent", "limit_hold_minutes",
                                                         "openrouter_reserve_usd")}}


def _price_usd(route: dict, usage: dict | None, body: dict) -> float:
    """Cost of one call from its usage (or, before the call, from the request size) at the route's price."""
    host = route.get("host") or {}
    p_in, p_out, blended = host.get("price_in_1m"), host.get("price_out_1m"), route.get("blended_1m")
    if usage:
        t_in, t_out = float(usage.get("in") or 0), float(usage.get("out") or 0)
    else:   # ~4 characters per token; the answer is unknown before the call
        t_in, t_out = len(json.dumps(body.get("messages") or [], default=str)) / 4, 0.0
    if p_in is not None:
        return (t_in * float(p_in) + t_out * float(p_out if p_out is not None else p_in)) / 1e6
    return (t_in + t_out) * float(blended or 0) / 1e6


def _priced(route: dict, telemetry: dict, body: dict) -> dict:
    """A paid call the provider reports no cost for (Venice, Kie…) gets its cost at the router's price for this
    route, marked `estimated_price`; without a known price it stays unknown (never zero)."""
    if route.get("access") == "subscription":     # already paid: LiteLLM's list price is not a spend. 22/12/2026: 26 $ of
        telemetry.update(cost_usd=None, cost_status="unknown")   # it had filled Memory's 30 $ monthly budget
        return telemetry
    host = route.get("host") or {}
    if (telemetry.get("cost_usd") is None and route.get("provider") in PAID and telemetry.get("usage")
            and (host.get("price_in_1m") is not None or route.get("blended_1m"))):
        telemetry.update(cost_usd=round(_price_usd(route, telemetry["usage"], body), 6), cost_status="estimated_price")
    return telemetry


def test_gate(route: dict, body: dict) -> str | None:
    """None when this paid call of a test fits the budget, else the refusal (and one Telegram notice per window)."""
    b = test_budget()
    if b["spent_usd"] + _price_usd(route, None, body) <= b["limit_usd"]:
        return None
    if not b["notified"]:
        _ledger_add({"kind": "notice"})
        text = (f"⚠️ Essais W.Alter : budget payant atteint ({b['spent_eur']:.2f} € sur {b['limit_eur']:.2f} € en "
                f"{b['window_hours']} h). Les routes payantes sont refusées aux essais tant que tu n'as pas validé "
                f"un montant de plus.")
        threading.Thread(target=_telegram, args=(text,), daemon=True).start()
    return (f"test_budget: paid spend of tests {b['spent_eur']:.2f} EUR / {b['limit_eur']:.2f} EUR over "
            f"{b['window_hours']} h; the owner must approve more (walter-llm test-budget approve EUR)")


def _sub_key(route: dict) -> str:
    return f"{route.get('provider')}:{route.get('account') or ''}"


def test_reserve(route: dict) -> str | None:
    """Why a test call leaves this subscription route to production (see TEST_BUDGET), else None."""
    if route.get("access") != "subscription":
        return None
    if _test_holds.get(_sub_key(route), 0) > time.time():
        return "test_reserve:limit_hold"
    sub = route.get("subscription") or {}
    weekly, session = sub.get("quota_used_percent"), sub.get("session_used_percent")
    if weekly is not None and float(weekly) >= float(TEST_BUDGET["subscription_stop_weekly_percent"]):
        return "test_reserve:weekly_quota"
    if session is not None and float(session) >= float(TEST_BUDGET["subscription_stop_session_percent"]):
        return "test_reserve:session_quota"
    return None


CANDIDATE_CONF = {"claude-pro": "claude_subscription", "antigravity": "antigravity_subscription"}


def candidate(route: dict) -> list[str]:
    """The ids that make a model under qualification (`candidate_models` of the instance) callable, by a test call only;
    empty for any other model. It is never offered to the Router's choices (benchmark/, 2026-12-22): `verified_models`
    stays the one door to production. Antigravity ids carry the reasoning level (`gemini-helium-medium`)."""
    conf = _CONF.get(CANDIDATE_CONF.get(route.get("provider"), "")) or {}
    model, verified = str(route.get("model") or ""), conf.get("verified_models") or []
    mine = lambda ids: [i for i in ids if i == model or (  # noqa: E731
        route.get("provider") == "antigravity" and i.rpartition("-")[0] == model)]
    return [] if not model or mine(verified) else mine(conf.get("candidate_models") or [])


def exact_test_reserve(route: dict) -> str | None:
    """test_reserve for a test call that names its route (walter-llm call: benches and judges, 26/11: the reserve held
    for routed calls only, a bench judging on a named subscription could use it up). The named route carries no meter:
    the Router's own state of that model on that provider gives it — the named account, else the gateway's default one
    (claude_accounts), the one provider_completion would use. A route the Router does not list is not served here: a
    Router that cannot be read refuses the test call (production's quota first)."""
    known = route.get("model")
    if candidate(route):   # the meter belongs to the account, not to the model: read it on a model the Router lists
        known = next(iter(_CONF[CANDIDATE_CONF[route["provider"]]].get("verified_models") or []), None)
        if known and route["provider"] == "antigravity":
            from antigravity_subscription import base_id
            known = base_id(known)
    task = exact_task({"model": known, "provider": route.get("provider")})
    if task is None:
        return "test_reserve:meter_unknown"
    try:
        d = _refresh(task)
    except Exception:  # noqa: BLE001 — no meter, no test call on a subscription
        return "test_reserve:meter_unknown"
    account = route.get("account")
    if route.get("provider") == "claude-pro" and not account:
        account = next(iter(claude_accounts(dict(_CONF.get("claude_subscription") or {}))))
    for r in d.get("execution") or []:
        if r.get("provider") == route.get("provider") and (r.get("account") or None) == (account or None):
            return test_reserve(r)
    return "test_reserve:meter_unknown"


def test_hold(route: dict) -> None:
    """A test call met this subscription's real limit: tests leave it for `limit_hold_minutes`."""
    _test_holds[_sub_key(route)] = time.time() + float(TEST_BUDGET["limit_hold_minutes"]) * 60


def _charge(route: dict, entry: dict, telemetry: dict, body: dict) -> None:
    """Record the paid spend of a test call (provider cost, else estimated from its usage or size)."""
    if entry.get("channel") != "test" or route["provider"] not in PAID:
        return
    cost = telemetry.get("cost_usd")
    usd = float(cost) if cost is not None else _price_usd(route, telemetry.get("usage"), body)
    try:
        _ledger_add({"kind": "spend", "usd": round(usd, 6), "estimated": telemetry.get("cost_status") != "reported",
                     "provider": route["provider"],
                     "model": route["model"], "run_id": entry.get("run_id"), "agent": entry.get("agent")})
    except OSError:
        pass


def _telegram(text: str) -> None:
    """One message to the owner through Walter's Telegram door (`walter-telegram send`, lot E6; best effort)."""
    try:
        subprocess.run(["walter-telegram", "send", "--plain", "-"], input=text, capture_output=True, text=True,
                       timeout=120)
    except (OSError, subprocess.SubprocessError):
        pass


def approve_tests(eur: float, note: str = "") -> dict:
    """The owner's approval of EUR more paid spend for tests, valid for the window."""
    _ledger_add({"kind": "approval", "eur": eur, "usd": round(eur * float(TEST_BUDGET["usd_per_eur"]), 4),
                 "note": note})
    return test_budget()


# ───────────────────────── routes (Walter Router) ─────────────────────────
_routes: dict[str, tuple[float, dict]] = {}


def _router(*args: str) -> dict | list:
    r = subprocess.run([ROUTER, *args], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(f"walter-router {' '.join(args)}: {(r.stderr or r.stdout)[-300:]}")
    return json.loads(r.stdout)


_refreshing: set[str] = set()


EXACT = "exact:"                          # a model named by the owner, validated by Walter Router (lot E5)
_MODEL_ID = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")


def exact_task(requested: dict) -> str | None:
    """`exact:<model_id>[@<provider>]` for a run whose plan names a model, else None (malformed = None too)."""
    model, provider = requested.get("model"), requested.get("provider")
    if not isinstance(model, str) or not _MODEL_ID.match(model):
        return None
    if provider is not None and (not isinstance(provider, str) or not _MODEL_ID.match(provider)):
        return None
    return f"{EXACT}{model}" + (f"@{provider}" if provider else "")


def _refresh(task: str) -> dict:
    """task = a router task, task/LEVEL for one of the instance's text tiers ("general/L2"), or exact:<model>[@<provider>]
    (the Router's own validation of a named model: exactly that model on its providers, never another one)."""
    try:
        if task.startswith(EXACT):
            model, _, provider = task[len(EXACT):].partition("@")
            d = _router("route", "-", "--model", model, *(["--provider", provider] if provider else []))
            if not isinstance(d, dict) or d.get("mode") == "none" or d.get("error") or not d.get("execution"):
                raise RuntimeError((d or {}).get("error") or f"no route for model {model}")
            _routes[task] = (time.time(), d)
            return d
        base_task, _, req_name = task.partition("?require=")
        name, _, level = base_task.partition("/")
        pick_args = ["pick", name]
        if level:
            pick_args += ["--level", level]
        if req_name:
            pick_args += ["--require", req_name]
        d = _router(*pick_args)
        if isinstance(d, dict) and not d.get("execution") and d.get("openrouter_id"):
            # a service poste (stt): the Router names the model and its OpenRouter id, no chat route list — the one
            # route is that id on OpenRouter (2026-11-10: the Telegram door's voice notes, no longer Hermes' plugin)
            d = {**d, "execution": [{"provider": "openrouter", "model": d["openrouter_id"],
                                     **({"endpoint": d["endpoint"]} if d.get("endpoint") else {})}]}
        _routes[task] = (time.time(), d)
        return d
    finally:
        _refreshing.discard(task)


def decision(task: str) -> dict:
    """The router's routes for a task. A stale entry is served at once and refreshed in the background (a phone call
    must not wait ~5 s for `walter-router pick`); only a task never seen blocks."""
    hit = _routes.get(task)
    if hit and time.time() - hit[0] < ROUTE_TTL:
        return hit[1]
    if hit:
        if task not in _refreshing:
            _refreshing.add(task)
            threading.Thread(target=_refresh, args=(task,), daemon=True).start()
        return hit[1]
    _refreshing.add(task)
    return _refresh(task)


_DECISION_CHAIN = "__decision_chain__"


def _refresh_chain() -> list[str]:
    try:
        d = _router("decision-chain")
        chain = [m for m in (d.get("chain") if isinstance(d, dict) else None) or [] if isinstance(m, str) and m]
        if not chain:
            raise RuntimeError("empty decision chain")
        _routes[_DECISION_CHAIN] = (time.time(), chain)
        return chain
    finally:
        _refreshing.discard(_DECISION_CHAIN)


def decision_chain() -> list[str]:
    """The Router's decision models in order (`walter-router decision-chain`: the owner's pinned / the cycle's best
    decision model and the free fallbacks, knowledge.json decision.order). Same cache as the routes: a stale chain is
    served at once and refreshed in the background, so the preflight never waits for the Router's CLI; only the very
    first call blocks. No built-in chain: when the Router cannot answer, the call fails and says so."""
    hit = _routes.get(_DECISION_CHAIN)
    if hit and time.time() - hit[0] < ROUTE_TTL:
        return hit[1]
    if hit:
        if _DECISION_CHAIN not in _refreshing:
            _refreshing.add(_DECISION_CHAIN)
            threading.Thread(target=_refresh_chain, daemon=True).start()
        return hit[1]
    _refreshing.add(_DECISION_CHAIN)
    return _refresh_chain()


_SIGNALS: dict = {"at": 0.0, "data": None, "refreshing": False}
SIGNALS_TTL = 60.0


def _refresh_signals() -> dict | None:
    try:
        r = subprocess.run(["walter", "decisions"], capture_output=True, text=True, timeout=30)
        data = json.loads(r.stdout) if r.returncode == 0 else None
        if isinstance(data, dict) and isinstance(data.get("signals"), list):
            _SIGNALS.update(at=time.time(), data=data)
        return _SIGNALS["data"]
    except Exception:   # noqa: BLE001 — the copy in hand stays; none = the endpoint says signals are unavailable
        return _SIGNALS["data"]
    finally:
        _SIGNALS["refreshing"] = False


def decision_signals() -> dict | None:
    """The decision signals the modules declare (Core: `walter decisions`), for decisions asked by occasion (Walter
    Decision 2.0). Same pattern as the decision chain: the copy in hand is served and refreshed in the background
    past SIGNALS_TTL, so a module that declares a new signal is heard within a minute, never on a message's path."""
    if _SIGNALS["data"] is not None:
        if time.time() - _SIGNALS["at"] > SIGNALS_TTL and not _SIGNALS["refreshing"]:
            _SIGNALS["refreshing"] = True
            threading.Thread(target=_refresh_signals, daemon=True).start()
        return _SIGNALS["data"]
    _SIGNALS["refreshing"] = True
    return _refresh_signals()


def structured_key(env_name: str) -> str:
    """provider_key for the decision / rerank adapters, with a refusal that names what to provision (the variable and
    the grant cards, from walter_secrets' own message), never a value or a storage path."""
    try:
        return provider_key(env_name)
    except Exception as exc:  # noqa: BLE001
        from structured import MissingGrant
        if type(exc).__name__ == "GrantError":
            raise MissingGrant(f"missing_grant: {str(exc)[:160]}") from None
        raise MissingGrant(f"key_unavailable: {env_name} ({type(exc).__name__})") from None


WARMED: dict = {"started": None, "decisions_ms": None, "keys": {}, "done_ms": None}


def warm_decisions() -> None:
    """The decision path first (cold start, 18/11): every key a decision route reads, the decision chain beside
    them, the declared signals. Measured: a first Bitwarden read in a fresh process is ~7 s (vault sync + list), so a preflight that
    came before it waited for the key and fell to its safe fallback. Local only: no model is called."""
    import structured
    t0 = time.perf_counter()

    def chain() -> None:
        try:
            decision_chain()
        except Exception:   # noqa: BLE001 — the decision endpoint says it when asked
            pass
    asked = threading.Thread(target=chain, daemon=True)   # the Router's CLI (~0.6 s) beside the vault's first read
    asked.start()
    names = list(dict.fromkeys(n for keys in structured.PROVIDER_KEYS.values() for n in keys))
    for name in names:
        a = time.perf_counter()
        try:
            provider_key(name)
            WARMED["keys"][name] = round((time.perf_counter() - a) * 1000)
        except Exception as exc:   # noqa: BLE001 — a missing grant is said by the call that needs it
            WARMED["keys"][name] = type(exc).__name__
    asked.join()
    try:
        decision_signals()
    except Exception:   # noqa: BLE001
        pass
    WARMED["decisions_ms"] = round((time.perf_counter() - t0) * 1000)


def warm() -> None:
    """Fill the caches at start-up (background): the decision path first, then the route of every chat task."""
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.perf_counter()
    WARMED["started"] = time.time()
    warm_decisions()

    def one(t: str) -> None:
        try:
            decision(t)
        except Exception:   # noqa: BLE001 — a task without route answers 400 when asked
            pass
    with ThreadPoolExecutor(4) as pool:   # the phone's poste first
        list(pool.map(one, sorted(chat_tasks(), key=lambda t: t != "voice_assist")))
    try:   # the decision chain, the declared signals and the rerank poste (preflight: hedged decision per message)
        decision_chain()
        decision_signals()
        decision("rerank")
    except Exception:   # noqa: BLE001 — said by the endpoint when asked
        pass
    for task in ("speech_to_speech", "stt_live"):   # live postes: a dictation or a call must not wait for a cold pick
        try:
            realtime_pick(task)
        except Exception:   # noqa: BLE001
            pass
    try:
        provider_key("GEMINI_API_KEY")
    except Exception:   # noqa: BLE001
        pass
    for name in ("OPENROUTER_API_KEY", "KIE_API_KEY", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_AI_TOKEN"):   # Bitwarden reads
        try:
            provider_key(name)
        except Exception:   # noqa: BLE001
            pass
    try:   # LiteLLM's first call pays its lazy imports: pay them now
        import litellm
        litellm.get_llm_provider("openrouter/google/gemini-3.8-flash")
    except Exception:   # noqa: BLE001
        pass
    WARMED["done_ms"] = round((time.perf_counter() - t0) * 1000)


def chat_tasks() -> list[str]:
    hit = _routes.get("__tasks__")
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    rows = [t for t in _router("tasks") if t.get("interface") == "chat"]
    tasks = [t["task"] for t in rows]
    _routes["__tasks__"] = (time.time(), tasks)
    _routes["__owner_tasks__"] = (time.time(), [t["task"] for t in rows if not t.get("internal")])
    return tasks


def owner_tasks() -> list[str]:
    """Chat tasks an owner message can ask for: the internal postes (memory extraction, compression, voice…) are
    for the modules that call them by name, never a plan's choice."""
    chat_tasks()
    return _routes["__owner_tasks__"][1]


# Anthropic caches only up to explicit markers. Without them every DSH step re-read its whole prompt (2026-11-07:
# 0 cache reads over the last 200 Claude subscription calls, 2.9 M input tokens). Marker 1 = tools + system (stable
# for a session), marker 2 = the last message (the conversation so far, re-read by the next step and the next turn).
ANTHROPIC_CACHE_POINTS = [{"location": "message", "role": "system"}, {"location": "message", "index": -1}]


# One payload, two cache systems (2026-11-24, payload lot 2). Callers order their payload from the most stable part to
# the least stable (tools, shared system text, this session's lines, history kept append-only, the turn's own context
# last) and may mark the end of a stable section with `cache_control` on a content part (the OpenAI-compatible
# convention LiteLLM and OpenRouter use). Each protocol then gets what it understands:
# - Anthropic (Claude subscription, Kie /claude, Claude through OpenRouter) caches only up to explicit markers (4 at
#   most). The caller's own system marker is kept (else one goes on the system text); one goes on the last message only
#   for a conversation — on a one-shot call it would write the unique tail at 1.25× and never be read (the devboard:
#   80–95 % of its Claude tokens were writes, 2026-11-14 → 23).
# - OpenAI protocols cache any repeated prefix by themselves: markers are removed and system parts joined back into the
#   very text the caller would have sent as one string, so their bytes (and their cache) do not change.
def anthropic_protocol(route: dict) -> bool:
    p, m = route.get("provider"), str(route.get("model") or "")
    return p == "claude-pro" or (p == "kie" and not m.startswith(KIE_GPT)) or (p == "openrouter" and m.startswith("anthropic/"))


def _all_text_parts(content) -> bool:
    return isinstance(content, list) and bool(content) and all(
        isinstance(p, dict) and p.get("type") == "text" for p in content)


def _unmarked(message: dict) -> dict:
    """The message as an OpenAI protocol takes it: system text parts joined, no cache marker anywhere."""
    m = {k: v for k, v in message.items() if k != "cache_control"}
    content = m.get("content")
    if m.get("role") in ("system", "developer") and _all_text_parts(content):
        m["content"] = "\n\n".join(p.get("text") or "" for p in content)
    elif isinstance(content, list):
        m["content"] = [{k: v for k, v in p.items() if k != "cache_control"} if isinstance(p, dict) else p for p in content]
    return m


ANTHROPIC_MAX_MARKS = 4


def _cache_marks(message: dict) -> int:
    content = message.get("content")
    parts = content if isinstance(content, list) else []
    return bool(message.get("cache_control")) + sum(1 for p in parts if isinstance(p, dict) and p.get("cache_control"))


def _with_cache_mark(message: dict) -> dict:
    """A copy of the message marked as a cache point: on the message for a text, on its last part for a list."""
    mark = {"type": "ephemeral"}
    content = message.get("content")
    if isinstance(content, str) and (content or message.get("role") == "tool"):    # Anthropic refuses an empty text
        return {**message, "cache_control": mark}
    if isinstance(content, list) and content and isinstance(content[-1], dict):
        return {**message, "content": [*content[:-1], {**content[-1], "cache_control": mark}]}
    return message


def cache_layout(route: dict, kwargs: dict, conf: dict | None = None) -> dict:
    """The call's cache layout for its route's protocol (switch: gateway.json `cache_layout.enabled`)."""
    conf = conf if conf is not None else (_CONF.get("cache_layout") or {})
    if not conf.get("enabled", True):
        return kwargs
    messages = kwargs.get("messages") or []
    if anthropic_protocol(route):
        talk = sum(1 for m in messages if isinstance(m, dict) and m.get("role") not in ("system", "developer"))
        conversation = bool(kwargs.get("tools") or talk > 1)
        marked = sum(_cache_marks(m) for m in messages if isinstance(m, dict))
        if marked:
            # LiteLLM drops every injection point once the caller marked anything (its `_should_stand_down`): from 24/11
            # to 18/12 the engine's socle marker cost each conversation its own (22 % read from cache instead of 91 %).
            # So the conversation's marker is written here, on a copy.
            kwargs.pop("cache_control_injection_points", None)
            if conversation and marked < ANTHROPIC_MAX_MARKS and not _cache_marks(messages[-1]):
                kwargs["messages"] = [*messages[:-1], _with_cache_mark(messages[-1])]
            return kwargs
        kwargs["cache_control_injection_points"] = [{"location": "message", "role": "system"},
                                                    *([{"location": "message", "index": -1}] if conversation else [])]
        return kwargs
    kwargs.pop("cache_control_injection_points", None)
    if any(isinstance(m, dict) and ("cache_control" in m or isinstance(m.get("content"), list)) for m in messages):
        kwargs["messages"] = [_unmarked(m) if isinstance(m, dict) else m for m in messages]
    return kwargs


def litellm_target(route: dict) -> dict | None:
    """LiteLLM arguments for one router route, or None when this gateway cannot run it (yet)."""
    p, m = route["provider"], route["model"]
    if p == "claude-pro":
        config = _CONF.get("claude_subscription") or {}
        return ({"model": m, "cache_control_injection_points": ANTHROPIC_CACHE_POINTS}
                if config.get("enabled") and m in config.get("verified_models", []) else None)
    if p == "antigravity":                                    # Google AI Pro: the official Antigravity CLI, text only
        from antigravity_subscription import base_id
        config = _CONF.get("antigravity_subscription") or {}
        verified = config.get("verified_models", [])
        return {"model": m} if config.get("enabled") and m in {*verified, *map(base_id, verified)} else None
    if p == "kie" and m.startswith("gemini-"):                # Kie Gemini = OpenAI chat completions, one path per model
        return {"model": f"openai/{m}", "api_base": f"https://api.kie.ai/{m}-openai/v1",
                "api_key": provider_key("KIE_API_KEY"), "extra_headers": {"User-Agent": UA},
                "allowed_openai_params": ["reasoning_effort"]}   # low|medium|high|xhigh (Kie docs); else dropped silently
    if p == "kie" and m.startswith(KIE_GPT):                 # Kie /codex = OpenAI Responses protocol
        key = provider_key("KIE_API_KEY")
        return {"model": f"openai/responses/{m}", "api_base": "https://api.kie.ai/codex/v1", "api_key": key,
                "extra_headers": {"User-Agent": UA}}
    if p == "kie":                                            # Kie /claude = Anthropic Messages protocol
        key = provider_key("KIE_API_KEY")
        return {"model": f"anthropic/{m}", "api_base": "https://api.kie.ai/claude", "api_key": key,
                "extra_headers": {"User-Agent": UA, "Authorization": f"Bearer {key}"},
                "cache_control_injection_points": ANTHROPIC_CACHE_POINTS}
    if p == "openrouter":
        target = {"model": f"openrouter/{m}", "api_key": provider_key("OPENROUTER_API_KEY")}
        if route.get("or_provider"):   # the router's host order: cheapest usable host first, the others as fallbacks
            target["extra_body"] = {"provider": route["or_provider"]}
        return target
    if p == "nanogpt":                                        # NanoGPT: OpenAI-compatible chat completions, own key
        return {"model": f"openai/{m}", "api_base": "https://api.nano-gpt.com/api/v1", "api_key": provider_key("NANOGPT_API_KEY"),
                "allowed_openai_params": ["reasoning_effort"]}   # LiteLLM knows none of its models: else dropped silently
    if p == "arnict":
        return {"model": f"openai/{m}", "api_base": "https://api.arnict.com/v1", "api_key": provider_key("ARNICT_API_KEY")}
    if p == "venice":                                         # Venice: OpenAI-compatible chat completions, own key
        return {"model": f"openai/{m}", "api_base": "https://api.venice.ai/api/v1", "api_key": provider_key("VENICE_API_KEY")}
    if p == "codex":                                          # ChatGPT subscription (Codex models), own login
        if not chatgpt_ready():
            return None
        return {"model": f"chatgpt/{m}"}
    return None


@functools.lru_cache(maxsize=1)
def _gemini_4_as_gemini_3() -> None:
    """LiteLLM 1.98 treats only ids containing "gemini-3" as the current Gemini generation (thinkingLevel, function
    call ids kept for strict matching, no penalty parameters); Gemini 4 got the old-generation request (16/12/2026).
    Later generations are the current one too."""
    from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import VertexGeminiConfig
    original = VertexGeminiConfig._is_gemini_3_or_newer
    VertexGeminiConfig._is_gemini_3_or_newer = staticmethod(
        lambda model: original(model) or bool(re.search(r"gemini-([4-9]|[1-9]\d)", model or "")))


async def provider_completion(route: dict, **kwargs):
    """One provider transport; Claude's native client contributes no agent context or tools."""
    if route.get("endpoint") == "transcriptions":            # a transcription-only model (stt poste, 2026-11-20)
        import transcription
        return await transcription.completion(route["model"], kwargs["api_key"], kwargs.get("messages") or [],
                                              stream=bool(kwargs.get("stream")), timeout=float(kwargs.get("timeout") or 180))
    kwargs = cache_layout(route, kwargs)                      # every provider call passes here: see cache_layout
    if route["provider"] == "antigravity":
        import antigravity_oauth
        from antigravity_subscription import completion as antigravity, _meter_after_call
        config = dict(_CONF["antigravity_subscription"])
        for key in ("cli", "home"):
            config[key] = str(_instance_path(config[key]))
        if antigravity_oauth.serves(route, config):           # Antigravity's own login, Gemini protocol (16/12/2026)
            import litellm
            _gemini_4_as_gemini_3()
            response = await litellm.acompletion(**antigravity_oauth.litellm_kwargs(route, kwargs, config))
            if not kwargs.get("stream"):
                response.model = route["model"]               # the level lives in the wire id (gemini-4-neon-high)
            from pathlib import Path as _P
            _meter_after_call(config, _P(config["home"]))
            return response
        return await antigravity(config, **kwargs)
    if route["provider"] != "claude-pro":
        import litellm
        response = await litellm.acompletion(**kwargs)
        # Kie's Gemini endpoint names no model in its answer (2026-12-04); its URL path is the model, so that is it
        if route["provider"] == "kie" and route["model"].startswith("gemini-") and not kwargs.get("stream") \
                and not getattr(response, "model", None):
            response.model = route["model"]
        return response
    import asyncio
    from walter_secrets import grants
    from claude_subscription import completion
    config = dict(_CONF["claude_subscription"])
    for key in ("cli", "state_dir", "usage_log"):
        if config.get(key):
            config[key] = str(_instance_path(config[key]))
    # The Router names the account when the provider has several (route.account = subscription id); which secret
    # serves it is this gateway's own setting (`accounts`), never a grant named by a caller.
    accounts = claude_accounts(config)
    account = route.get("account") or next(iter(accounts))
    if account not in accounts:
        raise ValueError("unknown_claude_account")
    config["account"] = account
    token = await asyncio.to_thread(grants.access, accounts[account])
    # An agent step (long context, deep reasoning) takes minutes; the transport's own 60 s default is for short
    # calls that name their timeout. Other providers get litellm's 600 s the same way.
    kwargs.setdefault("timeout", float(config.get("timeout") or 600))
    return await completion(config, token, **kwargs)


def claude_accounts(config: dict) -> dict[str, str]:
    """subscription id -> Walter Secrets grant, first = the default account (before accounts: one grant)."""
    return dict(config.get("accounts") or {"anthropic-pro": config.get("grant", "claude-subscription")})


def _rate_limited(exc: BaseException) -> bool:
    return type(exc).__name__ == "RateLimitError" or getattr(exc, "status_code", None) == 429


async def start_completion(route: dict, kwargs: dict, stream: bool, waits: tuple | None = None):
    """(response, iterator, first chunk): the call, up to its first token when streaming. A subscription's rate-limit
    refusal is waited out (RATE_LIMIT_WAITS) before the caller falls back to a paid route; not when another account
    of the same subscription comes next (waits=())."""
    import asyncio
    for wait in (*(RATE_LIMIT_WAITS if waits is None else waits), None):
        try:
            resp = await provider_completion(route, **kwargs)
            if not stream:
                return resp, None, None
            it = resp.__aiter__()
            return resp, it, await it.__anext__()
        except Exception as exc:
            if wait is None or route.get("access") != "subscription" or not _rate_limited(exc):
                raise
            await asyncio.sleep(wait)


def codex_access_token() -> str:
    """W.Alter's Codex access token, from its grant (renewed through the Codex CLI by walter-secrets)."""
    from walter_secrets import grants
    return grants.access(CODEX_GRANT)


def _codex_account_id() -> str:
    from walter_secrets import grants
    return grants.attribute(CODEX_GRANT, "account_id")


def _install_codex_auth() -> None:
    """LiteLLM's chatgpt provider reads W.Alter's Codex CLI session (read-only) instead of its own device login."""
    from litellm.llms.chatgpt.authenticator import Authenticator
    Authenticator.get_access_token = lambda self: codex_access_token()
    Authenticator.get_account_id = lambda self: _codex_account_id()
    _install_codex_stream_arguments()
    _install_codex_prompt_cache()


def codex_cache_request(req: dict, session_id: str | None, base: str, conf: dict | None = None) -> dict:
    """The ChatGPT request the backend can cache. Measured 2026-11-23 (payload lot 2, same 10k-token conversation
    replayed): the backend never reuses what follows a custom `instructions` text — 0 % cached without tools, only
    the tool block (≈ 55 %) with them, whatever the session id or the pause — while the same text sent as the first
    `developer` input item lets the next call reuse 92–98 % of the previous one. So `instructions` keeps only the
    base text the backend requires and the caller's system text opens the input. `prompt_cache_key` (the backend's
    routing key, which the Codex CLI sends and LiteLLM drops) carries the conversation's hashed session id.
    `base` is LiteLLM's Codex CLI text (`CHATGPT_DEFAULT_INSTRUCTIONS`, ~7.6 k chars, ~1 600 tokens): the backend does
    not require it — an empty `instructions` is accepted (measured 2026-11-25: HTTP 200, 12 tokens, cache 99 % on the
    2nd identical call against 81 % with the text, no measurable behaviour change over 204 replayed calls). With
    `base_instructions = "empty"` (Monsieur, 2026-11-25) it is dropped and `instructions` is sent empty.
    Switches: gateway.json `codex_prompt_cache` {developer_instructions, prompt_cache_key} (on by default),
    `base_instructions` ("litellm" by default = the text kept; "empty")."""
    conf = conf or {}
    text = req.get("instructions") or ""
    kept = "" if conf.get("base_instructions", "litellm") == "empty" else base
    if base and text.startswith(base):
        own = text[len(base):].lstrip("\n")
        if conf.get("developer_instructions", True) and own.strip() and isinstance(req.get("input"), list):
            req["instructions"] = kept
            req["input"] = [{"type": "message", "role": "developer",
                             "content": [{"type": "input_text", "text": own}]}, *req["input"]]
        elif not kept:
            req["instructions"] = own                    # only the caller's text, or empty when it had none
    if conf.get("prompt_cache_key", True) and session_id:
        req["prompt_cache_key"] = session_id
    return req


def _install_codex_prompt_cache() -> None:
    """Applies `codex_cache_request` to every ChatGPT (Codex) request LiteLLM builds. Idempotent."""
    from litellm.llms.chatgpt.common_utils import _normalize_litellm_params, get_chatgpt_default_instructions
    from litellm.llms.chatgpt.responses import transformation as RT
    cls = RT.ChatGPTResponsesAPIConfig
    if getattr(cls.transform_responses_api_request, "_walter_cache", False):
        return
    build = cls.transform_responses_api_request

    def transform_responses_api_request(self, model, input, response_api_optional_request_params, litellm_params,
                                        headers):
        req = build(self, model, input, response_api_optional_request_params, litellm_params, headers)
        # only the id this gateway set (codex_cache_session): LiteLLM's own fallback is a fresh id per call
        session = _normalize_litellm_params(litellm_params).get("litellm_session_id")
        return codex_cache_request(req, str(session) if session else None, get_chatgpt_default_instructions(),
                                   _CONF.get("codex_prompt_cache") or {})

    transform_responses_api_request._walter_cache = True
    cls.transform_responses_api_request = transform_responses_api_request


def _install_codex_stream_arguments() -> None:
    """Parallel tool calls on the ChatGPT backend stream no argument deltas: the arguments come only in each call's
    `response.output_item.done`, which LiteLLM's Responses→Chat stream bridge drops (it assumes the deltas carried
    them). Measured 2026-11-07: two parallel calls reached DSH as `{}` and `{}`. When a call's arguments were not
    streamed, this emits them from its done event, as one argument delta of that call. Idempotent."""
    from litellm.completion_extras.litellm_responses_transformation import transformation as T
    it = T.OpenAiResponsesToChatCompletionStreamIterator
    if getattr(it.chunk_parser, "_walter_arguments", False):
        return
    parse = it.chunk_parser

    def chunk_parser(self, chunk):
        kind = chunk.get("type") if isinstance(chunk, dict) else None
        kind = getattr(kind, "value", kind)
        streamed = self.__dict__.setdefault("_walter_streamed", set())
        if kind in ("response.function_call_arguments.delta", "response.custom_tool_call_input.delta") \
                and chunk.get("delta"):
            streamed.add(chunk.get("output_index", 0))
        item = chunk.get("item") or {} if isinstance(chunk, dict) else {}
        if kind == "response.output_item.done" and item.get("type") == "function_call" and item.get("arguments") \
                and chunk.get("output_index", 0) not in streamed:
            streamed.add(chunk.get("output_index", 0))
            return parse(self, {"type": "response.function_call_arguments.delta", "delta": item["arguments"],
                                "output_index": chunk.get("output_index", 0), "item_id": item.get("id")})
        return parse(self, chunk)

    chunk_parser._walter_arguments = True
    it.chunk_parser = chunk_parser


def codex_cache_session(agent: str, task: str, body: dict, correlation: dict) -> str:
    """The ChatGPT backend keeps a prompt prefix warm on the server a session id is routed to; LiteLLM draws a new id
    per call, so a repeated prefix was cached by chance only (walter-memory: 0 % on 203 calls, 2026-11-07). The id is
    stable per conversation (the harness session) or per caller and instructions (agent, task, system text), and it is
    a hash: no internal identifier reaches the provider."""
    import hashlib
    import uuid
    if correlation.get("session_id"):
        key = "session:" + str(correlation["session_id"])
    else:
        system = next((m.get("content") for m in body.get("messages") or []
                       if isinstance(m, dict) and m.get("role") in ("system", "developer")), "")
        if isinstance(system, list) and all(isinstance(p, dict) and p.get("type") == "text" for p in system):
            # The caller marks the end of the part every session shares (`cache_control`: the engine's socle and its
            # communication profile); only that part names the prefix. Until 2026-11-25 the key hashed the first
            # 8 000 chars of all blocks joined, so a socle shorter than that let each session's own lines into the
            # key and the cache was lost between sessions (lot 3c variant s1: 9 % cached).
            marked = [i for i, p in enumerate(system) if p.get("cache_control")]
            system = "\n\n".join(p.get("text") or "" for p in (system[:marked[-1] + 1] if marked else system))
        system = system if isinstance(system, str) else json.dumps(system, ensure_ascii=False, sort_keys=True)
        key = f"prefix:{agent}:{task.split('/')[0]}:{hashlib.sha256(system[:8000].encode()).hexdigest()}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "walter-llm/codex/" + key))


def chatgpt_ready() -> bool:
    try:
        from walter_secrets import grants
        return grants.check(CODEX_GRANT)["ok"]
    except Exception:  # noqa: BLE001 — readiness probe: any failure means not ready
        return False


def request_needs(body: dict) -> dict:
    """What a call asks of its model, without its content (owner 2026-11-22: a challenger is judged against what each
    poste really uses — images, tools, JSON, several answers…). Counted, never copied: no text enters the journal."""
    parts = Counter()
    for m in body.get("messages") or []:
        content = m.get("content") if isinstance(m, dict) else None
        for c in content if isinstance(content, list) else []:
            if isinstance(c, dict) and c.get("type") not in (None, "text"):
                parts[str(c["type"])] += 1
    out = {k: v for k, v in parts.items()}
    if body.get("tools"):
        out["tools"] = len(body["tools"])
    fmt = (body.get("response_format") or {}).get("type") if isinstance(body.get("response_format"), dict) else None
    if fmt and fmt != "text":
        out["format"] = fmt
    if isinstance(body.get("n"), int) and body["n"] > 1:
        out["n"] = body["n"]
    for k in ("max_tokens", "max_completion_tokens", "logprobs"):
        if body.get(k):
            out[k] = body[k]
    return out


def decision_needs(body: dict) -> dict:
    """The same counts for a typed decision: media beside the state, samples, question kinds (never the state)."""
    out = dict(Counter(str(m.get("type")) for m in body.get("media") or [] if isinstance(m, dict)))
    qs = body.get("questions")
    qs = list(qs.values()) if isinstance(qs, dict) else qs if isinstance(qs, list) else []
    kinds = Counter(("multiple" if q.get("multiple") else str(q.get("type"))) for q in qs
                    if isinstance(q, dict) and q.get("type"))
    if kinds:
        out["kinds"] = dict(kinds)
    if isinstance(body.get("samples"), int) and body["samples"] > 1:
        out["n"] = body["samples"]
    return out


def json_instruction(fmt: dict) -> str:
    schema = (fmt.get("json_schema") or {}).get("schema")
    return ("Réponds uniquement par un objet JSON valide, sans texte autour ni bloc de code."
            + (f" Il doit respecter exactement ce schéma JSON : {json.dumps(schema, ensure_ascii=False)}" if schema else ""))


def as_json(text: str | None) -> str:
    """The JSON object of a Codex answer; ValueError (= next route, which honours response_format) when there is none."""
    t = (text or "").strip()
    t = t[t.find("{"):t.rfind("}") + 1] if "{" in t else t
    json.loads(t)
    return t


async def exact_call(spec: dict) -> dict:
    """Local router transport: one provider, one model, no retries or model fallbacks.

    Keys remain in the gateway. The caller owns provider order, conversation and notices.
    This CLI operation opens no unauthenticated HTTP endpoint.
    """
    import litellm
    import re

    route = spec.get("route") or {}
    provider, model = route.get("provider"), route.get("model")
    if provider not in {"kie", "openrouter", "codex", "nanogpt", "arnict", "venice", "claude-pro", "antigravity"} or not isinstance(model, str) or not model.strip():
        return {"ok": False, "error": "invalid_route"}
    try:
        test = os.environ.get("WALTER_RUN_CHANNEL") == "test"
        if test and provider in PAID:
            refused = test_gate(route, spec)
            if refused:
                return {"ok": False, "error": "test_budget", "detail": refused}
        if test and provider not in PAID:        # a subscription: production's reserve first (TEST_BUDGET)
            reserved = exact_test_reserve(route)
            if reserved:
                return {"ok": False, "error": "test_budget", "detail": reserved}
            opened = candidate(route)
            if opened:   # this one-call process only: the service never runs exact_call
                name = CANDIDATE_CONF[provider]
                _CONF[name] = {**_CONF[name], "verified_models": [*(_CONF[name].get("verified_models") or []), *opened]}
        if provider == "codex":
            _install_codex_auth()
        target = litellm_target(route)
        if target is None:
            return {"ok": False, "error": "provider_unavailable"}
        litellm.suppress_debug_info = True
        litellm.drop_params = True
        kwargs = {**target, "messages": spec["messages"], "stream": False, "num_retries": 0,
                  "fallbacks": [], "timeout": max(0.1, float(spec.get("timeout") or 60))}
        if spec.get("tools"):
            kwargs["tools"] = spec["tools"]
        if route.get("reasoning") and route["reasoning"] not in {"none", "non-reasoning"}:
            kwargs["reasoning_effort"] = route["reasoning"]
        # litellm's Codex (ChatGPT) transport lists no `reasoning_effort` for any model and drop_params removed it silently:
        # every Codex call ran at the backend's default effort whatever the route said (20/11/2026, request captured
        # on a local stub). Allowed explicitly, it goes out as reasoning.effort.
        if provider == "codex" and kwargs.get("reasoning_effort"):
            kwargs["allowed_openai_params"] = ["reasoning_effort"]
        response = await provider_completion(route, **kwargs)
        if test:
            _charge(route, {"channel": "test", "agent": "walter-router"}, _telemetry(response), spec)
        message = response.choices[0].message.model_dump(exclude_none=True)
        returned_model = response.model
        # Provider prefixes and punctuation differ; a different model is never accepted as success.
        def identity(value):
            return re.sub(r"[^a-z0-9]", "", value.rsplit("/", 1)[-1].lower())
        if not returned_model or identity(returned_model) != identity(model):
            return {"ok": False, "error": "provider_model_mismatch"}
        if response.choices[0].finish_reason not in {"stop", "tool_calls", "function_call", "end_turn"}:
            return {"ok": False, "error": "provider_incomplete_response"}
        if not message.get("content") and not message.get("tool_calls"):
            return {"ok": False, "error": "empty_provider_response"}
        return {"ok": True, "message": message, "provider": provider, "model": model,
                "response_model": returned_model, "response_id": response.id, **_telemetry(response)}
    except Exception as exc:
        # Provider exception text can contain credentials, payloads and URLs: return only its type.
        status = getattr(exc, "status_code", None)
        return {"ok": False, "error": type(exc).__name__,
                **({"status_code": status} if isinstance(status, int) else {})}


# ───────────────────────── logging ─────────────────────────
def _usage(resp) -> dict | None:
    u = getattr(resp, "usage", None)
    if not u:
        return None
    def get(obj, key):
        return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    details = get(u, "prompt_tokens_details")
    cw = get(u, "cache_creation_input_tokens") or get(details, "cache_creation_tokens")
    out = {"in": get(u, "prompt_tokens"), "out": get(u, "completion_tokens"),
           "cached": get(details, "cached_tokens")}
    if cw:
        out["cache_write"] = cw
    return out


def _est_input_tokens(body: dict) -> int:
    """Fast local estimate of input tokens for cache-aware marginal-cost route arbitration."""
    chars = 0
    images = 0
    for m in body.get("messages") or ():
        if not isinstance(m, dict):
            continue
        c = m.get("content")
        if isinstance(c, str):
            chars += len(c)
        elif isinstance(c, list):
            for part in c:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    chars += len(str(part.get("text") or ""))
                elif part.get("type") == "image_url":
                    images += 1
    tools = body.get("tools")
    if tools:
        try:
            chars += len(json.dumps(tools, ensure_ascii=False))
        except (TypeError, ValueError):
            pass
    return max(0, chars // 4 + images * 1000)


def _with_json_instruction(messages: list, response_format: dict) -> list:
    """Append JSON output guidance into the existing single system/developer block so Claude & Codex keep ONE contiguous
    cacheable system prefix instead of splitting system messages across two blocks."""
    instr = json_instruction(response_format)
    msgs = list(messages or [])
    if msgs and isinstance(msgs[0], dict) and msgs[0].get("role") in ("system", "developer"):
        m0 = dict(msgs[0])
        c = m0.get("content")
        if isinstance(c, str):
            m0["content"] = (c.rstrip() + "\n\n" + instr) if c.strip() else instr
            return [m0, *msgs[1:]]
        if isinstance(c, list):
            m0["content"] = [*c, {"type": "text", "text": "\n\n" + instr}]
            return [m0, *msgs[1:]]
    return [{"role": "system", "content": instr}, *msgs]


def _prefix_tokens_of(telemetry: dict) -> int:
    u = (telemetry or {}).get("usage") or {}
    return max(int(u.get("cached") or 0), int(u.get("cache_write") or 0))


def _number(value) -> float | None:
    """A finite nonnegative measurement, or unknown when missing or malformed."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) and result >= 0 else None


def _telemetry(resp) -> dict:
    """Vendor-reported cost and transport estimate stay distinguishable; absence is never zero."""
    usage = getattr(resp, "usage", None)
    cost = _number(usage.get("cost") if isinstance(usage, dict) else getattr(usage, "cost", None))
    status = "reported" if cost is not None else "unknown"
    if cost is None:
        hidden = getattr(resp, "_hidden_params", None) or {}
        cost = _number(hidden.get("response_cost")) if isinstance(hidden, dict) else None
        # LiteLLM may synthesize zero when pricing/usage is unavailable. Only an explicit
        # provider usage.cost is evidence for zero; a hidden zero has no such provenance.
        if cost is not None and cost > 0:
            status = "estimated"
        else:
            cost = None
    return {"usage": _usage(resp), "cost_usd": cost, "cost_status": status}


def _uuid(value) -> str | None:
    """Validate a local correlation identifier without echoing its supplied value."""
    if value is None or value == "":
        return None
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("invalid correlation identifier") from None


def _dsh_session(value) -> str | None:
    """Accept DSH's native session-UUID and bare UUID forms, preserving exact local identity."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("invalid session identifier")
    _uuid(value.removeprefix("session-"))
    if not value:
        raise ValueError("invalid session identifier")
    return value


_MEMORY_GATEWAY_URL = os.environ.get("WALTER_MEMORY_GATEWAY_URL", "http://127.0.0.1:8890").rstrip("/")
_MEMORY_TOKEN_CACHE: dict[str, object] = {"val": None, "loaded": False}
_MEMORY_HTTP_CLIENT: dict[str, object] = {}


def _memory_gateway_token() -> str:
    if not _MEMORY_TOKEN_CACHE["loaded"]:
        tok = (os.environ.get("WALTER_MEMORY_GATEWAY_TOKEN") or "").strip()
        if not tok:
            mem_root = _walter("path", "memory")
            env_file = (Path(mem_root) / ".env") if mem_root else Path("")
            if env_file.is_file():
                try:
                    for line in env_file.read_text(encoding="utf-8").splitlines():
                        line = line.strip()
                        if line.startswith("WALTER_MEMORY_GATEWAY_TOKEN="):
                            tok = line.split("=", 1)[1].strip().strip('"').strip("'")
                            break
                except OSError:
                    pass
        _MEMORY_TOKEN_CACHE["val"] = tok
        _MEMORY_TOKEN_CACHE["loaded"] = True
    return str(_MEMORY_TOKEN_CACHE["val"] or "")


def _memory_http_get(path: str, params: dict) -> dict | None:
    """Fast pooled HTTP call to walter-memory-gateway (:8890). Returns None on transport/404 so caller falls back to CLI."""
    tok = _memory_gateway_token()
    if not tok:
        return None
    try:
        import httpx
        client = _MEMORY_HTTP_CLIENT.get("c")
        if client is None:
            client = httpx.Client(base_url=_MEMORY_GATEWAY_URL, timeout=2.0,
                                  limits=httpx.Limits(max_connections=16, max_keepalive_connections=8))
            _MEMORY_HTTP_CLIENT["c"] = client
        r = client.get(path, params=params, headers={"Authorization": f"Bearer {tok}"})
        if r.status_code == 200:
            data = r.json()
            return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001 — fallback to CLI cleanly
        return None
    return None


def _session_run(session: str) -> dict:
    """Metadata-only lookup via warm Memory HTTP gateway (:8890), falling back to CLI."""
    http_get = globals().get("_memory_http_get")
    row = http_get("/v1/runs/find", {"session": session, "open_only": "true"}) if http_get else None
    if row is not None:
        return row
    try:
        p = subprocess.run(["walter-memory", "runs", "find", "--session", session, "--open-only"],
                           capture_output=True, text=True, timeout=10)
        row = json.loads(p.stdout) if p.returncode == 0 else {}
        return row if isinstance(row, dict) else {}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {}


def _run_metadata(run_id: str) -> dict:
    """Validate explicit request correlation via warm Memory HTTP gateway (:8890), falling back to CLI."""
    http_get = globals().get("_memory_http_get")
    row = http_get("/v1/runs/find", {"run_id": run_id, "open_only": "true"}) if http_get else None
    if row is not None:
        return row
    try:
        p = subprocess.run(["walter-memory", "runs", "find", run_id, "--open-only"],
                           capture_output=True, text=True, timeout=10)
        row = json.loads(p.stdout) if p.returncode == 0 else {}
        return row if isinstance(row, dict) else {}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {}


def _channel(row: dict) -> str | None:
    """The channel of an identified run, for the test budget and the journal: `test` when the run was asked by a test
    account of the engine (`engine_session` = `<door>/<account>/<conversation>` of the run or of the run it works
    for, as Memory's metadata lookup gives it), whatever channel the engine gave it."""
    session = row.get("engine_session")
    parts = session.split("/") if isinstance(session, str) else []
    if len(parts) >= 2 and parts[1] in (TEST_BUDGET.get("accounts") or ()):
        return "test"
    return row.get("channel")


async def _correlation(request, body: dict, agent: str) -> dict:
    """Request-local transport metadata. DSH's public pi-ai cache key carries its native session identity only
    to this local gateway; it is consumed here and never forwarded to a provider as an internal identifier."""
    import asyncio
    from fastapi import HTTPException
    def checked(row, expected=None):
        if not isinstance(row, dict) or row.get("status") != "open" or not row.get("run_id"):
            raise HTTPException(409, "identified run context unavailable or not open")
        resolved = _uuid(row["run_id"])
        if expected and resolved != expected:
            raise HTTPException(409, "identified run context mismatch")
        # This gateway has no pseudonymization stage. Private and unclassified identified
        # contexts cannot use a cloud route. Untracked legacy calls are a separate scope.
        if row.get("privacy_class") != "cloud_allowed":
            raise HTTPException(403, "identified context is not authorized for raw cloud transport")
        return resolved
    try:
        out = {"run_id": _uuid(request.headers.get("X-Walter-Run-Id")),
               "task_id": _uuid(request.headers.get("X-Walter-Task-Id"))}
        # the caller's budget label (Walter Memory: recurring | backfill…): logged for the Router's spend kinds, never
        # forwarded, never a policy (06/12/2026)
        budget = (request.headers.get("X-Walter-Budget") or "").strip().lower()
        if budget and re.fullmatch(r"[a-z_-]{1,32}", budget):
            out["budget"] = budget
        # Priority (interactive | background) and access policy (any | subscription_only) for centralized Router allocation
        priority = (request.headers.get("X-Walter-Priority") or "").strip().lower()
        if priority in ("interactive", "background"):
            out["priority"] = priority
        elif budget == "backfill":
            out["priority"] = "background"
        access_policy = (request.headers.get("X-Walter-Access-Policy") or "").strip().lower()
        if access_policy == "subscription_only":
            out["access_policy"] = "subscription_only"
        cache_session = (request.headers.get("X-Walter-Session-Id") or "").strip()[:120]
        if cache_session:
            out["cache_session"] = cache_session
        if out["run_id"]:
            row = await asyncio.to_thread(_run_metadata, out["run_id"])
            out["run_id"] = checked(row, out["run_id"])
            out["correlation_status"] = "resolved"
            out["channel"] = _channel(row)
            out["requested"] = row.get("requested")
            # the whole work this run serves (22/12/2026: a sub-agent names its owner's turn): a label for the usage
            # table, never a policy; without it the run is its own work
            out["root_run_id"] = _uuid(request.headers.get("X-Walter-Root-Run-Id")) or out["run_id"]
        if agent == "dsh":
            session_id = _dsh_session(body.pop("prompt_cache_key", None))
            body.pop("prompt_cache_retention", None)
            if session_id:
                session = "dsh/vm/" + session_id
                row = await asyncio.to_thread(_session_run, session)
                found = checked(row)
                if out["run_id"] and out["run_id"] != found:
                    raise HTTPException(400, "conflicting correlation identifiers")
                out.update(run_id=found, session_id=session, correlation_status="resolved", channel=_channel(row),
                           requested=row.get("requested"))
        if out["task_id"] and not out["run_id"]:
            raise HTTPException(409, "task correlation requires a resolved run")
        # A caller may declare its calls tests (`X-Walter-Channel: test`: benches, judges, replays run with
        # WALTER_RUN_CHANNEL=test, 2026-11-26). The label only ever tightens: no other value is read from it.
        if (request.headers.get("X-Walter-Channel") or "").strip().lower() == "test":
            out["channel"] = "test"
        return {k: v for k, v in out.items() if v is not None}
    except ValueError:
        raise HTTPException(400, "invalid correlation identifier") from None


def planned_task(asked: str, requested: dict | None) -> tuple[str, str | None]:
    """(Router task for this call, what the plan set). Lot 2 (2026-11-07): `auto` takes the task and tier the
    preflight asked for this owner message (written on the run); an explicitly chosen task keeps its task and gets
    the plan's tier only. Without a plan nothing changes (auto = DEFAULT_TASK). One plan per owner message, so every
    model call of the turn gets the same answer (and the same model). A `pinned_level` (2026-11-16: a tier the owner
    pinned on the conversation through the Engine API) replaces the preflight's level; the task stays the plan's."""
    exact = exact_task(requested) if isinstance(requested, dict) else None
    if exact:   # the owner named a model for this run (Engine API delegation, lot E5): exactly that one
        return exact, "model"
    if "?require=" in asked:   # the caller's own constraint (Portal « Obliterated », 2026-12-24): the plan changes nothing
        return asked, None
    task = DEFAULT_TASK if asked in ("auto", "walter") and not requested else asked
    if not requested:
        return task, None
    known = set(owner_tasks())
    # a tier the owner pinned on the conversation (a board's resume: L3) wins over the one the preflight judged
    level = next((v for v in (requested.get("pinned_level"), requested.get("level")) if v in ("L1", "L2", "L3")), None)
    if asked in ("auto", "walter"):
        task = requested.get("task") if requested.get("task") in known else DEFAULT_TASK
    # Propagate hard capability requirements from preflight (e.g. model_profile.require=["vision"]).
    known_reqs = ("vision", "video_input", "unrestricted", "open_weights")
    req_list = requested.get("require") if isinstance(requested.get("require"), list) else []
    req = next((r for r in req_list if r in known_reqs), None)
    req_suffix = f"?require={req}" if req and "?require=" not in task else ""
    if level and "/" not in task:
        return f"{task}/{level}{req_suffix}", f"{'task+' if asked in ('auto', 'walter') else ''}level"
    return f"{task}{req_suffix}", "task" if asked in ("auto", "walter") else None


def _text_parts(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    return [p.get("text", "") for p in content or [] if isinstance(p, dict) and p.get("type") == "text"]


def rule_answer(requested: dict | None, body: dict) -> str | None:
    """The preflight's rule answer, only when this request ends on the very owner message it answers (its hash):
    never for a tool step, a title request or another message of the session. The owner message is looked for in
    the trailing block of user rows (no assistant or tool row after it): DSH sends it followed by its own user rows
    (workspace instructions, runtime snapshot), and the hook's context before it."""
    if not requested or not requested.get("answer") or not requested.get("message_sha"):
        return None
    tail = []
    for message in reversed(body.get("messages") or []):
        if not isinstance(message, dict) or message.get("role") != "user":
            break
        tail.append(message)
    for message in tail:
        parts = _text_parts(message.get("content"))
        candidates = [*parts, "".join(parts), *(line for p in parts for line in p.split("\n\n"))]
        if any(hashlib.sha256(c.strip().encode()).hexdigest() == requested["message_sha"] for c in candidates if c.strip()):
            return str(requested["answer"])
    return None


def _rule_completion(text: str) -> dict:
    return {"id": f"walter-rule-{uuid.uuid4().hex[:12]}", "object": "chat.completion", "created": int(time.time()),
            "model": "walter-context-rule", "choices": [{"index": 0, "finish_reason": "stop",
                                                         "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}


async def _rule_stream(text: str):
    head = {"id": f"walter-rule-{uuid.uuid4().hex[:12]}", "object": "chat.completion.chunk", "created": int(time.time()),
            "model": "walter-context-rule"}
    yield "data: " + json.dumps({**head, "choices": [{"index": 0, "delta": {"role": "assistant", "content": text},
                                                      "finish_reason": None}]}) + "\n\n"
    yield "data: " + json.dumps({**head, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                                 "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}) + "\n\n"
    yield "data: [DONE]\n\n"


def _rule_routing(run_id: str) -> None:
    try:
        subprocess.run(["walter-memory", "runs", "routing", run_id], input=json.dumps(
            {"applied": True, "via": "walter-context rule answer (no model)", "provider": "none"}),
            text=True, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass


def _record_attempt(row: dict, entry: dict) -> None:
    """Persist through public ports. DSH routing becomes applied only after an observed response."""
    try:
        subprocess.run([ROUTER, "log-exec", json.dumps(row)], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass
    if (entry.get("agent") == "dsh" and entry.get("correlation_status") == "resolved"
            and entry.get("run_id") and entry.get("observed_model")):
        routing = {"applied": True, "via": "walter-llm observed response",
                   **{key: entry.get(key) for key in ("model_id", "model", "provider", "observed_model")}}
        try:
            subprocess.run(["walter-memory", "runs", "routing", entry["run_id"]],
                           input=json.dumps(routing), text=True, capture_output=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            pass  # Routing is an observation, never a reason to repeat the provider call.


def log(entry: dict) -> None:
    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}
    try:
        with LOG.open("a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass
    if entry.get("provider"):                                 # teach the router (background, best effort)
        row = {"task": entry.get("task"), "model_id": entry.get("model_id"), "provider": entry["provider"],
               "model": entry.get("model"), "ok": entry.get("ok"), "seconds": entry.get("seconds"),
               "kind": entry.get("kind") or "text",
               "role": f"agent:{entry.get('agent')}",
               **{k: entry.get(k) for k in ("run_id", "task_id", "usage", "cost_usd", "cost_status", "skipped", "account",
                                             "reasoning", "root_run_id")}}
        threading.Thread(target=_record_attempt, args=(row, entry), daemon=True).start()


# Reserved subscription accounts (05/12/2026, Monsieur: « Le compte Claude n°2 est réservé en priorité au
# développement et à la compréhension approfondie par le Builder » — the Builder and the dev sessions reach it outside
# this gateway). Config `claude_subscription.reserved` = {account: {"channels": [...], "agents": [...]}}: through this
# gateway such an account serves only those channels (the owner's own messages) and agents; others pass it and go on
# to the next route — another subscription first (the Router's subscription_substitutes), then the paid ones (06/12:
# « Ne bloque pas les routes payantes de secours »; the n°1 account is kept for the engine). Re-read on change.
_RESERVED: dict = {"mtime": None, "accounts": {}}


def reserved_accounts() -> dict:
    try:
        mtime = _CONF_PATH.stat().st_mtime
        if mtime != _RESERVED["mtime"]:
            conf = json.loads(_CONF_PATH.read_text()).get("claude_subscription") or {}
            _RESERVED.update(mtime=mtime, accounts={k: v for k, v in (conf.get("reserved") or {}).items()
                                                    if not k.startswith("_") and isinstance(v, dict)})
    except (OSError, ValueError):
        pass
    return _RESERVED["accounts"]


def account_reserved(route: dict, agent: str, correlation: dict) -> str | None:
    """"account_reserved" or "interactive_reserve:*" when this route's account is kept for others than this caller, else None."""
    rule = reserved_accounts().get(route.get("account") or "")
    if not rule:
        return None
    if agent in (rule.get("agents") or ()) or (correlation.get("channel") or "") in (rule.get("channels") or ()):
        return None
    if correlation.get("priority") == "background" and isinstance(rule.get("background_surplus"), dict):
        try:
            from walter_router.serve import allocation as _alloc
        except Exception:  # noqa: BLE001
            _alloc = None
            here = globals().get("HERE")
            if here is not None:
                import importlib.util
                p = Path(here).resolve().parent / "serve" / "allocation.py"
                if p.exists():
                    spec = importlib.util.spec_from_file_location("_walter_router_allocation", p)
                    if spec and spec.loader:
                        _alloc = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(_alloc)
                        sys.modules.setdefault("walter_router.serve.allocation", _alloc)
        if _alloc is not None:
            ok, reason = _alloc.background_surplus_allowed(route, rule)
            return None if ok else (reason or "interactive_reserve")
    return "account_reserved"


# ───────────────────────── conversational web services (2026-11-08) ─────────────────────────
# A web chat interface used as a service: the Router decides by rule (config `web_services`: service → Browse
# recipe host/capability, engine session, owner login site, enabled), Browse executes (its recipes, its engine
# sessions, no LLM on a validated recipe), the reply comes back verbatim with its metadata. Re-read on change:
# enabling a service needs no restart. A disabled service is refused here, before any browser action.
_WEB: dict = {"mtime": None, "services": {}}


def web_services() -> dict:
    try:
        mtime = _CONF_PATH.stat().st_mtime
        if mtime != _WEB["mtime"]:
            _WEB.update(mtime=mtime, services=json.loads(_CONF_PATH.read_text()).get("web_services") or {})
    except (OSError, ValueError):
        pass
    return {k: v for k, v in _WEB["services"].items() if not k.startswith("_") and isinstance(v, dict)}


@functools.lru_cache(maxsize=1)
def _browse_converse():
    """Browse's public client (walter_browse.converse), in process: no subprocess on the fast path."""
    root = _walter("path", "browse")
    if root not in sys.path:
        sys.path.append(root)
    from walter_browse import converse
    return converse


@functools.lru_cache(maxsize=1)
def _browse_entity():
    root = _walter("path", "browse")
    if root not in sys.path:
        sys.path.append(root)
    from walter_browse.converse import entity
    return entity


def web_entity(agent: str, body: dict) -> tuple[int, dict]:
    """The side panel of an underlined element of a web service's reply (ChatGPT, 2026-11-30), read by Browse in the
    owner's session; its images travel back in the response like a reply's files."""
    import base64
    t0 = time.perf_counter()
    service = str(body.get("service") or "").strip()
    rule = web_services().get(service)
    if rule is None:
        return 404, {"ok": False, "error": "unknown_service"}
    if not rule.get("enabled"):
        return 403, {"ok": False, "error": "service_disabled"}
    name = " ".join(str(body.get("name") or "").split())
    if not name or len(name) > 300:
        return 400, {"ok": False, "error": "name must be 1..300 characters"}
    clip = lambda v, n: (str(v)[:n] if v else None)  # noqa: E731
    extra = body.get("extra") if isinstance(body.get("extra"), dict) else None
    out = _browse_entity()(rule["host"], rule.get("capability", "chat"), name,
                           conversation=str(body.get("conversation") or "default")[:200], session=rule.get("session"),
                           category=clip(body.get("category"), 80), message_id=clip(body.get("message_id"), 80),
                           extra={k: str(v)[:200] for k, v in list(extra.items())[:4]} if extra else None)
    budget = 40 * 1024 * 1024
    for f in out.get("files") or []:
        path = f.pop("path", None)
        if path and f.get("bytes", 0) <= budget:
            try:
                raw = Path(path).read_bytes()
                f["data"] = base64.b64encode(raw).decode()
                budget -= len(raw)
            except OSError:
                f["error"] = "unreadable"
    seconds = round(time.perf_counter() - t0, 3)
    log({"agent": agent, "task": f"web:{service}:entity", "provider": f"web:{service}", "model": "entity", "kind": "web",
         "ok": bool(out.get("ok")), "seconds": seconds, "error": out.get("error"),
         "files_out": len(out.get("files") or [])})            # metadata only, never the name or the panel
    return 200, out


DOT_OPS = {"info", "messages", "file", "send", "answer"}


def web_dot(agent: str, body: dict) -> tuple[int, dict]:
    """Dot, the owner's persistent ChatGPT agent (owner 2026-12-14, « l'accès à Dot » in the Portal): the room read,
    a message sent as him, an approval answered — by Browse in his logged-in session (walter_browse.converse.dot).
    Owner rule `web_services.dot` (enabled, session). Logged without content."""
    import base64
    t0 = time.perf_counter()
    rule = web_services().get("dot")
    if rule is None:
        return 404, {"ok": False, "error": "unknown_service"}
    if not rule.get("enabled"):
        return 403, {"ok": False, "error": "service_disabled"}
    op = str(body.get("op") or "")
    if op not in DOT_OPS:
        return 400, {"ok": False, "error": "unknown_op"}
    kw: dict = {"session": rule.get("session") or "chatgpt"}
    if op == "messages":
        kw["limit"] = int(body.get("limit") or 30)
        if isinstance(body.get("before"), str) and body["before"]:
            kw["before"] = body["before"][:300]
    elif op == "file":
        kw["url"] = str(body.get("url") or "")[:4000]
    elif op == "send":
        text = str(body.get("text") or "")
        files_in = body.get("files") or []
        if not isinstance(files_in, list) or len(files_in) > 10:
            return 400, {"ok": False, "error": "files must be a list of at most 10 {name, data(base64)}"}
        if (not text.strip() and not files_in) or len(text) > 40000:
            return 400, {"ok": False, "error": "text must be 1..40000 characters (or files only)"}
        kw["text"] = text
    elif op == "answer":
        kw["message_id"] = str(body.get("message_id") or "")[:300]
        kw["decision"] = str(body.get("decision") or "")
    root = _walter("path", "browse")
    if root not in sys.path:
        sys.path.append(root)
    from walter_browse.converse import dot
    if op == "send" and files_in:      # his files to Dot (owner 2026-12-17): a 0700 folder, removed after the send
        import tempfile
        with tempfile.TemporaryDirectory(prefix="walter-dot-") as tmp:
            paths = []
            for n, f in enumerate(files_in):
                try:
                    data = base64.b64decode(f["data"], validate=True)
                except (KeyError, TypeError, ValueError):
                    return 400, {"ok": False, "error": f"files[{n}]: name and base64 data required"}
                if len(data) > 50 * 1024 * 1024:
                    return 413, {"ok": False, "error": f"files[{n}] larger than 50 MB"}
                name = re.sub(r"[^\w.\- ]+", "_", Path(str(f.get("name") or f"file-{n + 1}")).name).strip() \
                    or f"file-{n + 1}"
                path = Path(tmp) / f"{n}" / name
                path.parent.mkdir()
                path.write_bytes(data)
                paths.append(str(path))
            out = dot(op, files=paths, **kw)
    else:
        out = dot(op, **kw)
    if op == "file" and out.get("ok"):
        out["data"] = base64.b64encode(out.get("data") or b"").decode("ascii")
    if op != "messages":           # the follower reads every second: only actions are worth a line
        log({"agent": agent, "task": "web/dot", "kind": "web", "model_id": "dot", "ok": bool(out.get("ok")),
             "seconds": round(time.perf_counter() - t0, 2), "web": {"op": op, "error": out.get("error")}})
    return (200 if out.get("ok") else 502), out


def web_converse(agent: str, body: dict, on_progress=None) -> tuple[int, dict]:
    t0 = time.perf_counter()
    service = str(body.get("service") or "").strip()
    if not service:     # no service named: the only enabled one, else the caller must choose
        enabled = [k for k, v in web_services().items() if v.get("enabled")]
        if len(enabled) != 1:
            return 400, {"ok": False, "error": "service required", "services": enabled}
        service = enabled[0]
    rule = web_services().get(service)
    if rule is None:
        return 404, {"ok": False, "error": "unknown_service", "services": sorted(web_services())}
    if not rule.get("enabled"):
        return 403, {"ok": False, "error": "service_disabled", "service": service, "note": rule.get("note")}
    message = str(body.get("message") or "").strip()
    if not message or len(message) > 20000:
        return 400, {"ok": False, "error": "message must be 1..20000 characters"}
    capability = rule.get("capability", "chat")
    # the caller's model, else the rule's (owner 2026-11-29: ChatGPT always on « GPT-6.2 high »), else None = keep
    # the service's own selection
    model = str(body.get("model") or rule.get("model") or "").strip()[:100] or None
    import base64
    import re
    import tempfile
    files_in = body.get("files") or []
    if not isinstance(files_in, list) or len(files_in) > 10:
        return 400, {"ok": False, "error": "files must be a list of at most 10 {name, data(base64)}"}
    with tempfile.TemporaryDirectory(prefix="walter-web-") as tmp:      # 0700, removed after the exchange
        paths = []
        for n, f in enumerate(files_in):
            try:
                data = base64.b64decode(f["data"], validate=True)
            except (KeyError, TypeError, ValueError):
                return 400, {"ok": False, "error": f"files[{n}]: name and base64 data required"}
            if len(data) > 50 * 1024 * 1024:
                return 413, {"ok": False, "error": f"files[{n}] larger than 50 MB"}
            name = re.sub(r"[^\w.\- ]+", "_", Path(str(f.get("name") or f"file-{n + 1}")).name).strip() or f"file-{n + 1}"
            path = Path(tmp) / f"{n}" / name
            path.parent.mkdir()
            path.write_bytes(data)
            paths.append(str(path))
        out = _browse_converse()(
            rule["host"], capability, message,
            conversation=str(body.get("conversation") or "default")[:200],
            request_id=(str(body["request_id"])[:200] if body.get("request_id") else None),
            session=rule.get("session"), start_url=rule.get("start_url"), site=rule.get("site"),
            timeout_s=min(float(body.get("timeout_s") or rule.get("timeout_s") or 180), 600),
            model=model, files=paths or None, on_progress=on_progress)
    # produced files travel back in the response (the caller never reads Browse's state directory)
    budget = 100 * 1024 * 1024
    for f in out.get("files") or []:
        path = f.pop("path", None)
        if path and f.get("bytes", 0) <= budget:
            try:
                raw = Path(path).read_bytes()
                f["data"] = base64.b64encode(raw).decode()
                budget -= len(raw)
            except OSError:
                f["error"] = "unreadable"
    seconds = round(time.perf_counter() - t0, 3)
    timings = dict(out.get("timings") or {})
    timings["router_ms"] = round(seconds * 1000 - (timings.get("total_ms") or 0), 1)
    out.update(service=service, timings=timings, route={"rule": f"web_services.{service}", "transport": "browser",
                                                        "recipe": f"{rule['host']}/{capability}"})
    log({"agent": agent, "task": f"web:{service}", "provider": f"web:{service}", "model": capability, "kind": "web",
         "ok": bool(out.get("ok")), "seconds": seconds, "status": out.get("status"), "mode": out.get("mode"),
         "recipe_version": out.get("recipe_version"), "request_id": out.get("request_id"),
         "conversation": out.get("conversation"), "duplicate": out.get("duplicate"), "error": out.get("error"),
         "model_choice": out.get("model"), "files_in": len(files_in), "files_out": len(out.get("files") or []),
         "timings": timings})                                  # metadata only, never the message or the reply
    return 200, out


def served_headers(task: str, route: dict) -> dict:
    """Which Router task, reasoning effort, and account served the call (2026-12-10: the Portal shows them per turn)."""
    out = {"X-Walter-Task": str(task)} if task else {}
    if route.get("reasoning"):
        out["X-Walter-Effort"] = str(route["reasoning"])
    if route.get("account"):
        out["X-Walter-Account"] = str(route["account"])
    return out


def cost_headers(telemetry: dict) -> dict:
    """The call's cost for the caller's own ledger (Walter Memory's system.model_calls): reported by the provider, or
    the router's price estimate for providers that report none (Venice, Kie), labelled. 2026-11-07: a bench's 142
    Venice calls were booked at zero."""
    if telemetry.get("cost_usd") is None:
        return {}
    return {"X-Walter-Cost-USD": repr(float(telemetry["cost_usd"])), "X-Walter-Cost-Status": str(telemetry.get("cost_status") or "unknown")}


# ───────────────────────── selection telemetry (2026-11-07) ─────────────────────────
# One line per request (event "selection") in walter-llm.jsonl: the router's whole plan in order, why each route sits
# where it does (subscription with quota / spent / paid, probe, reliability), the route that answered and every route
# passed over before it with its reason. Attempt lines keep their own shape (models.exec_log).
QUOTA_SWITCH = 100.0  # same threshold as the Router's execution.routes (the provider's real limit), for the trace only


def route_state(route: dict) -> str:
    if route.get("access") == "subscription":
        sub = route.get("subscription") or {}
        q, session = sub.get("quota_used_percent"), sub.get("session_used_percent")
        if (q is not None and q >= QUOTA_SWITCH) or (session is not None and session >= 100):
            return "subscription_spent"
        return "subscription_available"
    if route.get("probe_ok") is False:
        return "paid_probe_failed"
    if route.get("unreliable"):
        return "paid_unreliable"
    return "paid" if route.get("provider") in PAID else route.get("access") or "other"


def selection_plan(d: dict) -> list[dict]:
    out = []
    for i, r in enumerate(d.get("execution") or []):
        sub = r.get("subscription") or {}
        row = {"position": i, "provider": r["provider"], "model": r["model"], "state": route_state(r)}
        if r.get("account"):
            row["account"] = r["account"]
        if r.get("substitute_for"):   # another model standing in on its subscription (Router, 06/12/2026)
            row.update(model_id=r.get("model_id"), substitute_for=r["substitute_for"])
        if r.get("access") == "subscription":
            row.update(quota=sub.get("quota_used_percent"), session=sub.get("session_used_percent"))
        out.append(row)
    return out


def selection_check(plan: list[dict]) -> bool:
    """True when every subscription route with quota left comes before every paid route (the owner's rule)."""
    subs = [r["position"] for r in plan if r["state"] == "subscription_available"]
    paid = [r["position"] for r in plan if r["provider"] in PAID]
    return not (subs and paid and max(subs) > min(paid))


def log_selection(agent: str, task: str, d: dict, chosen: int | None, passed: list[dict], correlation: dict) -> None:
    plan = selection_plan(d)
    entry = {"event": "selection", "agent": agent, "task": task, "model_id": d.get("model_id"),
             "source": d.get("source"), "role": d.get("role"), "level": d.get("level"), "plan": plan,
             "subscription_first": selection_check(plan), "chosen": chosen,
             "chosen_route": plan[chosen] if chosen is not None and chosen < len(plan) else None,
             "passed": passed, **{k: correlation[k] for k in ("run_id", "session", "channel", "budget")
                                  if correlation.get(k)}}
    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}
    try:
        with LOG.open("a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def web_dictation_rule() -> tuple[str, dict] | None:
    """The owner's rule `web_services.<service>.dictation = true` (2026-12-14, ChatGPT): live dictation (`stt_live`)
    goes through that service's own transcription in his logged-in session, and nowhere else (« ça passerait pas par
    Gemini »): no Router route behind it. The Portal keeps its own safety net (whole recording, POST /stt)."""
    for name, rule in web_services().items():
        if rule.get("enabled") and rule.get("dictation"):
            return name, rule
    return None


def web_transcribe(audio: bytes | None, mime: str = "audio/webm;codecs=opus", duration_ms: float = 0) -> dict:
    """One recording transcribed by the dictation service of the rule (Browse, owner's session); None warms it."""
    hit = web_dictation_rule()
    if hit is None:
        return {"ok": False, "error": "no_dictation_rule"}
    _, rule = hit
    root = _walter("path", "browse")
    if root not in sys.path:
        sys.path.append(root)
    from walter_browse.converse import transcribe
    return transcribe(rule["host"], rule.get("capability") or "chat", audio, mime=mime, duration_ms=duration_ms,
                      session=rule.get("session"))


def realtime_pick(task: str) -> dict:
    """The Router's choice for a live speech poste, with the routes of the fallback models the Router itself declares
    (never a model chosen here). Served from the same cache as every poste (`decision`). Live dictation follows the
    owner's web dictation rule first when one is set (web_dictation_rule)."""
    if task == "stt_live":
        hit = web_dictation_rule()
        if hit is not None:
            import realtime as rt
            rt.WEB_TRANSCRIBE = web_transcribe
            return {"task": task, "model_id": f"{hit[0]}-web/transcribe", "provider": rt.WEB_PROVIDER,
                    "route": {"paid": {"provider": rt.WEB_PROVIDER, "offer_key": f"{rt.WEB_PROVIDER}/transcribe"}},
                    "rule": f"web_services.{hit[0]}.dictation", "fallback_routes": []}
    d = dict(decision(task))
    routes = []
    for m in d.get("fallback_models") or []:
        mid = m.get("model_id") if isinstance(m, dict) else m
        if not isinstance(mid, str) or not _MODEL_ID.match(mid):
            continue
        try:
            ex = decision(f"{EXACT}{mid}")
        except Exception:  # noqa: BLE001 — a fallback the Router cannot route is skipped, never replaced
            continue
        for r in ex.get("execution") or []:
            if r.get("provider"):
                routes.append({"model_id": mid, "provider": r["provider"],
                               "offer_key": r.get("offer_key") or f"{r['provider']}/{r.get('model') or ''}"})
    d["fallback_routes"] = routes
    return d


# ───────────────────────── HTTP ─────────────────────────
def build_app():
    import asyncio
    threading.Thread(target=warm, daemon=True).start()   # first: the decision path must not wait for imports
    import litellm
    from fastapi import FastAPI, Header, HTTPException
    from fastapi.responses import JSONResponse, StreamingResponse

    _install_codex_auth()
    litellm.drop_params = True
    litellm.suppress_debug_info = True
    app = FastAPI(title="walter-llm")

    _agents_cache: dict = {"key": None, "data": {}}

    def agent_of(authorization: str) -> str:
        tok = authorization.removeprefix("Bearer ").strip()
        if AGENTS.exists():
            st = AGENTS.stat()
            ckey = (str(AGENTS), st.st_mtime_ns, st.st_size)
            if _agents_cache["key"] != ckey:
                _agents_cache["data"] = json.loads(AGENTS.read_text())
                _agents_cache["key"] = ckey
            agents = _agents_cache["data"]
        else:
            agents = {}
        a = agents.get(hashlib.sha256(tok.encode()).hexdigest()) if tok else None
        if not a:
            raise HTTPException(401, "unknown agent token")
        return a["agent"]

    @app.get("/v1/models")
    def models(authorization: str = Header(default="")):
        agent_of(authorization)
        return {"object": "list", "data": [{"id": t, "object": "model", "owned_by": "walter-router"}
                                           for t in ["auto", *chat_tasks()]]}

    async def realtime_endpoint(ws):
        """Walter Realtime v1 (realtime.py, 2026-11-29): a live speech session on the Router's speech_to_speech
        poste. The agent token comes in the Authorization header of the handshake, never in the URL."""
        import realtime as rt
        try:
            agent = agent_of(ws.headers.get("authorization") or "")
        except HTTPException:
            await ws.close(code=4401)
            return
        task = ws.query_params.get("task") or rt.TASK
        if task not in rt.TASKS:
            await ws.close(code=4400)
            return
        await ws.accept()
        await rt.Session(rt.StarletteClient(ws), agent=agent, pick=lambda: realtime_pick(task), key=provider_key,
                         log=log, task=task).run()
        try:
            await ws.close()
        except Exception:  # noqa: BLE001 — already closed by the client
            pass

    from fastapi import WebSocket
    realtime_endpoint.__annotations__["ws"] = WebSocket      # resolved here, not from module globals
    app.websocket("/v1/realtime")(realtime_endpoint)

    @app.get("/health")
    def health():
        """Up from the first second (calls are served while the caches warm); `warm` says how far start-up is."""
        return {"ok": True, "warm": {"decisions_ready": WARMED["decisions_ms"] is not None,
                                     "decisions_ms": WARMED["decisions_ms"], "done_ms": WARMED["done_ms"],
                                     "keys_ms": WARMED["keys"]}}

    @app.post("/v1/web/entity")
    async def web_entity_endpoint(request: Request, authorization: str = Header(default="")):
        agent = agent_of(authorization)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "request must be a JSON object")
        code, out = await asyncio.to_thread(web_entity, agent, body)
        return JSONResponse(out, status_code=code)

    @app.post("/v1/web/dot")
    async def web_dot_endpoint(request: Request, authorization: str = Header(default="")):
        agent = agent_of(authorization)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "request must be a JSON object")
        code, out = await asyncio.to_thread(web_dot, agent, body)
        return JSONResponse(out, status_code=code)

    @app.post("/v1/web/converse")
    async def web_converse_endpoint(request: Request, authorization: str = Header(default="")):
        agent = agent_of(authorization)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "request must be a JSON object")
        if not body.get("stream"):
            code, out = await asyncio.to_thread(web_converse, agent, body)
            return JSONResponse(out, status_code=code)
        # stream (owner 2026-11-29, « l'expérience de réponse continue »): NDJSON lines {"live": {md|progress}} while
        # the service writes, then {"done": <http code>, "result": <the same object as without stream>}
        loop, q = asyncio.get_running_loop(), asyncio.Queue()

        def progress(d: dict) -> None:
            item = {"md": str(d.get("md") or "")[:200_000], "progress": str(d.get("progress") or "")[:200] or None}
            # the turn as the service draws it (2026-11-30): inert HTML, its images once, the page's CSS once
            if isinstance(d.get("html"), str) and len(d["html"]) <= 1_000_000:
                item.update(html=d["html"], status=str(d.get("status") or "")[:200],
                            html_attrs=d.get("html_attrs") if isinstance(d.get("html_attrs"), dict) else {},
                            body_attrs=d.get("body_attrs") if isinstance(d.get("body_attrs"), dict) else {})
                if isinstance(d.get("css"), str) and len(d["css"]) <= 12_000_000:
                    item["css"] = d["css"]
            budget, assets = 8 * 1024 * 1024, []
            for a in d.get("assets") or []:
                if isinstance(a, dict) and isinstance(a.get("data"), str) and len(a["data"]) <= budget:
                    budget -= len(a["data"])
                    assets.append({"k": a.get("k"), "mime": str(a.get("mime") or "")[:60], "data": a["data"]})
            if assets:
                item["assets"] = assets
            loop.call_soon_threadsafe(q.put_nowait, {"live": item})

        task = asyncio.ensure_future(asyncio.to_thread(web_converse, agent, body, progress))

        async def lines():
            while True:
                getter = asyncio.ensure_future(q.get())
                done, _ = await asyncio.wait({getter, task}, return_when=asyncio.FIRST_COMPLETED)
                if getter in done:
                    yield json.dumps(getter.result(), ensure_ascii=False) + "\n"
                    continue
                getter.cancel()
                try:
                    code, out = task.result()
                except Exception as e:  # noqa: BLE001
                    code, out = 500, {"ok": False, "error": type(e).__name__}
                yield json.dumps({"done": code, "result": out}, ensure_ascii=False) + "\n"
                return

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    _http: dict = {}

    def http():
        """One pooled client for the structured calls (keep-alive: the preflight's 3 parallel samples per message)."""
        if "client" not in _http:
            import httpx
            import structured
            _http["client"] = httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=32,
                                                                                 max_keepalive_connections=16))
            _http["balance"] = structured.Balance(_http["client"], structured_key)
        return _http["client"]

    def balance():
        http()
        return _http["balance"]()

    async def structured_call(request: Request, authorization: str, task: str, run) -> JSONResponse:
        agent = agent_of(authorization)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "request must be a JSON object")
        correlation = await _correlation(request, body, agent)
        correlation.pop("requested", None)
        needs = decision_needs(body)
        trace = None if correlation.get("run_id") else _uuid(request.headers.get("X-Walter-Trace-Run"))
        base = {"agent": agent, "task": task, "kind": task, **({"needs": needs} if needs else {}), **correlation,
                **({"trace_run": trace} if trace else {})}   # payload plan lot 0 (2026-11-23): a label, no lookup

        test = correlation.get("channel") == "test"
        if test:     # the production reserve (TEST_BUDGET): the OpenRouter credit floor, the paid budget, its stop
            refused = test_gate({}, {})
            if refused:
                log({**base, "ok": False, "seconds": 0, "skipped": "test_budget"})
                return JSONResponse({"error": {"message": refused, "task": task}}, status_code=429)
            try:
                floor = float(body.get("paid_floor_usd") or 0)
            except (TypeError, ValueError):
                floor = 0.0
            body["paid_floor_usd"] = max(floor, float(TEST_BUDGET["openrouter_reserve_usd"]))

        def attempt(entry: dict) -> None:
            log({**base, "model_id": entry.get("model"), **entry})
            if test and entry.get("ok") and entry.get("cost_usd") and entry.get("provider") in STRUCTURED_PAID:
                try:
                    _ledger_add({"kind": "spend", "usd": round(float(entry["cost_usd"]), 6),
                                 "estimated": entry.get("cost_status") != "reported", "provider": entry["provider"],
                                 "model": entry.get("model"), "agent": agent, "task": task})
                except (OSError, TypeError, ValueError):
                    pass
        t0 = time.perf_counter()
        code, out = await run(body, attempt)
        out["gateway_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        if code != 200:
            log({**base, "ok": False, "error": out.get("error"), "attempts": len(out.get("attempts") or [])})
            out = {"error": {"message": out.get("error"), "task": task, **{k: v for k, v in out.items() if k != "error"}}}
        headers = {"X-Walter-Route": out["route"]} if code == 200 and out.get("route") else {}
        return JSONResponse(out, status_code=code, headers=headers)

    @app.post("/v1/decisions")
    async def decisions_endpoint(request: Request, authorization: str = Header(default="")):
        """Typed decisions on the Router's decision chain (SOCLE A6): samples > 1 = that many parallel calls of the
        model that answers, averaged (structured.merge_answers)."""
        import structured

        async def run(body, attempt):
            try:
                chain = await asyncio.to_thread(decision_chain)
            except Exception as exc:  # noqa: BLE001 — the Router could not say: explicit, no built-in chain
                return 503, {"error": "decision chain unavailable", "attempts": [{"reason": type(exc).__name__}]}
            signals = await asyncio.to_thread(decision_signals) if body.get("occasion") is not None else None
            return await structured.decisions(body, chain=chain, key=structured_key, client=http(), log=attempt,
                                              balance=balance, signals=signals)
        return await structured_call(request, authorization, "decision", run)

    @app.post("/v1/rerank")
    async def rerank_endpoint(request: Request, authorization: str = Header(default="")):
        """Rerank on the Router's `rerank` poste (its routes in order)."""
        import structured

        async def run(body, attempt):
            try:
                d = await asyncio.to_thread(decision, "rerank")
            except Exception as exc:  # noqa: BLE001
                return 503, {"error": "rerank poste unavailable", "attempts": [{"reason": type(exc).__name__}]}
            return await structured.rerank(body, routes=list(d.get("execution") or []), key=structured_key,
                                           client=http(), log=attempt, balance=balance)
        return await structured_call(request, authorization, "rerank", run)

    @app.get("/v1/balance")
    async def balance_endpoint(authorization: str = Header(default="")):
        """Remaining OpenRouter credit (cached 5 min), for the callers' health checks; null when unknown."""
        agent_of(authorization)
        return {"openrouter": {"remaining_usd": await balance()}}

    _alloc_cache: list = []

    def _allocator():
        if _alloc_cache:
            return _alloc_cache[0]
        mod = None
        try:
            from walter_router.serve import allocation as mod
        except Exception:  # noqa: BLE001
            here = globals().get("HERE")
            if here is not None:
                import importlib.util
                p = Path(here).resolve().parent / "serve" / "allocation.py"
                if p.exists():
                    spec = importlib.util.spec_from_file_location("_walter_router_allocation", p)
                    if spec and spec.loader:
                        mod = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(mod)
                        sys.modules.setdefault("walter_router.serve.allocation", mod)
        st = mod.RuntimeState() if mod is not None else None
        _alloc_cache.append((mod, st))
        return mod, st

    @app.get("/v1/allocation")
    async def allocation_endpoint(
        request: Request,
        task: str = "memory_extraction",
        priority: str = "background",
        access_policy: str = "subscription_only",
        session_id: str = "",
        est_input_tokens: int = 0,
        authorization: str = Header(default=""),
    ):
        """Live multi-subscription / multi-account allocation plan from Router (no hardcoded models in callers)."""
        agent = agent_of(authorization)
        prio = priority if priority in ("interactive", "background") else "background"
        pol = access_policy if access_policy in ("any", "subscription_only") else "subscription_only"
        try:
            d = await asyncio.to_thread(decision, task)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, f"no route for task {task}: {str(exc)[:160]}") from None
        alloc, alloc_state = _allocator()
        raw_plan = list(d.get("execution") or [])
        if alloc is None:
            return {"task": task, "model_id": d.get("model_id"), "selected": raw_plan[0] if raw_plan else None,
                    "pool": [], "cadence_factor": 1.0, "retry_until": None}
        ordered, pool_diag, meta = alloc.order_routes(
            raw_plan,
            priority=prio,
            access_policy=pol,
            agent=agent,
            correlation={"priority": prio, "access_policy": pol},
            reserved_rules=reserved_accounts(),
            session_key=session_id or None,
            est_input_tokens=est_input_tokens if est_input_tokens > 0 else None,
            paid_providers=PAID,
            state=alloc_state,
        )
        top = ordered[0] if ordered else None
        selected = ({
            "provider": top.get("provider"),
            "account": top.get("account"),
            "model": top.get("model"),
            "model_id": top.get("model_id") or d.get("model_id"),
            "reasoning": top.get("reasoning"),
            "access": top.get("access"),
            "substitute_for": top.get("substitute_for"),
        } if top else None)
        return {"task": task, "model_id": d.get("model_id"), "selected": selected, "pool": pool_diag, **meta}

    @app.post("/v1/chat/completions")
    async def completions(request: Request, authorization: str = Header(default="")):
        agent = agent_of(authorization)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "request must be a JSON object")
        correlation = await _correlation(request, body, agent)
        requested = correlation.pop("requested", None)
        asked = (body.pop("model", None) or DEFAULT_TASK).removeprefix("walter/")
        task, plan = planned_task(asked, requested if isinstance(requested, dict) else None)
        if plan:
            correlation["plan"] = plan
        stream = bool(body.pop("stream", False))
        # a model the owner named answers itself (Portal « Opus », 2026-12-16): never the preflight's rule answer
        ruled = None if plan == "model" or "?require=" in task else rule_answer(requested if isinstance(requested, dict) else None, body)
        if ruled is not None:   # the preflight settled this message by a rule: no model call (lot 2)
            log({"agent": agent, "task": task, "ok": True, "seconds": 0, "rule": requested.get("fast_path"), **correlation})
            if agent == "dsh" and correlation.get("run_id"):
                threading.Thread(target=_rule_routing, args=(correlation["run_id"],), daemon=True).start()
            if stream:
                return StreamingResponse(_rule_stream(ruled), media_type="text/event-stream",
                                         headers={"X-Walter-Route": "walter-context/rule"})
            return JSONResponse(_rule_completion(ruled), headers={"X-Walter-Route": "walter-context/rule"})
        try:
            d = await asyncio.to_thread(decision, task)
        except Exception as exc:
            if task.startswith(EXACT):   # said, never replaced by another model
                raise HTTPException(400, f"named model unavailable: {str(exc)[:200]}") from None
            raise HTTPException(400, "no route for requested task") from None
        errors, passed = [], []
        plan = list(d.get("execution") or [])
        priority = correlation.get("priority") or "interactive"
        access_policy = correlation.get("access_policy") or "any"
        session_key = correlation.get("session_id") or correlation.get("cache_session")
        est_in_tok = _est_input_tokens(body)
        alloc, alloc_state = _allocator()
        alloc_meta: dict = {}
        if alloc is not None and plan:
            plan, _pool_diag, alloc_meta = alloc.order_routes(
                plan,
                priority=priority,
                access_policy=access_policy,
                agent=agent,
                correlation=correlation,
                reserved_rules=reserved_accounts(),
                session_key=session_key,
                est_input_tokens=est_in_tok if est_in_tok > 0 else None,
                paid_providers=PAID,
                state=alloc_state,
            )
            if not plan and access_policy == "subscription_only":
                retry_until = alloc_meta.get("retry_until")
                log({"agent": agent, "task": task, "ok": False, "seconds": 0, "skipped": "subscriptions_busy",
                     "priority": priority, "access_policy": access_policy, **correlation})
                log_selection(agent, task, d, None, [{"position": 0, "reason": "subscriptions_busy"}], correlation)
                return JSONResponse(
                    {"error": {"message": "subscriptions_busy", "task": task, "until": retry_until,
                               "pool": _pool_diag}},
                    status_code=429,
                    headers={"Retry-After": "300"},
                )
        # The caller's paid-balance floor (Walter Memory's budgets): a paid OpenRouter route is skipped when the account
        # is below it (2026-10-02: a backfill drained the account). Header only, never forwarded to a provider.
        try:
            floor = float(request.headers["X-Walter-Paid-Floor-USD"]) if request.headers.get("X-Walter-Paid-Floor-USD") else None
        except ValueError:
            raise HTTPException(400, "invalid X-Walter-Paid-Floor-USD") from None
        if correlation.get("channel") == "test":     # tests leave production its OpenRouter reserve (TEST_BUDGET)
            floor = max(floor or 0.0, float(TEST_BUDGET["openrouter_reserve_usd"]))
        needs = request_needs(body)
        for index, route in enumerate(plan):
            t0 = time.perf_counter()
            following = plan[index + 1] if index + 1 < len(plan) else {}
            other_account = bool(route.get("account") and following.get("provider") == route["provider"]
                                 and following.get("account") not in (None, route["account"]))
            base = {"agent": agent, "task": task, "model_id": route.get("model_id") or d.get("model_id"),
                    "provider": route["provider"], "model": route["model"],
                    **({"substitute_for": route["substitute_for"]} if route.get("substitute_for") else {}),
                    **({"account": route["account"]} if route.get("account") else {}),
                    **({"needs": needs} if needs else {}), **correlation}
            if access_policy == "subscription_only" and route["provider"] in PAID:
                errors.append(f"{route['provider']}/{route['model']}: policy:subscription_only")
                log({**base, "ok": False, "seconds": 0, "skipped": "policy:subscription_only"})
                passed.append({"position": index, "reason": "policy:subscription_only"})
                continue
            if (floor is not None and route["provider"] == "openrouter" and not str(route["model"]).endswith(":free")):
                remaining = await balance()
                if remaining is not None and remaining < floor:
                    errors.append(f"{route['provider']}/{route['model']}: balance_below_floor")
                    log({**base, "ok": False, "seconds": 0, "skipped": "balance_below_floor"})
                    passed.append({"position": index, "reason": "balance_below_floor"})
                    continue
            reserved = test_reserve(route) if correlation.get("channel") == "test" else None
            kept = account_reserved(route, agent, correlation)
            if kept:   # 06/12/2026, Monsieur: « Ne bloque pas les routes payantes de secours » — the next routes run
                errors.append(f"{route['provider']}/{route['model']}: {kept}")
                log({**base, "ok": False, "seconds": 0, "skipped": kept})
                passed.append({"position": index, "reason": kept})
                continue
            if reserved:
                errors.append(f"{route['provider']}/{route['model']}: {reserved}")
                log({**base, "ok": False, "seconds": 0, "skipped": reserved})
                passed.append({"position": index, "reason": reserved})
                continue
            if correlation.get("channel") == "test" and route["provider"] in PAID:
                refused = await asyncio.to_thread(test_gate, route, body)
                if refused:
                    errors.append(f"{route['provider']}/{route['model']}: {refused}")
                    log({**base, "ok": False, "seconds": 0, "skipped": "test_budget"})
                    passed.append({"position": index, "reason": "test_budget"})
                    continue
            try:
                target = await asyncio.to_thread(litellm_target, route)
            except Exception as e:                            # key missing in Bitwarden, vault locked…
                errors.append(f"{route['provider']}/{route['model']}: {type(e).__name__}")
                passed.append({"position": index, "reason": f"no_target:{type(e).__name__}"})
                continue
            if target is None:
                passed.append({"position": index, "reason": "no_target"})
                continue
            # Kie's endpoints answer a quick Cloudflare 502 on about half the calls (2026-10-16): one retry there
            # costs ~3 s and spares an OpenRouter fallback (paid, low credit)
            kwargs = {**body, **target, "stream": stream, "num_retries": 2 if route["provider"] == "kie" else 0}
            if route["provider"] == "codex":
                codex_corr = {**correlation, **({"session_id": correlation["cache_session"]} if not correlation.get("session_id") and correlation.get("cache_session") else {})}
                kwargs.setdefault("litellm_session_id", codex_cache_session(agent, task, body, codex_corr))
            if route.get("reasoning") and route["reasoning"] not in ("none", "non-reasoning"):
                kwargs.setdefault("reasoning_effort", route["reasoning"])
            if isinstance(kwargs.get("reasoning_effort"), str):   # what is really sent (22/12): the caller's, else the route's
                base["reasoning"] = kwargs["reasoning_effort"]
            if route["provider"] == "codex" and kwargs.get("reasoning_effort"):     # see the same rule above
                kwargs["allowed_openai_params"] = ["reasoning_effort"]
                # The backend streams a summary of its reasoning only when asked (Responses `reasoning.summary`):
                # LiteLLM's bridge turns it into `reasoning_content` deltas, which the engine shows live (Monsieur
                # 28/11/2026). The raw reasoning itself is never exposed.
                if isinstance(kwargs["reasoning_effort"], str) and kwargs["reasoning_effort"] != "none":
                    kwargs["reasoning_effort"] = {"effort": kwargs["reasoning_effort"], "summary": "detailed"}
            want_json = route["provider"] in ("codex", "claude-pro") and (body.get("response_format") or {}).get("type") in (
                "json_object", "json_schema")
            if want_json:   # Codex & Anthropic Messages ignore OpenAI response_format: ask in words, extract JSON below
                kwargs.pop("response_format", None)
                kwargs["messages"] = _with_json_instruction(body.get("messages", []), body["response_format"])
                # Adaptive thinking on Claude high/xhigh shares max_tokens with the JSON answer: enforce floor so JSON never truncates mid-object
                if route["provider"] == "claude-pro" and kwargs.get("max_tokens"):
                    r_eff = str(route.get("reasoning") or "").lower()
                    floor_tok = {"medium": 8192, "high": 12000, "xhigh": 16000}.get(r_eff, 0)
                    if floor_tok and int(kwargs["max_tokens"]) < floor_tok:
                        kwargs["max_tokens"] = floor_tok
            try:
                resp, it, first = await start_completion(route, kwargs, stream,   # fail over until the first token
                                                         () if other_account else None)
                if want_json and not stream:
                    resp.choices[0].message.content = as_json(resp.choices[0].message.content)
                if not stream:
                    telemetry = _priced(route, _telemetry(resp), body)
                    if alloc is not None:
                        alloc.record_success(session_key, route, prefix_tokens=_prefix_tokens_of(telemetry), state=alloc_state)
                    log({**base, "ok": True, "seconds": round(time.perf_counter() - t0, 2),
                         "observed_model": getattr(resp, "model", None),
                         **telemetry, **({"host": getattr(resp, "provider", None) or
                                            (resp.model_dump().get("provider"))} if route["provider"] == "openrouter" else {})})
                    _charge(route, base, telemetry, body)
                    log_selection(agent, task, d, index, passed, correlation)
                    return JSONResponse(resp.model_dump(), headers={"X-Walter-Route": f"{route['provider']}/{route['model']}",
                                                                    **served_headers(task, route), **cost_headers(telemetry)})
            except asyncio.CancelledError:
                log({**base, "ok": False, "seconds": round(time.perf_counter() - t0, 2),
                     "stream": stream, "error": "CancelledError"})
                raise
            except Exception as e:
                if (alloc is not None and correlation.get("channel") != "test"
                        and route.get("access") == "subscription" and (
                            _rate_limited(e) or "QUOTA_EXHAUSTED" in str(e) or getattr(e, "status_code", None) == 503
                        )):
                    alloc.record_rate_limit(route, exhausted=("QUOTA_EXHAUSTED" in str(e) or getattr(e, "status_code", None) == 503), state=alloc_state)
                if correlation.get("channel") == "test" and route.get("access") == "subscription" and _rate_limited(e):
                    test_hold(route)                 # a real limit met by a test: tests leave this subscription
                errors.append(f"{route['provider']}/{route['model']}: {type(e).__name__}")
                log({**base, "ok": False, "seconds": round(time.perf_counter() - t0, 2), "error": type(e).__name__,
                     "params": sorted(k for k in body if k != "messages"),
                     **({"skipped": "rate_limit"} if route.get("access") == "subscription" and _rate_limited(e) else {})})
                passed.append({"position": index, "reason": ("rate_limit" if route.get("access") == "subscription"
                                                              and _rate_limited(e) else "error:" + type(e).__name__)})
                continue

            async def sse(first=first, it=it, base=base, t0=t0, route=route):
                ok, failure = False, None
                telemetry = _telemetry(first)
                observed_model = getattr(first, "model", None)
                try:
                    yield f"data: {first.model_dump_json()}\n\n"
                    async for chunk in it:
                        update = _telemetry(chunk)
                        observed_model = getattr(chunk, "model", None) or observed_model
                        if update["usage"] is not None:
                            telemetry["usage"] = update["usage"]
                        if update["cost_usd"] is not None:
                            telemetry.update(cost_usd=update["cost_usd"], cost_status=update["cost_status"])
                        yield f"data: {chunk.model_dump_json()}\n\n"
                    ok = True  # Only the provider iterator's normal exhaustion establishes success.
                    yield "data: [DONE]\n\n"
                except (asyncio.CancelledError, GeneratorExit) as exc:
                    failure = type(exc).__name__
                    raise
                except Exception as exc:                      # no fallback after a chunk was delivered
                    failure = type(exc).__name__
                    yield f"data: {json.dumps({'error': {'message': failure}})}\n\n"
                finally:
                    try:
                        close = getattr(it, "aclose", None)
                        if close:
                            await asyncio.wait_for(close(), timeout=5)
                    except BaseException as exc:               # cleanup must never suppress the attempt trace
                        ok, failure = False, type(exc).__name__
                        raise
                    finally:
                        _priced(route, telemetry, body)
                        if alloc is not None and ok:
                            alloc.record_success(session_key, route, prefix_tokens=_prefix_tokens_of(telemetry), state=alloc_state)
                        log({**base, "ok": ok, "seconds": round(time.perf_counter() - t0, 2), "stream": True,
                             "observed_model": observed_model, **telemetry, **({"error": failure} if failure else {})})
                        _charge(route, base, telemetry, body)

            if alloc is not None:
                alloc.record_success(session_key, route, state=alloc_state)
            log_selection(agent, task, d, index, passed, correlation)   # first token received: this route answers
            return StreamingResponse(sse(), media_type="text/event-stream",
                                     headers={"X-Walter-Route": f"{route['provider']}/{route['model']}",
                                              **served_headers(task, route)})
        log({"agent": agent, "task": task, "ok": False, "error": "all routes failed", **correlation})
        log_selection(agent, task, d, None, passed, correlation)
        if access_policy == "subscription_only":
            return JSONResponse(
                {"error": {"message": "subscriptions_busy", "task": task,
                           "until": alloc_meta.get("retry_until"), "attempts": errors}},
                status_code=429,
                headers={"Retry-After": "300"},
            )
        raise HTTPException(502, {"message": "every route failed", "attempts": errors})

    return app


def add_agent(name: str, cred_file: str, ref: str = "WALTER_LLM_TOKEN") -> None:
    """New token for NAME (one per agent: rotates). cred_file = a DSH credentials YAML, or `env:FILE[:VAR]` = a
    0600 KEY=VALUE file (systemd EnvironmentFile / .env) where only VAR's line is (re)written."""
    token = "wllm_" + secrets.token_urlsafe(32)
    agents = json.loads(AGENTS.read_text()) if AGENTS.exists() else {}
    agents = {h: a for h, a in agents.items() if a["agent"] != name}          # rotate: one token per agent
    agents[hashlib.sha256(token.encode()).hexdigest()] = {"agent": name, "created": datetime.now(timezone.utc).isoformat()}
    AGENTS.write_text(json.dumps(agents, indent=1))
    os.chmod(AGENTS, 0o600)
    if cred_file.startswith("env:"):
        path, _, var = cred_file[4:].partition(":")
        var = var or ref
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [ln for ln in (p.read_text().splitlines() if p.exists() else []) if not ln.startswith(f"{var}=")]
        p.touch(mode=0o600)
        os.chmod(p, 0o600)
        p.write_text("\n".join([*lines, f"{var}={token}"]) + "\n")
        print(f"agent {name}: token written to {p} ({var})")
        return
    p = Path(cred_file)
    p.parent.mkdir(parents=True, exist_ok=True)
    # Rewrite only refs.<ref>: the same file holds DSH's own records (e.g. the web UI's browser-session secret,
    # whose loss would sign every browser out).
    lines = p.read_text().splitlines() if p.exists() else []
    if "refs:" in lines:
        lines = [ln for ln in lines if not ln.startswith(f"  {ref}:")]
        lines.insert(lines.index("refs:") + 1, f"  {ref}: {token}")
    else:
        lines = ["version: 1", "", "refs:", f"  {ref}: {token}", *[ln for ln in lines if not ln.startswith("version:")]]
    p.touch(mode=0o600)
    os.chmod(p, 0o600)
    p.write_text("\n".join(lines) + "\n")
    print(f"agent {name}: token written to {p} (ref {ref})")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if cmd == "call":
        import asyncio
        from contextlib import redirect_stdout
        with redirect_stdout(sys.stderr):
            try:
                answer = asyncio.run(exact_call(json.load(sys.stdin)))
            except Exception as exc:
                answer = {"ok": False, "error": type(exc).__name__}
        print(json.dumps(answer))
        sys.exit(0 if answer.get("ok") else 1)
    elif cmd == "web":   # the same exchange as POST /v1/web/converse, for local callers (walter-router web)
        from contextlib import redirect_stdout
        spec = json.load(sys.stdin)
        with redirect_stdout(sys.stderr):
            try:
                code, answer = web_converse(str(spec.pop("agent", None) or "router"), spec)
            except Exception as exc:
                code, answer = 500, {"ok": False, "error": type(exc).__name__}
        answer.setdefault("http_status", code)
        print(json.dumps(answer))
        sys.exit(0 if answer.get("ok") else 1)
    elif cmd == "add-agent":
        add_agent(sys.argv[2], sys.argv[3])
    elif cmd == "test-budget":   # status | approve EUR [note…] (only at the owner's explicit request)
        if len(sys.argv) > 3 and sys.argv[2] == "approve":
            print(json.dumps(approve_tests(float(sys.argv[3]), " ".join(sys.argv[4:])), indent=1))
        else:
            print(json.dumps(test_budget(), indent=1))
    elif cmd == "serve":
        import uvicorn
        uvicorn.run(build_app(), host="127.0.0.1", port=int(os.environ.get("WALTER_LLM_PORT", "8894")), log_level="warning")
    else:
        print("Usage: walter-llm serve | call | web | add-agent NAME FILE | test-budget [approve EUR [note]]", file=sys.stderr)
        sys.exit(2)
