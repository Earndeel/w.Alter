---
name: walter-mcp-access-audit
description: Use when auditing how Walter exposes MCP tools, comparing Engine and external-client context, or validating an authorized server-side access change on Monsieur's VM.
---

## Trace the actual execution paths

1. Run `readlink -f /opt/walter-core` and `git -C /walter/core status --short`. Confirm which checkout the running clients use before editing. Keep unrelated worktree changes out of the patch.
2. From `/walter/core`, run `grep -nE 'FastMCP|transport|stdio|client_profile|sealed' server.py walter_capabilities.py` and `sed -n '1,100p' engine/walter_engine/tools/mcp.py`. Distinguish the client transport, the server's advertised tools, and the policy that applies at call time. Engine itself uses a local stdio MCP client for tools; external clients need not run an Engine turn.
3. Trace automatic context separately from MCP tool calls. Run `grep -nE 'def _intake|memory_context|context_pack' engine/walter_engine/engine.py` and `grep -nE 'def memory_context|/v1/context|include_profile|MIN_WORDS' hooks/walter_hook.py`. Compare the Engine intake, the hook's `/v1/context` request, and `memory_context` in `server.py`. Seeing the same memory tool in two clients does not prove that they receive the same per-turn context, profile, or budget. Use a synthetic query and compare output structure rather than private content.

## Check every access layer

4. Inspect `config/toolsets.toml`, `walter_capabilities.py`, `security/policy.json`, `security/walter_security/mcp_guard.py`, `bin/walter-dot`, and `bin/walter-tools`. Record separately which tools are advertised, which authenticated identity and policy apply, what the entrypoint or gateway filters, and whether context and audit attribution are preserved. Do not infer permission from a tool listing or change policy to make a probe pass.
5. Smoke-test through the configured entrypoint for the client being audited, not only by launching `server.py` directly. Check tool discovery, one permitted read-only call with synthetic input, and the expected refusal for a restricted profile using a test fixture or a harmless denied call. Confirm that an unrecognized client does not inherit broader access. Where journaling applies, correlate a synthetic request marker with the expected identity in `walter_logs.sessions` and `walter_logs.events`; inspect metadata only and do not dump payloads or credentials.

## Validate and record the change

6. Run `cd /walter/core && timeout 600 bin/walter-core-test -q tests/test_dot_external.py tests/test_toolset.py security/tests`. Then run `timeout 600 bin/walter-core-test -q` from the same checkout. Preserve the test runner's exit status rather than piping it through `grep` or `head`. Compare unrelated failures against the pre-change baseline; do not call the suite green if it still has failures.
7. Preserve compatibility for untouched client profiles. Tests compare the exact profile dictionary: adding an optional key with a `None` value changes the return shape. Emit optional metadata only when configured, and retain regression coverage for restricted and unknown clients.
8. Update `docs/walter-dot.md` if the entrypoint contract changes. Review `git diff --check`, the file list, and the staged diff before committing only the authorized changes. `/walter/docs/DECISIONS.md` is in a separate checkout; do not sweep other sessions' edits into the core commit. Verify a fresh client invocation before claiming a change takes effect without a restart.
