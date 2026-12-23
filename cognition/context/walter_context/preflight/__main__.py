"""walter-context-preflight: one request (JSON on stdin) → one ContextPlan (JSON on stdout).

    {"turn_id": "...", "message": "...", "previous": {"message", "answer", "age_s", "thread_id"},
     "candidates": [{"id", "title", ...}], "privacy_class": "cloud_allowed", "default_thread": "session:<id>",
     "runtime": "claude_code", "session_id": "...", "attachments": [{"type": "image"|"audio", "path": "..."}]}

--shadow: the plan is only recorded (instance state, context/shadow/preflight-<day>.jsonl, private), nothing is
printed for injection. Used by the hook while lot 4 is in shadow mode. Fail-open: exit 0, a line in the record.
--refresh-router: refresh the cached Walter Router answers (task families, decision chain) and exit.
--report [--days N]: what the recorded plans say (walter_context.shadow), degraded plans counted apart; read-only.

A request without `previous` but with a session (the engine's native intake) gets the session's last owner/assistant
exchange from walter_logs (Walter Memory's logs API, cloud-safe, bounded, [preflight] previous_*), so short replies,
the plan floor and the intent are judged in their conversation. A degraded plan (decision failure, SOCLE A2) is
recorded with `decision.degraded`, announced on the Walter bus (`context.degraded`) and returned with `degraded: true`.
--serve: the warm service (walter_context.preflight.service, 127.0.0.1:8897) the bin script tries first.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from concurrent.futures import TimeoutError as FutureTimeout
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import SETTINGS, WORK_MIN, Exchange, Request, degraded_plan, refresh_router, run


_STATE: list[Path | None] = []


def _instance_state() -> Path | None:
    if not _STATE:                                        # once per process: the service records many plans
        try:
            root = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True,
                                  timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return None
        _STATE.append(Path(root) / "state" / "context" / "shadow" if root else None)
    return _STATE[0]


def _record(row: dict) -> None:
    folder = _instance_state()
    if folder is None:
        return
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    path = folder / f"preflight-{datetime.now(timezone.utc):%Y-%m-%d}.jsonl"
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def session_key(d: dict) -> str | None:
    """The walter_logs / Walter Memory key of the caller's session (Claude Code: claude_code/vm/<id>)."""
    sid, runtime = d.get("session_id"), d.get("runtime")
    if not sid or not runtime:
        return None
    return sid if "/" in sid else f"{runtime}/vm/{sid}"


# The candidate subjects are read before the decision, which has only what they leave of the caller's wait. Bounded
# (04/12: under swap and I/O pressure they took 3.7 s and 2.6 s of a 4.5 s budget, the decision then had 0.8 s and
# 1.9 s and two plans were degraded); late, the plan is decided without them — the message and the visible exchange.
SUBJECTS_TIMEOUT_S = 1.5


def subjects(d: dict) -> tuple[list[dict], str | None, float | None]:
    """Candidate subjects from Walter Memory's views (local embeddings, warm in the service): (cards, waiting, age)."""
    try:
        from walter_memory import views
        r = views.subject_candidates(str(d.get("message") or "")[:4000], session_key(d))
        return r["candidates"], r["waiting"], r["waiting_age_s"]
    except Exception:  # noqa: BLE001 — no views: the preflight still runs, on the session alone
        return [], None, None


# A machine turn (a sub-agent's mission, a delegated sub-task) is bounded work: one text tier below what the same
# words would get from the owner, never under L1 (2026-11-10: three L2 sub-agents of one V1 turn made 84 Opus calls).
SUBTASK_TIER = {"L3": "L2", "L2": "L1"}


def requested(plan: dict, message: str, channel: str | None = None) -> dict:
    """What this turn asks of Walter Router (lot 2, 2026-11-07): read by the model gateway from the run. A rule's
    answer travels with the hash of the owner's message it answers, so it is only ever returned for that message."""
    profile = plan.get("model_profile") or {}
    level = profile.get("level")
    if channel == "machine":
        level = SUBTASK_TIER.get(level, level)
    out = {"task": profile.get("task"), "level": level, "require": profile.get("require") or None,
           "fast_path": plan.get("fast_path")}
    if (plan.get("decision") or {}).get("degraded"):
        out["degraded"] = True          # Run Plane: needs `degraded` in walter_memory.runs.REQUESTED_KEYS to be kept
    work = (plan.get("decision") or {}).get("work")
    if isinstance(work, (int, float)) and not isinstance(work, bool):
        out["work"] = work >= WORK_MIN  # the Run Plane opens a durable task on it (walter_memory.runs.actionable)
    resume = (plan.get("decision") or {}).get("resume")
    if isinstance(resume, (int, float)) and not isinstance(resume, bool) and resume >= WORK_MIN:
        out["resume"] = True            # the Run Plane carries on the thread's open or suspended task, whatever the act
    if plan.get("answer"):
        out.update(answer=plan["answer"], message_sha=hashlib.sha256(message.strip().encode()).hexdigest())
    return out


def _attach_run(run_id: str, plan: dict, message: str = "", channel: str | None = None) -> None:
    """Walter Memory's Run Plane through its command (declared interface); never blocks the preflight."""
    import subprocess
    t = plan.get("thread") or {}
    thread = t.get("id")
    try:
        subprocess.run(["walter-memory", "runs", "update"], input=json.dumps(
            {"run_id": run_id, "level": plan.get("level"), "act": plan.get("act"),
             "thread_id": thread if thread and thread != "new" else None,
             # A1 (2026-11-19): how sure the thread decision was, so Memory never asks it again
             "thread_choice": {"confidence": t.get("confidence"), "new": bool(t.get("new")),
                               "degraded": bool((plan.get("decision") or {}).get("degraded"))},
             "requested": requested(plan, message, channel)}),
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        pass


_POOL: list = []


def _io():
    """Shared worker threads for what the answer must not wait for in line (previous exchange, the decision, run
    attachment); wide enough that decisions left running by a slow provider do not queue the next requests."""
    from ..threads import Executor as ThreadPoolExecutor
    if not _POOL:
        _POOL.append(ThreadPoolExecutor(max_workers=24, thread_name_prefix="preflight-io"))
    return _POOL[0]


def _bounded(fn, timeout: float):
    """fn() within timeout seconds, on a shared worker thread (a slow database never holds the plan)."""
    return _io().submit(fn).result(timeout=timeout)


def answer_within(caller_ms=None) -> float:
    """Seconds this request has to be answered: [preflight] answer_within_s, or the caller's own wait when it is
    shorter, minus the margin (never under one second: the plan itself is always tried)."""
    s = SETTINGS["answer_within_s"]
    if isinstance(caller_ms, (int, float)) and not isinstance(caller_ms, bool) and caller_ms > 0:
        s = min(s, caller_ms / 1000 - SETTINGS["answer_margin_s"])
    return max(s, 1.0)


def last_exchange(key: str, message: str, reader=None, now: float | None = None) -> dict | None:
    """The session's last owner message and the answer to it (walter_logs through Walter Memory's logs API, cloud-safe:
    a local_only event comes back masked). The new message itself, if already journaled, is skipped."""
    n = SETTINGS["previous_chars"]
    if reader is None:
        def reader():
            from walter_memory import logs
            from walter_memory.db import connection
            with connection() as conn:
                return logs.timeline(conn, key, before=8, after=0, types=["user/message", "assistant/message"],
                                     max_chars=n, max_privacy="cloud_allowed")
    res = reader() or {}
    evs = [e for e in res.get("events") or [] if e.get("text")]
    head = re.sub(r"\s+", " ", message or "").strip()[:200]
    owner = [i for i, e in enumerate(evs) if e.get("type") == "user/message"
             and re.sub(r"\s+", " ", e["text"]).strip()[:200] != head]
    if not owner:
        return None
    i = owner[-1]
    answer = next((e for e in evs[i + 1:] if e.get("type") == "assistant/message"), None)
    last = answer or evs[i]
    at = last.get("occurred_at")
    if isinstance(at, str):
        at = datetime.fromisoformat(at)
    age = ((now or time.time()) - at.timestamp()) if at is not None else None
    return {"message": evs[i]["text"][:n], "answer": (answer or {}).get("text", "")[:n],
            "age_s": round(age, 1) if age is not None else None}


_PROFILES: dict[str, tuple[float, dict]] = {}       # session key → (time, model profile) of its last decided plan


def previous_profile(key: str | None, now: float | None = None) -> dict | None:
    """The model profile of the session's previous decided plan when recent ([preflight] degraded_profile_max_age_s):
    this process's memory first, then today's journal (a restarted service)."""
    if not key:
        return None
    now = now or time.time()
    hit = _PROFILES.get(key)
    if hit is None:
        folder = _instance_state()
        path = folder / f"preflight-{datetime.now(timezone.utc):%Y-%m-%d}.jsonl" if folder else None
        try:
            lines = path.read_text().splitlines()[-400:] if path and path.exists() else []
        except OSError:
            lines = []
        for line in reversed(lines):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            plan = r.get("plan") or {}
            if r.get("session_id") and session_key(r) == key and plan.get("model_profile") \
                    and not (plan.get("decision") or {}).get("degraded"):
                hit = (datetime.fromisoformat(r["at"]).timestamp(), plan["model_profile"])
                break
    if hit and now - hit[0] <= SETTINGS["degraded_profile_max_age_s"]:
        return hit[1]
    return None


def _signal_degraded(d: dict, plan: dict) -> None:
    """Walter bus `context.degraded` (Walter Memory's bus library, the same public client the hook uses); never raises.
    Numbers and identifiers only: no message text."""
    try:
        from walter_memory import bus
        bus.emit("context.degraded", "walter-context", session_key(d) or d.get("session_id"),
                 {"turn_id": plan.get("turn_id"), "run_id": d.get("run_id"), "runtime": d.get("runtime"),
                  "error": (plan.get("decision") or {}).get("error"), "level": plan.get("level"),
                  "profile_from": (plan.get("decision") or {}).get("profile_from")},
                 dedupe_key=f"context.degraded:{plan.get('turn_id')}")
    except Exception:  # noqa: BLE001 — the signal never blocks the turn
        pass


def _thread_blocks(plan_obj, runtime: str | None) -> dict | None:
    """P1 ([thread_blocks], owner 26/11): for these runtimes, an existing thread chosen with less confidence than
    min_confidence brings none of its blocks — the pack is read as for a new thread. Only the pack: the plan's thread
    (what the run and Memory attach) is put back once the pack is made, and the visible conversation and the memory
    retrieval do not depend on it. Returns the trace (and the chosen thread, to put back), or None."""
    from ..config import thread_blocks_settings
    try:
        conf = thread_blocks_settings()
    except (OSError, ValueError):
        return None
    t = plan_obj.thread
    if runtime not in conf["runtimes"] or not t or not t.id or t.new:
        return None
    confidence = t.confidence if t.confidence is not None else 1.0
    if confidence >= conf["min_confidence"]:
        return None
    from . import ThreadChoice
    plan_obj.thread = ThreadChoice(id=None, new=True, confidence=t.confidence)
    return {"withheld": t.id, "confidence": round(confidence, 3), "min_confidence": conf["min_confidence"],
            "_chosen": t}


def _native_history() -> tuple[str, ...]:
    """Runtimes whose model already sees the conversation's history ([dedupe] native_history): their pack does not
    repeat the last exchanges. The native engine (runtime `walter`) is one since 17/11 (payload lot 1, 23/11: its packs
    still copied the owner's current message back as « Owner : … »)."""
    from ..config import dedupe_settings
    return tuple(dedupe_settings()["native_history"])

def handle(d: dict, shadow: bool, want_pack: bool = False, warm: bool = False) -> tuple[dict | None, dict]:
    """One request → (plan or None, record row). Shared by the CLI and the service; never raises. `warm`: the
    service's own start-up request (nothing recorded, nothing signalled).
    Without candidates in the request, the subjects come from Walter Memory (step D). In shadow mode the context
    pack the plan asks for is assembled and recorded next to the host's current injection, nothing is injected."""
    t0, m0 = time.time(), time.monotonic()
    due = m0 + (3600 if warm else answer_within(d.get("answer_within_ms")))     # the warm-up loads, unhurried
    try:
        prev = dict(d.get("previous") or {}) or None
        prev_note, row_subjects = None, None
        key = session_key(d)
        pre = None                          # the sources that need only the message start now, under the decision
        if (shadow or want_pack) and (d.get("privacy_class") or "cloud_allowed") != "local_only":
            try:
                from ..retrieval import Prefetch
                pre = Prefetch(str(d.get("message") or ""), key, socle_rules=bool(d.get("socle_rules")))
            except Exception:  # noqa: BLE001 — gather() asks them itself
                pre = None
        if prev is None and key:
            try:
                prev = _bounded(lambda: last_exchange(key, str(d.get("message") or "")), SETTINGS["previous_timeout_s"])
                prev_note = "fetched" if prev else "none"
            except Exception as exc:  # noqa: BLE001 — the plan is made without it, noted in the journal
                prev_note = f"failed: {type(exc).__name__}"
        cands, waiting, waiting_age = (list(d.get("candidates") or []), None, None)
        if not cands:                       # bounded like the previous exchange: the decision keeps its time
            try:
                cands, waiting, waiting_age = _bounded(lambda: subjects(d), 3600 if warm else SUBJECTS_TIMEOUT_S)
            except FutureTimeout:           # the warm-up waits: it loads the embeddings the next messages need
                row_subjects = "late"
            if waiting and prev and not prev.get("explicit"):     # a native reply names its own exchange's thread
                prev["thread_id"] = waiting
        if prev and prev.get("explicit") and prev.get("thread_id") and \
                prev["thread_id"] not in {c.get("id") for c in cands}:
            # the thread the owner replies to is a candidate even when the message's words do not bring it up
            cands.append({"id": prev["thread_id"], "title": str(prev.get("message") or "")[:80],
                          "last_message": str(prev.get("message") or "")[:200],
                          "last_answer": str(prev.get("answer") or "")[:200]})
        req = Request(turn_id=str(d.get("turn_id") or f"t{int(t0 * 1000)}"), message=str(d.get("message") or ""),
                      previous=Exchange(**{k: prev.get(k) for k in ("message", "answer", "age_s", "thread_id",
                                                                    "explicit", "quote", "model_level") if k in prev})
                      if prev else None,
                      candidates=cands, privacy_class=d.get("privacy_class") or "cloud_allowed",
                      default_thread=waiting or d.get("default_thread"), waiting_age_s=waiting_age,
                      previous_profile=previous_profile(key), session_id=d.get("session_id"),
                      attachments=[a for a in (d.get("attachments") or []) if isinstance(a, dict)][:4])
        purpose = "walter-context preflight" + (" (shadow)" if shadow else "")
        p0 = time.perf_counter()
        try:                                # the decision has the answer's time less what the pack needs at least
            left = max(due - time.monotonic() - SETTINGS["pack_reserve_s"], 0.5)
            packs = (shadow or want_pack) and req.privacy_class != "local_only"
            plan_obj = _bounded(lambda: run(req, purpose=purpose, within=None if warm else left,
                                            readings="apart" if packs else "wait"), left)
        except FutureTimeout:               # no decision in time: the degraded plan, said as such (A2), not silence
            plan_obj = degraded_plan(req, TimeoutError("no decision within the time the caller waits"), p0)
        plan = plan_obj.to_dict()
        degraded = bool(plan_obj.decision.get("degraded"))
        if key and not degraded and not plan_obj.fast_path and plan_obj.decision.get("model"):
            _PROFILES[key] = (time.time(), plan["model_profile"])
        row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "runtime": d.get("runtime"),
               "session_id": d.get("session_id"), "message_sha": hashlib.sha256(req.message.encode()).hexdigest()[:16],
               "message_head": req.message[:160], "plan": plan,
               "subjects": {"candidates": [c.get("id") for c in cands], "waiting": waiting,
                            "waiting_age_s": waiting_age}, "plan_ms": round((time.time() - t0) * 1000)}
        if prev_note:
            row["previous"] = prev_note
        if row_subjects:
            row["subjects"]["late"] = True
        if degraded:
            row["degraded"] = True
            if not shadow and not warm:  # an observation never reaches the production bus
                _signal_degraded(d, plan)
        attached = None
        if d.get("run_id"):                 # Walter Run Plane: the plan's level and thread belong to the run
            row["run_id"] = d["run_id"]     # … written while the pack is read, not before it
            attached = _io().submit(_attach_run, d["run_id"], plan, req.message, d.get("channel"))
        if (shadow or want_pack) and req.privacy_class != "local_only":
            from ..assembly import pack
            from ..retrieval import gather
            g0 = time.monotonic()
            withheld = _thread_blocks(plan_obj, d.get("runtime"))
            if withheld:                     # in the journal, not in the plan: its thread stays the contract's
                row["thread_blocks"] = {k: v for k, v in withheld.items() if k != "_chosen"}
            try:
                blocks, notes = gather(plan_obj, req.message, session_key=key, deadline=due, prefetch=pre,
                                       native_history=d.get("runtime") in _native_history(),
                                       socle_rules=bool(d.get("socle_rules")))   # owner 2026-11-26: the host's block
                skip = set(d.get("exclude_blocks") or [])      # what the host already shows natively (its profile)
                blocks = [b for b in blocks if b.id not in skip]
                row["mode"] = "inject" if want_pack else "shadow"
                p = pack(plan_obj, blocks, notes)
            finally:
                if withheld:
                    plan_obj.thread = withheld.pop("_chosen")
            p.wall_ms = round((time.monotonic() - g0) * 1000, 1)
            cur = d.get("current_injection") or {}
            row["pack"] = p.summary()
            if withheld:                     # the pack was read for no thread, whatever the plan now carries
                row["pack"]["thread"] = None
            row["pack_text"] = p.text()
            row["current"] = {"tokens": len(cur.get("text") or "") // 4 + (1 if cur.get("text") else 0),
                              "parts": cur.get("parts"), "text": cur.get("text")}
        pending = getattr(plan_obj, "_readings", None)
        if pending is not None:             # readings asked apart: in the answer if they came while the pack was read
            if not pending.settle(plan_obj, 0):
                pending.late(plan_obj)
            now_plan = plan_obj.to_dict()
            plan["observations"], plan["decision"] = now_plan["observations"], now_plan["decision"]
        if attached is not None:            # the run is normally attached by now; past the deadline it finishes alone
            try:
                attached.result(timeout=max(due - time.monotonic(), 0))
            except Exception:  # noqa: BLE001 — late or failed: the answer does not wait for it
                row["run_attach"] = "late"
        row["total_ms"] = round((time.monotonic() - m0) * 1000)
    except Exception as exc:  # noqa: BLE001 — fail-open
        row, plan = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "error": f"{type(exc).__name__}: {str(exc)[:200]}"}, None
    if (shadow or want_pack) and not warm:
        try:
            _record(row)
        except OSError:
            pass
    return plan, row


def main(argv: list[str]) -> int:
    if "--refresh-router" in argv:
        return 0 if refresh_router()["tasks"] else 1
    if "--report" in argv:
        from ..shadow import report
        days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 1
        folder = _instance_state()
        print(json.dumps(report(folder, days) if folder else {"error": "no instance"}, ensure_ascii=False, indent=1))
        return 0
    if "--serve" in argv:
        from .service import serve
        return serve()
    shadow = "--shadow" in argv
    try:
        d = json.loads(sys.stdin.read() or "{}")
    except ValueError as exc:
        if not shadow:
            print(json.dumps({"error": f"invalid request: {exc}"[:200]}))
        return 0 if shadow else 1
    if "--http" in argv:
        from .service import post_json
        code, body = post_json("/preflight?shadow=1" if shadow else "/preflight", d)
        if body is not None and not shadow:
            print(json.dumps(body, ensure_ascii=False))
        return 0 if code in (200, 204) else 1
    plan, row = handle(d, shadow)
    if shadow:
        return 0
    print(json.dumps(plan if plan is not None else row, ensure_ascii=False))
    return 0 if plan is not None else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
