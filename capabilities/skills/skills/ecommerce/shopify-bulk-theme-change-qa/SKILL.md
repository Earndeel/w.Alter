---
name: shopify-bulk-theme-change-qa
description: Use when changing repeated Shopify Liquid markup or shared CSS across many product templates on Monsieur's VM, or when revising a bulk theme change without bringing back unwanted UI.
---

## Confirm the target and save a baseline

1. Start in the project root. Read `README.md` and `tools/push_theme.py`; confirm which theme ID is authorized for this change. For projects with the local Shopify helper, verify the target and its role with `(cd tools && walter-python -c 'import json, shopify; print(json.dumps(shopify.gql("{ themes(first:20) { nodes { id name role } } }"), indent=2))')`. `push_theme.py` does not publish themes, but an upload to the current live theme changes the live storefront.
2. Compare the affected local files against their current remote versions before editing. Resolve drift first; the local tree is not a backup of the live theme until that comparison passes. Include neighboring controls and shared CSS in the baseline checks, not just the requested change.
3. Build the file manifest **before** editing. For example, find sections containing the exact CTA icon and save the list and verified baseline outside the theme tree:

```bash
ROOT=$(pwd -P)
B=$(mktemp -d)
cd "$ROOT/site/theme"
grep -lF "<i>{% render 'icon', name: 'chat' %}</i>" sections/*.liquid > "$B/files.txt"
test -s "$B/files.txt" || exit 1
wc -l "$B/files.txt"
# If shared CSS is in scope, add its path to the same manifest before backing up.
while IFS= read -r f; do
  install -D -- "$f" "$B/baseline/$f" || exit 1
done < "$B/files.txt"
```

## Edit, check, and upload only the manifest

4. Use a test or assertion that fails on the baseline. In the rewrite, require the expected match count per file and abort on outliers instead of quietly skipping them. Diff every changed file against the baseline. For generated Liquid, check the literal output: `class="pdx__price"` must not contain backslashes before the quotes. Check both what should change and what must stay: for a CTA edit, that can include the price location and fallback, the separate advisor link, and the CTA destination.
5. Reuse the pre-edit manifest for deployment. Do not rebuild it by searching for markup you just added or removed: malformed output or an intentional deletion can give you an empty list. Never invoke the helper without file arguments for a targeted edit; that form uploads the whole theme. Preserve the command's exit status and review the full output for Shopify errors or skipped files.

```bash
: "${THEME_ID:?Set the confirmed numeric Shopify theme ID}"
cd "$ROOT/tools"
mapfile -t paths < "$B/files.txt"
((${#paths[@]} > 0)) || exit 1
args=()
for f in "${paths[@]}"; do
  test -f "../site/theme/$f" || exit 1
  args+=("../site/theme/$f")
done
walter-python push_theme.py "$THEME_ID" "${args[@]}" > "$B/push.log" 2>&1
rc=$?
cat "$B/push.log"
test "$rc" -eq 0 || exit "$rc"
```

## Verify delivery and keep revisions scoped

6. Check the intended storefront or theme preview in fresh Playwright contexts at desktop and mobile widths (e.g. 1440 px and 390 px), using a fresh query string on repeat visits. Assert the DOM and capture screenshots of the affected region. Sample a priced product and, where applicable, an unpriced product; verify both storefront locales if copy changed. Check link destinations without initiating a conversation or purchase. Report the number of files checked locally separately from the pages sampled in the browser.
7. For a revision, write down what to restore, what to preserve, and what must remain absent. Restore just the needed hunks where possible. If restoring a whole section from backup, re-run all three sets of checks before uploading: restoring price and advisor markup can also restore an unwanted chat bubble. Keep the baseline until accepted and record the final state and rollback location in `README.md`.
