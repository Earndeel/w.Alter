---
name: walter-portal-ui-release-qa
description: Use when changing the Walter Portal UI on Monsieur's VM and verifying delivery in the browser and the Mac app's server-loaded view.
---

## Identify the delivery layer

- Work in `/walter/core/engine/walter_engine/ui`. Start with `index.html`, `style.css`, `app.js`, and `portal.js`. For screenshot-driven requests, find the actual DOM element and inspect its state-specific layout rules before changing positioning. Move the control, not the entire conversation, when only the control should move.
- The Mac app window loads the Portal from the server. A static Portal change does not require rebuilding the Mac app, but an already open window still runs what it loaded. Ask for ⌘R or use a fresh load. Native menus, quick bar, and notifications are a separate layer; start at `/walter/core/interfaces/desktop/mac/src/main.js` and do not claim browser QA verifies them.

## Back up, edit, and invalidate changed assets

```sh
cd /walter/core/engine || exit 1
git status --short
cd walter_engine/ui || exit 1
B="/user/Lucas/backups/changes/$(date +%Y-%m-%d-%H%M%S)-portal-ui"
mkdir -p "$B" && cp index.html style.css app.js "$B/" || exit 1
```

- Copy any other touched files to the backup before editing. Preserve pre-existing work. If using the Edit tool, use Read on the file first; reading it with `grep` or `sed` in Bash did not satisfy Edit's guard. For scripted substitutions, assert that each old fragment occurs exactly once before replacing it.
- For canvas animations shared between states, reuse the renderer rather than copying it. Tie the animation loop to the view's visibility; verify that it starts on entry and stops on exit. Check the narrow layout independently.
- After the **last** JS or CSS edit, update the asset versions in `index.html`. The loop below covers `app.js` and `style.css`; inspect the HTML and include any other changed, versioned asset.

```sh
cd /walter/core/engine/walter_engine/ui || exit 1
for f in app.js style.css; do
  h=$(sha256sum "$f" | cut -c1-10)
  sed -i -E "s#(/ui/$f\?v=)[0-9a-f]+#\1$h#" index.html
  grep -F "/ui/$f?v=$h" index.html || exit 1
done
node --check app.js
curl -fsS -o /dev/null -D - http://127.0.0.1:3080/ | grep -iE '^HTTP|^cache-control:'
```

- For a static-only change, check a fresh browser load rather than restarting services by default. If engine or runtime Python changed too, run `cd /walter/core/engine && timeout 300 walter-python -m pytest -q tests` and preserve its exit status; piping straight to `tail` can hide a failure. Check for active work before restarting any affected unit, then verify service health and reload the page. The engine's active-work file is `/user/Lucas/state/core/engine/native/active.json`; inspect counts, not conversation contents, in logs.

## Verify the live UI with Playwright

- Read the authenticated Portal URL from `/user/Lucas/state/core/engine/web/login-url` **inside** the local test script. Do not print the URL or include it in screenshots, shared logs, or the skill. Use a local scratch directory for screenshots and run a Python test with `timeout 300 python3 -I "$SP/portal-test.py"` (set `SP` to that directory first). Preserve full failure output locally and sanitize it before sharing.
- Verify the changed behavior at desktop and narrow mobile widths. For a state-dependent layout, enter and exit the state rather than relying on a single screenshot. For an animation, compare two frames or otherwise check motion separately from placement.
- For a selection-driven action, scope the test to a rendered message bubble such as `#thread .msg.assistant .bubble`, not its last `<p>` or `firstChild`. Rich text can put actual text under nested elements, and a paragraph may contain no usable text node. Example locator-evaluation callback:

```js
bubble => {
  const walker = document.createTreeWalker(bubble, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode()) && !node.textContent.trim()) {}
  if (!node) throw new Error('No selectable text in message bubble');
  const range = document.createRange();
  range.setStart(node, 0);
  range.setEnd(node, Math.min(20, node.length));
  const selection = getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
  if (!selection.toString().trim()) throw new Error('Empty test selection');
}
```

- Exercise the event the feature actually listens for (use a real mouse drag for pointer-driven behavior). Assert a nonempty selection before waiting for « Citer », then click it and verify `#quote-bar`. Exercise the hover reply action separately. Use local or test content and stop before sending unless explicitly authorized to send. If the action does not appear, inspect selection length, `isCollapsed`, and range count before changing the UI; a collapsed test range previously looked like a broken button.
- Report what was checked in the browser versus on the Mac itself, whether ⌘R is needed, and where the rollback copy lives. Do not claim a send or a native-app check that did not happen.
