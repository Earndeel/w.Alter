#!/usr/bin/env python3
"""Agent sessions connector (P8.2): Claude Code and Codex sessions → core.events, like the Hermes connector.

Every runtime that works for Monsieur writes into the same journal (DeepSeek-Harness principle: the session log
is the source of truth, whatever the agent loop). Reads the runtimes' own append-only JSONL transcripts:
  - Claude Code: ~/.claude/projects/<project>/<session>.jsonl
  - Codex:       ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl
and records conversation.started, message.sent (Monsieur, or the delegating agent for `codex exec`) and
message.received (the agent's visible answer) — never tool calls (what the agent executed is walter_logs' job, the
canonical journal of agent execution: tool.called retired 2026-11-09, cleanup phase 2), never hidden reasoning,
never system-injected rows (reminders, slash-command echoes, compaction summaries).

Triggered by the runtimes' hooks (Claude Code Stop/PreCompact/SessionEnd, Codex `notify`) through
walter-core's runtime hook (walter-memory agent-sessions) — no timer. Incremental per file (byte offset of the last complete line) and
idempotent (source_id = line uuid / byte offset), so any run catches up whatever earlier runs missed.

  - DeepSeek Harness: /opt/dsh/home/sessions/<workspace>/session-*/session.v4.jsonl.zstd
Usage: agent_sessions.py [--claude] [--codex] [--dsh] [--file PATH]     (no flag = every runtime, every file)
"""
from __future__ import annotations

import argparse
import fcntl
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CONNECTOR = "agent_sessions"
CODEX_CONNECTOR = "agent_sessions:codex"   # the same connector, as seen by source `codex`
CLAUDE_DIR = Path("/root/.claude/projects")
CODEX_DIR = Path("/root/.codex/sessions")
DSH_DIR = Path("/opt/dsh/home/sessions")
LOCK = Path("/run/lock/walter-agent-sessions.lock")
WALTER_DIR = None                             # Walter Engine's journals: resolved below with walter_memory.logs
ROOTS = {"claude": CLAUDE_DIR, "codex": CODEX_DIR, "dsh": DSH_DIR}
MONSIEUR = {"external_id": "monsieur", "display_name": "Monsieur", "is_self": True}
AGENTS = {"claude_code": {"external_id": "claude-code", "display_name": "Claude Code"},
          "codex": {"external_id": "codex", "display_name": "Codex"},
          "dsh": {"external_id": "dsh", "display_name": "DeepSeek Harness"},
          "walter": {"external_id": "walter", "display_name": "W.Alter"}}
DELEGATOR = {"external_id": "delegator", "display_name": "Agent délégant (codex exec)"}
CODEX_INTERACTIVE = {"codex_cli_rs", "codex-tui", "codex_vscode", "codex_desktop"}
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
INJECTED = ("<local-command-", "<command-name>", "<command-message>", "<task-notification>", "Caveat: The messages")
BATCH = 2000


def _engine_dir() -> Path:
    from walter_memory.logs import WALTER_DIR as d
    return d


ROOTS["walter"] = WALTER_DIR = _engine_dir()


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") in ("text", "input_text", "output_text"))
    return ""


# ───────────────────────── parsers (pure: line dict + state → events) ─────────────────────────
def parse_claude(d: dict, offset: int, st: dict) -> list[dict]:
    """One Claude Code transcript line. st (persisted per file): sid, model, title, last_user."""
    kind, sid = d.get("type"), d.get("sessionId") or st.get("sid")
    if kind == "custom-title" and d.get("customTitle"):
        st["title"] = d["customTitle"]
    if kind not in ("user", "assistant") or not sid or d.get("isSidechain"):
        return []
    out, ts, uid = [], d.get("timestamp"), d.get("uuid") or f"{sid}:{offset}"
    base = {"source": "claude_code", "source_account": "vm", "thread_id": sid, "occurred_at": ts}
    chat = {"id": sid, "type": "agent", "network": "claude-code"}
    if sid not in st.setdefault("started", []):
        st["started"] = (st["started"] + [sid])[-20:]
        out.append({**base, "event_type": "conversation.started", "source_id": f"session:{sid}:start",
                    "content": st.get("title"), "actor": {**AGENTS["claude_code"], "account": "vm"},
                    "payload": {"platform": "claude-code", "model": (d.get("message") or {}).get("model") or st.get("model"),
                                "title": st.get("title"), "parent_session_id": None}})
        st["sid"] = sid
    msg = d.get("message") or {}
    content = msg.get("content")
    if kind == "assistant":
        st["model"] = msg.get("model") or st.get("model")
        text = _text(content).strip()
        if text and not d.get("isApiErrorMessage"):
            out.append({**base, "event_type": "message.received", "source_id": f"msg:{uid}", "content": text,
                        "reply_to": st.get("last_user"), "actor": {**AGENTS["claude_code"], "account": "vm"},
                        "payload": {"chat": chat, "session_id": sid, "message_id": uid, "role": "assistant",
                                    "model": st.get("model"), "attachments": []}})
        return out
    if d.get("isMeta") or d.get("isCompactSummary"):
        return out
    origin = (d.get("origin") or {}).get("kind")
    text = REMINDER.sub("", _text(content)).strip()
    if not text or text.startswith(INJECTED) or (origin and origin != "human"):
        return out
    out.append({**base, "event_type": "message.sent", "source_id": f"msg:{uid}", "content": text,
                "actor": {**MONSIEUR, "account": "vm"},
                "payload": {"chat": chat, "session_id": sid, "message_id": uid, "role": "user", "cwd": d.get("cwd"),
                            "attachments": []}})
    st["last_user"] = f"msg:{uid}"
    return out


CODEX_INJECTED = ("# AGENTS.md instructions", "<environment_context>", "<user_instructions>", "<app-context>",
                  "<INSTRUCTIONS>", "<turn_aborted>")


def _seen(st: dict, role: str, text: str) -> bool:
    import hashlib
    key = role + ":" + hashlib.sha1(text.strip().encode()).hexdigest()[:16]
    seen = st.setdefault("seen", [])
    if key in seen:
        return True
    st["seen"] = (seen + [key])[-60:]
    return False


def parse_codex(d: dict, offset: int, st: dict) -> list[dict]:
    """One Codex rollout line. st: sid, originator, model, last_user, pending function calls."""
    kind, p, ts = d.get("type"), d.get("payload") or {}, d.get("timestamp")
    if kind == "session_meta":
        st.update(sid=p.get("id"), originator=p.get("originator") or p.get("source"), cwd=p.get("cwd"))
    sid = st.get("sid")
    if not sid:
        return []
    interactive = st.get("originator") in CODEX_INTERACTIVE
    base = {"source": "codex", "source_account": st.get("originator") or "unknown", "thread_id": sid,
            "occurred_at": ts or p.get("timestamp")}
    agent = {**AGENTS["codex"], "account": base["source_account"]}
    chat = {"id": sid, "type": "agent", "network": "codex"}
    ref = f"{sid}:{offset}"
    if kind == "session_meta":
        return [{**base, "event_type": "conversation.started", "source_id": f"session:{sid}:start", "actor": agent,
                 "payload": {"platform": "codex", "model": None, "title": None, "parent_session_id": None,
                             "originator": st.get("originator"), "cwd": st.get("cwd"), "cli_version": p.get("cli_version")}}]
    if kind == "turn_context" or (kind == "event_msg" and p.get("type") == "thread_settings_applied"):
        st["model"] = p.get("model") or (p.get("thread_settings") or {}).get("model") or st.get("model")
        return []
    ptype = p.get("type")
    if kind == "response_item" and ptype == "message" and p.get("role") in ("user", "assistant"):
        # Codex Desktop (2026-10) writes messages only here; older rollouts write them here AND as event_msg
        text = _text(p.get("content")).strip()
        if not text or text.startswith(CODEX_INJECTED) or _seen(st, p["role"], text):
            return []
        if p["role"] == "user":
            st["last_user"] = f"msg:{ref}"
            return [{**base, "event_type": "message.sent", "source_id": f"msg:{ref}", "content": text,
                     "actor": {**(MONSIEUR if interactive else DELEGATOR), "account": base["source_account"]},
                     "payload": {"chat": chat, "session_id": sid, "message_id": ref, "role": "user", "cwd": st.get("cwd"),
                                 "automated": not interactive, "attachments": []}}]
        return [{**base, "event_type": "message.received", "source_id": f"msg:{ref}", "content": text,
                 "reply_to": st.get("last_user"), "actor": agent,
                 "payload": {"chat": chat, "session_id": sid, "message_id": ref, "role": "assistant",
                             "model": st.get("model"), "attachments": []}}]
    if kind == "event_msg" and ptype in ("user_message", "agent_message") and \
            _seen(st, "user" if ptype == "user_message" else "assistant", p.get("message") or ""):
        return []
    if kind == "event_msg" and ptype == "user_message" and (p.get("message") or "").strip():
        st["last_user"] = f"msg:{ref}"
        return [{**base, "event_type": "message.sent", "source_id": f"msg:{ref}", "content": p["message"].strip(),
                 "actor": {**(MONSIEUR if interactive else DELEGATOR), "account": base["source_account"]},
                 "payload": {"chat": chat, "session_id": sid, "message_id": ref, "role": "user", "cwd": st.get("cwd"),
                             "automated": not interactive, "attachments": []}}]
    if kind == "event_msg" and ptype == "agent_message" and (p.get("message") or "").strip():
        return [{**base, "event_type": "message.received", "source_id": f"msg:{ref}", "content": p["message"].strip(),
                 "reply_to": st.get("last_user"), "actor": agent,
                 "payload": {"chat": chat, "session_id": sid, "message_id": ref, "role": "assistant",
                             "model": st.get("model"), "attachments": []}}]
    return []


def parse_dsh(d: dict, idx: int, st: dict) -> list[dict]:
    """One DeepSeek Harness session-log event (session.v4.jsonl.zstd). Only human `user/message` rows are Monsieur's
    words (hook context, instructions, skill catalogue and runtime snapshots are injected rows)."""
    kind, data = d.get("type"), d.get("data") or {}
    if kind == "session":
        st.update(sid=d.get("id"), cwd=d.get("cwd"))
    sid = st.get("sid")
    if not sid:
        return []
    ms = d.get("time") or d.get("createdAt")
    ts = datetime.fromtimestamp(ms / 1000, tz=timezone.utc) if ms else None
    base = {"source": "dsh", "source_account": "vm", "thread_id": sid, "occurred_at": ts}
    agent = {**AGENTS["dsh"], "account": "vm"}
    chat = {"id": sid, "type": "agent", "network": "dsh"}
    ref = f"{sid}:{d.get('seq', idx)}"
    if kind == "session":
        return [{**base, "event_type": "conversation.started", "source_id": f"session:{sid}:start", "actor": agent,
                 "payload": {"platform": "dsh", "model": None, "title": None, "parent_session_id": None, "cwd": st.get("cwd"),
                             "delegation_depth": d.get("delegationDepth")}}]
    if kind == "request/context":
        st["model"] = f"{data.get('provider')}/{data.get('model')}"
    msg = data.get("message") or {}
    if kind == "user/message" and (data.get("source") or {}).get("kind") == "user":
        text = _text(data.get("content")).strip()
        if not text:
            return []
        st["last_user"] = f"msg:{ref}"
        return [{**base, "event_type": "message.sent", "source_id": f"msg:{ref}", "content": text,
                 "actor": {**MONSIEUR, "account": "vm"},
                 "payload": {"chat": chat, "session_id": sid, "message_id": ref, "role": "user", "cwd": st.get("cwd"),
                             "attachments": []}}]
    if kind == "assistant/message":
        text = _text(msg.get("content")).strip()
        served = ((msg.get("source") or {}).get("replayState") or {}).get("response", {}).get("responseModel")
        return [{**base, "event_type": "message.received", "source_id": f"msg:{ref}", "content": text,
                 "reply_to": st.get("last_user"), "actor": agent,
                 "payload": {"chat": chat, "session_id": sid, "message_id": ref, "role": "assistant",
                             "model": st.get("model"), "served_by": served, "attachments": []}}] if text else []
    return []


def parse_walter(d: dict, idx: int, st: dict) -> list[dict]:
    """One line of a Walter Engine session journal (core/engine, native runtime since 2026-11-17). Only the owner's
    own conversations are his life: a test account's, a delegation's (machine) or a sub-agent's stay in walter_logs.
    A conversation taken over from DSH keeps its thread (same id); its imported part is already here from DSH."""
    kind, data = d.get("type"), d.get("data") or {}
    if kind == "session":
        p = d.get("principal") or {}
        st.update(sid=d.get("id"), cwd=d.get("cwd"), base=int(d.get("seq_base") or 0),
                  owner=isinstance(p, dict) and p.get("kind", "owner") == "owner" and not d.get("depth") and not d.get("parent"),
                  door=d.get("door"))
        if not st["owner"] or d.get("imported_from"):
            return []
        ms = d.get("created_at")
        return [{"source": "walter", "source_account": "vm", "thread_id": st["sid"], "event_type": "conversation.started",
                 "occurred_at": datetime.fromtimestamp(ms / 1000, tz=timezone.utc) if ms else None,
                 "source_id": f"session:{st['sid']}:start", "actor": {**AGENTS["walter"], "account": "vm"},
                 "payload": {"platform": "walter", "door": st.get("door"), "model": None, "title": None,
                             "parent_session_id": None, "cwd": st.get("cwd")}}]
    sid = st.get("sid")
    if not sid or not st.get("owner") or int(d.get("seq") or 0) <= st.get("base", 0):
        return []
    ms = d.get("time")
    base = {"source": "walter", "source_account": "vm", "thread_id": sid,
            "occurred_at": datetime.fromtimestamp(ms / 1000, tz=timezone.utc) if ms else None}
    chat = {"id": sid, "type": "agent", "network": "walter", "door": st.get("door")}
    ref = f"{sid}:{d.get('seq', idx)}"
    src = data.get("source") or {}
    if kind == "user/message" and src.get("kind") == "user":
        text = (data.get("text") or "").strip()
        if not text or src.get("relay"):
            # relay (2026-11-29): a request the voice model worded for him during a call — his own words are the
            # call's recorded lines, never this paraphrase
            return []
        st["last_user"] = f"msg:{ref}"
        return [{**base, "event_type": "message.sent", "source_id": f"msg:{ref}", "content": text,
                 "actor": {**MONSIEUR, "account": "vm"},
                 "payload": {"chat": chat, "session_id": sid, "message_id": ref, "role": "user", "cwd": st.get("cwd"),
                             "attachments": [], **({"via": src["via"]} if src.get("via") else {})}}]
    if kind == "assistant/message":
        text = (data.get("text") or "").strip()
        return [{**base, "event_type": "message.received", "source_id": f"msg:{ref}", "content": text,
                 "reply_to": st.get("last_user"), "actor": {**AGENTS["walter"], "account": "vm"},
                 "payload": {"chat": chat, "session_id": sid, "message_id": ref, "role": "assistant",
                             "model": data.get("model"), "served_by": data.get("route"), "attachments": [],
                             **({"via": data["via"]} if data.get("via") else {})}}] if text else []
    return []


PARSERS = {"claude": parse_claude, "codex": parse_codex, "dsh": parse_dsh, "walter": parse_walter}


def read_complete_lines(path: Path, offset: int, max_bytes: int = 64 << 20):
    """Yield (line_offset, dict) for complete lines after offset; returns via StopIteration value the new offset."""
    with path.open("rb") as f:
        f.seek(offset)
        data = f.read(max_bytes)
    end = data.rfind(b"\n") + 1
    pos = offset
    for raw in data[:end].split(b"\n")[:-1]:
        line_at, pos = pos, pos + len(raw) + 1
        try:
            yield line_at, json.loads(raw)
        except ValueError:
            continue
    return offset + end


def read_zstd_lines(path: Path, done: int):
    """dsh logs are zstd-compressed JSONL (one frame per flush): decompress whole, skip the `done` first lines;
    returns the new line count. A frame still being written is left for the next run."""
    import zstandard
    with path.open("rb") as f:
        try:
            raw = zstandard.ZstdDecompressor().stream_reader(f, read_across_frames=True).read()
        except zstandard.ZstdError:
            return done
    complete = raw.split(b"\n")[:-1]          # the last piece is empty or a partial line
    for i in range(done, len(complete)):
        try:
            yield i, json.loads(complete[i])
        except ValueError:
            continue
    return max(done, len(complete))


# ───────────────────────── driver ─────────────────────────
def files(runtime: str) -> list[Path]:
    if runtime == "claude":
        return sorted(CLAUDE_DIR.glob("*/*.jsonl"))
    if runtime == "dsh":
        return sorted(DSH_DIR.glob("*/session-*/session.v4.jsonl.zstd"))
    if runtime == "walter":
        return sorted(ROOTS["walter"].glob("*.jsonl")) if ROOTS["walter"].exists() else []
    return sorted(CODEX_DIR.glob("*/*/*/rollout-*.jsonl"))


TEST_WORKSPACES = ("--tmp-walter-scenario-", "--tmp-walter-lab-", "--tmp-dsh-probe")


def sync_file(runtime: str, path: Path) -> tuple[int, int]:
    # Bench / Lab / probe sessions are agents testing Walter, not the owner's life: they stay in walter_logs (what the
    # agents did) and never reach core.events (2026-10-28: the DSH context trials had put their questions there).
    if runtime == "dsh" and any(path.parent.parent.name.startswith(w) for w in TEST_WORKSPACES):
        return 0, 0
    from walter_memory import events, ingestion
    from walter_memory.db import connection
    stream = f"{runtime}:{path}"
    cur = ingestion.get_checkpoint(CONNECTOR, stream)
    offset, st = int(cur.get("offset", 0)), cur.get("state") or {}
    size = path.stat().st_size
    if runtime == "dsh":                      # compressed: offset = lines done; size guards needless decompression
        if size == cur.get("size"):
            return 0, 0
        gen = read_zstd_lines(path, offset)
    else:
        if size < offset:                     # truncated/rewritten: start over (idempotent)
            offset, st = 0, {}
        if size == offset:
            return 0, 0
        gen = read_complete_lines(path, offset)
    batch, last_ts = [], None
    try:
        while True:
            at, d = next(gen)
            evs = PARSERS[runtime](d, at, st)
            batch += evs
            last_ts = next((e["occurred_at"] for e in reversed(evs) if e.get("occurred_at")), last_ts)
    except StopIteration as stop:
        new_offset = stop.value
    st.pop("pending", None)                   # tool-call state of the retired tool.called events (before 2026-11-09)
    inserted = 0
    with connection() as conn:
        for i in range(0, len(batch), BATCH):
            inserted += events.record_events(batch[i:i + BATCH], conn=conn)["inserted"]
        ingestion.set_checkpoint(CONNECTOR, stream, {"offset": new_offset, "state": st, "size": size},
                                 last_item_at=last_ts, conn=conn)
    return len(batch), inserted


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--claude", action="store_true")
    ap.add_argument("--codex", action="store_true")
    ap.add_argument("--dsh", action="store_true")
    ap.add_argument("--walter", action="store_true")
    ap.add_argument("--file", help="one transcript (runtime inferred from its path)")
    a = ap.parse_args()
    from walter_memory import ingestion
    try:
        lock_file = LOCK.open("a")
    except OSError:                           # sandboxed caller (dsh hooks): writable temp area only
        lock_file = (Path("/tmp") / LOCK.name).open("a")
    with lock_file as lock:
        for _ in range(120):                  # hooks fire often; runs queue up briefly instead of overlapping
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.5)
        else:
            print("agent_sessions: busy, skipped (next run catches up)")
            return 0
        if a.file:
            p = Path(a.file).resolve()
            runtime = next((r for r, root in ROOTS.items() if str(p).startswith(str(root) + "/")), None)
            targets = [(runtime, p)] if runtime else []          # unknown runtime: never parse with a wrong reader
        else:
            runtimes = [r for r, on in (("claude", a.claude), ("codex", a.codex), ("dsh", a.dsh), ("walter", a.walter))
                        if on] or list(ROOTS)
            targets = [(r, p) for r in runtimes for p in files(r)]
        total = ins = 0
        try:
            for runtime, p in targets:
                n, i = sync_file(runtime, p)
                total, ins = total + n, ins + i
        except Exception as e:
            ingestion.record_failure(CONNECTOR, f"{type(e).__name__}: {e}")
            raise
        ingestion.mark_success(CONNECTOR)
        # Codex sessions are this connector's too, under source `codex`: without a connector row of that source,
        # Memory's freshness said « codex: archived, no enabled connector » and every memory_events answer warned the
        # model that newer Codex events may be missing (2026-12-10)
        if any(r == "codex" for r, _ in targets):
            ingestion.register_connector(CODEX_CONNECTOR, "codex", "push", "Codex transcripts, by agent_sessions")
            ingestion.mark_success(CODEX_CONNECTOR)
        print(f"agent_sessions: {len(targets)} file(s), {total} event(s) seen, {ins} new "
              f"({datetime.now(timezone.utc):%H:%M:%S}Z)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
