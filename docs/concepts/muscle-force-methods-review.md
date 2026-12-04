# Muscle force estimation: methods review and BioScout status

*Structured review, 2026-12-04. Scope: algorithms that estimate individual muscle forces from motion data
(inverse, EMG-informed, tracking/forward and data-driven), what each needs, how it performs against
in vivo joint loads, and where it stands in bioscout. Anchored to the current project sensitivity run
`example_data/charite/results/sensitivity_opensim01` (H2R, Gehen_01/02, iteration gpk_v4_016, OpenSim engine).*

> Method note: this is a structured narrative review, not a PRISMA systematic review — no registered protocol
> or database search log. The reference list is the core methodological literature; extend it with a logged
> PubMed/Scopus search before citing this as "systematic" in a paper.

## 1. The problem

Joint moments from inverse dynamics are shared by more muscles than there are degrees of freedom (muscle
redundancy). Every method below resolves that redundancy with an assumption: a cost function, measured EMG,
a tracking controller, a neural controller, or a learned mapping (Erdemir et al. 2007). The assumption, not the
solver, is what drives the error in joint contact force (JCF) — which is why bioscout validates against
instrumented implants (OrthoLoad / Charité; Bergmann et al. 2001; Fregly et al. 2012).

## 2. Method families

| Family | Method | Resolves redundancy by | Inputs beyond IK/ID | Time coupling | In bioscout |
|---|---|---|---|---|---|
| Inverse, static | **Static optimisation (SO)** | min Σ aᵖ (p=2 usual), per frame | model only | none (frame by frame) | ✅ OpenSim + pyosim (`so.py`), sensitivity runner `so_sensitivity.py` |
| Inverse, static | SO with physiology off / force-based cost / "min max" | variants of the cost | — | none | ✅ via `physiology`, `exponent`; mew `effort a|f` |
| Inverse, static | Joint-reaction-aware SO (min JCF term) | adds contact force to the cost | — | none | ✅ mew (`zeta*`), Moco `w_jcf` |
| Inverse, dynamic | **CMC** (Thelen et al. 2003; Thelen & Anderson 2006) | SO + PD tracking of IK in a forward sim | tasks, actuators | forward integration, short window | ✅ OpenSim + pyosim (`cmc.py`), `cmc_sensitivity.py` |
| EMG-informed | **CEINMS** (Lloyd & Besier 2003; Sartori et al. 2012; Pizzolato et al. 2015) | EMG drives excitations; open-loop, hybrid or EMG-assisted with calibration of muscle parameters | EMG (some or all muscles) | activation dynamics | ✅ CEINMS.exe + pyosim (`ceinms.py`); sensitivity pyosim-only |
| EMG-informed / hybrid | **mew** (bioscout's own) | CEINMS-style cost (α tracking, β EMG, γ…, ζ JCF) + reserves, titin/passive | optional EMG | per frame / calibrated | ✅ `simulate/mew`, `mew/sensitivity.py` |
| Optimal control, tracking | **Direct collocation** (De Groote et al. 2016; Moco, Dembia et al. 2020) | min effort + tracking error over the whole trial, full muscle dynamics | — | whole trial | ✅ OpenSim Moco + pyosim (`moco.py`), `moco_sensitivity.py` |
| Forward, predictive | **Predictive simulation** (Falisse et al. 2019; Ackermann & van den Bogert 2010) | min metabolic/effort cost, no kinematics tracked | contact model, cost weights | whole gait cycle | ❌ not implemented |
| Forward, neural control | **Reflex/CPG controllers** (Song & Geyer 2015; SCONE, Geijtenbeek 2019) | optimise controller parameters, then simulate forward | controller, contact model | forward integration | ❌ not implemented |
| Forward, data-driven | Computed muscle control in RL / physics sims (MyoSuite-type) | learned policy | training compute | forward | ❌ |
| Data-driven | ML surrogates (Saxby et al. 2020) | learn ID/IK/EMG → muscle force or JCF from simulated or implant data | training set | — | ❌ (candidate: surrogate of mew/SO for phone-speed estimates in BioScout Web) |

## 3. What the evidence says

- **SO ≈ dynamic optimisation for gait.** Anderson & Pandy (2001) showed SO and full dynamic optimisation give
  practically equal muscle forces in walking; Lin et al. (2012) found SO, CMC and EMG-driven approaches broadly
  similar in pattern, CMC the costliest. SO's weakness is magnitude of co-contraction, not timing.
- **The cost function moves JCF more than the solver does.** Wesseling et al. (2015) and Modenese et al. (2011)
  report hip JCF changing by large fractions of body weight with the activation exponent and with/without
  force-length-velocity — the same knobs exposed in `so_sensitivity`.
- **EMG and calibration help most where co-contraction matters.** Calibrated EMG-informed models (CEINMS)
  reproduce implant knee/hip forces better than uncalibrated SO in several cohorts (Hoang et al. 2018;
  Pizzolato et al. 2015), at the price of EMG, normalisation and calibration trials.
- **Tracking direct collocation** gives dynamically consistent muscle states (tendon, activation) and handles
  JCF-penalised costs naturally; cost is minutes, not seconds, per trial.
- **Predictive/forward simulation** is the only family that can answer "what if" (new technique, new model)
  without new motion data, but it does not reproduce a *measured* trial and needs a validated contact model —
  it complements rather than replaces the inverse pipeline.

## 4. Current bioscout sensitivity run (sensitivity_opensim01)

One-at-a-time sweeps around each method's baseline, right hip vs. the Charité implant, best run per method:

| Method | Runs (ok) | Baseline RMSE / peak err (BW) | Best run | Best RMSE / peak err (BW) | r² |
|---|---|---|---|---|---|
| SO | 18 (18) | 1.48 / 2.69 | reserve 50, exp 2, physiology on | 0.26 / 0.11 | 0.83 |
| CMC | 16 (14) | 2.82 / 3.35 | reserve 20 | 1.88 / 2.01 | <0 |
| Moco | 26 (26) | 1.73 / 2.52 | w_jcf 0.01 | 0.69 / 1.34 | <0 |
| mew | 48 (0) | — | all runs failed: `FileNotFoundError` on `simulations/H2R_mew/11_08_15/3_iterations/gpk_v…` | — | — |

Reading this run:

1. **SO's "best" is suspect.** It wins by raising reserve optimal force to 50 N·m, i.e. letting the reserve
   actuators carry moment the muscles otherwise would. Lower JCF with large reserves is the reserves absorbing
   load, not better muscles. Report `mean_abs_reserve_Nm` next to RMSE and cap reserves (e.g. ≤ 5 % of peak
   joint moment, Hicks et al. 2015) before ranking.
2. **Moco improves most from the JCF term** (w_jcf 0.01: RMSE 1.73 → 0.69 BW), consistent with the literature
   that SO-type costs over-predict co-contraction; negative r² means the waveform shape is still off.
3. **CMC is the weakest** and two runs crashed; with SO ≈ CMC in the literature, CMC is a low priority for tuning.
4. **mew has no result yet** — fix the missing iteration path, then rerun; it is the method most likely to beat
   SO without reserve inflation because it penalises JCF and can use EMG.

## 5. Recommendations for bioscout

1. Rank sensitivity runs by in-vivo RMSE **subject to a reserve limit** (add a `max_reserve_ratio` filter to the
   summary step), so SO/CMC cannot win by offloading to reserves.
2. Rerun mew on H2R and run the full set on the standard test session
   `example_data/orthoload/simulations/H1_orthoload/11_05_06` so every method is compared on two implants.
3. Add CEINMS.exe to the OpenSim sensitivity yaml (currently pyosim-only).
4. Next method to add: **a predictive direct-collocation gait** on top of `pyosim/moco.py` (same transcription,
   tracking term off, effort + GRF contact model) — the only missing family that adds new capability.
5. Longer term: an ML surrogate trained on mew/SO outputs for real-time estimates in BioScout Web.

## References

- Ackermann M, van den Bogert AJ (2010). Optimality principles for model-based prediction of human gait. *J Biomech* 43:1055–1060.
- Anderson FC, Pandy MG (2001). Static and dynamic optimization solutions for gait are practically equivalent. *J Biomech* 34:153–161.
- Bergmann G et al. (2001). Hip contact forces and gait patterns from routine activities. *J Biomech* 34:859–871.
- Crowninshield RD, Brand RA (1981). A physiologically based criterion of muscle force prediction in locomotion. *J Biomech* 14:793–801.
- De Groote F et al. (2016). Evaluation of direct collocation optimal control problem formulations for solving the muscle redundancy problem. *Ann Biomed Eng* 44:2922–2936.
- Dembia CL et al. (2020). OpenSim Moco: musculoskeletal optimal control. *PLoS Comput Biol* 16:e1008493.
- Erdemir A et al. (2007). Model-based estimation of muscle forces exerted during movements. *Clin Biomech* 22:131–154.
- Falisse A et al. (2019). Rapid predictive simulations with complex musculoskeletal models suggest that diverse healthy and pathological human gaits can emerge from similar control strategies. *J R Soc Interface* 16:20190402.
- Fregly BJ et al. (2012). Grand challenge competition to predict in vivo knee loads. *J Orthop Res* 30:503–513.
- Geijtenbeek T (2019). SCONE: open source software for predictive simulation of biological motion. *J Open Source Softw* 4:1421.
- Hicks JL et al. (2015). Is my model good enough? Best practices for verification and validation of musculoskeletal models and simulations of movement. *J Biomech Eng* 137:020905.
- Hoang HX et al. (2018). Subject-specific calibration of neuromuscular parameters enables neuromusculoskeletal models to estimate physiologically plausible hip joint contact forces in healthy adults. *J Biomech* 80:111–120.
- Lin YC et al. (2012). Comparison of different methods for estimating muscle forces in human movement. *Proc Inst Mech Eng H* 226:103–112.
- Lloyd DG, Besier TF (2003). An EMG-driven musculoskeletal model to estimate muscle forces and knee joint moments in vivo. *J Biomech* 36:765–776.
- Modenese L, Phillips ATM, Bull AMJ (2011). An open source lower limb model: hip joint validation. *J Biomech* 44:2185–2193.
- Pizzolato C et al. (2015). CEINMS: a toolbox to investigate the influence of different neural control solutions on the prediction of muscle excitation and joint moments during dynamic motor tasks. *J Biomech* 48:3929–3936.
- Sartori M et al. (2012). EMG-driven forward-dynamic estimation of muscle force and joint moment about multiple degrees of freedom in the human lower extremity. *PLoS One* 7:e52618.
- Saxby DJ et al. (2020). Machine learning methods to support personalized neuromusculoskeletal modelling. *Biomech Model Mechanobiol* 19:1169–1185.
- Song S, Geyer H (2015). A neural circuitry that emphasizes spinal feedback generates diverse behaviours of human locomotion. *J Physiol* 593:3493–3511.
- Thelen DG, Anderson FC, Delp SL (2003). Generating dynamic simulations of movement using computed muscle control. *J Biomech* 36:321–328.
- Thelen DG, Anderson FC (2006). Using computed muscle control to generate forward dynamic simulations of human walking from experimental data. *J Biomech* 39:1107–1115.
- Wesseling M et al. (2015). Muscle optimization techniques impact the magnitude of calculated hip joint contact forces. *J Orthop Res* 33:430–438.
