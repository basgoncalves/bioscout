# GPK_v4_021 — JCF tests (OrthoLoad H1 first, then H2R)

Why: on H2R the hip ligaments of 019 *raise* the 2nd hip peak (018 4.64 → 019b 5.69 BW, k5 7.6 BW;
in vivo 2.88) because a ligament line compresses the joint. Katya's Silder test (pure moment) lowered it.
021 separates the two: no ligaments, and a passive hip moment as a generalised force (no compression).

| File | What |
|---|---|
| `GPK_v4_021.osim` | GPK_v4_020c with all hip ligaments removed |
| `GPK_v4_021_pm05/pm1/pm2.osim` | 021 + `ExpressionBasedCoordinateForce` on hip_flexion_r/l: hip term of Riener & Edrich 1999 (knee = 0), shifted to 0 at neutral, × 0.5 / 1 / 2. s = 1: +5.8 N·m at −10°, +10.4 at −15°, −9.6 at +30° |

Note: the moment adds to the muscles' own passive fibre force (possible double counting → why ×0.5 is in).

Build: `python make_021.py ../v4_020/GPK_v4_020c.osim`
Compare: `python compare_021.py` (OrthoLoad H1 Walking_01, left hip, OpenSim SO → JRA only).
Iterations: `example_data/orthoload/simulations/H1_orthoload/11_05_06/session.yaml` (group `jcf_tests`).

Status: built 2026-12-02, not run yet.
