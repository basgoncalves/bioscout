# bioscout YAML files

Every YAML file bioscout ships or writes starts with one line pointing here; the files themselves keep only short
comments next to the keys.

| File | Where | Section |
|---|---|---|
| `settings.yaml` | `bioscout/settings.yaml` | [settings](#settings) |
| `events.yaml` | `bioscout/session/events.yaml` | [events](#events) |
| `session.yaml` | `simulations/<subject>/<session>/` (template: `bioscout/templates/session_01/`) | [session-yaml](#session-yaml) |
| sensitivity setups | `<project>/setupFiles/sensitivity_*.yaml` | [project-sensitivity](#project-sensitivity) |
| engines setups | `<project>/setupFiles/engines*.yaml` | [engines](#engines) |

Edit any of them with `bioscout edit <file>` (Save / Save copy; the file is parsed before it is saved).

## settings

bioscout's own settings on this computer. Edit the file, or `bioscout settings set NAME VALUE`
(`settings show`, `settings get NAME`, `settings reset [NAME]`). A shell environment variable of the same meaning wins
over this file.

## events

Which instants of a movement the figures show, per task -- the SHIPPED defaults. Edit here for every project, or
override per project under `events:` in project.yaml, or per session under `events:` in session.yaml (most specific
wins; an event set to `null` is removed; a task not listed here falls back to `_default`).

One event:

| key | meaning |
|---|---|
| `signal` | a column of the IK .mot (`hip_flexion_{side}`, `knee_angle_{side}`, `pelvis_ty` ...), `knee_flexion_{side}` (flexion-positive whatever the model's sign convention), or `grf_vertical_{side}` / `grf_anterior_{side}`; `{side}` is the analysed leg. Angles in deg. |
| `derivative` | 0 (default) the signal, 1 its velocity, 2 its acceleration |
| `smooth_ms` | moving-average width before differentiating (default 0) |
| `function` | max \| min \| first_local_max \| last_local_max \| start \| end |
| `phase` | swing \| stance \| cycle (running, cut); descent \| hold \| concentric \| cycle (squats) -- from movement_detection.yaml |
| `window` | [from, to] as fractions of the phase (default [0, 1]) |
| `optional` | true = silently absent when the data has no such instant |
| `letter` / `label` | the superscript on the figure / what the key says |
| `landmark` | tibia \| calcn -- which body the pose is aligned on (the swing knee, or the foot on the plate); default by phase |

Task names are the movement detector's: running, cut, single_leg_squat, squat, ...

## session-yaml

One recording session. The template (`bioscout/templates/session_01`) is a working example: OrthoLoad subject H1L, a
static trial and one level-walking trial with markers, force plates and the MEASURED hip contact force
(invivo_jcf.mot); see its SOURCE.md for the source and how to cite it.

Start your own session: copy the template folder to `simulations/<subject>/<session>/` (no leading `_` -- that hides
it from bioscout), put your .c3d files in `1_c3dfiles/`, delete `2_experimental/`, and edit the fields -- or let
`bioscout session new <session folder>` write a session.yaml from the c3d files.

Try the pipeline on the template itself (it is hidden from `PROJECT.sessions()`):

```python
s = bs.Session(r"<project>/simulations/_template/session_01")
s.iteration("gpk").scale_model(); s.iteration("gpk").run(do_so=True)
```

More: [concepts/session-yaml.md](../concepts/session-yaml.md).

## project-sensitivity

`bioscout sensitivity <project> --setup setupFiles/<file>.yaml` -- one simulation step varied on one iteration and
on the listed sessions / trials. `.xml` files in setupFiles are OpenSim / CEINMS setups, `.yaml` are bioscout's.

- `name`: results folder, `<project>/results/<name>/` (figures/, results/, sensitivity.html, sensitivity.yaml = a copy of the setup)
- `iteration`: the iteration varied; its `engine:` (opensim | pyosim) runs every run -- one engine per setup, never
  mixed (an OpenSim setup and a pyosim setup are two files, e.g. sensitivity_opensim01 / sensitivity_pyosim01)
- `mode`: one_at_a_time (each value alone, the rest at baseline) | grid (every combination) | both
- `jobs`: runs at a time (OpenSim SO / CMC / Moco each use several threads themselves)
- `trials`: `<participant>/<session>: [trial names or patterns, * = all]`
- one block per step (`id`, `so`, `mew`, ...), each with `baseline:` and `values:`

## engines

`bioscout sensitivity <project> --setup setupFiles/engines01.yaml` -- the same trials through every engine, each in
its own iteration (reused when one with that engine and the base iteration's model exists, else `<base>__<engine>` is
created as a copy of the base block with only `engine:` changed; session.yaml backed up first).

- `iteration`: the base iteration (model, scaling, actuators, EMG map ...)
- `trials`: `<participant>/<session>: [trials]`
- `engine.steps`: what every engine runs (exbiomec, ma, so, jra; add ceinms, mew, cmc, moco ...)
- `engine.baseline` / `engine.values`: the reference engine / every engine compared
- `engine.report_time`: compare the seconds each step took (each trial's timing.json)
- `engine.rerun`: true = every step again (--replace), so the times are fresh and comparable
- `engine.plots`: false = skip the per-trial SO figures, so the times compare the engines

Results in `<project>/results/<name>/`: engines.html, engines.csv, engines_times.csv, compare_<engine>/, sensitivity.yaml.

### pipelines

Optional `pipelines:` block (`bioscout.sensitivity.pipelines`): OpenSim + SO, OpenSim + CEINMS, pyosim + mew and
pyosim + mewtwo on ONE trial, run in the project's session itself (that iteration's SO, CEINMS and JRA results are
rewritten, as in every sensitivity run; session.yaml is put back after CEINMS).

- `session`, `trial`: the trial (iteration: the base iteration above, or `iteration:` here)
- `memory_guard`: [off] and/or [on] -- bioscout's memory guard (results in no_limit/ or limit<GB>/)
- `ceinms`: true (H2R calibration bounds, alpha 1 / beta 1 / gamma 30) | false | a CEINMS block
- `variants`: one run per mew setting; `null` = SO-like mew, else a setup_mew*.xml in setupFiles/

Results in `<project>/results/<name>/pipelines/<variant>/<no_limit|limit8>/`: engine_times.png, engine_jcf.png,
engine_metrics.png and the pipelines_*.csv tables. `python -m bioscout.sensitivity.pipelines <project> --setup <yaml>
[--plot]` runs (or redraws) only this block.
