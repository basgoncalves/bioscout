"""JCF muscle contributions of ONE OpenSim trial, computed twice: by OpenSim and by pyosim.

Everything upstream (scale, IK, ID, muscle analysis, SO, the trial's own JRA) stays as OpenSim produced it;
only the engine of the contribution decomposition changes (user setting ``contributions_engine`` /
BIOSCOUT_CONTRIB_ENGINE):

    1. pyosim   -> joint_contact_forces/contributions/so_pyosim.sto + so_pyosim.png
    2. opensim  -> joint_contact_forces/contributions/so.sto        + so.png      (the trial's own files)
    3. both     -> contributions/so_engines.png (the two stacked |JCF| figures next to each other: OpenSim left, pyosim right)
                   contributions/so_engines.csv (per joint x group: mean and peak in each engine, RMS and max difference)

Run in the bioscout environment (OpenSim installed):

    python -m bioscout.devtools.contrib_engines <...>/<session>/3_iterations/<iteration>/<trial> [--jobs 8]

The pyosim run goes first and is renamed, so the trial ends with OpenSim's contributions in so.sto.
Analysis only: nothing here feeds one engine's result into the other's step.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys

os.environ.setdefault("BIOSCOUT_OPEN_LOG", "0")
os.environ.setdefault("BIOSCOUT_LIVE", "0")


def _run(trial_dir, engine, n_jobs):
    """Contributions (SO forces) of the trial with one engine -> (sto path, png path)."""
    os.environ["BIOSCOUT_CONTRIB_ENGINE"] = engine
    import bioscout as bs
    it_dir = os.path.dirname(trial_dir)
    ses = os.path.dirname(os.path.dirname(it_dir))
    it = bs.Session(ses).iteration(os.path.basename(it_dir))
    t = it.trial(os.path.basename(trial_dir))
    import time
    from bioscout.devtools.bench import _clean_path
    d = os.path.join(trial_dir, "joint_contact_forces", "contributions")
    sto, t0 = os.path.join(d, "so.sto"), time.time()
    with _clean_path():                     # the OpenSim runs go to a process pool: as devtools/bench.py does
        out = t.run_jra_contributions(forces_type="so", replace=True, n_jobs=n_jobs)
    # run_jra_contributions logs an error and carries on: a failed run leaves the OLD so.sto in place
    # (2026-12-02: the OpenSim pool ran out of memory and the pyosim file was compared with itself)
    if "so" not in (out or {}) or not os.path.isfile(sto) or os.path.getmtime(sto) < t0 - 2:
        sys.exit(f"[contrib engines] the {engine} contributions FAILED (see the [Error] line above): so.sto was not rewritten, "
                 f"nothing compared. Out of memory in the process pool -> fewer parallel runs: --jobs 2")
    return sto, os.path.join(d, "so.png"), t


def compare(sto_opensim, sto_pyosim, out_png, out_csv, log=print):
    """Per joint x stack group: both engines' along-|JCF| curves, their difference; figure + csv. -> DataFrame."""
    import numpy as np
    import pandas as pd
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from bioscout.core.jcf_contributions import read_contributions, stack_group, STACK_ORDER

    def wide(path):
        df, bw = read_contributions(path)
        df = df.assign(g=df.source.map(stack_group))
        w = df.groupby(["time", "joint", "g"])["along_total"].sum().unstack(["joint", "g"]).sort_index()
        tot = df.drop_duplicates(["time", "joint"]).pivot(index="time", columns="joint", values="total_mag").sort_index()
        return w, tot, bw

    wo, to, bw = wide(sto_opensim)
    wp, tp, bw2 = wide(sto_pyosim)
    bw = bw or bw2
    s, unit = (1.0 / bw, "BW") if bw else (1.0, "N")
    t = wo.index.to_numpy(float)
    x = 100 * (t - t[0]) / max(t[-1] - t[0], 1e-12)
    on_t = lambda w, c: (np.interp(t, w.index.to_numpy(float), w[c].to_numpy(float)) if c in w.columns else np.zeros_like(t))   # noqa: E731
    joints = sorted(set(wo.columns.get_level_values(0)) | set(wp.columns.get_level_values(0)))
    rows = []
    # the two engines' stacked |JCF| figures next to each other (as contributions/so.png): one row per joint,
    # OpenSim left, pyosim right, same y axis per row, same colours and stack order
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    from bioscout.core.jcf_contributions import _stack_colors
    col = _stack_colors(os.path.dirname(os.path.abspath(out_png)))
    hatch = {"Reserve actuators": "///"}
    fig, axes = plt.subplots(len(joints), 2, figsize=(12, 3.0 * len(joints) + 1.4), squeeze=False, sharex=True, sharey="row")
    used = []
    for r, j in enumerate(joints):
        groups = [g for g in STACK_ORDER if (j, g) in wo.columns or (j, g) in wp.columns]
        groups += sorted({g for (jj, g) in list(wo.columns) + list(wp.columns) if jj == j} - set(groups))
        yo_t, yp_t = on_t(to, j) * s, on_t(tp, j) * s
        rows.append(dict(joint=j, group="|JCF| total", opensim_mean=yo_t.mean(), pyosim_mean=yp_t.mean(), opensim_peak=yo_t.max(),
                         pyosim_peak=yp_t.max(), rms_diff=float(np.sqrt(np.mean((yp_t - yo_t) ** 2))), max_abs_diff=float(np.abs(yp_t - yo_t).max())))
        for c, (w, tot, name) in enumerate(((wo, yo_t, "OpenSim"), (wp, yp_t, "pyosim"))):
            a = axes[r][c]
            pos, neg = np.zeros_like(x), np.zeros_like(x)
            for g in groups:
                v = on_t(w, (j, g)) * s
                if not np.any(np.abs(v) > 0):
                    continue
                if g not in used:
                    used.append(g)
                p, n = np.clip(v, 0, None), np.clip(v, None, 0)
                kw = dict(color=col.get(g, "#999999"), lw=0, hatch=hatch.get(g), edgecolor="white" if g in hatch else None)
                a.fill_between(x, pos, pos + p, **kw)
                a.fill_between(x, neg, neg + n, **kw)
                pos, neg = pos + p, neg + n
            a.plot(x, tot, color="k", lw=1.2)
            a.axhline(0, color="0.4", lw=0.5)
            a.spines[["top", "right"]].set_visible(False)
            a.set_xlim(0, 100)
            a.tick_params(labelsize=8)
            if r == 0:
                a.set_title(f"{name} contributions", fontweight="bold", fontsize=11)
            if c == 0:
                a.set_ylabel(f"{j}  |JCF| ({unit})", fontsize=9)
        for g in groups:
            yo, yp = on_t(wo, (j, g)) * s, on_t(wp, (j, g)) * s
            pk = lambda y: float(y[np.abs(y).argmax()])                       # noqa: E731
            rows.append(dict(joint=j, group=g, opensim_mean=yo.mean(), pyosim_mean=yp.mean(), opensim_peak=pk(yo), pyosim_peak=pk(yp),
                             rms_diff=float(np.sqrt(np.mean((yp - yo) ** 2))), max_abs_diff=float(np.abs(yp - yo).max())))
    for ax in axes[-1]:
        ax.set_xlabel("% of trial window", fontsize=9)
    order = [g for g in STACK_ORDER if g in used] + [g for g in used if g not in STACK_ORDER]
    handles = [Patch(facecolor=col.get(g, "#999999"), hatch=hatch.get(g), edgecolor="white" if g in hatch else None, label=g) for g in order]
    handles.append(Line2D([0], [0], color="k", lw=1.2, label="|JCF| total"))
    fig.legend(handles=handles, loc="lower center", ncol=min(6, len(handles)), fontsize=8, frameon=False)
    fig.suptitle("JCF contributions on the same OpenSim results: OpenSim JointReaction per group (left) vs one pyosim pass (right)", fontsize=11)
    fig.tight_layout(rect=(0, 0.02 + 0.03 * ((len(handles) - 1) // 6 + 1), 1, 0.97))
    fig.savefig(out_png, dpi=140)
    plt.close(fig)
    out = pd.DataFrame(rows)
    out.to_csv(out_csv, index=False, float_format="%.4f")
    log(f"[contrib engines] unit {unit}; groups whose RMS difference is above 0.05 {unit}:")
    big = out[out.rms_diff > 0.05].sort_values("rms_diff", ascending=False)
    log(big.to_string(index=False, float_format=lambda v: f"{v:.3f}") if len(big) else "  none")
    log(f"[contrib engines] {out_png}\n[contrib engines] {out_csv}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bioscout.devtools.contrib_engines", description=__doc__.split("\n\n")[0])
    ap.add_argument("trial", help="trial folder: <session>/3_iterations/<iteration>/<trial>")
    ap.add_argument("--jobs", type=int, default=None, help="parallel OpenSim JointReaction runs (default: the contributions_jobs setting)")
    ap.add_argument("--pyosim-only", action="store_true", help="so.sto already holds OpenSim's contributions: redo only the pyosim pass (so.sto / so.png are put back)")
    ap.add_argument("--compare-only", action="store_true", help="so.sto and so_pyosim.sto exist: only redo the figure + csv")
    a = ap.parse_args(argv)
    trial = os.path.abspath(a.trial)
    d = os.path.join(trial, "joint_contact_forces", "contributions")
    sto_p, png_p = os.path.join(d, "so_pyosim.sto"), os.path.join(d, "so_pyosim.png")
    sto_o = os.path.join(d, "so.sto")
    if not a.compare_only:
        if not os.path.isfile(os.path.join(trial, "muscle_forces", "so", "StaticOptimization_force.sto")):
            sys.exit(f"no SO forces in {trial}: run the pipeline (so stage) first")
        keep = []
        if a.pyosim_only:                                   # the pyosim pass writes so.sto / so.png: set OpenSim's aside first
            for f in (sto_o, os.path.join(d, "so.png")):
                if os.path.isfile(f):
                    shutil.copyfile(f, f + ".opensim_keep"); keep.append(f)
            if sto_o not in keep:
                sys.exit(f"--pyosim-only: no {sto_o} to keep")
        sto, png, t = _run(trial, "pyosim", a.jobs)
        if str(getattr(t, "engine", "opensim")).lower() == "pyosim" or (hasattr(t, "_is_pyosim") and t._is_pyosim()):
            sys.exit("this is a pyosim iteration: the comparison is for OpenSim iterations")
        shutil.copyfile(sto, sto_p)
        if os.path.isfile(png):
            shutil.copyfile(png, png_p)
        print(f"[contrib engines] pyosim  -> {sto_p}")
        if a.pyosim_only:
            for f in keep:
                shutil.copyfile(f + ".opensim_keep", f)
                try:
                    os.remove(f + ".opensim_keep")
                except OSError:
                    pass
            print(f"[contrib engines] opensim -> {sto_o} (kept from the earlier run)")
        else:
            _run(trial, "opensim", a.jobs)
            print(f"[contrib engines] opensim -> {sto_o}")
    for f in (sto_o, sto_p):
        if not os.path.isfile(f):
            sys.exit(f"missing {f}")
    compare(sto_o, sto_p, os.path.join(d, "so_engines.png"), os.path.join(d, "so_engines.csv"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
