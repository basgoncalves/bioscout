# GPK development versions

One folder per candidate model. A version moves up to `../` (next to `GPK_v4_016.osim`) only once it is
validated; until then it stays here and is **not committed**. Each folder holds the model, the script or
notebook that builds it, and its own notes/results. Add a row and a section here for every new model.

| Version | Folder | Built from | Change | Status |
|---|---|---|---|---|
| GPK_v4_017 | `v4_017_rf_wrap/` | GPK_v4_016 | Rectus femoris + sartorius wrap over the femoral head (r 35 mm); knee condyle hinges unlocked | Used as the base for 018 |
| GPK_v4_018 | `v4_018_ham_ipwrap/` | GPK_v4_017 | Hamstring origins back to Rajagopal 2015 height; iliopsoas brim pulley +20 mm anterior | Testing (H2R, 2026-11-25) |
| GPK_v4_018_1 | `v4_018_x_increase_gmax_momarm/` | GPK_v4_018 | glmax1_l path points moved to increase its moment arm (`edit_model.ipynb`) | Being built |
| GPK_v4_019a–f, 019f_k* | `v4_019_add_hip_ligaments/` | GPK_v4_018 | Hip ligaments (teres, iliofemoral sup/inf, ischiofemoral) added one at a time; 019f_k* = stiffness sweep 0.5–5× | 019f_k1 = base for 020 |
| GPK_v4_020 | `v4_020/` | GPK_v4_019f_k1 | Smoothed patella kinematics (`fem_pat` splines refit) | H2R run pending |
| GPK_v4_020b | `v4_020/` | GPK_v4_020 | Quadratic patella correction → quadriceps knee MAs on ChenFranklin2024 | H2R run pending |
| GPK_v4_020c | `v4_020/` | GPK_v4_020b | TFL femoral via point P3 x +0.0107 → −0.020 m (knee flexor, sign fixed) | Built 2026-12-01; run on the Charité participants 2026-12-02 |
| GPK_v4_021, 021_pm05 / pm1 / pm2 | `v4_021_jcf_tests/` | GPK_v4_020c | Hip ligaments removed; pm* add a passive hip-flexion moment (no joint compression) × 0.5 / 1 / 2 | Built 2026-12-02; OrthoLoad H1 run |

Tools: model edits are bioscout ops (`python -m bioscout.model.edit list`): path points `ma_translate_path`,
wraps `wrap_add` / `wrap_repoint` / `wrap_quadrant`, ligaments `ligament` / `hip_ligaments`, lumped passive torque
`passive_torque` (group `passive`). `edit_model.ipynb` moves a muscle's path points (bioscout `translate_path_points`) and checks the
result against the base model (path points, moment arms over each coordinate's range, length, XML diff).

## Iterations: one line per model

The iteration names used in the `session.yaml` files (`gpk_v4_<x>`; a `_pyosim` suffix is the same model run with
the pyosim engine, `_res_1Nm` / `_res_20pct` the same model with other SO reserves). Each model is the one above it
plus the change named, unless "built from" says otherwise.

| Iteration | Model file | Built from | What it is |
|---|---|---|---|
| `gpk_v4_016` | `../GPK_v4_016.osim` | – | The validated GPK model. No hip ligaments. |
| `gpk_v4_017` | `v4_017_rf_wrap/GPK_v4_017.osim` | 016 | Rectus femoris and sartorius wrap over the femoral head (r 35 mm); knee condyle hinges unlocked. |
| `gpk_v4_018` | `v4_018_ham_ipwrap/GPK_v4_018.osim` | 017 | Hamstring origins raised to the Rajagopal 2015 height; iliopsoas brim wraps and via point +20 mm anterior. |
| `gpk_v4_018_1` | `v4_018_x_increase_gmax_momarm/` | 018 | `glmax1_l` path points moved for a larger moment arm. Built, not taken further. |
| `gpk_v4_019a` | `v4_019_add_hip_ligaments/GPK_v4_019a.osim` | 018 | One ligament: ligamentum teres. 3× stiffness. |
| `gpk_v4_019b` | `…/GPK_v4_019b.osim` | 018 | One ligament: iliofemoral, superior band. 3×. |
| `gpk_v4_019c` | `…/GPK_v4_019c.osim` | 018 | One ligament: ischiofemoral. 3×. |
| `gpk_v4_019d` | `…/GPK_v4_019d.osim` | 019a | Two ligaments: teres + iliofemoral superior. 3×. |
| `gpk_v4_019e` | `…/GPK_v4_019e.osim` | 019d | Three ligaments: teres + iliofemoral superior + ischiofemoral. 3×. |
| `gpk_v4_019f_k3` | `…/GPK_v4_019f_k3.osim` | 019e | All four ligaments (+ iliofemoral inferior). 3×. Model and iteration were called `GPK_v4_019f` / `gpk_v4_019f` until 2026-12-02. |
| `gpk_v4_019f_no_wrap` | `…/GPK_v4_019f_no_wrap.osim` | 019f | 019f (1×) without the ligament wraps over the femoral head; `iliofem_inf` resting length and PCSA reset for the straight path. |
| `gpk_v4_019f_k0p5` | `…/GPK_v4_019f_k0p5.osim` | 019f | All four ligaments at 0.5× the literature stiffness. |
| `gpk_v4_019f_k1` | `…/GPK_v4_019f_k1.osim` | 019f | All four ligaments at 1×. Base for 020. |
| `gpk_v4_019f_k2` | `…/GPK_v4_019f_k2.osim` | 019f | All four ligaments at 2×. |
| `gpk_v4_019f_k5` | `…/GPK_v4_019f_k5.osim` | 019f | All four ligaments at 5×. |
| `gpk_v4_019f_k1_adductors_mvc_0` | `…/GPK_v4_019f_k1_adductors_mvc_0.osim` | 019f_k1 | Test: every adductor (and gracilis) at 0 N so the solver cannot use them. Not physiological. |
| `gpk_v4_020` | `v4_020/GPK_v4_020.osim` | 019f_k1 | Smoothed patella kinematics (`fem_pat` tilt and translations refit). Ligaments as 019f_k1 (four, 1×). |
| `gpk_v4_020b` | `v4_020/GPK_v4_020b.osim` | 020 | Quadratic patella correction: vasti and rectus femoris knee moment arms fitted to ChenFranklin2024. |
| `gpk_v4_020c` | `v4_020/GPK_v4_020c.osim` | 020b | TFL via point on the femur moved behind the knee axis: TFL is a knee flexor, as in the literature. |
| `gpk_v4_021` | `v4_021_jcf_tests/GPK_v4_021.osim` | 020c | All hip ligaments removed (020c's patella and TFL fixes kept). |
| `gpk_v4_021_pm05` | `v4_021_jcf_tests/GPK_v4_021_pm05.osim` | 021 | Passive hip-flexion moment as a generalised force (hip term of Riener & Edrich 1999, 0 at neutral) × 0.5. No ligament line, so no joint compression. |
| `gpk_v4_021_pm1` | `v4_021_jcf_tests/GPK_v4_021_pm1.osim` | 021 | The same passive hip moment × 1. |
| `gpk_v4_021_pm2` | `v4_021_jcf_tests/GPK_v4_021_pm2.osim` | 021 | The same passive hip moment × 2. |

Ligament stiffness: the 019a–f step models are at 3× the literature value, 020 / 020b / 020c at 1× (they come from
019f_k1). A difference between a 019a–e iteration and a 020 one therefore includes a threefold change in stiffness.

---

## GPK_v4_017 — rectus femoris wrap (`v4_017_rf_wrap/`, 2026-11-17)
Details: `v4_017_rf_wrap/GPK_v4_017.md`. Script: `make_017.py`.
- New wrap cylinder `RF_at_femhead_<s>` on the femur, centred on the hip centre, r 0.035 m, quadrant +x;
  `recfem_<s>` and `sart_<s>` wrap over it.
- Duplicate `Flex_at_femhead_r` removed from `femur_l`.
- `med/lat_cond_adduction_<s>` unlocked.
- Why: without it the RF path cuts through the femoral head in hip extension (MA 21 mm at −20°; literature 35 mm).
- Result (K2L Gehen_01, 5 % reserves): stance hip peak 5.00 → 4.54 BW, knee 4.04 → 3.78 BW.

## GPK_v4_018 — hamstring origins + iliopsoas wrap (`v4_018_ham_ipwrap/`, 2026-11-25)
Script: `make_018.py` (generic: `python make_018.py in.osim out.osim`; scaled: add `--pelvis-sy <pelvis y scale>`).
- **Hamstrings** (`bflh`, `semimem`, `semiten`, both sides): origin P1 on the pelvis raised to the Rajagopal 2015
  height (y +13.0 / +11.0 / +13.5 mm; x, z unchanged). GPK had them 11–13.5 mm lower than Rajagopal.
  `addmagIsch` (also ~11 mm lower in GPK) left as is.
- **Iliopsoas** (`iliacus`, `psoas`, both sides): wrap cylinders `IL_at_brim`/`PS_at_brim` and via point P2 moved
  +20 mm anterior together (= arm `gpkv4_ipwrapT_a20` of the Charité moment-arm test: H2R Gehen_01 hip RMSE
  1.06 → 0.65 BW at 20 % reserves). 20 mm absolute, not scaled.
- Model name → `GPK_v4_018`.
- Test: H2R 11_08_15 arms `gpk_v4_018_res_1Nm` and `gpk_v4_018_res_20pct` in
  `example_data/charite/simulations/H2R/11_08_15` (scaled model = scaled 017 + `make_018.py`, pelvis sy 0.9954).
  First result, 1 N·m reserves: hip 2nd peak still ~4.4–4.5 BW (in vivo ~2.9 BW). Fibre lengths: bflh no longer
  drops to 0.5 l₀ (min ~0.62); iliopsoas runs longer (~1.2–1.4 l₀ vs 1.0–1.15).

## GPK_v4_018_1 — gluteus maximus moment arm (`v4_018_x_increase_gmax_momarm/`, 2026-11-25)
Built with `edit_model.ipynb` from GPK_v4_018. Edit: `glmax1_l` path points on the pelvis moved (offset in the
notebook's `EDITS`; see the folder's `README.md`, written by the notebook). Validation: moment-arm plot
`GPK_v4_018_1_moment_arms.png` against 018. Watch for the wrap surface swallowing a moved point (step in the curve).


## GPK_v4_019 — hip ligaments (`v4_019_add_hip_ligaments/`, 2026-11-26)
Built with `edit_model.ipynb` (section "Add ligaments", `VARIANTS` 019a–f, `STIFFNESS_FACTOR`). Details, references
and figures: `v4_019_add_hip_ligaments/README.md`.
- OpenSim `Ligament` elements on both sides: ligamentum teres, iliofemoral superior and inferior bands (wrap over
  `RF_at_femhead`), ischiofemoral. Added one at a time (019a–c single, 019d–f cumulative); 019f has all four.
- Stiffness from Hewitt 2002 / J Pediatr Orthop 2007; 019a–f at 3×, `019f_k*` sweep 0.5/1/2/5×.
- Result (H2R, 1 N·m reserves): stiffer ligaments raise the hip JCF. Teres and ischiofemoral never become taut in
  walking (engage pose wrong; teres L₀ 11.3 mm too short and resists internal rotation) — still to fix.
- 019f_k1 (1×) is the base for 020.

## GPK_v4_020 / 020b / 020c — patella kinematics (`v4_020/`, 2026-11-27 / 2026-11-30)
- **020:** GPK_v4_019f_k1 + smoothed patella kinematics (`fem_pat` tilt and translations refit; the piecewise-linear tilt kinked the quadriceps moment arms). Script `make_020.py`; testing on H2R (`gpk_v4_020`, 1 N·m reserves).
- **020b:** 020 + quadratic patella correction fitted so vasti/RF knee moment arms match ChenFranklin2024 (RMSE 7–8 → 1–2.4 mm). Scripts `make_020b.py`, `fit_020b.py`.
- Details: `v4_020/README.md`.
- **020c:** 020b + TFL via point on the femur (P3) moved posterior to the knee axis (x +0.0107 → −0.020 m): TFL knee moment arm extensor +9…+15 mm → flexor 9–10 mm, RMSE vs ChenFranklin2024 22.8 → 3.0 mm (pyosim sweep). Script `make_020c.py`.

## GPK_v4_021 — hip JCF tests without ligament compression (`v4_021_jcf_tests/`, 2026-12-02)
Details: `v4_021_jcf_tests/README.md`. Scripts: `make_021.py` (`python make_021.py ../v4_020/GPK_v4_020c.osim`), `compare_021.py`.
- Why: on H2R the 019 hip ligaments raise the second hip peak (a ligament line compresses the joint). 021 separates
  the two effects: no ligaments, and a passive hip moment applied as a generalised force.
- **021:** GPK_v4_020c with all hip ligaments removed.
- **021_pm05 / pm1 / pm2:** 021 + `ExpressionBasedCoordinateForce` on `hip_flexion_r/l` (hip term of Riener & Edrich
  1999, knee = 0, shifted to 0 at neutral) × 0.5 / 1 / 2. At × 1: +5.8 N·m at −10°, +10.4 at −15°, −9.6 at +30°.
- The moment adds to the muscles' own passive fibre force (possible double counting, hence the × 0.5 variant).
- Iterations: OrthoLoad H1 `session.yaml`, group `jcf_tests`.

**2026-12-02:** `GPK_v4_019a–f.osim` are 1× stiffness (PCSA / 3). The 3× files are `GPK_v4_019a_k3 … 019f_k3.osim`; rows above that say 3× for 019a–e describe those. Scaled models and results made earlier from 019a–e are 3×.
