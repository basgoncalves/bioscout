# GPK_v4_020: smooth patella kinematics (planned)

**Status:** planned, not built. Build only after GPK_v4_019 is final (ligament engage poses and teres direction fixed, 019 rebuilt and rerun).

**Base:** GPK_v4_019 (final) → `GPK_v4_020/GPK_v4_020.osim`; H2R scaled: `gpk_v4_019_scaled.osim` → `gpk_v4_020_scaled.osim`.

## Problem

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

## Changes to implement

1. **Refit the patella functions:** for `fem_pat_r` and `fem_pat_l`, refit `rotation1`, `translation1` and `translation2` (SimmSpline of `knee_angle`) with a smooth fit, and write back as a SimmSpline with ~61 evenly spaced knots over the original x range.
   - First choice: 5th-order polynomial. Max error vs the data: tilt 0.035 rad (2.0°), translations ≤ 0.2 mm.
   - Alternative to test: a smoothing spline (scipy `UnivariateSpline`), tuned for the same error, in case the polynomial misbehaves at the range ends (−145°, +10°).
2. **Change nothing else:** wraps, path points, ligaments and the tibiofemoral splines stay as in 019.
3. **Optional, separate:** the `KnExt*_at_fem` cylinders still bend the moment arms below −85°. That's outside walking range; revisit for deep squat (powerlifting).

## Validation

- **Knee moment-arm sweep** (vaslat/vasint/vasmed/recfem) 019 vs 020, both sides, plus the `run_moment_arm_inspection` figure in `GPK/validation/GPK_v4_020`.
  - Expected vaslat (mm) at −90/−60/−40/−30/−20/−10/0°: 019 = 31.2/37.1/42.8/40.0/37.1/47.3/49.0 → 020 ≈ 30.8/36.9/40.9/41.6/40.9/43.2/45.7.
- **Patella pose check:** 020 patella position within ~0.2 mm and tilt within ~2° of 019 across the range.
- **Hamstrings, gastrocnemius, hip muscles:** moment arms identical to 019.
- **H2R:** run SO/CEINMS/mew `res_1Nm`, then compare vasti forces and knee JCF in early swing with 019.

## Applies to

Lernagopal (`Ucloud/Powerlifiting/generic models/Lernagopal/…_PowerlifitingMarkers.osim`) has the same Lerner knee and patella functions, so the same fix applies there.
