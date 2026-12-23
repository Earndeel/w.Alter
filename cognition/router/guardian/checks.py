"""Deterministic detection: what is wrong with the module right now. No model is called here.

Each problem is a dict {key, kind, subject, detail}; `key` is stable across checks so one incident follows it.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone

from walter_router import instance, paths
from walter_router.analysis import alerts
from walter_router.research.sources import arena_coverage

RUN_MAX_AGE_H = 54        # the cycle runs every 48 h
TEST_TIMEOUT = 600

# A provider answer that says the request itself is wrong (renamed model, changed API): worth a look at our side.
# Anything else (5xx, 429, a stream ending on a provider error, a timeout) is the provider's outage: wait.
_OUR_SIDE = re.compile(r"^HTTP (400|404|405|410|415|422)\b")
_ACCOUNT = re.compile(r"^HTTP (401|402|403)\b|crédit épuisé")


def sources(conn) -> list[dict]:
    out = []
    for r in conn.execute("""select kind, extract(epoch from now() - fetched_at) / 3600 as age_h
                             from models.latest_snapshots"""):
        limit = alerts.STALE_HOURS.get(r["kind"], 48)
        if float(r["age_h"]) > limit:
            out.append({"key": f'source:{r["kind"]}', "kind": "source_stale", "subject": r["kind"],
                        "detail": {"age_h": round(float(r["age_h"]), 1), "limit_h": limit}})
    arena = conn.execute("""select raw from models.snapshots where kind = 'arena'
                            order by fetched_at desc, snapshot_id desc limit 1""").fetchone()
    coverage = arena_coverage(arena["raw"]) if arena else None
    if coverage and not coverage["complete"]:
        existing = next((problem for problem in out if problem["subject"] == "arena"), None)
        if existing:
            existing["detail"]["coverage"] = coverage
        else:
            out.append({"key": "source:arena", "kind": "source_error", "subject": "arena",
                        "detail": {"error": "incomplete collection; retained boards are not freshly read",
                                   "coverage": coverage}})
    last = conn.execute("select summary from models.runs order by run_id desc limit 1").fetchone()
    for kind, info in (((last or {}).get("summary") or {}).get("sources") or {}).items():
        if "error" in info and not any(p["subject"] == kind for p in out):
            out.append({"key": f"source:{kind}", "kind": "source_error", "subject": kind,
                        "detail": {"error": str(info["error"])[:500]}})
    return out


def boards(conn, sources_down: set[str] = frozenset()) -> list[dict]:
    """A leaderboard empty in the latest read of a source that was read fine (2026-12-01, owner: AA Decision stayed
    empty from 25/11 to 01/12 because AA renamed a field; the page downloaded, so no source incident ever opened and
    only the owner's « Vu » alert existed). A source that is itself stale or failing is followed by its own incident."""
    return [{"key": f'board:{b["subject"]}', "kind": "board_empty", "subject": b["subject"],
             "detail": {"source": b["source"], "tasks": b["tasks"], "last_ok": str(b["last_ok"]),
                        "last_read": str(b["last_read"]),
                        "reason": "classement vide dans la dernière lecture alors que la page a été lue sans erreur "
                                  "(format changé ? champ renommé ?)"}}
            for b in alerts.board_states(conn) if b["empty_now"] and not b["stale"] and b["source"] not in sources_down]


def cycle(conn) -> list[dict]:
    last = conn.execute("""select run_id, status, summary, now() - coalesce(finished_at, started_at) as age
                           from models.runs order by run_id desc limit 1""").fetchone()
    ok = conn.execute("""select extract(epoch from now() - finished_at) / 3600 as h from models.runs
                         where status = 'ok' order by run_id desc limit 1""").fetchone()
    if last and last["status"] == "failed":
        return [{"key": "cycle", "kind": "cycle_failed", "subject": f'run {last["run_id"]}',
                 "detail": {"error": str((last["summary"] or {}).get("error", "?"))[:500]}}]
    if ok and float(ok["h"]) > RUN_MAX_AGE_H:
        return [{"key": "cycle", "kind": "cycle_failed", "subject": "no successful cycle",
                 "detail": {"hours_since_ok": round(float(ok["h"]), 1)}}]
    return []


def provider_side(detail: str) -> str:
    """'ours' (the request looks wrong: repairable here), 'account' (key, credit: the owner's), 'external'."""
    if _ACCOUNT.search(detail or ""):
        return "account"
    return "ours" if _OUR_SIDE.search(detail or "") else "external"


# Owner, 2026-11-21: « OpenRouter doit être utilisé jusqu'au bout, mais m'envoyer des limites quand on arrive à un point
# critique ». Its routes stay in use until 0 $; crossing each step below is one message (a new incident per step).
CREDIT_STEPS_USD = (5.0, 1.0)
_CREDIT = re.compile(r"crédit (-?\d+(?:\.\d+)?) \$")


def credits(conn) -> list[dict]:
    out = []
    for r in conn.execute("select provider, detail, checked_at from models.provider_status where ok and provider = 'openrouter'"):
        m = _CREDIT.search(r["detail"] or "")
        if not m:
            continue
        left = float(m.group(1))
        crossed = [s for s in CREDIT_STEPS_USD if left < s]
        if crossed:
            step = min(crossed)
            out.append({"key": f'credit:{r["provider"]}:{step:g}', "kind": "credit_low", "subject": r["provider"],
                        "detail": {"left_usd": round(left, 2), "step_usd": step, "checked_at": str(r["checked_at"])}})
    return out


def providers(conn) -> list[dict]:
    return [{"key": f'provider:{r["provider"]}', "kind": "provider_down", "subject": r["provider"],
             "detail": {"probe": r["detail"], "checked_at": str(r["checked_at"]), "side": provider_side(r["detail"])}}
            for r in conn.execute("select provider, detail, checked_at from models.provider_status where not ok")]


def dirty_paths(root=None) -> set[str]:
    """Files with uncommitted changes in the live module (someone's work in progress), relative to its root."""
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=root or paths.ROOT,
                         capture_output=True, text=True, timeout=60)
    return {line[3:].split(" -> ")[-1].strip() for line in out.stdout.splitlines() if line.strip()}


_FAILED = re.compile(r"^(FAILED|ERROR) (.+?)(?: - (.*))?$")   # parametrised ids may hold spaces


def run_tests(root, timeout: int = TEST_TIMEOUT) -> dict:
    """The module's test suite in `root`: {ok, failures: {node id: one-line reason}, tail}."""
    proc = subprocess.run([str(root / "venv" / "bin" / "python"), "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider",
                           "--continue-on-collection-errors", "tests"], cwd=root, capture_output=True, text=True,
                          timeout=timeout, env={**os.environ, "COLUMNS": "400"})
    failures = {}
    for line in proc.stdout.splitlines():
        m = _FAILED.match(line.strip())
        if m:
            failures[m.group(2)] = (m.group(3) or m.group(1))[:300]
    return {"ok": proc.returncode == 0, "failures": failures, "tail": proc.stdout[-3000:]}


# The test that the generated reference is current: the same check as `docs()`. While the reference is stale, its
# `docs_stale` incident owns the problem (regenerated mechanically, or deferred over someone's work in progress);
# a second, test_failure incident sent the repair agent onto files it must not touch (2026-11-25, incident 691).
REFERENCE_TEST = "tests/test_documentation.py::test_generated_reference_is_current_without_private_data_or_a_db_call"


def tests(root=None, skip: frozenset[str] = frozenset()) -> list[dict]:
    """Failing tests, except those whose test file is itself someone's uncommitted work (still being written) and
    those in `skip` (followed by another incident)."""
    root = root or paths.ROOT
    res = run_tests(root)
    busy = dirty_paths(root)
    return [{"key": f"test:{node}", "kind": "test_failure", "subject": node, "detail": {"reason": why}}
            for node, why in res["failures"].items() if node.split("::")[0] not in busy and node not in skip]


def docs_check() -> dict:
    """`walter-router docs --check`: the generated reference against code and schema. {} when the installed version
    has no generated reference."""
    proc = subprocess.run(["walter-router", "docs", "--check"], capture_output=True, text=True, timeout=600)
    if "invalid choice" in proc.stderr:
        return {}
    try:
        return json.loads(proc.stdout)
    except ValueError:
        return {"ok": False, "error": (proc.stderr or proc.stdout)[-500:]}


def docs() -> list[dict]:
    out = docs_check()
    if not out or out.get("ok"):
        return []
    return [{"key": "docs", "kind": "docs_stale", "subject": "docs/reference",
             "detail": {"stale": out.get("stale") or [], "error": out.get("error")}}]


PADLOCK_MARGIN = 0.5   # composite points: below, two models are tied and the one in use stays


def padlocks(conn) -> list[dict]:
    """Invariant of the open padlocks (owner 2026-11-16/20): the model in use is the best callable one of its
    ranking. Checked on the ranking itself, never on the proposals that should have produced it — on 2026-11-21 a
    stale proposal put medical on its #3 and the #1 could not come back; nothing noticed until the owner asked."""
    out = []
    for p in conn.execute("""select p.task, p.role, p.pinned_model_id, d.doc from models.preferences p
                             join models.latest_dossiers d using (task)
                             where not p.locked and p.pinned_model_id is not null and p.task <> 'general'"""):
        ranking = [r for r in ((p["doc"] or {}).get("ranking") or []) if r.get("composite") is not None]
        best = next((r for r in ranking if r.get("callable")), None)
        mine = next((r for r in ranking if r["model_id"] == p["pinned_model_id"]), None)
        if not best or best["model_id"] == p["pinned_model_id"]:
            continue
        # not measured on the reference ≠ worse (owner 2026-11-21: Design Arena can lag behind the latest releases;
        # svg left Fable 5.2, absent from its board, for GPT-6 Astra): the model in use stays until it is measured
        if mine is not None and best["composite"] > mine["composite"] + PADLOCK_MARGIN:
            out.append({"key": f'padlock:{p["task"]}:{p["role"]}', "kind": "padlock_drift", "subject": p["task"],
                        "detail": {"role": p["role"], "in_use": p["pinned_model_id"],
                                   "in_use_score": mine and mine["composite"], "in_use_rank": mine and mine["rank"],
                                   "best": best["model_id"], "best_score": best["composite"], "best_rank": best["rank"]}})
    return out


CACHE_MIN_STEPS = 20       # consecutive calls judged together: below, no opinion
CACHE_MIN_REREAD = 0.6     # healthy ≈ 0.95 (20–23/11); broken 24/11 → 18/12: 0.2–0.4


def _gateway_started() -> str:
    """When walter-llm last started (UTC ISO), "" when unknown: only the code in service is judged."""
    out = subprocess.run(["systemctl", "show", "walter-llm", "-p", "ActiveEnterTimestamp", "--value", "--timestamp=unix"],
                         capture_output=True, text=True, timeout=20).stdout.strip().removeprefix("@")
    return datetime.fromtimestamp(int(out), timezone.utc).isoformat() if out.isdigit() else ""


def claude_cache(journal=None, since: str | None = None) -> list[dict]:
    """Does each step of a Claude conversation read the previous one from the prompt cache? Nothing fails when it does
    not, only the quota goes 3 to 5 times faster: unseen for 24 days (2026-11-24 → 12-18). Judged on the walter-llm
    journal: consecutive calls of one run on one account, under 5 min apart (the cache's life)."""
    since = _gateway_started() if since is None else since
    last, steps, due, read = {}, 0, 0, 0
    try:
        lines = open(journal or instance.gateway_journal(), encoding="utf-8")
    except OSError:
        return []
    with lines:
        for line in lines:
            if '"claude-' not in line or '"cached"' not in line:
                continue
            try:
                r = json.loads(line)
                at = datetime.fromisoformat(r["at"])
            except (ValueError, KeyError):
                continue
            u = r.get("usage") or {}
            if not r.get("ok") or r["at"] < since or not r.get("run_id") or not (r.get("needs") or {}).get("tools"):
                continue
            key = (r["run_id"], r.get("provider"), r.get("account"), r.get("model"))
            before, size = last.get(key), u.get("in") or 0
            last[key] = (at, size)
            if before and (at - before[0]).total_seconds() < 300 and size >= before[1] >= 4000:
                steps, due, read = steps + 1, due + before[1], read + min(u.get("cached") or 0, before[1])
    if steps < CACHE_MIN_STEPS or read >= CACHE_MIN_REREAD * due:
        return []
    return [{"key": "claude_cache", "kind": "cache_drop", "subject": "walter-llm",
             "detail": {"steps": steps, "reread_percent": round(100 * read / due), "expected_percent": 95, "since": since,
                        "reason": "les étapes d'une conversation Claude ne relisent plus la précédente dans le cache "
                                  "(marqueur du dernier message absent du corps envoyé, ou début de la requête qui "
                                  "change à chaque étape)"}}]


def cache_gaps(conn) -> list[dict]:
    """A model whose conversations re-read much less than its card says (docs/PLAN.md 2.4). Claude has its own finer
    check above. The card is never corrected silently: either the payload or the card is wrong, someone must look."""
    from walter_router.analysis import real_usage
    return [{"key": f'cache:{g["model_id"]}@{g["provider"]}', "kind": "cache_drop", "subject": f'{g["model_id"]}@{g["provider"]}',
             "detail": {**g, "reason": "les conversations relisent bien moins de cache que la fiche du modèle ne l'annonce : "
                                       "demande mal construite, ou fiche à corriger (config/model_cards.json)"}}
            for g in real_usage.cache_gaps(conn, since=_gateway_started()) if g["conflict"] and g["provider"] != "claude-pro"]


def dated_tiers() -> list[dict]:
    """A planned tier change that can never happen (owner's dated tiers, 2026-12-22): the tier silently stays."""
    from walter_router.analysis import knowledge
    return [{"key": f'dated_tier:{d["tier"]}', "kind": "dated_tier", "subject": d["tier"],
             "detail": {**d, "reason": "changement de palier prévu mais date ou modèle illisible : le palier actuel reste"}}
            for d in knowledge.unreadable_dates()]


def detect(conn, with_tests: bool = True) -> list[dict]:
    stale_docs = docs()
    found = sources(conn)
    found += boards(conn, {p["subject"] for p in found})
    found += cycle(conn) + providers(conn) + credits(conn) + padlocks(conn) + claude_cache() + dated_tiers() \
        + cache_gaps(conn) + stale_docs
    return found + (tests(skip=frozenset({REFERENCE_TEST}) if stale_docs else frozenset()) if with_tests else [])
