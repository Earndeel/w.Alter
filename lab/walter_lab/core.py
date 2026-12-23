"""walter-lab — does a variant do better than what runs today? Measured on the shared bench, never by opinion.

Owner decisions (2026-10-27/28): Lab looks for better ways even when a module works; Guardian keeps a module working;
Curator organises skills — no overlap. An experiment can conclude that nothing should change. Lab never applies a
change: it records a proposal with its evidence; the module's owner (or the owner of the instance) decides. Experiments run on the
same end-to-end scenarios as the bench (walter-scenario), with each variant expressed as environment switches the
modules already honour (WALTER_RUN_CONTEXT, WALTER_RUN_TOOLS, …). External code found by a scout is untrusted and
must use the separate sandbox interface and an approved, sanitised source tree; host scenarios keep their host permissions.

Scope and pause (owner decision, 2026-10-29): Lab is transverse R&D only; each module keeps its own research, refresh,
learning and guardian. Until production, Lab is **paused**: no experiment starts on Lab's own initiative. `run`
refuses unless the owner asked explicitly (`requested_by="owner"` and a reason, recorded in the report). The shared
bench (walter-scenario, `walter matrix`), the sandbox, history and reports stay available. Mode: `lab.toml`
(`@instance/config/lab/lab.toml`, else the module default `config/lab.toml`).

Experiment v1 (experiments/<name>.yaml):
  name, hypothesis, scenario (a walter-scenario name), repeats,
  variants: {<id>: {env: {VAR: value}, note}}            the first variant is the current behaviour (baseline)
  metrics: [ok, task_seconds, model_calls, tool_calls, …]  keys of walter-scenario's report metrics, plus ok
  decision: {prefer: <variant>, if: ["ok_rate >= baseline", "median model_calls <= baseline", …]}
"""
from __future__ import annotations

import json
import hashlib
import os
import statistics
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import tomllib
import yaml

MODULE = Path(__file__).resolve().parent.parent
MODES = ("paused", "active")


class LabPaused(RuntimeError):
    pass


def instance_root() -> Path:
    root = os.environ.get("WALTER_INSTANCE")
    if not root:
        try:
            root = Path("/etc/walter/instance").read_text().strip()
        except OSError:
            root = str(MODULE)
    return Path(root)


def mode() -> dict:
    """The Lab mode: the instance's lab.toml, else the module default. An unreadable or unknown value is `paused`."""
    for src in (instance_root() / "config" / "lab" / "lab.toml", MODULE / "config" / "lab.toml"):
        if src.is_file():
            try:
                cfg = tomllib.loads(src.read_text())
            except (OSError, ValueError):
                return {"mode": "paused", "source": str(src), "error": "unreadable"}
            value = cfg.get("mode")
            return {"mode": value if value in MODES else "paused", "since": cfg.get("since"), "reason": cfg.get("reason"),
                    "source": str(src)}
    return {"mode": "paused", "source": None}


def load(name: str) -> dict:
    p = Path(name) if Path(name).exists() else MODULE / "experiments" / f"{name}.yaml"
    exp = yaml.safe_load(p.read_text())
    for k in ("name", "hypothesis", "scenario", "variants"):
        if not exp.get(k):
            raise ValueError(f"experiment lacks {k}")
    return exp


def run_scenario(scenario: str, env: dict, variant: str, timeout: int = 1800) -> dict:
    e = {**os.environ, **{k: str(v) for k, v in (env or {}).items()}, "WALTER_LAB_VARIANT": variant}
    try:
        out = subprocess.run(["walter-scenario", "run", scenario, "--json"], capture_output=True, text=True,
                             timeout=timeout, env=e)
        rep = json.loads(out.stdout[out.stdout.find("{"):])
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}", "metrics": {}}
    return {"ok": rep.get("ok"), "run_id": rep.get("run_id"), "metrics": rep.get("metrics") or {},
            "failed": [a["detail"] for a in rep.get("assertions") or [] if not a.get("ok")]}


def summarise(results: list[dict], metrics: list[str]) -> dict:
    out = {}
    for variant in dict.fromkeys(r["variant"] for r in results):
        rs = [r for r in results if r["variant"] == variant]
        s = {"n": len(rs), "ok_rate": round(sum(1 for r in rs if r["ok"]) / len(rs), 2)}
        for m in metrics:
            if m == "ok":
                continue
            # a scenario that measures (answers_correct…) fails its own strict assertions without being broken:
            # its measures count whenever they exist
            vals = [r["metrics"].get(m) for r in rs if r["metrics"].get(m) is not None]
            s[f"median {m}"] = statistics.median(vals) if vals else None
        out[variant] = s
    return out


def decide(exp: dict, summary: dict) -> dict:
    """The rule written before the runs, evaluated mechanically: `<stat> <op> (baseline | <number>)`."""
    rule = exp.get("decision") or {}
    variants = list(exp["variants"])
    base, cand = variants[0], rule.get("prefer") or (variants[1] if len(variants) > 1 else variants[0])
    ops = {"<=": lambda x, y: x <= y, ">=": lambda x, y: x >= y, "<": lambda x, y: x < y, ">": lambda x, y: x > y}
    checks = []
    for cond in rule.get("if") or []:
        stat, op, rhs = cond.rsplit(" ", 2)
        if op not in ops:
            raise ValueError(f"unsupported operator {op!r} in decision condition {cond!r}")
        a = summary.get(cand, {}).get(stat)
        if rhs == "baseline":
            b = summary.get(base, {}).get(stat)
            rhs_key = base
        else:
            try:
                b = float(rhs)
            except ValueError as exc:
                raise ValueError(f"decision RHS must be 'baseline' or a number, got {rhs!r} in {cond!r}") from exc
            rhs_key = "threshold"
        ok = a is not None and b is not None and ops[op](a, b)
        checks.append({"condition": cond, cand: a, rhs_key: b, "holds": ok})
    holds = bool(checks) and all(c["holds"] for c in checks)
    return {"baseline": base, "candidate": cand, "checks": checks,
            "proposal": f"adopter {cand}" if holds and cand != base else f"ne rien changer (garder {base})",
            "applied": False, "note": "Lab propose ; le propriétaire du module ou de l'instance décide."}


def run(name: str, repeats: int | None = None, *, requested_by: str | None = None, reason: str | None = None) -> dict:
    state = mode()
    request = {"mode": state["mode"], "requested_by": requested_by, "reason": (reason or "").strip() or None}
    if state["mode"] != "active" and not (requested_by == "owner" and request["reason"]):
        raise LabPaused("Lab is paused until production (owner decision 2026-10-29): an experiment runs only on the "
                        "owner's explicit request (--requested-by owner --reason ...). The bench (walter-scenario) stays available.")
    exp = load(name)
    protocol = {"schema_version": 2, "scenario": exp["scenario"], "metrics": exp.get("metrics") or ["ok"],
                "decision": exp.get("decision") or {}, "variant_order": list(exp["variants"]),
                "variant_env_keys": {key: sorted((value.get("env") or {})) for key, value in exp["variants"].items()},
                "order": "interleaved",
                "experiment_sha256": hashlib.sha256(json.dumps(exp, sort_keys=True, default=str).encode()).hexdigest(),
                "implementation_sha256": hashlib.sha256(b"".join(
                    p.name.encode() + b"\0" + p.read_bytes() for p in sorted((MODULE / "walter_lab").glob("*.py")))).hexdigest()}
    n = int(repeats or exp.get("repeats") or 3)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_name = "".join(c if c.isalnum() or c in "-_." else "_" for c in str(exp["name"])).strip(".") or "experiment"
    out_dir = instance_root() / "state" / "lab" / safe_name
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{stamp}.json"
    results = []
    for i in range(n):                               # interleaved, so drift (load, provider) hits every variant
        for vid, v in exp["variants"].items():
            r = run_scenario(exp["scenario"], v.get("env") or {}, vid)
            results.append({"variant": vid, "repeat": i + 1, **r})
            path.write_text(json.dumps({"experiment": exp["name"], "request": request, "protocol": protocol, "at": stamp, "results": results}, ensure_ascii=False,
                                       indent=1, default=str))
    summary = summarise(results, exp.get("metrics") or ["ok"])
    report = {"experiment": exp["name"], "hypothesis": exp["hypothesis"], "at": stamp, "repeats": n,
              "request": request, "protocol": protocol, "summary": summary, "decision": decide(exp, summary), "results": results}
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    report["file"] = str(path)
    return report


def history(name: str) -> list[dict]:
    d = instance_root() / "state" / "lab" / name
    out = []
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        r = json.loads(p.read_text())
        out.append({"at": r.get("at"), "summary": r.get("summary"), "decision": (r.get("decision") or {}).get("proposal")})
    return out
