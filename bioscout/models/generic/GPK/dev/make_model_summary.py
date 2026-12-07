"""model_summary.png -- the GPK development models compared on the hip (and knee) contact force vs the implant.

    python make_model_summary.py [--charite-data C:/Users/Basilio/ucloud/Charite_Data]

Reads results that are already on disk (static optimisation -> joint reaction); runs nothing. Reserves: 1 N m in the
Charite sessions, 50 N m in OrthoLoad H1 (its session.yaml has no so_actuators: setupFiles/actuators_so.xml).
  a/b  hip contact force over the trial window, every model + in vivo: H2R (Charite example, mean of Gehen_01/02)
       and OrthoLoad H1 (Walking_01)
  c/d  RMSE vs in vivo and the peak, per model, for those two participants
  e    the Charite participants (ucloud Charite_Data, OpenSim iterations, good walking trials): RMSE at the
       instrumented joint, mean +/- SD over participants
Plain numpy + matplotlib + pyyaml.
"""
import argparse
import glob
import os
import re

import numpy as np
import yaml
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
EX = os.path.join(REPO, "example_data")

# model -> (label, family colour); the order of the figure
MODELS = [
    ("016", "016", "#7f8c8d"), ("017", "017", "#34495e"), ("018", "018", "#1f4fbf"),
    ("019a", "019a teres", "#ffb74d"), ("019b", "019b iliofem sup", "#ff8f00"), ("019c", "019c ischiofem", "#e65100"),
    ("019d", "019d 2 lig", "#bcaaa4"), ("019e", "019e 3 lig", "#8d6e63"), ("019f_k3", "019f 4 lig 3x", "#4e342e"),
    ("019f_k0p5", "019f 0.5x", "#d1c4e9"), ("019f_k1", "019f 1x", "#9575cd"), ("019f_k2", "019f 2x", "#673ab7"), ("019f_k5", "019f 5x", "#311b92"),
    ("019f_k1_adductors_mvc_0", "019f 1x no add.", "#f48fb1"),
    ("020", "020", "#80deea"), ("020b", "020b", "#26c6da"), ("020c", "020c", "#00838f"),
    ("021", "021 no lig", "#fff176"), ("021_pm05", "021 pm 0.5", "#fdd835"), ("021_pm1", "021 pm 1", "#f9a825"), ("021_pm2", "021 pm 2", "#b8860b"),
]
ALIAS = {"019f": "019f_k3", "017_res_1Nm": "017", "018_res_1Nm": "018"}        # iteration name (after gpk_v4_) -> model


def sto(path):
    with open(path) as f:
        lines = f.read().split("\n")
    i = next(k for k, l in enumerate(lines) if l.strip().lower() == "endheader")
    cols = lines[i + 1].split("\t")
    data = np.array([[float(x) for x in l.split()] for l in lines[i + 2:] if l.strip()])
    return cols, data


def jcf(trial_dir, joint, side):
    """(time, |F| N) of the joint's contact force from the trial's SO joint reaction, or None."""
    for name in ("jra_so.sto", "Analyse_JRA_ReactionLoads_SO.sto"):
        p = os.path.join(trial_dir, "joint_contact_forces", name)
        if os.path.isfile(p):
            break
    else:
        return None
    cols, d = sto(p)
    pat = {"hip": rf"^hip_{side}_on_femur_{side}_in_femur_{side}_f[xyz]$",
           "knee": rf"^(Lerner_knee_{side}_on_sagittal_articulation_frame_{side}_in_sagittal_articulation_frame_{side}|walker_knee_{side}_on_tibia_{side}_in_tibia_{side})_f[xyz]$"}[joint]
    ix = [k for k, c in enumerate(cols) if re.match(pat, c)][:3]
    if len(ix) < 3:
        return None
    return d[:, 0], np.linalg.norm(d[:, ix], axis=1)


def invivo(ses, trial):
    p = os.path.join(ses, "2_experimental", trial, "invivo_jcf.mot")
    if not os.path.isfile(p):
        return None
    cols, d = sto(p)
    k = next((i for i, c in enumerate(cols) if c.endswith("_measured_f")), None)
    return (d[:, 0], d[:, k]) if k is not None else None


def session_runs(ses, trials=None, joint=None, only_opensim=False):
    """{model: [dict(t, y, iv) per trial]} in BW over the model's own time window (in vivo interpolated onto it)."""
    cfg = __import__('bioscout.session.steps', fromlist=['flat_iterations']).flat_iterations(yaml.safe_load(open(os.path.join(ses, "session.yaml"), encoding="utf-8")) or {})
    bw = float(cfg["body_mass"]) * 9.81
    side = str(cfg.get("instrumented_side") or cfg.get("measured_side") or cfg.get("implanted_side") or "r").lower()[:1]
    joint = joint or ("knee" if "knee" in str(cfg.get("instrumented_joint", "")).lower() else "hip")
    out = {}
    for it_dir in sorted(glob.glob(os.path.join(ses, "3_iterations", "gpk_v4_*"))):
        it = os.path.basename(it_dir)[len("gpk_v4_"):]
        icfg = (cfg.get("iterations") or {}).get(os.path.basename(it_dir)) or {}
        if it.endswith("_pyosim") or str(icfg.get("engine", "")).lower() == "pyosim":
            if only_opensim:
                continue
            continue                                           # this figure: OpenSim iterations only
        model = ALIAS.get(it, it)
        for tr in (trials or sorted(os.listdir(it_dir))):
            r = jcf(os.path.join(it_dir, tr), joint, side)
            iv = invivo(ses, tr)
            if r is None or iv is None:
                continue
            t, y = r
            ok = (t >= iv[0][0]) & (t <= iv[0][-1])
            if ok.sum() < 5:
                continue
            out.setdefault(model, []).append(dict(t=t[ok], y=y[ok] / bw, iv=np.interp(t[ok], iv[0], iv[1]) / bw, trial=tr))
    return out, joint, side


def pct(run, key, n=101):
    x = np.linspace(0, 1, len(run["t"]))
    return np.interp(np.linspace(0, 1, n), x, run[key])


def stats(runs):
    """mean over the trials: (rmse, peak, in vivo peak, n)."""
    rm = [float(np.sqrt(np.mean((r["y"] - r["iv"]) ** 2))) for r in runs]
    return float(np.mean(rm)), float(np.mean([r["y"].max() for r in runs])), float(np.mean([r["iv"].max() for r in runs])), len(runs)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--charite-data", default=os.path.join(os.path.expanduser("~"), "ucloud", "Charite_Data"))
    ap.add_argument("--out", default=os.path.join(HERE, "model_summary.png"))
    a = ap.parse_args()
    two = [("H2R (Charité example) · right hip · Gehen_01–02 · 1 N·m reserves", os.path.join(EX, "charite", "simulations", "H2R", "11_08_15"), ["Gehen_01", "Gehen_02"]),
           ("OrthoLoad H1 · left hip · Walking_01 · 50 N·m reserves", os.path.join(EX, "orthoload", "simulations", "H1_orthoload", "11_05_06"), ["Walking_01"])]
    col = {m: c for m, _, c in MODELS}
    lab = {m: l for m, l, _ in MODELS}
    fig = plt.figure(figsize=(17, 19))
    gs = fig.add_gridspec(4, 2, height_ratios=[1.25, 0.8, 0.8, 0.9], hspace=0.62, wspace=0.14)
    for c, (title, ses, trials) in enumerate(two):
        runs, joint, side = session_runs(ses, trials)
        order = [m for m, _, _ in MODELS if m in runs]
        ax = fig.add_subplot(gs[0, c])
        x = np.linspace(0, 100, 101)
        for m in order:
            ax.plot(x, np.mean([pct(r, "y") for r in runs[m]], axis=0), color=col[m], lw=1.8, label=lab[m])
        if order:
            ax.plot(x, np.mean([pct(r, "iv") for r in runs[order[0]]], axis=0), "k--", lw=2.4, label="in vivo")
        ax.set_title(f"{'ab'[c]}  {title}: hip contact force", loc="left", fontsize=12, fontweight="bold")
        ax.set_xlabel("% of trial window"); ax.set_ylabel("BW"); ax.grid(alpha=0.3); ax.set_xlim(0, 100)
        ax.legend(fontsize=7.5, ncol=3, loc="upper left", frameon=False)
        st = {m: stats(runs[m]) for m in order}
        for r, (k, ylab, ref) in enumerate(((0, "RMSE vs in vivo (BW)", None), (1, "peak hip force (BW)", 2))):
            ax = fig.add_subplot(gs[1 + r, c])
            v = [st[m][k] for m in order]
            ax.bar(range(len(order)), v, color=[col[m] for m in order], edgecolor="0.3", lw=0.4)
            for i, y in enumerate(v):
                ax.text(i, y, f"{y:.2f}", ha="center", va="bottom", fontsize=7)
            if ref is not None and order:
                iv = st[order[0]][ref]
                ax.axhline(iv, color="k", ls="--", lw=1.5); ax.text(len(order) - 0.5, iv, f" in vivo {iv:.2f}", va="bottom", ha="right", fontsize=8)
            ax.set_xticks(range(len(order))); ax.set_xticklabels([lab[m] for m in order], rotation=55, ha="right", fontsize=8)
            ax.set_ylabel(ylab); ax.grid(axis="y", alpha=0.3); ax.set_axisbelow(True)
            ax.set_title(f"{'cd'[c] if r == 0 else 'ef'[c]}  {title.split(' · ')[0]}: {ylab.split(' (')[0]}", loc="left", fontsize=11, fontweight="bold")
    # ---- the Charite participants
    ax = fig.add_subplot(gs[3, :])
    per = {"hip": {}, "knee": {}}
    for ses in sorted(glob.glob(os.path.join(a.charite_data, "simulations", "*", "*"))):
        if not os.path.isfile(os.path.join(ses, "session.yaml")):
            continue
        runs, joint, side = session_runs(ses)
        subj = os.path.basename(os.path.dirname(ses))
        for m, rr in runs.items():
            per[joint].setdefault(m, {})[subj] = stats(rr)[0]
    order = [m for m, _, _ in MODELS if m in per["hip"] or m in per["knee"]]
    w = 0.38
    for k, (joint, hatch) in enumerate((("hip", ""), ("knee", "//"))):
        xs, mu, sd, n = [], [], [], []
        for i, m in enumerate(order):
            v = list(per[joint].get(m, {}).values())
            if not v:
                continue
            xs.append(i + (k - 0.5) * w); mu.append(np.mean(v)); sd.append(np.std(v, ddof=1) if len(v) > 1 else 0); n.append(len(v))
        ax.bar(xs, mu, w, yerr=sd, color=[col[order[int(round(x - (k - 0.5) * w))]] for x in xs], edgecolor="0.2", lw=0.5, hatch=hatch, capsize=3,
               label=f"{joint} patients ({'plain' if not hatch else 'hatched'})")
        for x, y, s, nn in zip(xs, mu, sd, n):
            ax.text(x, y + s, f"{y:.2f}\nn={nn}", ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(range(len(order))); ax.set_xticklabels([lab[m] for m in order], fontsize=9)
    ax.set_ylim(0, ax.get_ylim()[1] * 1.22)
    ax.set_ylabel("RMSE vs in vivo (BW)"); ax.grid(axis="y", alpha=0.3); ax.set_axisbelow(True); ax.legend(frameon=False, fontsize=9, loc="upper right", ncol=2)
    ax.set_title("g  Charité participants (OpenSim, good walking trials): RMSE at the instrumented joint, mean ± SD over participants (n = participants)",
                 loc="left", fontsize=11, fontweight="bold")
    fig.suptitle("GPK development models vs the instrumented implants · static optimisation, OpenSim iterations", fontsize=14, y=0.905)
    fig.text(0.125, 0.085, "Built by dev/make_model_summary.py from the results on disk. 019a–f: ligaments at 3× stiffness; 020 / 020b / 020c: 1×. "
             "Reserves: Charité 1 N·m, OrthoLoad H1 50 N·m. Charité 016 mixes two reserve sets (50 N·m in H2R, H3L, H4L, K2L, K4R, K5R).", fontsize=8, color="0.3")
    fig.savefig(a.out, dpi=130, bbox_inches="tight")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
