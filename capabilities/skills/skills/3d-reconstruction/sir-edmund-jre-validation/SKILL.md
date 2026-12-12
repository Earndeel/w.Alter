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
