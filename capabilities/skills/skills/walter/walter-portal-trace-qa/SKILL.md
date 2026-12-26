---
name: walter-portal-trace-qa
description: Use when changing the Walter Portal work tree, diagnosing missing model reasoning summaries, or verifying Portal assets and trace rendering on Monsieur's VM.
---

## Separate missing data from a rendering bug

1. In `/walter/core/engine/walter_engine/ui`, run `grep -nE 'reasoning\.delta|message\.assistant\.reasoning|working-orb|tidyTools|groupWork' app.js portal.js`. Trace live reasoning and replayed assistant messages before changing the renderer. `portal.js` groups work cards; `app.js` renders events and owns the animated `#working-orb`; `style.css` lays out the tree.
2. Inspect the affected owner's journal under `/user/Lucas/state/core/engine/native/sessions/`. Read the first JSONL record for metadata (`head -n 1 "$JOURNAL"`); then parse the journal locally and count assistant message records with nonempty reasoning by route. Accept either `kind` or `type` as the record discriminator. Report counts rather than dumping conversations. Compare routes: if replayed messages from another route display reasoning but the affected route stores none, fix the provider path first.
3. For `claude-pro`, inspect `/walter/cognition/router/llm/claude_subscription.py`, especially `owned_payload`. For supported Claude adaptive thinking, request the provider's readable summary with `thinking.display = "summarized"` while preserving `thinking.type = "adaptive"` and the caller's effort settings. Test the outbound payload in `tests/test_claude_subscription.py`: `cd /walter/cognition/router && timeout 120 walter-python -m pytest -q tests/test_claude_subscription.py`. The Portal can show only the provider-returned summary, not private chain of thought. A passing unit test does not activate a change in the running `walter-llm` process. Obtain approval before `systemctl restart walter-llm`; then check `systemctl is-active walter-llm`, send a fresh Claude turn, and verify both live rendering and replay. Do not expect old journals to acquire summaries retroactively.

## Edit and publish the work tree

1. Reuse the single `#working-orb` canvas in the active group's `.orb-slot`; restore it to its original container at turn end and leave a static dot cloud on completed groups. Do not clone the canvas or create duplicate IDs. Check both the active and completed layouts.
2. Hide Python transport wrappers only when they have nested tool calls and have not failed (`!n.querySelector('.st.ko')`). Promote their nested calls visually, retain standalone and failed Python cards, and use icons by call type. For summaries, count distinct `data-step` values from all cards before filtering wrappers out of visible call tallies.
3. Check JavaScript with `node --check portal.js` from the UI directory. Refresh the query-string version in `index.html` for every changed asset because Cloudflare may cache it for four hours. For the two tree assets, run:

```bash
cd /walter/core/engine/walter_engine/ui
for f in style.css portal.js; do
  h=$(sha256sum "$f" | cut -c1-10)
  sed -i -E "s#(/ui/${f//./\\.}\?v=)[0-9a-f]+#\1$h#" index.html
done
grep -nE 'style\.css\?v=|portal\.js\?v=' index.html
```

## Verify in an authenticated browser

1. Don't hash an anonymous `curl` response from `http://127.0.0.1:3080/` or `/ui/portal.js`: the auth gate returned 401, so that hash was not evidence of stale assets. Run a local Playwright script with `/services/python/sir-edmund-engine/bin/python -I`. Read `/user/Lucas/state/core/engine/web/login-url` inside the script, navigate to it once to mint the authority-bound cookie, then navigate to the same origin without the query string. Never print or paste the login URL, query token, or cookie; avoid logging a raw navigation error that contains the URL.
2. Open the conversation by clicking its exact visible title in the list (`page.get_by_text(title, exact=True).first.click()`). The journal filename UUID is not the Portal session ID: the header's `engine_session` has the form `web/owner/<id>`. Even with that ID, direct `#/c/` navigation did not open the conversation in this session. Wait for actual work-group DOM before taking a screenshot; do not treat a screenshot of the landing page as a pass.
3. In the signed-in browser context, check that the versioned asset responses are HTTP 200 and hash to the local files. Capture page errors and inspect completed groups for the static cloud, call icons, promoted children and visible failures. Exercise the active-to-complete transition and check that the same animated canvas moves into the group and returns. Label a simulated turn as simulated; only a fresh provider-backed Claude turn verifies the reasoning fix end to end.
