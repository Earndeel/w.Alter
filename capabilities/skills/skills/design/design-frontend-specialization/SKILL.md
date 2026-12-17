---
name: design-frontend-specialization
category: multi-model-coder-router
description: Frontend design specialization for the coder profile — React + Tailwind + Motion (motion.dev) + GSAP + 21st.dev community components. Systematic workflow for building polished, animated UIs with complex timelines and scroll-driven effects.
tags: [design, frontend, react, motion, gsap, animation, tailwind, components, ui, ux]
---

# Design Frontend Specialization

## Always-on rules

**ALWAYS load this skill FIRST when the user asks for ANY landing page, frontend, website redesign, or design work.** Do NOT start building HTML/CSS/JS before loading this skill and the companion `gsap-frontend` skill.
Load `popular-web-designs` if brand/style references are needed.
Load `cloudflare-pages-deploy` for deployment patterns.

Lucas explicitly expects a **premium, atypical, animation-heavy** aesthetic when he references `hyperframes.dev`, `motion.dev`, or `21st.dev`.
**Critical rule: Do not iterate on subtle variations of the same design.** If Lucas rejects a design, pivot to a genuinely different aesthetic rather than tweaking the same glassmorphism.
Do not deliver generic dark-mode SaaS templates.

When building for an existing project, extract design tokens first.
Check the repo for `tailwind.config.ts`, design tokens, or existing component conventions.
Never build a component from scratch if 21st.dev has an equivalent.
**21st.dev has no public REST API** — the site is a client-side Next.js app with tRPC. Browse it, don't curl it.
Check `node --version && npm --version` first.
Use `npm install motion` and import from `motion/react`.
**Rule of thumb**: Motion for React UI layer animations; GSAP for scroll, timeline, SVG, text, and anything requiring runtime control.
For GSAP-specific patterns, load the **`gsap-frontend`** skill.

All components must support dark mode via Tailwind `dark:` prefix.
Test breakpoints (sm/md/lg/xl).
Ensure `aria-*` attributes, keyboard navigation, `prefers-reduced-motion` support.
All components must have proper prop types.
Every animation must serve UX purpose: guide attention, provide feedback, or create continuity.
Set explicit dimensions on elements that will animate in.

For Lucas/Scena public-facing sites, **do not push/deploy the redesigned site straight to production without a visual review checkpoint**.
Build the multi-page site locally or in a preview artifact, run a browser/visual smoke, capture screenshots or a preview URL, and ask Lucas for design feedback before Cloudflare Pages production deploy.
**Exception**: If Lucas explicitly says "bon push en prod" or similar direct deploy command after reviewing, deploy immediately without further confirmation.
**Always verify the deployed file content via `curl` before telling the user it's live**.
**Do NOT iterate on contrast adjustments based solely on vision model feedback for dark themes.**

## Purpose

Production-grade frontend design workflow for the `coder` profile. Leverages two primary resources:

1. **[Motion](https://motion.dev)** (ex-Framer Motion) — React animation library, 31.7k★ MIT. Hybrid engine: Web Animations API + JS fallback, 120fps GPU-accelerated.
2. **[21st.dev](https://21st.dev/community/components)** — Community marketplace of copy-paste React/Tailwind components.

**Stack default**: React 18+ / TypeScript / Tailwind CSS / Motion / GSAP / 21st components

### User Preference: Atypical / Aggressive Visual Style

## References (read with skill_read(name, file_path=...))

- `references/21st-dev-guide.md` — Read when searching, browsing, or obtaining components from 21st.dev.
- `references/dark-premium-design-system.md` — Read when implementing aurora backgrounds, glassmorphism, gradient borders, or premium dark-theme tokens.
- `references/frontend-pitfalls.md` — Read before implementation and deployment checks for dependency, animation, modal, CDN, caching, and contrast pitfalls.
- `references/frontend-workflow.md` — Read before executing a frontend task for analysis, sourcing, integration, design-token extraction, verification, and production review steps.
- `references/hyperframes-style-vanilla.md` — Read when choosing Lucas's visual direction, responding to rejected designs, comparing Motion with GSAP, or implementing an aggressive vanilla fallback.
- `references/motion-recipes.tsx` — Read when selecting reusable React Motion animation recipes.
- `references/react-motion-patterns.md` — Read when scaffolding a React frontend or implementing component categories, Motion APIs, and 21st.dev integration.
- `references/resource-directory.md` — Read when locating supporting references, vanilla templates, companion GSAP resources, or coder routing context.
- `references/scena-landing-v2-redesign-jun-2026.md` — Read for Scena redesign precedents, terminal heroes, premium GSAP effects, and dark-theme verification lessons.
- `references/static-site-animations.md` — Read when adding Motion animations to static HTML through vanilla JavaScript and ESM imports.

## Validate Portal changes with live and deterministic tests

1. Work in `/walter/core/engine/walter_engine/ui/`, the buildless Portal frontend. Before editing, back it up: `B=$(mktemp -d /user/Lucas/backups/changes/portal-ui.XXXXXXXX) && cp -a /walter/core/engine/walter_engine/ui "$B/" && ls "$B/ui"`. Treat JS-bound IDs as contracts when changing markup. From the UI directory, list the bindings with `grep -oE '\$\('\''[a-zA-Z-]+'\''' app.js | sort -u` and locate the API operations with `grep -n "op: '" app.js`. Check asset references in `index.html` and serving behavior in `../server.py`; after changing JS or CSS, bump the asset version references and verify in a fresh browser context that the new assets load.
2. Run Playwright Chromium against Portal. Read `/user/Lucas/state/core/engine/web/login-url` inside the script and pass its contents directly to `page.goto()`; never print or commit the URL. Screenshot desktop with the sidebar open and collapsed, plus a narrow mobile viewport. Run one real turn as an end-to-end smoke test, but don't use that turn as the only test of conditional UI.
3. Test saved and live activity separately with synthetic browser-side fixtures. Read the current history and stream handlers in `app.js` before constructing fixtures; use the real payload shapes, not guessed field names. In one Playwright test, intercept the history response and supply a completed turn with a reasoning summary, a tool call, and a nested call. Verify the compact activity row, expand/collapse, long-summary overflow, and connector alignment under the parent. In a separate test, simulate the SSE event sequence from turn start through completion and check that the activity tree opens and grows during the turn, then returns to its compact state. Keep fixtures browser-local and label any screenshots as simulated.
4. If a real turn shows no summary but the fixtures pass, check the actual run before changing the UI. Locate its session log with `find /user/Lucas/state/core/engine/native/sessions -name '*.jsonl' -printf '%T@ %p\n' | sort -nr | head -10`, then match the file to your test turn rather than assuming the newest file is yours. In the `assistant/message` records, inspect `data.reasoning` and `data.usage.completion_tokens_details`; report presence or counts without dumping conversation text. Zero reasoning tokens and no summary on that turn do not establish a rendering bug. A direct router call that produces a summary likewise does not prove the engine path produces one. Report real end-to-end behavior separately from fixture coverage.

## Deploy and verify Portal inspector changes

1. Work in `/walter/core/engine/walter_engine`. Inspect `api.py` for the `session.context` response and `ui/{index.html,portal.js,tools.js,tools.css}` for route selection and inspector rendering. Before editing, copy each affected file to a named directory under `/user/Lucas/backups/changes/`; record the rollback copies in its README.
2. For context accounting, distinguish the route selected for the **next** turn from the provenance of messages already in the journal. Keep `session.context` as the estimate of what a Walter model would receive, including Walter's system instructions and tools. Report imported GPT-web messages separately via `external`; their local token estimate is not ChatGPT's context usage. When GPT web is selected, label its context as managed by ChatGPT and not measurable from Portal, and collapse the Walter estimate under a clearly labeled fallback. In Auto, show the usual Walter estimate and annotate the imported messages if present. Re-render on route changes without requiring a new turn. Use a neutral label such as `Réponses` for mixed history.
3. From `ui/`, run `node --check tools.js` and `node --check portal.js` for changed scripts. Update the `index.html` query hash for each modified asset; for example: `H=$(sha256sum tools.js | cut -c1-10); sed -i "s#/ui/tools.js?v=[0-9a-f]\{10\}#/ui/tools.js?v=$H#" index.html`. If the browser shows the old UI, compare `curl -fsS http://127.0.0.1:3080/ | grep -o 'tools.js?v=[0-9a-f]*'` with `[...document.scripts].map(s => s.src)` in the test tab. Reload and verify the loaded hash before debugging the renderer.
4. If Python changed, restart only when the engine is idle: `S=/user/Lucas/state/core/engine/native; if [ "$(cat "$S/active.json")" = '[]' ] && [ "$(cat "$S/open-runs.json")" = '{}' ]; then systemctl restart walter-engine && systemctl is-active walter-engine && systemctl show -p MainPID walter-engine; else echo BUSY; fi`. If busy or either state file cannot be read, defer the restart.
5. Open a signed-in `portal-qa` Chromium session with `browser_session` for site `portal`. Use `W=/opt/walter-core/bin/walter-browser; "$W" -e chromium -s portal-qa nav https://portal.walter-ai.cloud/` and confirm the expected origin and Portal DOM before evaluating `localStorage` or querying the inspector. Creating a fresh tab with `new` produced a storage `SecurityError` and missing DOM in this session; navigating the QA tab and waiting for Portal to load fixed it. On an existing conversation with imported GPT-web history, switch between GPT web and Auto, check the collapsed fallback and its expanded contents, and verify the display changes without sending a model turn. If inspector visibility changed, also check an empty conversation: hide empty sections, including Livrables, and show only the empty-state message. Restore the QA route to Auto and close the test session with `"$W" -e chromium -s portal-qa close`.

## QA and publish a GLB browser viewer from the VM

1. Serve the viewer's `public/` directory over loopback HTTP so the browser loads the HTML and GLB as it will after publication. For the Rosalind prototype, run `cd /projects/elie/sir-edmund/.astra-work/visionneuse-temps-reel-20261216/public && python3 -m http.server 8779 --bind 127.0.0.1`, then open `http://127.0.0.1:8779/` in the VM browser. If the port is busy, inspect the listener with `ss -ltnp | grep ':8779'` before reusing it; confirm the URL serves the intended build.
2. Capture the same pose while interacting (real-time raster) and after the idle path tracer reaches `Rendu final`. Switch to the light page background and verify that it actually shows through the transparent canvas. Compare the two render modes side by side for framing and material appearance. Check a desktop viewport such as 1000×700 as well as a narrow one: the 420×360 smoke test exercised the renderer, but the controls obscured the ring and made the framing look off-center. Do not use that capture alone to judge desktop framing or treat the desktop pass as a narrow-layout fix.
3. Stage the entry point and all relative assets together under the Artifact tool's working directory or the current session's scratchpad. Do not give `Artifact publish` asset paths directly under `/projects`: the tool rejected the GLB outside its allowed directories. Set `S` to a `visionneuse` subdirectory of the current scratchpad, then run `mkdir -p "$S" && cp index.html rosalind-neon.glb "$S/" && ls -lh "$S"` from `public/`. Call Artifact with `action: publish`, `file_path: "$S/index.html"`, and `files: {"rosalind-neon.glb": "$S/rosalind-neon.glb"}`, substituting the actual absolute paths. Preserve the filename referenced by the HTML. Report publication only after the tool succeeds and the published page loads its GLB.
