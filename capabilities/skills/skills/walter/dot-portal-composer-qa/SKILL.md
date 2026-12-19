---
name: dot-portal-composer-qa
description: Use when debugging Dot Portal sends, file attachments, or stale drafts on Monsieur's persistent Browse Chromium session.
---

## Trace the failure before retrying

1. Start with `grep -nE 'input_not_filled|input_changed|not_confirmed|_dot_tab|_fill|_READ_JS|_SEND_JS' /walter/capabilities/browse/runtime/dot.py /walter/core/engine/walter_engine/dot.py`. Browse owns the live composer; the engine owns the Portal turn. Inspect `grep '"web/dot"' /user/Lucas/logs/walter-llm.jsonl | grep -v '"file"' | tail -12` locally and correlate with the affected journal under `/user/Lucas/state/core/engine/native/sessions/`. Do not copy prompts, attachments, or credentials into the report.
2. Treat `input_not_filled` as a pre-send composer failure. Treat `not_confirmed` as ambiguous: inspect the actual outgoing message before retrying. Dot can receive and act on a message whose text differs from the requested text, causing confirmation to fail after delivery. Retrying blindly can send twice.

## Probe the live page without sending

1. Check that no Dot turn is active and preserve any unrelated owner draft. Use `walter-python` with `sys.path.insert(0, '/walter/capabilities/browse/runtime')`, then `import dot`, `inf = dot.info('chatgpt')`, `e = dot._engine('chatgpt')`, and `tab = dot._dot_tab(e, 'chatgpt', inf['url'])`. Read with `e.evaluate(tab, dot._READ_JS, timeout=10)`. The tracked tab record is `/user/Lucas/state/browse/conversations/dot/chatgpt.tab.json`; `{}` only means no tracked tab. For browser health use `curl -fsS -m5 http://127.0.0.1:9378/health`, not `GET /tabs`, which is not a route.
2. Test warm and reopened tabs. Wait for composer readiness, not just navigation: the composer took 12–25 s to appear in this session. Poll after it appears as well; a saved draft was restored about 2 s later. A successful immediate fill/read is not sufficient. For a no-send attachment probe, use the page's `+` flow with disposable fixtures; verify attachment tiles, enabled Send when uploads finish, unchanged requested text, and a visible reason if the page rejects a file. Never click Send or press Enter in this probe.
3. Put cleanup in `finally` before inserting any test data. Clear the probe text and remove every probe attachment, then verify both are absent before closing. Closing a tab is not draft cleanup. After a stale-draft incident, reopen twice and watch for 20 s each time; confirm the composer stays empty and no probe attachments reappear. If cleanup fails, report that explicitly rather than handing the live composer back as clean.

## Guard the real send

- On a reopened tab, allow delayed draft restoration to settle. Replace composer text rather than appending; compare the normalized actual text with the requested text again immediately before submit. Use a bounded settle/read/refill loop (the session used up to three checks spaced 1.2 s apart); fail closed with `input_changed` if the value does not stabilize. Do not use a successful first read as permission to submit later, particularly after waiting for uploads.
- For a file-only send, require an empty composer immediately before using the page's Send button. For either send mode, verify requested files have finished attaching and surface upload rejection instead of silently sending an incomplete turn.

## Retest and deploy

1. Run `cd /walter/core/engine && timeout 600 walter-python -m pytest -q tests/test_dot_portal.py`. Check the exit status and output; don't pipe the command to `tail` and mistake its exit status for pytest's. Report a live no-send probe separately from end-to-end delivery.
2. Before restarting, inspect the latest relevant `turn/start` or `turn/end` marker in the affected engine session journals, not just the last JSONL event. For a Browse Dot runtime-only change, restart `walter-llm`; restart `walter-engine` as well only if its code changed. Verify with `systemctl is-active walter-llm walter-engine` and `curl -fsS -m10 http://127.0.0.1:8894/health`. Then inspect `journalctl -u walter-engine --since '2 minutes ago' --no-pager | grep 'dot follow'` and check again after a polling interval if warnings appeared during the restart. An unauthenticated HTTP 401 from Portal assets does not verify the deployed JavaScript; use the authenticated Portal for that check.
