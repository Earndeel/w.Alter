"""Ask the questions, judge, record. One call per question (a tool question loops on an in-memory folder).

Calls go through the gateway's test channel (`walter-llm call`): subscriptions keep production's reserve, paid routes
the test budget. A refusal or an outage is `answered = false`, never a wrong answer."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from walter_router import instance
from walter_router.benchmark import graders

ITEMS = "benchmark_items.json"      # private: the instance's own file, never shipped with the software
MAX_STEPS = 10
TIMEOUT_S = 240
WORKERS = 4
TOOLS = [{"type": "function", "function": {"name": n, "description": d, "parameters": {
            "type": "object", "properties": p, "required": list(p)}}} for n, d, p in (
    ("list_files", "Liste les fichiers du dossier.", {}),
    ("read_file", "Lit un fichier.", {"path": {"type": "string"}}),
    ("search", "Cherche un texte exact dans tous les fichiers ; rend fichier et ligne.", {"text": {"type": "string"}}))]


def load(suite: str) -> list[dict]:
    """`sentinel` = the first level only; `selection` = every question."""
    path = instance.config_path(ITEMS)
    if not path.exists():
        raise FileNotFoundError(f"{ITEMS}: no question file in this instance")
    items = json.loads(path.read_text())["items"]
    return [q for q in items if suite == "selection" or q.get("sentinel")]


def digest(q: dict) -> str:
    """Fingerprint of what is asked and how it is judged (not of the suite it belongs to)."""
    q = {k: v for k, v in q.items() if k not in ("sentinel", "hard")}
    return hashlib.sha256(json.dumps(q, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def call(route: dict, messages: list, tools: list | None = None) -> dict:
    spec = {"route": route, "messages": messages, "timeout": TIMEOUT_S, **({"tools": tools} if tools else {})}
    try:
        p = subprocess.run(["walter-llm", "call"], input=json.dumps(spec), capture_output=True, text=True,
                           timeout=TIMEOUT_S + 60, env={**os.environ, "WALTER_RUN_CHANNEL": "test"})
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, ValueError, IndexError) as exc:
        return {"ok": False, "error": type(exc).__name__}


def tool_result(files: dict, name: str, args: dict) -> str:
    if name == "list_files":
        return "\n".join(sorted(files))
    if name == "read_file":
        return files.get(args.get("path"), "fichier introuvable")
    if name == "search" and args.get("text"):
        hits = [f"{p}:{i}: {line}" for p, body in sorted(files.items()) for i, line in enumerate(body.splitlines(), 1)
                if args["text"].lower() in line.lower()]
        return "\n".join(hits[:20]) or "aucun résultat"
    return "appel invalide"


def ask(route: dict, q: dict, caller=call) -> dict:
    """{answered, passed, detail, steps, seconds, input_tokens, cached_tokens, output_tokens}"""
    messages = [{"role": "user", "content": q["prompt"]}]
    total = {"in": 0, "cached": 0, "out": 0}
    began, text = time.monotonic(), None
    out = {"answered": False, "passed": None, "detail": "", "steps": 0}
    for _ in range(MAX_STEPS if q.get("files") else 1):
        r = caller(route, messages, TOOLS if q.get("files") else None)
        out["steps"] += 1
        for k in total:
            total[k] += int((r.get("usage") or {}).get(k) or 0)
        if not r.get("ok"):
            out["detail"] = str(r.get("detail") or r.get("error"))[:120]
            break
        message = r["message"]
        if not message.get("tool_calls"):
            text = message.get("content") or ""
            break
        messages.append(message)
        for c in message["tool_calls"]:
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except ValueError:
                args = {}
            messages.append({"role": "tool", "tool_call_id": c["id"],
                             "content": tool_result(q["files"], c["function"]["name"], args)})
    else:
        out.update(answered=True, passed=False, detail="too many steps")
    if text is not None:
        out["answered"] = True
        out["passed"], out["detail"] = graders.judge(q, text)
    out.update(seconds=round(time.monotonic() - began, 1), input_tokens=total["in"], cached_tokens=total["cached"],
               output_tokens=total["out"])
    return out


def resolve(model_id: str, provider: str, reasoning: str) -> dict:
    """The gateway route of a model on one subscription; the account with the most weekly quota left."""
    from walter_router.analysis import included
    conf = included._gateway().get(included.SETTINGS.get(provider, "")) or {}
    known = model_id
    if model_id in {included.split(m)[0] for m in conf.get("candidate_models") or []}:
        known = included.split(conf["verified_models"][0])[0]   # not offered yet: its account is read on a listed model
    p = subprocess.run(["walter-router", "route", "-", "--model", known, "--provider", provider],
                       capture_output=True, text=True, timeout=120)
    routes = [r for r in json.loads(p.stdout).get("execution") or [] if r["provider"] == provider]
    if not routes:
        raise ValueError(f"{model_id}: no route on {provider}")
    r = min(routes, key=lambda x: float((x.get("subscription") or {}).get("quota_used_percent") or 0))
    return {"provider": provider, "model": model_id if known != model_id else r["model"], "reasoning": reasoning,
            **({"account": r["account"]} if r.get("account") else {})}


def route_of(target: str) -> tuple[str, dict]:
    """« model_id/reasoning@provider » -> (model_id, its gateway route)."""
    m = re.fullmatch(r"([\w.\-]+)/([\w\-]+)@([\w\-]+)", target)
    if not m:
        raise ValueError(f"{target}: expected model/reasoning@provider")
    return m[1], resolve(m[1], m[3], m[2])


def already_judged(conn, targets: list[str]) -> dict[str, float]:
    """The targets whose level Artificial Analysis publishes: asking again would spend quota for the same answer (owner,
    2026-12-22). Of two close ones, the one that gives the most tasks is taken, without a test."""
    from walter_router.analysis import select as sel
    known = {f'{r["model_id"]}/{r["variant"]}': float(r["score"]) for r in conn.execute(
        """select model_id, variant, score from models.benchmarks
           where snapshot_id = %s and benchmark = 'aa_intelligence' and score is not null""", (sel.latest_snapshots(conn)["aa"],))}
    return {t: known[t.split("@")[0]] for t in targets if t.split("@")[0] in known}


def record(conn, batch: str, suite: str, item_id: str, item_hash: str, family: str, model_id: str, route: dict, r: dict) -> None:
    conn.execute("""insert into models.bench_runs (batch, suite, item_id, item_hash, family, provider, model_id, reasoning,
                    answered, passed, detail, steps, seconds, input_tokens, cached_tokens, output_tokens)
                    values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                 (batch, suite, item_id, item_hash, family, route["provider"], model_id, route["reasoning"],
                  r["answered"], r["passed"], r["detail"], r["steps"], r["seconds"], r["input_tokens"],
                  r["cached_tokens"], r["output_tokens"]))


def run(conn, targets: list[str], suite: str = "sentinel", only: list[str] | None = None) -> dict:
    """targets: « model_id/reasoning@provider »."""
    items = [q for q in load(suite) if not only or q["id"] in only]
    jobs = []
    for t in targets:
        model_id, route = route_of(t)
        jobs += [(t, model_id, route, q) for q in items]
    batch = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    summary: dict = {}
    pool = ThreadPoolExecutor(WORKERS)
    asked = {pool.submit(ask, j[2], j[3]): j for j in jobs}
    for done in as_completed(asked):   # recorded one by one: an interrupted run keeps what it already paid for
        (target, model_id, route, q), r = asked[done], done.result()
        record(conn, batch, suite, q["id"], digest(q), q["family"], model_id, route, r)
        conn.commit()
        s = summary.setdefault(target, {"passed": 0, "answered": 0, "asked": 0, "output_tokens": 0, "input_tokens": 0,
                                        "seconds": 0.0, "missed": []})
        s["asked"] += 1
        s["answered"] += r["answered"]
        s["passed"] += bool(r["passed"])
        s["output_tokens"] += r["output_tokens"]
        s["input_tokens"] += r["input_tokens"]
        s["seconds"] = round(s["seconds"] + r["seconds"], 1)
        if not r["passed"]:
            s["missed"].append(f'{q["id"]}: {r["detail"]}' if r["answered"] else f'{q["id"]}: NOT ASKED ({r["detail"]})')
    pool.shutdown()
    return {"batch": batch, "suite": suite, "questions": len(items), "results": summary}


def drops(conn, min_missed: int = 2) -> list[dict]:
    """Models whose latest sentinel misses at least `min_missed` questions they passed before (same question, same
    hash). One miss can be chance: the caller replays before saying anything."""
    rows = conn.execute("""
        with last as (select provider, model_id, reasoning, max(batch) batch from models.bench_runs
                      where suite = 'sentinel' group by 1, 2, 3)
        select r.provider, r.model_id, r.reasoning, r.batch, array_agg(r.item_id order by r.item_id) items
        from models.bench_runs r join last using (provider, model_id, reasoning, batch)
        where r.answered and not r.passed and exists (
          select 1 from models.bench_runs b where (b.provider, b.model_id, b.reasoning, b.item_id, b.item_hash)
            = (r.provider, r.model_id, r.reasoning, r.item_id, r.item_hash) and b.passed and b.batch < r.batch)
        group by 1, 2, 3, 4 having count(*) >= %s""", (min_missed,)).fetchall()
    return [dict(r) for r in rows]


def scores(conn, days: int = 60) -> dict:
    """(provider, model_id, reasoning) -> {passed, answered, share} over the current questions."""
    current = [digest(q) for q in load("selection")]
    return {(r["provider"], r["model_id"], r["reasoning"]):
            {"passed": r["passed"], "answered": r["answered"], "share": r["passed"] / r["answered"]}
            for r in conn.execute("""select provider, model_id, reasoning, count(*) filter (where passed) passed,
                count(*) answered from models.bench_runs where answered and item_hash = any(%s)
                and at > now() - make_interval(days => %s) group by 1, 2, 3""", (current, days))}
