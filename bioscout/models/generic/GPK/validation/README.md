# GPK_v4 generic-model validation

One folder per generic model (`GPK_v4_016`, `GPK_v4_017`), made 2026-11-19 with the same tool and
settings as `ucloud/Powerlifiting/generic models/GPK_v4/validation/GPK_v4_016` (which was run on the
TPS-personalised `GPK_v4_016_tps_Athlete_03`, not on the generic model):

    python -m bioscout.model.inspect.run_moment_arm_inspection --model GPK_v4_0xx.osim --out validation/GPK_v4_0xx

on a copy of the model (OpenSim 4.6), so its `_modWO.osim` was not written into the repo.

- `momentarm_<coord>_<side>.png`, `length_<coord>_<side>.png` -- coordinate sweeps (others at 0),
  grey = model as is, blue = after the tool's automatic wrap fixes, red x = discontinuity,
  coloured = literature.
- `validation_moment_arms.png`, `validation_rmse.csv` -- literature comparison of the model AS IS.
- `validation_*_after_fix.*` -- the same on the tool's auto-corrected copy (what run_moment_arm_inspection
  reports by default). The fixes are NOT applied to the repo models.
- `run_log.txt` -- full log incl. the discontinuities found and the radius reductions tried.

## 016 vs 017 (2026-11-19)
- Literature RMSE: identical for all 100 muscle x study rows. The bundled literature CSV has no
  hip-flexion data for rectus femoris or sartorius (only knee, ChenFranklin2024), so the 017 change
  is not tested by this table; see `../dev/v4_017_rf_wrap/review_hip_flexor_moment_arms/` for RF
  (Kumazaki 2022: 35.0 +/- 4.0 mm at 0 deg; 017 = 35 mm).
- Discontinuities: 016 -- gaslat, recfem, vasint, vasmed (both sides). 017 -- the same plus sart_l/r;
  the recfem_r and sart_r jumps in 017 sit at extreme hip flexion (~135-150 deg) where the paths leave
  the +x quadrant of RF_at_femhead (well outside gait), and the wrap engages with a kink (slope change,
  no jump) at ~5 deg hip flexion.
- Auto fixes the tool would make: 016 -- KnExt_at_fem r/l 25 -> 18.8 mm, GasLat_at_shank r/l
  55 -> 54.4 mm; 017 -- GasLat_at_shank r/l only (in 017 the KnExt radius reduction no
  longer removes the recfem jump, so it is not proposed; check the recfem grids by eye).
