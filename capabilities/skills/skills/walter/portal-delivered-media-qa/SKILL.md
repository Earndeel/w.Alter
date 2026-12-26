---
name: portal-delivered-media-qa
description: Use when Walter Portal shows delivered images as download pills, gives image or video cards the wrong shape, or needs browser verification after a renderer change.
---

## Trace one real delivery before editing

1. In `/walter/core/engine`, run `git status --short` and `systemctl status walter-engine --no-pager`. Inspect `walter_engine/tools/builtin.py`, `walter_engine/server.py`, and `walter_engine/ui/{app.js,portal.js,style.css,index.html}`. Trace the delivery card separately from Markdown file links; a healthy file route does not imply either renderer previews images.
2. Search only the native session journals for the affected filename: `grep -lF -- '<delivered-filename>' /user/Lucas/state/core/engine/native/sessions/*.jsonl`. Inspect the matching events and verify that the original `/files/` URL responds in the authenticated Portal. If it is missing, fix delivery or storage rather than styling the pill.
3. Find the conversation's **web** ID from the Portal route or session metadata. The native journal filename UUID is not the web ID. Open `http://127.0.0.1:3080/#/c/` followed by the URL-encoded web ID (for example, encode slashes as `%2F`). In Playwright, read `/user/Lucas/state/core/engine/web/login-url` inside the script and navigate to that URL first in the same browser context. Never print the login URL or its token.

## Change the renderer without breaking downloads

- Back up `app.js`, `style.css`, and `index.html` with `cp -pn` from the UI directory into a change-specific directory under `/user/Lucas/backups/changes/`. Preserve unrelated local edits.
- For an image on the engine's `/files/` route, render an inline preview in the delivery card and use the existing image viewer on click, including for image file pills in Markdown. Keep the original download available and retain the generic file treatment for non-media attachments.
- Let the media's intrinsic dimensions size its card. Remove the fixed 16:9 video ratio and any card width that leaves empty space alongside the image. Constrain width to the available space and height to 520px without cropping or stretching. Put the filename and download control in a discreet overlay, not a row below the media. Place the overlay at the bottom for images and at the top for videos so it does not cover playback controls.
- Account for the height change on image load or video metadata arrival. Keep the conversation pinned only if the user was already at the bottom; don't pull them away from older messages.

## Refresh assets and verify the real Portal

1. From `/walter/core/engine`, run `node --check walter_engine/ui/app.js` and `node --test tests/markdown-links.test.mjs`. In `walter_engine/ui`, run `sha1sum app.js style.css` and set each asset's `?v=` in `index.html` to the first ten hex characters of its own SHA-1. Repeat after the last CSS or JS edit. Check the resulting URLs with `grep -nE '(app\.js|style\.css)\?v=' index.html`.
2. Use `/usr/bin/python3` with Playwright to open the authenticated conversation at desktop and phone widths. Wait for an actual decoded image (`naturalWidth > 0`) or video metadata (`videoWidth > 0`), not just `.card.deliv`. Check that card bounds follow the rendered media, overlays don't consume layout space, image clicks open the viewer, downloads still work, and video controls remain usable. Check scroll behavior both at the bottom and while reading older messages. Inspect screenshots for empty space or clipping.
3. If test Chromium doesn't decode the existing H.264 video, distinguish codec support from a card sizing bug. Generate known-decodable portrait and landscape fixtures in a scratch directory: `for x in v:720x1280 h:1280x720; do ffmpeg -v error -y -f lavfi -i "testsrc=size=${x#*:}:rate=10:duration=1" -c:v libvpx -b:v 500k "${x%%:*}.webm"; done`. Exercise both through the same card renderer in the test browser. Don't report H.264 playback or Mac app verification based on this test. Ask Monsieur to reload the Portal to pick up the new assets.
