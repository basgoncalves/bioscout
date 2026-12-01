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
| GPK_v4_020c | `v4_020/` | GPK_v4_020b | TFL femoral via point P3 x +0.0107 → −0.020 m (knee flexor, sign fixed) | Built 2026-12-01, H2R run pending |

Tools: model edits are bioscout ops (`python -m bioscout.model.edit list`): path points `ma_translate_path`,
wraps `wrap_add` / `wrap_repoint` / `wrap_quadrant`, ligaments `ligament` / `hip_ligaments`, lumped passive torque
`passive_torque` (group `passive`). `edit_model.ipynb` moves a muscle's path points (bioscout `translate_path_points`) and checks the
result against the base model (path points, moment arms over each coordinate's range, length, XML diff).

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
