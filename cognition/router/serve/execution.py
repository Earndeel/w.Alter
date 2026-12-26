"""Ordered provider routes and execution metadata for Walter consumers.

Native Walter text execution owns its tools and uses the public walter-llm exact-call port.
Hermes direct-provider bindings remain available through the host-owned runtime adapter.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from walter_router import instance
from walter_router.analysis import select as sel

# walter-router provider -> Hermes provider (config.yaml / built-in). Kie has one Hermes provider per protocol:
# `kie` = Anthropic endpoint (/claude, Claude models), `kie-codex` = Responses endpoint (/codex/v1, GPT models),
# `kie-gemini` = OpenAI chat completions endpoint (/<model>-openai/v1, Gemini models; 2026-12-04, Monsieur: Neon).
HERMES_PROVIDERS = {"codex": "openai-codex", "openrouter": "openrouter", "kie": "kie", "arnict": "arnict"}
NATIVE_ONLY = {"nanogpt", "venice", "antigravity"}   # providers walter-llm runs itself, with no Hermes provider
# Fallback when the probe has not yet listed them (GET https://api.kie.ai/codex/v1/models, free, 2026-11-22); the live
# list is the one the kie-codex probe last saved (`kie_codex_models`).
KIE_CODEX_MODELS = {"gpt-6-2-sol", "gpt-6-2-astra", "gpt-6-1-sol", "gpt-6-1-terra", "gpt-6-astra", "gpt-6-sol",
                    "gpt-5-6-sol", "gpt-5-6-terra", "gpt-5-6-luna", "gpt-5-5", "gpt-5-4"}
KIE_CODEX_STATE = "kie-codex-models.json"
# Gemini models whose Kie chat endpoint answered a live call (2026-12-04, text, reasoning levels, json_schema, stream on
# Neon). gemini-4-argon answered {"code": 500} on every try that day: add it back once a call through it succeeds.
KIE_GEMINI_MODELS = {"gemini-4-neon", "gemini-4-hydrogen", "gemini-4-carbon"}


def kie_codex_models() -> set[str]:
    """GPT models Kie's Codex API serves, as its free model list last said (2026-11-22: the list written by hand on
    2026-10-02 still named gpt-6-luna, gone, and missed GPT-6.2 Sol and Astra)."""
    try:
        ids = set(json.loads(instance.state_file(KIE_CODEX_STATE).read_text())["models"])
        return ids or KIE_CODEX_MODELS
    except (OSError, ValueError, KeyError, TypeError):
        return KIE_CODEX_MODELS
MIN_CREDIT_USD = 0.0  # owner, 2026-11-21: OpenRouter is used to its last cent; the guardian warns at CREDIT_STEPS_USD
SLOW_MS = 30000  # a free check slower than this = degraded (Kie Claude took 64 s for 5 tokens on 2026-10-02)
REASONING = {"non-reasoning": "none", "minimal": "minimal", "low": "low", "medium": "medium", "high": "high",
             "xhigh": "xhigh", "max": "max"}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"


def _runnable(offer: dict) -> tuple[str, str, str] | None:
    """(Hermes provider, model id at that provider, status key) or None when Hermes cannot run this offer."""
    if offer["interface"] != "chat":
        return None
    if offer["provider"] == "claude-pro":
        # Native Walter transport only; never write this provider into Hermes' direct-provider config.
        return None, offer["offer_key"], "claude-pro"
    if offer["provider"] in NATIVE_ONLY:   # no Hermes provider: walter-llm runs them; Hermes consumers skip them
        return None, offer["offer_key"], offer["provider"]
    if offer["provider"] == "kie":  # Kie ids are the canonical ids (claude-opus-5-5, gpt-6-1-sol)
        if offer["model_id"].startswith("claude-"):
            return "kie", offer["model_id"], "kie"
        if offer["model_id"] in kie_codex_models():
            return "kie-codex", offer["model_id"], "kie-codex"
        if offer["model_id"] in KIE_GEMINI_MODELS:   # OpenAI-compatible /<model>-openai/v1 endpoint (2026-12-04)
            return "kie-gemini", offer["model_id"], "kie-gemini"
        return None
    hp = (offer.get("pricing") or {}).get("hermes_provider") or HERMES_PROVIDERS.get(offer["provider"])
    return (hp, offer["offer_key"], offer["provider"]) if hp else None


# the owner's fallback order (2026-10-02): subscription (Codex) first, then Kie if available and not dearer than
# OpenRouter by more than KIE_MAX_PREMIUM, then OpenRouter as the last resort. Arnict (unrestricted) ranks with Kie.
PROVIDER_RANK = {"kie": 1, "kie-codex": 1, "kie-gemini": 1, "arnict": 1, "openrouter": 3}
KIE_MAX_PREMIUM = 1.25
UNRELIABLE_MIN_RUNS, UNRELIABLE_FAIL_RATE, RELIABILITY_DAYS = 3, 0.5, 14


def reliability_batch(conn, pairs: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
    """Batched recent execution reliability across (provider, model) pairs (1 SQL query instead of N+1)."""
    if not pairs:
        return {}
    uniq = list(dict.fromkeys(pairs))
    provs = [p for p, _ in uniq]
    mods = [m for _, m in uniq]
    rows = conn.execute(
        """select req.provider, req.model, count(x.ok) as n, count(x.ok) filter (where not x.ok) as failed
           from unnest(%s::text[], %s::text[]) as req(provider, model)
           left join lateral (
               select ok from models.exec_log e
               where e.provider = req.provider and e.model = req.model and e.skipped is null
                 and e.at > now() - make_interval(days => %s)
               order by e.at desc limit 10
           ) x on true
           group by req.provider, req.model""",
        (provs, mods, RELIABILITY_DAYS),
    ).fetchall()
    out: dict[tuple[str, str], dict] = {}
    for r in rows:
        n, failed = r["n"], r["failed"]
        unreliable = n >= UNRELIABLE_MIN_RUNS and failed / n >= UNRELIABLE_FAIL_RATE
        out[(r["provider"], r["model"])] = {"runs": n, "failed": failed, "unreliable": unreliable}
    return out


def reliability(conn, provider: str, model: str) -> dict:
    """Recent real executions of this provider x model (models.exec_log, skipped attempts excluded: walter-llm logs a
    subscription's rate-limit refusal as skipped='rate_limit', a burst limit is not unreliability)."""
    r = conn.execute("""select count(*) as n, count(*) filter (where not ok) as failed from (
                          select ok from models.exec_log where provider = %s and model = %s and skipped is null
                          and at > now() - make_interval(days => %s) order by at desc limit 10) x""",
                     (provider, model, RELIABILITY_DAYS)).fetchone()
    unreliable = r["n"] >= UNRELIABLE_MIN_RUNS and r["failed"] / r["n"] >= UNRELIABLE_FAIL_RATE
    return {"runs": r["n"], "failed": r["failed"], "unreliable": unreliable}


# A subscription is used up to its provider's real limit (owner, 2026-11-20: « aucune réserve artificielle »): its
# route goes after the paid ones only once the provider's own weekly meter reads 100 % or its session window is
# full. A real refusal before that (429, usage limit) fails over to the next route in the gateway, call by call.
QUOTA_SWITCH = 100.0  # weekly meter %: a subscription route goes after the paid ones only at its provider's real limit


def quota_spent(r: dict) -> bool:
    """A subscription route whose weekly quota is spent (provider meter at 100 %), or whose session window is full."""
    q = (r.get("subscription") or {}).get("quota_used_percent")
    session = (r.get("subscription") or {}).get("session_used_percent")
    return (q is not None and q >= QUOTA_SWITCH) or (session is not None and session >= 100)


def subscription_exhausted(execution: list[dict]) -> bool:
    """The model has subscription routes and every one of them is spent (all accounts)."""
    subs = [r for r in execution if r.get("access") == "subscription"]
    return bool(subs) and all(quota_spent(r) for r in subs)


def subscription_accounts(conn) -> dict[str, list[dict]]:
    """route provider -> its subscriptions, the one to use first ahead (account_order, else declaration order), each
    with its own quota and cost price. Several accounts may serve one provider (two Claude accounts, 2026-11-07): each
    becomes its own route. An account with no cost row yet (just declared) still gets a route, with its live meters."""
    from walter_router.plan import promotions, subscriptions
    temporary = promotions.load()
    by_sub = {r["sub_id"]: dict(r) for r in conn.execute("select * from models.latest_subscription_costs")}
    weekly = {r["sub_id"]: r for r in conn.execute(
        """select sub_id, used_percent, resets_at from models.latest_subscription_usage
           where window_name = 'weekly' and source <> 'calibration'""")}
    meters = {k: float(r["used_percent"]) for k, r in weekly.items()}
    sessions = {r["sub_id"]: r for r in conn.execute(
        "select sub_id, used_percent, resets_at from models.latest_subscription_usage where window_name = 'session'")}
    out: dict[str, list[dict]] = {}
    for sub in subscriptions.load():
        if not sub.get("route_provider") or sub.get("retired"):
            continue
        cost = by_sub.get(sub["id"])
        if cost is None and sub["id"] not in meters:
            continue
        srow = sessions.get(sub["id"]) or {}
        out.setdefault(sub["route_provider"], []).append({
            **(cost or {}), "sub_id": sub["id"], "plan": sub.get("plan"),
            "used_percent": meters.get(sub["id"], (cost or {}).get("used_percent")),
            "weekly_resets_at": (weekly.get(sub["id"]) or {}).get("resets_at"),
            "session_used_percent": float(srow["used_percent"]) if srow.get("used_percent") is not None else None,
            "session_resets_at": srow.get("resets_at"),
            "raised": promotions.factor(sub["id"], offers=temporary)})   # a vendor's temporary limits
    return {p: account_order(subs) for p, subs in out.items()}


# Several accounts of one subscription (16/12/2026, Monsieur: « que ça passe par le compte qui doit être le plus
# consommé »): the account whose week would otherwise go unused leads — the most remaining weekly % per hour left
# before its reset (a quota is lost at the reset, not carried over). The declared order is kept unless the other
# account's need is clearly higher (ACCOUNT_SWITCH_GAIN), so a conversation does not flip between accounts and lose
# its prompt cache at every meter reading. Reservations (who may use which account) stay the gateway's.
ACCOUNT_SWITCH_GAIN = 1.25


def unused_pace(c: dict, now: datetime | None = None) -> float | None:
    """Weekly % still to use per hour before the reset; None without a live meter and reset time, 0 once spent.
    Accounts whose 5h session window is already hot (>= 80%) are smoothly dampened so cooler accounts lead first."""
    used, resets = c.get("used_percent"), c.get("weekly_resets_at")
    if used is None or resets is None:
        return None
    ses = float(c.get("session_used_percent") or 0)
    if float(used) >= QUOTA_SWITCH or ses >= 100:
        return 0.0
    hours = max((resets - (now or datetime.now(timezone.utc))).total_seconds() / 3600, 1.0)
    base = (QUOTA_SWITCH - float(used)) / hours
    if ses >= 80.0:
        base *= max(0.05, (100.0 - ses) / 20.0)
    return base


def account_order(subs: list[dict], now: datetime | None = None) -> list[dict]:
    """subs in declaration order; the account that most needs using goes first (see ACCOUNT_SWITCH_GAIN)."""
    if len(subs) < 2:
        return subs
    paces = [unused_pace(c, now) for c in subs]
    if paces[0] is None or any(p is None for p in paces):
        return subs
    lead = max(range(len(subs)), key=lambda i: paces[i])
    if lead == 0 or paces[lead] < paces[0] * ACCOUNT_SWITCH_GAIN and paces[0] > 0:
        return subs
    return [subs[lead], *subs[:lead], *subs[lead + 1:]]


def subscription_costs(conn) -> dict[str, dict]:
    """route provider (codex) -> its first subscription: cost price, plan name, quotas (see subscription_accounts)."""
    return {p: subs[0] for p, subs in subscription_accounts(conn).items()}


def host_order(conn, model_id: str, usage: str = "interactive") -> list[dict]:
    """Usable hosts behind OpenRouter for this model, cheapest first (models.usable_endpoints); flex tier only for
    background work."""
    return [dict(r) for r in conn.execute(
        """select tag, host, quantization, service_tier, price_in_1m, price_out_1m, blended_1m, uptime_1d
           from models.usable_endpoints where model_id = %s and (%s = 'background' or coalesce(service_tier, '') <> 'flex')
             and coalesce(service_tier, '') not in ('priority', 'fast', 'ultrafast')   -- 2x-6x the price: never imposed
           order by uptime_1d is null, blended_1m, uptime_1d desc nulls last""", (model_id, usage))]


def routes(conn, model_id: str, variant: str = "", preferred: str | None = None, usage: str = "interactive",
           modes: list[str] | None = None) -> list[dict]:
    """Every way Hermes can run this chat model, in the owner's order: subscription (while its weekly quota is not
    spent, always first then), Kie (if not much dearer), OpenRouter last — on its cheapest usable host
    (2026-10-22). Paid providers whose last probe failed, or that failed most recent real runs, go to their end. Each route carries its price: the
    subscription's cost price per token, Kie's price, the chosen OpenRouter host's price."""
    snaps = sel.latest_snapshots(conn)
    status = {r["provider"]: r for r in conn.execute("select * from models.provider_status")}
    model_offers = sel.load_offers(conn, snaps).get(model_id, [])
    out = []
    need = set(modes or [])   # inputs the task needs besides text (video/image): only offers that declare them
    runnable_rows = []
    for o in model_offers:
        if need and not need <= set(o.get("modes") or []):
            continue
        run = _runnable(o)
        if not run:
            continue
        runnable_rows.append((o, *run))
    rels = reliability_batch(conn, [(hp or key, model) for _, hp, model, key in runnable_rows])
    for o, hp, model, key in runnable_rows:
        st = status.get(key)
        rel = rels.get((hp or key, model), {"runs": 0, "failed": 0, "unreliable": False})
        out.append({"provider": o["provider"], "hermes_provider": hp, "model": model,
                    "reasoning": REASONING.get(variant), "access": o["access"],
                    "blended_1m": sel.blended(o), "probe_ok": None if st is None else st["ok"],
                    "unreliable": rel["unreliable"], "recent_runs": rel["runs"], "recent_failures": rel["failed"]})

    list_in = next((o.get("price_in_1m") for o in model_offers
                    if o["provider"] == "openrouter" and o["interface"] == "chat" and o.get("price_in_1m") is not None), None)
    list_out = next((o.get("price_out_1m") for o in model_offers
                     if o["provider"] == "openrouter" and o["interface"] == "chat" and o.get("price_out_1m") is not None), None)
    hosts = None
    accounts = subscription_accounts(conn)
    expanded = []
    for r in out:   # one route per account of a subscription provider, the one to use first ahead (account_order)
        subs = accounts.get(r["provider"]) if r["access"] == "subscription" else None
        if subs and len(subs) > 1:
            expanded += [{**r, "account": c["sub_id"], "_sub": c} for c in subs]
        else:
            expanded.append({**r, "_sub": subs[0]} if subs else r)
    out = expanded
    for r in out:
        c = r.pop("_sub", None)
        if r["access"] == "subscription" and c:
            # cost price of THIS model through the plan (ModelDial's measured quota, owner 2026-11-16), else the
            # plan-wide figures: at the current pace, then at capacity
            per_model = ((c.get("detail") or {}).get("models") or {}).get(model_id) or {}
            ratio = per_model.get("ratio") or c.get("ratio_pace") or c.get("ratio_full")
            r["subscription"] = {"plan": c.get("plan"), "quota_used_percent": c.get("used_percent"),
                                 "session_used_percent": c.get("session_used_percent"),
                                 **({"raised": c["raised"]} if (c.get("raised") or 1) > 1 else {}),
                                 "resets_at": c["weekly_resets_at"].isoformat() if isinstance(c.get("weekly_resets_at"), datetime) else c.get("weekly_resets_at"),
                                 "session_resets_at": c["session_resets_at"].isoformat() if isinstance(c.get("session_resets_at"), datetime) else c.get("session_resets_at"),
                                 "capacity_usd_month": float(c["api_value_month_full"]) if c.get("api_value_month_full") else None,
                                 "cost_ratio": round(ratio, 4) if ratio else None,
                                 "cost_source": "modeldial" if per_model.get("ratio") else
                                 ("pace" if c.get("ratio_pace") else "plan")}
            if r.get("account"):
                r["subscription"]["account"] = r["account"]
            if ratio and list_in is not None:
                r["cost_price_1m"] = {"in": round(list_in * ratio, 4), "out": round((list_out or 0) * ratio, 4)}
        if r["hermes_provider"] == "openrouter":
            hosts = hosts if hosts is not None else host_order(conn, model_id, usage)
            if hosts:   # OpenRouter is told which hosts to use, cheapest usable first, the others as fallbacks
                r["or_provider"] = {"order": [h["tag"] for h in hosts[:8]], "allow_fallbacks": True}
                r["host"] = {k: hosts[0][k] for k in ("host", "tag", "quantization", "service_tier", "price_in_1m", "price_out_1m")}
                r["blended_1m"] = hosts[0]["blended_1m"]

    or_price = min((r["blended_1m"] for r in out if r["hermes_provider"] == "openrouter" and r["blended_1m"]),
                   default=None)

    def rank(r: dict) -> float:
        if r["access"] == "subscription":
            return 3.8 if quota_spent(r) else 0
        base = PROVIDER_RANK.get(r["hermes_provider"], 2)
        if base == 1 and r["provider"] == "kie" and or_price and r["blended_1m"] and \
                r["blended_1m"] > or_price * KIE_MAX_PREMIUM:
            return 3.5  # Kie clearly dearer than OpenRouter here: after it
        return base

    def subscription_first(r: dict) -> bool:
        """A subscription with quota left always goes before every paid route, whatever its recent failures: trying it
        costs one quick refusal at worst, while a paid route ahead of it bills every call (2026-10-28: 40 Opus calls
        on OpenRouter while the Claude subscription had 24 % of its week left; owner, 2026-10-30)."""
        return r["access"] == "subscription" and not quota_spent(r)

    out.sort(key=lambda r: (not subscription_first(r), r["probe_ok"] is False, r["unreliable"], rank(r),
                            r["provider"] != preferred, r["blended_1m"] if r["blended_1m"] is not None else 1e9))
    return out


def _uuid(value) -> str | None:
    try:
        return str(uuid.UUID(str(value))) if value else None
    except ValueError:
        return None


def log(conn, entry: dict) -> int:
    """One routed execution attempt (from the Hermes plugin or the media executor)."""
    keys = ("task", "role", "model_id", "provider", "model", "ok", "skipped", "seconds", "cost_usd", "fallback_for", "kind",
            "run_id", "task_id", "usage", "cost_status", "account", "reasoning", "root_run_id")
    row = {k: entry.get(k) for k in keys}
    row["ok"] = bool(row["ok"])
    row["kind"] = row["kind"] or "text"
    # Walter Run Plane: the caller's run and sub-agent task travel as WALTER_RUN_ID / WALTER_TASK_ID.
    row["run_id"] = _uuid(entry["run_id"] if "run_id" in entry else os.environ.get("WALTER_RUN_ID"))
    row["task_id"] = _uuid(entry["task_id"] if "task_id" in entry else os.environ.get("WALTER_TASK_ID"))
    row["root_run_id"] = _uuid(entry.get("root_run_id")) or row["run_id"]
    row["usage"] = json.dumps(row["usage"]) if isinstance(row["usage"], dict) else None
    row["cost_status"] = row["cost_status"] if row["cost_status"] in {"unknown", "reported", "estimated", "legacy"} else \
        ("legacy" if row["cost_usd"] is not None else "unknown")
    return conn.execute(f"""insert into models.exec_log ({", ".join(keys)}) values ({", ".join(["%s"] * len(keys))})
                            returning exec_id""", [row[k] for k in keys]).fetchone()["exec_id"]


_TIMEOUT = 90


def _kie_media(kie: str) -> tuple[bool, str]:
    """Kie's media API (video, image, music tasks) is another service than its Claude chat API: usable when the
    account answers and has credit. No generation is started (2026-10-26: a Claude-only outage at Kie had sent
    every Kie video and image to OpenRouter)."""
    try:
        req = Request("https://api.kie.ai/api/v1/chat/credit", headers={"Authorization": f"Bearer {kie}", "User-Agent": UA})
        with urlopen(req, timeout=_TIMEOUT) as resp:  # noqa: S310 (fixed provider endpoint)
            body = json.loads(resp.read())
    except HTTPError as exc:
        return False, f"HTTP {exc.code}: {exc.read(200).decode('utf-8', 'replace')}"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"[:200]
    credit = body.get("data")
    if body.get("code") != 200 or not isinstance(credit, (int, float)):
        return False, f'HTTP 200 (réponse inattendue : {str(body.get("msg"))[:120]})'
    if credit <= 0:
        return False, f"crédit épuisé : {credit} crédits"
    return True, f"HTTP 200, crédit {credit} crédits"


def _refused(url: str, body: dict, headers: dict) -> tuple[bool, str]:
    """Free liveness check of a paid chat endpoint (owner 2026-11-21: « la vérification du modèle et du provider doit
    être sans dépense »): a request the provider refuses before any model runs — no message, no input — proves the
    endpoint is up and the key accepted, and is never billed. ok = HTTP 400 (validation refusal); 401/403 = key;
    5xx = provider down. Kie answers HTTP 200 with its own JSON code (401 bad key, 404/500 unknown path)."""
    req = Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "User-Agent": UA,
                                                                 **headers})
    try:
        with urlopen(req, timeout=_TIMEOUT) as resp:  # noqa: S310 (fixed provider endpoints)
            data = resp.read(4000)
        try:
            code = json.loads(data).get("code")
        except ValueError:
            code = None
        if code in (401, 403):
            return False, f"clé refusée (code {code})"
        return False, f"HTTP 200 inattendu (code {code}) : la requête vide aurait dû être refusée"
    except HTTPError as exc:
        if exc.code == 400:
            return True, "HTTP 400 attendu (point d'accès et clé valides, rien facturé)"
        return False, f"HTTP {exc.code}: {exc.read(200).decode('utf-8', 'replace')}"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"[:200]


def _get_json(url: str, headers: dict, data: bytes | None = None) -> dict:
    with urlopen(Request(url, data=data, headers={"User-Agent": UA, **headers}), timeout=_TIMEOUT) as resp:  # noqa: S310
        return json.loads(resp.read())


def _journal_provider(entry: dict) -> str | None:
    p, m = entry.get("provider"), str(entry.get("model") or "")
    if p == "kie":
        return "kie-codex" if m.startswith("gpt-") else "kie-gemini" if m.startswith("gemini-") else "kie"
    return p


def recent_failures(window_h: float = 24, last: int = 3, tail_bytes: int = 4_000_000) -> dict[str, int]:
    """Providers whose `last` most recent REAL calls (the gateway journal, within window_h) all failed: the free check
    cannot see a model the provider keeps refusing (2026-11-22: Kie Codex « temporarily unavailable »), real traffic
    can — at no cost. -> {provider key: failed calls in a row}."""
    try:
        path = instance.gateway_journal()
        with open(path, "rb") as fh:
            fh.seek(max(0, path.stat().st_size - tail_bytes))
            lines = fh.read().splitlines()[1:]
    except (OSError, ValueError, KeyError):
        return {}
    horizon = time.time() - window_h * 3600
    runs: dict[str, list[bool]] = {}
    for raw in lines:
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if "ok" not in e or e.get("skipped") or not e.get("provider") or e.get("event"):
            continue
        ts = e.get("ts") or e.get("time") or e.get("at")
        try:
            t = float(ts) if isinstance(ts, (int, float)) else datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            continue
        if t >= horizon:
            runs.setdefault(_journal_provider(e), []).append(bool(e["ok"]))
    return {p: len(v[-last:]) for p, v in runs.items() if len(v) >= last and not any(v[-last:])}


def probe(conn, only: str | None = None, timeout: int = 90) -> dict:
    """Free check per API provider: never a generation, never a billed token (owner 2026-11-21). Account and credit
    endpoints, model lists, or a request refused before any model runs (`_refused`). What it cannot see — one model
    temporarily unavailable at a provider — the gateway sees on the real calls and fails over. Codex and Claude Pro
    (subscriptions) are not probed. Kie has three services checked apart: `kie` = its Claude chat API, `kie-codex` =
    its Codex responses API, `kie-media` = its media tasks (account and credit)."""
    key = instance.secret_value
    kie = key("KIE_API_KEY") or ""
    kie_h = {"x-api-key": kie, "Authorization": f"Bearer {kie}", "anthropic-version": "2023-06-01"}

    def kie_chat() -> tuple[bool, str]:
        ok, detail = _refused("https://api.kie.ai/claude/v1/messages", {"model": "claude-sonnet-5", "max_tokens": 1,
                                                                         "messages": []}, kie_h)
        if not ok:
            return ok, detail
        media_ok, credit = _kie_media(kie)
        return media_ok, f"{detail} ; {credit}"

    def openrouter() -> tuple[bool, str]:
        """A paid route is only usable with credit left."""
        h = {"Authorization": f'Bearer {key("OPENROUTER_API_KEY")}'}
        try:
            c = _get_json("https://openrouter.ai/api/v1/credits", h)["data"]
        except HTTPError as exc:
            return False, f"HTTP {exc.code}: {exc.read(200).decode('utf-8', 'replace')}"
        except Exception as exc:  # noqa: BLE001
            return False, f"{type(exc).__name__}: {exc}"[:200]
        left = c["total_credits"] - c["total_usage"]
        if left <= MIN_CREDIT_USD:
            return False, f"crédit épuisé : {left:.2f} $ restant"
        return True, f"HTTP 200, crédit {left:.2f} $"

    def nanogpt() -> tuple[bool, str]:
        try:
            d = _get_json("https://api.nano-gpt.com/api/check-balance",
                          {"x-api-key": key("NANOGPT_API_KEY") or ""}, data=b"")
        except HTTPError as exc:
            return False, f"HTTP {exc.code}: {exc.read(200).decode('utf-8', 'replace')}"
        except Exception as exc:  # noqa: BLE001
            return False, f"{type(exc).__name__}: {exc}"[:200]
        raw = d.get("usd_spendable_balance")
        if raw is None:
            raw = d.get("usd_balance")
        try:
            usd = float(raw)
        except (TypeError, ValueError):
            return False, f"réponse inattendue : {str(d)[:120]}"
        if usd <= MIN_CREDIT_USD:
            return False, f"crédit épuisé : {usd:.2f} $ restant"
        return True, f"HTTP 200, crédit {usd:.2f} $"

    def kie_codex() -> tuple[bool, str]:
        """Its model list (free) proves endpoint and key, and keeps the routable GPT models current."""
        try:
            ids = sorted({m.get("id") for m in _get_json("https://api.kie.ai/codex/v1/models",
                                                         {"Authorization": f"Bearer {kie}"}).get("data") or []} - {None})
        except HTTPError as exc:
            return False, f"HTTP {exc.code}: {exc.read(200).decode('utf-8', 'replace')}"
        except Exception as exc:  # noqa: BLE001
            return False, f"{type(exc).__name__}: {exc}"[:200]
        if not ids:
            return False, "HTTP 200, aucun modèle listé"
        try:
            path = instance.state_file(KIE_CODEX_STATE)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"checked_at": datetime.now().isoformat(timespec="seconds"), "models": ids}))
        except OSError:
            pass
        return True, f"HTTP 200, {len(ids)} modèles GPT listés"

    checks = {
        "kie": kie_chat,
        "kie-media": lambda: _kie_media(kie),
        "kie-codex": kie_codex,
        "openrouter": openrouter,
        "nanogpt": nanogpt,
    }
    out = {}
    failing = recent_failures()
    global _TIMEOUT
    _TIMEOUT = timeout
    for provider, fn in checks.items():
        if only and provider != only:
            continue
        t0 = time.monotonic()
        ok, detail = fn()
        ms = int((time.monotonic() - t0) * 1000)
        if ok and ms > SLOW_MS:
            ok, detail = False, f"dégradé : {ms / 1000:.0f} s pour une vérification"
        if ok and provider in failing:
            ok, detail = False, f"dégradé : ses {failing[provider]} derniers vrais appels ont échoué ({detail})"
        conn.execute("""insert into models.provider_status (provider, ok, checked_at, latency_ms, detail)
                        values (%s, %s, now(), %s, %s) on conflict (provider) do update set ok = excluded.ok,
                        checked_at = excluded.checked_at, latency_ms = excluded.latency_ms, detail = excluded.detail""",
                     (provider, ok, ms, detail))
        out[provider] = {"ok": ok, "ms": ms, "detail": detail}
    return out
