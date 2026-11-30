# GPK_v4_019: hip ligaments, step by step

All models are **GPK_v4_018 + hip ligaments**, built with `dev/edit_model.ipynb` (bioscout `hip_ligaments`, section "Add ligaments"). Each step adds one ligament, so the effect of each on the hip JCF can be seen on its own. Both sides (`_r`, `_l`) in every model.

- **Base:** `../v4_018_ham_ipwrap/GPK_v4_018.osim`.
- **H2R scaled versions:** `example_data/charite/models/personalised/H2R/11_08_15/gpk_v4_019<x>_scaled.osim`; H2R iterations `gpk_v4_019a` … `gpk_v4_019f` (1 N·m reserves).

## Models

| Model | Adds on | Ligaments in the model |
|---|---|---|
| GPK_v4_019a | **ligamentum teres** on GPK_v4_018 | teres |
| GPK_v4_019b | **iliofemoral, superior (lateral) band** on GPK_v4_018 (anterior) | iliofem_sup |
| GPK_v4_019c | **ischiofemoral** on GPK_v4_018 (posterior) | ischiofem |
| GPK_v4_019d | 019a + iliofemoral superior band | teres, iliofem_sup |
| GPK_v4_019e | 019d + ischiofemoral | teres, iliofem_sup, ischiofem |
| GPK_v4_019f | 019e + iliofemoral inferior (medial) band | teres, iliofem_sup, iliofem_inf, ischiofem |

`GPK_v4_019b_manual_teres.osim`: the teres placed by hand in OpenSim Creator (2026-11-26). Reference only; not part of the series.

## Ligaments

All are OpenSim `Ligament` elements (force–strain curve with a toe region to ~4 % strain, then a slope of 10 × PCSA per unit strain, no failure point). They are model forces, so ID, SO, CEINMS and JRA all include them. Stiffness is set to **3× the measured value**: PCSA = 3 × k_measured × L₀ / 10, from each model's own resting length L₀ (notebook `STIFFNESS_FACTOR = 3.0`).

| Ligament | Pelvis → femur | Path | Resting length | L₀ (generic) | k measured | k model (3×) | PCSA |
|---|---|---|---|---|---|---|---|
| iliofem_sup | below the AIIS → upper intertrochanteric line | wraps over `RF_at_femhead` | taut from hip flexion −5° | 69.7 mm | 97.8 ± 67.5 N/mm [1] | 293 N/mm | 2045 N |
| iliofem_inf | below the AIIS → lower intertrochanteric line | wraps over `RF_at_femhead` | taut from hip flexion −5° | 104.8 mm | 100.7 ± 54.0 N/mm [1] | 302 N/mm | 3168 N |
| ischiofem | posterior-inferior acetabular rim → trochanteric fossa | straight | taut from hip flexion −5° | 52.8 mm | 36.9 ± 24.4 N/mm [1] | 111 N/mm | 584 N |
| teres (`lig_teres`) | acetabular fossa floor (~28 mm from the hip centre) → fovea capitis | straight | taut from hip adduction 10° | 11.3 mm | 86 ± 25 N/mm [2] | 258 N/mm | 290 N |

`GPK_v4_019b_manual_teres.osim` (hand-placed teres, L₀ 26.3 mm: PCSA 680 N for the same 258 N/mm) also has a pubofemoral band (no reference stiffness, PCSA 953 N).

**The H2R scaled models (`gpk_v4_019<x>_scaled.osim`) are only updated when the variants are rebuilt with the notebook.**

## Stiffness sweep (GPK_v4_019f_k*)

GPK_v4_019f (teres + iliofem_sup + iliofem_inf + ischiofem) with every ligament's PCSA scaled to a multiple of the literature stiffness; geometry and resting lengths identical. GPK_v4_019f itself is the 3× model.

| Model | Stiffness | PCSA iliofem_sup / iliofem_inf / ischiofem / teres (generic) |
|---|---|---|
| GPK_v4_019f_k0p5 | 0.5× | 341 / 528 / 97 / 48 N |
| GPK_v4_019f_k1 | 1× | 682 / 1056 / 195 / 97 N |
| GPK_v4_019f_k2 | 2× | 1363 / 2112 / 389 / 194 N |
| GPK_v4_019f | 3× | 2045 / 3168 / 584 / 290 N |
| GPK_v4_019f_k5 | 5× | 3408 / 5279 / 973 / 484 N |

H2R scaled versions: `gpk_v4_019f_k<x>_scaled.osim`; iterations `gpk_v4_019f_k0p5` … `gpk_v4_019f_k5`.

**GPK_v4_019f_k1_adductors_mvc_0**: GPK_v4_019f_k1 with the adductors (addbrev, addlong, addmagDist/Isch/Mid/Prox, grac; both sides) at `max_isometric_force` 0, so the solver cannot use them (tests adductor co-contraction). Pectineus unchanged.

## References

1. Hewitt JD, Glisson RR, Guilak F, Vail TP. The mechanical properties of the human hip capsule ligaments. *J Arthroplasty* 2002;17(1). doi:10.1054/arth.2002.27674
2. The mechanical properties of the ligamentum teres: a pilot study. *J Pediatr Orthop* 2007;27(4):408–410. doi:10.1097/01.bpb.0000271332.66019.15

## Figures (per model)

- `<model>_ligament_moment.png`: total ligament moment about hip flexion, −30…+30° (Silder 2007 late-stance band shown).
- `<model>_ligament_forces_rom_r.png`: force of each ligament over the hip flexion, adduction and rotation ranges, plus a combined flexed–adducted–internally-rotated → extended–abducted–externally-rotated path.

## GUI

Muscles and all wrap surfaces are hidden (`Appearance/visible = false`), so OpenSim Creator shows only the bones, markers and ligaments. This doesn't affect simulations. The notebook's `LIGAMENTS_ONLY_VIEW` switch controls it.

## Known issues (to fix before the final 019)

- **Teres resting length too short (11.3 mm):** before the 3× change its force reached 1100–1340 N over the hip's range of motion (019a), above the 882 N failure load in [2]; it is now set to 3× [2]'s stiffness, so its force will be higher still. It also resists internal rather than external rotation.
- **Ischiofemoral engage pose:** resting length taken at −5° flexion, so it's taut in flexion and does nothing in walking. It needs its own engage pose (internal rotation / extension).
- **After this:** GPK_v4_020 (smoothed patella kinematics, `../v4_020/README.md`).
