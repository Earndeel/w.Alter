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
