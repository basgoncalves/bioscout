#!/usr/bin/env python
"""4_rf_wrap on more subjects (2026-11-18): GPK_v4_016 (gpkv4_handsfield_pct05) vs 017
(gpkv4_handsfield_rfwrap = + RF_at_femhead on recfem/sart, r 35 mm), reserves 5 %.

    python code/muscle_sensitivity/rf_wrap/subjects.py [--subjects H2R H3L K2L]

-> muscle_sensitivity/_results/4_rf_wrap/subjects/
   rf_wrap_<subj>_<trial>.png : row 1 RF + sartorius hip-flexion moment arm (measured leg);
                                row 2 |JCF| hip / knee / ankle, 016 vs 017 (+ in vivo);
                                row 3-4 JCF contributions (along total) hip, 016 | 017
   rf_wrap_summary.csv        : peaks / RMSE vs implant, RF + sart moment arms, per subject
"""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

import sys as _sys; from pathlib import Path as _P; _sys.path.insert(0, str([p for p in _P(__file__).resolve().parents if p.name == "code"][0]))  # code/ (2026-11-18)
from shared import paths as _PATHS  # noqa: E402
TESTS = _PATHS.TESTS
sys.path.insert(0, str(_PATHS.CODE / "actuators_so"))
import plot as P                     # noqa: E402
import charite_tools as charite      # noqa: E402

OUT = TESTS / "muscle_sensitivity" / "_results" / "4_rf_wrap" / "subjects"
A16, A17 = "gpkv4_handsfield_pct05", "gpkv4_handsfield_rfwrap"
LAB = {A16: "GPK_v4_016 (no hip wrap)", A17: "GPK_v4_017 (RF hip wrap, r 35 mm)"}
COL = {A16: "0.35", A17: "#2ca02c"}
TRIAL = {"H2R": "Gehen_01", "H3L": "Gehen_03", "K2L": "Gehen_01"}
GROUPS = [("Non-muscle_(gravity+GRF+residuals)", "Intersegmental"), ("{S}_hip_abductors", "Gluteus med+min"),
          ("{S}_hip_adductors", "Adductors"), ("{S}_glut_max", "Gluteus maximus"), ("{S}_hip_flexors", "Iliopsoas"),
          ("{S}_hip_rotators", "Hip rotators"), ("{S}_hamstrings", "Hamstrings"), ("{S}_rectus_femoris", "Rectus femoris"),
          ("{S}_vasti", "Vasti"), ("{S}_gastrocnemius", "Gastrocnemius"), ("{S}_soleus", "Soleus"),
          ("{S}_other_muscles", "Other muscles"), ("R_other_leg", "Other leg (lumped)"), ("L_other_leg", "Other leg (lumped)"),
          ("Reserve_actuators", "Reserve actuators")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--subjects", nargs="+", default=["H2R", "H3L"])
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for s in a.subjects:
        sd = P.DATA / "simulations" / s / P.SUBJECTS[s]
        cfg = charite.session_config(sd)
        side = cfg["measured_side"]; S = side.upper(); t = TRIAL[s]
        bw = float(cfg["body_mass"]) * 9.81
        ij = cfg.get("instrumented_joint", "hip")
        if not (sd / "3_iterations" / A17 / t / "joint_contact_forces" / "output_so.sto").exists():
            print(f"[skip] {s}: no {A17} run"); continue
        err, _ = charite.score_session(sd, [t], [A16, A17], gate="per-model", solvers=("SO",), log=None)
        span = charite.stance_span(sd, t, side)
        M = None
        mf = sd / "2_experimental" / t / "invivo_jcf.mot"
        if mf.exists():
            M = charite.read_sto(mf)
        fig = plt.figure(figsize=(15, 13), layout="constrained")
        gs = fig.add_gridspec(4, 3, height_ratios=[0.8, 1, 1.1, 1.1])
        # row 1: moment arms
        mas = {}
        for j, mu in enumerate(("recfem", "sart")):
            ax = fig.add_subplot(gs[0, j])
            for arm in (A16, A17):
                d = charite.read_sto(sd / "3_iterations" / arm / t / "muscle_analysis" / f"_MuscleAnalysis_MomentArm_hip_flexion_{side}.sto")
                y = d[f"{mu}_{side}"].to_numpy() * 1000
                ax.plot(d["time"], y, color=COL[arm], lw=1.8, label=LAB[arm])
                mas[(mu, arm)] = (float(np.mean(y)), float(np.min(y)))
            if span:
                ax.axvspan(*span, color="0.94", zorder=0)
            ax.set_title(f"{mu}_{side} — hip flexion moment arm", fontsize=10); ax.set_ylabel("mm")
            ax.spines[["top", "right"]].set_visible(False)
        fig.add_subplot(gs[0, 2]).axis("off")
        h, l = ax.get_legend_handles_labels()
        fig.axes[-1].legend(h, l, loc="center", frameon=False, fontsize=10)
        # row 2: JCF
        J = {arm: charite.read_sto(sd / "3_iterations" / arm / t / "joint_contact_forces" / "output_so.sto") for arm in (A16, A17)}
        for j, jn in enumerate(("hip", "knee", "ankle")):
            ax = fig.add_subplot(gs[1, j])
            if span:
                ax.axvspan(*span, color="0.94", zorder=0)
            for arm in (A16, A17):
                c = P._jcf_cols(J[arm].columns, jn, side)
                ax.plot(J[arm]["time"], np.linalg.norm(J[arm][c].to_numpy(), axis=1) / bw, color=COL[arm], lw=1.6)
            if M is not None and jn == ij and f"{ij}_measured_f" in M:
                ax.plot(M["time"], M[f"{ij}_measured_f"] / bw, "--", color="#d62728", lw=1.8, label="in vivo")
                ax.legend(frameon=False, fontsize=8)
            ax.set_title(f"|{jn}_{side} JCF| (BW)", fontsize=10); ax.spines[["top", "right"]].set_visible(False)
        # rows 3-4: hip + knee contributions
        used = {}
        tops = {2: [], 3: []}                     # stacked totals per contribution row (y-limits)
        for r, jn in ((2, f"hip_{side}"), (3, f"knee_{side}")):
            for c_, arm in enumerate((A16, A17)):
                ax = fig.add_subplot(gs[r, c_])
                cf = sd / "3_iterations" / arm / t / "joint_contact_forces" / "contributions_so.sto"
                if not cf.exists():
                    ax.text(.5, .5, f"no contributions_so.sto yet\n(run.py --contrib --arms {arm})", ha="center",
                            va="center", transform=ax.transAxes, fontsize=9, color="0.4")
                    ax.set_title(f"{jn} contributions — {LAB[arm]}", fontsize=10); ax.axis("off")
                    continue
                d = charite.read_sto(cf)
                tt = d["time"].to_numpy(); pos = np.zeros(len(tt)); neg = np.zeros(len(tt))
                if span:
                    ax.axvspan(*span, color="0.95", zorder=0)
                for g, lab in GROUPS:
                    col = f"{jn}/{g.format(S=S)}/along"
                    if col not in d:
                        continue
                    v = d[col].to_numpy() / bw
                    if np.nanmax(np.abs(v)) < 1e-3:
                        continue
                    cc = P.STACK_COLORS.get(lab, "0.6"); hatch = "////" if lab == "Reserve actuators" else None
                    vp, vn = np.clip(v, 0, None), np.clip(v, None, 0)
                    ax.fill_between(tt, pos, pos + vp, color=cc, lw=0, hatch=hatch)
                    ax.fill_between(tt, neg, neg + vn, color=cc, lw=0, hatch=hatch)
                    pos += vp; neg += vn; used[lab] = (cc, hatch)
                tops[r].append(np.nanpercentile(pos, 99.5)); tops[r].append(-np.nanpercentile(-neg, 99.5))
                tc = f"{jn}/total_mag/along"
                if tc in d:
                    ax.plot(tt, d[tc] / bw, "k", lw=1.2)
                if M is not None and jn.startswith(ij):
                    ax.plot(M["time"], M[f"{ij}_measured_f"] / bw, "--", color="#d62728", lw=1.6)
                ax.set_title(f"{jn} contributions — {LAB[arm]}", fontsize=10)
                ax.axhline(0, color="0.4", lw=.5); ax.spines[["top", "right"]].set_visible(False)
                ax.set_xlim(tt[0], tt[-1])
        # same y-axis for 016 and 017 in each contribution row (2026-11-18), ignoring one-frame spikes:
        # limits from the 99.5th percentile of the stacked totals of both panels
        for r in (2, 3):
            axs = [x for x in fig.axes if x.get_subplotspec().rowspan.start == r and x.axison]
            if len(axs) == 2 and tops[r]:
                hi = max(tops[r]) * 1.12
                lo = min(min(tops[r]), 0) * 1.3 - 0.05 * hi
                for x in axs:
                    x.set_ylim(lo, hi)
        lg = fig.add_subplot(gs[2:, 2]); lg.axis("off")
        lg.legend(handles=[Patch(facecolor=v[0], hatch=v[1], label=k) for k, v in used.items()], loc="center",
                  frameon=False, fontsize=9, title="contribution along |JCF| (BW)")
        fig.suptitle(f"{s} {t} — RF/sartorius hip wrap: GPK_v4_016 vs 017 (Handsfield, reserves 5 %); grey = stance", fontsize=12)
        out = OUT / f"rf_wrap_{s}_{t}.png"
        fig.savefig(out, dpi=150); plt.close(fig)
        for arm in (A16, A17):
            e = err[err.iteration == arm]
            rows.append(dict(subject=s, trial=t, model="016" if arm == A16 else "017",
                             recfem_ma_mean_mm=round(mas[("recfem", arm)][0], 1), recfem_ma_min_mm=round(mas[("recfem", arm)][1], 1),
                             sart_ma_mean_mm=round(mas[("sart", arm)][0], 1), sart_ma_min_mm=round(mas[("sart", arm)][1], 1),
                             jcf_rmse_BW=round(float(e.rmse_BW.mean()), 3), peak_pred_BW=round(float(e.peak_pred_BW.mean()), 2),
                             peak_meas_BW=round(float(e.peak_meas_BW.mean()), 2), peak_err_pct=round(float(e.peak_err_pct.mean()), 1)))
        print("wrote", out)
    with open(OUT / "rf_wrap_summary.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
