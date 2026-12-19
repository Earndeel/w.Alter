"""Where the quotas and the money go, in the owner's four kinds (Monsieur, 06/12/2026: « Je souhaite néanmoins
distinguer dans la télémétrie : la consommation des abonnements, les dépenses normales des services spécialisés, les
dépenses liées aux fallbacks, les dépenses exceptionnelles liées aux investigations et aux traitements historiques »).

Read from the walter-llm journal (every call through the gateway, every runtime and module), nothing stored twice:

  subscription   a call served by a subscription (ChatGPT, Claude, Google AI Pro): quota, not money — counted in calls
                 and tokens, never added to spend (a substitute model standing in for a spent tier counts here)
  specialised    a paid call whose plan had no subscription route at all: the decision poste, rerank, embeddings,
                 transcription, vision, media… — their normal price
  fallback       a paid call whose plan had a subscription route (spent, refused, reserved for another caller): what the
                 subscriptions did not cover. A fallback that stays the main resource shows here day after day
  exceptional    a paid call labelled by its caller as historical processing or an investigation (Walter Memory's
                 `backfill` / `investigation` budgets, header X-Walter-Budget since 06/12/2026)
  tests          a paid call on the test channel (capped apart, 2 €/24 h)

A call logged before 06/12/2026 carries no budget label: Walter Memory's historical work then shows under fallback or
specialised (its own ledger, system.model_calls.budget, still tells them apart).
"""
from __future__ import annotations

import bisect
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

SUBSCRIPTION_PROVIDERS = {"codex", "claude-pro", "antigravity"}
EXCEPTIONAL_BUDGETS = {"backfill", "investigation", "history"}
KINDS = ("subscription", "specialised", "fallback", "exceptional", "tests")
LABELS = {"subscription": "abonnements (quota, pas d'argent)", "specialised": "services spécialisés",
          "fallback": "secours payants", "exceptional": "enquêtes et traitements historiques", "tests": "essais"}


def _at(e: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(e.get("at")))
    except ValueError:
        return None


def _base_provider(p: str | None) -> str:
    return (p or "").split(":")[0]


def read(journal: Path, since: datetime) -> tuple[list[dict], dict]:
    """(calls, selections by (agent, task) as sorted [(time, plan)]) within the window."""
    calls, plans = [], defaultdict(list)
    with journal.open(errors="replace") as f:
        for line in f:
            if '"at"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            t = _at(e)
            if t is None or t < since:
                continue
            if e.get("event") == "selection":
                plans[(e.get("agent"), e.get("task"))].append((t, e.get("plan") or []))
            elif e.get("event") is None and e.get("provider") and e.get("ok") is not None:
                calls.append({**e, "_t": t})
    for v in plans.values():
        v.sort(key=lambda x: x[0])
    return calls, plans


def _plan_for(plans: dict, call: dict) -> list[dict] | None:
    """The selection nearest in time for this caller and task (a plan is stable for minutes)."""
    v = plans.get((call.get("agent"), call.get("task")))
    if not v:
        return None
    times = [t for t, _ in v]
    i = bisect.bisect_left(times, call["_t"])
    near = [j for j in (i - 1, i) if 0 <= j < len(v)]
    j = min(near, key=lambda k: abs((v[k][0] - call["_t"]).total_seconds()))
    return v[j][1] if abs((v[j][0] - call["_t"]).total_seconds()) <= 3600 else None


def classify(call: dict, plan: list[dict] | None) -> str:
    if _base_provider(call.get("provider")) in SUBSCRIPTION_PROVIDERS:
        return "subscription"
    if call.get("channel") == "test":
        return "tests"
    if (call.get("budget") or "") in EXCEPTIONAL_BUDGETS:
        return "exceptional"
    if plan and any(str(r.get("state", "")).startswith("subscription") for r in plan):
        return "fallback"
    return "specialised"


def report(journal: Path, days: float = 7.0, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    calls, plans = read(journal, since)
    out = {k: {"label": LABELS[k], "calls": 0, "usd": 0.0, "tokens_in": 0, "tokens_out": 0, "by": defaultdict(
        lambda: {"calls": 0, "usd": 0.0})} for k in KINDS}
    daily = defaultdict(lambda: defaultdict(float))
    for c in calls:
        if not c.get("ok"):
            continue
        kind = classify(c, _plan_for(plans, c))
        row = out[kind]
        usd = float(c.get("cost_usd") or 0.0) if kind != "subscription" else 0.0
        u = c.get("usage") or {}
        row["calls"] += 1
        row["usd"] += usd
        row["tokens_in"] += int(u.get("in") or 0)
        row["tokens_out"] += int(u.get("out") or 0)
        key = (f'{c.get("agent")} · {c.get("task")} · {c.get("provider")}'
               + (f' (pour {c["substitute_for"]})' if c.get("substitute_for") else ""))
        row["by"][key]["calls"] += 1
        row["by"][key]["usd"] += usd
        if kind != "subscription":
            daily[c["_t"].date().isoformat()][kind] += usd
    for row in out.values():
        top = sorted(row["by"].items(), key=lambda kv: (-kv[1]["usd"], -kv[1]["calls"]))[:12]
        row["by"] = [{"what": k, "calls": v["calls"], "usd": round(v["usd"], 4)} for k, v in top]
        row["usd"] = round(row["usd"], 4)
    return {"since": since.isoformat(timespec="seconds"), "days": days, "kinds": out,
            "paid_usd": round(sum(out[k]["usd"] for k in KINDS if k != "subscription"), 4),
            "daily": {d: {k: round(v, 4) for k, v in kinds.items()} for d, kinds in sorted(daily.items())}}


def text(r: dict) -> str:
    lines = [f'Depuis {r["since"][:16].replace("T", " ")} UTC ({r["days"]:g} j) — payé : {r["paid_usd"]:.2f} $']
    for k in KINDS:
        row = r["kinds"][k]
        money = "" if k == "subscription" else f' — {row["usd"]:.2f} $'
        lines.append(f'\n{row["label"]} : {row["calls"]} appels, {row["tokens_in"]/1e6:.2f} M jetons entrée, '
                     f'{row["tokens_out"]/1e6:.2f} M sortie{money}')
        for b in row["by"][:6]:
            lines.append(f'  · {b["what"]} : {b["calls"]}' + ("" if k == "subscription" else f' — {b["usd"]:.3f} $'))
    return "\n".join(lines)
