# bioscout hand-off (2026-12-01)

Where the work stopped and what still needs fixing. Version **3.3.3** (`bioscout/__init__.py`; `setup.py` reads it
from there, `README.md` lines 7 and 116 carry it too -- update all on every bump).
The previous hand-off (Moco, 3.2.1-3.3.0 layouts) is in git: `git show ebeaa16:bioscout/hand-off.md`.
GPK model work has its own file: `bioscout/models/generic/GPK/hand-off.md`.

Rules that apply to every session: `CLAUDE.md` (never mix OpenSim and pyosim inside an iteration; `bioscout/pyosim`
is mirrored in bioscout_web `py/pyosim` via `tools/sync_pyosim.py`). Bas commits and pushes himself (author Bas, no
co-author line). New features are tested first on `example_data/orthoload/simulations/H1_orthoload/11_05_06`.

## 1. State of the repo

- **Committed:** `ebeaa16` "bioscout 3.3.2" (pyosim fixes, `bioscout run` removed, session summary Intro / folding /
  ranked hover, trial header, `model validate -i/-o`, four new generic models, GPK v4_017-020b dev + validation).
- **Not committed yet (2026-12-01):**
  - `bioscout/model/inspect/__main__.py` -- `main(argv=None)` (fixes the `model validate` TypeError) + ligament step
  - `bioscout/model/inspect/ligaments.py`, `validation/literature_ligaments.csv` -- new
  - `bioscout/cli.py` -- `validate` help text
  - `bioscout/user_settings.py` -- `log_run_gap`
  - `README.md` -- version 3.3.2
  - this file
- **Local only** (`example_data/` is git-ignored): H2R `session.yaml` (`summary_intro`, iterations `rajagopal2015`,
  `catelli_v4`, `fbm_deephip`, `hagen2026`, `lernagopal`, `gpk_v4_020b`, `gpk_v4_020b_pyosim`, arm actuators) and
  `example_data/charite/setupFiles/setup_scale_rajagopal.xml`, `setup_scale_lernagopal.xml`.
- **bioscout_web:** `py/pyosim` synced (`--check` passes); commit it there. Delete `.git/stale-index-lock-claude`.
- **Scratch to clear:** `_dbg/`, `_stage/` at the repo root.
- `bioscout/models/generic/FBM_DeepHipMuscles/geom/` (3.7 MB meshes) is not ignored (only `Geometry/` is).

## 1b. Session 2026-12-01 (3.3.3, not committed, never run with OpenSim)

- **GPK_v4_020c** (`models/generic/GPK/dev/v4_020/make_020c.py`): TFL femoral via point x +0.0107 -> -0.020 m,
  knee MA RMSE vs ChenFranklin2024 22.8 -> 3.0 mm (pyosim). H2R scaled model + iteration `gpk_v4_020c` added.
- **CLI:** `FORWARDS` table in `cli.py` replaces the hand-written forwards in `route()`; `model check` and
  `model validate` forward their whole tail (`-i` -> `--model`, every inspect `all` option reachable);
  `model/cli.py` -> `model/check_geometry.py`; `--model` hijack removed from `__main__.py`.
  `simulate scale` says "kept existing ..." when it skips.
- **MRS removed from code** (cli, `core/analysis.py` run_mrs + layout paths, settings, test). Bas: `git rm -r
  bioscout/simulate/mrs docs/MRS.md`.
- **SO actuators:** a coordinate no muscle crosses (and not pelvis / weld-loop) that only `default` covers gets
  `uncrossed:` (default `110pct`) -- `muscle_crossed_coordinates()` in `simulate/so_actuators.py`.
- **Session summary cache:** `4_outputs/.session_summary_cache.json`, per trial, keyed on result-file +
  folder mtimes (H1: 7.2 s -> 1.4 s). Trials with a file that failed to read are not cached.
- **Trial pages:** ranked contribution hover on the total line (as on the session page).
- **log_run_gap** default 15 -> 0 (one log per command).
- 6 failures in `tests/test_cli.py` predate this session (stale tests: `project` verb, `lab`, help checks).
- Still open from section 3: 3.1 item 1 (single entry point / batch runner move), 3.3 (reserve split method),
  3.5 none, 3.6, 3.7, 3.8, GPK 019 ligament fixes.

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
| CLI forwards | `cli.py` `FORWARDS` | `bioscout model check`, `model validate -i X --no-strength`, `plot session_summary $S` |
| uncrossed reserves | `so_actuators.py` | `--replace so` on a Rajagopal-type iteration: `actuators_so.xml` arm reserves = 110 % peak ID |

## 3. Fixes needed

### 3.1 CLI structure (review 2026-12-01)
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

### 3.2 Logging
- `simulate scale` on an existing model prints only "ok"; the "model exists (replace=True rebuilds)" line goes to
  the log. Show skips in the terminal.
- One log per command vs grouped: now a setting (`log_run_gap`, default 15 min). Bas leaned towards one per
  command; decide and change the default. A "one log per calendar day" mode does not exist.

### 3.3 JCF contributions: reserve / unbalanced-torque artefact
- `core/jcf_contributions.py` `split_reserves` reruns JRA with reserve columns zeroed. OpenSim's JRA derives
  accelerations from the applied forces, so removing a torque gives fictitious accelerations and a force change at
  other joints (0.5 BW "Reserve actuators" at the hip from a 5 N m knee-adduction reserve in `gpk_v4_020b`).
- Same mechanism made the hip JCF ~10 BW for models with muscle-less arms (arm reserves pinned at 1 N m).
- Fix: prescribe the IK accelerations in the split runs (or compute the split analytically); until then the
  "Reserve actuators" share is not a physical load.

### 3.4 SO actuators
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
S=/c/Git/bioscout/example_data/charite/simulations/H2R/11_08_15

# literature models after the arm-actuator change
for I in rajagopal2015 catelli_v4 fbm_deephip hagen2026; do bioscout simulate $S --iteration $I --replace so || break; done
# pyosim iteration after the weld-lock change
bioscout simulate $S --iteration gpk_v4_020b_pyosim --replace exbiomec ma so
bioscout plot session_summary $S
bioscout plot model_summary $S gpk_v4_020b gpk_v4_020b_pyosim      # -> 4_outputs/

# commit what is pending
cd /c/Git/bioscout
git add README.md bioscout/hand-off.md bioscout/cli.py bioscout/user_settings.py bioscout/model/inspect
git commit --author="Bas <basgoncalves@hotmail.com>" -m "model validate: argv fix + hip ligament checks; log_run_gap setting; hand-off"
git push
```
