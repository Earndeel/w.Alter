---
name: nanogpt-tripo-image-to-3d
description: Use when Monsieur wants to generate or test a Tripo H3.5 GLB via NanoGPT, or use a raw Tripo mesh as the basis for a Sir Edmund jewellery asset.
---

## Verify model access and recover the live API contract

1. Use a fresh scratch directory. Query the media catalogue, not just the OpenAI-compatible model list. Keep credentials inside the existing `nanogpt` grant; do not print the grant file, enable shell tracing, or expose signed download URLs.

```bash
WORK=$(mktemp -d /tmp/tripo-h35.XXXXXX)
cd "$WORK"
walter-secret grant exec nanogpt --as router -- bash -c 'curl -fsS https://nano-gpt.com/api/models -H "x-api-key: $NANOGPT_API_KEY" -o models.json'
jq '.models["3d"] | .. | objects | select(.id? == "tripo3d/h3.5" or .model? == "tripo3d/h3.5")' models.json
```

If the filter is empty, inspect `jq '.models["3d"]' models.json` before concluding the model is unavailable; the catalogue can be keyed by slug. Verify current price and account balance before submitting. The tested model accepted one image or 2–4 views; use the current schema for the exact input fields.

2. If the public docs do not show a 3D endpoint, read the published NanoGPT MCP implementation. Pack and inspect it without installing or running it:

```bash
mkdir -p "$WORK/mcpsrc"
cd "$WORK/mcpsrc"
archive=$(npm pack @nanogpt/mcp --silent)
tar -xzf "$archive"
grep -RnE 'model3dGenerate|/api/generate-video|/api/video/status|buildVideoSubmitBody|requestVideoStatus|NEW_JOB_NOT_FOUND_GRACE_MS' package/dist --include='*.js'
grep -RnE 'api\.nano-gpt\.com|x-api-key|Authorization' package/dist --include='*.js' | head -40
```

Read `package/dist/tools/generationExtras.js` around those matches. The tested routing was **POST `https://api.nano-gpt.com/api/generate-video`**, then **`/api/video/status`** despite the output being 3D. Copy the current 3D submit schema, auth handling, polling query and terminal states from the source; do not infer the JSON from the endpoint name. `buildVideoSubmitBody` strips MCP wrapper fields such as `operation`, IDs and timeout options rather than forwarding them as submit parameters.

## Submit once and verify the asset

3. Inspect the input views side by side. Prefer consistent, unobstructed views of the same item; do not mix worn shots or generated views that alter the geometry with faithful product views. For the Kensington trial the project root was `/projects/elie/sir-edmund` and the item directory was `site/catalogue/par-type/bagues/halo/SE-003-kensington`; look in `envoi-gpt-3d/1-vues-fournisseur/` and `source/` for candidate views.
4. Submit the paid job once under the credential grant. Save the response privately and record the returned job identifier. Poll that same job using the source’s identifier mapping. A brief not-found response immediately after submission can be transient (the inspected MCP client had a 30-second grace period); do not submit again just because the first status check failed. Stop at a terminal state or a bounded timeout and retain the ID for later checks.
5. Download the returned GLB, check it is not a JSON/HTML error response (`od -An -tx1 -N4 "$GLB"` should show `67 6c 54 46`), then import and inspect it from several angles. Store the unmodified original separately from derived files (Kensington used `3d/tripo-h35/`). A successful job or valid GLB header is not visual acceptance.

## Jewellery handoff: preserve structure, verify finish separately

For the Kensington mesh, the existing project scripts prepare metal and stone placements, make a placement overlay and build Blender renders. These commands are an SE-003 starting point, not a preset for another SKU:

```bash
cd /projects/elie/sir-edmund
python3 tools/tripo_bijou.py SE-003
python3 tools/tripo_controle_pierres.py SE-003
blender -b -P tools/tripo_bijou_blender.py -- site/catalogue/par-type/bagues/halo/SE-003-kensington rendu
```

Inspect `3d/tripo-h35/controle-pierres.png` against the raw mesh and product photos before accepting the placements. Treat fused stone-like bumps as geometry clues, not clean material boundaries. Where bumps are ambiguous, distinguish photo-confirmed placements from guesses; do not copy counts, diameters or symmetry assumptions from SE-003 to another ring. Check the opening, dimensions and stone counts independently. If a radial probe misses under the head, compare the raw, rounded and processed meshes before changing the verifier; test whether the probe is at the actual band centre rather than relaxing tolerances to force an export.

Render close-ups from the top, side and underside. For a Clarance-style request, compare to the existing Clarance 3D reference and require smooth, glossy metal and individually defined, faceted diamonds. Passing shape and count checks is not enough: the Kensington export passed those checks but Monsieur rejected the finish. Keep that export as a draft; the session did not establish a validated finishing recipe.
