# GPK_v4_020 / GPK_v4_020b — patella kinematics

| File | What |
|---|---|
| `GPK_v4_020.osim` | 019f_k1 + smoothed `fem_pat` splines (`make_020.py`) |
| `GPK_v4_020c.osim` | 020b + TFL femoral via point moved behind the knee axis (`make_020c.py`) |
| `GPK_v4_020b.osim` | 020 + quadratic patella correction fitted to quadriceps moment arms (`make_020b.py`, coefficients `coef_020b.json`, refit with `fit_020b.py`) |

Build:

    python make_020.py  ../v4_019_add_hip_ligaments/GPK_v4_019f_k1.osim GPK_v4_020.osim  --name GPK_v4_020
    python make_020b.py GPK_v4_020.osim GPK_v4_020b.osim --name GPK_v4_020b
    python make_020c.py GPK_v4_020b.osim GPK_v4_020c.osim --name GPK_v4_020c

Validation: `../../validation/compare_019f_k1_vs_020/`, `../../validation/compare_019f_k1_vs_020b/`.

## GPK_v4_020: smooth patella kinematics

**Status:** built 2026-11-27, testing on H2R 11_08_15 (iteration `gpk_v4_020`, 1 N·m reserves). Not validated yet.

**Base:** GPK_v4_019f_k1 → `GPK_v4_020.osim` (this folder); H2R scaled: `gpk_v4_019f_k1_scaled.osim` → `gpk_v4_020_scaled.osim`. Built with `make_020.py` (`python make_020.py in.osim out.osim [--name GPK_v4_020]`).

**Fit errors (both sides):** tilt (rotation1) 2.03°, translation1 0.13 mm, translation2 0.20 mm. Only the six `fem_pat` splines and the model name differ from 019f_k1.

### Problem

The quadriceps knee moment arms (vaslat, vasint, vasmed, recfem) are jagged against knee angle. In walking (H2R Gehen_02) vaslat drops to 35 mm at 24° flexion and jumps to 42 mm at 38°, the same in every stride.

Sweep of the generic 019, −140…+10°, one change at a time (2026-11-26):

| Test | Quadriceps moment arm |
|---|---|
| 019 as is | kinks at about −135°, −95°, −35…−20°, −10…0° |
| `KnExt*_at_fem` wrap cylinders removed | unchanged from −85° to +10° (affects deep flexion only) |
| `Lerner_knee` splines → PCHIP | unchanged |
| bflh (tibia insertion) | already smooth |
| `fem_pat` splines → PCHIP (same data) | unchanged: the data itself has the corners |
| **`fem_pat` functions refit with a 5th-order polynomial** | **smooth** |

**Cause:** the patellar tilt `fem_pat_<s>/rotation1` (driven by `knee_angle`) is piecewise linear:

| Knee range | Slope (rad/rad) |
|---|---|
| −145 … −95° | 0.935 |
| −95 … −40° | 0.897 |
| −40 … −10° | 0.484 |
| −10 … +10° | −0.60 |

Every change of slope is a corner in the patellar tendon direction (vasti P4 on patella → P5 on tibia), and so a jump in the moment arm of every quadriceps muscle.

### Changes to implement

1. **Refit the patella functions:** for `fem_pat_r` and `fem_pat_l`, refit `rotation1`, `translation1` and `translation2` (SimmSpline of `knee_angle`) with a smooth fit, and write back as a SimmSpline with ~61 evenly spaced knots over the original x range.
   - First choice: 5th-order polynomial. Max error vs the data: tilt 0.035 rad (2.0°), translations ≤ 0.2 mm.
   - Alternative to test: a smoothing spline (scipy `UnivariateSpline`), tuned for the same error, in case the polynomial misbehaves at the range ends (−145°, +10°).
2. **Change nothing else:** wraps, path points, ligaments and the tibiofemoral splines stay as in 019.
3. **Optional, separate:** the `KnExt*_at_fem` cylinders still bend the moment arms below −85°. That's outside walking range; revisit for deep squat (powerlifting).

### Validation

- **Knee moment-arm sweep** (vaslat/vasint/vasmed/recfem) 019 vs 020, both sides, plus the `run_moment_arm_inspection` figure in `GPK/validation/GPK_v4_020`.
  - Expected vaslat (mm) at −90/−60/−40/−30/−20/−10/0°: 019 = 31.2/37.1/42.8/40.0/37.1/47.3/49.0 → 020 ≈ 30.8/36.9/40.9/41.6/40.9/43.2/45.7.
- **Patella pose check:** 020 patella position within ~0.2 mm and tilt within ~2° of 019 across the range.
- **Hamstrings, gastrocnemius, hip muscles:** moment arms identical to 019.
- **H2R:** run SO/CEINMS/mew `res_1Nm`, then compare vasti forces and knee JCF in early swing with 019.

### Applies to

Lernagopal (`Ucloud/Powerlifiting/generic models/Lernagopal/…_PowerlifitingMarkers.osim`) has the same Lerner knee and patella functions, so the same fix applies there.

## GPK_v4_020b: quadriceps knee moment arms fitted to literature

**Status:** built 2026-11-30. OpenSim check: `../../validation/compare_019f_k1_vs_020b/` (fig01 knee: vasti/RF now on the ChenFranklin2024 curves). H2R run still to do.

**Base:** GPK_v4_020 → `GPK_v4_020b.osim`. Built with `make_020b.py in.osim out.osim --name GPK_v4_020b`
(coefficients in `coef_020b.json`; refit with `fit_020b.py`).

### Problem
020 removed the kinks, but vasti/RF knee moment arms were still ~10 mm too large in flexion vs
ChenFranklin2024 (RMSE 6.9–7.9 mm; e.g. vaslat 32.5 vs 21.7 mm at −80°).

### Change
Quadratic correction (in knee angle, rad) added to `fem_pat_<s>` rotation1 / translation1 /
translation2, both sides (same knots). Least-squares fit of vaslat/vasint/vasmed/recfem
moment arms (pyosim, right side) to the ChenFranklin2024 means, corrections bounded to
10° tilt / 5 mm translation over −145…+10°. Nothing else changes (XML diff: 6 splines + name).

Correction (at −145 / −90 / −45 / 0 / +10°): tilt +9.4 / +1.5 / −4.2 / −9.2 / −10.2°;
translation1 −5.0 / −1.9 / −0.5 / 0 / 0 mm; translation2 +4.8 / +4.9 / +4.2 / +2.8 / +2.4 mm.

### Result (pyosim, both sides identical)
| Muscle | RMSE 020 (mm) | RMSE 020b (mm) | 020b within SD |
|---|---|---|---|
| vaslat | 7.7 | 1.2 | 12/12 |
| vasint | 6.9 | 2.4 | 12/12 |
| vasmed | 7.9 | 1.5 | 12/12 |
| recfem | 7.1 | 1.3 | 12/12 |

Patellar tendon length (vaslat patella→tibia point), −140…+10°: 020 45.8–54.8 mm (9 mm range),
020b 46.4–49.6 mm (3.2 mm) — closer to an inextensible tendon.

### Caveats / to check
- The tilt and translation corrections sit on their bounds (10°, 5 mm). Patella moves ~5 mm
  along translation2 over the whole range and up to 4.7 mm posterior (femur frame) in deep flexion
  (< −100°): check patella–trochlea contact in the GUI for deep squat.
- Fitted only to ChenFranklin2024 over −80…−10°; outside that it is extrapolated.
- Confirm with OpenSim: compare-models 020 vs 020b; then H2R iteration as for 020.

## GPK_v4_020c: TFL knee moment arm sign

**Status:** built 2026-12-01. H2R scaled `gpk_v4_020c_scaled.osim` (= 020b scaled + `make_020c.py`), iteration
`gpk_v4_020c` added to the H2R session.yaml. Not run yet.

### Problem
`tfl_<s>-P3` (femur, x = +0.0107 m) sits anterior to the knee axis, so TFL was a knee extensor (+9…+15 mm);
ChenFranklin2024 gives a flexor of 7–16 mm (−20…−75°).

### Change
P3 x → −0.020 m, both sides (scaled models: x × −0.020/0.0107, keeps the femur scale). Nothing else.

| P3 x (m) | +0.0107 | −0.010 | −0.015 | −0.0175 | **−0.020** | −0.0225 | −0.025 |
|---|---|---|---|---|---|---|---|
| TFL knee MA RMSE vs ChenFranklin2024 (mm) | 22.8 | 9.2 | 5.4 | 3.8 | **3.0** | 3.7 | 5.1 |

pyosim moment arms, right knee. P3 is on the femur, so the hip moment arms are unchanged.

### Validation still to do
- OpenSim moment-arm check: `bioscout model validate -i GPK_v4_020c.osim` (TFL knee on the literature curve,
  every other muscle identical to 020b).
- H2R: `bioscout simulate $S --iteration gpk_v4_020c --replace exbiomec ma so`; compare knee JCF with 020b.
