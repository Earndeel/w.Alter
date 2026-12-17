---
name: walter-devboard-reading-recovery
description: Use when Portal missions stop appearing because Walter's Devboard reader is paused or the Claude account n°2 grant is failing, and you need to restore and verify ingestion on Monsieur's VM.
---

## Confirm the reader is stalled

- Check `walter-devboard status | python3 -c 'import json,sys; print(json.load(sys.stdin)["text"])'` and `journalctl -u walter-devboard-due.service --since '1 hour ago' --no-pager`. Confirm that `devboard_reading` is paused behind a Claude n°2 `GrantError` or refresh failure before touching credentials. A stale board by itself is not an authentication diagnosis.
- Target router slot `claude-2` and grant `claude-subscription-2`. Do not replace account n°1.

## Have Monsieur authorize account n°2

1. Run `cd /walter/cognition/router && ./venv/bin/python llm/claude_login.py prepare claude-2`. Send the resulting authorization URL only to Monsieur. Ask him to open it in a private browser window, sign in to account n°2, authorize, and return the complete `code#state` response.
2. Run `prepare` only once per attempt. A fresh invocation replaces the pending flow in `$(walter instance path)/state/router/claude-2/pkce-flow.json`; if you regenerate the link, tell Monsieur to discard the old one. Do not print or inspect the contents of that state file to troubleshoot.
3. If the browser encounters a CAPTCHA or the Mac cannot verify its capture, hand off to Monsieur rather than retrying automated sign-in. Do not enable Apple Events JavaScript or automate retrieval of the sign-in email for this recovery.
4. From `/walter/cognition/router`, feed the returned response on stdin to `./venv/bin/python llm/claude_login.py exchange claude-2 --replace` and check its exit status. For interactive input, use `read -rs CODE; printf '%s' "$CODE" | ./venv/bin/python llm/claude_login.py exchange claude-2 --replace; rc=$?; unset CODE` and check `rc`. Do not paste the response as a literal shell argument or store it in notes, logs, or the skill. Verify the result is the intended Pro account n°2 before restarting ingestion; do not dump `session.json`.

## Restart ingestion and verify actual progress

1. Run `systemctl start --no-block walter-devboard-due.service`, then check `systemctl status walter-devboard-due.service --no-pager` and `journalctl -u walter-devboard-due.service --since '10 minutes ago' --no-pager`. A catch-up pass can run for more than ten minutes. Inspect it while it runs rather than interpreting a caller timeout as a failure or launching duplicate passes.
2. Check recent reading results: `docker exec walter-pg psql -U walter -d walter -Atc "select status, count(*) from devboard.readings where at > now() - interval '25 min' group by 1;"`. Use `status` and `at`, not `outcome` and `created_at`. Adjust the time window to the restart and confirm successful readings advance on repeated checks.
3. Check mission activity: `docker exec walter-pg psql -U walter -d walter -Atc "select ref, coalesce(project,'-'), status, jsonb_array_length(steps) from devboard.cards where last_activity_at > now() - interval '25 min' order by last_activity_at desc limit 20;"`. Treat this as evidence of recent activity, not proof that every returned card is new. Successful readings need not create cards if no session qualifies as a mission.
4. Report successful readings, any observed mission changes, and any remaining backlog separately. Let the normal ten-minute passes catch up once progress is verified. Record the outcome in `/walter/docs/DECISIONS.md` without authorization URLs, codes, or session material.
