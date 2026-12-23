#!/usr/bin/env python3
"""walter-core — the W.Alter harness as one stable MCP surface.

Any MCP client (Walter Engine, Claude Code, Claude Desktop, Cursor, Codex...) gets the same
capabilities:

  memory_recall / memory_retain / memory_reflect  → Walter Memory canonical facade (privacy + Router synthesis)
  walter_profile                                  → USER.md / SOUL.md / MEMORY.md
  skills_search / skill_read                      → W.Alter skills (walter-skills service :8891)
  memory_search / memory_events                   → unified search (knowledge + evidence) / canonical event history
  person_lookup                                   → Kardex social card (relationship metrics, accounts, groups)
  memory_context                                  → budgeted context block for a request (P6 context engine)
  vault_search / vault_get / vault_put            → Raw Vault: every non-text raw file (Google Drive + PG catalog)
  browser_session / browser_sites                 → Camoufox session logged in as Monsieur (his Brave cookies,
                                                    injected server-side; agents never see a cookie value)
  walter_health                                   → status of the stack services

Each tool talks to a module's public interface (HTTP API, CLI, client) or a file, never to a runtime's internals.

Transport: stdio by default (local clients). `--http` serves streamable HTTP on 127.0.0.1 for a
reverse proxy that adds authentication (never expose it bare).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
from typing import Annotated

from mcp.server.fastmcp import Context, FastMCP
from pydantic import Field

CLIENT_TAG = os.environ.get("WALTER_CLIENT_TAG", "claude")
# Machine services Walter relies on without owning them; module services come from the registry.
HOST_UNITS = ["cloudflared-tunnel", "docker"]


def _stack_units() -> list[str]:
    try:
        from walter_platform.registry import load
        units = sorted({u for m in load()["modules"] for u in m.get("services", [])})
    except Exception:  # registry unreadable: still report the host
        units = []
    return units + HOST_UNITS
# Walter Memory (events, Raw Vault objects) runs in its own venv; called as a CLI so this server stays light.
WALTER_MEMORY = ["/usr/local/bin/walter-memory"]
BUDGETS = {"low", "mid", "high"}


from walter_capabilities import router_brief, client_profile  # noqa: E402 — the router's own brief joins the server instructions

_PROFILE=client_profile(CLIENT_TAG)
_EXTERNAL=_PROFILE.get("sealed",False)          # sealed principal: restricted reads (skill peek, own logs, proof check)
_DOOR=_EXTERNAL or _PROFILE.get("door")=="external"   # identified external agent: native Context pack, own caller tag

def _owner_line() -> str:
    """How the instance's owner is addressed, from the instance (lot 3a, 2026-11-24: never hardcoded in software)."""
    try:
        from walter_platform import instance
        o = instance.owner()
        return f"The user is addressed as '{o['address']}' and works in {o['language_name']}. "
    except Exception:  # noqa: BLE001 — no instance: neutral text
        return ""


BASE_INSTRUCTIONS = (
    "W.Alter is the user's modular capability stack on this VM. Use its connected modules across harnesses; keep the host runtime and permissions. These tools share its long-term "
    "memory and skills. " + _owner_line() + "Recalled memories are dated "
    "snapshots, not live state: verify current config/services before asserting them. Retain only durable "
    "facts about the user, their projects and decisions — never secrets, credentials or transient logs.")
mcp = FastMCP("walter-core", instructions=BASE_INSTRUCTIONS)  # + module layer, set once the tools are registered


_MEM_GW_URL = os.environ.get("WALTER_MEMORY_GATEWAY_URL", "http://127.0.0.1:8890").rstrip("/")
_MEM_GW_TOKEN: list[str] = []
_MEM_HTTP: list[httpx.Client] = []


def _mem_token() -> str:
    if not _MEM_GW_TOKEN:
        tok = (os.environ.get("WALTER_MEMORY_GATEWAY_TOKEN") or "").strip()
        if not tok:
            try:
                from walter_platform.paths import module_root
                env_p = module_root("memory") / ".env"
            except Exception:  # noqa: BLE001
                env_p = Path("")
            if env_p.is_file():
                try:
                    for ln in env_p.read_text(encoding="utf-8").splitlines():
                        ln = ln.strip()
                        if ln.startswith("WALTER_MEMORY_GATEWAY_TOKEN="):
                            tok = ln.split("=", 1)[1].strip().strip('"').strip("'")
                            break
                except OSError:
                    pass
        _MEM_GW_TOKEN.append(tok)
    return _MEM_GW_TOKEN[0]


def _mem_http(method: str, path: str, *, payload: dict | None = None, timeout: float = 60.0):
    """Fast persistent HTTP call to warm walter-memory-gateway (:8890). Returns None on transport/404 for CLI fallback."""
    if os.environ.get("WALTER_MCP_FORCE_CLI") == "1":
        return None
    tok = _mem_token()
    if not tok:
        return None
    try:
        if not _MEM_HTTP:
            _MEM_HTTP.append(httpx.Client(base_url=_MEM_GW_URL, timeout=httpx.Timeout(60.0, connect=2.0),
                                          limits=httpx.Limits(max_connections=16, max_keepalive_connections=8)))
        r = _MEM_HTTP[0].request(method, path, json=payload, timeout=timeout,
                                 headers={"Authorization": f"Bearer {tok}"})
        if r.status_code == 200:
            return r.json()
    except Exception:  # noqa: BLE001 — fall back transparently to CLI subprocess
        return None
    return None


def _agent_memory(method: str, args: dict, timeout: float = 180) -> str:
    """Transport only: privacy, retrieval, retention and reflection live in Walter Memory (warm HTTP :8890 first)."""
    payload = {"version": 1, "method": method, "args": args, "caller": CLIENT_TAG}
    res = _mem_http("POST", "/v1/agent-memory", payload=payload, timeout=timeout)
    if res is not None:
        return json.dumps(res, ensure_ascii=False, default=str)
    try:
        result = subprocess.run([*WALTER_MEMORY, "agent-memory"], input=json.dumps(payload, ensure_ascii=False),
                                capture_output=True, text=True, timeout=timeout)
        # agent-memory errors are structured and never echo input or credentials.
        if result.stdout.strip():
            json.loads(result.stdout)
            return result.stdout.strip()
    except Exception:
        pass
    return json.dumps({"status": "error", "text": "Walter Memory unavailable; no legacy fallback was used."})


def _external_memory_port(payload: dict) -> dict:
    import shutil
    env={**os.environ,"PYTHONPATH":str(Path(__file__).resolve().parent)}
    try:
        executable=shutil.which("walter-python")
        p=subprocess.run([executable,"-B","-m","walter_platform.dot_context"],
                         input=json.dumps(payload),capture_output=True,text=True,timeout=112,env=env)
        return json.loads(p.stdout)
    except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
        return {"status":"unavailable","mode":"native_dot"}


@mcp.tool()
def memory_recall(query: str, budget: str = "mid", max_tokens: int = 2048) -> str:
    """Retrieve budgeted, cloud-safe canonical knowledge and evidence from Walter Memory.
    Returns source references; historical records may be stale. Uses local hybrid search,
    excluding legacy cognitive rows without canonical provenance. budget: low | mid | high."""
    return _agent_memory("recall", {"query":query,"budget":budget,"max_tokens":max_tokens})


@mcp.tool()
def memory_retain(content: str, context: str = "", tags: list[str] | None = None) -> str:
    """Record a durable fact once in Walter Memory's canonical event store, with module-owned privacy.
    Search indexing is asynchronous; the result explicitly reports the projection state. Never submit credentials."""
    return _agent_memory("retain", {"content": content, "context": context, "tags": tags or []})


@mcp.tool()
def memory_reflect(question: str, budget: str = "mid") -> str:
    """Synthesize an answer from permitted canonical memory with source references, using Walter Router.
    Local-only questions are refused; redacted questions are pseudonymised. Empty evidence makes no model call."""
    return _agent_memory("reflect", {"question": question, "budget": budget}, timeout=240)


def _soul_profile() -> Path:
    """The runtime-neutral identity walter-soul renders for the active instance, asked through its interface."""
    try:
        out = subprocess.run(["walter-soul", "path", "agent"], capture_output=True, text=True, timeout=30)
        if out.returncode == 0 and out.stdout.strip():
            return Path(out.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        pass
    return Path("/nonexistent/walter-soul-agent-profile")


@mcp.tool()
def walter_profile() -> str:
    """Return the user's curated profile (USER.md), W.Alter's identity/style rules (walter-soul, the
    runtime-neutral render) and the critical memory buffer (MEMORY.md). Small; safe to load at the start of a session."""
    parts = []
    from walter_platform import instance  # the owner's profile lives in the instance (was ~/.hermes/memories)
    for label, path in (("USER.md", instance.path("profile", "USER.md")),
                        ("W.Alter identity", _soul_profile()),
                        ("MEMORY.md", instance.path("profile", "MEMORY.md"))):
        try:
            parts.append(f"## {label}\n{path.read_text(errors='replace').strip()}")
        except OSError as e:
            parts.append(f"## {label}\n(unavailable: {e.strerror})")
    return "\n\n".join(parts)


_SKILLS_CLIENT = None


def _skills_client():
    """Lazy-load walter-skills client on first use so a missing optional skills module never crashes core startup."""
    global _SKILLS_CLIENT
    if _SKILLS_CLIENT is None:
        from walter_skills import client as _sc
        _SKILLS_CLIENT = _sc
    return _SKILLS_CLIENT


@mcp.tool()
def skills_manifest() -> str:
    """Explain walter-skills: purpose, components, ownership, and progressive discovery. Read once when needed."""
    return _skills_client().manifest()


@mcp.tool()
def skills_index(domain: str = "", offset: int = 0, limit: int = 20, cursor: str = "") -> str:
    """Browse the Curator-maintained index. Empty domain lists domains only; select a domain for workflow/skill
    purposes and workflow dependencies, then skill_read the chosen entry. Continue with the answer's `cursor` (or
    next_offset as offset); no procedure bodies."""
    from walter_platform import capabilities
    read = f"skills_index:{domain}"
    if cursor:
        try:
            offset = capabilities.page_offset(read, cursor)
        except ValueError as e:
            return json.dumps(capabilities.error("invalid_request", str(e)), ensure_ascii=False)
    return json.dumps(capabilities.with_cursor(read, _skills_client().index(domain, offset, limit)), ensure_ascii=False)


@mcp.tool()
def skills_search(query: str = "", limit: int = 8, context: str = "", include_archived: bool = False) -> str:
    """Find the W.Alter skills (tested procedures for the owner's tools, infra, projects and workflows) that match an
    intent. Pass the user's request as `query` (any language, plain words) and optionally the previous turn as
    `context`. Read the chosen skill with skill_read before acting. include_archived=True also searches retired
    skills (marked [archived])."""
    rows = _skills_client().search(query, context, max(1, min(int(limit), 20)), include_archived, runtime=f"mcp-{CLIENT_TAG}")
    return "\n".join(f"- {x['name']}{' [archived]' if x.get('state') == 'archived' else ''}: {x.get('summary', '')[:220]}"
                     for x in rows) or "No skill matched."


@mcp.tool()
def skill_read(name: str, file_path: str = "") -> str:
    """Read the full SKILL.md of a W.Alter skill by name (as returned by skills_search), or one of its linked files
    (references/…, scripts/…) with file_path."""
    if _EXTERNAL:
        p=subprocess.run(["walter-skills","read","--peek", *(["--file",file_path] if file_path else []),"--",name],
                         capture_output=True,text=True,timeout=30)
        return p.stdout[:60000] if p.returncode==0 else "No readable skill for this reference."
    text = _skills_client().read(name, file_path, runtime=f"mcp-{CLIENT_TAG}")
    return text[:60000] if text else f"Unknown skill or file '{name}' {file_path}. Use skills_search."


def _skills_door(kind: str, body: dict) -> str:
    d = _skills_client().write(kind, body | {"runtime": CLIENT_TAG})
    if not d.get("ok"):
        return f"Refused: {d.get('refused') or d}"
    return f"Draft recorded ({d['draft']}). The walter-skills watcher validates and applies it within a minute."


@mcp.tool()
def skill_propose(name: str, skill_md: str, reason: str, files_json: str = "", domain: str = "",
                  session_id: str = "") -> str:
    """Propose a NEW W.Alter skill after solving a task that will recur (a procedure that took several steps, a fix
    found the hard way, a workflow the owner asked for). skill_md = full SKILL.md with frontmatter (name: <name>,
    description: one line starting with "Use when …"), then the procedure as imperative rules with exact commands,
    paths and checks. Never paste secrets: say where they live. files_json = optional JSON {"references/x.md": "…",
    "scripts/y.sh": "…"}. Goes to drafts; judged within a minute before it is live."""
    try:
        files = json.loads(files_json) if files_json.strip() else None
    except json.JSONDecodeError as e:
        return f"files_json is not valid JSON: {e}"
    return _skills_door("propose", {"name": name, "skill_md": skill_md, "reason": reason, "files": files,
                                    "domain": domain, "session_id": session_id or None})


@mcp.tool()
def skill_patch(name: str, reason: str, skill_md: str = "", file_path: str = "", content: str = "",
                session_id: str = "") -> str:
    """Fix or improve an existing W.Alter skill when it proved wrong, outdated or incomplete while you used it (a
    command that failed, a path that moved, a missing step, a pitfall). Give either the full corrected skill_md, or
    file_path + content to replace one linked file (references/…, scripts/…). reason = what was wrong + evidence.
    Goes to drafts; judged within a minute before it is live."""
    return _skills_door("patch", {"name": name, "reason": reason, "skill_md": skill_md or None,
                                  "file_path": file_path or None, "content": content or None,
                                  "session_id": session_id or None})


def _walter_memory(*args: str, timeout: float = 600) -> str:
    r = subprocess.run([*WALTER_MEMORY, *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        return f"Walter Memory error: {(r.stderr or r.stdout).strip()[-800:]}"
    return r.stdout.strip()


TASK_STATUSES = ("open", "suspended", "done", "failed", "cancelled")


def _choices(*values: str):
    """A parameter whose allowed values are a short closed set: declared in the tool's input schema (its contract),
    which the capability maps generated from it show (27/11); the function still checks and answers the valid ones."""
    return Annotated[str, Field(json_schema_extra={"enum": list(values)})]


@mcp.tool()
def tasks_list(status: _choices(*TASK_STATUSES, "all") = "", thread_id: str = "", limit: int = 10) -> str:
    """The owner's durable tasks (objectives that outlive a turn, a session, an interface or a restart): what is in
    progress or suspended, with its progress, the number of attempts and how the last one ended. Use it to resume
    work or to answer "où en est… ?". status: open | suspended | done | failed | cancelled | all (default: the active
    ones); thread_id narrows to one conversation thread."""
    if status and status != "all" and status not in TASK_STATUSES:
        return json.dumps({"ok": False, "error": "status: open, suspended, done, failed, cancelled or all"})
    lim = max(1, min(int(limit), 50))
    res = _mem_http("POST", "/v1/tasks/list", payload={
        "status": status or None, "thread_id": thread_id[:200] or None, "limit": lim,
    }, timeout=30.0)
    if isinstance(res, dict) and "tasks" in res:
        return json.dumps(res["tasks"], ensure_ascii=False, default=str)
    args = ["tasks", "list", "--limit", str(lim)]
    if status:
        args += ["--status", status]
    if thread_id:
        args += ["--thread", thread_id[:200]]
    return _walter_memory(*args, timeout=60)


def _run_meta(ctx) -> dict:
    """The run the caller works under, when its client says it (the engine passes `_meta.walter_*` on tools/call):
    a task it creates belongs to that run, so to its channel (a test run's never reaches the owner's list)."""
    try:
        meta = ctx.request_context.meta if ctx is not None else None
        extra = dict(getattr(meta, "model_extra", None) or {}) if meta is not None else {}
    except Exception:   # noqa: BLE001 — no request context (direct call, older client): the owner's
        extra = {}
    return {k: str(extra[f"walter_{k}"])[:80] for k in ("run_id", "session_id") if extra.get(f"walter_{k}")}


@mcp.tool()
def task_create(goal: str, entity_id: str = "", person: str = "", due_at: str = "", remind_at: str = "",
                draft: str = "", source: str = "", remind_via: _choices("message", "call") = "",
                ctx: Context | None = None) -> str:
    """Create a durable task for the owner (a local record, nothing is sent to anyone): an explicit `goal` written
    with the person's name, never « le » / « il »; the linked person — `entity_id` (from person_lookup) or its exact
    full name in `person` (several or no match → an error with the candidates: ask the owner, never guess); `due_at`
    (YYYY-MM-DD or ISO with offset); `remind_at` = when the owner is reminded (ISO with its offset, e.g.
    2026-12-10T09:00:00+07:00), fired once by Walter's scheduler — without it a dated task reminds the owner on
    `due_at` (09:00 his time for a day); `remind_via` = "call" when he asked to be called at that time (« appelle-moi
    dans dix minutes », « réveille-moi à 8h »): Walter rings him on Telegram and writes the reminder only if he does
    not pick up; default = a message; `draft` = a prepared message stored with the task,
    NOT sent (sending is a separate tool that needs its own permission); `source` = where the request came from.
    Answers the task read back from the Run Plane (`verified` true when it carries what was asked) and its reminder.
    Replaying the same call never creates a second task."""
    if not (goal or "").strip():
        return json.dumps({"ok": False, "error": "goal required"})
    spec = {"goal": goal[:500], "entity_id": entity_id[:80] or None, "entity_name": person[:200] or None,
            "due_at": due_at[:40] or None, "remind_at": remind_at[:40] or None, "draft": (draft or "")[:2000] or None,
            "source": {"text": source[:300]} if source else None, "by": CLIENT_TAG or "mcp", **_run_meta(ctx)}
    if remind_via:
        if remind_via not in ("message", "call"):
            return json.dumps({"ok": False, "error": "remind_via: message or call"})
        spec["remind_via"] = remind_via
    r = subprocess.run([*WALTER_MEMORY, "tasks", "create"], input=json.dumps(spec, ensure_ascii=False, default=str),
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return f"Walter Memory error: {(r.stderr or r.stdout).strip()[-800:]}"
    return r.stdout.strip()


def _owner_run(ctx) -> bool:
    """True unless the caller works under a non-owner run or is an external/sealed client without an owner run."""
    meta = _run_meta(ctx)
    if not meta.get("run_id"):
        return not (_DOOR or _EXTERNAL)
    data = _mem_http("GET", f"/v1/runs/{meta['run_id']}", timeout=15.0)
    if isinstance(data, dict):
        return ((data.get("run") or {}).get("origin") or {}).get("channel", "owner") == "owner"
    r = subprocess.run([*WALTER_MEMORY, "runs", "show", meta["run_id"]], capture_output=True, text=True, timeout=30)
    try:
        return ((json.loads(r.stdout).get("run") or {}).get("origin") or {}).get("channel", "owner") == "owner"
    except (ValueError, AttributeError):
        return False


@mcp.tool()
def voice_call(reason: str, when: str = "", ctx: Context | None = None) -> str:
    """Call Monsieur on Telegram, by voice, from Walter's own Telegram account (a real private call; the voice is the
    Router's speech-to-speech model, the conversation continues his Telegram chat with Walter). Only when he asked
    for it (« appelle-moi », « appelle-moi quand tu auras fini » → call this when the work is done) — never on your
    own initiative, never anyone else. `reason` = why, in a few words (said when he picks up). `when` empty = now;
    a time (ISO with offset, e.g. 2026-12-10T08:00:00+07:00) = a reminder by call at that time (« réveille-moi à
    8h », « dans dix minutes »), kept by Walter's scheduler; if he does not pick up, the reminder is written to him.
    Answers whether the call was placed or scheduled, or why not (feature off, account signed out, call policy)."""
    reason = " ".join((reason or "").split())[:300]
    if not reason:
        return json.dumps({"ok": False, "error": "reason required"})
    if not _owner_run(ctx):
        return json.dumps({"ok": False, "error": "voice calls only reach the owner from his own conversations"})
    if when.strip():
        return task_create(goal=f"Appeler Monsieur : {reason}", remind_at=when.strip()[:40], remind_via="call",
                           source="voice_call", ctx=ctx)
    meta = _run_meta(ctx)
    key = f"mcp:{meta.get('run_id') or 'direct'}:" + hashlib.sha256(reason.encode()).hexdigest()[:12]
    try:
        r = subprocess.run(["walter-voice", "call", "--trigger", "owner_request", "--reason", reason, "--key", key,
                            "--json"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return json.dumps({"ok": False, "error": f"voice door unreachable ({type(e).__name__})"})
    return (r.stdout or r.stderr).strip()[-1500:] or json.dumps({"ok": False, "error": f"exit {r.returncode}"})


@mcp.tool()
def task_update(task_id: str, status: _choices(*TASK_STATUSES) = "", progress: dict | None = None, result: dict | None = None,
                note: str = "") -> str:
    """Record where a durable task stands, so it can be resumed later from any conversation: `progress` (what is done,
    what remains, the next step — merged key by key), a short `note` (a finding, a failure and its cause), `result`
    when it is finished, and its status: open (being worked on), suspended (waiting: say for what in the note), done,
    failed, cancelled. Task ids come from tasks_list or from the Tasks block of your context. Never a secret."""
    if not task_id or (status and status not in TASK_STATUSES):
        return json.dumps({"ok": False, "error": "task_id required; status: open, suspended, done, failed or cancelled"})
    spec = {"task_id": task_id[:80], "status": status or None, "progress": progress if isinstance(progress, dict) else None,
            "result": result if isinstance(result, dict) else None, "note": (note or "")[:300] or None}
    if len(json.dumps(spec, ensure_ascii=False, default=str)) > 20000:
        return json.dumps({"ok": False, "error": "too large: keep progress and result to what is needed to resume"})
    r = subprocess.run([*WALTER_MEMORY, "tasks", "update"], input=json.dumps(spec, ensure_ascii=False, default=str),
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return f"Walter Memory error: {(r.stderr or r.stdout).strip()[-800:]}"
    return r.stdout.strip()


DEVBOARD_FIELDS = ("status", "title", "module", "owner", "change", "deadline", "decision_link")


@mcp.tool()
def devboard_correct(ref: str, field: str, value: str, reason: str) -> str:
    """Correct a card of the development board (ops/devboard), only when the owner reports a wrong card — never on
    your own inference. ref = "W-12"; field = status (waiting_owner|in_progress|paused|done|abandoned) |
    title | module | owner | change | deadline (YYYY-MM-DD, "" to clear) | decision_link (a decision anchor);
    reason = his words. The correction wins over every later reading of the agents' sessions."""
    if field not in DEVBOARD_FIELDS:
        return json.dumps({"ok": False, "error": f"field: one of {', '.join(DEVBOARD_FIELDS)}"})
    spec = {"ref": (ref or "").strip()[:20], "field": field, "value": (value or "")[:2000],
            "reason": (reason or "")[:500], "by": "owner"}
    r = subprocess.run(["walter-devboard", "correct"], input=json.dumps(spec, ensure_ascii=False),
                       capture_output=True, text=True, timeout=60)
    return (r.stdout or r.stderr).strip()[-2000:]


@mcp.tool()
def memory_search(query: str, limit: int = 10, source: str = "", since: str = "", until: str = "",
                  evidence_only: bool = False, history: bool = False) -> str:
    """Unified search over everything W.Alter has observed and learned: knowledge (derived memories) AND original
    evidence (messages with W.Alter, Beeper chats, e-mails, calendar, files' extracted text), each result with its
    source and date. Full-text + semantic + rerank. evidence_only=True skips derived knowledge (raw history only).
    since/until: ISO dates. Prefer this to find *when/where/who said what*; memory_recall for synthesised facts.
    Each result has `typed_ref` (kind/ref_id unchanged): event:… → memory_events(event_id=…), derived:… →
    memory_view(key=…), object:… → vault_get(object_id=…). history=True also reads pre-V1 interpretations (archived memory generations), each marked as such."""
    lim = max(1, min(int(limit), 50))
    res = _mem_http("POST", "/v1/search", payload={
        "query": query, "limit": lim,
        "sources": [source] if source else None,
        "since": since or None, "until": until or None,
        "include_derived": not evidence_only, "rerank": True, "history": history, "cloud_safe": True,
    }, timeout=60.0)
    if res is not None:
        return json.dumps(res, ensure_ascii=False, default=str)
    args = ["search", query, "--limit", str(lim), "--rerank", "--cloud-safe"]
    if history:
        args.append("--history")
    for flag, value in (("--source", source), ("--since", since), ("--until", until)):
        if value:
            args += [flag, value]
    if evidence_only:
        args.append("--no-derived")
    return _walter_memory(*args, timeout=90)


@mcp.tool()
def memory_context(query: str, include_profile: bool = False, history: bool = False) -> str:
    """Ready-to-use memory context for a request: the owner's durable rules in force, Kardex card of people named in
    it, relevant knowledge (deduplicated), pointers to consolidated views (memory_view), and original sources when the
    request is about who/when/what was said. Budgeted (~2k tokens), cloud-safe. Call this first when answering
    anything personal; then go deeper with memory_view / memory_search / person_lookup. history=True also reads
    pre-V1 interpretations, marked « pré-V1 »."""
    if _DOOR:
        return json.dumps(_external_memory_port({"query":query}),ensure_ascii=False)
    if not history:
        res = _mem_http("POST", "/v1/context", payload={
            "query": query, "include_profile": include_profile, "caller": f"mcp-{CLIENT_TAG}", "cloud_safe": True,
        }, timeout=90.0)
        if isinstance(res, dict) and isinstance(res.get("text"), str):
            return res["text"]
    args = ["context", query] + ([] if include_profile else ["--no-profile"]) + (["--history"] if history else [])
    return _walter_memory(*args, timeout=120)


@mcp.tool()
def memory_learn(statement: str, proof: list[str], kind: str = "fact") -> str:
    """Record in Walter Memory a durable fact you just read in an original (a message, an e-mail, a document), without
    waiting to be asked — when it is new or more precise than what memory_context / memory_search returned (an
    address, a date, a name, a decision, a preference of Monsieur or of someone close). `statement` = one sentence that
    stands alone (who, what, when); `proof` = the event ids you read it in (memory_events gives them; at least one);
    kind = fact | preference | commitment | decision | goal | constraint. It goes through Memory's normal write gate
    (privacy, reconciliation: an identical known fact becomes a confirmation, properties of the people and places).
    Never a credential, never a guess or an interpretation: only what the original says. Recorded as reported by
    W.Alter, never as Monsieur's word."""
    if _EXTERNAL:
        from walter_platform.dot_access import proof_id
        ids=[proof_id(x) for x in proof or []]
        if not ids or not all(ids):
            return json.dumps({"status":"refused","why":"valid event proof required"})
        proof=sorted(set(ids))
        if not _external_memory_port({"op":"proof","proof":proof}).get("visible"):
            return json.dumps({"status":"refused","why":"event proof is not readable under this profile"})
    args = ["learn", statement, "--kind", kind or "fact", "--caller", CLIENT_TAG if _DOOR else "walter-engine"]
    for p in proof or []:
        args += ["--proof", str(p)]
    return _walter_memory(*args, timeout=90)


@mcp.tool()
def memory_correct(said: str, correction: str, target: str = "", kind: str = "correction") -> str:
    """Apply a correction Monsieur makes in this conversation to his memory: a fact, a misread event, a wrong
    attribution, a preference, obsolete information, a relation, a connection, an interpretation, a hypothesis or a
    deep understanding. `said` = his own words, verbatim (checked against his messages: never correct in his name what
    he did not say); `correction` = what is true now, one sentence that stands alone; `target` = what it corrects:
    item:<id> (a memory_search typed_ref derived:<id> → item:<id>), event:<id> (a misread / misattributed event: the
    knowledge drawn from it is contested), or an understanding point <view key>#P<n> or #<its words> (memory_view key,
    e.g. entity:owner/parcours#P2, a connection by its words); empty = recorded, reconciliation links it later.
    Nothing is erased: the former version stays dated in the history; what rests on it is marked for a targeted
    reconsideration (no full rebuild) and shows the correction meanwhile. Find the target first (memory_view, memory_search)."""
    return _walter_memory("correct", "--said", said, "--correction", correction,
                          *(["--target", target] if target else []), "--kind", kind or "correction", timeout=90)


@mcp.tool()
def memory_view(key: str = "", query: str = "", depth: str = "overview", max_tokens: int = 1500, at: str = "",
                dimension: str = "", entity: str = "") -> str:
    """Walter Memory's consolidated views (Memory V1), rebuilt from current knowledge and evidence: a subject of work
    (g1:subject:…), an episode (episode:…: hypotheses keep their status — candidate / probable / confirmed), a period
    (period:day:YYYY-MM-DD, period:week:YYYY-Www, period:month:YYYY-MM). Give `key` to read one at a depth: index
    (one line) · overview (budgeted current state) · synthesis (how it evolved) · details (every item with stage and id)
    · sources (what it is built from: knowledge, observations, sub-views, with event ids for memory_events)
    · state (a project's current state, key project:<name> e.g. project:walter or « Walter Memory »: state, goals
    open/blocked/done, decisions in force, recent changes, unresolved contradictions, known next steps, sub-projects'
    important news; every line dated with its provenance; `at`=YYYY-MM-DD for the state as it was then; key owner =
    the owner's rules in force, dated states, goals by their evidence, states to re-check; key now = where, agenda,
    open work, the freshness of personal knowledge and why it is late, each with its freshness; key me = both,
    « où en suis-je »; key person:<name or id> = the relation with one person: who they are, what is known of the
    relation by who says it (the person / the owner / the data / a hypothesis), recent changes, exchanges as measures,
    commitments, possible follow-ups (nothing is created), contexts, measured rhythm, replaced information; a name
    shared by several people lists them, never merged). Key
    derived:<id> (a memory_search `typed_ref`) reads one knowledge item with its evidence. Give `query` instead to
    find the views closest to some words. Give `dimension` (e.g. « santé », « préférences et centres d'intérêt », or
    a sub-dimension) for the knowledge of that dimension and of everything that details it (any depth), each item once
    with every dimension it belongs to, grouped by sub-dimension; `entity` = owner, an id or a name to keep only what is
    about it; dimension="*" lists the hierarchy. Cloud-safe: local-only views are never returned."""
    if dimension:
        if dimension.strip() == "*":       # bounded by max_tokens (13/12/2026: the whole tree was 116 000 characters)
            tree = _walter_memory("dimensions", "tree", timeout=60)
            budget = max(400, min(int(max_tokens), 8000)) * 4
            if len(tree) <= budget or tree.startswith("Walter Memory error:"):
                return tree
            lines, kept, used = tree.splitlines(), [], 0
            for line in lines:
                if used + len(line) + 1 > budget:
                    break
                kept.append(line)
                used += len(line) + 1
            return ("\n".join(kept) + f"\n… {len(lines) - len(kept)} more lines (max_tokens). One branch: "
                    'memory_view(dimension="<name>"); the base dimensions: module_index("memory", "dimensions").')
        return _walter_memory("dimensions", "show", dimension, *(["--entity", entity] if entity else []),
                              "--limit", str(max(5, min(int(max_tokens) // 40, 120))), timeout=60)
    if key:
        d = depth if depth in ("index", "overview", "synthesis", "details", "sources", "state") else "overview"
        return _walter_memory("views", "read", key, "--depth", d, "--max-tokens", str(max(100, min(int(max_tokens), 8000))),
                              *(["--at", at] if at and d == "state" else []),
                              *(["--json"] if d == "sources" else []), timeout=60)
    return _walter_memory("views", "find", "--query", query or "", timeout=60)


@mcp.tool()
def finance_query(merchant: str = "", category: str = "", text: str = "", since: str = "", until: str = "",
                  nature: str = "", currency: str = "", min_amount: float | None = None,
                  max_amount: float | None = None, group_by: str = "", limit: int = 30) -> str:
    """Precise questions on the owner's bank transactions (today his Revolut statement 2018→), computed on the VM:
    the statement itself never leaves it. Answer = totals per currency (spent_or_sent / received), optional groups
    (group_by = month | year | category | merchant | currency | nature) and, only when a filter narrows the question,
    the matching operations (date, amount, merchant as written, category, nature; newest first, at most 100).
    Filters: merchant (words of its name, e.g. "netflix"), category (courses, transport, livraison de repas,
    restaurants et cafés, abonnements et contenus, IA cloud et outils, achats en ligne, voyages et hébergement,
    santé et pharmacie, bars et sorties, espèces, frais bancaires, non classé…), text (description or transfer
    counterparty), since/until (YYYY-MM-DD), nature (achat, retrait, frais, remboursement, revenu, virement_sortant,
    virement_entrant, cashback; interne/conversion for moves between his own accounts, otherwise excluded), currency
    (EUR, THB, CAD…), min_amount/max_amount (absolute). Use it for « combien ai-je dépensé en … », « quand ai-je payé
    … », « mes abonnements » (with memory_view key="finances" for the overview). A transfer between his own accounts
    is never spending; a purchase does not prove he still owns the object."""
    args = ["finances", "query", "--limit", str(max(0, min(int(limit), 100))), "--actor", "mcp"]
    for flag, value in (("--merchant", merchant), ("--category", category), ("--text", text), ("--since", since),
                        ("--until", until), ("--nature", nature), ("--currency", currency), ("--group-by", group_by)):
        if value:
            args += [flag, str(value)]
    for flag, value in (("--min-amount", min_amount), ("--max-amount", max_amount)):
        if value is not None:
            args += [flag, str(value)]
    return _walter_memory(*args, timeout=90)


@mcp.tool()
def finance_totals(merchant: str = "", category: str = "", text: str = "", since: str = "", until: str = "",
                   nature: str = "", currency: str = "", min_amount: float | None = None,
                   max_amount: float | None = None, group_by: str = "") -> str:
    """The owner's bank aggregates only (same filters as finance_query): totals per currency and groups (group_by =
    month | year | category | merchant | currency | nature), never a single operation — safe for any model and for
    investigations (Monsieur 06/12/2026: targeted aggregates for authorised investigations, raw bank data stays on
    the VM). E.g. money exchanged with a person: text="<name>", group_by="year"."""
    args = ["finances", "query", "--limit", "0", "--actor", "mcp-totals"]
    for flag, value in (("--merchant", merchant), ("--category", category), ("--text", text), ("--since", since),
                        ("--until", until), ("--nature", nature), ("--currency", currency), ("--group-by", group_by)):
        if value:
            args += [flag, str(value)]
    for flag, value in (("--min-amount", min_amount), ("--max-amount", max_amount)):
        if value is not None:
            args += [flag, str(value)]
    return _walter_memory(*args, timeout=90)


@mcp.tool()
def person_lookup(name: str) -> str:
    """Kardex social card for a person (name, alias, handle or phone): their accounts across networks, relationship
    metrics with the owner (volume, who initiates, reply latencies, first/last contact), measured communication changes,
    what Kardex knows (respecting mention policies), shared groups, recent interactions, media counts.
    Only facts measured or stated with evidence; deviations are observations, never causes."""
    return _walter_memory("social","person",name,"--cloud-safe",timeout=60)


# Allowed values carried by the tool's contract (its input schema), so every map generated from it can show them;
# the tool itself also reads the common spellings (desc/asc), 27/11.
EventsOrder = _choices("newest", "oldest")


@mcp.tool()
def memory_events(text: str = "", source: str = "", event_type: str = "", thread_id: str = "", since: str = "",
                  until: str = "", order: EventsOrder = "newest", event_id: str = "", limit: int = 20,
                  cursor: str = "", person: str = "", direction: str = "", count: bool = False,
                  group_by: str = "") -> str:
    """Read W.Alter's canonical event history (what actually happened: messages, conversations with W.Alter,
    e-mails, calendar, files...). Exact substring search on content; filters: source = one source (beeper, gmail,
    calendar, vault, walter, claude_code, codex…) or a group: "people" = the owner's exchanges with humans on any
    channel (never W.Alter, an agent, a bot or a service: those authors and threads are excluded), "agents" = his conversations with W.Alter's agents (there his own prompts are
    message.received); event_type = an exact type (message.received = written to the owner, message.sent = by him,
    email.received…) or a family ("message.*" = every message.<x> type); an unknown type answers the valid names.
    « Mes derniers messages reçus » = event_type="message.received", source="people". thread_id,
    since/until (ISO). order="oldest" for the first events (« le tout premier message sur X »), "newest" by default.
    Answer = compact list (event_id, date, source, a window of the content around `text`); event_id="…" (or
    "event:…") returns that one event in full, with `typed_ref` and `reply_to_event_id` when the replied message is
    readable. A truncated conversation answers `cursor`: pass it back as is to read the next page. A message with files carries `attachments` [{object_id, kind, mime, name, derived_kind,
    text}] — e.g. a voice note's transcript, a PDF's text (vault_get for the bytes, vault_search(thread=…) for all the
    files of a conversation). person = a name or entity id (their messages + the owner's in their direct
    conversations); direction = sent (by the owner) | received. count=true answers numbers only, computed in SQL with
    the same filters (count, first, last, and per group_by = comma list of year, month, week, day, source, type,
    thread, direction, author): use it for « combien… », never read messages to count them.
    Use memory_search for synthesised knowledge, this for the original record. Rows follow
    Walter Memory's privacy policy for cloud readers (the owner's cloud ceiling); credentials are never exposed."""
    o = {"newest": "desc", "desc": "desc", "oldest": "asc", "asc": "asc"}.get(str(order or "newest").strip().lower())
    if not o:
        return json.dumps({"error": "order: newest (or desc) | oldest (or asc)"})
    args = ["events", "--limit", str(max(1, min(int(limit), 200))), "--cloud-safe", "--order", o]
    for flag, value in (("--text", text), ("--source", source), ("--type", event_type), ("--thread", thread_id),
                        ("--since", since), ("--until", until), ("--id", event_id), ("--cursor", cursor),
                        ("--person", person), ("--direction", direction), ("--group-by", group_by)):
        if value:
            args += [flag, value]
    if count:
        return _walter_memory(*args, "--count", timeout=60)
    if not event_id:   # one event asked (limit=1, « the very first… »): its text whole, within the answer budget
        args += ["--compact", "16000" if int(limit) <= 1 else "500"]
    return _walter_memory(*args, timeout=60)


@mcp.tool()
def logs_search(query: str = "", runtime: str = "", event_type: str = "", tool: str = "", session: str = "",
                since: str = "", until: str = "", limit: int = 20) -> str:
    """walter-logs: search what Walter's agents DID in past sessions, any runtime (Walter Engine, Claude
    Code, Codex; earlier Hermes and DSH sessions): user/assistant messages, reasoning, tool calls with their full arguments, tool results in full,
    compaction summaries. Words (full-text, accent-insensitive) or an exact string (paths, error messages, ids).
    Filters: runtime (hermes, claude_code, codex, dsh), event_type (user/message, assistant/message,
    assistant/reasoning, tool/call, tool/result, compaction/summary), tool (e.g. terminal, Bash, walter_route),
    session (id or part of it; a session is a walter-logs session id such as claude_code/vm/<uuid>), since/until
    (ISO). Each hit has a ref 'session#seq': pass it as is as `ref` to logs_timeline (the surrounding flow) or
    logs_get (the full event). Secrets are masked; local-only content is hidden."""
    if _EXTERNAL:
        return json.dumps(_external_memory_port({"op":"logs","args":{"query":query,"event_type":event_type,
            "tool":tool,"since":since,"until":until,"limit":limit}}),ensure_ascii=False)
    args = ["logs", "search", query, "--limit", str(max(1, min(int(limit), 100))), "--cloud-safe"]
    for flag, value in (("--runtime", runtime), ("--type", event_type), ("--tool", tool), ("--session", session),
                        ("--since", since), ("--until", until)):
        if value:
            args += [flag, value]
    return _walter_memory(*args, timeout=60)


@mcp.tool()
def logs_timeline(session: str = "", seq: int = -1, before: int = 5, after: int = 15, event_type: str = "",
                  max_chars: int = 600, ref: str = "") -> str:
    """walter-logs: the flow of one agent session in order (message → reasoning → tool call → result → answer...).
    ref: a logs_search ref 'session#seq' (or log:session#seq), as is — or session (id or part of it) + seq (anchor
    event, -1 = the latest events); before/after: how many events around it; event_type: only one type; max_chars:
    text per event (logs_get for the full text)."""
    if not (ref or session):
        return json.dumps({"error": "invalid_request", "message": "pass ref='session#seq' from logs_search, or session"})
    head = ["--ref", ref] if ref else [session]
    args = ["logs", "timeline", *head, "--before", str(max(0, min(int(before), 100))),
            "--after", str(max(0, min(int(after), 200))), "--max-chars", str(max(80, min(int(max_chars), 5000))),
            "--cloud-safe"]
    if int(seq) >= 0 and not ref:
        args += ["--seq", str(int(seq))]
    if event_type:
        args += ["--type", event_type]
    return _walter_memory(*args, timeout=60)


@mcp.tool()
def logs_get(session: str = "", seq: int = -1, ref: str = "") -> str:
    """walter-logs: one event in full (e.g. a complete tool result or reasoning), with the linked tool call/result.
    ref: a logs_search ref 'session#seq' (or log:session#seq), as is — or session + seq."""
    if ref:
        return _walter_memory("logs", "get", "--ref", ref, "--cloud-safe", timeout=60)
    if not session or int(seq) < 0:
        return json.dumps({"error": "invalid_request", "message": "pass ref='session#seq' from logs_search, or session and seq"})
    return _walter_memory("logs", "get", session, "--seq", str(int(seq)), "--cloud-safe", timeout=60)


@mcp.tool()
def vault_search(text: str = "", kind: _choices("image", "screenshot", "video", "audio", "document", "archive") = "",
                 source: str = "", thread: str = "", event_id: str = "",
                 since: str = "", until: str = "", limit: int = 20) -> str:
    """Search the Raw Vault: every raw file of the user's life that is not text (photos, pictures, screenshots,
    videos, voice notes, scanned or received documents: quotes, invoices, PDFs). Matches file names and derived text (OCR/transcripts/captions); empty text lists
    the newest permitted metadata. kind: image|screenshot|video|audio|document|archive. thread: the files of one
    conversation (a thread_id from memory_events), oldest first — « the voice notes of conversation X » =
    vault_search(kind="audio", thread=X); event_id: the files of one message. since/until: ISO dates (capture time).
    Each result carries its derived text (derived_kind transcript|extract|ocr|caption). Objects follow Walter
    Memory's privacy policy for cloud readers (same rule as memory_events). Each result has `object_id` and
    `typed_ref` (object:…) for vault_get."""
    args = ["media", "search", "--limit", str(max(1, min(int(limit), 100))), "--cloud-safe"]
    for flag, value in (("--kind", kind), ("--source", source), ("--thread", thread), ("--event", event_id),
                        ("--since", since), ("--until", until)):
        if value:
            args += [flag, value]
    return _walter_memory(*args, "--", text, timeout=60)


@mcp.tool()
def vault_get(object_id: str, dest_dir: str = "/tmp/walter-vault") -> str:
    """Download one Raw Vault file (by id, object:<id> or sha256) to a local directory on the W.Alter VM,
    integrity-checked.
    Returns the local path. Restricted objects are refused before any download or directory creation."""
    return _walter_memory("objects", "get", object_id, "--dest-dir", dest_dir, "--cloud-safe")


@mcp.tool()
def vault_put(path: str, source: str = "", captured_at: str = "", links: list[str] | None = None) -> str:
    """Store a local file (path on the W.Alter VM) in the Raw Vault, once (deduplicated by content).
    source: where it comes from (default: the client name). captured_at: ISO date if known.
    links: typed references to attach people, messages and conversations: ["entity:<uuid>" (person_lookup),
    "event:<id>" (memory_events), "thread:<id>"]; older link forms (type:id) are still accepted."""
    args = ["objects", "put", path, "--source", source or CLIENT_TAG]
    if captured_at:
        args += ["--captured", captured_at]
    for link in links or []:
        args += ["--link", link]
    return _walter_memory(*args)


@mcp.tool()
def browser_session(site: str, session: str = "", verify: bool = True,
                    engine: _choices("camoufox", "chromium") = "camoufox") -> str:
    """Open (or refresh) a Camoufox browser session logged in as the owner on a site (google, meta, linkedin, x…; see
    browser_sites), so you can use a web interface on the owner's behalf. A session the site still accepts is kept as it is
    (reused=true); otherwise their current Brave cookies are copied from the Mac, decrypted and injected server-side.
    Only metadata comes back, never a value. authenticated: true = proven, false = refused (follow `action`, do not
    retry in a loop), null = not proven (`reason`): look at the page before relying on it.
    Then drive the browser with the Camoufox HTTP API on 127.0.0.1:9377 (/tab/new, /tab/navigate, /tab/snapshot,
    /tab/click, /tab/keyboard-type, /tab/fetch-binary, /tab/close) using userId = the returned session name.
    session: [a-z0-9_-] name, default '<site>-me'. Call again whenever the site shows a sign-in page.
    engine: "camoufox" (Firefox, default) or "chromium" (CloakBrowser stealth Chromium, API on 127.0.0.1:9378) when a
    site needs Chromium (Chrome-only features, React DevTools hooks, a site that rejects Firefox). Same exit and rules."""
    import browser_auth
    try:
        return json.dumps(browser_auth.login(site, session, client=CLIENT_TAG, verify=verify, engine=engine),
                          ensure_ascii=False)
    except Exception as e:
        return json.dumps({"ok": False, "error": type(e).__name__, "cause": browser_auth.explain(e), "site": site},
                          ensure_ascii=False)


@mcp.tool()
def browser_sites() -> str:
    """Sites browser_session can log into (name → cookie domains, login check URL). Add one in
    /opt/walter-core/browser_sites.json (no secret in it)."""
    import browser_auth
    return json.dumps(browser_auth.sites(), ensure_ascii=False)


@mcp.tool()
def walter_health() -> str:
    """Is everything working? Status and health of the W.Alter stack: core services, Walter Engine and its Telegram door, deploy freshness (services
    running code older than the code on disk), context preflight (health, plans decided without their model in the
    last 30 min), Walter Memory model-call failures per processor, memory health score, model router, disk."""
    out = []
    units = _stack_units()
    states = subprocess.run(["systemctl", "is-active", *units], capture_output=True, text=True).stdout.split()
    out += [f"{u}: {s}" for u, s in zip(units, states)]
    # the engine's unit: walter-engine (native, 17/11) unless the rollback re-enabled dsh-web
    unit = "dsh-web" if subprocess.run(["systemctl", "is-enabled", "walter-engine"], capture_output=True,
                                       text=True).stdout.strip() != "enabled" else "walter-engine"
    eng = subprocess.run(["systemctl", "is-active", unit, "walter-telegram"], capture_output=True, text=True)
    out.append(f"walter engine ({unit}) / telegram door: " + " / ".join(eng.stdout.split()))
    try:  # SOCLE A8: a service running old code looked healthy for 4 h on 2026-11-11
        r = subprocess.run(["walter", "deploy", "check", "--json"], capture_output=True, text=True, timeout=120)
        d = json.loads(r.stdout)
        out.append("deploy: all services run the code on disk" if not d["stale"] else
                   f"deploy: STALE {len(d['stale'])} — " + ", ".join(
                       f"{u} ({(d.get('repair_plan') or {}).get(u, '?')})" for u in d["stale"])
                   + ("" if d.get("repair_enabled") else " | auto-restart off (core config deploy.toml)"))
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        out.append("deploy: no report")
    try:  # context preflight: answering, and the share of plans decided without their model (30 min)
        from datetime import datetime, timedelta, timezone
        from walter_platform import instance
        try:
            ok = httpx.get("http://127.0.0.1:8897/health", timeout=5).json().get("ok")
        except Exception:  # noqa: BLE001
            ok = False
        now = datetime.now(timezone.utc)
        rows = []
        for day in sorted({(now - timedelta(minutes=30)).date(), now.date()}):
            p = Path(instance.root()) / "state" / "context" / "shadow" / f"preflight-{day.isoformat()}.jsonl"
            if p.exists():
                rows += [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
        recent, bad = 0, 0
        for row in rows:
            at = datetime.fromisoformat(str(row.get("at")).replace("Z", "+00:00"))
            at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
            if now - at <= timedelta(minutes=30):
                recent += 1
                dec = ((row.get("plan") or {}).get("decision") or {})
                bad += bool(dec.get("degraded") or dec.get("error"))
        out.append(f"context preflight: {'ok' if ok else 'NOT ANSWERING'}, degraded plans 30 min: {bad}/{recent}"
                   + (" — DEGRADED" if bad >= 2 and bad >= 0.3 * recent else ""))
    except (OSError, ValueError, TypeError):
        out.append("context preflight: no report")
    try:  # Walter Memory: model calls failing per processor (severity error), decisions taken by fallback
        r = subprocess.run(["/usr/local/bin/walter-memory", "health"], capture_output=True, text=True, timeout=120)
        h = json.loads(r.stdout)
        mc = [p for p in h.get("problems", []) if p.startswith("model_calls:")]
        tr = [p for p in h.get("problems", []) if p.startswith("triage:")]
        out.append(("memory model calls: ok (30 min)" if not mc else "memory model calls: FAILING — " + "; ".join(p[:160] for p in mc[:4]))
                   + (" | " + tr[0][:120] if tr else ""))
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        out.append("memory model calls: no report")
    try:
        from walter_platform import instance
        summary = json.loads((Path(instance.root()) / "logs/memory-autopilot/latest.json").read_text())["summary"]
        out.append(f"memory autopilot: {summary.get('severity')} score={summary.get('score')} "
                   f"errors={summary.get('errors')} warnings={summary.get('warnings')}")
    except (OSError, KeyError, ValueError, ImportError):
        out.append("memory autopilot: no report")
    try:  # Walter Router (model choice per task): fed, fresh, providers reachable
        r = subprocess.run(["walter-router", "health"], capture_output=True, text=True, timeout=30)
        h = json.loads(r.stdout)
        line = "walter-router: ok" if h["ok"] else "walter-router: KO — " + "; ".join(h["issues"][:3])
        if h.get("warnings"):
            line += " | avertissements : " + "; ".join(w[:90] for w in h["warnings"][:2])
        out.append(line)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        out.append("walter-router: no health report")
    st = os.statvfs("/")
    out.append(f"disk /: {100 - st.f_bavail * 100 // st.f_blocks}% used, {st.f_bavail * st.f_frsize >> 30} GiB free")
    return "\n".join(out)


from walter_capabilities import register as register_capabilities
register_capabilities(mcp, CLIENT_TAG, local_control="--http" not in sys.argv)

# Every module presents itself (level 0) in one layer composed by walter-context from the module contracts, for the
# tools this server really exposes; it replaces the router brief alone. Fixed for the life of the server process.
# A client may list a core toolset and the one-line (M0) module layer (config/toolsets.toml, lot 3 2026-11-07); the
# layer is composed for every tool this server can run, listed or reachable through walter_call.
from walter_capabilities import apply_toolset, client_profile, module_layer, toolset_note  # noqa: E402
_LAYER = module_layer(sorted(t.name for t in mcp._tool_manager.list_tools()), _PROFILE["module_layer"])
_LAYER = _LAYER or router_brief()  # fallback: the router's own brief, as before the module layer
_HIDDEN = apply_toolset(mcp, _PROFILE["toolset"], sealed=_PROFILE.get("sealed",False))
if _DOOR:
    _LAYER += "\nUse the native Context pack and scoped evidence for relevant owner requests. Journal the user-visible incoming/final messages and a short, shareable summary of decisions for each Walter turn, never private reasoning."
_LAYER = "\n\n".join(x for x in (_LAYER, toolset_note(_HIDDEN)) if x)
if _LAYER:
    mcp._mcp_server.instructions = BASE_INSTRUCTIONS + "\n\n" + _LAYER

# One lock per declared resource (lot 3e): two calls on the same browser session, device, chat, task or skill never
# interleave, whichever client process makes them. Installed before the policy so a refused call never waits.
from walter_platform import capabilities as _capabilities  # noqa: E402
_capabilities.install_locks(mcp)

# Walter's one execution policy (core/security, lot E3): a call it refuses never reaches a tool, whatever the client.
sys.path.insert(0, str(Path(__file__).resolve().parent / "security"))
from walter_security import mcp_guard  # noqa: E402
mcp_guard.install(mcp, CLIENT_TAG)


if __name__ == "__main__":
    if "--http" in sys.argv:
        mcp.settings.host = "127.0.0.1"
        mcp.settings.port = int(os.environ.get("WALTER_CORE_PORT", "8931"))
        mcp.run(transport="streamable-http")
    else:
        mcp.run()
