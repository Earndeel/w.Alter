"""Backstop of Walter's one execution policy in the MCP server, for every client (lot E3).

The engine decides allow/ask/deny before it calls a Walter tool (plugins/policy); Claude Code and Codex ask through
their own permission prompts. Whatever the caller, a call the policy refuses (`deny`: secret files, secret-revealing
commands, a door's forbidden class, the generic `walter_call` judged as what it opens) is refused here too — so no
client, old or new, reaches a capability by another path. `ask` is the caller's to put to Monsieur; this server has
no answerer, so it never turns an ask into an allow on its own and never blocks one either.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from . import policy as _policy

log = logging.getLogger("walter.security")

_FALLBACK_READ_EXACT = frozenset({
    "memory_recall",
    "memory_reflect",
    "memory_search",
    "memory_events",
    "memory_context",
    "memory_view",
    "person_lookup",
    "skills_search",
    "skills_index",
    "skills_manifest",
    "skill_read",
    "walter_health",
    "walter_profile",
    "beeper_read",
    "vault_search",
})
_FALLBACK_READ_PREFIXES = ("logs_", "module_")


def _fallback_allowed(name: str) -> bool:
    return name in _FALLBACK_READ_EXACT or name.startswith(_FALLBACK_READ_PREFIXES)


def interface_of(p: dict, client: str) -> str:
    kind = p.get("mcp_clients", {}).get(client, "api")
    return {"engine": "web", "dev": "dev", "telegram": "telegram"}.get(kind, kind)


def _journal(row: dict) -> None:
    root = os.environ.get("WALTER_INSTANCE_ROOT") or _policy._instance_root()
    if not root:
        return
    try:
        d = Path(root, "state", "core", "security")
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        f = d / f"mcp-{time.strftime('%Y-%m-%d', time.gmtime())}.jsonl"
        with open(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a") as out:
            out.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **row}) + "\n")
    except OSError:
        pass


def check(p: dict, client: str, name: str, arguments: dict | None) -> dict:
    interface=interface_of(p,client)
    decision=_policy.decide(p,tool=f"mcp__walter__{name}",args=arguments or {},interface=interface,
                            home=os.environ.get("HOME","/root"))
    from walter_platform.dot_access import sealed
    try:
        configured=sealed(client)
    except (ValueError,KeyError,OSError):
        configured=False
    if interface!="external" and not configured:
        return decision
    def deny(rule):
        return {**decision,"decision":"deny","rule":rule,"reason":"opération refusée par le profil Dot"}
    if interface!="external":
        return deny("external.unconfigured")
    if str(decision.get("rule","")).startswith("never."):
        return decision
    try:
        from walter_platform.dot_access import rule
        violation=rule(client,name,arguments or {},session=os.environ.get("WALTER_EXTERNAL_LOG_SESSION"))
    except Exception:
        return deny("external.invalid_policy")
    if violation:
        return deny(violation)
    if name in ("memory_learn","finance_totals"):
        return {**decision,"decision":"allow","class":"read" if name=="finance_totals" else "record",
                "rule":"external.bounded_capability","reason":""}
    return decision if decision.get("decision")=="allow" else deny("external.restricted")


def install(mcp, client: str) -> None:
    """Wrap the server's tool dispatch: a refused call never reaches its tool."""
    from mcp.server.fastmcp.exceptions import ToolError
    try:
        p = _policy.load()
    except Exception as e:  # noqa: BLE001 — without the policy, refuse what could act (fail closed), keep reading
        log.warning("walter policy unreadable (%s): only read tools stay open", e)
        p = None
    manager = mcp._tool_manager
    original = manager.call_tool

    async def guarded(name, arguments, context=None, convert_result=False):
        if p is None:
            out = {"decision": "deny", "rule": "fallback", "class": "unknown", "tool": name,
                   "reason": "politique Walter illisible : seules les lectures restent ouvertes"}
            if not os.environ.get("WALTER_EXTERNAL_LOG_SESSION") and _fallback_allowed(name):
                out["decision"] = "allow"
        else:
            out = check(p, client, name, arguments)
        external=p is not None and interface_of(p,client)=="external"
        if external and name=="memory_learn" and os.environ.get("WALTER_EXTERNAL_PROOF_WRITE")!="1":
            out={**out,"decision":"deny","rule":"external.proof_process",
                 "reason":"use the isolated Dot proof writer"}
        if out["decision"]=="deny" or (external and out["decision"]!="allow"):
            _journal({"client": client, "tool": out["tool"], "class": out["class"], "rule": out["rule"]})
            raise ToolError(out["reason"])
        return await original(name, arguments, context=context, convert_result=convert_result)

    manager.call_tool = guarded
