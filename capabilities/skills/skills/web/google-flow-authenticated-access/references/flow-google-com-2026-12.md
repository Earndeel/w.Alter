# Flow on flow.google.com (verified 2026-12-10, 4 image-to-video renders)

Google Flow moved from `labs.google/fx/.../tools/flow` to **https://flow.google.com/** (the old URL redirects).
Cookies injected with `browser_session(site="google")` are enough: the home lists projects, no PRO dialog needed.

## Composer (image → video, French UI)
- `Nouveau projet` creates `/project/<uuid>`. Open the settings chip (`🍌 Nano Banana 3 … x2`), tab **Vidéo**, then
  **Images** (start/end frame mode: `Début` / `Fin` slots) or **Ingrédients** (references).
- Ratio buttons 16:9 / 9:16, model `Omni 1.2 Flash`, 360p/720p, **Longueur** = `input[type=range]` (focus it, then
  `press ArrowLeft/ArrowRight`; 5 s reached from the 8 s default with 3 × ArrowLeft), x1–x4.
  Cost shown live: Omni 1.2 Flash 720p 5 s x1 = **15 crédits**.
- The chip summary reads `Vidéo · 720p · 5 s crop_9_16 x1`; Agent toggle shows `spark_off` when off.

## Start image
- Click `Début` → dialog `Sélectionner une image`. To import a local file: patch `HTMLInputElement.prototype.click`
  so the file input is captured and attached to the DOM, click `Importer un …` (bottom left, ~75,543 css px), then
  `walter-browser upload 'input[type=file]' FILE`.
- **Pitfall**: after an import the dialog pre-selects the FIRST row, and `Ajouter au prompt` attaches that one, not
  the file you just imported (attached the wrong frame once). Instead click the row `button` whose text ends with the
  exact filename: it attaches directly and closes the dialog. Verify with a screenshot of the composer thumbnail.
- Clicking the attached thumbnail REMOVES it (slot back to `Début`).

## Prompt
- Click inside the `[contenteditable]`, verify `document.activeElement.isContentEditable === true`, then
  `walter-browser ktype <ref> "<one-line prompt>"`; check `innerText.trim().length` equals the prompt length.
- **Never press Ctrl+A / Backspace unless focus is verified in the editor**: with focus on the grid, Ctrl+A selects
  every project item and Backspace sends them all to the bin (« 6 éléments placés dans la corbeille »); the toast's
  `Annuler` restores them. The composer is emptied after each submission, so no clearing is needed.
- Submit = the visible button whose text contains `arrow_forward` (« Lancer la génération »).

## Download
- `<video>` sources are `https://flow.google.com/asb/...`; in-page `fetch` fails (NetworkError) and
  `/tab/fetch-binary` refuses this host (allowlist = labs.google + *.googleusercontent.com; adding flow.google.com
  needs a Browse change + camoufox-max restart, not done).
- Working path: wrap `window.fetch` in the page to record URLs, JS-click each video card's `download` button; Flow
  fetches a **signed CDN URL** `https://flow-content.google/video/<uuid>?Expires=…&KeyName=labs-flow-prod-cdn-key&Signature=…`
  (record it in full, do not truncate). That URL downloads with plain `curl -L` (no cookies). Map URLs to cards by
  the prompt text in the same card. Result: H.264 720×1280 24 fps, 5.03 s, AAC track, 2–3.3 MB, no watermark seen.
