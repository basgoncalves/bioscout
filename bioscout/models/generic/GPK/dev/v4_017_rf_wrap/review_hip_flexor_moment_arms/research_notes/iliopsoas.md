# Iliopsoas hip flexion moment arms (iliacus, psoas major, combined)

## What do cadaver tendon-excursion / anatomical studies report?

### Takeaway
The only cadaver study whose numbers were verified here (Kumazaki et al., PMC11250012) gives a combined iliopsoas flexion moment arm of 22.9 ± 1.9 mm at 0°. It models the moment arm as roughly the femoral head radius at low flexion, with each segment rising only after a segment-specific angle between 10° and 60°. I could not access the Arnold et al. 2000 and Jensen & Davy 1975 numbers.

### Cited Findings
- Psoas major and iliacus, reported together: 22.9 ± 1.9 mm at 0° of hip flexion. Rectus femoris is 35.0 ± 4.0 mm at 0° and peaks at 50.4 mm around 40°. — [Action and Contribution of the Iliopsoas and Rectus Femoris as Hip Flexor Agonists (PMC11250012)](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)
- At low flexion, each segment's moment arm was taken as the femoral head radius, up to a segment-specific angle: IL-I to 10°, IL-II to 30°, PM-I to 50°, and IL-III, IL-IV and PM-II to 60°. The radius value is not given in the text. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)
- The iliopsoas moment arm overtakes rectus femoris at deeper flexion. Iliacus IL-I/II cross at about 40–60° and IL-III/IV at about 70–80°. The Figure 3B description instead says 60–70° for both psoas major and iliacus, so the paper contradicts itself. Values at angles other than 0° appear only in Figure 3, which I could not read. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)
- Sample: 22 formalin-fixed limbs from 10 male and 12 female Japanese cadavers. Moment arms were measured on 10 specimens (4 male, 6 female; age 79.6 ± 6.8 years) using optical motion-capture markers over 0–90°, sagittal plane only. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)
- The paper reports the speed of the iliopsoas relative to rectus femoris inconsistently: 2.5–3× in the abstract; 2.6× for psoas and 2.1× for iliacus at 0° in the results; 3.6× and 1.9× in the discussion. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)
- The same paper cites Lambrecht et al. 2009, who used the Delp 1990 model, as agreeing with its measurements. No numbers are given. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)

### Inferences
- About 23 mm at 0° matches a femoral-head radius of roughly 22–25 mm in elderly specimens. That supports a moment arm that stays flat in extension and rises once the tendon lifts off the head at mid-to-deep flexion. This is inferred from the text; no curve values were read.
- Applied to GPK_v4, psoas at about 25 mm agrees with this. Iliacus at about 35 mm sits above the combined cadaver value at 0°.

### Gaps
- Arnold et al. 2000 (Comput Aided Surg; psoas and hamstring moment arms, cadaver tendon excursion): I could not access it and found no numbers.
- Jensen & Davy 1975: not accessed and no numbers found.
- I found no cadaver data for hip extension angles (−20 to 0°).

## What do in vivo imaging (MRI/CT) studies report?

### Takeaway
Blemker & Delp 2005 (one subject, MRI-based 3D finite-element fibre model) give peak flexion moment arms of 20–30 mm across psoas fibres and 25–52 mm across iliacus fibres. They do not report a curve against hip angle. I found no multi-angle in vivo dataset.

### Cited Findings
- Peak fibre flexion moment arms: psoas 2.0–3.0 cm, iliacus 2.5–5.2 cm. The authors attribute the iliacus spread to its broad origin in the iliac fossa. — [Blemker & Delp 2005, Ann Biomed Eng (PDF)](https://swap.stanford.edu/was/20151211033644mp_/http://nmbl.stanford.edu/publications/pdf/Blemker2005b.pdf)
- Subject: one female, 27 years, 160 cm. Scanned on a 1.5 T scanner, supine and passive, at hip angles of about 0° and about 60°. — [Blemker & Delp 2005](https://swap.stanford.edu/was/20151211033644mp_/http://nmbl.stanford.edu/publications/pdf/Blemker2005b.pdf)
- Mean psoas fibre moment arms were similar to Arnold et al.'s experimental values. The largest iliacus fibre moment arms were similar to the Delp 1990 line-segment model. — [Blemker & Delp 2005](https://swap.stanford.edu/was/20151211033644mp_/http://nmbl.stanford.edu/publications/pdf/Blemker2005b.pdf)

### Inferences
- GPK_v4's iliacus value of about 35 mm falls inside the 25–52 mm fibre range. It is closer to the upper fibres than to the cadaver combined value of about 23 mm.

### Gaps
- Németh & Ohlsén (1985, CT) and Wretenberg: I could not retrieve them (PubMed returned a browser check), so I have no numbers.
- I found no in vivo MRI study covering several hip angles, including extension, for the iliopsoas.

## What do musculoskeletal models predict, and how do they wrap the iliopsoas?

### Takeaway
I verified no model numbers in this session. The only sourced statements are qualitative: Blemker & Delp say the Delp 1990 model agrees with peak iliacus fibre values, and Kumazaki say Lambrecht et al.'s Delp-1990 results agree with their cadaver data.

### Cited Findings
- Delp 1990 line-segment iliacus moment arms are similar to the largest MRI fibre values (about 50 mm). — [Blemker & Delp 2005](https://swap.stanford.edu/was/20151211033644mp_/http://nmbl.stanford.edu/publications/pdf/Blemker2005b.pdf)
- Delp 1990–based iliopsoas and rectus femoris moment arms (Lambrecht 2009) agree with the Kumazaki cadaver measurements, qualitatively only. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)

### Inferences
- None beyond the above.

### Gaps
- I did not retrieve curves for gait2392, Arnold 2010, Rajagopal 2016, Lai-Arnold 2017, Catelli 2019, LLLM or TLEM 2. The best route is to compute them directly in OpenSim, which avoids citation risk.
- I did not verify how each model wraps the iliopsoas (via points on the pelvic brim versus wrapping surfaces over the femoral head).

## Constant in extension, rising in flexion? Sample sizes and variability

### Takeaway
The best available evidence (Kumazaki) supports a moment arm near the femoral-head radius (about 23 mm) from 0° up to a segment-specific angle of 10–60°, then increasing. There are no direct measurements in hip extension.

### Cited Findings
- Kumazaki: n = 10, elderly (about 80 years); SD 1.9 mm at 0°. — [PMC11250012](https://pmc.ncbi.nlm.nih.gov/articles/PMC11250012)
- Blemker & Delp: n = 1 young female; the variability reported is between fibres, not between subjects. — [Blemker & Delp 2005](https://swap.stanford.edu/was/20151211033644mp_/http://nmbl.stanford.edu/publications/pdf/Blemker2005b.pdf)
- A 2024–25 visualisation review of moment-arm datasets found few hip studies with relevant data. The parts I could read did not mention iliacus or psoas. — [Muscle Moment Arm–Joint Angle Relations … (bioRxiv)](https://www.biorxiv.org/content/10.1101/2024.06.22.600198.full.pdf)

### Inferences
- A flat profile in extension is plausible because the tendon wraps the femoral head and pubic eminence. Extrapolating to −20° remains unvalidated.

### Gaps
- No between-subject variability data for young adults.
- I could not open the review's appendices (dataset catalogue).
