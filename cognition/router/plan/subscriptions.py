"""The owner's subscriptions: meters, usage and the cost price of a token through each plan.

Since 2026-11-16 the cost price per plan x model (model_costs, from ModelDial's measured quota, plan/modeldial.py)
prices the subscription routes (serve/execution.py) and enters the real cost of the selection, hence the L1/L2/L3
proposals (analysis/select.py); a tier change stays a proposal to the owner, never an automatic switch.
Plan-wide sources: our own measurement and SemiAnalysis (config/subscriptions.json), plus web evidence.
  Our measurement
    meter      ChatGPT Plus: the real weekly % from the Codex usage API, through Hermes (read-only, the token never
               leaves Hermes). Claude Pro: no Claude login on the VM → weekly % estimated from the Claude Code
               transcripts (units over a capacity, calibrable with the % shown on claude.ai).
    usage      tokens W.Alter's runtimes really spent on each plan (Hermes + Codex CLI on ChatGPT, Claude Code on
               Claude), priced at list API rates → API value consumed and what a million tokens cost at this pace.
    capacity   ChatGPT: API value per meter point between two readings of the same week (Wokey / SemiAnalysis
               method on the owner's account) → a full week, a full month. Claude: once calibrated.
  SemiAnalysis
    published API value of the plan per model (2026-10-05) and the tokens it buys on their agentic mix.
"""
from __future__ import annotations

import json
import os
import subprocess
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from walter_router.analysis import identity
from walter_router.analysis import select as sel
from walter_router import instance
from walter_router.plan import declared, spend

CONFIG = instance.config_path("subscriptions.json")
CLAUDE_PROJECTS = Path(os.environ.get("CLAUDE_PROJECTS") or Path.home() / ".claude" / "projects")
CODEX_SESSIONS = Path(os.environ.get("CODEX_SESSIONS") or Path.home() / ".codex" / "sessions")
WEEK = timedelta(days=7)
MONTH_WEEKS = 30.44 / 7
KINDS = ("input", "cache_read", "cache_write", "cache_write_1h", "output")
MIN_POINTS = 3  # meter points between two readings before we trust a capacity (Codex reports whole percents)


def doc() -> dict:
    return json.loads(CONFIG.read_text())


def load() -> list[dict]:
    return doc()["subscriptions"]


def get(sub_id: str) -> dict:
    for s in load():
        if s["id"] == sub_id:
            return s
    raise KeyError(f"unknown subscription {sub_id!r} (config/subscriptions.json)")


# --- token usage, per model -----------------------------------------------------------------------------------------

def _add(acc: dict, model: str, **kinds: float) -> None:
    row = acc.setdefault(model, dict.fromkeys(KINDS, 0))
    for k, v in kinds.items():
        row[k] += v or 0


def claude_code_usage(since: datetime | None, root: Path = CLAUDE_PROJECTS, until: datetime | None = None) -> dict:
    """Tokens per Claude model in the Claude Code transcripts (each API call once), between `since` and `until`."""
    acc: dict = {}
    seen: set = set()
    floor = since.timestamp() - 3600 if since else 0
    for path in root.glob("**/*.jsonl"):
        if path.stat().st_mtime < floor:
            continue
        with path.open(errors="ignore") as fh:
            for line in fh:
                if '"usage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                m = d.get("message") if d.get("type") == "assistant" else None
                if not isinstance(m, dict) or not m.get("usage") or not str(m.get("model", "")).startswith("claude"):
                    continue
                key, ts = (m.get("id"), d.get("requestId")), d.get("timestamp")
                at = datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None
                if key in seen or not at or (since and at < since) or (until and at > until):
                    continue
                seen.add(key)
                u = m["usage"]
                cc = u.get("cache_creation") or {}
                one_h = cc.get("ephemeral_1h_input_tokens") or 0
                _add(acc, m["model"], input=u.get("input_tokens"), cache_read=u.get("cache_read_input_tokens"),
                     cache_write=(u.get("cache_creation_input_tokens") or 0) - one_h, cache_write_1h=one_h,
                     output=u.get("output_tokens"))
    return acc


@contextmanager
def _rollout(path: Path):
    if path.suffix == ".zst":
        with subprocess.Popen(["zstd", "-dc", "--", str(path)], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, errors="replace") as reader:
            yield reader.stdout
            if reader.wait():
                raise OSError("Codex archive could not be read")
    else:
        with path.open(errors="replace") as reader:
            yield reader


def codex_cli_usage(since: datetime | None, root: Path = CODEX_SESSIONS, until: datetime | None = None) -> dict:
    """Per-model deltas in persisted Codex rollouts, including resumed threads and archives."""
    acc: dict = {}
    seen: set = set()
    floor = since.timestamp() if since else 0
    archives = root.parent / "archived_sessions"
    paths = [*root.rglob("*.jsonl"), *archives.glob("rollout-*.jsonl"),
             *archives.glob("rollout-*.jsonl.zst")]
    fields = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens")
    for path in paths:
        key = path.name.removesuffix(".zst")
        try:
            if key in seen or path.stat().st_mtime < floor:
                continue
            with _rollout(path) as fh:
                previous = (0, 0, 0, 0)
                model = forked_at = None
                eligible = True
                for line in fh:
                    if not eligible or not any(marker in line for marker in
                                               ('"session_meta"', '"turn_context"', '"total_token_usage"')):
                        continue
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    p = d.get("payload") or {}
                    if not isinstance(p, dict):
                        continue
                    if d.get("type") == "session_meta":
                        eligible = p.get("model_provider") in (None, "openai", "codex")
                        if p.get("forked_from_id") and d.get("timestamp"):
                            forked_at = datetime.fromisoformat(d["timestamp"])
                    elif d.get("type") == "turn_context":
                        model = p.get("model") or model
                    total = (p.get("info") or {}).get("total_token_usage")
                    if p.get("type") != "token_count" or not total:
                        continue
                    current = tuple(int(total.get(field) or 0) for field in fields)
                    if current[0] + current[3] < previous[0] + previous[3]:
                        previous = (0, 0, 0, 0)
                    inp, cached, written, out = (max(0, a - b) for a, b in zip(current, previous))
                    previous = current
                    at = datetime.fromisoformat(d["timestamp"]) if d.get("timestamp") else None
                    if ((since and (at is None or at < since)) or (until and (at is None or at >= until))
                            or (forked_at and at and at < forked_at) or model == "codex-auto-review"
                            or not model or not (inp or out or written)):
                        continue
                    cached = min(inp, cached)
                    _add(acc, identity.normalize("codex", model)[0], input=inp - cached,
                         cache_read=cached, cache_write=written, output=out)
            seen.add(key)
        except FileNotFoundError:
            continue  # a thread can be archived while the report is running
    return acc


def codex_activity(since: datetime, until: datetime, *, journal: Path | None = None,
                   root: Path = CODEX_SESSIONS, prices: dict | None = None) -> tuple[dict, dict]:
    """Combine disjoint observations from the gateway and persistent Codex sessions."""
    by_source = {"walter_memory": {}, "codex_sessions": codex_cli_usage(since, root, until),
                 "other_walter": {}}
    counts = {key: {"completed_calls": 0, "failed_calls": 0, "calls_without_tokens": 0}
              for key in ("walter_memory", "other_walter")}
    path = journal if journal is not None else instance.gateway_journal()
    try:
        calls, _ = spend.read(path, since)
        gateway_available = True
    except FileNotFoundError:
        calls = []
        gateway_available = False
    for call in calls:
        if call["provider"].split(":", 1)[0] != "codex" or call["_t"] >= until:
            continue
        source = "walter_memory" if call.get("agent") == "walter-memory" else "other_walter"
        row = counts[source]
        if not call["ok"]:
            row["failed_calls"] += 1
            continue
        row["completed_calls"] += 1
        if not (u := call.get("usage")):
            row["calls_without_tokens"] += 1
            continue
        model = call.get("observed_model") or call.get("model") or call.get("model_id") or "unknown"
        inp, out = int(u.get("in") or 0), int(u.get("out") or 0)
        cached = min(inp, int(u.get("cached") or 0))
        _add(by_source[source], identity.normalize("codex", model)[0],
             input=inp - cached, cache_read=cached, output=out)
    totals: dict = {}
    sources = {}
    for source, models in by_source.items():
        for model, kinds in models.items():
            _add(totals, model, **kinds)
        stat = priced(models, prices or {})
        sources[source] = {"tokens": stat["tokens"], "total_tokens": stat["total_tokens"], **counts.get(source, {})}
        if source != "codex_sessions" and not gateway_available:
            sources[source] = None
    return totals, {"since": since.isoformat(), "until": until.isoformat(), "sources": sources}


def walter_claude_usage(since: datetime | None, sub: dict | None = None, until: datetime | None = None) -> dict:
    """Actual model usage of the subscription bridge (not the CLI's synthetic acknowledgement), for one account:
    rows carry the subscription id that served them; rows from before accounts existed belong to `anthropic-pro`."""
    from walter_router.research.prices.claude_pro import settings
    value = settings().get("usage_log")
    acc, seen = {}, set()
    if not value:
        return acc
    path = instance._expand(value)
    if not path.exists():
        return acc
    with path.open() as source:
        for line in source:
            try:
                row = json.loads(line)
                at = datetime.fromisoformat(row["at"])
                if row.get("id") in seen or (since and at < since) or (until and at > until):
                    continue
                if sub and row.get("account", "anthropic-pro") != sub["id"]:
                    continue
                seen.add(row["id"])
                _add(acc, row["model"], **row["tokens"])
            except (ValueError, KeyError, TypeError):
                continue
    return acc


USAGE = {"claude_code": claude_code_usage, "codex_cli": codex_cli_usage,   # hermes_codex retired 2026-11-16
         "walter_claude": walter_claude_usage}


def usage(sub: dict, since: datetime | None, until: datetime | None = None) -> dict:
    acc: dict = {}
    for src in sub["usage_sources"]:
        rows = USAGE[src](since, sub, until=until) if src == "walter_claude" else USAGE[src](since, until=until)
        for model, row in rows.items():
            _add(acc, model, **row)
    return acc


POOL_DAYS = 28


def _points_moved(readings: list[dict]) -> float:
    """Meter points one account consumed over a run of readings: the rises inside a window, and the new window's
    level after each reset (its reported reset drifts by a second between readings, hence the hour of tolerance)."""
    total, prev = 0.0, None
    for r in readings:
        if prev is not None:
            same = abs((r["resets_at"] - prev["resets_at"]).total_seconds()) < 3600
            total += max(float(r["used_percent"]) - (float(prev["used_percent"]) if same else 0.0), 0.0)
        prev = r
    return total


def measured_claude(conn, subs: list[dict], prices: dict, now: datetime | None = None) -> dict | None:
    """Real capacity of ONE Claude subscription (Monsieur, 2026-12-14: « le calcul en parallèle » of ModelDial's
    published figure), measured on the accounts together: the Claude Code transcripts do not say which account served
    a call, and both accounts are emptied by them every week (2026-12-14: account 1 at 100 % with 2-48 $ of gateway
    calls), so the API value of every Claude token this VM sent over the last four weeks is divided by the meter points
    all accounts moved; 100 points = one subscription-week. Use outside the VM (claude.ai, phone) moves the meters
    without tokens here: a floor. `uncached` values the same work without cache reads (which the Claude meter barely
    counts): the capacity for work that cannot reuse a cache (an AA task, a memory read)."""
    end = now or datetime.now(timezone.utc)
    start = end - timedelta(days=POOL_DAYS)
    points = 0.0
    for sub in subs:
        points += _points_moved(conn.execute(
            """select used_percent, resets_at, read_at from models.subscription_usage where sub_id = %s
               and window_name = 'weekly' and source = 'claude_usage_api' and resets_at is not null
               and read_at between %s and %s order by read_at""", (sub["id"], start, end)).fetchall())
    if points < MIN_POINTS:
        return None
    acc: dict = {}
    for rows in (claude_code_usage(start, until=end), walter_claude_usage(start, None, until=end)):
        for model, row in rows.items():
            _add(acc, model, **row)
    used = priced(acc, prices)
    if used["api_value_usd"] <= 0:
        return None
    dv = used["api_value_usd"]
    du = priced({m: {**r, "cache_read": 0} for m, r in acc.items()}, prices)["api_value_usd"]
    return {"points": round(points, 1), "api_value_usd": dv, "usd_per_point": round(dv / points, 3),
            "week_usd": round(100 * dv / points, 0), "month_usd": round(100 * dv / points * MONTH_WEEKS, 0),
            "cache_read_share": round(used["tokens"]["cache_read"] / (used["total_tokens"] or 1), 3),
            "uncached": {"api_value_usd": du, "month_usd": round(100 * du / points * MONTH_WEEKS, 0)},
            "accounts": [x["id"] for x in subs], "from": start, "to": end, "floor": True}


def list_prices(conn) -> dict:
    """$ per million tokens at list API rates (OpenRouter's first-party pricing) per model."""
    out = {}
    for model, offers in sel.load_offers(conn, sel.latest_snapshots(conn)).items():
        p = next((o.get("pricing") or {} for o in offers if o["provider"] == "openrouter" and o["interface"] == "chat"),
                 None)
        if not p or not p.get("prompt"):
            continue
        f = lambda k, d: float(p.get(k) or d) * 1e6  # noqa: E731
        inp = f("prompt", 0)
        out[model] = {"input": inp, "output": f("completion", 0), "cache_read": f("input_cache_read", p["prompt"]),
                      "cache_write": f("input_cache_write", p["prompt"]),
                      "cache_write_1h": f("input_cache_write_1h", p.get("input_cache_write") or p["prompt"])}
    return out


def priced(acc: dict, prices: dict) -> dict:
    """Totals of a usage dict + its API value; models without a list price are counted but not valued."""
    tokens = {k: sum(r[k] for r in acc.values()) for k in KINDS}
    value, unpriced = 0.0, []
    for model, r in acc.items():
        p = prices.get(model)
        if not p:
            unpriced.append(model)
            continue
        value += sum(r[k] * p[k] for k in KINDS) / 1e6
    return {"tokens": tokens, "total_tokens": sum(tokens.values()), "api_value_usd": round(value, 2),
            "unpriced_models": unpriced, "by_model": acc}


# --- meters ---------------------------------------------------------------------------------------------------------

def read_codex() -> list[dict]:
    """Live Codex windows of the owner's ChatGPT account, read with W.Alter's own Codex session (read-only;
    2026-11-10: no longer through Hermes' usage fetcher)."""
    from walter_router.plan import codex_account
    return codex_account.usage()


def units(row: dict, weights: dict) -> float:
    """Meter units of a token row: what moves the Claude meter, cache reads ~free."""
    return (row["input"] * weights["input"] + (row["cache_write"] + row["cache_write_1h"]) * weights["cache_write"]
            + row["cache_read"] * weights["cache_read"] + row["output"] * weights["output"])


def claude_week_units(sub: dict, now: datetime | None = None) -> float:
    acc = claude_code_usage((now or datetime.now(timezone.utc)) - WEEK)
    return sum(units(r, sub["meter"]["weights"]) for m, r in acc.items() if m in sub["models"])


def estimate_claude(sub: dict) -> list[dict]:
    meter = sub["meter"]
    u = claude_week_units(sub)
    return [{"window": "weekly", "used_percent": round(min(100.0 * u / meter["weekly_capacity_units"], 999.0), 2),
             "resets_at": None, "detail": {"units_7d": u, "capacity_units": meter["weekly_capacity_units"],
                                           "calibrated": meter.get("calibrated", False)}}]


def record(conn, sub_id: str, windows: list[dict], source: str, estimated: bool) -> None:
    for w in windows:
        conn.execute("""insert into models.subscription_usage (sub_id, window_name, used_percent, resets_at, source,
                        estimated, detail) values (%s, %s, %s, %s, %s, %s, %s::jsonb)""",
                     (sub_id, w["window"], w["used_percent"], w["resets_at"], source, estimated,
                      json.dumps(w.get("detail") or {}, default=str)))


def refresh(conn, only: str | None = None, min_age_s: float = 0) -> dict:
    """Read every meter (or one); skip a meter read less than `min_age_s` ago. A ChatGPT reading carries the
    cumulative tokens of the plan at that moment, so two readings give the API value of a meter point."""
    out = {}
    prices = None
    for sub in load():
        if only and sub["id"] != only:
            continue
        source = (sub.get("meter") or {}).get("source") or "none"
        if source == "none":   # a plan without a readable meter (Google AI Pro: Flow credits, Colab)
            continue
        last = conn.execute("""select extract(epoch from now() - max(read_at)) as age from models.subscription_usage
                               where sub_id = %s and source = %s""", (sub["id"], source)).fetchone()["age"]
        if last is not None and float(last) < min_age_s:
            out[sub["id"]] = {"skipped": f"read {float(last):.0f} s ago"}
            continue
        try:
            if source == "codex_usage_api":
                windows = read_codex()
                for w in windows:
                    if w["window"] == "weekly" and w["resets_at"]:
                        ends = datetime.fromisoformat(w["resets_at"])
                        try:
                            models, observed = codex_activity(ends - WEEK, datetime.now(timezone.utc))
                        except OSError:
                            continue
                        if observed["sources"]["walter_memory"] is None:
                            continue
                        prices = prices or list_prices(conn)
                        cumul = priced(models, prices)
                        w["detail"].update(cumulative_api_value_usd=cumul["api_value_usd"],
                                           cumulative_tokens=cumul["total_tokens"], accounting="gateway_and_cli")
            elif source == "antigravity_usage_cli":   # Google AI Pro, official Antigravity CLI (2026-12-04)
                from walter_router.research.prices.antigravity import read_usage as read_antigravity
                windows = read_antigravity()
            elif source == "claude_usage_api":
                from walter_router.research.prices.claude_pro import read_usage
                windows = read_usage(sub["id"])
            else:
                windows = estimate_claude(sub)
        except Exception as exc:  # noqa: BLE001 — one meter down never blocks the others
            out[sub["id"]] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
            continue
        record(conn, sub["id"], windows, source, estimated=source.startswith("estimate"))
        out[sub["id"]] = {w["window"]: w["used_percent"] for w in windows}
    return out


def calibrate(conn, sub_id: str, weekly_percent: float) -> dict:
    """The owner read the weekly % on claude.ai: capacity = units of the last 7 days / that %. Written to the config."""
    sub = get(sub_id)
    if sub["meter"]["source"] != "estimate_claude_code_logs":
        raise ValueError(f"{sub_id} is read from its vendor, nothing to calibrate")
    if not 1 <= weekly_percent <= 100:
        raise ValueError("weekly_percent must be between 1 and 100 (a reading near 0 says nothing about capacity)")
    u = claude_week_units(sub)
    capacity = int(u / (weekly_percent / 100))
    d = doc()
    for s in d["subscriptions"]:
        if s["id"] == sub_id:
            s["meter"].update(weekly_capacity_units=capacity, calibrated=True,
                              capacity_basis=f"calibrated {datetime.now(timezone.utc):%Y-%m-%d}: {weekly_percent:g} % "
                                             f"weekly on claude.ai for {u / 1e6:.1f} M units in the last 7 days")
    tmp = CONFIG.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(CONFIG)
    record(conn, sub_id, [{"window": "weekly", "used_percent": weekly_percent, "resets_at": None,
                           "detail": {"units_7d": u, "capacity_units": capacity}}], "calibration", estimated=False)
    return {"sub_id": sub_id, "weekly_capacity_units": capacity, "units_7d": u}


# --- what the plan is worth -----------------------------------------------------------------------------------------

def blended(prices: dict, mix: dict) -> float:
    """$ per million tokens of a model on SemiAnalysis' workload mix."""
    return sum(prices[k] * share for k, share in mix.items())


def measured_point_value(readings: list[dict]) -> dict | None:
    """API value per meter point from ChatGPT readings of one weekly window (oldest → newest of the window with the
    most points). Usage outside the VM moves the meter without tokens here, so this is a floor."""
    by_window: dict = {}
    for r in readings:
        if r["detail"].get("cumulative_api_value_usd") is not None and r["resets_at"]:
            by_window.setdefault((r["resets_at"], r["detail"].get("accounting")), []).append(r)
    best = None
    for rs in by_window.values():
        rs = sorted(rs, key=lambda r: r["read_at"])
        dp = float(rs[-1]["used_percent"]) - float(rs[0]["used_percent"])
        dv = rs[-1]["detail"]["cumulative_api_value_usd"] - rs[0]["detail"]["cumulative_api_value_usd"]
        if dp >= MIN_POINTS and dv > 0 and (best is None or dp > best["points"]):
            best = {"points": dp, "api_value_usd": round(dv, 2), "usd_per_point": round(dv / dp, 3),
                    "week_usd": round(100 * dv / dp, 0), "month_usd": round(100 * dv / dp * MONTH_WEEKS, 0),
                    "from": rs[0]["read_at"], "to": rs[-1]["read_at"]}
    return best


def state(conn) -> list[dict]:
    """Everything the library shows, per subscription."""
    d = doc()
    mix = d["semianalysis"]["workload_mix"]
    prices = list_prices(conn)
    latest = conn.execute("""select * , extract(epoch from now() - read_at) as age_s
                             from models.latest_subscription_usage where source <> 'calibration'""").fetchall()
    now = datetime.now(timezone.utc)
    week_ago = now - WEEK
    out = []
    pooled: dict = {}
    for sub in d["subscriptions"]:
        meter = next((r for r in latest if r["sub_id"] == sub["id"] and r["window_name"] == "weekly"), None)
        codex = sub["meter"]["source"] == "codex_usage_api"
        breakdown = None
        if codex:
            models, breakdown = codex_activity(week_ago, now)
        else:
            models = usage(sub, week_ago)
        used = priced(models, prices)
        weekly_price = sub["price_usd_month"] / MONTH_WEEKS
        semi = []
        for v in sub.get("semianalysis_values", []):
            p = prices.get(v["model_id"])
            per_m = blended(p, mix) if p else None
            tokens = v["usd_month"] / per_m * 1e6 if per_m else None
            semi.append({**v, "multiple": round(v["usd_month"] / sub["price_usd_month"], 1),
                         "tokens_month": tokens, "usd_per_m_full": sub["price_usd_month"] / tokens * 1e6 if tokens else None})
        mine = None
        if codex:
            rs = conn.execute("""select used_percent, resets_at, read_at, detail from models.subscription_usage
                                 where sub_id = %s and window_name = 'weekly' and source = 'codex_usage_api'
                                 and detail->>'accounting' = 'gateway_and_cli'
                                 and read_at > now() - interval '35 days' order by read_at""", (sub["id"],)).fetchall()
            mine = measured_point_value(rs)
        elif sub["meter"]["source"] == "claude_usage_api":
            if "claude" not in pooled:     # one measure for all Claude accounts (see measured_claude)
                pooled["claude"] = measured_claude(conn, [x for x in d["subscriptions"] if not x.get("retired")
                                                          and (x.get("meter") or {}).get("source") == "claude_usage_api"],
                                                   prices)
            mine = dict(pooled["claude"]) if pooled["claude"] else None
        elif sub["meter"].get("calibrated") and meter and float(meter["used_percent"]) > 0:
            pct = float(meter["used_percent"])
            mine = {"week_usd": round(used["api_value_usd"] * 100 / pct, 0),
                    "month_usd": round(used["api_value_usd"] * 100 / pct * MONTH_WEEKS, 0), "points": pct}
        if mine:
            mine["multiple"] = round(mine["month_usd"] / sub["price_usd_month"], 1)
        out.append({"id": sub["id"], "plan": f'{sub["vendor"]} {sub["plan"]}', "vendor": sub["vendor"],
                    "name": sub["plan"], "price_usd_month": sub["price_usd_month"], "execution": sub.get("execution") or "—",
                    "excluded": sub.get("excluded") or {},
                    "meter": None if not meter else {
                        "used_percent": float(meter["used_percent"]), "resets_at": meter["resets_at"],
                        "estimated": meter["estimated"], "read_at": meter["read_at"], "age_s": float(meter["age_s"]),
                        "calibrated": sub["meter"].get("calibrated"),
                        # the short window (Claude: five hours) when the vendor reports one: what a long job would hit first
                        **({"session": {"used_percent": float(short["used_percent"]), "resets_at": short["resets_at"],
                                        "age_s": float(short["age_s"])}}
                           if (short := next((r for r in latest if r["sub_id"] == sub["id"] and r["window_name"] == "session"), None))
                           else {})},
                    "usage_7d": {k: used[k] for k in ("tokens", "total_tokens", "api_value_usd", "unpriced_models")},
                    **({"observed_usage_7d": breakdown} if breakdown else {}),
                    "usd_per_m_at_pace": weekly_price / used["total_tokens"] * 1e6 if used["total_tokens"] else None,
                    "measured_capacity": mine, "semianalysis": semi})
    return out


def model_costs(conn, sub_id: str) -> dict[str, dict]:
    """Cost price of a token of each model through one plan, from ModelDial's measured quota (owner, 2026-11-16):
    ratio = monthly price ÷ API value of the plan's full monthly quota on that model; usd_per_m = price ÷ tokens.
    A plan given for free (promotion, price 0) is costed at its list price: free today, not free by nature, and a zero
    cost would drop its models from every Pareto frontier."""
    from walter_router.plan import modeldial
    sub = get(sub_id)
    price = float(sub.get("price_usd_month") or 0) or float(sub.get("list_price_usd_month") or 0)
    if not price:
        return {}
    basis = "price" if sub.get("price_usd_month") else "list_price"
    out = {}
    for mid, v in modeldial.latest(conn, sub_id).items():
        tokens = v.get("tokens_month")
        out[mid] = {"ratio": round(price / v["usd_value_month"], 5), "api_value_month": v["usd_value_month"],
                    "tokens_month": tokens, "usd_per_m": round(price / tokens * 1e6, 5) if tokens else None,
                    "price_basis": basis, "source": "modeldial", "published": str(v["published"] or ""),
                    "url": v["url"]}
    return out


def record_costs(conn) -> dict:
    """Cost price of a token through each plan (owner, 2026-10-22): price / API value carried per month, at the current
    pace (last 7 days) and at capacity (measured meter points, else SemiAnalysis' best published value)."""
    out = {}
    for st in state(conn):
        price = float(st["price_usd_month"])
        pace = (st["usage_7d"]["api_value_usd"] or 0) * MONTH_WEEKS or None
        keep, keep_args = declared.evidence_filter()   # sources the owner excluded (Wokey, 2026-11-21) never count
        published = [v["usd_month"] for v in st["semianalysis"]] + [float(r["value"]) for r in conn.execute(
            f"""select value from models.plan_evidence where sub_id = %s and metric = 'usd_value_month' and value > 0
                and {keep}""", (st["id"], *keep_args))]   # web research (SemiAnalysis / Tokenomics, other measurements)
        full = (st["measured_capacity"] or {}).get("month_usd") or max(published, default=None)
        row = {"price_usd_month": price, "api_value_month_pace": pace, "api_value_month_full": full,
               "ratio_pace": price / pace if pace else None, "ratio_full": price / full if full else None,
               "used_percent": (st["meter"] or {}).get("used_percent"),
               "detail": {"capacity_source": "measured" if st["measured_capacity"] else "published",
                          "published_values": len(published),
                          "tokens_7d": st["usage_7d"]["total_tokens"],
                          "models": model_costs(conn, st["id"])}}
        conn.execute("""insert into models.subscription_costs (sub_id, price_usd_month, api_value_month_pace, api_value_month_full,
                        ratio_pace, ratio_full, used_percent, detail) values (%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                     (st["id"], price, pace, full, row["ratio_pace"], row["ratio_full"], row["used_percent"],
                      json.dumps(row["detail"])))
        out[st["id"]] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items() if k != "detail"}
    return out
