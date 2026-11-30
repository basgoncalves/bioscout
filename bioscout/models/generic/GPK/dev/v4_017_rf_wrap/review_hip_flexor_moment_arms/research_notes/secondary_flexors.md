# Hip flexion moment arms of secondary/accessory hip flexors

NOTE ON ACCESS: PubMed/PMC (reCAPTCHA), Europe PMC (proxy-blocked), JOSPT (Neumann 2010, client error) and ScienceDirect (robots) were all inaccessible this session. Very few primary numbers could be verified. Do not report the values under "Inferences/Gaps" as verified.

## Cadaver/geometric values (Dostal 1981/1986, Jensen & Davy, Nemeth & Ohlsen, Delp 1999, Neumann 2010)

### Takeaway
I could not open the primary cadaver sources this session. What I could confirm comes second-hand: Dostal et al. (Phys Ther 1986) is the standard source for the actions of hip muscles in anatomical position, and it gives adductor longus a flexion, adduction and internal rotation moment arm at 0 deg.

### Cited Findings
- Adductor longus has hip adduction, flexion and internal-rotation moment arms in the anatomical position (0 deg flexion/abduction/rotation), citing Dostal et al. 1986. Its flexion moment arm at 0 deg increases with hip extension (citing Dostal et al. and Neumann). — [Sci Rep 2023, AL shear modulus](https://www.nature.com/articles/s41598-023-36698-w)
- Delp et al. 1999 J Biomech "Variation of rotation moment arms with hip flexion" (PMID 10327003) reports rotation moment arms only. Its abstract could not be read to check whether it also gives flexion values. — [PubMed](https://pubmed.ncbi.nlm.nih.gov/10327003/)
- Arnold et al. 2000 (hamstrings/adductors and internal rotation) reports only hip rotation moment arms: no flexion/extension values and no pectineus. Specimen tendon excursions were measured at 0, 25, 45, 60 and 90 deg flexion. It used 3 cadaver specimens and 3 MRI-based models of subjects with CP. — [Arnold et al. 2000 PDF](https://nmbl.stanford.edu/publications/pdf/Arnold2000b.pdf)
- The adductor magnus DTI study (15 young adults, 10 M / 5 F; neutral hip) is mostly consistent with Dostal 1986 cadaver actions. At neutral, the anterior-proximal AM portion has a negative extension moment arm (i.e., it flexes). Posterior AM: extension 67.2 mm; anterior-distal: extension 61.6 mm. This is out of scope but useful as a reference for the adductor group. — [J Appl Physiol 2024](https://journals.physiology.org/doi/full/10.1152/japplphysiol.00600.2024)
- A 2024 bioRxiv review of moment arm–angle relations in hip/knee/ankle states that no studies of moment arm vs angle were found for pectineus, adductor longus/brevis/magnus or gluteus minimus. Its TFL and gluteus medius cadaver data appear only in figures, with no numbers in the text. — [bioRxiv 2024.06.22.600198](https://www.biorxiv.org/content/10.1101/2024.06.22.600198v1.full.pdf)

### Inferences
- The bioRxiv review's claim that angle-dependent adductor data are missing suggests that the flexor-to-extensor reversal is documented mainly through models and textbooks (Neumann), not through dedicated cadaver moment arm–angle curves.

### Gaps
- No verified numeric flexion moment arms (mm) for sartorius, TFL, pectineus, adductor brevis, gracilis, or anterior gluteus minimus/medius. Dostal 1981/1986, Jensen & Davy 1975, Nemeth & Ohlsen and the Neumann 2010 JOSPT table could not be accessed. Neumann 2010 is the most efficient single source to obtain manually: [JOSPT](https://www.jospt.org/doi/10.2519/jospt.2010.3025).
- Visser et al. 1990 lever arms from a multibody model (Gait Posture, S0966636296011009) was blocked.

## In vivo MRI/CT values

### Takeaway
I found no accessible in vivo flexion moment arm data for these muscles. The available in vivo work covers adductor magnus only (DTI, neutral posture).

### Cited Findings
- See the adductor magnus DTI values above. — [J Appl Physiol 2024](https://journals.physiology.org/doi/full/10.1152/japplphysiol.00600.2024)

### Gaps
- No in vivo MRI flexion moment arms located for sartorius, TFL, pectineus, adductor longus/brevis or gracilis.

## Values in common models (Delp 1990/gait2392, Arnold 2010, Rajagopal 2016, TLEM 2.0)

### Takeaway
No model documentation was fetched. The quickest reliable route is to compute them directly in OpenSim on the user's own models (GPK_v4, gait2392, Rajagopal) by sweeping hip_flexion from -20 to 90 deg.

### Cited Findings
- None verified this session.

### Inferences
- In OpenSim, use `Muscle.computeMomentArm(state, hip_flexion_r)` while sweeping the coordinate, with knee at 0 deg (sartorius and gracilis are biarticular). This gives exact model values and the zero-crossing angle for each adductor.

### Gaps
- Published model moment arm curves (Delp 1990 Fig.; Arnold 2010 Fig. 4–5; Rajagopal 2016 supplementary; Carbone 2015 TLEM 2.0) were not retrieved.

## Angle at which adductor longus/brevis/gracilis switch from flexor to extensor

### Takeaway
At 0 deg and in extension, the adductor longus is confirmed as a flexor, with its flexion moment arm growing as the hip extends. The reversal angle itself could not be confirmed from an accessible source.

### Cited Findings
- AL flexion moment arm at 0 deg increases with hip extension. — [Sci Rep 2023](https://www.nature.com/articles/s41598-023-36698-w)
- The Sci Rep 2023 article gives no angle for the AL sign change. — [Sci Rep 2023](https://www.nature.com/articles/s41598-023-36698-w)

### Gaps
- Neumann (2010 JOSPT; Kinesiology textbook) is widely cited for adductors reversing at roughly 40–70 deg of flexion. This figure is from my background knowledge only, not verified, and it needs checking against the JOSPT text.

## Sample sizes and variability

### Cited Findings
- Arnold 2000: 3 cadaver specimens, 3 CP subject models. — [PDF](https://nmbl.stanford.edu/publications/pdf/Arnold2000b.pdf)
- AM DTI study: n = 15. — [J Appl Physiol 2024](https://journals.physiology.org/doi/full/10.1152/japplphysiol.00600.2024)

### Gaps
- Dostal 1986 specimen count and the variability of the other cadaver studies were not verified.
