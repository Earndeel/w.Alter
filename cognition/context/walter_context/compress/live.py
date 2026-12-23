"""Inside the live turn: which results already worked on could be reduced, and would it pay (OBSERVATION ONLY).

Monsieur, 06/12/2026: « la compression doit être adaptative et optimiser la consommation réelle de l'ensemble du
tour : taille des résultats, pertinence restante, avancement de la mission, probabilité de devoir les relire,
conséquences sur le cache ; conserver conclusions, raisonnements, décisions, références et preuves ; les originaux
restent accessibles ». Nothing here changes a payload: the host logs what this module answers, and the realised
outcome (steps that really followed, results really re-read) is measured afterwards from the journal.

The existing compression is reused as it is: a reduced result is what `digest.result` makes of it in the compact
zone (status, size, an excerpt and `context_recover ref=` to the original); the cut only moves forward and is
priced with the model profile's cache costs, like `policy.price`; the last `projection.live_keep_steps` steps stay
verbatim, as in the emergency `live` move; a cut must remove at least `policy.min_gain_tokens`. Assistant text
(conclusions, reasoning, decisions) and the owner's words are never candidates. Stdlib only, no model call.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from .. import cards
from ..config import DEFAULT_PATH, Config, load
from .digest import result as digest_result

_MARK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-./:@#]{5,}")


def settings(path: str | Path | None = None) -> dict:
    """[live] of config/walter-context.toml."""
    raw = tomllib.loads(Path(path or DEFAULT_PATH).read_text()).get("live") or {}
    return {"observe": bool(raw.get("observe", False)), "from_step": int(raw.get("from_step", 3)),
            "evidence_tools": set(raw.get("evidence_tools") or []),
            "reread_base": float(raw.get("reread_base", 0.15)), "reread_latest": float(raw.get("reread_latest", 0.35)),
            "reread_evidence": float(raw.get("reread_evidence", 0.25)), "reread_decay": float(raw.get("reread_decay", 0.05)),
            "reread_floor": float(raw.get("reread_floor", 0.05)), "keep_if_reread": float(raw.get("keep_if_reread", 0.5)),
            "max_listed": int(raw.get("max_listed", 12)), "expected_left": float(raw.get("expected_left", 2.5))}


def _text(m: dict) -> str:
    c = m.get("content")
    if isinstance(c, list):
        return " ".join(p.get("text", "") for p in c if isinstance(p, dict))
    return c if isinstance(c, str) else ""


def _marks(text: str, limit: int = 300) -> set[str]:
    """Distinctive strings of a result (ids, numbers, paths, URLs, long names): what a later step would carry if
    it used this result."""
    out = []
    for w in _MARK.findall(text):
        if any(ch.isdigit() for ch in w) or "/" in w or len(w) >= 12:
            out.append(w.strip(".:,"))
            if len(out) >= limit:
                break
    return set(out)


def observe(messages: list[dict], *, model: str = "", step: int = 0, max_steps: int = 0, prefix_tokens: int = 0,
            ratio: float = 0.25, idle_s: float | None = None, cfg: Config | None = None, live: dict | None = None,
            route: str | None = None) -> dict:
    """`messages` = the live turn as the next call sends it (OpenAI shape, from the owner's request on);
    `prefix_tokens` = what precedes it (system, record, earlier turns); `ratio` = the host's tokens per character;
    `idle_s` = seconds since the previous model call ended (past the profile's cache TTL the cache is cold: the next
    call re-sends everything anyway, and a cut costs no rewrite)."""
    cfg = cfg or load()
    live = live or settings()
    base = {"version": 1, "engine": "walter-context", "mode": "live_observe", "step": step}
    if not live["observe"]:
        return {**base, "skipped": "off"}
    if step < live["from_step"]:
        return {**base, "skipped": "early"}
    p, base["card"], _ = cards.profile_for(cfg, model, route=route)      # inside a turn: the route that just answered
    tok = lambda chars: int(chars * ratio)                                              # noqa: E731
    names, steps_at, calls = {}, [], []
    n_step = 0
    for i, m in enumerate(messages):
        if m.get("role") == "assistant":
            n_step += 1
            for c in m.get("tool_calls") or []:
                f = c.get("function") or {}
                names[c.get("id")] = f.get("name") or ""
                calls.append((f.get("name"), f.get("arguments")))
        steps_at.append(n_step)
    said = {steps_at[i]: _text(m) + " " + " ".join(json.dumps(c.get("function") or {}, ensure_ascii=False)
                                                  for c in m.get("tool_calls") or [])
            for i, m in enumerate(messages) if m.get("role") == "assistant"}   # step → what the assistant wrote and asked
    keep_from = max(1, n_step - cfg.projection.live_keep_steps + 1)
    total = prefix_tokens + tok(sum(len(json.dumps(m, ensure_ascii=False)) for m in messages))
    progress = min(1.0, step / max_steps) if max_steps else None
    # calls still to come, this one included: measured, not assumed (1 589 turns, 06/12: about 2.5 whatever the step)
    left = max(1.0, min(live["expected_left"], (max_steps - step + 1) if max_steps else live["expected_left"]))
    cold = idle_s is not None and idle_s > p.cache_ttl_s
    results, pos_tokens = [], prefix_tokens
    for i, m in enumerate(messages):
        size = tok(len(json.dumps(m, ensure_ascii=False)))
        if m.get("role") == "tool":
            out = _text(m)
            tool = names.get(m.get("tool_call_id"), "")
            short = tool.removeprefix("mcp__walter__")
            at = steps_at[i]
            marks = _marks(out)
            carried = [k for k in range(at + 1, n_step + 1) if any(w in said.get(k, "") for w in marks)]
            used = len(carried)                         # later steps that carried its ids, paths or numbers
            in_latest = n_step in carried
            evidence = short in live["evidence_tools"]
            since = n_step - max(carried or [at])       # steps since it was produced or last carried
            reread = live["reread_base"] + (live["reread_latest"] if in_latest else 0) + \
                (live["reread_evidence"] if evidence else 0) - live["reread_decay"] * max(0, since - 1)
            reread = round(min(0.95, max(live["reread_floor"], reread)), 2)
            reduced = tok(len(digest_result(short, out, m.get("tool_call_id") or "", cfg.projection)))
            why = ("recent" if at >= keep_from else "small" if len(out) <= cfg.projection.tool_keep_chars else
                   "likely re-read" if reread >= live["keep_if_reread"] else "")
            results.append({"i": i, "pos": pos_tokens, "ref": m.get("tool_call_id"), "tool": short, "step": at,
                             "tokens": tok(len(out)), "reduced": reduced, "carried_by_steps": used, "in_latest": in_latest,
                             "evidence": evidence, "reread": reread, "keep": why or None})
        pos_tokens += size
    # forward-only: the earliest reduced result is where the provider cache breaks; everything after is re-sent once
    first_call = (lambda pos, rest: (pos + rest) * p.write_cost) if cold else \
        (lambda pos, rest: pos * p.cached_cost + rest * p.write_cost)                    # noqa: E731
    options = [{"cut": None, "reduce": 0, "saved": 0, "rewrite": 0,
                "cost": round(first_call(total, 0) + (left - 1) * total * p.cached_cost)}]
    cand = [r for r in results if not r["keep"] and r["tokens"] > r["reduced"]]
    for k, first in enumerate(cand):
        chosen = cand[k:]
        saved = sum(r["tokens"] - r["reduced"] for r in chosen)
        rewrite = total - first["pos"] - saved
        regret = sum(r["reread"] * (r["tokens"] * p.write_cost + total * p.cached_cost) for r in chosen)
        cost = first_call(first["pos"], rewrite) + (left - 1) * (total - saved) * p.cached_cost + regret
        options.append({"cut": first["ref"], "reduce": len(chosen), "saved": saved, "rewrite": rewrite,
                        "regret": round(regret), "cost": round(cost)})
    best = min(options, key=lambda o: o["cost"])
    would = best["cut"] is not None and best["saved"] >= cfg.policy.min_gain_tokens
    calls_seen = [json.dumps(c, sort_keys=True, ensure_ascii=False) for c in calls]
    return {**base, "steps_live": n_step, "progress": progress, "expected_left": left, "cache": "cold" if cold else
            "warm" if idle_s is not None else "unknown", "payload_tokens": total,
            "live_tokens": total - prefix_tokens, "results": len(results),
            "results_tokens": sum(r["tokens"] for r in results),
            "kept": {k: sum(1 for r in results if r["keep"] == k) for k in ("recent", "small", "likely re-read")},
            "assistant_tokens": tok(sum(len(json.dumps(m, ensure_ascii=False)) for m in messages
                                        if m.get("role") == "assistant")),
            "nocut": options[0], "best": best, "would_cut": would,
            "gain": options[0]["cost"] - best["cost"] if would else 0,
            "exact_repeats": len(calls_seen) - len(set(calls_seen)),
            "candidates": [{k: r[k] for k in ("ref", "tool", "step", "tokens", "reduced", "carried_by_steps", "in_latest",
                                              "evidence", "reread", "keep")} for r in results][-live["max_listed"]:]}
