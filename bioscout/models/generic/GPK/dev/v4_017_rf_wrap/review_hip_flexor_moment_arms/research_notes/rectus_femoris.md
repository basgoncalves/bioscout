# Rectus femoris hip flexion moment arm (human)

## Cadaver values vs hip flexion angle

### Takeaway
The only verified numbers are from Kumazaki et al. 2022: 35.0 ± 4.0 mm at 0 deg, rising to a peak of 50.4 mm at 40 deg and then falling, in 10 embalmed limbs. Visser 1990, Dostal and Jensen values could not be extracted.

### Cited Findings
- Kumazaki T, Takahashi T, Nakano T, Sakai T. Juntendo Med J 2022;68(4):352-362, doi:10.14789/jmj.JMJ22-0009-OA. They report a rectus femoris (RF) moment arm of 35.0 ± 4.0 mm at 0 deg hip flexion. It rises gradually to a maximum of 50.4 mm at 40 deg and decreases gradually from 40 to 90 deg. Values beyond 40 deg are only plotted in Fig 3, not given in the text. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)
- Kumazaki method: 10 limbs (4 male, 6 female) from formalin-fixed Japanese cadavers, mean age 79.6 ± 6.8 y. The muscles were removed and markers placed on the skeleton at the AIIS (anterior inferior iliac spine) and the tibial tuberosity, with 4 markers on the femoral head to locate the hip centre. Motion was captured optically and projected onto the sagittal plane. The moment arm is the perpendicular distance from the hip centre to a straight line from origin to insertion, so the line of action is not wrapped. No extension (negative) angles were tested. The authors say the results agree with a Delp-1990-based model (Lambrecht 2009), but give no numbers for that model. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)
- Visser JJ et al. 1990, Eur J Appl Physiol, doi:10.1007/BF00236067. They studied 6 cadaver limbs, fitted 2nd-order polynomials to muscle-tendon length versus knee and hip angle, and took moment arms from the length derivatives. The abstract reports that RF length depends more on knee angle than on hip angle, and gives no numbers. — [BISp record](https://www.bisp-surf.de/Record/PU199302047384)

### Inferences
- Kumazaki uses a straight line from AIIS to the tibial tuberosity. In this geometry the moment arm at 0 deg is set mainly by how far the AIIS sits anterior to the hip centre. A model with a 35 mm femoral-head wrap that gives about 33 mm at -19 deg and about 34 mm at 0 deg (GPK_v4) is therefore within about 1 SD of the cadaver value at 0 deg. The unwrapped value of 21 mm at -19 deg would be about 3.5 SD below the 0 deg mean, but this is an extrapolation because no cadaver data below 0 deg were found.
- GPK_v4 gives about 47-51 mm at 30-50 deg, which matches Kumazaki's peak of 50.4 mm at 40 deg.

### Gaps
- Numeric values from Visser 1990, Jensen & Davy 1975, Dostal & Andrews 1981 and Dostal et al. 1986 (Phys Ther, PMID 3952148) could not be extracted. PubMed was behind a CAPTCHA and the full texts are paywalled.
- No cadaver data at hip extension (-20 to 0 deg) were found.
- The Kumazaki values for 50-90 deg were not read from Fig 3.

## In vivo imaging (MRI/CT/ultrasound) at multiple hip angles

### Takeaway
No in vivo study reporting RF hip moment arms at several hip angles was found.

### Cited Findings
- Real-time MRI (McVeigh & Blemker, ISMRM 2006) was used for knee moment arms only. — [ISMRM 2006 #3619](https://archive.ismrm.org/2006/3619.html)
- A 2024 Isokinetics and Exercise Science paper on hip flexion angle-torque measured torque at 0/30/60/90/105 deg in 195 participants. It cites Kumazaki 2022 and Arnold 2000 for moment arms but reports no RF moment arm values. — [IES-240003](https://journals.sagepub.com/doi/full/10.3233/IES-240003)

### Gaps
- Arnold et al. 2000 (Comput Aided Surg, MRI-based models) and Blemker/Delp work may contain RF hip moment arms, but this was not verified.

## OpenSim/SIMM model values and hip wrapping for rectus femoris

### Takeaway
The only hip-flexor femoral-head wrap found in model documentation is the "Flex_at_femhead" surface added by Catelli 2019 for squatting (up to 138 deg hip flexion). Whether rectus femoris is assigned to it, and the numeric moment arms of gait2392, Rajagopal, Lai-Arnold and TLEM in extension, could not be verified.

### Cited Findings
- Catelli DS, Wesseling M, Jonkers I, Lamontagne M. CMBBE 2019;22(1):21-24, doi:10.1080/10255842.2018.1523396. In the abstract, the authors say wrapping surfaces "prevent muscles from crossing into the bones" and give realistic moment arms in deep flexion. The model is valid up to 138 deg hip and 145 deg knee flexion. — [IDEAS/RePEc](https://ideas.repec.org/a/taf/gcmbxx/v22y2019i1p21-24.html)
- The Catelli SimTK page lists 4 modified surfaces (Gmax1_at_pelvis, Gmax2_at_pelvis, KnExt_at_fem, KnExtVL_at_fem) and 3 new ones (Post_at_pelvis, Gmed_at_pelvis, Flex_at_femhead). It states that generic models give "invalid" moment arm and length estimates in high flexion. — [simtk high-hip-flex](https://simtk.org/projects/high-hip-flex)

### Inferences
- From memory and not verified here: gait2392, Rajagopal 2016 and Lai-Arnold 2017 route RF from the AIIS with knee-side via points or a KnExt wrap, but have no hip wrap. If that holds, their RF hip moment arm in extension comes from the straight AIIS line.

### Gaps
- Numeric RF hip moment arms at -20/0/30 deg for each model were not found in the documentation. These are best extracted directly with the OpenSim MuscleAnalysis tool.
- The Flex_at_femhead muscle assignment is in the model file, not in the abstract.
- Carbone TLEM 2.0 and Hamner 2010 were not checked.

## Paths penetrating bone/capsule and the consequences

### Takeaway
Catelli 2019 confirms that muscles crossing into bone is a recognised problem with generic models in deep flexion. No source quantified the effect of RF penetration on the hip moment arm or hip contact force near extension.

### Cited Findings
- "The WS prevent muscles from crossing into the bones" (Catelli 2019). — [IDEAS/RePEc](https://ideas.repec.org/a/taf/gcmbxx/v22y2019i1p21-24.html)

### Gaps
- No quantified RF-specific penetration study was found. Zhang et al. 2015 (Proc IMechE H, hip contact force sensitivity) was checked but does not address wrapping.

## Sample sizes and variability

### Cited Findings
- Kumazaki 2022: n = 10 elderly embalmed limbs, SD 4.0 mm (CV about 11%) at 0 deg. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)
- Visser 1990: n = 6 limbs. — [BISp](https://www.bisp-surf.de/Record/PU199302047384)

### Gaps
- No in vivo variability data and no data for young adults were found.
