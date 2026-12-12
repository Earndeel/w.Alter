---
name: sir-edmund-tripo-jewelry-rebuild
description: Use when rebuilding a Sir Edmund catalogue jewel from a rough Tripo mesh, especially when Blender voxel remeshing fails or the stones need separate geometry and recessed seats.
---

## 1. Prepare the mesh and check stone placement

Work from `cd /projects/elie/sir-edmund`. For the validated Kensington example, set `SKU=SE-003` and `ITEM=site/catalogue/par-type/bagues/halo/SE-003-kensington`. Confirm the target dimensions, stone counts by row, and hidden rows before adapting this to a different SKU. Keep the original Tripo input and archive existing GLBs and renders before overwriting them.

Run `python3 tools/tripo_bijou.py "$SKU"`, then `python3 tools/tripo_controle_pierres.py "$SKU"`. Inspect `$ITEM/3d/tripo-h35/controle-pierres.png` at full size or crop the individual rows. The overlay draws stones at their actual diameters: check alignment, row spacing, and clearance from the centre stone and prongs. If Tripo's bumps are too blurred to reveal the pitch, use the confirmed count and space the row evenly within the visible bounds instead of fitting noise. Check the hidden row separately; a face-on image will not show it.

## 2. Reconstruct the metal outside Blender

Install the marching-cubes dependency in a project venv, not in the VM's PEP 668-managed system Python:

```sh
python3 -m venv --system-site-packages .venv-3d
.venv-3d/bin/python -m pip install scikit-image
.venv-3d/bin/python -c 'import skimage, numpy, scipy'
SIGMA=0.09 .venv-3d/bin/python tools/tripo_metal_lisse.py "$SKU"
test -s "$ITEM/3d/tripo-h35/metal-lisse.npz"
```

Use the prepared `metal-mm.npz` as the voxel reconstruction input. If Blender reports `Voxel remesher failed to create mesh`, check whether the mesh encloses a volume before tuning remesh resolution. Count undirected edge incidences (one face = boundary, more than two = non-manifold) and inspect XZ and YZ voxel slices if filling leaks. On Kensington, mirroring a triangle patch across a slightly tilted head left a step and an open seam even after adding 0.2 mm overlap. Keep the original Tripo triangles as the voxel input and apply the local head symmetry in voxel space instead; use the preparation report's `symetrie` fields (`cy`, `bout`, `z_min`) rather than copying the offsets to another SKU.

Verify that voxel filling produces a plausible solid and preserves the finger opening. Smooth the metal, remove the proxy stone bumps, and carve the seats from the planned stone positions before extracting the surface with marching cubes. Check that the centre prongs survive. `SIGMA=0.09` removed the remaining visible ripple on Kensington; treat it as a starting point, not a universal setting. Kensington's final metal volume was about 310 mm³.

## 3. Assemble, render, and gate delivery

Have `tools/tripo_bijou_blender.py` load `metal-lisse.npz` and assemble the separate stones. Render the head and hidden row from multiple angles:

```sh
LOG=$(mktemp /tmp/tripo-blender.XXXXXX.log)
VUES=trois-quarts,dos,cote RES=1400 SAMPLES=160 blender -b --python-exit-code 1 -P tools/tripo_bijou_blender.py -- "$ITEM" rendu >"$LOG" 2>&1
grep -E 'CONTR|GLB|fin|Traceback|Error' "$LOG"
```

Require passing geometry controls, newly generated exports, and a visual check of the renders. A previous headless run printed a Python traceback but exited 0; a completed background task or a `grep` match is not proof of a successful export. Check the bore roundness and continuity relative to the actual ring centre (`centre_y` in `Bijou.verifier` when needed). If a ray misses, compare the source and processed cross-sections before changing the verifier or its tolerance. Kensington's final controls used an 8.6 mm inner radius and 69 diamonds total. Inspect the three-quarter, back, and side renders for smooth metal, defined stones, recessed seats, intact prongs, and the visible hidden row.

For Kensington, verify that `3d/kensington-or-blanc.glb`, `3d/kensington-or-jaune.glb`, and `3d/kensington-or-rose.glb` are fresh and nonempty. If delivery to Monsieur's Mac is requested, run `scp -q "$ITEM"/3d/kensington-or-{blanc,jaune,rose}.glb mac:Desktop/` and verify with `ssh mac 'ls -lh ~/Desktop/kensington-or-*.glb'`. Desktop delivery does not validate the website viewer; check that separately before claiming it works.
