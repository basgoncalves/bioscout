"""Moment arms only, GPK_v4_016 vs GPK_v4_017 (RF_at_femhead hip wrap on recfem + sartorius), K2L left leg.

    cd tests/muscle_sensitivity/_results/4_rf_wrap/_stage
    python ../../../../../code/muscle_sensitivity/rf_wrap/fig7_moment_arms.py

Rows: rectus femoris, sartorius. Columns: hip flexion moment arm over K2L Gehen_01 (left stance shaded),
hip flexion moment arm vs hip flexion angle (sweep, other DOFs 0), knee moment arm over Gehen_01.
Writes fig7_moment_arms_016_vs_017.png + moment_arms_016_vs_017.csv into the results folder (..).
"""
import os
import numpy as np
import pandas as pd
import opensim as osim
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

osim.Logger.setLevelString("off")
HERE = os.path.abspath(".")
OUT = os.path.dirname(HERE) if os.path.basename(HERE) == "_stage" else HERE
M016 = "gpkv4_handsfield_scaled.osim"
M017 = next(p for p in ("gpkv4_017_handsfield_scaled.osim", "../models/gpkv4_017_handsfield_scaled.osim")
            if os.path.exists(p))
MODELS = {"016": (M016, "GPK_v4_016", "0.25", "--"), "017": (M017, "GPK_v4_017 (RF hip wrap, r 35 mm)", "#2f6b43", "-")}
MUSCLES = {"recfem_l": "Rectus femoris", "sart_l": "Sartorius"}
STANCE = (5.833, 6.542)


def sto(p):
    L = open(p).read().splitlines()
    i = [k for k, l in enumerate(L) if l.strip().lower() == "endheader"][0]
    return pd.read_csv(p, sep=r"\s+", skiprows=i + 1)


ik = sto("joint_angles.mot")
rows = []
for tag, (mf, lab, col, ls) in MODELS.items():
    m = osim.Model(mf)
    s = m.initSystem()
    cs = m.getCoordinateSet()
    hip, knee = cs.get("hip_flexion_l"), cs.get("knee_angle_l")
    # gait trial
    for _, r in ik.iterrows():
        for c in ik.columns:
            if c != "time" and cs.contains(c):
                k = cs.get(c)
                if not k.getLocked(s):
                    k.setValue(s, np.deg2rad(r[c]) if k.getMotionType() == 1 else r[c], False)
        m.realizePosition(s)
        for mu in MUSCLES:
            M = m.getMuscles().get(mu)
            rows.append(dict(model=tag, kind="gait", x=r.time, hip_angle=r["hip_flexion_l"], muscle=mu,
                             hip_ma_mm=M.computeMomentArm(s, hip) * 1000,
                             knee_ma_mm=M.computeMomentArm(s, knee) * 1000))
    # hip flexion sweep, everything else at 0
    for i in range(cs.getSize()):
        k = cs.get(i)
        if not k.getLocked(s):
            k.setValue(s, 0.0, False)
    for a in range(-30, 61):
        hip.setValue(s, np.deg2rad(a), False)
        m.realizePosition(s)
        for mu in MUSCLES:
            M = m.getMuscles().get(mu)
            rows.append(dict(model=tag, kind="sweep", x=a, hip_angle=a, muscle=mu,
                             hip_ma_mm=M.computeMomentArm(s, hip) * 1000,
                             knee_ma_mm=M.computeMomentArm(s, knee) * 1000))
d = pd.DataFrame(rows)
d.to_csv(os.path.join(OUT, "moment_arms_016_vs_017.csv"), index=False)

fig, ax = plt.subplots(2, 3, figsize=(15, 7.5), sharey="col")
for r_, (mu, name) in enumerate(MUSCLES.items()):
    for tag, (mf, lab, col, ls) in MODELS.items():
        g = d[(d.model == tag) & (d.muscle == mu) & (d.kind == "gait")]
        w = d[(d.model == tag) & (d.muscle == mu) & (d.kind == "sweep")]
        lw = 2.2 if tag == "017" else 1.6
        ax[r_, 0].plot(g.x, g.hip_ma_mm, color=col, ls=ls, lw=lw, label=lab)
        ax[r_, 1].plot(w.x, w.hip_ma_mm, color=col, ls=ls, lw=lw, label=lab)
        ax[r_, 2].plot(g.x, g.knee_ma_mm, color=col, ls=ls, lw=lw, label=lab)
    # where the hip is extended (wrap can engage) on the gait panels
    g = d[(d.model == "016") & (d.muscle == mu) & (d.kind == "gait")]
    ext = g.hip_angle.values < -5
    for c in (0, 2):
        a = ax[r_, c]
        a.axvspan(*STANCE, color="0.3", alpha=0.06, lw=0)
        a.fill_between(g.x, 0, 1, where=ext, transform=a.get_xaxis_transform(), color="#2f6b43", alpha=0.07, lw=0)
    ax[r_, 0].set_ylabel(f"{name}\nmoment arm (mm)")
    ax[r_, 1].axvspan(-30, -5, color="#2f6b43", alpha=0.07, lw=0)
    for a in ax[r_]:
        a.axhline(0, color="0.8", lw=0.6)
        a.spines[["top", "right"]].set_visible(False)
ax[0, 0].set_title("hip flexion moment arm - Gehen_01")
ax[0, 1].set_title("hip flexion moment arm vs hip angle (sweep)")
ax[0, 2].set_title("knee extension (+) moment arm - Gehen_01")
for c, xl in enumerate(("time (s)", "hip flexion (deg)", "time (s)")):
    ax[1, c].set_xlabel(xl)
h, l = ax[0, 0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=2, frameon=False, fontsize=10, bbox_to_anchor=(0.5, -0.01))
fig.text(0.5, -0.045, "grey = left stance; green band = hip extended < -5 deg (where the RF_at_femhead wrap can engage); "
         "K2L left leg, gpkv4_handsfield scaled", ha="center", fontsize=8.5, color="0.4")
fig.suptitle("K2L - rectus femoris and sartorius moment arms, GPK_v4_016 vs GPK_v4_017", fontsize=13)
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig(os.path.join(OUT, "fig7_moment_arms_016_vs_017.png"), dpi=170, bbox_inches="tight", pad_inches=0.15)
s = d[d.kind == "gait"].assign(ext=lambda x: x.hip_angle < -5)
print(s.groupby(["muscle", "ext", "model"]).hip_ma_mm.mean().round(1).unstack("model"))
