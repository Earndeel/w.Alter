---
name: sir-edmund-jre-validation
description: Use when running, resuming, or validating Sir Edmund's jewelry reverse-engineering engine on Monsieur's VM, especially after changes to camera fitting or reprojection.
---

## Locate the workspace and choose a restart point

```bash
cd /projects/elie/sir-edmund/engine
PY=/services/python/sir-edmund-engine/bin/python
"$PY" -c 'import cv2, scipy, jsonschema, numpy'
SKU=<existing-engine-workspace-id>
ls "products/$SKU"
```

Replace the SKU placeholder before running commands. Resume with `./jre.sh run "$SKU" --from p02` when image analysis must be rebuilt. Use `--from p05` for a camera-only change if the upstream artifacts are intact, including `products/$SKU/02_image_analysis/image_analysis.json` and `products/$SKU/03_anatomy/expert_observations.json`. If an interrupted synthetic run reset its workspace and upstream JSON is missing, rerun that case from its test entry point rather than trying to load its partial state.

## Catch camera failures before a long rerun

- Make a labeled contact sheet of the original stills in `products/$SKU/01_sources/sources/originals/`. Read which way the stone head points (front, profile, back); a plausible ring silhouette alone does not establish correct orientation.
- Check the angle convention against the known scene in `tests/synthetic.py`:

```bash
PYTHONPATH=.:tests "$PY" - <<'PY'
from synthetic import TRUTH_GEOM, TRUTH_CAM, TRUTH_PHI
from jre import model
from jre.phases import p05_camera
scene = model.Scene(TRUTH_GEOM, TRUTH_CAM, TRUTH_PHI)
print({v: round(p05_camera.head_azimuth(scene, v), 1) for v in TRUTH_PHI})
PY
```

  In the tested scene, view 1 is near front (~2°), views 4/8 near profile, and view 6 near back (~180°). If calibration is suspect, inspect the coarse search in `jre/phases/p05_camera.py` and test it alone before committing to the full fit. The coarse check took about four minutes; the full fit took tens of minutes. When changing silhouette scoring, check rasterization parity and treat the floor reflection as a fade-weighted silhouette, not as ring geometry or photometric ground truth.

## Benchmark and calibrate

```bash
"$PY" tests/synthetic.py clean --quick
"$PY" tests/synthetic.py lowres_jpeg --quick
```

Inspect `products/_synthetic_clean/synthetic_result.json` and the corresponding degraded-case result. Compare camera and geometry with known truth, then inspect per-view IoU, contour distance, and landmark RMSE. Compare fit views with held-out views rather than accepting a good fit-view score alone. Once the intended cases have completed and their results are present, derive inspection thresholds with `"$PY" tests/calibrate_thresholds.py "$SKU" clean lowres_jpeg`. Keep defaults labeled uncalibrated if the benchmark is incomplete; synthetic calibration does not validate a real product by itself.

## Monitor and verify delivery

Use a separate persistent log for each run; do not overwrite the previous run's evidence. For example, from the engine directory:

```bash
mkdir -p "products/$SKU/logs"
log="products/$SKU/logs/run_$(date -u +%Y%m%dT%H%M%SZ).log"
( ./jre.sh run "$SKU" --from p05; rc=$?; printf '\nEXIT %s\n' "$rc"; exit "$rc" ) > "$log" 2>&1
```

Run this through a session-independent job runner if it must survive agent teardown; ordinary tool-background jobs were left without completion records. Check progress with `grep -E 'fait en|^EXIT |Traceback' "$log" | tail -10`. If there is no exit marker, check whether the process is still alive and which phase last completed; do not report success from elapsed time or an existing artifact. Avoid repeated blocking waits. Before delivery, confirm the current run finished through p12, review `05_camera_calibration/camera_calibrations.json`, inspect reprojection and holdout diagnostics, and verify the blueprint PDF, 3D exports, and inspection report belong to that run. Report measured agreement separately from inferred or unseen geometry.

## Capture a blind supplier-source reading before reconstruction QA

1. Assign the reading to a fresh inspector that has not seen the reconstruction. Give it only the supplier text, photo setup notes, and the eight explicitly allowed files: `/projects/elie/sir-edmund/engine/products/<product_id>/01_sources/sources/originals/view-01.jpg` through `view-08.jpg`. Open each directly with `Read`. Do not list or search the product tree, read blueprints, prior descriptions, engine code or model outputs, or consult memory, MCP, or the web. Keep comparison with the reconstruction in the caller's hands until the inspector has handed back its report.
2. Read all eight originals before making crops. On glossy black mirror-support shoots, identify the contact boundary in each frame and exclude the mirrored copy from geometry and stone counts. Use the clearest face-on view for outline and row counts, opposing obliques for shoulders and shank, and side views for claws, gallery and under-head details. Cross-check repeated features across views rather than adding sightings together. Where glare, occlusion or foreshortening prevents a count, mark it unresolved rather than assuming symmetry.
3. Crop only allowed originals into the assigned scratchpad. Set `SRC` to the allowed `originals` directory, `D` to the assigned inspector scratch directory, `VIEW` to an allowed basename, `OUT` to a descriptive PNG basename, and `X0 Y0 X1 Y1` to pixel coordinates chosen from the original. Run `mkdir -p "$D"` and `python3 -c 'from PIL import Image; import sys; im=Image.open(sys.argv[1]).crop(tuple(map(int,sys.argv[3:7]))); im.resize((im.width*2,im.height*2),Image.Resampling.LANCZOS).save(sys.argv[2])' "$SRC/$VIEW" "$D/$OUT" "$X0" "$Y0" "$X1" "$Y1"`. Open the result with `Read`. Label crops by view and feature. If a rotated or contrast-enhanced copy helps, keep the original crop and verify candidate details against it; enlargement does not add evidence.
4. Record each finding with its view IDs and confidence. Cover center orientation, claw count and placement, halo or other accent rows, gallery, shoulders, and shank. Keep supplier-stated counts and weights separate from visible counts; reconcile them where possible without assigning an ambiguous supplier size group to a feature just to make the totals fit. Distinguish observed, inferred, and unresolved details.
5. Write the report only to the authorized output path. For the demonstrated product layout, set `P=/projects/elie/sir-edmund/engine/products/<product_id>` with the actual ID substituted, run `mkdir -p "$P/12_quality_control"`, and write `"$P/12_quality_control/inspector_blind_reading.json"`. Check syntax with `python3 -m json.tool "$P/12_quality_control/inspector_blind_reading.json" >/dev/null`. When the subagent harness requires `SubagentHandback`, call it last with the full report and artifact path. Do not duplicate delivery through `SendMessage` or rely on final plain text.

## Measure prongs and gallery bars in calibrated photo overlays

1. Use the original `source/vue-*.jpg` files, not thumbnails or an earlier comparison sheet. Start with the existing fitted cameras. Take the stone's girdle and clipped corners as reference geometry; project a 3D ruler in 0.5 mm steps below the girdle through each fitted camera onto its source image. Measure the visible top and bottom of the gallery bar in several rear, oblique and profile views. Do not use a single pixels-per-mm conversion across a perspective image. Record the source view numbers, measurement and uncertainty in the product's `blueprint.json`.
2. Snapshot the generator and blueprint before changing either. For the Rosalind example, run from the VM:
   ```bash
   cd /projects/elie/sir-edmund
   R="$PWD/site/catalogue/par-type/bagues/pierres-de-couleur/SE-027-rosalind"
   G=tools/pieces3d/se027_rosalind.py
   mkdir -p "$R/essais"
   RUN=$(mktemp -d "$R/essais/gallery-XXXXXX")
   cp "$G" "$R/blueprint.json" "$RUN/"
   mkdir -p "$RUN/3d"
   # After editing the generator and blueprint, build into staging:
   timeout 600 blender -b --python-exit-code 1 -P "$G" -- "$RUN/3d" >"$RUN/blender.log" 2>&1
   test -s "$RUN/3d/rosalind-or-rose.glb"
   ```
   Stop on a failing build or missing output. Read the full log and run the existing GLB collision checks before promoting anything. Do not pipe Blender directly into `grep` and use the pipeline status as proof of success.
3. Render matching close-ups with the same pose, scale and crop for photo and GLB. Check bar height, cross-section and clearance from the pavilion separately, then check where each prong meets the bar and where the branches cross. After moving a bar outward to clear the pavilion, remeasure its projected height: in the observed iteration it appeared about one bar-height too high even though its thickness was already right. Verify the crossing in two oblique views, not just the profile.
4. If a profile still looks wrong, sweep nearby camera angles before changing the geometry. Hold the viewer pose, wait for a settled frame, and reject empty render masks before taking bounding boxes or scoring silhouettes. Keep the existing angle if it still scores best. Once the geometry matches, tune lighting or metal separately in `site/visionneuse/src/bague-3d.js`; viewer-only material overrides are not baked into the exported GLB and will not automatically carry over to Shopify.
5. Keep the staged GLBs, blueprint evidence and a photo-left/render-right comparison sheet together. Include the rear, rear three-quarter, top and profile angles so the next reviewer can distinguish geometry changes from lighting or camera changes.
