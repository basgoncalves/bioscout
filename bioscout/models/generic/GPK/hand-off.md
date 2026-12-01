# GPK hand-off (2026-12-01)

State of the GPK generic-model work in `bioscout/models/generic/GPK`, validated against the Charité instrumented-implant data. Read this before continuing; details sit in the files it links.

- **Validated (committed):** `GPK_v4_016.osim`. Everything after it lives in `dev/` and stays **uncommitted until validated** (`dev/README.md` has one row per version).
- **Main data:** H2R `example_data/charite/simulations/H2R/11_08_15`, trials Gehen_01 / Gehen_02, measured side **r**. In vivo hip contact force: `2_experimental/<trial>/invivo_jcf.mot`.
- **Test session for new features:** OrthoLoad H1 `example_data/orthoload/simulations/H1_orthoload/11_05_06` (implanted side **l**).
- **Main target:** the second hip-force peak (P2, late stance). In vivo ~2.8–2.9 BW; SO with the GPK models gives 4.2–7.9 BW.

## Version history (dev/)

| Version | Folder | Change | Outcome |
|---|---|---|---|
| GPK_v4_017 | `v4_017_rf_wrap/` | rectus femoris + sartorius wrap over the femoral head (r 35 mm); condyle adduction unlocked | base for 018 |
| GPK_v4_018 | `v4_018_ham_ipwrap/` | hamstring origins raised to Rajagopal 2015; iliopsoas brim wraps +20 mm anterior (iliopsoas moment arm ~+8 mm) | P2 still ~4.4–4.5 BW at 1 N·m reserves |
| GPK_v4_018_1 | `v4_018_x_increase_gmax_momarm/` | glmax1_l path points moved (larger moment arm) | built, not taken further |
| GPK_v4_019a–f | `v4_019_add_hip_ligaments/` | 018 + hip ligaments, added one at a time | see below |
| GPK_v4_019f_k* | `v4_019_add_hip_ligaments/` | 019f at 0.5× / 1× / 2× / 5× literature ligament stiffness | k1 chosen as base for 020 |
| GPK_v4_019f_k1_adductors_mvc_0 | `v4_019_add_hip_ligaments/` | 019f_k1 with all adductors at 0 N (test) | lowest P2 so far, 4.16 BW (not physiological) |
| GPK_v4_020 | `v4_020/` | 019f_k1 + smooth patella kinematics | **built 2026-11-27, results pending** |
| GPK_v4_020b | `v4_020/` | 020 + quadratic patella correction fitted to ChenFranklin2024 quadriceps moment arms | vasti/RF RMSE 1–2.4 mm (was 7–8); H2R run pending |
| GPK_v4_020c | `v4_020/` | 020b + TFL femoral via point x +0.0107 → −0.020 m (`make_020c.py`) | TFL knee MA now a flexor, RMSE 22.8 → 3.0 mm (pyosim); H2R iteration `gpk_v4_020c` added, run pending |

## GPK_v4_019: hip ligaments

Full details, references and figures: `dev/v4_019_add_hip_ligaments/README.md`. Built in `dev/edit_model.ipynb` (section "Add ligaments", `VARIANTS` 019a–f, `STIFFNESS_FACTOR`).

- **Ligaments, all on both sides:**
  - iliofemoral superior and inferior bands (wrap over `RF_at_femhead`)
  - ischiofemoral
  - ligamentum teres
- **Element:** OpenSim `Ligament` (SimmSpline force–length curve, slope 10 × PCSA). They count as model forces, so ID, SO, CEINMS, mew and JRA all see them.
- **Step models:**
  - single ligaments: 019a = teres, 019b = iliofem_sup, 019c = ischiofem
  - combinations: 019d = a + iliofem_sup, 019e = d + ischiofem, 019f = all four
- **Stiffness:** from Hewitt 2002 (capsular ligaments) and J Pediatr Orthop 2007 (teres). Set via PCSA = factor × k × L₀ / 10.
  - 019a–f use 3× (`STIFFNESS_FACTOR = 3.0`).
  - The sweep covers 0.5/1/2/5×; 019f_k1 is the 1× model.
  - The values used are highlighted in `Downloads/PIIS0883540302140368_highlighted.pdf`.
- **GUI:** in the 019 models muscles and wraps are hidden, so only the ligaments show (`ligaments_only_view` in the notebook).
- **H2R scaled models:** `example_data/charite/models/personalised/H2R/11_08_15/gpk_v4_019*_scaled.osim`. They are only updated when the notebook rebuilds the variants.
- **Findings (H2R, 1 N·m reserves):**
  - Stiffer ligaments **raise** the hip JCF; they don't relieve it.
  - Teres and ischiofemoral never become taut in walking, because their engage pose is wrong (−5° flexion and adduction).
  - The teres resting length (11.3 mm) is too short, and it resists internal rather than external rotation.
  - Removing the adductors lowers P2 to 4.16 BW (vs 4.74 for 019f_k1), mainly through less gluteus medius/minimus balancing.
  - At P2 the largest contributors left are iliopsoas 1.4–1.7 BW and gluteus medius + minimus 0.7–1.4 BW.
  - Analysis notes are in the `summary_notes` block of the H2R `session.yaml`.

## GPK_v4_020: smooth patella kinematics

Details: `dev/v4_020/README.md`. Script: `make_020.py` (`python make_020.py in.osim out.osim [--name GPK_v4_020]`).

- **Problem:** the vasti and rectus femoris knee moment arms were jagged against knee angle, e.g. vaslat 35 mm at 24° and 42 mm at 38°.
  - The cause is the patellar tilt `fem_pat_<s>/rotation1`, which is piecewise linear. Each slope change is a corner in the patellar tendon direction.
- **Fix:** `rotation1`, `translation1` and `translation2` of `fem_pat_r` and `fem_pat_l` are refit with a 5th-order polynomial and written back as SimmSplines with 61 knots. In scaled models the MultiplierFunction is kept.
  - Max fit error: 2.03° tilt, 0.13 / 0.20 mm translation.
  - Nothing else changed: the XML differs from 019f_k1 only in those six splines and the model name.
- **Files:**
  - `dev/v4_020/GPK_v4_020.osim`
  - H2R scaled: `gpk_v4_020_scaled.osim`
  - H2R iteration: `gpk_v4_020` (label "GPK_v4_020 res 1Nm", same reserves/CEINMS settings as 019f_k1)
- **Validation still to do:**
  - Vaslat moment arm at −90/−60/−40/−30/−20/−10/0°. Expected ≈ 30.8/36.9/40.9/41.6/40.9/43.2/45.7 mm; the check command is in the chat log and `CHANGES.md`.
  - Hamstring, gastrocnemius and hip moment arms should be identical to 019f_k1.
  - Compare vasti forces and the knee JCF with 019f_k1.
- **The same fix applies** to Lernagopal (`ucloud/Powerlifiting/generic models/Lernagopal/…`), which has the same patella functions.

## bioscout changes made along the way (v3.3.1 and after)

- **Per-coordinate SO reserves:** `so_actuators` in session.yaml is now a dict (`bioscout/simulate/so_actuators.py`).
  - A number gives the optimal force; `20pct` gives % of the trial's peak |ID|; `[force, min, max]` sets its own control limits; `null` means no actuator.
  - `med/lat_cond_adduction` are `null`: the condyle weld constraint is a closed loop, so they carry no reserve.
- **JRA fix:** ligament columns are dropped from the forces file in `run_jra` (`_forces_without_ligaments`); with them, JCF contributions came out ~1e270.
- **Ligament force directions:** the femur force of each ligament is split into AP / ML / V (pelvis frame) in `core/jcf_contributions.py`.
- **pyosim:**
  - Ligaments are now in pyosim's JRA (SimmSpline, the same algorithm as OpenSim).
  - `contributions_engine = pyosim` in `user_settings.py` gives fast JCF contributions: 2 s vs 384 s, total hip JCF within 0.05 BW RMS.
- **mew flags:**
  - existing: `--tier`, `--no-passive`, `--smoothing`, `--jcf-weight`
  - new: `--emg-weight` (gamma) and `--max-reserve NM`
  - With `--max-reserve`, the moment equation is hard with reserves bounded to ±NM, and elastic-tendon passes are damped.
  - `--out-name` keeps variants side by side as `muscle_forces/mew_<name>`.
- **Summary pages (trial + session):**
  - every mew variant appears as its own method
  - RMSE / r² against in vivo (JCF) and against ID (muscle moments)
  - EMG classifier colour on the activation plots
  - joint kinematics tick boxes with marker RMSE
  - ligament AP/ML/V plots
  - SO actuators column; notes from `summary_notes`
  - picks remembered across reloads
- **Logs:** OpenSim's model printout is hidden (`hide_opensim_output`), and the WinError 6 in `[live]` is fixed.

## mew results on 019f_k1 (H2R)

- **SO-like mew** (`--tier 1 --no-passive --smoothing 0`) matches SO.
- **JCF weight 10:** lowers P2, but used large reserves before the reserve cap existed.
- **With `--max-reserve 1`** the reserves stay ≤ 1 N·m and the moments match ID.
  - `so_like_jcf10_r1` brings the hip JCF closest to in vivo (Gehen_01 RMSE 0.82 BW, r² 0.47; SO 0.96, 0.47).
  - EMG-informed runs (`emg30/100_jcf3_r1`) have larger JCF (RMSE 2.4–3.7 BW) and are spiky. The damping fix for the spikes is in but not confirmed.
- **Conclusion so far (Bas, 2026-11-27):** this is probably as close as this participant gets with 019f_k1; move on to 020.

## Next steps

1. **Run and validate 020:**
   - `bioscout simulate exbiomec / ma / so $S --iteration gpk_v4_020`
   - `mew ... --out-name so_like_jcf10_r1 --max-reserve 1`
   - run the moment-arm check
   - compare with 019f_k1 on the trial and session pages
2. **Fix the 019 ligaments:**
   - give ischiofemoral and teres their own engage poses
   - fix the teres resting length and rotation direction
   - then rebuild 019 and the scaled models with the notebook
3. **Decide the base model** (019f_k1 vs a fixed 019) before promoting anything from `dev/` to `../` and committing it.
4. **Optional tests:**
   - larger iliopsoas moment arm in hip extension (brim +10–20 mm more)
   - pectineus at 0
   - the no-adductors model at 20 % reserves
   - mew calibration (tier 3)
   - confirm the mew spike fix
   - make mew drop "bad" EMG channels like CEINMS (`emg_quality_drop` is only read by CEINMS now)
5. **Catelli iteration:** blocked until Bas supplies the generic Catelli .osim and a marker set.
6. **Housekeeping:**
   - clear the `_dbg` folders
   - fix the geometry-warning message, which prints the wrong model name
   - optionally start trial windows at heel strike: the windows now start ~6.09 s in an unplated right stance, where JCF is not meaningful
