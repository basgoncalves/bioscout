# Hand-off: FEBio knee contact / bone-loading stage in bioscout

Status as of 2026-11-24. Written for an agent picking this up cold.

## Goal
Bas (Charite_Data MSK-validation project, `C:\Users\Basilio\ucloud\Charite_Data`) wants
localised TKA contact pressure + insert/bone stress & strain for the instrumented-knee
subjects, driven by OpenSim IK and the measured (in vivo) knee load. First case:
**K2L, session 11_03_24, trial Gehen_01, iteration gpkv4_handsfield_pct50**
(`tests/_data/simulations/K2L/11_03_24`). bioscout is generic -- nothing Charite-specific
belongs in it except sensible defaults.

## What exists (all in `bioscout/simulate/febio/`)
| file | what |
|---|---|
| `geometry.py` | osim2febio: every `<Mesh>` of an .osim -> body frame (scale_factors + PhysicalOffsetFrames), pymeshfix repair per connected piece, Botsch isotropic remesh (gpytoolbox), Taubin smooth, TetGen. Writes `<model dir>/geometry_febio/<part>.stl / _tet.vtu / .feb` + `manifest.json`, `report.csv`. CLI: `bioscout model febio-geometry MODEL.osim --tet [--bodies ..] [--edge-map fem_cond.vtp=0.0012 ..]` |
| `knee_contact.py` | implant-only model: rigid femoral component (GPK `fem_cond.vtp`) on deformable UHMWPE insert (upper piece of GPK `tib_plat.vtp`; lower piece = tray+stem). Pose from GPK `Lerner_knee_<side>` splines in the .osim; femur then *settled* (AP/ML grid search to lowest seat, then bisection seat, -0.02 mm interference so contact is active at iteration 1). Load = in vivo force via `LoadMap` (`frame: orthoload` default: +x lateral, +y ant, +z sup, Fz<0 compression; or `tibia`). FEBio 4 .feb writer, run, post (pressure map, area, medial fraction, von Mises, principal strain). `pick_instants`: heel_strike, peak1, midstance, peak2, toe_off inside the longest run of |F| > 30 % max. |
| `bone_model.py` | elastic bone model: distal femur + proximal tibia segments (120 mm), cortical shell 3 mm 17 GPa / trabecular 0.5 GPa, box-cut fill under the femoral component (trabecular), CoCr component, Ti tray, UHMWPE insert; tied-elastic interfaces; rigid loading cap on the femur top (reference point placed **above the insert centre** so the force line passes through the knee); distal tibia fixed. Stats only within `roi_mm` (60) of the knee centre. |
| `stage.py` | `bioscout simulate febio <session> --iteration X --trial Y [--instants a,b] [--bones] [--replace]`. Finds febio4 (FEBio Studio install under `C:/Program Files/FEBio*/bin`). Implant model -> `<trial>/febio/`, bone model -> `<trial>/febio_bone/`; per instant `model.feb/.log/.xplt`, `contact_pressure.png`, `summary.json`; per trial `summary.csv`, `febio.log`. session.yaml `febio:` block documented in the module docstring (exe, model, load_file, load_frame, load_columns, instants, free_varus, use_ik_adduction, model_type, bone{...}). |
| `cli.py` | `simulate febio` action (+ `--instants`, `--bones`), `model febio-geometry` forwarding, new top-level verb `open` (`bioscout open FILE` / `bioscout -open FILE`: .xplt/.feb -> FEBio Studio, else OS default). `__main__.py` maps `-open` -> `open`. |

Geometry folders on Bas's disk: `Charite_Data/models/generic/GPK/geometry_febio` (all
bones, 1.2 mm contact parts) and `geometry_febio_bone_2.5mm` (built by `--bones`, coarse).

## Decisions / findings (keep)
- **GPK knee splines are NOT fitted to the GPK implant surfaces**: kinematic pose leaves
  0-9 mm gap or rim contact -> settling step is mandatory (without it: contact on the
  anterior rim, 107 MPa).
- **IK knee adduction is NOT applied** by default (`use_ik_adduction: false`): -4.6 deg
  at peak1 put 100 % load on one condyle (medial 0 %). With 0 deg: medial 68 %.
- Bone-model shaft-stress artefact: force at the cap centroid + locked cap rotations =
  cantilever (82 MPa at the cap). Fixed by moving the cap reference point over the knee
  + ROI-limited stats. **The re-run after this fix exists (febio_bone/peak1, 2026-11-17
  ~19:30) but nobody has looked at it yet** -- the session could not stage files that
  deep (bridge limit 7 levels).
- FEBio built from GitHub without MKL only has skyline: needs `symmetric_stiffness 1`
  and runs out of memory on the bone model. Use the FEBio Studio binary (Pardiso).
- Units in FE: mm, N, MPa. Tibial-plateau frame = OpenSim: x anterior, y superior, z right
  (medial for a left knee).

## Results so far (K2L Gehen_01, gpkv4_handsfield_pct50)
- Implant model peak1 (27.6 deg flexion, 2152 N, adduction 0): medial 68 %, area
  137 mm2, peak 58.7 MPa, insert von Mises peak 16.6 MPa. Equilibrium OK (~1-2 %).
- Earlier test (15 deg, generic angle): area 136 mm2, mean 16 / peak 43 MPa, medial 58 %.
- Bone model: peak1 (after fix) and peak2 (before fix -- re-run it) in `febio_bone/`.

## Missing / next steps
1. **Check the fixed bone run** (`febio_bone/peak1/summary.csv`, `model.xplt` via
   `bioscout open`): contact force ~ applied, medial ~60-70 %, no stress peak at the cap.
   If the shaft still dominates, try `free_varus: true` (+ in vivo frontal moment).
2. Re-run `peak2` and the other instants with `--bones --replace`.
3. **Validate the OrthoLoad -> tibial mapping sign** (`LoadMap.lateral_sign/moment_sign`)
   against the Charite documentation; `free_varus` path is untested.
4. Bone model quality: GPK bones are smaller than the implant; tied interfaces only cover
   7-44 % of surface nodes; box-cut fill also wraps behind the posterior condyles. Fine
   for relative comparisons, not absolute periprosthetic strain.
5. Load from **model-predicted JCF** (JRA output) as an alternative `load_source`, so FE
   results can be compared in vivo vs SO/CEINMS.
6. Mesh convergence check (insert 1.2 vs 0.8 mm); UHMWPE plasticity (currently neo-Hookean).
7. Packaging: add pyvista, pymeshfix, gpytoolbox, tetgen to requirements/setup extras;
   CHANGELOG entry; tests. Nothing committed to git yet. cli.py / __main__.py were rewritten
   with LF line endings (originally CRLF) -- diff with `--ignore-all-space`.
8. Clean-up in Charite_Data: `tests/febio_contact/` (old standalone knee_fe.py, run_trial.py,
   notebook) and `code/charite_tools/osim2febio.py` are superseded by bioscout -> move to
   `_to_delete/` once confirmed.
9. Bas's conventions: one entry point per feature, explicit `bioscout simulate <stage>`
   commands, bioscout stays generic, logs under `<project>/logs/`.

## How to run
```bash
conda activate msk311   # pip install pyvista pymeshfix gpytoolbox tetgen (done once)
cd /c/Users/Basilio/ucloud/Charite_Data
bioscout simulate febio tests/_data/simulations/K2L/11_03_24 \
  --iteration gpkv4_handsfield_pct50 --trial Gehen_01 --instants peak1          # implant
bioscout simulate febio tests/_data/simulations/K2L/11_03_24 \
  --iteration gpkv4_handsfield_pct50 --trial Gehen_01 --instants peak1 --bones  # bone
bioscout open tests/_data/simulations/K2L/11_03_24/3_iterations/gpkv4_handsfield_pct50/Gehen_01/febio_bone/peak1/model.xplt
```
FEBio Studio viewing: last step, hide femoral_component/insert/tray, Color Map ->
Effective stress or Lagrange strain, range "user" (~20 MPa) for bone.
