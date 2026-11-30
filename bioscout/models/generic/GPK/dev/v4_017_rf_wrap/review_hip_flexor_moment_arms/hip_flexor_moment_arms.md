# Hip flexor moment arms: GPK_v4_017's rectus femoris wrap is justified, but iliacus and anterior gluteus minimus need checking

There are few verified published data. Only two primary sources could be read: one cadaver study ([Kumazaki 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)) and one single-subject MRI model ([Blemker & Delp 2005](https://swap.stanford.edu/was/20151211033644mp_/http://nmbl.stanford.edu/publications/pdf/Blemker2005b.pdf)). At 0° of hip flexion, Kumazaki measured **rectus femoris at 35.0 ± 4.0 mm**, peaking at **50.4 mm at 40°**, and the **combined iliopsoas at 22.9 ± 1.9 mm**, close to the femoral-head radius. **No source with numbers covers hip extension (−20 to 0°)**, the range that matters for late stance. Against these values, the new 35 mm femoral-head wrap in GPK_v4_017 keeps rectus femoris at 35 mm through extension. That is consistent with the cadaver value at 0° and removes a drop to 21 mm at −20° that existed in 016 and Rajagopal 2016. Iliacus in GPK (≈35 mm) sits above the cadaver iliopsoas value. The secondary flexors have no verified literature numbers, so they can only be compared between models.

All values marked **"computed"** below come from OpenSim 4.6 in this session. They are not literature measurements. Method: right leg, hip_flexion_r swept from −20 to 90°, knee and all other coordinates at 0, `computeMomentArm`.

![Hip flexor moment arms: models vs literature](hip_flexor_moment_arms_models_vs_literature.png)

## Verified literature values

| Muscle | Value (mm) | Angle | Method, n | Source |
|---|---|---|---|---|
| Rectus femoris | 35.0 ± 4.0 | 0° | Cadaver, straight AIIS–tibial tuberosity line, n = 10 (79.6 ± 6.8 y) | [Kumazaki 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012) |
| Rectus femoris | 50.4 (peak) | 40° | same | [Kumazaki 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012) |
| Iliopsoas (psoas + iliacus) | 22.9 ± 1.9 | 0° | same | [Kumazaki 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012) |
| Psoas fibres | 20–30 (peak) | n/r | MRI-based 3D model, 1 female, 27 y | [Blemker & Delp 2005](https://swap.stanford.edu/was/20151211033644mp_/http://nmbl.stanford.edu/publications/pdf/Blemker2005b.pdf) |
| Iliacus fibres | 25–52 (peak) | n/r | same | [Blemker & Delp 2005](https://swap.stanford.edu/was/20151211033644mp_/http://nmbl.stanford.edu/publications/pdf/Blemker2005b.pdf) |

n/r = not reported.

How the curves change with angle, from Kumazaki: rectus femoris rises gradually to 40° and then falls. The iliopsoas moment arm is set equal to the femoral-head radius up to a segment-specific lift-off angle, which ranges from 10° (IL-I) to 60° (IL-III/IV, PM-II), and rises after that. Iliopsoas overtakes rectus femoris somewhere between 40 and 80° of flexion; the paper gives inconsistent crossover angles ([Kumazaki 2022](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)). Values above 40° appear only in Figure 3, which could not be read. The specimens were elderly, formalin-fixed, measured in the sagittal plane only, and tested over 0–90° only.

Blemker & Delp found that mean psoas moment arms matched Arnold et al.'s experimental data. The largest iliacus fibres matched the Delp 1990 line-segment model at about 50 mm ([Blemker & Delp 2005](https://swap.stanford.edu/was/20151211033644mp_/http://nmbl.stanford.edu/publications/pdf/Blemker2005b.pdf)).

For the secondary flexors, the only usable statements are qualitative. Adductor longus has a flexion moment arm at 0°, and it grows as the hip extends ([Sci Rep 2023](https://www.nature.com/articles/s41598-023-36698-w), citing Dostal 1986 and Neumann). A 2024 review found **no moment-arm-vs-angle studies for pectineus, the adductors or gluteus minimus** ([bioRxiv 2024](https://www.biorxiv.org/content/10.1101/2024.06.22.600198v1.full.pdf)).

## Computed model values

GPK_v4 has the same hip-flexor paths as Rajagopal 2016 for iliacus, psoas, rectus femoris (in 016), sartorius, the adductors and gracilis. It differs from Rajagopal only in TFL, pectineus (which Rajagopal does not have) and the anterior gluteus minimus and medius.

| Muscle | Model | −20° | −10° | 0° | 30° | 60° | 90° |
|---|---|---|---|---|---|---|---|
| Iliacus | GPK = Rajagopal | 34 | 34 | 35 | 38 | 43 | 43 |
| Iliacus | gait2392 | 34 | 37 | 39 | 43 | 45 | 34 |
| Psoas | GPK = Rajagopal | 24 | 24 | 24 | 28 | 33 | 33 |
| Psoas | gait2392 | 33 | 36 | 39 | 43 | 44 | 27 |
| Rectus femoris | GPK_016 = Rajagopal | **21** | 28 | 34 | 48 | 50 | 39 |
| Rectus femoris | **GPK_017 (35 mm wrap)** | **35** | 35 | 35 | 48 | 50 | 39 |
| Rectus femoris | gait2392 | 30 | 37 | 43 | 53 | 51 | 32 |
| Sartorius | GPK = Rajagopal | 10 | 20 | 30 | 56 | 70 | 67 |
| Sartorius | gait2392 | 23 | 35 | 45 | 71 | 83 | 73 |
| TFL | GPK | 16 | 24 | 33 | 56 | 75 | 89 |
| TFL | Rajagopal | 10 | 18 | 27 | 52 | 73 | 89 |
| TFL | gait2392 | 18 | 26 | 35 | 57 | 76 | 88 |
| Pectineus | GPK | 28 | 30 | 31 | 28 | 14 | −7 |
| Pectineus | gait2392 | 22 | 23 | 23 | 20 | 9 | −6 |
| Adductor longus | GPK = Rajagopal | 46 | 47 | 48 | 39 | 15 | −15 |
| Adductor longus | gait2392 | 39 | 39 | 38 | 26 | 4 | −20 |
| Adductor brevis | GPK = Rajagopal | 32 | 32 | 32 | 24 | 6 | −15 |
| Adductor brevis | gait2392 | 17 | 14 | 10 | −2 | −14 | −21 |
| Gracilis | GPK = Rajagopal | 32 | 24 | 14 | −16 | −40 | −51 |
| Gracilis | gait2392 | 21 | 11 | 1 | −29 | −48 | −52 |
| Gluteus minimus 1 (anterior) | GPK | 4 | 7 | 9 | 14 | 16 | 14 |
| Gluteus minimus 1 (anterior) | Rajagopal / gait2392 | −7/−5 | −6/−4 | −4/−2 | 1/3 | 6/7 | 10/10 |
| Gluteus medius 1 (anterior) | GPK | −16 | −13 | −10 | −1 | 8 | 17 |
| Gluteus medius 1 (anterior) | Rajagopal / gait2392 | −22/−20 | −20/−17 | −17/−14 | −9/−5 | 2/5 | 12/15 |

Values in mm; computed in this session. Positive values are flexion moment arms.

**Flexor-to-extensor zero-crossings (computed):**

| Muscle | GPK / Rajagopal | gait2392 |
|---|---|---|
| Adductor longus | ≈70–75° | ≈65° |
| Adductor brevis | ≈65–70° | ≈25° |
| Gracilis | ≈15–20° | ≈2° |
| Pectineus | ≈80–85° | ≈80–85° |

Anterior gluteus medius is an extensor in hip extension in every model. It becomes a flexor only beyond about 30–55°.

## How the models behave in extension, compared with the literature

**Rectus femoris.** Without a hip wrap, the line of action falls by 13 mm between 0 and −20° (34 to 21 mm). The cadaver data offer no support for that drop. The value at −20° would sit roughly 3.5 SD below the cadaver mean at 0°; this is an extrapolation, since no cadaver data exist below 0°. GPK_017 stays within 1 SD of Kumazaki at 0° and matches the 40° peak (48–50 mm at 30–60°). Above 30° the wrap is inactive, so 016 and 017 are identical there. gait2392 is high at 0° (43 mm, about 2 SD above the cadaver mean).

**Iliopsoas.** In Rajagopal/GPK the iliopsoas curve is almost flat across the gait range. That shape matches Kumazaki's description of a moment arm governed by the femoral-head radius. Psoas in GPK (24 mm) matches the cadaver iliopsoas value of 22.9 mm well. Iliacus (35 mm) is about 12 mm higher, roughly 6 SD above the cadaver mean. It is still inside the MRI fibre range of 25–52 mm. Part of the gap may come from method: Kumazaki reports psoas and iliacus as one combined value, from elderly embalmed specimens.

**Secondary flexors.** In extension, the adductors, pectineus and TFL contribute flexion moment arms comparable to the primary flexors. GPK's adductor longus is about 47 mm. Gracilis grows from about 14 to 32 mm as the hip extends from 0 to −20°. These muscles may therefore take on late-stance flexor demand during static optimisation, and literature data cannot currently constrain that.

## Gaps

The following were not read in this session, and no numbers from them appear in this report:

- **Cadaver studies:** Dostal & Andrews 1981, Dostal et al. 1986, Jensen & Davy 1975, Visser 1990 (n = 6; the abstract says rectus femoris length depends mainly on knee angle), Németh & Ohlsén 1985 (CT), and Arnold et al. 2000 flexion values.
- **Reviews:** the Neumann 2010 JOSPT table ([JOSPT](https://www.jospt.org/doi/10.2519/jospt.2010.3025)), which is the single most efficient source to obtain next.
- **Kumazaki curves:** the Figure 3 values for 50–90°.

Other gaps:

- No in vivo multi-angle data exist for any of these hip flexors.
- No data cover hip extension below 0°, and none cover young adults.
- No numbers were found for sartorius, TFL, pectineus, adductor brevis, gracilis, or the anterior gluteus minimus and medius.
- The adductor reversal angle of about 40–70° often attributed to Neumann is unverified.
- Catelli 2019 adds a "Flex_at_femhead" wrap ([SimTK](https://simtk.org/projects/high-hip-flex)). Which muscles use it was not checked.

## Practical implications for GPK_v4

**Keep the 017 rectus femoris wrap.** It is the only change that brings rectus femoris into line with the 35 ± 4 mm cadaver value across late stance, and it leaves the flexion range untouched. Because the wrap only acts in extension, its effect on knee joint contact force should appear mainly around toe-off.

**Treat iliacus as a candidate for sensitivity analysis.** At 35 mm it is about 12 mm above the cadaver iliopsoas value. A smaller moment arm would demand more iliopsoas force for the same flexion moment, and so raise hip contact force. Scaling iliacus toward 23–28 mm, or shifting its pelvic-brim via point, would bound that effect.

**Check the anterior gluteus minimus.** Its sign differs in GPK: it is a flexor of 4–9 mm in extension, whereas Rajagopal and gait2392 give an extensor of −2 to −7 mm. No literature value settles which is right, so confirm that the change in GPK was deliberate.

**Report the adductor zero-crossings.** Adductor brevis in GPK reverses at about 65–70°, compared with about 25° in gait2392. Gracilis reverses at about 15–20° versus about 2°. These differences change how much the adductor group helps with flexion between mid-stance and early swing, so state them in any model comparison.

## Conclusion

GPK_v4_017's late-stance flexor geometry can be defended on rectus femoris, and psoas agrees with the cadaver data. The weak points are iliacus magnitude and the unvalidated secondary-flexor curves in extension. The next step is to read Neumann 2010 and the Dostal tables. Until then, a sensitivity sweep on iliacus and the anterior gluteus minimus would show whether these uncertainties matter for the Charite contact-force validation.
