"""Model summary: manuscript-style figures comparing a session's iterations.

    bioscout plot model_summary <session> gpk_v4_016 gpk_v4_017
    bioscout plot model_summary <session> --iteration gpk_v4_016,gpk_v4_017 --name gpk_v4_016_vs_017

The session-level counterpart of Charite_Data/code/actuators_so/plot.py
--model_summary: the same figure set, but for ANY list of iterations of ONE
session (e.g. two model versions), read straight from what bioscout's pipeline
writes. Plain text readers only -- no OpenSim needed.

WHAT IT READS  (3_iterations/<iteration>/<trial>/...)
    external_biomechanics/joint_angles.mot, inverse_dynamics.sto, _ik_marker_errors.sto
    muscle_analysis/_MuscleAnalysis_MomentArm_<coord>.sto, _NormalizedFiberLength.sto,
                    muscle_forces/so/_MuscleMoments_<coord>.sto
    muscle_forces/so/StaticOptimization_force.sto, muscle_moments.csv
    joint_contact_forces/contributions_so.sto (else jra_so.sto)
    2_experimental/<trial>/invivo_jcf.mot     (OrthoLoad implant, if there)

WHAT IT WRITES  (<session>/4_outputs/<name>/, name default "<it1>_vs_<it2>[_vs_...]")
    fig2_kinematics_moments.png   angle + ID moment, hip/knee/ankle, per iteration
    fig3_agreement.png            IK marker RMS (<=20 mm), moment vs ID (<=5 %), reserves (<=10 %),
                                  activation vs EMG, JCF vs implant (<=0.5 BW) -- red = threshold
    fig4_moment_arms.png          moment arms of the muscles that differ most
    fig4b_fibre_length.png        normalised fibre length (rigid tendon from MTU length + model params)
    fig5_jcf.png                  |JCF| hip/knee/ankle per iteration (+ implant)
    fig6_muscle_ranking.png       Collings rank shift of peak SO group force (plot.collings)
    fig8_muscle_contributions.png muscle moments stacked by group vs ID moment
    fig9_jcf_stack_<task>.png     who carries the contact force, per iteration
    fig10_tradeoff.png            moment error (row 1) and EMG error (row 2) vs JCF error
    ms_curves.csv.gz, ms_scalars.csv  the numbers behind every figure

Measured side = session.yaml implanted_side (else measured_side, else r).
Curves are time-normalised to 0-100 % of the SO window; with several trials of a
task the line is the mean and the band +/- 1 SD. EMG figures (fig7) are left
out: they need emg_map in session.yaml and are not ported yet.
"""
import argparse
import os
import re

import numpy as np

from .kinematics import read_table as _read_table, session_order, find_session, _list
from .kinematics import iteration_styles as _iteration_styles
from .collings import find_iterations, find_trials

N_PTS = 101
JOINTS = ("hip", "knee", "ankle")
COORDS = {"hip": "hip_flexion", "knee": "knee_angle", "ankle": "ankle_angle"}
# fig8: every DoF SO writes _MuscleMoments_<coord>_<side>.sto for (rows of the figure)
MOMENT_COORDS = ("hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "knee_adduction", "ankle_angle")
JRA_BODY = {"hip": "hip_{s}_on_femur_{s}_in_femur_{s}",
            "knee": "tibial_plat_weld_{s}_on_tibia_{s}_in_tibia_{s}",
            "ankle": "ankle_{s}_on_talus_{s}_in_talus_{s}"}
# muscle -> group for the moment stack (prefix match on the muscle name)
from .muscle_style import GROUPS as _G, GROUP_COLORS as _GC   # one source (2026-11-24); project.yaml /
                                                                   # session.yaml muscle_style overrides via load()
MUSCLE_GROUPS, GROUP_COLORS = {k: list(v) for k, v in _G.items()}, dict(_GC)   # copies: model_summary() rebinds them


# ------------------------------------------------------------------ reading --
def read_table(path):
    """{column: array} of an OpenSim .mot/.sto (kinematics.read_table underneath)."""
    names, A, _ = _read_table(path)
    return {n: A[:, k] for k, n in enumerate(names)} if A.size else {}


def iteration_styles(session, its):
    """{iteration: {"label", "color", "dash"}} from session.yaml (palette fallback)."""
    return {k: dict(label=v[0], color=v[1], dash=v[2])
            for k, v in _iteration_styles(session, its).items()}

def _yaml(session):
    import yaml
    p = os.path.join(session, "session.yaml")
    with open(p, encoding="utf-8") as f:
        return __import__('bioscout.session.steps', fromlist=['flat_iterations']).flat_iterations(yaml.safe_load(f) or {})


def _side(cfg):
    s = cfg.get("implanted_side") or (cfg.get("instrumented_side") or cfg.get("measured_side")) or "r"
    return str(s).strip().lower()[0]


def task_of(trial):
    return re.sub(r"_?\d+$", "", trial) or trial


def _f(session, it, trial, sub, name):
    p = os.path.join(session, "3_iterations", it, trial, sub, name)
    if sub == "joint_contact_forces":                         # 3.3.0 names; pick() finds older layouts
        from bioscout.simulate import jra_files as _jrf
        p = _jrf.pick(os.path.join(os.path.dirname(p), _jrf.current_name(name) or name))
    elif sub.replace("\\", "/").startswith("muscle_forces"):   # 3.3.0; pick() finds static_optimisation/ etc.
        from bioscout.simulate import mf_files as _mf
        p = _mf.pick(p)
    return p if os.path.isfile(p) else None


def _norm(t, y, t0, t1):
    t = np.asarray(t, float)
    x = 100 * (t - t0) / max(t1 - t0, 1e-12)
    return np.interp(np.linspace(0, 100, N_PTS), x, np.asarray(y, float))


def _window(session, it, trial):
    """SO window (else IK) of one trial."""
    for sub, n in (("muscle_forces/so", "StaticOptimization_force.sto"),
                   ("external_biomechanics", "joint_angles.mot")):
        p = _f(session, it, trial, sub, n)
        if p:
            t = read_table(p)["time"]
            return float(t[0]), float(t[-1])
    return None


def _jcf(session, it, trial, side):
    """{joint: (time, |F| N)} -- contributions/so.sto total_mag, else jra_so.sto."""
    out = {}
    p = _f(session, it, trial, "joint_contact_forces", "contributions_so.sto")
    if p:
        d = read_table(p)
        for j in JOINTS:
            c = f"{j}_{side}/total_mag"
            if c in d:
                out[j] = (d["time"], d[c])
        if out:
            return out
    p = _f(session, it, trial, "joint_contact_forces", "jra_so.sto")
    if p:
        d = read_table(p)
        for j in JOINTS:
            b = JRA_BODY[j].format(s=side)
            cc = [f"{b}_f{a}" for a in "xyz"]
            if all(c in d for c in cc):
                out[j] = (d["time"], np.linalg.norm(np.c_[[d[c] for c in cc]].T, axis=1))
    return out


def _measured(session, trial, side):
    p = os.path.join(session, "2_experimental", trial, "invivo_jcf.mot")
    if not os.path.isfile(p):
        return {}
    d = read_table(p)
    out = {}
    for j in JOINTS:
        if f"{j}_measured_f" in d:
            out[j] = (d["time"], d[f"{j}_measured_f"])
        elif all(f"{j}_measured_f{a}" in d for a in "xyz"):
            out[j] = (d["time"], np.linalg.norm(np.c_[[d[f"{j}_measured_f{a}"] for a in "xyz"]].T, axis=1))
    return out


def _contrib_groups(session, it, trial, side):
    """{joint: {group: (time, along N)}} from contributions_so.sto."""
    p = _f(session, it, trial, "joint_contact_forces", "contributions_so.sto")
    if not p:
        return {}
    try:
        from bioscout.core.jcf_contributions import read_contributions, stack_group
        df, _ = read_contributions(p)
    except Exception:
        return {}
    out = {}
    for j in JOINTS:
        g = df[df.joint == f"{j}_{side}"]
        if g.empty:
            continue
        g = g.assign(group=g.source.map(stack_group))
        if "Triceps surae" in set(g.group):        # split like actuators_so (2026-10-19)
            ts = g.group == "Triceps surae"
            g.loc[ts, "group"] = np.where(g.loc[ts, "source"].str.lower().str.contains("sol"),
                                          "Soleus", "Gastrocnemius")
        s = g.groupby(["group", "time"]).along_total.sum()
        out[j] = {k: (v.index.get_level_values("time").to_numpy(float), v.to_numpy(float))
                  for k, v in s.groupby(level="group")}
    return out


EMG_JOINT = {"hip": ("glmax", "glmed", "glmin", "add", "iliacus", "psoas", "tfl", "piri"),
             "knee": ("vas", "recfem", "bflh", "bfsh", "semimem", "semiten", "grac", "sart"),
             "ankle": ("gas", "soleus", "tibant", "tibpost", "per", "edl", "ehl", "fdl", "fhl")}


def _emg_joint(muscles):
    for j, pre in EMG_JOINT.items():
        if any(re.sub(r"_[rl]$", "", m).startswith(pre) for m in muscles):
            return j
    return None


def _model_path(session, it, cfg):
    """The iteration's model_scaled (session.yaml paths are relative to 3_iterations/<it>)."""
    b = (cfg.get("iterations") or {}).get(it) or {}
    m = b.get("model_scaled")
    if not m:
        return None
    sess = os.path.abspath(session)
    m = (str(m).replace("<subject>", os.path.basename(os.path.dirname(sess)))
         .replace("<session>", os.path.basename(sess)).replace("<iteration>", it))
    # same roots as session.config.IterationKeys: models_dir (relative to project_dir, itself
    # relative to session.yaml) when set, else the iteration folder; absolute paths as they are
    cands = [m] if os.path.isabs(m) else []
    if cfg.get("models_dir") is not None:
        proj = os.path.join(sess, str(cfg.get("project_dir") or os.path.join(os.pardir, os.pardir, os.pardir)))
        cands.append(os.path.join(proj, str(cfg["models_dir"]), m))
    cands.append(os.path.join(sess, "3_iterations", it, m))
    for p in cands:
        p = os.path.normpath(p)
        if os.path.isfile(p):
            return p
    return None


def muscle_params(osim):
    """{muscle: (l0, lts, alpha0)} from an .osim (plain XML)."""
    import xml.etree.ElementTree as ET
    out = {}
    for el in ET.parse(osim).getroot().iter():
        if el.tag.endswith("Muscle") and el.get("name"):
            try:
                out[el.get("name")] = (float(el.findtext("optimal_fiber_length")),
                                       float(el.findtext("tendon_slack_length")),
                                       float(el.findtext("pennation_angle_at_optimal") or 0))
            except (TypeError, ValueError):
                pass
    return out


def rigid_fibre_length(lmt, l0, lts, a0):
    """Rigid-tendon fibre length: l_f = sqrt((l_MT - l_TS)^2 + (l0 sin a0)^2)."""
    return np.sqrt(np.clip(np.asarray(lmt, float) - lts, 0, None) ** 2 + (l0 * np.sin(a0)) ** 2)


def _group_of(muscle):
    m = re.sub(r"_[rl]$", "", muscle)
    for g, pre in MUSCLE_GROUPS.items():
        if any(m.startswith(p) for p in pre):
            return g
    return "Other muscles"


def collect(session, its, trials, side, mass):
    """Long tables: curves (one row per % point) and scalars (one row per value)."""
    import pandas as pd
    bw = mass * 9.81
    cv, sc = [], []
    meas = {t: _measured(session, t, side) for t in trials}
    emg_map = {c: [m for m in (ms or []) if str(m).endswith(f"_{side}")]
               for c, ms in ((_yaml(session).get("emg_map") or {}).items())
               if isinstance(ms, (list, tuple))}
    emg_map = {c: ms for c, ms in emg_map.items() if ms}

    def put(it, t, var, joint, y, item=""):
        cv.append(pd.DataFrame(dict(iteration=it, task=task_of(t), trial=t, var=var, joint=joint,
                                    item=item, pct=np.linspace(0, 100, N_PTS), value=y)))

    def sput(it, t, metric, joint, v, item=""):
        sc.append(dict(iteration=it, task=task_of(t), trial=t, metric=metric, joint=joint,
                       item=item, value=float(v)))

    cfg = _yaml(session)
    params = {}
    for it in its:
        mp = _model_path(session, it, cfg)
        params[it] = muscle_params(mp) if mp else {}
        if not mp:
            print(f"[model_summary] {it}: model_scaled not found -- no fibre lengths")
    # one time window per trial for EVERY iteration (2026-12-01): each engine keeps slightly different
    # frames (OpenSim IK 6.819-7.531 / SO 6.813-7.523, pyosim 6.830-7.531 for time_range 6.82-7.53), and
    # normalising each to its own window shifted the curves by ~2 % of the task. Use the overlap.
    common = {}
    for t in trials:
        ws = [w for w in (_window(session, it, t) for it in its) if w]
        if ws:
            common[t] = (max(w[0] for w in ws), min(w[1] for w in ws))
    for it in its:
        for t in trials:
            w = _window(session, it, t)
            if not w:
                continue
            t0, t1 = common.get(t, w)
            if t1 <= t0:
                t0, t1 = w
            ik = _f(session, it, t, "external_biomechanics", "joint_angles.mot")
            idf = _f(session, it, t, "external_biomechanics", "inverse_dynamics.sto")
            A = read_table(ik) if ik else {}
            D = read_table(idf) if idf else {}
            for j, c in COORDS.items():
                c = f"{c}_{side}"
                if c in A:
                    put(it, t, "angle_deg", j, _norm(A["time"], A[c], t0, t1))
                if f"{c}_moment" in D:
                    put(it, t, "id_moment_Nm_kg", j, _norm(D["time"], D[f"{c}_moment"], t0, t1) / mass)
            e = _f(session, it, t, "external_biomechanics", "_ik_marker_errors.sto")
            if e:
                E = read_table(e)
                if "marker_error_RMS" in E:
                    for j in JOINTS:     # IK error is whole-body; repeated per joint panel
                        sput(it, t, "ik_rms_mm", j, 1000 * np.mean(E["marker_error_RMS"]))
            for c in MOMENT_COORDS:       # fig8 rows: all DoFs, keyed by coordinate
                if f"{c}_{side}_moment" in D:
                    put(it, t, "mstack_id_Nm_kg", c, _norm(D["time"], D[f"{c}_{side}_moment"], t0, t1) / mass)
                p = _f(session, it, t, "muscle_forces/so", f"_MuscleMoments_{c}_{side}.sto")
                if p:
                    M = read_table(p)
                    for m in M:
                        if m != "time" and m.endswith(f"_{side}") and np.any(M[m]):
                            put(it, t, "mstack_Nm_kg", c, _norm(M["time"], M[m], t0, t1) / mass, m)
            mm = _f(session, it, t, "muscle_forces/so", "muscle_moments.csv")
            if mm:
                d = pd.read_csv(mm)
                for j, c in COORDS.items():
                    r = d[d.coordinate == f"{c}_{side}"]
                    if len(r):
                        sput(it, t, "moment_rmse_pct", j, r.rmse_pct_range.iloc[0])
                        sput(it, t, "reserve_peak_pct", j, r.peak_pct_range.iloc[0])
            F = _jcf(session, it, t, side)
            for j, (tt, y) in F.items():
                yy = _norm(tt, y, t0, t1) / bw
                put(it, t, "jcf_BW", j, yy)
                sput(it, t, "jcf_peak_BW", j, yy.max())
                if j in meas[t]:
                    m = _norm(*meas[t][j], t0, t1) / bw
                    sput(it, t, "jcf_rmse_BW", j, np.sqrt(np.mean((yy - m) ** 2)))
                    sput(it, t, "jcf_r2", j, np.corrcoef(yy, m)[0, 1] ** 2)
                    if it == its[0]:
                        put("measured", t, "jcf_BW", j, m)
            ef = os.path.join(session, "2_experimental", t, "emg_filtered_normalised.mot")
            af = _f(session, it, t, "muscle_forces/so", "StaticOptimization_activation.sto")
            if emg_map and af and os.path.isfile(ef):
                Em, Ac = read_table(ef), read_table(af)
                for ch, ms in emg_map.items():
                    ms = [m for m in ms if m in Ac]
                    j = _emg_joint(ms)
                    if ch in Em and ms and j:
                        ev = _norm(Em["time"], Em[ch], t0, t1)
                        av = np.mean([_norm(Ac["time"], Ac[m], t0, t1) for m in ms], axis=0)
                        sput(it, t, "emg_rmse", j, np.sqrt(np.mean((av - ev) ** 2)), ch)
            for j, gr in _contrib_groups(session, it, t, side).items():
                for g, (tt, y) in gr.items():
                    put(it, t, "contrib_BW", j, _norm(tt, y, t0, t1) / bw, g)
            so = _f(session, it, t, "muscle_forces/so", "StaticOptimization_force.sto")
            if so:
                S = read_table(so)
                for m in [k for k in S if k.endswith(f"_{side}") and not k.startswith(("reserve", "FX"))]:
                    sput(it, t, "peak_force_BW", "", np.max(S[m]) / bw, m)
            for j, c in COORDS.items():
                c = f"{c}_{side}"
                for var, sub, name in (("moment_arm_mm", "muscle_analysis", f"_MuscleAnalysis_MomentArm_{c}.sto"),
                                       ("muscle_moment_Nm_kg", "muscle_forces/so", f"_MuscleMoments_{c}.sto")):
                    p = _f(session, it, t, sub, name)
                    if not p:
                        continue
                    M = read_table(p)
                    k = 1000.0 if var == "moment_arm_mm" else 1.0 / mass
                    for m in M:
                        if m != "time" and m.endswith(f"_{side}") and np.any(M[m]):
                            put(it, t, var, j, _norm(M["time"], M[m], t0, t1) * k, m)
            # Fibre length: MuscleAnalysis' FiberLength is not equilibrated in bioscout's
            # MA (solve_for_equilibrium_for_auxiliary_states=false -> a constant 0.1 m), so
            # l_f is computed from the MTU length + this iteration's model parameters,
            # rigid tendon (as Charite_Data/code/muscle_sensitivity/fibre_length/plot.py).
            p = _f(session, it, t, "muscle_analysis", "_MuscleAnalysis_Length.sto")
            mp = params.get(it)
            if p and mp:
                M = read_table(p)
                for m in M:
                    if m != "time" and m.endswith(f"_{side}") and m in mp:
                        l0, lts, a0 = mp[m]
                        lf = rigid_fibre_length(M[m], l0, lts, a0)
                        put(it, t, "norm_fibre_length", "", _norm(M["time"], lf / l0, t0, t1), m)
    cv = pd.concat(cv, ignore_index=True) if cv else pd.DataFrame()
    return cv, pd.DataFrame(sc)


# ------------------------------------------------------------------ figures --
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"savefig.bbox": "tight", "savefig.pad_inches": 0.15,
                         "axes.spines.top": False, "axes.spines.right": False})
    return plt


def _band(ax, d, color, ls="-", lw=1.6, label=None):
    g = d.groupby("pct").value
    m, s = g.mean(), g.std().fillna(0)
    ax.plot(m.index, m.values, color=color, ls=ls, lw=lw, label=label)
    if d.trial.nunique() > 1:
        ax.fill_between(m.index, m - s, m + s, color=color, alpha=0.15, lw=0)


def _legend(fig, its, st, extra=()):
    from matplotlib.lines import Line2D
    h = [Line2D([], [], color=st[i]["color"], lw=2.2) for i in its] + [e[0] for e in extra]
    lab = [st[i]["label"] for i in its] + [e[1] for e in extra]
    fig.legend(h, lab, loc="lower center", ncol=min(len(h), 6), frameon=False,
               bbox_to_anchor=(0.5, -0.02))


def _save(fig, out, name, plt):
    """Save via a temp file + os.replace. A PNG open in a Windows viewer cannot be
    overwritten (OSError 22/13): then the figure is kept as <name>_new.png."""
    p = os.path.join(out, name)
    tmp = p[:-4] + ".tmp.png"
    fig.savefig(tmp, dpi=150)
    plt.close(fig)
    try:
        os.replace(tmp, p)
    except OSError:
        alt = p[:-4] + "_new.png"
        try:
            os.replace(tmp, alt)
        except OSError:
            alt = tmp
        print(f"[model_summary] {os.path.relpath(p)} is locked (open in a viewer?) "
              f"-> wrote {os.path.basename(alt)}")
        return alt
    print(f"[model_summary] {os.path.relpath(p)}")
    return p


def fig_kinematics(cv, its, st, out, title):
    plt = _plt()
    tasks = sorted(cv.task.unique())
    fig, ax = plt.subplots(len(tasks), 3, figsize=(13, 3.6 * len(tasks) + 0.8), squeeze=False)
    for r, task in enumerate(tasks):
        for c, j in enumerate(JOINTS):
            a = ax[r][c]
            b = a.twinx()
            b.spines["right"].set_visible(True)
            for it in its:
                d = cv[(cv.iteration == it) & (cv.task == task) & (cv.joint == j)]
                _band(a, d[d["var"] == "angle_deg"], st[it]["color"], "--")
                _band(b, d[d["var"] == "id_moment_Nm_kg"], st[it]["color"], "-")
            b.axhline(0, color="0.8", lw=0.8)
            a.set_title(j if r == 0 else "")
            a.set_xlabel("% task")
            if c == 0:
                a.set_ylabel(f"{task}\nangle (deg)", fontweight="bold")
            if c == 2:
                b.set_ylabel("moment (N m/kg)")
    from matplotlib.lines import Line2D
    _legend(fig, its, st, [(Line2D([], [], color="k", ls="--"), "angle (left axis)"),
                           (Line2D([], [], color="k"), "ID moment (right axis)")])
    fig.suptitle(title)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    return _save(fig, out, "fig2_kinematics_moments.png", plt)


def _metric_panel(a, sc, its, st, metric, joint):
    d = sc[(sc.metric == metric) & (sc.joint == joint)]
    if d.empty:
        a.set_visible(False)
        return
    for k, it in enumerate(its):
        v = d[d.iteration == it].value.to_numpy()
        if not len(v):
            continue
        # always the same mark (2026-12-01): bar = mean, one dot per value (trial, or trial x muscle);
        # a box for >= 3 values and a bar below made one row mix box plots and bars
        a.bar(k, v.mean(), 0.6, color=st[it]["color"], edgecolor="k")
        a.plot([k] * len(v), v, "k.", ms=4)
        a.text(k, v.mean(), f"{v.mean():.2f}" + (f"\nn={len(v)}" if len(v) > 2 else ""),
               ha="center", va="bottom", fontsize=8)
    a.set_xticks(range(len(its)))
    a.set_xticklabels([st[i]["label"] for i in its], rotation=30, ha="right", fontsize=8)


# metric, y label, threshold (red line), y limits (None = auto)
AGREEMENT_ROWS = [
    ("ik_rms_mm", "IK marker error\nRMS (mm)", 20.0, (0, 50)),
    ("moment_rmse_pct", "muscle moment vs ID\nRMS error (% range)", 5.0, "pct"),
    ("reserve_peak_pct", "reserve peak\n(% ID range)", 10.0, "pct"),
    ("emg_rmse", "activation vs EMG\nRMS (activation units)", None, (0, 1)),
    ("jcf_rmse_BW", "JCF vs implant\nRMSE (BW)", 0.5, None),
    ("jcf_r2", "JCF vs implant R²", None, (0, 1)),
]


PCT_STEPS = (10, 25, 50, 100)


def pct_ylim(values):
    """Shared y range for a %-of-ID-range row: the smallest of 10/25/50/100 % that
    holds the largest value of the compared iterations (any joint), else the max."""
    v = [float(x) for x in values if np.isfinite(x)]
    top = max(v) if v else 0.0
    for s in PCT_STEPS:
        if top <= s:
            return (0, s)
    return (0, float(np.ceil(top * 1.05)))


def fig_agreement(sc, its, st, out, title):
    plt = _plt()
    have = set(sc.metric)
    rows = [r for r in AGREEMENT_ROWS if r[0] in have or r[0] == "emg_rmse"]
    fig, ax = plt.subplots(len(rows), 3, figsize=(12, 2.6 * len(rows)), squeeze=False)
    for r, (m, lab, thr, lim) in enumerate(rows):
        if lim == "pct":                      # same y range across the row (2026-11-19)
            lim = pct_ylim(sc[(sc.metric == m) & sc.iteration.isin(its)].value)
        for c, j in enumerate(JOINTS):
            a = ax[r][c]
            d = sc[(sc.metric == m) & (sc.joint == j)]
            if d.empty:
                if m == "emg_rmse" and c == 0:
                    a.text(0.5, 0.5, "no EMG in this session\n(session.yaml emg_map + "
                           "emg_filtered_normalised.mot)", ha="center", va="center",
                           transform=a.transAxes, fontsize=8, color="0.4")
                    a.set_xticks([]); a.set_yticks([])
                else:
                    a.set_visible(False)
            else:
                _metric_panel(a, sc, its, st, m, j)
                if lim:
                    a.set_ylim(*lim)
                if thr is not None:
                    a.axhline(thr, color="#c1272d", lw=1.2, ls="--", zorder=5)
                    a.text(1.0, thr, f" {thr:g}", color="#c1272d", fontsize=7, va="center",
                           transform=a.get_yaxis_transform())
            if r == 0:
                a.set_title(j)
            if c == 0:
                a.set_ylabel(lab)
    fig.suptitle(f"Agreement by joint — {title}\n(red dashed = threshold)")
    fig.tight_layout()
    return _save(fig, out, "fig3_agreement.png", plt)


def _top_items(cv, var, joint, its, n=6):
    """Muscles that differ most between iterations (or the largest, with one)."""
    d = cv[(cv["var"] == var) & (cv.joint == joint) & cv.iteration.isin(its)]
    if d.empty:
        return []
    p = d.groupby(["item", "iteration", "pct"]).value.mean().unstack("iteration")
    if p.shape[1] > 1:
        score = (p.max(axis=1) - p.min(axis=1)).groupby(level="item").max()
    else:
        score = p.abs().max(axis=1).groupby(level="item").max()
    big = p.abs().max(axis=1).groupby(level="item").max()
    keep = score[score > 1e-6].sort_values(ascending=False).index.tolist()[: n // 2]
    keep += [m for m in big.sort_values(ascending=False).index if m not in keep][: n - len(keep)]
    return keep


def _muscle_grid(cv, its, st, out, var, ylabel, fname, title, joints=JOINTS):
    plt = _plt()
    from matplotlib.lines import Line2D
    lss = ["-", "--", ":", "-."]
    fig, ax = plt.subplots(1, len(joints), figsize=(4.6 * len(joints), 4.2), squeeze=False)
    panels = []
    for j in joints:
        items = _top_items(cv, var, j if var != "norm_fibre_length" else "", its)
        if var == "norm_fibre_length":   # one panel per joint: muscles crossing it
            ma = set(_top_items(cv, "moment_arm_mm", j, its, n=6))
            items = [m for m in _top_items(cv, var, "", its, n=60) if m in ma][:6] or list(ma)[:6]
        panels.append(items)
    # one colour per muscle across all panels -> one shared muscle legend (2nd row, under the iterations)
    muscles = list(dict.fromkeys(m for items in panels for m in items))
    cols = plt.cm.tab20.colors if len(muscles) > 10 else plt.cm.tab10.colors
    col = {m: cols[k % len(cols)] for k, m in enumerate(muscles)}
    for c, (j, items) in enumerate(zip(joints, panels)):
        a = ax[0][c]
        for m in items:
            for i, it in enumerate(its):
                d = cv[(cv["var"] == var) & (cv.item == m) & (cv.iteration == it)]
                if var != "norm_fibre_length":
                    d = d[d.joint == j]
                _band(a, d, col[m], lss[i % 4], 1.5)
        a.set_title(f"{j} ({COORDS[j]})")
        a.set_xlabel("% task")
        if c == 0:
            a.set_ylabel(ylabel)
    h = [Line2D([], [], color="k", ls=lss[i % 4]) for i in range(len(its))]
    fig.legend(h, [st[i]["label"] for i in its], loc="lower center", ncol=len(its), frameon=False,
               bbox_to_anchor=(0.5, 0.045))
    hm = [Line2D([], [], color=col[m], lw=2) for m in muscles]
    ncol = min(len(muscles), 9)
    nrow = -(-len(muscles) // ncol) if muscles else 0
    fig.legend(hm, muscles, loc="lower center", ncol=ncol, frameon=False, fontsize=8,
               bbox_to_anchor=(0.5, -0.01 - 0.035 * max(nrow - 1, 0)))
    fig.suptitle(title)
    fig.tight_layout(rect=(0, 0.11, 1, 1))
    return _save(fig, out, fname, plt)


def fig_jcf(cv, its, st, out, title):
    plt = _plt()
    from matplotlib.lines import Line2D
    tasks = sorted(cv[cv["var"] == "jcf_BW"].task.unique())
    if not tasks:
        return None
    fig, ax = plt.subplots(3, len(tasks), figsize=(6 * len(tasks), 9), squeeze=False, sharex=True)
    meas = False
    for c, task in enumerate(tasks):
        for r, j in enumerate(JOINTS):
            a = ax[r][c]
            for it in its:
                _band(a, cv[(cv["var"] == "jcf_BW") & (cv.iteration == it) & (cv.task == task)
                            & (cv.joint == j)], st[it]["color"], lw=2)
            m = cv[(cv["var"] == "jcf_BW") & (cv.iteration == "measured") & (cv.task == task)
                   & (cv.joint == j)]
            if len(m):
                meas = True
                _band(a, m, "k", "--", 1.6)
            if c == 0:
                a.set_ylabel(f"{j} contact force (BW)")
            if r == 0:
                a.set_title(task, fontweight="bold")
        ax[-1][c].set_xlabel("% task")
    _legend(fig, its, st, [(Line2D([], [], color="k", ls="--"), "measured (implant)")] if meas else ())
    fig.suptitle(title)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    return _save(fig, out, "fig5_jcf.png", plt)


def fig_ranking(session, its, st, trials, side, mass, out, title, top_n=12):
    """fig6: Collings-style rank shift of peak SO muscle-group force, one column per
    iteration (bioscout.plot.collings), one figure per task -- trials averaged."""
    from .collings import _read_sto, group_values, so_forces, rank_shift_figure
    bw = mass * 9.81
    paths = []
    tasks = {}
    for t in trials:
        tasks.setdefault(task_of(t), []).append(t)
    for task, trs in sorted(tasks.items()):
        cols = []
        for it in its:
            acc = {}
            for t in trs:
                f = so_forces(session, it, t)
                if not f:
                    continue
                h, R = _read_sto(f)
                for g, v in group_values(h, R, "peak", f"_{side}").items():
                    acc.setdefault(g, []).append(v / bw)
            if acc:
                v = {g: float(np.mean(x)) for g, x in acc.items()}
                cols.append((f"{st[it]['label']}\n(top {max(v.values()):.2f} BW)", v))
        if len(cols) < 2:
            continue
        name = "fig6_muscle_ranking.png" if len(tasks) == 1 else f"fig6_muscle_ranking_{task}.png"
        p = rank_shift_figure(cols, os.path.join(out, name),
                              title=f"Muscle ranking by peak SO force ({task}, {side.upper()} leg, "
                                    f"{len(trs)} trial{'s' * (len(trs) > 1)}) — {title}",
                              top=top_n)
        print(f"[model_summary] {os.path.relpath(p)}")
        paths.append(p)
    return paths


def fig_moment_stack(cv, its, st, out, title):
    plt = _plt()
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    d0 = cv[cv["var"] == "mstack_Nm_kg"]
    if d0.empty:
        return None
    rows = [c for c in MOMENT_COORDS if (d0.joint == c).any()]
    fig, ax = plt.subplots(len(rows), len(its), figsize=(4.8 * len(its), 2.6 * len(rows) + 1),
                           squeeze=False, sharex=True, sharey="row")
    used = set()
    order = list(MUSCLE_GROUPS) + ["Other muscles"]
    for c, it in enumerate(its):
        for r, j in enumerate(rows):
            a = ax[r][c]
            d = d0[(d0.iteration == it) & (d0.joint == j)]
            if d.empty:
                continue
            g = d.assign(group=d.item.map(_group_of)).groupby(["group", "pct"]).value.sum() \
                / max(d.trial.nunique(), 1)
            x = np.linspace(0, 100, N_PTS)
            pos, neg = np.zeros(N_PTS), np.zeros(N_PTS)
            for grp in order:
                if grp not in g.index.get_level_values(0):
                    continue
                y = g.loc[grp].reindex(x, fill_value=0).to_numpy()
                yp, yn = np.clip(y, 0, None), np.clip(y, None, 0)
                a.fill_between(x, pos, pos + yp, color=GROUP_COLORS[grp], lw=0)
                a.fill_between(x, neg, neg + yn, color=GROUP_COLORS[grp], lw=0)
                pos, neg = pos + yp, neg + yn
                used.add(grp)
            idm = cv[(cv["var"] == "mstack_id_Nm_kg") & (cv.iteration == it) & (cv.joint == j)]
            if len(idm):
                m = idm.groupby("pct").value.mean()
                a.plot(m.index, m.values, "k", lw=1.8)
            a.axhline(0, color="0.6", lw=0.6)
            if r == 0:
                a.set_title(st[it]["label"], color=st[it]["color"], fontweight="bold")
            if c == 0:
                a.set_ylabel(f"{j}\n(N m/kg)")
        ax[-1][c].set_xlabel("% task")
    h = [Patch(color=GROUP_COLORS[g]) for g in order if g in used] + [Line2D([], [], color="k")]
    fig.legend(h, [g for g in order if g in used] + ["ID moment"], loc="lower center", ncol=6,
               frameon=False, bbox_to_anchor=(0.5, 0.0))
    fig.suptitle(f"Muscle moments by group vs inverse dynamics — {title}")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    return _save(fig, out, "fig8_muscle_contributions.png", plt)


def fig_jcf_stack(cv, sc, its, st, out, title):
    plt = _plt()
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    d0 = cv[cv["var"] == "contrib_BW"]
    if d0.empty:
        return []
    order = ["Intersegmental", "Adductors", "Gluteus maximus", "Gluteus med+min", "Hamstrings",
             "Iliopsoas", "Rectus femoris", "Gastrocnemius", "Soleus", "Vasti", "Other muscles",
             "Other leg (lumped)", "Reserve actuators"]
    paths = []
    for task in sorted(d0.task.unique()):
        fig, ax = plt.subplots(3, len(its), figsize=(4.8 * len(its) + 0.5, 9), squeeze=False,
                               sharex=True, sharey="row")
        used = set()
        x = np.linspace(0, 100, N_PTS)
        for c, it in enumerate(its):
            for r, j in enumerate(JOINTS):
                a = ax[r][c]
                d = d0[(d0.iteration == it) & (d0.task == task) & (d0.joint == j)]
                if d.empty:
                    continue
                g = d.groupby(["item", "pct"]).value.mean()
                pos, neg = np.zeros(N_PTS), np.zeros(N_PTS)
                for grp in order:
                    if grp not in g.index.get_level_values(0):
                        continue
                    y = g.loc[grp].reindex(x, fill_value=0).to_numpy()
                    yp, yn = np.clip(y, 0, None), np.clip(y, None, 0)
                    kw = dict(color=GROUP_COLORS.get(grp, "0.7"), lw=0,
                              hatch="///" if grp == "Reserve actuators" else None)
                    a.fill_between(x, pos, pos + yp, **kw)
                    a.fill_between(x, neg, neg + yn, **kw)
                    pos, neg = pos + yp, neg + yn
                    used.add(grp)
                tot = cv[(cv["var"] == "jcf_BW") & (cv.iteration == it) & (cv.task == task) & (cv.joint == j)]
                if len(tot):
                    m = tot.groupby("pct").value.mean()
                    a.plot(m.index, m.values, "k", lw=1.4)
                ms = cv[(cv["var"] == "jcf_BW") & (cv.iteration == "measured") & (cv.task == task) & (cv.joint == j)]
                if len(ms):
                    m = ms.groupby("pct").value.mean()
                    a.plot(m.index, m.values, "k--", lw=1.6)
                    e = sc[(sc.iteration == it) & (sc.task == task) & (sc.joint == j)]
                    rm, r2 = e[e.metric == "jcf_rmse_BW"].value, e[e.metric == "jcf_r2"].value
                    if len(rm):
                        a.text(0.02, 0.97, f"RMSE {rm.mean():.2f} BW\nR² {r2.mean():.2f}",
                               transform=a.transAxes, va="top", fontsize=8,
                               bbox=dict(fc="w", ec="0.7", boxstyle="round"))
                if r == 0:
                    a.set_title(st[it]["label"], color=st[it]["color"], fontweight="bold")
                if c == 0:
                    a.set_ylabel(f"{j} contact force (BW)")
            ax[-1][c].set_xlabel("% task")
        h = [Patch(facecolor=GROUP_COLORS.get(g, "0.7"), hatch="///" if g == "Reserve actuators" else None)
             for g in order if g in used]
        lab = [g for g in order if g in used]
        h += [Line2D([], [], color="k"), Line2D([], [], color="k", ls="--")]
        lab += ["|JCF|", "implant"]
        fig.legend(h, lab, loc="lower center", ncol=7, frameon=False, bbox_to_anchor=(0.5, -0.05))
        n = cv[cv.task == task].trial.nunique()
        fig.suptitle(f"{task} — contributions to the joint contact force ({n} trial{'s' * (n > 1)})"
                     f" — {title}", fontweight="bold")
        fig.text(0.5, -0.08, "contribution = projection on the total JCF (sums to |JCF|); "
                 "below 0 = pulls against it", ha="center", fontsize=8)
        fig.tight_layout(rect=(0, 0.06, 1, 1))
        paths.append(_save(fig, out, f"fig9_jcf_stack_{task}.png", plt))
    return paths


def fig_tradeoff(sc, its, st, out, title):
    """Row 1: muscle moment vs ID error against JCF error; row 2: activation vs EMG
    error against JCF error (one point per iteration, mean over trials)."""
    plt = _plt()
    if "jcf_rmse_BW" not in set(sc.metric):
        return None
    rows = [("moment_rmse_pct", "muscle moment vs ID, RMS error (% range)", 5.0),
            ("emg_rmse", "activation vs EMG, RMS (activation units)", None)]
    fig, ax = plt.subplots(2, 3, figsize=(13, 8), squeeze=False)
    for r, (xm, xl, thr) in enumerate(rows):
        for c, j in enumerate(JOINTS):
            a = ax[r][c]
            any_ = False
            for it in its:
                e = sc[(sc.iteration == it) & (sc.joint == j)]
                x, y = e[e.metric == xm].value, e[e.metric == "jcf_rmse_BW"].value
                if len(x) and len(y):
                    any_ = True
                    a.scatter(x.mean(), y.mean(), s=80, color=st[it]["color"], edgecolor="k",
                              label=st[it]["label"], zorder=3)
            if not any_:
                why = "no EMG in this session" if xm == "emg_rmse" else "no data"
                if not len(sc[(sc.metric == "jcf_rmse_BW") & (sc.joint == j)]):
                    why = "no implant JCF for this joint"
                a.text(0.5, 0.5, why, ha="center", va="center", transform=a.transAxes,
                       fontsize=8, color="0.4")
                a.set_xticks([]); a.set_yticks([])
            else:
                a.axhline(0.5, color="#c1272d", lw=1, ls="--")
                if thr is not None:
                    a.axvline(thr, color="#c1272d", lw=1, ls="--")
            if r == 0:
                a.set_title(j)
            a.set_xlabel(xl, fontsize=8)
            if c == 0:
                a.set_ylabel("JCF vs implant RMSE (BW)")
    ax[0][0].legend(frameon=False, fontsize=8)
    fig.suptitle(f"Trade-off: tracking vs contact force — {title}\n(red dashed = threshold)")
    fig.tight_layout()
    return _save(fig, out, "fig10_tradeoff.png", plt)


# ---------------------------------------------------------------------- run --
def default_name(its):
    """gpk_v4_016, gpk_v4_017 -> gpk_v4_016_vs_017 (shared '_'-prefix written once)."""
    parts = [i.split("_") for i in its]
    k = 0
    while all(len(p) > k + 1 for p in parts) and len({p[k] for p in parts}) == 1:
        k += 1
    return "_vs_".join([its[0]] + ["_".join(p[k:]) for p in parts[1:]])


def model_summary(session, iterations=None, trials=None, name=None, out_dir=None, title=None):
    """Write the model-summary figure set for ``iterations`` of ``session`` into
    ``<session>/4_outputs/<name>/``. Returns the output folder."""
    session = os.path.abspath(session)
    cfg = _yaml(session)
    from . import muscle_style as _ms                  # project.yaml / session.yaml muscle_style
    _st = _ms.load(session)
    MUSCLE_GROUPS.clear(); MUSCLE_GROUPS.update(_st.groups)
    GROUP_COLORS.clear(); GROUP_COLORS.update(_st.group_colors)
    its = list(iterations or session_order(session, find_iterations(session)))
    if len(its) < 1:
        print("[model_summary] no iterations")
        return None
    side = _side(cfg)
    mass = float(cfg.get("body_mass") or 1.0)
    tr = trials or sorted({t for it in its for t in find_trials(session, it)})
    tr = [t for t in tr if any(_window(session, it, t) for it in its)]
    # only trials every iteration has, over the same window (2026-12-01): one iteration's mean over
    # {Gehen_01 stance, Gehen_02 full cycle} against another's over {Gehen_01} compared different things
    if not trials and len(its) > 1:
        keep, why = [], []
        for t in tr:
            w = [_window(session, it, t) for it in its]
            if any(x is None for x in w):
                why.append(f"{t} (not run for {', '.join(i for i, x in zip(its, w) if x is None)})")
            elif max(abs(x[0] - w[0][0]) + abs(x[1] - w[0][1]) for x in w) > 0.1:
                why.append(f"{t} (different windows: " + ", ".join(f"{i} {x[0]:.2f}-{x[1]:.2f}" for i, x in zip(its, w)) + ")")
            else:
                keep.append(t)
        if why:
            print("[model_summary] left out, not comparable across the iterations: " + "; ".join(why)
                  + "  (--trial names them anyway)")
        tr = keep or tr
    name = name or default_name(its)
    out = out_dir or os.path.join(session, "4_outputs", name)
    os.makedirs(out, exist_ok=True)
    st = iteration_styles(session, its)
    title = title or " vs ".join(st[i]["label"] for i in its)
    print(f"[model_summary] {len(its)} iterations x {len(tr)} trials, side {side} -> {out}")
    cv, sc = collect(session, its, tr, side, mass)
    if cv.empty:
        print("[model_summary] nothing to plot -- run the pipeline for these iterations first")
        return None
    cv.to_csv(os.path.join(out, "ms_curves.csv.gz"), index=False)
    sc.to_csv(os.path.join(out, "ms_scalars.csv"), index=False)
    fig_kinematics(cv, its, st, out, title)
    fig_agreement(sc, its, st, out, title)
    _muscle_grid(cv, its, st, out, "moment_arm_mm", "moment arm (mm)", "fig4_moment_arms.png",
                 f"Moment arms (muscles that differ most first) — {title}")
    _muscle_grid(cv, its, st, out, "norm_fibre_length", "normalised fibre length l_f / l_0 (-)",
                 "fig4b_fibre_length.png",
                 f"Normalised fibre length (rigid tendon, from MTU length + model parameters) — {title}")
    fig_jcf(cv, its, st, out, title)
    fig_ranking(session, its, st, tr, side, mass, out, title)
    fig_moment_stack(cv, its, st, out, title)
    fig_jcf_stack(cv, sc, its, st, out, title)
    fig_tradeoff(sc, its, st, out, title)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="bioscout plot model_summary",
        description="Manuscript-style figures comparing a session's iterations "
                    "-> <session>/4_outputs/<it1>_vs_<it2>/")
    ap.add_argument("path", nargs="?", default=".", metavar="SESSION_PATH")
    ap.add_argument("iterations", nargs="*", metavar="ITERATION",
                    help="iterations to compare, in this order (default: all on disk)")
    ap.add_argument("--iteration", nargs="*", metavar="A,B", help="same as the positional list")
    ap.add_argument("--trial", nargs="*", metavar="NAME[,NAME]", help="only these trials")
    ap.add_argument("--name", help="output folder name under 4_outputs (default it1_vs_it2)")
    ap.add_argument("--title", help="figure title (default: the iteration labels)")
    ap.add_argument("-o", "--out", metavar="DIR", help="output folder (overrides --name)")
    a = ap.parse_args(argv)
    sess, hits = find_session(a.path)
    if not sess:
        print("[model_summary] no single session.yaml at or below %s" % os.path.abspath(a.path))
        for h in hits or []:
            print("    " + h)
        return 2
    its = _list(a.iterations) + _list(a.iteration)
    w = model_summary(sess, its or None, _list(a.trial) or None, a.name,
                      os.path.abspath(a.out) if a.out else None, a.title)
    return 0 if w else 1


if __name__ == "__main__":
    raise SystemExit(main())
