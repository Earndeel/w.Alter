---
name: video-generation
description: "Use first for any video request (generate, animate an image, UGC, ad from a reference, analyse a video): which model to use and which procedure or workflow to open."
---

# Video — entry

## 1. Choose the model with Walter Router

`walter-router library` (or `walter-router pick <task>` / MCP `walter_route`) gives the current model per video task:
animate an image (balanced, budget, action, UGC, premium), video from text, etc. Never pick from memory and never
hardcode a model. Paid benches are capped at 2 €/24 h; above that, Monsieur approves.

## 2. Open the procedure

| Need | Skill |
|---|---|
| Ad video adapted from a reference (fidelity review → production → analysis) | workflow `reference-led-ad-video-workflow` |
| The ad pipeline itself (viral reference → shot-by-shot analysis → generation → assembly) | `ad-video-pipeline` |
| Check that an adaptation stays faithful to its reference | `reference-video-fidelity` |
| Analyse a video with a model (OpenRouter video input, R2 upload for large files) | `video-analysis-pipeline` |
| Any Kie.ai video task: live contract, paid submission, polling, download, cost, QA; full model/payload reference | `kie-video-generation-operations` |
| MiniMax H3 native UGC through Kie | `minimax-h3-native-ugc` |
| Character videos that keep identity, face and teeth | `character-video-generation` |
| Selfie / POV videos: physical plausibility check | `flow-selfie-physical-qa` |
| A model-agnostic generation pipeline (I2V chaining, extensions) | `multi-model-video-pipeline` |
| R2 storage for video files | `r2-setup-and-video-pipeline` |
| Scena (multi-tenant video agent) | `scena-video-factory` (domain scena) |

In reserve (open with `skill_read`, it comes back automatically): `video-postproduction` (assembly, audio joins,
watermark removal), `higgsfield-video-generation`, `hyperframes-video-rendering` (HTML → MP4),
`reference-to-video-ugc`, `hermes-native-media-generation`, `seedance-video-prompts`.

## 3. Always

- Ad caption rules: no punctuation, captions in the lower third away from the face, one clearly named final file in
  the Mac's Downloads.
- Download provider outputs immediately, watch the result before reporting, record what was spent.

## Verify local masked editing of a source video

1. Classify the requested edit before comparing models: **spatial, prompt-guided replacement** takes a source video and a spatial mask; **removal/inpainting** fills a masked region to reconstruct the background; **temporal retake** regenerates a time interval. Do not treat a start/end time, image conditioning, or generic video-to-video support as proof of spatial masking. Check whether the documented interface accepts a mask sequence for a moving region rather than assuming a single image mask will track it.
2. Fetch the official README and, when the wording is ambiguous, the actual pipeline or CLI source with `walter_browse(url=..., content_only=True)`. For this tool's JSON-string response, read `records = json.loads(response).get('records', [])` and then `records[0].get('content', '') if records else ''`; do not look for top-level `content`. If a GitHub repo page does not expose the needed text, fetch the raw file. Start with `https://raw.githubusercontent.com/ali-vilab/VACE/main/README.md` for prompt-guided spatial editing, `https://raw.githubusercontent.com/sczhou/ProPainter/main/README.md` for removal, and `https://raw.githubusercontent.com/Lightricks/LTX-2/main/packages/ltx-pipelines/src/ltx_pipelines/retake.py` to check the scope of Retake against its actual arguments.
3. For each candidate, verify the source-video and mask inputs, what drives the fill (prompt, reference, or surrounding frames), checkpoint availability and weight license, and the documented GPU, resolution, and frame-count examples. Keep example settings separate from hard limits: VACE's 1.3B single-GPU starting point and 14B multi-GPU 720p example are not proof of minimum VRAM or maximum clip length. Treat search results for newer models as leads until official docs or code and a weight release confirm the relevant workflow.
4. When asked for a bounded documentation-only comparison, recommend separately for replacement, removal, and interval retakes. Cite the exact primary URLs within the requested budget (3–5 in this session). If OpenRouter and visual analysis are excluded, use neither and make no visual-quality claims.

## Prepare two storyboard images for a 2 × 15 s looping film

1. Confirm the deliverable before spending credits: **image prompts**, **rendered storyboard stills**, or **video prompts**. A prompt to generate a storyboard must ask for one still image, not a 15-second clip. If the user will generate the video in another model, do not launch video jobs. If the brief is to keep the concepts, use existing frames as continuity references, not as frames to regenerate one by one.
2. Write two six-beat sequences (2.5 seconds per beat in the eventual edit). Specify the handoff from Part 1 panel 6 to Part 2 panel 1, and the loop from Part 2 panel 6 back to Part 1 panel 1. Describe the matching subject, framing and light at both joins. For each board, prompt for one 3:2, 4K still containing six square panels in a 3-column × 2-row grid, numbered 1–6 in reading order, with no other text. Describe the setting, gesture, framing and light panel by panel. Keep the eventual 1:1 video format separate from the 3:2 board format.
3. For Sir Edmund’s homepage film, locate the existing assets and launcher before rerunning anything:
   ```sh
   cd /projects/elie/sir-edmund
   V=site/media/film-accueil/voyage-2026-12-20
   ls "$V/vrai" "$V/storyboards"
   ls site/catalogue/par-type/bagues/solitaires/SE-016-buckingham/source/vue-{01,02,04}.jpg
   sed -n '1,160p' tools/film_storyboard.py
   ```
   Use `STORYBOARDS-2x15.md` for the beat sheet and `PROMPTS-STORYBOARD-2x15.md` for the image prompts; `PROMPTS-2x15.md` is for downstream **video** generation. If stills are requested, inspect the existing Nano Banana launcher (`tools/film_storyboard.py`, Kie `nano-banana-3`) and keep alternatives under `storyboards/` as `P1-*.png` and `P2-*.png`. Use the Buckingham reference photos to anchor the ring design.
4. Inspect every panel of both selected boards, not just their dimensions. Check layout and reading order, the two joins, consistent product geometry and scale, the state of the stone at each manufacturing step, and lighting continuity. For this film, Part 1 panel 4 must show a stone still being polished, not a finished gem; Part 2 panel 4 must show the ring at real scale relative to the finger. A corrected prompt is not a verified render: flag any defect that remains in the delivered images.
5. Send the requested prompts and any rendered boards with `SendUserFile` rather than giving only VM paths. Attach the image-prompt Markdown separately so it cannot be mistaken for the video-generation prompt.
