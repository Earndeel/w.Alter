---
name: meta-business-suite-grid-publishing
description: Use when publishing an approved Instagram grid, photos or vertical reels through Meta Business Suite, cross-posting to Facebook, recovering failed uploads or verifying publication order and covers.
---

# Publish an Instagram grid through Meta Business Suite

## Locate the approved material and existing helpers

- For Sir Edmund, start in `/projects/elie/sir-edmund`. Read the social publication notes and locate the publication helpers saved after the first launch. Do not depend on a previous session's scratchpad.

```bash
cd /projects/elie/sir-edmund
grep -niE 'instagram|publication|business suite' README.md
find tools -type f | grep -Ei 'pub|meta|reseaux|upload|gros|cap|prep'
L=$PWD/site/media/reseaux/lancement-v4-2026-12-24
cat "$L/PUBLICATIONS.md"
ls -lh "$L/photos" "$L/videos"
```

- This launch is a reference, not a queue to republish. Substitute the current approved batch. Inspect helper source for hardcoded batch paths, browser sessions and selectors before running it.
- Require explicit authorization for publication, destinations and material. Distinguish the Instagram and Facebook feeds from Stories and other networks. Back up caption files before changing them.
- Map each numbered position to its media, exact caption and optional cover. Extract only the intended public text, not markdown headings, translations, annotations or the next section. Verify the language and hashtags.

## Establish the browser context

```bash
B='/opt/walter-core/bin/walter-browser -s lucas-fb'
Z='/opt/walter-core/bin/walter-browser -s ig-sire'
S=$(mktemp -d)
$B url
$B shot "$S/meta.png"
```

- Use the authenticated Meta Business Suite session. Confirm the selected business, page and connected Instagram account visually. Obtain the current asset and business parameters from the active Business Suite URL; do not guess them or rely on a previous account selection.
- Preserve those parameters when navigating between composer and published content:

```bash
Q='asset_id=REPLACE&business_id=REPLACE'
$B nav "https://business.facebook.com/latest/posts/published_posts?$Q"
sleep 8
$B shot "$S/published.png"
```

- Inspect the existing published rows before starting or resuming. Maintain a ledger of position, caption prefix, media, destinations, submission state and verified publication. Never restart an entire batch after interruption.

## Publish in reverse grid order

- For a planned nine-tile grid numbered left-to-right, top-to-bottom, publish **9 through 1**, one at a time. Verify the actual publication of each item before sending the next. A reel can finish asynchronously and invert the order if the next photo is sent immediately.
- Use the ordinary post composer for photos. Check the destination selectors, attach the correct photo, paste the approved caption, and compare the editor's actual text with the intended caption, including paragraph breaks. Inspect the preview and screenshot before publishing.
- Inspect the rendered controls rather than replaying old screen coordinates:

```bash
$B eval "[...document.querySelectorAll('[role=button]')].filter(e=>/Publish|Share|Next/.test(e.innerText)).map(e=>[e.innerText,e.getAttribute('aria-disabled'),e.getAttribute('aria-busy')])"
$B eval "[...document.querySelectorAll('[contenteditable=true]')].map(e=>e.innerText)"
$B shot "$S/composer.png"
```

- If the editor displays pasted text but the preview or button has not updated, focus the editor and make a real keyboard edit, then restore and recheck the approved text. Do not trust a successful paste operation alone.

## Upload a vertical reel and its cover

- Use the dedicated reel composer for vertical films. The ordinary post composer rejected the launch's vertical video even after the upload succeeded.

```bash
$B nav "https://business.facebook.com/latest/reels_composer?$Q"
sleep 9
$B eval 'document.body.innerText.slice(0,1500)'
$B shot "$S/reel.png"
```

- Meta can generate a detached file input dynamically. Before clicking the media picker, temporarily intercept its file-input click to give the real input a stable selector. Restore the original implementation after capture. Repeat separately for the cover picker.

```bash
$B eval "(()=>{const p=HTMLInputElement.prototype,o=p.click;p.click=function(){if(this.type!=='file')return o.apply(this,arguments);p.click=o;document.querySelectorAll('#walter-file').forEach(x=>x.removeAttribute('id'));this.id='walter-file';if(!this.isConnected){this.style.display='none';document.body.appendChild(this)}window.__acc=this.accept};return 'armed'})()"
```

- Click the appropriate visible picker, then check the captured input and accepted MIME types before supplying a file:

```bash
$B eval "[!!document.querySelector('#walter-file'),window.__acc]"
$B upload '#walter-file' "$MEDIA"
```

- **HTTP 413 `/tab/evaluate` means the browser bridge rejected the request size.** The approximately 15 MB launch MP4 exceeded the single-request limit. Do not mistake an independently successful caption paste for a successful upload or recompress the approved film unnecessarily.
- Locate the saved large-file helper and inspect the browser wrapper if required:

```bash
grep -n -B2 -A28 'upload' /opt/walter-core/bin/walter-browser | head -110
grep -RlE 'DataTransfer|sha256|arrayBuffer' /projects/elie/sir-edmund/tools | head -40
sha256sum "$MEDIA"
stat -c '%s' "$MEDIA"
```

- For chunked transfer, use the current tab from `~/.cache/walter-browser/lucas-fb.tab` and the local evaluate interface implemented by the wrapper. Send bounded base64 chunks in separate requests, decode to byte arrays in the same page, reconstruct a `File` with the original name and MIME type, and verify byte count and SHA-256 against the local file before attaching. Assign through `DataTransfer` to the captured input and dispatch the input/change events. Clear temporary page buffers. Do not navigate or change tabs during transfer.
- Wait for Meta's processing stage and inspect the actual preview and any format errors:

```bash
for i in $(seq 10); do
  $B eval "document.body.innerText.includes('Processing media')" | grep -q false && break
  sleep 4
done
$B shot "$S/processed.png"
```

- Find **Thumbnail** and inspect the default frame. A film that opens on black will otherwise produce a black grid tile. Select the approved custom JPG through the separate cover picker, not the video input. Check the cover dimensions and preview:

```bash
identify "$COVER"
$B upload '#walter-file' "$COVER"
sleep 6
$B shot "$S/cover.png"
```

- Recheck caption, full-frame composition and cover before advancing. Avoid unapproved music or cropping. Inspect the final reuse/remix settings; Meta enabled public reuse by default during the Sir Edmund launch. Apply the approved brand setting and verify the selected state before sharing.

## Recover without duplicates

- If submission times out or confirmation is missing, **do not click Publish again immediately**. Capture the current URL, screenshot, disabled/busy button state and visible validation messages. Check Published posts for each destination and allow processing time.
- Count actual publication rows, not occurrences of caption text in the DOM. A tooltip can repeat the text without representing a second publication.
- Facebook blocked the ninth submission in a batch containing the same website address in eight previous captions. Removing the address from that one caption unlocked the button. Treat this as an observed, variable restriction, not a documented eight-link quota. Check the displayed warning, obtain authorization for a caption change, update the source caption and composer consistently, and verify the revised text before submitting. Do not silently alter the whole batch.
- If only one destination succeeded, reconcile the ledger and retry only the missing destination where authorized.

## Verify the public result

```bash
$B nav "https://business.facebook.com/latest/posts/published_posts?$Q"
sleep 8
$B shot "$S/meta-final.png"
$Z nav 'https://www.instagram.com/sir.edmund.london/'
sleep 9
$Z eval "document.body.style.zoom='0.45';window.scrollTo(0,0);1"
sleep 4
$Z shot "$S/instagram-grid.png"
```

- Use the separate Instagram visitor session to check the real grid, not merely Business Suite's success dialog. Dismiss any signup overlay normally. Confirm tile count, ordering, reel cover and visible crops. Open corrected or ambiguous posts individually and reread their public captions.
- Cross-check the Facebook page and Business Suite's destination-specific published rows. Distinguish publicly verified results from dashboard-only confirmation.
- Save the ledger, final screenshots, caption exceptions and reusable helpers under the project. Update `README.md` and `PUBLICATIONS.md` after backing them up. Report exactly what was published, what was verified, any differences from the approved plan and any networks left untouched.
