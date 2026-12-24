---
name: sagora-youtube-relay
description: Use when modifying or debugging Sagora's integrated YouTube relay, mobile and desktop interface, TV compatibility, navigation or embedded player positioning.
---

## Locate the integration

```bash
cd /apps/sagora
git status --short
cat code/packages/web/src/pages/youtube.tsx
cd production/youtube-relay
cat compose.yaml relay.mjs page.js
ls -la
grep -nE 'sagoraWebBack|sagora-youtube|data-sagora|sagora-top|sagora-tall' page.js web.js
```

Treat the integration as separate layers: `youtube.tsx` hosts the frame, `relay.mjs` serves the transformed page, `page.js` bridges the embedded TV application and Sagora, and `web.js` provides the mobile/desktop presentation. Keep the underlying TV application responsible for account handling and playback. Do not replace the working TV experience with the web overlay.

## Preserve the working state

```bash
cd /apps/sagora/production/youtube-relay
B=/user/Lucas/backups/changes/$(date +%F)-sagora-youtube/$(date +%H%M%S)
mkdir -p "$B"
cp relay.mjs page.js web.js relay.test.mjs compose.yaml "$B/"
cp /apps/sagora/code/packages/web/src/pages/youtube.tsx "$B/"
```

Keep test scripts outside directories refreshed from the relay sources. Never copy production account storage into browser test fixtures. Use an isolated guest session for playback checks.

## Diagnose connectivity before changing the player

```bash
walter-wg-exit status
cd /apps/sagora/production/youtube-relay
grep -nE 'PROXY|proxy|accounts|volumes|ports' compose.yaml
```

The VM and Monsieur's Freebox exit have exhibited different YouTube availability. Distinguish upstream connectivity failures from rendering bugs. Do not print proxy URLs, account cookies or authentication material. A successful page load does not establish that playback works.

## Fix web presentation without breaking TV

- Inspect the actual returned guide and list structures before changing parsers. Guide sections can arrive twice. Deduplicate by stable section ID before rendering, not by translated label: `.filter((section, at, all) => section.name && all.findIndex((other) => other.id === section.id) === at)`.
- On desktop retain a single sidebar. On phones use a dedicated responsive presentation rather than shrinking the TV interface. Keep ordinary videos in a grid and Shorts, channels and covers in horizontally scrollable rows.
- Check the enclosing frame and Sagora safe areas in `code/packages/web/src/components/layout.tsx` and `styles.css` before adjusting inner CSS.
- Measure the actual player bounding rectangle. YouTube TV vertically centers its player; an observed 241 px displacement was not a fixed mobile inset. Reset `top: 0 !important; bottom: auto !important; margin: 0 !important;` before applying `transform: translateY(var(--sagora-top)); height: var(--sagora-tall) !important; overflow: hidden;`. Never hardcode the observed displacement.
- Inspect `window.sagoraWebBack` in `page.js` and `web.js`. Test web navigation separately from the TV Escape fallback.
- For minified vendored scripts, prefer Python substring searches over large bounded grep expressions; the VM's ugrep hit its complexity limit on `tizentube/userScript.js`.

## Run regression checks

```bash
cd /apps/sagora/production/youtube-relay
node --check relay.mjs && node --check page.js && node --check web.js
node --test relay.test.mjs
docker compose config --quiet
cd /apps/sagora && git diff --check && git status --short
```

Run browser checks against an isolated relay using Python Playwright. Locate the installed Chromium rather than assuming its version remains fixed:

```bash
find /root/.cloakbrowser -type f -name chrome
python3 -c 'from playwright.sync_api import sync_playwright'
```

Test Chromium desktop, phone portrait, WebKit phone portrait and a TV frame using the frame-name convention in the current source. Within the YouTube frame, assert that `frame.locator('sagora-youtube header .chips button').filter(has_text='Musique').count() == 1` for the French guest guide. Do not hide duplicate controls with `.first`. Exercise category selection, search, video opening, playback progression, return navigation and resizing. Capture screenshots of lists and player geometry at each size. Confirm that the TV path retains its original controls and that the desktop does not display two sidebars.

Report simulated browser/TV checks separately from physical-device validation. Do not claim deployment, authenticated playback or a passing full matrix without corresponding evidence.
