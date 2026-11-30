# rf_wrap — rectus femoris hip wrap (GPK_v4_016 -> GPK_v4_017)

Set up 2026-10-26 after Hans's question whether the rectus needs a wrap object for hip JCF.

## Model change (make_017.py)
- New `RF_at_femhead_<s>` WrapCylinder on femur_<s>: centred on the hip joint centre, axis mediolateral,
  r = 35 mm (~24 mm head + ~11 mm capsule/iliopsoas tendon), length 60 mm, quadrant +x (anterior only).
- `recfem_<s>` PathWrap on it, range 1-2 (AIIS -> patella), hybrid.
- GPK's own `Flex_at_femhead_<s>` (r 24 mm, 5 mm posterior, used by NO muscle) left as is: attaching recfem to it
  changes nothing in gait (only engages below ~-25 deg hip extension).
- Removed the duplicate `Flex_at_femhead_r` that sat in femur_l's wrap set.
- Applied to GPK_v4_017.osim (generic) and the K2L handsfield scaled models (+ _condylesfree for JRA).

## Test: K2L Gehen_01, gpkv4_handsfield_pct05 settings (handsfield scaled, percent_05 reserves)
Run in the cloud with OpenSim 4.6 (pip), bioscout's setup_SO / setup_JRA_SO repointed.
016 rerun reproduces bioscout's SO (recfem peak 608 vs 610 N).
RF contribution = JRA(all SO forces) - JRA(recfem_l = 0), projected on the total JCF. Knee = tibial_plat_weld_l.

## Results (r = 35 mm, rerun 2026-10-26)
- First try r = 30 mm wrapped only ~7 deg of arc (looked unwrapped); r 35 mm wraps ~15 deg in hip extension.
  Radius sweep (hip < -10 deg): 30 mm -> MA 27-29 mm, 35 -> 32-34, 40 -> 37-39, 45 -> 42-44.
- Hip MA: unchanged above ~-5 deg flexion; late stance 21 -> 33 mm at peak extension (-19 deg).
- RF force and contribution: unchanged (peak 0.69 BW; contribution peak hip 0.77 / knee 0.74 BW).
- Stance peak JCF: hip 5.00 -> 4.54 BW, knee 4.04 -> 3.78 BW (the 6.45 s single-frame spike shrinks);
  pre-swing mean (6.35-6.55 s) hip 3.13 -> 3.09, knee 2.52 -> 2.56 BW.
- The r 30 mm run had a one-frame 2.8 BW RF spike at 6.457 s that is gone at 35 mm: it was a saturated-frame
  SO artefact (7 muscles at activation >= 0.99), not an effect of the wrap.
