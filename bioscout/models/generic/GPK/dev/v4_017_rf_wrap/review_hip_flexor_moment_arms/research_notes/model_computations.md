# Model moment arms computed in this session (OpenSim 4.6, right leg)

Method: hip_flexion_r swept -20..90 deg in 5-deg steps, all other coordinates 0 (knee 0), Muscle.computeMomentArm(hip_flexion_r).
Models: gait2392 (opensim-models repo, gait2392_millard2012muscle.osim = Delp 1990 geometry), Rajagopal2016 (opensim-models repo),
GPK_v4_016 (user's model) and GPK_v4_017 (user's model + new 35 mm RF_at_femhead wrap on rectus femoris). Values in mm.
Figure: hip_flexor_moment_arms_models_vs_literature.png (saved with the review).

| muscle | model | -20 | -10 | 0 | 30 | 60 | 90 |
|---|---|---|---|---|---|---|---|
| iliacus | GPK_v4_016/017 = Rajagopal2016 | 34 | 34 | 35 | 38 | 43 | 43 |
| iliacus | gait2392 | 34 | 37 | 39 | 43 | 45 | 34 |
| psoas | GPK = Rajagopal | 24 | 24 | 24 | 28 | 33 | 33 |
| psoas | gait2392 | 33 | 36 | 39 | 43 | 44 | 27 |
| rectus femoris | GPK_v4_016 = Rajagopal (no hip wrap) | 21 | 28 | 34 | 48 | 50 | 39 (Rajagopal 38) |
| rectus femoris | GPK_v4_017 (35 mm wrap) | 35 | 35 | 35 | 48 | 50 | 39 |
| rectus femoris | gait2392 | 30 | 37 | 43 | 53 | 51 | 32 |
| sartorius | GPK = Rajagopal | 10 | 20 | 30 | 56 | 70 | 67 |
| sartorius | gait2392 | 23 | 35 | 45 | 71 | 83 | 73 |
| TFL | GPK | 16 | 24 | 33 | 56 | 75 | 89 |
| TFL | Rajagopal | 10 | 18 | 27 | 52 | 73 | 89 |
| TFL | gait2392 | 18 | 26 | 35 | 57 | 76 | 88 |
| pectineus | GPK | 28 | 30 | 31 | 28 | 14 | -7 |
| pectineus | gait2392 | 22 | 23 | 23 | 20 | 9 | -6 |
| adductor longus | GPK = Rajagopal | 46 | 47 | 48 | 39 | 15 | -15 |
| adductor longus | gait2392 | 39 | 39 | 38 | 26 | 4 | -20 |
| adductor brevis | GPK = Rajagopal | 32 | 32 | 32 | 24 | 6 | -15 |
| adductor brevis | gait2392 | 17 | 14 | 10 | -2 | -14 | -21 |
| gracilis | GPK = Rajagopal | 32 | 24 | 14 | -16 | -40 | -51 |
| gracilis | gait2392 | 21 | 11 | 1 | -29 | -48 | -52 |
| gluteus minimus 1 (ant.) | GPK | 4 | 7 | 9 | 14 | 16 | 14 |
| gluteus minimus 1 | Rajagopal / gait2392 | -7/-5 | -6/-4 | -4/-2 | 1/3 | 6/7 | 10/10 |
| gluteus medius 1 (ant.) | GPK | -16 | -13 | -10 | -1 | 8 | 17 |
| gluteus medius 1 | Rajagopal / gait2392 | -22/-20 | -20/-17 | -17/-14 | -9/-5 | 2/5 | 12/15 |

Observations (computed, this session):
- GPK_v4 hip-flexor geometry is identical to Rajagopal 2016 for iliacus, psoas, rectus femoris, sartorius, adductors, gracilis (GPK descends from Rajagopal/Lai-Arnold). Differences: TFL, pectineus (absent in Rajagopal), glut min/med anterior.
- Rectus femoris without a hip wrap (Rajagopal, GPK_016) falls from 34 mm at 0 deg to 21 mm at -20 deg; gait2392 gives 30 mm at -20. GPK_017 holds 35 mm in extension.
- Zero-crossings (flexor -> extensor): adductor longus ~70-75 deg (GPK/Raj) / ~65 deg (2392); adductor brevis ~65-70 / ~25 deg; gracilis ~15-20 / ~2 deg; pectineus ~80-85 deg in both.
- Anterior gluteus medius is an extensor in extension and becomes a flexor only beyond ~30-55 deg in all models.
- Iliopsoas in Rajagopal/GPK stays nearly flat (24-35 mm) through gait range (wrapped over pelvic brim / femoral head), consistent with Kumazaki's femoral-head-radius-governed iliopsoas (22.9 ± 1.9 mm at 0 deg).
