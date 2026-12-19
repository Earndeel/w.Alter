---
name: sir-edmund-medias-dashboard
description: Use when repairing or extending the private Sir Edmund media dashboard, restoring catalogue media, or deploying changes to its Cloudflare Pages functions and D1-backed notes and prices.
---

## Locate the dashboard and separate data from code

- Run `cd /projects/elie/sir-edmund/medias && ls public functions functions/api && git status --short`. The UI is `public/index.html`, the catalogue is `public/items.json`, access is handled by `functions/_middleware.js`, and shared notes and prices use `functions/api/notes.js`. This dashboard is not the Shopify theme; do not use the theme publisher.
- Back up `public/items.json` before editing catalogue data. Keep SKU identity stable. If media are missing, use the existing Shopify helper to read the product's `handle`, `onlineStoreUrl`, and `media` nodes (`MediaImage.image.url`, `Video.sources`, `Model3d.sources`). Run `cd /projects/elie/sir-edmund/tools && walter-python shopify.py "$(cat /tmp/sir-edmund-media.graphql)"` after writing the query. If handle lookup is empty, search by title and verify the returned handle before merging anything. Check each media type separately; a product need not have every type.
- Normalize missing media arrays and count objects before rendering. Catch failures per piece so one malformed record cannot blank the entire board. Check the `items.json` fetch before parsing it, and preserve the expired-access flow: reload to prompt for the code rather than showing an empty catalogue.

## Preserve shared notes and prices

- Keep the D1 binding `DB`, database `sir-edmund-medias-notes`, and table `notes`. The existing API distinguishes `note` and `prix` using `author_slug`; the kinds must coexist for the same SKU. GET returns them separately as `notes` and `prix`. Inspect the handler before changing the request contract; reject unknown kinds and preserve existing notes.
- Keep prices as shared free text, not Shopify product prices. Enter or Enregistrer saves; saving a blank field clears only the price. Update the `Sans prix` filter and price counter when the data changes. Escape stored text on rendering.

## Test, deploy, and verify

1. Run a Node render test from `medias/public` against the actual `index.html` and `items.json`. In a lightweight DOM/fetch stub, return `{ok: true, status: 200, json: ...}` for successful fetches and implement the selectors the UI calls, including `querySelector` and `querySelectorAll`. Otherwise an incomplete stub can masquerade as a catalogue failure. Assert one row and one price input per record (50 at the time of validation). Repeat with one deliberately malformed record in a copy: only that row should show the incomplete-data message.
2. Import `functions/api/notes.js` in a separate Node test with a mock `DB.prepare().bind()` implementing `all()` and `run()`. Verify note and price writes for the same SKU, separate GET lists, unknown-kind rejection, and clearing a price without deleting its note. Do not write sample values into production for this test.
3. From `/projects/elie/sir-edmund/medias`, deploy with `timeout 300 walter-cloudflare -- wrangler pages deploy public --project-name sir-edmund-medias --branch main --commit-dirty=true`. Check the Wrangler exit status and confirm Pages Functions were compiled. Deploy from `medias`, not `medias/public`, so Wrangler discovers `functions/`.
4. Run `curl -sS -o /dev/null -w '%{http_code}\n' https://sir-edmund-medias.pages.dev/api/notes` without a session and confirm it does not expose data. Then open the live dashboard with authorized access and verify the catalogue, price controls, and filters. An unauthenticated status check alone does not validate rendering or persistence. Update `/projects/elie/sir-edmund/README.md` when the dashboard contract changes.
