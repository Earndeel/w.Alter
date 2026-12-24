---
name: walter-router-portal-ui
description: Use when modifying, publishing or visually verifying the Walter Router model library in Portal, especially Vue générale, specialist cards, rankings and cost charts.
---

## Locate the actual renderer

Work from `/walter/cognition/router`, not the generic Engine UI. The Portal model library is generated HTML.

```bash
cd /walter/cognition/router
git status --short interface tests
grep -n '^def \|^[A-Z_]* = ' interface/portal_view.py
grep -nE 'portal_view|data-pane|location.hash|function show|const show' interface/page.py
grep -n 'portal_page' -A30 interface/library.py
cat tests/test_portal_view.py tests/test_cost_modes.py
```

- `interface/portal_view.py`: overview layout, model groups, specialist cards and styles. Inspect `GROUPS` before changing category coverage.
- `interface/cost_modes.py`: intelligence-versus-cost visualization and its per-mode rendering. Preserve the distinction between OpenRouter list price, subscription quota cost and Kie pricing.
- `interface/portal_art.py`: existing drawings and icon conventions.
- `interface/page.py`: page assembly, navigation and client-side behavior.
- `interface/library.py`: data preparation and publication.
- `/user/Lucas/state/router/portal/index.html`: generated output. Never make the durable change directly here.

## Preserve the working state

Check for concurrent edits before modifying files. A dirty checkout may contain deployed work that is not committed; do not restore from HEAD or reset unrelated changes.

```bash
cd /walter/cognition/router
B=/user/Lucas/backups/changes/$(date -u +%F-%H%M%S)-router-portal
mkdir -p "$B"
cp -a --parents interface/{portal_view,cost_modes,page,portal_art,library}.py tests/test_{portal_view,cost_modes}.py "$B/"
cp -a /user/Lucas/state/router/portal/index.html "$B/page-avant.html"
printf '%s\n' "$B"
```

## Edit and test the generator

Keep visual changes separate from model selection, quota accounting and routing policy. If removing a repeated representation, retain the underlying chart data and mode switching. Update tests that explicitly assert the old markup; retain assertions for the behavior that must survive.

Use the Router's own interpreter from its project root. A standalone scratchpad script run with system Python can fail with `ModuleNotFoundError: No module named 'walter_router'`. The installed `walter-router` wrapper changes to the project root and invokes its virtual environment.

```bash
cd /walter/cognition/router
venv/bin/python -c 'from walter_router.interface import library, page, portal_view, cost_modes'
venv/bin/python -m pytest -q tests/test_portal_view.py tests/test_cost_modes.py
```

For a Python probe, prefer `venv/bin/python -` with a heredoc from that directory rather than assuming a script in `/tmp` inherits the project's import path.

## Publish only the Portal library

```bash
cd /walter/cognition/router
time timeout 100 walter-router publish-library --portal-only
stat /user/Lucas/state/router/portal/index.html
```

Check the publication exit status and generated file timestamp. Do not assume that saving Python source updates the visible page. Do not trigger a full Router refresh or restart unrelated services for a presentation-only change.

## Verify the rendered result

Find a Python environment with Playwright and a working Chromium installation. Capture both desktop and narrow mobile layouts. The following probe checks the generated artifact independently of Portal navigation:

```python
from pathlib import Path
from playwright.sync_api import sync_playwright

url = Path('/user/Lucas/state/router/portal/index.html').as_uri()
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    for name, width, height in [('pc', 1440, 1000), ('tel', 390, 844)]:
        page = browser.new_page(viewport={'width': width, 'height': height})
        page.on('pageerror', lambda error: print('JS:', error))
        page.goto(url, wait_until='load')
        page.evaluate('document.fonts.ready')
        print(name, page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        page.screenshot(path=f'/tmp/router-portal-{name}.png', full_page=True)
        page.close()
    browser.close()
```

Open both screenshots; an overflow check alone does not establish that the layout is usable. Check the actual served Portal as well when navigation, relative assets or embedded behavior matter. Verify that the overview shows the intended content once, that specialist cards display the selected model with a recognizable icon, that ranking numbers have a clear meaning, and that cost-mode controls still work. On mobile, check page length and card wrapping; two compact cards per row may be preferable to a long single-column list. Republish and recapture after responsive CSS changes.
