# mew — Muscle Estimation Workflow (MEW)

bioscout's own muscle-force solver, in plain Python (no OpenSim, no CEINMS executable).
One cost function covers the range from static optimisation to EMG-informed, joint-load-aware
solutions; every run writes muscle forces, reserves and (with JRA) joint contact forces.

(Was `muscle_analyser` until 2026-09-10. Architecture and background: [DESIGN.md](DESIGN.md).)

---

## The problem it solves

At every frame, find the muscle activations `a` that minimise

**Constrained form** (`max_reserve` set; the default in the sensitivity runs):

```
min  β·E(a) + γ·Σ_EMG (a − a_EMG)² + δ·Σ (a − a_prev)² + λ·Σ_j λ_j (F_j(a)/BW)² + ρ·Σ_c (r_c / r_max)²
s.t. R·F(a) + r = M_ID ,   |r_c| ≤ r_max
```

**Tracking form** (`max_reserve` empty): no reserves; the moments are tracked softly and what is
left over is reported as the residual

```
min  α·|W(R·F(a) − M_ID)|² + β·E(a) + γ·… + δ·… + λ·…
```

| symbol | setting | meaning |
|---|---|---|
| α | `alpha` | moment tracking (tracking form only; refused with `max_reserve`) |
| β | `beta` | effort |
| E(a) | `effort` | `activation` = Σa² · `force` = Σ(F/BW)² · `moment` = Σ of each muscle's squared moments |
| γ | `gamma` | EMG tracking, muscles with an EMG channel only; 0 = EMG not used |
| δ | `delta` | smoothing: change from the previous frame; 0 = frames solved independently (as OpenSim SO) |
| λ | `zeta` | joint load: squared sum of the muscle forces crossing each joint, in BW; 0 = off |
| λ_hip/knee/ankle | `zeta_hip`, `zeta_knee`, `zeta_ankle` | per-joint multipliers of λ |
| ρ | `rho` | reserve cost (constrained form only; refused without `max_reserve`) |
| r_max | `max_reserve` | reserve bound per coordinate (N·m / N); empty = tracking form |
| F(a) | `passive` | `true` = passive fibre force included; `false` = active only (as OpenSim SO) |
| | `tendon_stiffness` | `rigid` (default) or a number = compliant Thelen-2003 tendon, × its stiffness |

R = moment arms, F(a) = Hill-type muscle force (Millard curves from the `.osim`), W = each coordinate
divided by its 95th-percentile moment. Static-optimisation-like = γ = 0, δ = 0, λ = 0, `passive: false`.
(In the code and the setup files λ is still called `zeta`.)

Defaults: α 100, β 1, γ 0, δ 0.5, λ 0, ρ 1, λ_j 1, effort `activation`, passive `true`,
max_reserve empty, tendon `rigid`.

---

## Setup file

The weights live in one setup per iteration, like OpenSim's `setup_SO.xml`
(`session.yaml` → `iterations.<it>.mew: {setup: setupFiles/setup_mew.yaml}`; YAML or the older XML):

```yaml
name: mew_constrained
beta: 1
gamma: 0
delta: 0.5
zeta: 0
rho: 1
effort: activation
passive: true
max_reserve: 10
tendon_stiffness: rigid
```

Only the settings above are accepted (unknown keys are an error), and only the form's own weight:
`alpha` with `max_reserve`, or `rho` without, is refused. Every run writes the values it ran with
next to its results as `setup_mew.*`. One mew per iteration.

---

## Running it

From a session, as a pipeline stage (missing IK/ID/MA are run first, never overwritten):

```bash
bioscout simulate <session_dir> mew --iteration gpk_v4_016 --trial Gehen_01
```
```python
Session(session_dir).iteration("gpk_v4_016").run(trials=["Gehen_01"], do_mew=True)
```

On a bare trial folder:

```bash
python -m bioscout.simulate.mew analyse <trial_dir> --model <model.osim> --jcf
```

The mew of a pyosim iteration runs pyosim's JRA, of an OpenSim iteration OpenSim's JRA
(engines are never mixed; see the repo's CLAUDE.md).

---

## Outputs — `<trial>/muscle_forces/mew/`

One quantity per file, CEINMS/OpenSim style:

| file | what |
|---|---|
| `MuscleForces.sto` | total tendon force (N); `…Active.sto`, `…Passive.sto` the two parts |
| `Activations.sto` | activation, 0–1 |
| `NormFibreLengths.sto`, `NormFibreVelocities.sto` | fibre length / optimal, velocity / v_max — check these |
| `FibreLengths.sto`, `TendonLengths.sto`, `NormTendonLengths.sto`, `MTULengths.sto`, `PennationAngles.sto` | geometry |
| `Reserves.sto` | **read first**: per coordinate, what the muscles could not produce |
| `MomentsTracked.sto` | the moments the solve was asked to match |
| `JRA_forces.sto` | muscles + residual/reserve/GRF actuators, balanced for JointReaction |
| `jra_mew.sto`, `jra_mew.png` | joint contact forces (with JRA) |
| `_MuscleMoments_<dof>.sto` | muscle moments per coordinate |
| `setup_mew.*`, `provenance.json`, `manifest.json` | what ran, warnings, everything in one file |

`JRA_forces.sto` must hold every actuator, not muscles alone, or JointReaction dumps the whole
dynamic imbalance into the proximal joint (hip ~100× too high, identical whatever the muscles do).
`jcf.build_forces_file()` merges them and refuses to write an unbalanced file.

---

## Sensitivity

One-at-a-time sweeps of every setting, analysed together with SO, CEINMS, CMC and Moco in one
project YAML:

```bash
bioscout sensitivity . --setup setupFiles/sensitivity_pyosim01.yaml [--steps mew] [--analyse-only]
```

Results in `results/<name>/`: `sensitivity.html` (forest plots of peak JCF, RMSE and peak error vs
in vivo, peak reserve; curves and contributions on click; compare and individual-trial tabs),
`sensitivity.csv`, and the setup copied as `sensitivity.yaml`. Each run sits in
`muscle_forces/mew/<folder>/iterations/<tag>/`.

---

## Smoothing: solver weight vs filter

`delta` smooths **during** the solve: each frame pays for departing from the previous one, and the
moments are still met. `--filter-hz` low-passes the outputs **after** solving: smooth traces, but the
forces no longer reproduce the moments (on one trial a 10 Hz filter cut peak soleus by a third).
Use the filter for figures only, never as JRA input. Reserves are never filtered.

---

## Tests

```bash
python -m bioscout.simulate.mew selftest                 # recovers known activations on a synthetic leg
python -m unittest bioscout.tests.test_mew -v            # including the OrthoLoad trial
python bioscout/simulate/mew/tests/test_end_to_end.py    # API, files on disk
```

`import bioscout.simulate.mew` needs no OpenSim and no torch; only the OpenSim geometry path,
the bioscout adapter and `ml` touch them, lazily.

## Not done yet

* `calibrate.prepare()` (subject-specific muscle parameters)
* `ml.SurrogateSolver`, `ml.GRFPredictor` (camera-only captures)
