# GPK_v4_017 development — rectus femoris (+ sartorius) femoral-head wrap

Moved into bioscout 2026-11-18 from `ucloud/Charite_Data/code/muscle_sensitivity/rf_wrap` (scripts) and
`Charite_Data/tests/muscle_sensitivity/_results/4_rf_wrap` (README -> `README_results.md`, the moment-arm
review -> `review_hip_flexor_moment_arms/`). The big results (figures, CSVs, K2L SO/JRA runs, scaled test
models) stay on ucloud in `4_rf_wrap/`.

- `make_017.py` — the model edit: `python make_017.py [--radius 0.035] in.osim out.osim [...]`.
  Used for generic `../../GPK_v4_017.osim` and for scaled models (same edit on an already-scaled 016).
- `run_so_jra.py`, `contrib.py`, `subjects.py`, `moments.py`, `alldof_data.py` — K2L Gehen_01 SO/JRA and
  RF-contribution runs (expect a working dir `W` with the scaled models + setup files, see `_stage/`).
- `ma.py`, `rsweep.py`, `fig*.py` — moment arms, radius sweep and the figures in `4_rf_wrap/`.
- `review_hip_flexor_moment_arms/` — literature vs model hip-flexor moment arms. Written before the
  sartorius wrap was added (2026-10-27): its sartorius row shows 016 values.

Change log of the model: `../../GPK_v4_017.md`.
