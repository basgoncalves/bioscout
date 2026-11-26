# BioScout Team Assessment Protocol (football & basketball)

**Version 0.1 · 2026-11-25 · B. Goncalves, University of Vienna**

## 1. Aim

A field screen that a squad of 20–25 players can complete in **one 60–75 min slot**
(about 8–10 min of active time per player), placed **in the warm-up or the start
of a normal session**, so it hardly changes the training load. It gives:

1. A **team report**: squad profile, distributions, flags, position comparisons.
2. A **player report**: one page per player with own values, team percentile,
   left–right asymmetry, change since the last test, and 1–3 action points.

Repeat **3–4× per season** (pre-season, mid-season, end of first half, end of season),
plus return-to-play checks when needed.

## 2. Rationale (previous work)

| Ref | What it shows | How it shapes the protocol |
|---|---|---|
| [4] Goncalves et al., *J Sci Med Sport* 2021 | Hip muscle strength and its asymmetry relate to joint loading in field athletes | Hand-held dynamometer hip ADD/ABD and hamstring tests; asymmetry flags |
| [5] Goncalves et al., *MSSE* 2024 | Muscle forces and hip contact forces in athletes during running/change of direction | BioScout musculoskeletal estimates for running and cutting are reported as *estimates* with ranges, not as clinical measures |
| [1] Goncalves et al., *PeerJ* 2021 | Kinematic/kinetic differences in hip-pathology and control athletes | Squat and single-leg tasks used as movement-quality screens |
| [3] Goncalves et al., *Sports Health* 2023 | Clinical/strength profile of football players with hip-groin problems | HAGOS-short / pain questions plus adductor squeeze test |
| [2] Goncalves et al., *SSRN* 2026 | Markerless phone-video pipeline (BioScout) vs. laboratory reference | Which BioScout outputs are valid enough to report (Section 5) |
| [6] Goncalves, MSc thesis 2017 (JYU) | Field strength/jump testing in athletes | Jump test standardisation and reliability practice |

> Check the summaries above against the papers before sharing outside the group.

## 3. Equipment

- 2 smartphones on tripods (≥60 fps, 1080p): one **sagittal** (side view, 4–5 m
  away, lens at hip height), one **frontal** (6 m away). BioScout Web app installed.
- Hand-held dynamometer (HHD) and an adductor squeeze device (or a HHD between the knees).
- Tape measure, stadiometer or wall tape, body scale, cones (5-0-5 and timing),
  optional timing gates (or BioScout video timing).
- Marked floor: 1 × 1 m capture square for jumps, 10 m line for sprint/5-0-5.
- Tablet with the team roster (IDs, position, dominant leg/hand).

## 4. Station layout and time plan

Players rotate in groups of 4–5 through 4 stations after a standard warm-up
(the team's own warm-up is used to avoid extra load).

| Station | Tests | Time/player | Staff |
|---|---|---|---|
| A – Anthropometry & questionnaire | Height, body mass, leg length (ASIS–medial malleolus), arm span (basketball), HAGOS-short / pain 0–10, training load last 7 d (sRPE) | 2 min | 1 |
| B – Strength (HHD) | Adductor squeeze 45°, hip ADD/ABD side-lying (break test), knee flexors 90/90 or prone isometric, (optional) Nordic with phone | 3 min | 1 |
| C – BioScout jumps & squat (video) | Bilateral squat ×5, CMJ ×3, SL-CMJ ×3/leg, drop jump 30 cm ×3 (RSI), single-leg squat ×5/leg | 3 min | 1 + phones |
| D – BioScout speed/CoD (video) | 10 m sprint ×2, 5-0-5 ×2/side (football) or lane agility (basketball), jump shot ×3 (basketball) | 2–3 min | 1 + phones |

Total for 24 players with 4 stations running in parallel: ~45–60 min.

**Order rule**: anthropometry → strength → jumps → sprint/CoD (fatigue rises).

## 5. Metrics

Status: **V** = validated in BioScout against lab reference [2]; **E** = model estimate
(show as range, not for clinical decisions); **M** = manual measure.

### 5.1 Anthropometrics & self-report (M)
Height, mass, BMI, leg length, arm span (basketball), HAGOS-short, pain, 7-day sRPE.

### 5.2 Strength (M)
| Test | Output | Flag |
|---|---|---|
| Adductor squeeze 45° | N, N/kg | drop >15 % from player's baseline |
| Hip ADD / ABD | N·m/kg (force × lever) | ADD:ABD < 0.8 ; L–R asym > 15 % |
| Knee flexor isometric | N·m/kg | L–R asym > 15 % |

### 5.3 BioScout movement tasks
| Task | Metric | Status |
|---|---|---|
| CMJ | Jump height (flight time), take-off velocity, peak knee/hip flexion | V |
| CMJ | Peak power (Samozino), RSI-mod | E |
| SL-CMJ | Height per leg, asymmetry index | V |
| Drop jump | Contact time, RSI, landing knee flexion, frontal knee projection angle | V / E |
| Drop jump | Peak vertical GRF estimate, knee moment | E |
| Squat (bilateral) | Depth, trunk lean, knee/hip ROM, L–R symmetry | V |
| Single-leg squat | Frontal knee projection angle, pelvic drop, trunk lean | V |
| 10 m sprint | Time (video), step count, contact time | V |
| 5-0-5 / lane agility | Time, CoD deficit, plant-foot knee angle | V / E |
| Running / CoD | Hip contact force & muscle-force estimates [5] | E |
| Jump shot (basketball) | Release height, jump height, landing symmetry | V / E |

Asymmetry index: `ASI = (better − worse) / better × 100`.

### 5.4 Flag rules (traffic light)
- **Green**: within team ±1 SD and own baseline.
- **Amber**: asymmetry 10–15 %, or > 1 SD below team mean, or 10 % drop from baseline.
- **Red**: asymmetry > 15 %, pain ≥ 3/10 during a task, or > 15 % drop from baseline.
Red flags go to the medical/physio staff; BioScout does not diagnose.

## 6. Standardisation
- Same time of day and same session type (e.g. MD-3 / 72 h after a match).
- Shoes: training shoes, same surface (indoor court for basketball; artificial grass
  or indoor for football).
- CMJ: hands on hips; SL-CMJ: free leg held still; best of 3 is reported, mean also stored.
- HHD: 2 trials of 3–5 s, 30 s rest, best reported; same tester across the season.
- Phone placement marked with tape; checklist in BioScout before recording.

## 7. Data flow
1. Roster CSV → BioScout project (`Project.subjects` = squad IDs).
2. Videos recorded in BioScout Web per player/task → processed by the Python bioscout pipeline
   (pose → scaling → IK → ID → muscle/joint estimates).
3. Manual values entered into `manual_measures.csv` (template below).
4. `team_report.html` and `player_report_<ID>.html` are built from the results
   (templates in this folder, placeholders `{{...}}`).
5. Before release, every new analysis is checked on the reference session
   `example_data/orthoload/simulations/H1_orthoload/11_05_06`.

`manual_measures.csv` columns:
```
player_id,date,height_cm,mass_kg,leg_len_L_cm,leg_len_R_cm,arm_span_cm,
squeeze45_N,hip_add_L_Nm,hip_add_R_Nm,hip_abd_L_Nm,hip_abd_R_Nm,
knee_flex_L_Nm,knee_flex_R_Nm,hagos_pain,pain_0_10,srpe_7d
```

## 8. Ethics & data
- Written informed consent (and parental consent for players < 18).
- Video stays on the club/university storage; reports show values, not video, unless agreed.
- Players get their own report; coaches see the team report; medical staff see flags.
- GDPR: pseudonymised IDs in all files; key kept separately.

## 9. References
[1] Goncalves BAM, Saxby DJ, Kositsky A, Barrett RS, Diamond LE. PeerJ, 2021.
[2] Goncalves B, Pürzel A, Stansfield E, Koller W, Baca A, Kainz H. SSRN, 2026.
[3] Goncalves BAM et al. Sports Health, 2023.
[4] Goncalves BAM, Meinders E, Saxby DJ, Barrett RS, Bourne MN, Diamond LE. J Sci Med Sport, 2021.
[5] Goncalves BAM, Saxby DJ, Meinders E, Barrett RS, Diamond LE. Med Sci Sports Exerc, 2024.
[6] Goncalves BAM. MSc thesis, University of Jyväskylä, 2017. https://jyx.jyu.fi/dspace/handle/123456789/55274

## 10. Add-on: sprint muscle contributions and hamstring strain under fatigue
- **Sprint capture**: 30 m sprint filmed side-on at the 20–30 m zone (phone ≥120 fps, 8–10 m from the lane).
  BioScout gives the share of each muscle group in summed muscle force for late swing and stance (estimate, E).
- **Fatigue (choose one)**:
  - *Repeated-sprint test*: 6 × 30 m, 20 s passive rest; sprint 1 = pre, sprint 6 = post.
  - *Session-based*: one 30 m sprint before and one after a normal training session (no extra load).
- **Outputs**: peak biceps femoris long-head fibre strain in late swing (pre, post, Δ %), max speed (pre, post, Δ %).
- **Flags**: Δ strain > 6 % or speed drop > 5 % = amber; Δ strain > 12 % or speed drop > 8 % = red.
- Adds ~5 min per player (RSA) or ~1 min (session-based).
