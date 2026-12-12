---
name: shopify-draft-product-updates
description: Use when updating product copy, promotional video, or the 3D viewer in Monsieur's Shopify project and verifying the change on a draft theme.
---

## Identify what will change

- Work from the Shopify project root (`$PROJECT_ROOT`). Confirm the intended product SKU and draft theme ID before writing. Keep the draft theme unpublished unless Monsieur asks to publish it.
- Distinguish **theme files** from **product data**. Uploading Liquid, CSS, or JavaScript to a draft theme only changes that theme. Updating a Shopify product's description or media changes shared product data and is not isolated by the theme preview. Confirm the intended scope before writing shared data.
- Back up the files you will change and inspect the diff before uploading.

## Change 3D rotation speed

1. Run `cd "$PROJECT_ROOT/site/visionneuse"` and `grep -n 'autoRotateSpeed' src/bague-3d.js`. Edit the source, not the generated bundle. The setting is an object property (`autoRotateSpeed: 1.6,`), not an assignment (`autoRotateSpeed = 1.6`). A substitution written for an assignment can silently change nothing even when the build succeeds.
2. Verify the new source value, then run `npm run build` without piping away its exit status. Check the generated Shopify asset too: for a change to `2.0`, run `grep -nF 'autoRotateSpeed: 2.0,' src/bague-3d.js` and `grep -oF 'autoRotateSpeed:2' ../theme/assets/bague-3d.js`. The minifier can drop the decimal suffix.
3. Run `cd "$PROJECT_ROOT/tools"` and `walter-python push_theme.py "$DRAFT_THEME_ID" ../site/theme/assets/bague-3d.js`. Check for a successful upload. The observed settings `1.2`, `1.6`, and `2.0` correspond to estimated rotation periods of 50, 37.5, and 30 seconds; do not report these as browser measurements.

## Change the product intro or promotional video

- For intro copy, inspect `rg -n 'assign intro|pdx__intro|truncatewords' site/theme/sections/main-product.liquid` from the project root. Locate the old copy in the per-SKU `fiche.json`, `site/catalogue/produits-50.json`, and `tools/catalogue_50.py`; keep the relevant records and Shopify description in sync so catalogue regeneration does not restore stale copy. Check the Liquid word limit separately: a successful Shopify description update does not guarantee the full text displays. If editing the shared section, review the effect on other products. Upload the section to the draft with `walter-python push_theme.py "$DRAFT_THEME_ID" ../site/theme/sections/main-product.liquid` from `tools/` and verify the Shopify product update returns the intended description with no `userErrors`.
- For a promotional video, keep the original as `<piece>/video/<handle>-promo-source.mp4` and prepare the web copy with `ffmpeg -v error -i "$SOURCE" -an -c:v libx264 -preset slow -crf 22 -pix_fmt yuv420p -movflags +faststart "$PIECE_DIR/video/$HANDLE-promo.mp4"`. Verify the web file with `ffprobe -v error -show_entries stream=codec_type,codec_name,width,height -of compact "$PIECE_DIR/video/$HANDLE-promo.mp4"`; expect H.264 video and no audio stream. From `tools/`, run `walter-python video_produit.py "$SKU"` only when replacing the prior promotional video is intended. Verify Shopify has processed the media and returns playable sources before testing the Liquid `video_tag` block.

## Verify the actual draft storefront

- In an authorized storefront session, open `/products/<handle>?preview_theme_id=<draft-theme-id>`. Check the final URL and a product-specific DOM marker before scrolling, taking screenshots, or asserting that an element is missing. Shopify can return HTTP 200 for a password page or interstitial. A missing selector there is not evidence of broken Liquid.
- Check desktop and mobile as applicable: complete intro text, video playback and placement, or the actual rotation speed. If a viewer asset looks stale, reload and inspect the served asset before changing the build again.
- If a CAPTCHA or access denial blocks the preview, stop automated login attempts and ask Monsieur to check the draft from his authorized session. Report the API write, theme upload, and visual verification separately. Do not call the visual check passed on the strength of an upload alone.
