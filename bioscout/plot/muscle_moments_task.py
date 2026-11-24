"""Muscle vs ID moments in the context of the task: poses, GRF and joint angles.

``muscle_forces/<method>/muscle_moments_<side>.png`` -- one figure per leg, and
``muscle_forces/muscle_moments_<method>.png`` (R + L, the summary), in the
vertical task layout of :mod:`bioscout.plot.task_figure` (poses and vGRF on
top), then one row per reserved coordinate of that leg:

    stacked muscle-group moments (force x moment arm, groups/colours as in
    contributions/so.png) + reserve (hatched), summing to the ID moment (black),
    in N·m, left axis; joint angle (grey dotted, right axis)
    title: RMSE(muscles, ID) and peak |reserve|, both in % of the ID moment's
    RANGE (the numbers in muscle_moments.csv); green < 5 %, orange < 10 %, red

Trial data only: the point is to see WHEN in the task each reserve works.

    python -m bioscout.plot.muscle_moments_task <trial folder> [--method so] [--sides r l]

Reserve = the solver's <dof>_reserve column (SO, Moco), else ID - sum of the
muscle moments (CEINMS, mew, CMC). muscle_forces/muscle_moments_compare.png
(:func:`compare`) overlays the muscle totals of every method.

Called after SO by ``Analyse.plot_muscle_moments`` (via
``bioscout.simulate.so_files.plot_muscle_moments``).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from bioscout.plot.task_figure import TaskStrip, read_sto

ORDER = ("hip_flexion", "hip_adduction", "hip_rotation", "knee_angle",
         "knee_adduction", "ankle_angle", "subtalar_angle", "mtp_angle")
FIG = "muscle_moments_{side}.png"

from bioscout.core.jcf_contributions import STACK_ORDER as _SO, _stack_colors
STACK_ORDER = [g for g in _SO if g not in ("Intersegmental", "Other leg (lumped)",
                                           "Reserve actuators")]
COL = _stack_colors()
HATCH = {"Reserve actuators": "///"}


class _LazyLegend(list):
    """Legend handles built when the figure asks for them (after the rows are
    drawn), so only groups that actually appear are listed."""
    def __init__(self, make):
        super().__init__()
        self._make = make

    def __iter__(self):
        if not len(self):
            self.extend(self._make())
        return super().__iter__()

    def __len__(self):
        return super().__len__() or len(self._make())


def _rmse_color(p):
    return "tab:green" if p < 5 else "darkorange" if p < 10 else "tab:red"


def _forces_file(trial, method):
    """The method's muscle-force file with ``<dof>_reserve`` columns in N·m, or None.
    Only SO: Moco's reserve columns are controls (x optimal force, 1000 on the
    unsolved leg), so for Moco the reserve is ID - muscles like for CEINMS."""
    from bioscout.simulate import mf_files as mf, so_files as sof
    pat = {"so": sof.FORCE}.get(method)
    if not pat:
        return None
    hits = mf.find(trial, method, pat)
    if not hits and method == "so":
        hits = mf.find(trial, method, "SO_" + sof.FORCE)
    return hits[0] if hits else None


def _moments_file(trial, method, col):
    from bioscout.simulate import mf_files as mf
    p = Path(mf.pick(str(Path(trial) / mf.moments(method, col))))
    return p if p.exists() else None


def _grouped_muscle_moments(trial, col, ts, method="so"):
    """{stack group: moment (N·m) on ``ts``} from
    muscle_forces/<method>/_MuscleMoments_<col>.sto (force x moment arm per muscle),
    grouped with the same groups/colours as contributions/so.png. None if absent."""
    from bioscout.core.jcf_contributions import stack_group
    f = _moments_file(trial, method, col)
    if f is None:
        return None
    mm, _ = read_sto(f)
    tm = mm["time"].to_numpy(float)
    out = {}
    for m in mm.columns:
        if m == "time":
            continue
        v = np.interp(ts, tm, mm[m].to_numpy(float))
        if not np.any(np.abs(v) > 1e-9):
            continue
        g = stack_group(m)
        out[g] = out.get(g, 0) + v
    return out


def _series(trial, method, sides=None):
    """Everything the figures and the table need, per side:
    {side: [dict(col, ts, mom, res, ang, groups), ...]} and the time base.
    reserve = the solver's ``<dof>_reserve`` column when it has one (SO, Moco),
    else ID - sum of the muscle moments (CEINMS, mew, CMC)."""
    trial = Path(trial)
    ff = _forces_file(trial, method)
    fr = read_sto(ff)[0] if ff else None
    idm, _ = read_sto(trial / "external_biomechanics" / "inverse_dynamics.sto")
    ik, deg = read_sto(trial / "external_biomechanics" / "joint_angles.mot")
    ti, tik = idm["time"].to_numpy(float), ik["time"].to_numpy(float)
    if fr is not None:
        ts = fr["time"].to_numpy(float)
    else:
        first = next((_moments_file(trial, method, f"{d}_{s}") for d in ORDER for s in "rl"
                      if _moments_file(trial, method, f"{d}_{s}")), None)
        if first is None:
            return {}, None
        ts = read_sto(first)[0]["time"].to_numpy(float)
    if sides is None:
        sides = sorted({s for d in ORDER for s in "rl"
                        if (fr is not None and f"{d}_{s}_reserve" in fr.columns)
                        or _moments_file(trial, method, f"{d}_{s}")}, key="rl".index)
    out = {}
    for sd in sides:
        rows = []
        for d in ORDER:
            col = f"{d}_{sd}"
            if f"{col}_moment" not in idm.columns:
                continue
            has_res = fr is not None and f"{col}_reserve" in fr.columns
            groups = _grouped_muscle_moments(trial, col, ts, method)
            if not has_res and not groups:
                continue
            mom = np.interp(ts, ti, idm[f"{col}_moment"].to_numpy(float))
            res = (fr[f"{col}_reserve"].to_numpy(float) if has_res
                   else mom - sum(groups.values()))
            ang = np.interp(ts, tik, ik[col].to_numpy(float)) if col in ik.columns else None
            if ang is not None and not deg:
                ang = np.degrees(ang)
            rows.append(dict(col=col, mom=mom, res=res, ang=ang, groups=groups))
        if rows:
            out[sd] = rows
    return out, ts


def moment_rows(trial, method):
    """RMSE / peak reserve per coordinate (% of the ID moment's range), the
    numbers in muscle_moments.csv."""
    S, _ = _series(trial, method)
    rows = []
    for sd in S:
        for r in S[sd]:
            rng = float(np.ptp(r["mom"])) or np.nan
            rmse = float(np.sqrt(np.mean(r["res"] ** 2)))
            pk = float(np.max(np.abs(r["res"])))
            rows.append(dict(coordinate=r["col"], id_range_Nm=round(rng, 2),
                             reserve_peak_Nm=round(pk, 2), rmse_Nm=round(rmse, 2),
                             rmse_pct_range=round(100 * rmse / rng, 1),
                             peak_pct_range=round(100 * pk / rng, 1)))
    return rows


def muscle_moments(trial, sides=None, out_dir=None, log=print, strip=None,
                   method="so", combined=False):
    """Muscle-group moments + reserve vs the ID moment for ``trial``'s ``method``.

    combined=False (default): one figure per leg, muscle_moments_<side>.png in
    ``out_dir`` (default muscle_forces/<method>/).
    combined=True: ONE figure with the right then the left leg's rows,
    muscle_forces/muscle_moments_<method>.png (the summary).
    Returns the list of figure paths."""
    import matplotlib.pyplot as plt
    from bioscout.simulate import mf_files as mf

    trial = Path(trial).resolve()
    if trial.name in ("static_optimisation",) or trial.parent.name == mf.DIR:
        trial = trial.parent.parent if trial.parent.name == mf.DIR else trial.parent
    S, ts = _series(trial, method, sides)
    if not S:
        return []
    strip = strip or TaskStrip(trial, t_range=(float(ts[0]), float(ts[-1])), log=log)
    lab = method.upper() if method in ("so", "cmc") else method.capitalize()
    if method == "ceinms":
        lab = "CEINMS"

    def build_rows(series, used):
        rows = []
        for r in series:
            mom, res, ang, groups, col = r["mom"], r["res"], r["ang"], r["groups"], r["col"]
            rng = float(np.ptp(mom)) or np.nan
            rmse_pct = 100 * float(np.sqrt(np.mean(res ** 2))) / rng
            peak_pct = 100 * float(np.max(np.abs(res))) / rng
            if groups:
                used.update(groups)
                used.add("Reserve actuators")
            else:
                used.add("__lines__")

            def draw(a, mom=mom, res=res, ang=ang, groups=groups):
                if groups:
                    pos = np.zeros_like(ts)
                    neg = np.zeros_like(ts)
                    stack = [(g, groups[g]) for g in STACK_ORDER if g in groups]
                    stack.append(("Reserve actuators", res))
                    for g, v in stack:
                        p, n = np.clip(v, 0, None), np.clip(v, None, 0)
                        kw = dict(color=COL[g], lw=0, hatch=HATCH.get(g),
                                  edgecolor="white" if g in HATCH else None, zorder=2)
                        a.fill_between(ts, pos, pos + p, **kw)
                        a.fill_between(ts, neg, neg + n, **kw)
                        pos, neg = pos + p, neg + n
                    a.plot(ts, mom, color="k", lw=1.7, zorder=3)
                else:                                   # no per-muscle file: old look
                    a.plot(ts, mom, color="k", lw=1.7, zorder=3)
                    a.plot(ts, mom - res, color="tab:blue", lw=1.1, ls="--", zorder=4)
                    a.plot(ts, res, color="tab:purple", lw=1.2, zorder=5)
                a.axhline(0, color="0.4", lw=0.5, zorder=3)
                if ang is not None:
                    a2 = a.twinx()
                    a2.plot(ts, ang, color="0.55", lw=1.0, ls=":")
                    a2.set_ylabel("angle (°)", fontsize=7, color="0.45")
                    a2.tick_params(labelsize=6, colors="0.45")

            rows.append(dict(draw=draw, ylabel="N·m", title_color=_rmse_color(rmse_pct),
                             title=f"{col}   RMSE {rmse_pct:.1f} % · peak "
                                   f"{peak_pct:.0f} % of ID range"))
        return rows

    def legend(used):
        from matplotlib.patches import Patch
        h = [Patch(facecolor=COL[g], hatch=HATCH.get(g),
                   edgecolor="white" if g in HATCH else COL[g],
                   label=(f"Reserve ({lab}: ID - muscles)" if g == "Reserve actuators"
                          and method != "so" else g))
             for g in STACK_ORDER + ["Reserve actuators"] if g in used]
        h.append(plt.Line2D([], [], color="k", lw=1.7, label="ID moment"))
        if "__lines__" in used:
            h += [plt.Line2D([], [], color="tab:blue", lw=1.1, ls="--",
                             label="muscles (ID - reserve)"),
                  plt.Line2D([], [], color="tab:purple", lw=1.2, label="reserve")]
        h.append(plt.Line2D([], [], color="0.55", lw=1.0, ls=":",
                            label="joint angle (right axis)"))
        return h

    made = []
    if combined:
        used = set()
        rows = []
        for sd in ("r", "l"):
            rows += build_rows(S.get(sd, []), used)
        out = Path(trial) / mf.DIR / mf.SUMMARY_FIG.format(method=method)
        out.parent.mkdir(parents=True, exist_ok=True)
        made.append(strip.figure(rows, out, legend=legend(used)))
    else:
        od = Path(out_dir or (trial / mf.method_dir(method)))
        od.mkdir(parents=True, exist_ok=True)
        for sd in S:
            used = set()
            rows = build_rows(S[sd], used)
            made.append(strip.figure(rows, od / FIG.format(side=sd), legend=legend(used)))
    for m in made:
        if log:
            log(f"Saved muscle moments figure: {m}")
    return made


# compare figure: colour = leg (task_figure.SIDE_COLOR, as the vGRF on top), line style = method
_METHOD_LS = {"so": "-", "moco": "--", "ceinms": ":", "mew": "-.", "cmc": (0, (6, 2, 1, 2, 1, 2))}


def compare(trial, methods, log=print):
    """muscle_forces/muscle_moments_compare.png: per coordinate (R then L), the
    ID moment (black) and the moment the muscles carry (ID - reserve) for each
    method -- coloured by leg (red right, blue left, as the vGRF), one line
    style per method."""
    from bioscout.plot.task_figure import SIDE_COLOR
    import matplotlib.pyplot as plt
    from bioscout.simulate import mf_files as mf
    trial = Path(trial).resolve()
    data = {m: _series(trial, m) for m in methods}
    data = {m: v for m, v in data.items() if v[0]}
    if len(data) < 2:
        return None
    t0 = min(v[1][0] for v in data.values())
    t1 = max(v[1][-1] for v in data.values())
    strip = TaskStrip(trial, t_range=(float(t0), float(t1)), log=None)
    cols = []
    for sd in ("r", "l"):
        for d in ORDER:
            c = f"{d}_{sd}"
            if any(any(r["col"] == c for r in S.get(sd, [])) for S, _ in data.values()):
                cols.append((sd, c))
    rows = []
    for sd, c in cols:
        def draw(a, sd=sd, c=c):
            first = True
            for m, (S, ts) in data.items():
                r = next((r for r in S.get(sd, []) if r["col"] == c), None)
                if r is None:
                    continue
                if first:
                    a.plot(ts, r["mom"], color="k", lw=1.7, zorder=3)
                    first = False
                a.plot(ts, r["mom"] - r["res"], color=SIDE_COLOR.get(sd, "0.3"),
                       ls=_METHOD_LS.get(m, "-"), lw=1.3, zorder=4)
            a.axhline(0, color="0.4", lw=0.5)
        rows.append(dict(draw=draw, ylabel="N·m", title=c))
    h = [plt.Line2D([], [], color="k", lw=1.7, label="ID moment")]
    for m in data:
        h.append(plt.Line2D([], [], color="0.35", ls=_METHOD_LS.get(m, "-"), lw=1.3,
                            label=f"muscles ({m.upper() if m in ('so', 'cmc', 'ceinms') else m.capitalize()})"))
    out = trial / mf.DIR / mf.COMPARE_FIG
    return str(strip.figure(rows, out, legend=h))


#: back-compat name (the figure used to be muscle_moments_task_<side>.png)
muscle_moments_task = muscle_moments


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("trial", help="3_iterations/<iteration>/<trial> folder "
                                  "(or its muscle_forces/<method> subfolder)")
    ap.add_argument("--sides", nargs="+", choices=("r", "l"))
    ap.add_argument("--method", default="so", choices=("so", "ceinms", "moco", "mew", "cmc"))
    ap.add_argument("--combined", action="store_true", help="the R + L summary figure")
    a = ap.parse_args(argv)
    import matplotlib
    matplotlib.use("Agg")
    muscle_moments(a.trial, sides=a.sides, method=a.method, combined=a.combined)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
