---
name: walter-portal-ui-change-validation
description: Use when modifying the Walter Portal frontend on Monsieur's VM and verifying that the live Portal and Mac app pick up the change without sending test messages or losing the rollback baseline.
---

## Preserve the actual baseline

- Work in `/walter/core/engine/walter_engine/ui`. The frontend files touched in the quote and dictation work were `app.js`, `style.css`, and `index.html`.
- Inspect the working tree before editing: `cd /walter/core/engine && git status --short -- walter_engine/ui/ && git diff --stat HEAD -- walter_engine/ui/`. Do not assume `HEAD` contains the state Monsieur is using; it may omit earlier local work.
- Create a fresh baseline directory and copy the files before the first edit. For these three files, run: `UI=/walter/core/engine/walter_engine/ui; B=$(mktemp -d /user/Lucas/backups/changes/"$(date +%F)-portal-ui.XXXXXX") && cp -p -- "$UI/app.js" "$UI/style.css" "$UI/index.html" "$B/" && (cd "$B" && sha256sum app.js style.css index.html > SHA256SUMS && sha256sum -c SHA256SUMS)`. Record the printed or resolved backup path in the change notes. Never copy edited files into that directory; put intermediate snapshots elsewhere.
- If the baseline is accidentally overwritten, preserve the current files separately. Check Git and older copies under `/user/Lucas/backups/changes/` against any pre-edit hashes. For edits made by exact string replacements, recover the old/new pairs from the original Bash tool calls in `/root/.claude/projects/-root/<session-id>.jsonl`; match the exact command prefix and heredoc opener, not arbitrary mentions elsewhere in the transcript. Read the pairs without running transcript commands. Reverse the batches and replacements in reverse order on scratch copies, asserting each replacement is unique. Compare intermediate hashes with recorded checkpoints and verify the recovered baseline against any available pre-edit hashes before trusting it. Never call an unverified reconstruction the original.

## Check the live frontend, not just disk

1. After the final JS edit, update the cache-busting value on the `/ui/app.js?v=…` module reference in `index.html`; derive it from the final `app.js` and recheck it after any further edit. Check the stylesheet reference too if you changed CSS.
2. Provision an authenticated browser session with `mcp__walter__browser_session` using `{"site":"portal","session":"portal-check"}`. Merely naming a session in the CLI does not provision Portal authentication.
3. Open a new tab and navigate with a cache-busting **page** query before the conversation fragment. Set `SID` to an authorized conversation route from the Portal sidebar, not a hard-coded historical conversation ID:
   ```sh
   B=/opt/walter-core/bin/walter-browser
   "$B" -s portal-check new https://portal.walter-ai.cloud/
   "$B" -s portal-check nav "https://portal.walter-ai.cloud/?r=$RANDOM#/c/$SID"
   "$B" -s portal-check eval "JSON.stringify({app:[...document.scripts].find(s=>s.src.includes('/ui/app.js'))?.src,msgs:document.querySelectorAll('#thread .msg').length,assistant:document.querySelectorAll('#thread .msg.assistant .bubble p').length})"
   ```
   Wait or poll until the expected script version and conversation DOM are both present. A hash-only navigation can reuse the old page. A loaded thread can still lack suitable assistant text; choose another authorized thread or a synthetic fixture. Output versions, counts, or booleans rather than chat contents.
4. Exercise the real interaction. For selection UI, scroll an assistant paragraph into view, create a DOM `Range` over its text node, and set it with `getSelection().removeAllRanges()` and `getSelection().addRange(range)`. Check that the selection popup appears. For per-quote replies, make two selections, reply to only one, and verify that the reply stays attached to the right quote and that composer text is unchanged.
5. Before invoking Send in an authenticated test, trace the current transport and intercept it at the final submission boundary. Verify the interception is in place, capture the locally constructed payload without forwarding it, and check quote/reply pairing and order. If you cannot confirm that nothing will be submitted, do not press Send; test serialization separately. For dictation, test the microphone-denied path as well: release the quote-specific target and leave no editor stuck waiting. A server-browser smoke test does not establish that physical dictation works on the Mac.
6. Close the test tab with `"$B" -s portal-check close`. If the Mac wrapper needs to reload, use `ssh-mac-remote-control`: do not interrupt W.Alter when it is foregrounded; otherwise relaunch it in the background or ask Monsieur to use **Recharger** in menu W. Report independently what was observed in the live browser, whether the wrapper was relaunched, and whether its loaded version or microphone was actually verified.
