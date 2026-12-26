---
name: walter-development-status-audit
description: Use when Monsieur asks where Walter development stands, what needs his decision, or whether a Devboard claim about an account or background job is still true.
---

## Use Devboard to find work, not to prove current health

1. Read the current session's injected `État de travail`, if present. Use `/walter/ops/devboard` and run `walter-devboard status`. Do not feed `$(walter path devboard 2>/dev/null || echo /walter/ops/devboard)` to `ls` or `cd`: on this VM the lookup emitted a JSON error on stdout, so the substitution contained both the error and fallback path. The CLI's failed readings are ingestion failures, not proof that Walter or a provider is down.
2. Inspect the cards read-only. Run from `/tmp` with `walter-python` and `psycopg`; read `/etc/walter/database.url` into the connection without printing it. Compare the total open backlog with recent activity, then read the `change` and `steps` of only the relevant `waiting_owner` cards to identify the actual decisions. A recent activity cutoff is a reporting filter, not a closure rule.

```sh
cd /tmp && walter-python - <<'PY'
import psycopg
with psycopg.connect(open('/etc/walter/database.url').read().strip()) as c:
    for row in c.execute("""
        select status, count(*) as total,
               count(*) filter (where last_activity_at > now()-interval '7 days') as recent
        from devboard.cards where status in ('in_progress','waiting_owner')
        group by status order by status
    """):
        print(row)
    for row in c.execute("""
        select ref, status, last_activity_at, left(coalesce(change,''),260)
        from devboard.cards where status in ('in_progress','waiting_owner')
          and last_activity_at > now()-interval '7 days'
        order by status, last_activity_at desc
    """):
        print(row)
PY
```

## Verify current claims against runtime evidence

- Check units individually so each result is labeled: `for u in walter-engine walter-telegram walter-llm walter-memory-gateway walter-skills; do printf '%s: ' "$u"; systemctl is-active "$u"; done`. Check disk with `df -h /`. Unit activity alone does not prove a Portal feature or provider works end to end.
- For a claim that Claude account 2 is stopped, check the dated recovery entry in `/walter/docs/DECISIONS.md` and correlate it with newer call outcomes in `/user/Lucas/logs/walter-llm.jsonl`. Start with `grep -F 'anthropic-pro-2' /user/Lucas/logs/walter-llm.jsonl | grep -v '"event": "selection"' | tail -20`. Inspect timestamps, callers and actual success/failure; selection is not a successful call, and an absence of failures without completed calls is not proof of recovery. State the time window checked and do not reproduce raw log records or account identifiers beyond the local routing alias.
- Verify a dependent job separately. For memory investigation, run `systemctl is-enabled walter-memory-investigate.timer`, `systemctl list-timers --all walter-memory-investigate.timer`, and `journalctl -u walter-memory-investigate.service --since '-14 h' --no-pager -o short-iso`. Look for actual stored work, remaining slices and reasons such as `waiting_capacity` or `owner_history_first`. An enabled timer or a healthy account does not prove progress; a capacity wait does not mean the account is broken.
- Report verified current operation, recent work, decisions for Monsieur, and stale or unverified cards separately. If runtime evidence contradicts a card, cite the newer evidence and call the card stale. Do not close cards or change services as part of a status audit.

## Audit Neon/Antigravity changes that are not in Git history

1. Treat Walter Memory session logs and Git history as incomplete. If Monsieur names Neon, query Antigravity's local index directly. Start with metadata only; don't dump conversation payloads or environment files.

```bash
cd "$HOME/.gemini/antigravity" || exit 1
python3 - <<'PY'
import sqlite3
with sqlite3.connect('file:conversation_summaries.db?mode=ro', uri=True) as db:
    for row in db.execute('SELECT conversation_id, title, step_count, last_modified_time, status FROM conversation_summaries ORDER BY last_modified_time DESC LIMIT 16'):
        print(*row, sep=' | ')
PY
```

2. For the relevant conversation ID, list artifacts with `ls -lt "$HOME/.gemini/antigravity/brain/$CID/"`. If the notes are incomplete, inspect the local index schema with `SELECT sql FROM sqlite_master WHERE name IN ('conversations_fts', 'conversations_fts_content');`. On the observed schema, locate conversation chunks with `SELECT c1,c2,c3,length(c13),length(c14) FROM conversations_fts_content WHERE c0=? ORDER BY c1`, binding the conversation ID. Read only the relevant excerpts locally. Use notes to identify candidate files, not as proof that changes landed.

3. Corroborate attribution in `/walter`: check `git -C "$repo" status --short`, `git -C "$repo" diff --stat HEAD`, and targeted `git -C "$repo" diff HEAD -- "$path"`. Inspect untracked paths separately; `git diff HEAD` omits them. List pre-change refs with `git -C "$repo" for-each-ref --sort=-creatordate --format='%(refname) %(creatordate:iso8601)' refs/walter-backup/checkpoints/` and check dated notes under `/user/Lucas/backups/changes/`. Match the checkpoint to the session before comparing. Don't attribute the entire dirty tree to Neon when other agents were active.

4. Separate current failures from baseline failures. In a private scratch directory, capture the full output and real exit status; a successful `grep`, `tail`, or `echo` is not a successful pytest run. Use test fixtures or approved isolated dependencies, not copied live credentials. From `/walter/cognition/memory` run:

```bash
timeout 2400 walter-python -m pytest -q -p no:cacheprovider --durations=15 tests > "$scratch/mem_full.txt" 2>&1
rc=$?
printf 'pytest/timeout exit=%s\n' "$rc"
awk '/^FAILED / {print $2}' "$scratch/mem_full.txt" > "$scratch/mem_failed_nodes.txt"
```

   Compare failed nodes against a verified pre-change checkpoint in a detached worktree: `git -C /walter/cognition/memory worktree add --detach "$scratch/mem_pre" "$checkpoint"`. From that worktree, verify that `walter-python -c 'import walter_memory; print(walter_memory.__file__)'` resolves inside it, then rerun the same node IDs with equivalent isolated settings. Record timeouts and collection failures separately. Remove the scratch worktree after the comparison. For Core, the working invocation from `/walter/core` was `env PYTHONPATH=/services/python/core/lib/python3.12/site-packages walter-python -m pytest -q -p no:cacheprovider tests`.

5. Rerun surprising failures individually before calling them reproducible. In particular, run `walter-python -m pytest -q -p no:cacheprovider tests/test_assimilation.py::test_without_a_change_no_model_is_asked_again_and_nothing_is_rewritten` from the Memory repo. If it fails in the suite but passes alone, report it as suite-only or intermittent pending investigation; don't infer that the anti-loop behavior is broken. Report separately what changed on disk, what tests establish, and what is actually loaded by the running service.
