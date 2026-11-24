# bioscout hand-off — Moco + JCF layout 3.2.1 (2026-11-23)

Context for the next session. Work came out of the Charité MSK validation
(`C:\Users\Basilio\ucloud\Charite_Data`, see its `tests\hand-off.md` / `tests\summary.md`).
Env: conda `msk311` (OpenSim 4.6 with Moco/CasADi).

## 1. MRS -> OpenSim Moco (`bioscout/simulate/moco/`)

MATLAB is not installed, so the Muscle Redundancy Solver was replaced by Moco (`MocoInverse`).

| file | content |
|---|---|
| `config.py` | `MocoConfig` dataclass (model, IK, GRF, time, out_path, trial_dir, jra_model, side, w_effort / w_emg / w_jcf, jcf_joint, emg_file / emg_map / emg_scale, reserve_leg=1, reserve_strong=1000, passive, lowpass=6, mesh_interval=0.02, max_iterations, tolerance); `to_json` / `from_json` (ignores unknown keys) |
| `runner.py` | `check()`, `build_model()` (locked coords -> welds, WeldConstraints removed, other leg's muscles removed, DeGroote-Fregly rigid tendon, `<coord>_reserve` actuators), `run(cfg)` -> `moco_solution / _activation / _force.sto`, `moco_summary.json`, `moco.log` (C++ output redirected with `os.dup2`); calls `post.post()` when `cfg.trial_dir` is set |
| `post.py` | after the solve: `muscle_analysis/_MuscleMoments_<dof>_moco.sto` (force x MA moment arm), `moco/muscle_moments_<side>.png` + `muscle_moments.csv` (same figure as SO), JRA -> `joint_contact_forces/setup_JRA_moco.xml`, `output_moco.sto`, `figures/jrf_moco.png` (Moco solid vs SO dashed) |
| `cli.py` | `bioscout simulate moco check` / `run TRIAL [--model --time --side --out --mesh --w-effort --emg --w-emg --w-jcf --jcf-joint --passive --no-post --replace]` / `post TRIAL [--out]` |

Commands:
```bash
bioscout simulate moco run <trial> --side l --mesh 0.05            # effort only
bioscout simulate moco run <trial> --emg <emg.mot> --w-emg 1 --w-jcf 1e-3
bioscout simulate moco post <trial>                                 # JRA + figures for an existing solve
```

Known issues / decisions:
- JRA input `moco/moco_force_jra.sto` = moco_force + zero columns for every model actuator Moco did not solve
  (other leg, model's own reserves/residuals). Without it the hip JCF came out ~230-270 BW.
- Reserves already in the model are not added again (duplicate names broke the JRA).
- Default time window = IK range shrunk by one frame (Moco's filtered kinematics end slightly early).
- EMG `addScaleFactor` segfaults -> `emg_scale=None` by default. `w_jcf` 1e-2 does not converge; 1e-3 OK.
- `analyzeMocoTrajectorySpatialVec` with createRep segfaults (avoided).
- Mesh 0.02 is slow on the PC (plain ~15 min, EMG+JCF ~30 min); 0.05 ~1-2 min.

Results so far:
- Charité H2R `gpkv4_handsfield_pct05/Gehen_01`: plain Moco 2nd hip peak 5.42 BW; `w_jcf 1e-3` 4.53-4.55 BW (in vivo 2.87).
  EMG+JCF run (w_emg 1, w_jcf 1e-3, mesh 0.02) in `.../Gehen_01/moco`, plain run in `.../Gehen_01/moco_plain`.
  `bioscout simulate moco post Gehen_01` still to be run there by the user.
- orthoload `H1_orthoload/11_05_06/3_iterations/gpk_v4_017/Walking_01` (left, effort, mesh 0.05, 66 s):
  hip 2.27 BW (SO ~2.1, in vivo 2.38), knee 2.89, ankle 5.56. Muscle moments: ankle/subtalar/knee adduction
  RMSE 0-3 %; hip adduction/rotation and knee flexion 17-23 % (reserves, mostly swing).

## 2. Removing MRS (TODO, after Moco is confirmed)
- delete `simulate/mrs`; `core/analysis.py`: `run_mrs` -> `run_moco`, `LAYOUT_DIRS["mrs"]`, `mrs_*` layout paths,
  `_install_stage_dirs`; `settings.py`: `enable_mrs`, `mrs_dir`, `matlab_exe`; `cli.py` mrs parser/route/NESTED;
  `tests/test_cli.py`; `simulate/__init__.py` docstring; `session/iteration.py` comment; `docs/MRS.md`.
- User deletes `C:\Git\MuscleRedundancySolver` and runs the `git rm` himself.

## 3. joint_contact_forces layout 3.2.1 (`__version__ = "3.2.1"`)

```
joint_contact_forces/
    output_so.sto output_ceinms.sto output_moco.sto output_cmc.sto setup_JRA_*.xml out.log
    figures/        jrf_so.png jrf_so_vs_ceinms.png jrf_moco.png jrf_so_vs_cmc.png
    contributions/  contributions_<t>.sto/.png (+ legacy contributions_<t>/ detail folders)
    coverage/       jrf_<origin>_coverage_<plane>.png
```
- Single source of names: `simulate/jra_files.py` (`figure()`, `coverage()`, `contributions()`, `ensure_parent()`,
  `subfolder_for()`, `pick()` = falls back to legacy names and the flat location, `needs_update()`, `migrate_dir()`).
- Writers changed: `core/analysis.py` (SO / CEINMS / CMC figures, contributions), `plot/jcf_coverage.py`, `moco/post.py`.
- Readers changed: `plot/model_summary.py`, `plot/jcf_coverage.py`, `core/jcf_contributions.py` (`_measured_for`),
  `session/iteration.py`, `model/mri2msk/postwarp.py` + `gui_postwarp.py`, `devtools/bench.py`;
  Charité `code/`: `actuators_so/plot.py`, `actuators_so/contrib_so_vs_ceinms.py`, `charite_tools/compare.py`,
  `charite_tools/knee_video.py`, `muscle_sensitivity/ceinms_vs_so/build.py`, `muscle_sensitivity/rf_wrap/subjects.py`.
- New `session/update.py` + top-level verb: `bioscout update [ROOT ...] [--dry-run] [-v]` — finds trials in an old
  layout (SO legacy names, JRA legacy names/flat files), migrates them, writes `<trial>/.bioscout_layout` (3.2.1).
  Opening a trial also migrates it automatically (`_apply_layout` -> `jra_files.migrate_dir`).
- Tested on a mock folder and the orthoload copy only; SO/CEINMS/CMC writers and the Charité scripts are
  syntax-checked, not run end-to-end.

TODO:
```bash
python -m bioscout update C:/Git/bioscout/example_data/orthoload/simulations --dry-run -v
python -m bioscout update C:/Git/bioscout/example_data/orthoload/simulations
python -m bioscout update C:/Users/Basilio/ucloud/Charite_Data/tests/_data/simulations
```
- set the version in `C:\Git\bioscout\pyproject.toml` to 3.2.1 if it has one; commit.
- first real SO + contributions + CEINMS run -> check files land in figures/ contributions/ coverage/.

## 4. Charité tests this session (details in `Charite_Data/tests/montecarlo/summary.md`)
- Monte Carlo (Kainz et al. 2024) tests 01-04 in `tests/montecarlo/_results/test_0x_*`, overview
  `montecarlo_overview.pdf`. H2R Gehen_01 hip 2nd peak (in vivo 2.87 BW) cannot be reached by muscle coordination:
  floor 4.35 BW (paper reserves), 3.42 (20 % reserves), 3.56 (hip-flexion reserve), EMG+JCF QP 4.35 at λ=100.
- Best examples for slides: hip `gpkv4_ipwrapT_a20` (muscle_sensitivity/3_iliopsoas_moment_arm, hip RMSE 1.06 -> 0.65 BW);
  knee: no muscle change helps, best is reserves (`gpkv4_res40`, 0.39 BW); `gpkv4_hf_ipweak_pct50` is a reserve effect.

## 5. JRA figures (part of 3.3.0)
- JRA figures back in `joint_contact_forces/`, renamed `jra_*`: `jra_so.png`, `jra_moco.png`, `jra_so_vs_moco.png`,
  `jra_so_vs_ceinms.png`, `jra_so_vs_cmc.png`. No `figures/` subfolder any more.
- `contributions/contributions_<t>.*` -> `contributions/<t>.*` (`so.sto`, `so.png`, ...). `coverage/` unchanged.
- `jra_files.migrate_dir` also migrates 3.2.1 folders; `pick()` finds 3.2.1 / flat / legacy names.
- Moco figures now use `Analyse.plot_jra_comparison` (same as SO): new args `primary=` (solid .sto) and `sides=`.
  `jra_moco.png` = both legs + in vivo; contralateral leg has zero muscle forces in Moco (GRF/inertia only).
- Moco is still NOT a session stage (`bioscout simulate moco` = per-trial only) -- next TODO.

## 5. Moco contributions (added 17:30)
- `moco/post.py` `contributions()` runs the same superposition as SO (`core/jcf_contributions.decompose` +
  `split_reserves`, which got a `force_set=` argument) on `moco_force_jra.sto` with `moco_reserves.xml`
  -> `joint_contact_forces/contributions/contributions_moco.sto/.png`. BW from session.yaml `body_mass`.
- orthoload Walking_01: done (~30 min serial in the cloud container; parallel on the PC is faster).
- Check: in vivo hip curve on that trial is high (~2.2 BW) at 0-15 % while the left foot is in swing ->
  in vivo side / time alignment of `invivo_jcf.mot` worth a look.

## 6. Layout 3.3.0 — muscle_forces/<method>/ (2026-11-23)
- `simulate/mf_files.py` = single source: `method_dir()`, `moments()`, `pick()` (falls back to the old place),
  `find()`, `migrate_trial()`, `summarise()`.
- static_optimisation/ -> muscle_forces/so, ceinms/ -> muscle_forces/ceinms, moco/ -> muscle_forces/moco,
  mew/ -> muscle_forces/mew, forward_simulation/cmc -> muscle_forces/cmc (forward replay stays in forward_simulation/forward).
- muscle_analysis/_MuscleMoments_<dof>_<m>.sto -> muscle_forces/<m>/_MuscleMoments_<dof>.sto.
- Summary in muscle_forces/: muscle_moments_<m>.png (R + L), muscle_moments_compare.png (ID vs muscle total per
  method), muscle_moments.csv (one row per method x coordinate). Reserve = SO's <dof>_reserve column; for every other
  method ID - sum of muscle moments (Moco's reserve columns are controls, not N·m).
- Migration rewrites RELATIVE paths in the trial's setup .xml files (setup_SO.xml, setup_JRA_*.xml) and the
  trial_settings CEINMS forces path. Runs via `bioscout update` and automatically when a trial is opened.
- Tested: migration + summary on a copy of orthoload Walking_01 (SO + Moco). NOT run: SO/CEINMS/mew/CMC writers
  end-to-end (no OpenSim here); Charité code/ scripts still use static_optimisation/ and _MuscleMoments_*_so paths.

## 7. JRA output names (part of 3.3.0, 2026-11-24)
- JRA outputs renamed `output_<origin>.sto` -> `jra_<origin>.sto` (data and figure share the stem: jra_so.sto / jra_so.png).
  `jra_files.output()` is the single source; `pick()` falls back to output_* and Analyse_JRA_ReactionLoads_*;
  `migrate_dir` renames (bioscout update / opening a trial). Charité code/ scripts still read output_*.sto.


## Version
Everything above (3.2.1 work, JRA figure names, muscle_forces/, jra_*.sto) ships together as **bioscout 3.3.0** (layout 3.3.0).
