"""joint_contact_forces/jra_compare.png -- every solver's joint contact force on one figure.

One row per joint and leg (hip / knee / ankle, right then left), |JCF| in body
weights, in the vertical task layout (poses + vGRF on top). Colour = leg (red
right, blue left, as the vGRF); line style = solver; the in-vivo implant force
(when the trial has invivo_jcf.mot) in black on its joint.

    SO solid · Moco dashed · CEINMS dotted · mew dash-dot · CMC dash-dot-dot

Sources: joint_contact_forces/jra_<so|ceinms|moco|cmc>.sto and
muscle_forces/mew/JRA_ReactionLoads.sto. Redrawn after every JRA (Analyse.
plot_jra_comparison, mew); by hand:

    python -m bioscout.plot.jra_compare <trial folder>
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np

METHODS = ("so", "ceinms", "moco", "mew", "cmc")
LS = {"so": "-", "moco": "--", "ceinms": ":", "mew": "-.", "cmc": (0, (6, 2, 1, 2, 1, 2))}
LABEL = {"so": "SO", "ceinms": "CEINMS", "moco": "Moco", "mew": "mew", "cmc": "CMC"}
JOINTS = {
    "hip": lambda s: rf"^hip_{s}_on_femur_{s}_in_femur_{s}_f[xyz]$",
    "knee": lambda s: rf"^(tibial_plat_weld|walker_knee|knee|Lerner_knee)_{s}_on_.*_f[xyz]$",
    "ankle": lambda s: rf"^ankle_{s}_on_talus_{s}_in_talus_{s}_f[xyz]$",
}
EDGE = 3          # frames dropped at each end (spline-differentiated kinematics blow up there)


def _files(trial):
    from bioscout.simulate import jra_files as jf
    from bioscout.simulate import mf_files as mf
    J = os.path.join(trial, jf.DIR)
    out = {}
    for m in METHODS:
        p = (os.path.join(mf.pick(os.path.join(trial, mf.method_dir("mew"))), "JRA_ReactionLoads.sto")
             if m == "mew" else jf.pick(os.path.join(J, jf.output(m))))
        if os.path.isfile(p):
            out[m] = p
    return out


def _mags(path):
    """{(joint, side): (t, |F| N)} from a JRA .sto."""
    from bioscout.plot.task_figure import read_sto
    d, _ = read_sto(path)
    t = d["time"].to_numpy(float)
    out = {}
    for s in "rl":
        for j, rx in JOINTS.items():
            cols = [c for c in d.columns if re.match(rx(s), c)]
            cols.sort(key=lambda c: c[-2:])
            if len(cols) >= 3:
                out[(j, s)] = (t, np.linalg.norm(d[cols[:3]].to_numpy(float), axis=1))
    return out


def _session(trial):
    it = os.path.dirname(trial)
    return os.path.dirname(os.path.dirname(it))


def jra_compare(trial, log=print):
    """Draw joint_contact_forces/jra_compare.png for ``trial``. Returns its path, or
    None when fewer than two solvers have a JRA."""
    import matplotlib.pyplot as plt
    from bioscout.plot.task_figure import TaskStrip, SIDE_COLOR
    from bioscout.simulate import jra_files as jf
    trial = os.path.abspath(str(trial))
    files = _files(trial)
    if len(files) < 2:
        return None
    ses = _session(trial)
    mass, side_meas = None, "r"
    try:
        import yaml
        with open(os.path.join(ses, "session.yaml"), encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh) or {}
        mass = float(cfg.get("body_mass") or 0) or None
        side_meas = str((cfg.get("instrumented_side") or cfg.get("measured_side")) or cfg.get("implanted_side") or "r").lower()[:1]
    except Exception:                                            # noqa: BLE001
        pass
    bw = mass * 9.81 if mass else 1.0
    unit = "BW" if mass else "N"
    data = {m: _mags(p) for m, p in files.items()}
    meas = {}
    iv = os.path.join(ses, "2_experimental", os.path.basename(trial), "invivo_jcf.mot")
    if os.path.isfile(iv):
        try:
            from bioscout.core.jcf_contributions import load_measured_jcf
            meas = load_measured_jcf(iv, side=side_meas)
        except Exception:                                        # noqa: BLE001
            meas = {}
    strip = TaskStrip(trial, log=None)
    rows = []
    for s in "rl":
        for j in JOINTS:
            have = [m for m in METHODS if (j, s) in data.get(m, {})]
            if not have:
                continue
            mv = meas.get(f"{j}_{s}")

            def draw(a, j=j, s=s, have=have, mv=mv):
                for m in have:
                    t, y = data[m][(j, s)]
                    k = slice(EDGE, -EDGE) if len(t) > 2 * EDGE + 2 else slice(None)
                    a.plot(t[k], y[k] / bw, color=SIDE_COLOR[s], ls=LS[m], lw=1.6)
                if mv is not None:
                    a.plot(mv[0], mv[1] / bw, color="k", lw=2.0, zorder=5)
                a.set_ylim(0, None)
            peaks = []
            for m in have:
                t, y = data[m][(j, s)]
                yy = y[EDGE:-EDGE] if len(y) > 2 * EDGE + 2 else y
                peaks.append(f"{LABEL[m]} {np.nanmax(yy) / bw:.2f}")
            if mv is not None:
                peaks.append(f"in vivo {np.nanmax(mv[1]) / bw:.2f}")
            rows.append(dict(draw=draw, ylabel=unit, title=f"{j}_{s}   peak ({unit}): " + " · ".join(peaks)))
    # legend: row 1 the implant, row 2 the solvers (SO first)
    h = [plt.Line2D([], [], color="0.35", ls=LS[m], lw=1.6, label=LABEL[m]) for m in METHODS if m in data]
    if meas:
        h = [[plt.Line2D([], [], color="k", lw=2.0, label="in vivo (implant)")], h]
    out = os.path.join(trial, jf.DIR, jf.figure("compare"))
    p = strip.figure(rows, out, legend=h)
    if log:
        log(f"[JRA - compare] done -> figure -> {os.path.basename(str(p))}")
    return str(p)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("trial", nargs="+")
    a = ap.parse_args(argv)
    import matplotlib
    matplotlib.use("Agg")
    for t in a.trial:
        print(jra_compare(t) or f"{t}: fewer than two solvers with a JRA")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
