# bioscout hand-off (2026-12-01)

Where the work stopped and what still needs fixing. Version **3.3.3** (`bioscout/__init__.py`; `setup.py` reads it
from there, `README.md` lines 7 and 116 carry it too -- update all on every bump).
The previous hand-off (Moco, 3.2.1-3.3.0 layouts) is in git: `git show ebeaa16:bioscout/hand-off.md`.
GPK model work has its own file: `bioscout/models/generic/GPK/hand-off.md`.

Rules that apply to every session: `CLAUDE.md` (never mix OpenSim and pyosim inside an iteration; `bioscout/pyosim`
is mirrored in bioscout_web `py/pyosim` via `tools/sync_pyosim.py`). Bas commits and pushes himself (author Bas, no
co-author line). New features are tested first on `example_data/orthoload/simulations/H1_orthoload/11_05_06`.

## 1. State of the repo

- **Committed:** `d654fe3` "bioscout 3.3.3" (CLI `FORWARDS` table, `model check` / `model validate` forward their
  tail, `model/cli.py` -> `model/check_geometry.py`, MRS removed, uncrossed-coordinate reserves, session summary
  cache, ranked hover on trial pages, `model validate` argv fix + hip ligament checks, GPK 020c script).
- **Not committed yet (2026-12-01, afternoon)** -- section 1b lists what each change is:
  `cli.py`, `__main__.py`, `core/analysis.py`, `core/jcf_contributions.py`, `session/iteration.py`,
  `session/config.py`, `session/recording.py`, `simulate/opensim.py`, `simulate/pyosim_backend.py`,
  `simulate/run_tool.py` (new), `simulate/febio/stage.py`, `plot/live.py`, `plot/session_summary.py`,
  `plot/model_summary.py`, `plot/jra_compare.py`, `plot/summary_web/sessionhtml.js`, `summaryhtml.js`,
  `settings.py`, `user_settings.py`, `utils/shared.py`, `emg/ceinms_quality.py`, `templates/session_01/session.yaml`,
  `tests/test_cli.py`, `README.md`, the hand-offs; `simulate/fast_ma.py` + its API doc are `git rm`'d (staged).
- **From another session, same afternoon (not described here, check before committing):**
  `pyosim/upgrade.py` (new: OpenSim 3.x model -> 4.x layout in plain XML), `pyosim/model.py` (calls it on load),
  `pyosim/ik.py`, `tests/test_pyosim_upgrade.py` (new), a changed line in `simulate/run_tool.py` (v3 models are
  upgraded instead of refused), and `py/pyosim/*` in bioscout_web.
- **Local only** (`example_data/` is git-ignored), H2R `session.yaml`: `instrumented_side: r`; Gehen_01
  `side: r`, `time_range: [6.82, 7.53]` (right stance; Gehen_02 still has the full window 4.842-6.551);
  `summary_intro` / `summary_notes` removed (notes saved in
  `4_outputs/session_yaml_summary_notes_removed_2026-12-01.txt`); new iterations `gpk_v4_020c`,
  `catelli_v4_pyosim`. `4_outputs/Catelli_vs_Catelli-pyosim/` created;
  `4_outputs/catelli_v4_Gehen_01_timing_before_side_r.json` = the old timing.
- **Results on disk that are stale:** every iteration's Gehen_01 except `catelli_v4` (IK/ID/MA) and
  `catelli_v4_pyosim` (IK/ID) is still from the old window 6.09-7.766 s, both legs. `catelli_v4` SO/JRA too.
- **bioscout_web:** `src/summaryhtml.js` (marker-name groups) changed; `py/pyosim` changed by the other session.
- **Scratch to clear:** `_dbg/`, `_stage/` at the repo root.
- `bioscout/models/generic/FBM_DeepHipMuscles/geom/` (3.7 MB meshes) is not ignored (only `Geometry/` is).
- Conda environment with OpenSim: **`msk311`**. The system Python has `bioscout` but no `opensim`.

## 1b. Session 2026-12-01 (afternoon; uncommitted)

What ran on Bas's machine: `simulate -h`, `--dry-run`, and one real run of `catelli_v4` + `catelli_v4_pyosim`
Gehen_01 that got through scale and exbiomec and stopped at MA (bug since fixed, not rerun). Everything else
below was only checked by parsing the files and by a stubbed run of the planning code.

- **`simulate` has one form:** `bioscout simulate SESSION [STAGE ...] [options]`; one parser
  (`cli._simulate_parser`), `_simulate_main` plans and loops, `_simulate_stage` runs one stage.
  - no stage = scale (missing models only; `--rescale` rebuilds) -> exbiomec -> ma -> so
  - `--iteration` / `--trial`: commas and wildcards; `--dry-run` prints the plan; `--by stage|iteration`
  - a stage-only option without its stage is an error; a failed stage stops the run and lists what was not run
  - plan, step headers and the final per-stage table go to the terminal as well as the log (`_say`)
  - the session page is rebuilt once at the end (`BIOSCOUT_DEFER_SESSION_SUMMARY`), also after a failure
  - old order `simulate STAGE SESSION` is still read and prints the new form
  - pre-checks: missing scaled model -> one line, stop; OpenSim iteration picked but no `opensim` module ->
    one message naming the iterations and a `conda activate` line, stop
- **A step that raises is never "ok"** (`session/iteration.py`): `[... ERROR]` lines are collected and force
  `res["ok"] = False`. Before, IK failing under `--replace` passed the verify step on the previous run's files.
- **`simulate run-tool SETUP.xml [...] [--engine opensim|pyosim]`** (`simulate/run_tool.py`): an OpenSim setup
  file without a session. OpenSim: IK, ID, Analyze, Scale, RRA, CMC, Forward, IMU tools. pyosim: IK and ID.
  Test case: `C:/OpenSim 4.4/Resources/Models/Leg39/leg39_swing_IK_Setup.xml`. Never run on a real engine.
- **`instrumented_side`** replaces `measured_side` in session.yaml (`measured_side` / `implanted_side` still read).
- **Trial `side: r|l` = side of interest:** MA only for that leg (OpenSim: 6 coordinates, 40 muscles; pyosim:
  that leg's unlocked leg coordinates taken from the model), the other leg's old MA files are removed, JCF
  contributions only for that leg's joints with the other leg's muscles as one source. IK / ID / SO stay
  whole-body. Catelli Gehen_01 MA 16.5 s -> 3.7 s (the window is also shorter). CEINMS with `side: r` untested.
- **Session summary page** (`sessionhtml.js`): one moment-arm DoF per plot with a dropdown; shared time cursor
  across all "% of trial window" plots; Ligament dynamics folds its force/strain row; ligament plots use the
  iteration colours with one line style per ligament. Seen working by Bas except the dropdown / cursor (not
  confirmed).
- **Marker RMSE groups** (`summaryhtml.js`, both repos): Charite names added (GTR, PELV, MCO, LCO, TUTI, SHANK,
  CAFI, MMA, LMA, MET); the ankle badge used RHEEL only.
- **3D view / body positions:** `external_biomechanics/body_positions.sto` is now written at IK by the
  iteration's engine (`write_body_positions` in `simulate/opensim.py` and `simulate/pyosim_backend.py`), no
  longer by pyosim's ID (`pyosim/id.py` `run(body_positions=False)`; default True for the web engine -- run
  `tools/sync_pyosim.py`). `plot/live.py` `collect` now passes the file to the pages (it never did, so the
  3D view always said "no body positions"). OpenSim version never run.
- **One knee sign convention on the pages** (`summaryData` in `plot/summary_web/summaryhtml.js`): extension
  positive (GPK / Lernagopal). Models with flexion-positive knees (Catelli, Hagen, Rajagopal) get every
  `knee_angle` quantity negated (IK angle, ID moment, MA moment arms / moments, solver moments, reserve),
  per side; detected from the quadriceps' knee moment arm, else the IK angle. `D.kneeFlipped` says which.
  Checked with node on H2R: vaslat knee MA catelli 41, hagen 41, 020b 36, lernagopal 44 mm (all > 0).
  Not done: the matplotlib figures (`plot/model_summary.py` fig2 / fig4) and bioscout_web's own copy.
- **OpenSim vs pyosim on the same trial agree** (H2R Gehen_01): Lernagopal angles 0.06-0.23 deg RMS, ID
  0.04 N m/kg, JCF 0.10-0.13 BW; Catelli JCF 0.15-0.23 BW (pyosim iliopsoas lower, soleus / rectus higher).
  The figures looked different because (a) iterations had different trial sets / windows -> `model_summary`
  now keeps only trials every iteration has over the same window, and (b) each engine keeps slightly
  different frames (OpenSim IK 6.819, SO 6.813; pyosim 6.830) and each was normalised to its own window ->
  `model_summary` now normalises every iteration over the common window, and pyosim IK takes the nearest
  frame at the start as OpenSim does (`pyosim/ik.py`, mirrored: run `tools/sync_pyosim.py`).
- **Bones in the 3D views** (trial page, live, session page): IK now also writes
  `external_biomechanics/body_orientations.sto` (quaternions; `simulate/quat_file.py`, called from both engines'
  `write_body_positions`); `plot/meshpack.py` reads the scaled model's `.vtp` meshes, scales and thins them
  (~500-1000 triangles a mesh, cache in `4_outputs/.mesh_cache/`); `drawBones` in `summaryhtml.js` paints them
  on the 2D canvas (its source is inlined into the trial page). Session page: one mesh set per iteration
  (`meshz`), a "Model + joint kinematics" block (3D left, fixed height; picked run = thick line). Runs without
  orientations fall back to the stick figure. Checked: pyosim orientations reproduce body_positions exactly;
  a node render of lernagopal_pyosim/Gehen_01 shows a correct skeleton. **OpenSim branch never run**
  (`getTransformInGround(state).R()`); the six pyosim runs of H2R got their orientation file from a one-off script.
- **Geometry folder beside the scaled models** is now a real folder of hard links holding every generic's
  meshes (was a junction to the first generic's folder -> Catelli hand bones "not found"); no junction in the
  iteration folders any more.
- **Compact run log** (`log_style`, default compact): stage box + `engine:` line, then per trial one
  `time range ... out.log` line and one result line per step.
- **Logging:** one line instead of the OpenSim import traceback.
- **Removed:** `ma_method` setting and the `fast` muscle analysis (`simulate/fast_ma.py`); the
  `python settings.py` runner and its two example functions (`settings.py` 981 -> 614 lines).
- **Run-log name** for `simulate`: verb + stage names (`simulate_ma_so_<iteration>`).
- `tests/test_cli.py`: simulate tests rewritten for the one form; the same 6 old failures remain
  (`project` verb, `lab`, help checks).

### Open observations from today
- **Catelli / Rajagopal marker errors:** thigh markers RTHIGH01/03/05/06 reach 50-65 mm twice per cycle on
  `catelli_v4` (pelvis markers 10-15 mm); hip RMSE ~19 mm for GPK, 26-29 mm for Catelli / Rajagopal (scaled with
  `setup_scale_rajagopal.xml`). To check: static marker errors of the Catelli scale, IK with pelvis weight 2,
  weight 0 on RTHIGH05/06.
- **Model ranking at P2 (H2R, old window):** 018 3.96 BW, 019f_k1 / 020b ~4.31, others 4.7-5.0, in vivo 2.66.
  018 is lowest because it has no ligaments. 020b is ~1 BW higher than the rest at 0-15 % of the window: unexplained.
- **Project summary page** (asked, not built): `summary_project.html` with per-run 101-point summaries
  (~25 kB a run) + model metrics, linking to the session pages; full copies would be ~0.65 MB a run.
- **`simulate ik --model X --markers Y`** (flags, no setup file): discussed as a thin layer over `run-tool`; not built.

### Next: retire `settings.py` (agreed order)
1. Bas reruns Catelli (section 4) and commits today's work = the known-good point.
2. True defaults (`MUSCLE_GROUPS`, `JRA_COLUMNS`, EMG / CEINMS values, plot settings) move into `user_settings.py`
   as plain data. `user_settings.py` must stay import-free (it is loaded first by every command).
3. Project discovery (`Subjects`, `SUBJECTS`, `sessions`, model table, `CAPTURES`, `GROUPS`) moves to where a
   `Project` is opened, reading `project.yaml`; `settings.py` runs this at import today.
4. The ~20 import sites switch over (`import settings`, `from bioscout import settings`, `utils.settings`); the
   legacy loaders go (`scaffold_settings`, `write_updated_settings`, `-b settings.py` batch mode = 3.1 item 1);
   Bas `git rm bioscout/settings.py`. `init --from-settings` stays until no ucloud project has a `settings.py`.
5. After each step Bas runs `simulate $S --dry-run`, one real stage on H1 and `tests/`: the assistant's shell
   cannot import `bioscout.utils` (no scipy, disk full).

## 2. Written but never run (no OpenSim in the assistant's shell) -- check these first

| Change | Where | How to check |
|---|---|---|
| `model validate` argv fix | `model/inspect/__main__.py` | `bioscout model validate -i <scaled.osim>` |
| Hip ligament validation | `model/inspect/ligaments.py` | same command on `gpk_v4_019f_k1_scaled.osim`; expect `ligaments.csv`, `ligament_checks.csv`, `ligament_rom.png`, `ligament_moment.png`; teres and ischiofemoral should warn |
| Trial header `[trial] STEP -> output folder` | `utils/shared.py` `trial_header`, `session/iteration.py` `_in_step_log` | any `bioscout simulate` run |
| Session summary: Intro (`summary_intro`), foldable sections, ranked % hover | `plot/session_summary.py`, `plot/summary_web/sessionhtml.js` | `bioscout plot session_summary $S`, open the page |
| pyosim weld-loop lock, uniform time grid | `pyosim/model.py`, `pyosim/id.py`, `pyosim/so.py` | rerun `gpk_v4_020b_pyosim` from IK: `--replace exbiomec ma so` (old results are invalid) |
| Arm / toe actuators for the literature models | H2R `session.yaml` | `--replace so` on `rajagopal2015 catelli_v4 fbm_deephip hagen2026`; hip JCF should drop from ~10 BW |
| `log_run_gap` setting | `user_settings.py` | `bioscout settings set log_run_gap 0` |
| GPK 020c | `GPK/dev/v4_020/` | `bioscout model validate -i .../GPK_v4_020c.osim`; `simulate $S --iteration gpk_v4_020c exbiomec ma so` |
| Catelli OpenSim vs pyosim, `side: r` | H2R `catelli_v4`, `catelli_v4_pyosim` | section 4; then `4_outputs/Catelli_vs_Catelli-pyosim/fig3_agreement.png` has both engines |
| stop on a failed step | `session/iteration.py` | a stage that logs `[... ERROR]` ends `NOT OK` and `simulate` stops |
| `run-tool` | `simulate/run_tool.py` | `bioscout simulate run-tool leg39_swing_IK_Setup.xml` (both engines) |
| summary MA dropdown + shared cursor | `sessionhtml.js` | `bioscout plot session_summary $S`, hover a plot |
| CLI forwards | `cli.py` `FORWARDS` | `bioscout model check`, `model validate -i X --no-strength`, `plot session_summary $S` |
| uncrossed reserves | `so_actuators.py` | `--replace so` on a Rajagopal-type iteration: `actuators_so.xml` arm reserves = 110 % peak ID |

## 3. Fixes needed

### 3.1 CLI structure (review 2026-12-01) -- items 2-6 done; item 1 open (goes with retiring settings.py)
1. **Two entry points.** `bioscout.exe` -> `cli.py:main` (1408 lines, verb grammar). `python -m bioscout` ->
   `__main__.py:main` (1817 lines: old flag CLI, batch mode, `run_gui_mode`, TPS mode). `cli.main` forwards to
   `__main__` for the old spellings, so the two can behave differently for the same command.
   Fix: `__main__.py` = `from bioscout.cli import main`; move the batch runner (`run_batch_mode`,
   `_run_one_session`, ...) to its own module; check whether `run_gui_mode` is dead (desktop GUI was removed).
2. **`--model` hijack** (`__main__.py` ~line 81): any command containing `--model` (except `plot jcf`) is sent to
   the mesh check. `python -m bioscout model validate --model X` runs the wrong tool. Remove.
3. **`model check` options declared twice:** `cli.py` 143-151 and 860-870 rebuild the argv for `model/cli.py`.
   Fix: forward the tail like `mri2msk`; rename `model/cli.py` (it is only the geometry check) to
   `model/check_geometry.py`; update `model/__main__.py`, `tests/test_model.py`.
4. **`model validate`** rebuilds an argv from three options (`cli.py` ~963); the inspect `all` command has more
   (`--no-ligaments`, `--no-strength`, `--lit`, `-n`, ...) that cannot be reached. Forward the tail.
5. **16 hand-written forwards** in `route()` (`cli.py` 1245-1324), each paired with a stub
   `add_parser(..., add_help=False)`. Replace with one table `{("plot", "jcf"): "bioscout.plot.jcf:main", ...}`
   that also generates the help entries.
6. **MRS still wired** (MATLAB solver, replaced by Moco): `cli.py` line 70 alias, 310-315, 1270-1273;
   `simulate/mrs/`; `core/analysis.py` `run_mrs`, layout paths; `settings.py` `enable_mrs`, `mrs_dir`,
   `matlab_exe`; `tests/test_cli.py`; `docs/MRS.md`. Bas runs the `git rm`.
7. Other sub-module CLIs (`model/edit/cli.py` 480 lines, `model/moment_arms/cli.py` 429, `model/tps/cli.py`,
   `model/mri2msk/cli.py`, `simulate/moco/cli.py`) own their parsers and are forwarded whole: fine. Check
   `edit`, `tune-ma`, `tps` in `cli.py` for options copied from them.

### 3.2 Logging -- skips shown, `log_run_gap` default 60: done
- `simulate scale` on an existing model prints only "ok"; the "model exists (replace=True rebuilds)" line goes to
  the log. Show skips in the terminal.
- One log per command vs grouped: now a setting (`log_run_gap`, default 15 min). Bas leaned towards one per
  command; decide and change the default. A "one log per calendar day" mode does not exist.

### 3.3 JCF contributions: reserve / unbalanced-torque artefact -- open, needs Bas's decision on the method
- `core/jcf_contributions.py` `split_reserves` reruns JRA with reserve columns zeroed. OpenSim's JRA derives
  accelerations from the applied forces, so removing a torque gives fictitious accelerations and a force change at
  other joints (0.5 BW "Reserve actuators" at the hip from a 5 N m knee-adduction reserve in `gpk_v4_020b`).
- Same mechanism made the hip JCF ~10 BW for models with muscle-less arms (arm reserves pinned at 1 N m).
- Fix: prescribe the IK accelerations in the split runs (or compute the split analytically); until then the
  "Reserve actuators" share is not a physical load.

### 3.4 SO actuators -- done (`uncrossed:`), per-model lines in H2R session.yaml can go once checked
- A coordinate no muscle crosses (arms, mtp) gets the 1 N m `default` reserve and saturates. Make
  `simulate/so_actuators.py` give such coordinates `110pct` automatically; then drop the per-model lines from
  session.yaml.

### 3.5 Session summary speed
- Done: contribution grouping per source instead of per row; zlib level 6.
- Left: every rebuild re-reads all iteration x trial folders (~1000 file opens, 13 000 stat calls for 36 runs).
  Cache each trial's collected payload keyed on file mtimes.
- Trial pages (`summary_web/summaryhtml.js`) still have the old hover; port the ranked hover.

### 3.6 Scaled-model validation (asked for, not built)
- `scale` writes `scale_setup.xml`, `static_pose.mot`, `marker_experimental_jc.trc` flat into
  `models/personalised/<subject>/<session>/`, overwritten by the last iteration scaled; scale factors are one file
  per engine. Wanted: a folder per scaled model (`<name>_scaled/`) with its own scale files, static marker errors,
  scale-factor table, muscle check vs generic, and a `validation.html`. `model validate` already writes
  `validation/<model>/` next to the model; merge the two.

### 3.7 Project folder names (decision pending)
- `bioscout init` creates `generic models/` beside `models/personalised/`. Options: `models/generic` +
  `models/personalised` (keeps every `model_scaled:` path) or `models_generic` + `models_personalised`.
  Hard-coded in `core/analysis.py` (~374-388), `lab/web_engine.py` (5 places), the init template.

### 3.8 pyosim
- Weld-constraint loops: coordinates inside are locked at their default (`Model._weld_loop_coords`,
  `model.weld_locked`). Correct only when the loop closes at the default (GPK, Lernagopal). No constraint solver.
- pyosim JRA has no weld reaction: knee medial / lateral split is not modelled.
- `cmc.py` relies on the same lock (untested).
- SO now warns when SLSQP does not converge; it still keeps the last iterate for that frame.

### 3.9 GPK (details in `models/generic/GPK/hand-off.md`, update it)
- 020b: quadriceps knee moment arms match ChenFranklin2024 in OpenSim (`validation/compare_019f_k1_vs_020b`).
  Still to do: H2R results vs 019f_k1 / 020, patella-trochlea check in deep flexion (correction sits on its
  10 deg / 5 mm bounds).
- TFL knee moment arm has the wrong sign (via point `(0.0107, -0.405, 0.0324)` on the femur is anterior to the
  knee axis); x = -0.015...-0.02 gives a flexor arm near the literature. Proposed as 020c, not built.
- 019 ligaments: teres resting length and rotation direction, ischiofemoral engage pose.
- `GPK/dev/README.md` has no 019 section (the summary Intro therefore skips it).

## 4. Commands

```bash
conda activate msk311
S=C:/Git/bioscout/example_data/charite/simulations/H2R/11_08_15

# 1. Catelli, OpenSim vs pyosim, Gehen_01 right stance (IK/ID are done; close summary.html first)
bioscout simulate $S ma so --iteration catelli_v4,catelli_v4_pyosim --trial Gehen_01 --replace
bioscout plot model_summary $S --iteration catelli_v4,catelli_v4_pyosim --name Catelli_vs_Catelli-pyosim

# 2. GPK 020c (new iteration: scales, then IK/ID, MA, SO)
bioscout simulate $S --iteration gpk_v4_020c --trial Gehen_01

# 3. every other iteration on the new Gehen_01 window (long: ~22 iterations from IK)
bioscout simulate $S exbiomec ma so --trial Gehen_01 --replace

# run-tool
cd "C:/OpenSim 4.4/Resources/Models/Leg39" && bioscout simulate run-tool leg39_swing_IK_Setup.xml
```

## Session summary: curves reduced in Python (2026-12-01, uncommitted)
- `plot/session_reduce.py` = Python twin of `summaryData` (summaryhtml.js) + `reduce` (sessionhtml.js): one trial's files -> the
  101-point curves. `plot/session_summary.py` embeds that per trial (`r`, cache version 3) instead of the files (`z`); the page
  only draws. `sessionhtml.js` still accepts `z` (bioscout_web's session view sends files).
- A change to what a curve IS must be made in BOTH `summaryData` and `session_reduce.py`; `tests/test_session_reduce.py` compares
  them with node (H1 11_05_06 + H2R). Checked on 6 runs: same keys, max difference 1e-3.
- Size per run ~0.1 MB (was ~0.64 MB). Not the 25 kB first estimated: every IK coordinate, 12 muscles x 5 quantities, moment
  stacks of 6 DoFs and 20+ bodies' positions/quaternions are all kept.
- Same day: knee adduction moment arms on the pages (`MA_COORDS`, `live.collect`), moment-arm dropdown always shown, EMG quality
  as a coloured box in the activation panel, 3D dropdown lists ticked runs without body positions greyed out.

## Charite_Data on ucloud set up for the new bioscout (2026-12-01)
- `C:/Users/Basilio/ucloud/Charite_Data/simulations`: 16 participants now (was 6). Imported with `code/charite_tools` (all activities):
  H5L, H6R, H7R, H8L, H10R, K1L, K3R, K7L, K8L, K9L. H10R walking file 086 could not be read (ucloud file not on disk) -> 2 walking trials.
- Every session.yaml: `instrumented_side`, iterations `gpk_v4_018`, `gpk_v4_020c`, `lernagopal` + `_pyosim` twins (1 N m reserves as H2R example),
  generic models by absolute path `C:/Git/bioscout/bioscout/models/generic/...`. Old `gpkv4` renamed `gpk_v4_016` (yaml + 3_iterations folder;
  scaled model file still `gpkv4_scaled.osim`). Old yaml kept as `session.yaml.bak_2026-12-01`.
- Nothing run yet. Open: no EMG map for H5L, H7R, H10R, K7L (channels named "EMG 1L" ...; importer's EMG_CHANNELS does not know them), K1L/K3R have no
  EMG files; H5L walking is continuous (13 s windows) and needs cropping to single stance/strides; scaling the GENERIC 018 / 020c is untested
  (H2R's were edited scaled models); H3L/H4L/K2L/K4R/K5R still have walking only.
- Session page same day: actuator sets as letters under a scrollable table, row colours by RMSE vs in vivo, trial-page links, 3D view beside the
  table with segment groups (head = skull meshes of the torso), GRF arrow, real-time playback (`dur` in the reduced data, cache v4).

## Project summary + fit columns (2026-12-01 evening)
- `plot/project_summary.py` -> `<project>/summary_project.html` (`bioscout plot project_summary <project>`): best iteration per trial and
  mean per participant for a picked metric (JCF RMSE / r2 / peak vs in vivo at the instrumented joint, muscle moment vs ID, activation vs EMG);
  live server `/project`. Page code `projectPage` + shared `runFit` in sessionhtml.js. Reads the sessions' summary caches.
- Session table: extra column groups, per joint muscles-without-reserves moment vs ID (RMSE, r2) and activation vs EMG (RMSE, r2); table
  column capped at 48vw and scrolls sideways.
- Live: per-command run tracking (`live.end()` from cli route), project names in the session lists, `/?ses=`.
- Charite_Data: `code/charite_tools/grf_split.py` (GRF per foot, walking windows = instrumented stance) applied to all 16 sessions;
  `setup_scale*_noC7.xml` for sessions without C7. 4 lernagopal_pyosim runs (H2R H3L H6R H8L) need `--replace` after the split.
- Another session works on `plot/session_summary_v2.py` (+ sessionskin_v2.js) in parallel; it imports session_summary / sessionhtml.js.
