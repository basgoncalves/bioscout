"""Sensitivity of a mew solution to its cost function (2026-12-02).

A ``<sensitivity>`` element in a setup_mew.xml lists the values to try per setting::

    <sensitivity mode="both">            <!-- one_at_a_time | grid | both -->
        <alpha>10 100 1000</alpha>
        <beta>0.1 1 10</beta>
        <passive>false true</passive>
        <max_reserve>none 1</max_reserve>
    </sensitivity>

``one_at_a_time``: the setup's own values (the baseline) plus every listed value with all other settings at
the baseline -> the INDEPENDENT effect of each setting. ``grid``: every combination of the listed values ->
the COMBINED effects. ``both``: the two together.

Every run is a normal mew run (muscle forces + joint reaction, pure Python) written to
``<trial>/muscle_forces/<mew>/sensitivity/<tag>/``, tag = a100_b1_g0_d0_z0_ea_p0_r0 (alpha, beta, gamma,
delta, zeta, effort a|f, passive 0|1, max_reserve, 0 = none). Next to them:

    sensitivity.csv            one row per run: settings, peak joint contact force, error vs in vivo, residual
    sensitivity_effects.csv    per setting and value: mean / SD of the outputs over the runs with that value
    sensitivity_pairs.csv      per pair of settings: mean in-vivo RMSE (or peak) for every pair of values
    sensitivity.png            the measured joint's contact force for each setting varied alone
    sensitivity_effects.png    main effects: output vs value, per setting
    sensitivity_best_vs_so.png the trial's SO next to the best run (lowest in-vivo RMSE): contact force + stacked contributions
    sensitivity_contributions.csv / .png   what each muscle group adds to the measured joint's contact force in
                               every run (BW): at the instant of that run's peak force, and the mean over the trial
"""
from __future__ import annotations

import itertools
import os
import shutil
import xml.etree.ElementTree as ET

import numpy as np

from .setup_xml import DEFAULTS, WEIGHTS

PARAMS = ("alpha", "beta", "gamma", "delta", "zeta", "effort", "passive", "max_reserve", "tendon_stiffness",
          "rho", "zeta_hip", "zeta_knee", "zeta_ankle", "emg_filter")
#: emg_filter (an input, not a solver weight): low-pass (Hz) of the EMG envelope the EMG-tracking term uses, made from
#: the trial's emg.mot; 0 = the trial's own emg_filtered_normalised.mot. Its runs track EMG (gamma 0 -> EMG_GAMMA).
EMG_GAMMA = 30.0
MODES = ("one_at_a_time", "grid", "both")
#: what is kept of each run (the rest of a mew run's outputs is removed: hundreds of runs)
KEEP = ("setup_mew.xml", "MuscleForces.sto", "Activations.sto", "Reserves.sto", "JRA_ReactionLoads.sto",
        "JRA_ReactionLoads_contrib.sto", "MTULengths.sto", "FibreLengths.sto", "TendonLengths.sto", "out.log",
        "NormFibreLengths.sto", "MuscleForcesActive.sto", "MuscleForcesPassive.sto")      # the viewer's muscle views


def _parse(k, s):
    s = s.strip().lower()
    if k == "effort":
        if s not in ("activation", "force", "moment"):
            raise ValueError(f"sensitivity effort: activation, force or moment, not {s!r}")
        return s
    if k == "tendon":                                  # older files: rigid | compliant -> tendon_stiffness rigid | 1
        s = {"stiff": "rigid", "elastic": "compliant"}.get(s, s)
        if s not in ("rigid", "compliant"):
            raise ValueError(f"sensitivity tendon: rigid or compliant, not {s!r}")
        return "rigid" if s == "rigid" else 1.0
    if k == "tendon_stiffness":
        from .setup_xml import RIGID
        return "rigid" if s in RIGID else float(s)
    if k == "passive":
        return s in ("true", "1", "yes")
    if k == "max_reserve":
        return None if s in ("none", "", "0") else float(s)          # 0 / none = NO cap (unbounded reserves)
    return float(s)


def read_sensitivity(path):
    """setup_mew.yaml / project sensitivity .yaml / older setup_mew.xml -> {"mode", "values": {setting: [values]},
    "folder"} or None when it has no sensitivity values."""
    from bioscout.setupfile import is_yaml, step
    if is_yaml(path):
        _b, vals, mode, folder = step(path, "mew")
        if not vals:
            return None
        if mode not in MODES:
            raise ValueError(f"{path}: sensitivity mode must be one of {', '.join(MODES)}, not {mode!r}")
        out = {}
        for k, vs in vals.items():
            if k == "tendon":
                vs = [_parse(k, str(x)) for x in (vs if isinstance(vs, (list, tuple)) else [vs])]
                out["tendon_stiffness"] = list(dict.fromkeys(out.get("tendon_stiffness", []) + vs))
                continue
            if k not in PARAMS:
                raise ValueError(f"{path}: unknown sensitivity setting {k!r}; known: {', '.join(PARAMS)}")
            v = []
            for s in (vs if isinstance(vs, (list, tuple)) else [vs]):
                x = _parse(k, "none" if s is None else str(s))
                if x not in v:
                    v.append(x)
            out[k] = v
        return {"mode": mode, "values": out, "folder": folder}
    tool = ET.parse(path).getroot().find("MewTool")
    el = tool.find("sensitivity") if tool is not None else None
    if el is None:
        return None
    mode = (el.get("mode") or "one_at_a_time").strip().lower()
    if mode not in MODES:
        raise ValueError(f"{path}: sensitivity mode must be one of {', '.join(MODES)}, not {mode!r}")
    vals = {}
    for c in el:
        if not isinstance(c.tag, str):
            continue
        if c.tag == "tendon":
            vals["tendon_stiffness"] = list(dict.fromkeys(vals.get("tendon_stiffness", [])
                                                          + [_parse("tendon", x) for x in (c.text or "").split()]))
            continue
        if c.tag not in PARAMS:
            raise ValueError(f"{path}: <sensitivity> has an unknown setting <{c.tag}>; known: {', '.join(PARAMS)}")
        v = []
        for s in (c.text or "").replace(",", " ").split():
            x = _parse(c.tag, s)
            if x not in v:
                v.append(x)
        if v:
            vals[c.tag] = v
    if not vals:
        raise ValueError(f"{path}: <sensitivity> lists no values")
    folder = (el.get("folder") or "sensitivity").strip()          # <sensitivity folder="sensitivity2">: a second set (2026-12-03)
    if not folder or os.sep in folder or "/" in folder or folder in (".", ".."):
        raise ValueError(f"{path}: sensitivity folder must be a plain folder name, not {folder!r}")
    return {"mode": mode, "values": vals, "folder": folder}


#: layout of a sensitivity folder (2026-12-03): the runs, the figures and the tables apart
RUNS, FIGS, TABS = "iterations", "figures", "results"


def _runs(sens):
    return os.path.join(sens, RUNS)


def _fig(sens, name):
    os.makedirs(os.path.join(sens, FIGS), exist_ok=True)
    return os.path.join(sens, FIGS, name)


def _tab(sens, name):
    os.makedirs(os.path.join(sens, TABS), exist_ok=True)
    return os.path.join(sens, TABS, name)


def _migrate(sens, say=print):
    """Older flat layout (runs, csv and png directly in the folder) -> iterations/ figures/ results/."""
    if not os.path.isdir(sens):
        return
    moved = 0
    for f in os.listdir(sens):
        p = os.path.join(sens, f)
        if f in (RUNS, FIGS, TABS):
            continue
        if os.path.isdir(p) and os.path.isfile(os.path.join(p, "setup_mew.xml")):
            os.makedirs(_runs(sens), exist_ok=True)
            dst = os.path.join(_runs(sens), f)
            if not os.path.exists(dst):
                shutil.move(p, dst); moved += 1
        elif f.startswith("sensitivity") and f.endswith((".csv", ".png")):
            dst = _fig(sens, f) if f.endswith(".png") else _tab(sens, f)
            if os.path.exists(dst):
                continue
            shutil.move(p, dst); moved += 1
    if moved:
        say(f"  [mew sensitivity] {os.path.basename(sens)}: {moved} file(s)/run(s) moved into {RUNS}/ {FIGS}/ {TABS}/")


def _num(v):
    return f"{float(v):g}".replace(".", "p").replace("-", "m")


def tag(s):
    """Folder name of a run: a100_b1_g0_d0p5_z0_ea_p1_r0."""
    return (f"a{_num(s['alpha'])}_b{_num(s['beta'])}_g{_num(s['gamma'])}_d{_num(s['delta'])}_z{_num(s['zeta'])}"
            f"_e{s['effort'][0]}_p{int(bool(s['passive']))}_r{_num(s['max_reserve'] or 0)}"
            + ("" if str(s.get("tendon_stiffness", "rigid")) == "rigid" else          # rigid keeps the old folder names
               "_tc" + (f"_k{_num(s['tendon_stiffness'])}" if float(s["tendon_stiffness"]) != 1.0 else ""))
            + "".join(f"_{c}{_num(s.get(k, 1.0))}" for k, c in (("rho", "q"), ("zeta_hip", "zh"), ("zeta_knee", "zk"), ("zeta_ankle", "za"))
                      if float(s.get(k, 1.0)) != 1.0)                     # only when not 1: old folder names stay
            + (f"_ef{_num(s['emg_filter'])}" if float(s.get("emg_filter") or 0) else ""))


def designs(base, spec):
    """The runs of a sensitivity analysis: [(settings, kind)], kind = baseline | one_at_a_time | grid. No duplicates."""
    base = dict(base or {})
    if "tendon" in base:                                  # (tendon, stiffness) of a read setup -> the one setting
        base["tendon_stiffness"] = "rigid" if str(base.pop("tendon")).lower() == "rigid" else float(base.get("tendon_stiffness") or 1.0)
    base = {**DEFAULTS, **{k: v for k, v in base.items() if k in DEFAULTS}, "emg_filter": float(base.get("emg_filter") or 0)}
    out, seen = [], set()

    def add(s, kind):
        # each form has its own weight: alpha only without reserves, rho only with them -> the other is
        # held at its default, so a value of it that cannot act gives no run (it would repeat another one)
        s = dict(s)
        if float(s.get("emg_filter") or 0) and not float(s.get("gamma") or 0):
            s["gamma"] = EMG_GAMMA                        # an EMG filter only acts where EMG is tracked
        if s.get("max_reserve"):
            s["alpha"] = DEFAULTS["alpha"]
        else:
            s["rho"] = DEFAULTS["rho"]
        t = tag(s)
        if t not in seen:
            seen.add(t)
            out.append((dict(s), kind))

    add(base, "baseline")
    if spec["mode"] in ("one_at_a_time", "both"):
        for k, vs in spec["values"].items():
            for v in vs:
                add({**base, k: v}, "one_at_a_time")
    if spec["mode"] in ("grid", "both"):
        keys = list(spec["values"])
        for combo in itertools.product(*(spec["values"][k] for k in keys)):
            add({**base, **dict(zip(keys, combo))}, "grid")
    return out


def _one(job):
    """One run (a separate process when jobs > 1). -> (tag, error or None)."""
    trial_dir, model, mass, sub, s, keep = job
    from .pipeline import analyse_trial
    try:
        ef = float(s.get("emg_filter") or 0)
        os.environ.pop("BIOSCOUT_MEW_EMG", None)
        if ef:                                                   # this run's EMG envelope (read by discover_trial)
            os.environ["BIOSCOUT_MEW_EMG"] = emg_envelope_file(trial_dir, ef)
        o = analyse_trial(trial_dir, model, mass=mass, jcf=True, plot=False, compare=False, verbose=False,
                          out_name=sub[0], out_subdir=sub[1],
                          weights={k: s[k] for k in WEIGHTS}, effort=s["effort"], passive=s["passive"],
                          max_reserve=s["max_reserve"],
                          tendon="rigid" if str(s.get("tendon_stiffness", "rigid")) == "rigid" else "compliant",
                          tendon_stiffness=1.0 if str(s.get("tendon_stiffness", "rigid")) == "rigid" else float(s["tendon_stiffness"]),
                          jra_engine=os.environ.get("BIOSCOUT_JRA_ENGINE", "pyosim"))      # the iteration's engine (2026-12-04)
        d = o["out_dir"]
        for f in os.listdir(d):
            if keep and f not in keep:
                p = os.path.join(d, f)
                (shutil.rmtree if os.path.isdir(p) else os.remove)(p)
        return os.path.basename(d), o.get("jcf_error")
    except Exception as e:                                       # noqa: BLE001
        return tag(s), f"{type(e).__name__}: {e}"


def emg_envelope_file(trial_dir, cutoff):
    """<session>/2_experimental/<trial>/emg_lp<cutoff>.mot: |emg.mot - mean| low-passed at ``cutoff`` Hz (4th-order zero
    lag), each channel scaled to the peak of the trial's own emg_filtered_normalised.mot, so only the filtering changes
    and the normalisation stays. emg.mot is stored at the motion rate here, so the band-pass of a raw EMG cannot be
    redone: this varies the envelope's low-pass only. -> the file (made once)."""
    from scipy.signal import butter, filtfilt
    from .bioscout_adapter import experimental_dir
    exp = experimental_dir(trial_dir)
    raw, ref = os.path.join(exp, "emg.mot"), os.path.join(exp, "emg_filtered_normalised.mot")
    out = os.path.join(exp, f"emg_lp{_num(cutoff)}.mot")
    if os.path.isfile(out):
        return out
    rc, R = _read_sto(raw)
    fc, F = _read_sto(ref)
    t = R[:, rc.index("time")]
    fs = 1.0 / float(np.median(np.diff(t)))
    if cutoff >= 0.5 * fs:
        raise ValueError(f"emg_filter {cutoff:g} Hz is not below the EMG file's Nyquist frequency ({0.5 * fs:.0f} Hz)")
    b, a = butter(2, cutoff / (0.5 * fs))
    cols, data = ["time"], [t]
    for k, c in enumerate(rc):
        if c == "time":
            continue
        e = filtfilt(b, a, np.abs(R[:, k] - R[:, k].mean()))
        e = np.maximum(e, 0)
        pk = float(F[:, fc.index(c)].max()) if c in fc else 1.0
        cols.append(c); data.append(e * (pk / e.max() if e.max() > 0 else 0))
    from bioscout.pyosim.io import write_mot
    write_mot(out, cols, np.column_stack(data), name=f"EMG envelope, low-pass {cutoff:g} Hz", degrees=False)
    return out


def _read_sto(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        L = fh.read().splitlines()
    i = next(k for k, l in enumerate(L) if l.strip().lower() == "endheader")
    cols = L[i + 1].split("\t")
    data = np.array([[float(x) for x in l.split()] for l in L[i + 2:] if l.strip()])
    return cols, data


def _invivo(trial_dir, joint):
    """(time, |F| in BW) of the measured joint from 2_experimental/<trial>/invivo_jcf.mot, or None."""
    from .bioscout_adapter import experimental_dir
    try:
        e = experimental_dir(trial_dir)
        p = os.path.join(e, "invivo_jcf.mot") if e else None
        if not p or not os.path.isfile(p):
            return None
        cols, d = _read_sto(p)
        c = next((k for k, n in enumerate(cols) if n.lower() == f"{joint}_measured_f_bw"), None)
        return None if c is None else (d[:, cols.index("time")], d[:, c])
    except Exception:                                            # noqa: BLE001
        return None


def summarise(sens_dir, trial_dir, runs, body_mass, joints=("hip_r", "hip_l", "knee_r", "knee_l"), say=print):
    """Tables and figures over the runs in ``sens_dir``. ``runs``: [(settings, kind)]. -> the files written."""
    import pandas as pd
    from . import jcf as _jcf
    from .bioscout_adapter import find_session_dir
    side, mj = "r", "hip"
    try:
        import yaml
        cfg = yaml.safe_load(open(os.path.join(find_session_dir(trial_dir), "session.yaml"), encoding="utf-8")) or {}
        side, mj = str(cfg.get("instrumented_side") or "r"), str(cfg.get("instrumented_joint") or "hip")
    except Exception:                                            # noqa: BLE001
        pass
    target = f"{mj}_{side}"
    iv = _invivo(trial_dir, mj)
    rows, curves = [], {}
    for s, kind in runs:
        tg = tag(s)
        d = os.path.join(_runs(sens_dir), tg)
        row = {"run": tg, "kind": kind, **{k: s[k] for k in PARAMS}}
        row["max_reserve"] = s["max_reserve"] or 0.0
        try:
            for j in joints:
                try:
                    t, bw = _jcf.contact_force_magnitude(os.path.join(d, "JRA_ReactionLoads.sto"), j, body_mass)
                except KeyError:
                    continue
                row[f"{j}_peak_BW"] = float(np.max(bw))
                row[f"{j}_mean_BW"] = float(np.mean(bw))
                if j == target:
                    curves[tg] = (np.asarray(t, float), np.asarray(bw, float))
                    if iv is not None:
                        ref = np.interp(t, iv[0], iv[1])
                        ok = (t >= iv[0][0]) & (t <= iv[0][-1])
                        if ok.sum() > 3:
                            e = bw[ok] - ref[ok]
                            row["invivo_rmse_BW"] = float(np.sqrt(np.mean(e ** 2)))
                            row["invivo_peak_error_BW"] = float(np.max(bw[ok]) - np.max(ref[ok]))
                            ss = float(np.sum((ref[ok] - ref[ok].mean()) ** 2))
                            row["invivo_r2"] = float(1 - np.sum(e ** 2) / ss) if ss > 0 else np.nan
            c, r = _read_sto(os.path.join(d, "Reserves.sto"))
            row["mean_abs_residual_Nm"] = float(np.mean(np.abs(r[:, 1:])))
            row["peak_abs_residual_Nm"] = float(np.max(np.abs(r[:, 1:])))
            c, a = _read_sto(os.path.join(d, "Activations.sto"))
            row["mean_activation"] = float(np.mean(a[:, 1:]))
            c, f = _read_sto(os.path.join(d, "MuscleForces.sto"))
            row["mean_total_muscle_force_BW"] = float(np.mean(np.sum(f[:, 1:], axis=1)) / (body_mass * 9.80665)) if body_mass else np.nan
        except Exception as e:                                   # noqa: BLE001
            row["error"] = f"{type(e).__name__}: {e}"
        rows.append(row)
    df = pd.DataFrame(rows)
    written = []
    p = _tab(sens_dir, "sensitivity.csv"); df.to_csv(p, index=False); written.append(p)
    outs = [c for c in (f"{target}_peak_BW", "invivo_rmse_BW", "invivo_peak_error_BW", "invivo_r2", "mean_abs_residual_Nm",
                        "mean_activation", "mean_total_muscle_force_BW") if c in df]
    varied = [k for k in PARAMS if df[k].nunique() > 1]
    # main effects: per setting and value, over every run with that value (grid) / the one-at-a-time runs
    eff = []
    for k in varied:
        for v, g in df.groupby(k, dropna=False):
            eff.append({"setting": k, "value": v, "n_runs": len(g),
                        **{f"{o}_mean": g[o].mean() for o in outs}, **{f"{o}_sd": g[o].std(ddof=0) for o in outs}})
    if eff:
        p = _tab(sens_dir, "sensitivity_effects.csv"); pd.DataFrame(eff).to_csv(p, index=False); written.append(p)
    metric = "invivo_rmse_BW" if "invivo_rmse_BW" in df else f"{target}_peak_BW"
    grid = df[df["kind"].isin(("grid",))] if (df["kind"] == "grid").any() else df
    pairs = []
    for a, b in itertools.combinations(varied, 2):
        if metric not in grid:
            break
        for (va, vb), g in grid.groupby([a, b], dropna=False):
            if len(g):
                pairs.append({"setting_1": a, "value_1": va, "setting_2": b, "value_2": vb, "n_runs": len(g),
                              f"{metric}_mean": g[metric].mean(), f"{metric}_min": g[metric].min()})
    if pairs:
        p = _tab(sens_dir, "sensitivity_pairs.csv"); pd.DataFrame(pairs).to_csv(p, index=False); written.append(p)
    try:                                         # linear model of the outputs on the settings (bioscout.stats)
        from bioscout.stats import effects_report
        written += effects_report(df, ["invivo_rmse_BW", f"{target}_peak_BW", "peak_abs_residual_Nm"], varied, os.path.join(sens_dir, FIGS),
                                  interactions=(df["kind"] == "grid").any(), title=f"mew sensitivity, {target}",
                                  csv_dir=os.path.join(sens_dir, TABS))
    except Exception as e:                                       # noqa: BLE001
        say(f"      ! sensitivity_model skipped ({type(e).__name__}: {e})")
    try:
        written += _contributions(sens_dir, runs, target, body_mass, curves, iv)
    except Exception as e:                                       # noqa: BLE001
        say(f"      ! sensitivity contributions skipped ({type(e).__name__}: {e})")
    try:
        so = None                                # the trial's SO joint contact force, drawn red for reference (2026-12-03)
        try:
            _so = os.path.join(trial_dir, "joint_contact_forces", "jra_so.sto")
            if os.path.isfile(_so):
                so = _jcf.contact_force_magnitude(_so, target, body_mass)
        except Exception:                                        # noqa: BLE001
            so = None
        written += _figures(sens_dir, df, curves, iv, runs, varied, outs, target, so=so)
    except Exception as e:                                       # noqa: BLE001
        say(f"      ! sensitivity figures skipped ({type(e).__name__}: {e})")
    try:
        written += _best_vs_so(sens_dir, trial_dir, df, target, body_mass, iv)
    except Exception as e:                                       # noqa: BLE001
        say(f"      ! sensitivity_best_vs_so.png skipped ({type(e).__name__}: {e})")
    if metric in df and df[metric].notna().any():
        best = df.loc[df["run"] == _best(df, metric)].iloc[0] if metric == "invivo_rmse_BW" else None
        if best is not None:
            say(f"      lowest in-vivo RMSE with reserves <= {BEST_MAX_RESIDUAL:g} N m: {best['run']}  ({best[metric]:.2f} BW, peak {best.get(target + '_peak_BW', float('nan')):.2f} BW)")
    return written


#: muscle-group colours of the summary pages' contribution plots (plot/summary_web)
_GROUP_COLOURS = {"Intersegmental": "#b5a57c", "Adductors": "#2ab7ca", "Gluteus_maximus": "#b04fc4", "Gluteus_med+min": "#5b8fd0",
                  "Hamstrings": "#6a1b7a", "Iliopsoas": "#ee6c2f", "Rectus_femoris": "#237a4b", "Triceps_surae": "#b3123c",
                  "Vasti": "#58c26a", "Other_muscles": "#cfcfcf", "Ligaments": "#12a08a", "Reserve_actuators": "#555555"}


def _contributions(sens_dir, runs, target, body_mass, curves, iv):
    """Muscle-group contributions to the measured joint's contact force, per run (JRA_ReactionLoads_contrib.sto,
    N projected on |F|): a table and a stacked-bar figure, at each run's peak and as the mean over the trial."""
    import pandas as pd
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    bw = (body_mass or 0) * 9.80665 or 1.0
    unit = "BW" if body_mass else "N"
    base = next(s for s, kind in runs if kind == "baseline")
    rows = []
    for s, kind in runs:
        tg = tag(s)
        f = os.path.join(_runs(sens_dir), tg, "JRA_ReactionLoads_contrib.sto")
        if not os.path.isfile(f):
            continue
        cols, d = _read_sto(f)
        idx = {c.split("|", 1)[1]: k for k, c in enumerate(cols) if c.startswith(target + "|")}
        if not idx:
            continue
        tot = sum(d[:, k] for k in idx.values())
        ip = int(np.argmax(tot))
        changed = [f"{k}={s[k]}" for k in PARAMS if s[k] != base[k]]
        row = {"run": tg, "kind": kind, "changed": ", ".join(changed) or "baseline",
               "peak_time_pct": 100.0 * ip / max(1, len(tot) - 1), f"total_at_peak_{unit}": tot[ip] / bw, f"total_mean_{unit}": tot.mean() / bw}
        for g, k in idx.items():
            row[f"{g}_at_peak_{unit}"] = d[ip, k] / bw
            row[f"{g}_mean_{unit}"] = d[:, k].mean() / bw
        rows.append(row)
    if not rows:
        return []
    df = pd.DataFrame(rows)
    written = [_tab(sens_dir, "sensitivity_contributions.csv")]
    df.to_csv(written[0], index=False)
    groups = [c[:-len(f"_at_peak_{unit}")] for c in df.columns if c.endswith(f"_at_peak_{unit}") and not c.startswith("total_")]
    groups.sort(key=lambda g: -abs(df[f"{g}_mean_{unit}"]).mean())
    show = df if len(df) <= 40 else pd.concat([df[df["kind"] != "grid"], df[df["kind"] == "grid"].nsmallest(40 - int((df["kind"] != "grid").sum()), f"total_at_peak_{unit}")])
    labels = [c if len(show) <= 40 and (show["kind"] != "grid").all() else r for c, r in zip(show["changed"], show["run"])]
    fig, axs = plt.subplots(1, 2, figsize=(max(11, 0.55 * len(show) + 5) , 6.2), sharey=False)
    x = np.arange(len(show))
    for ax, suf, ttl in ((axs[0], f"_at_peak_{unit}", "at each run's peak contact force"), (axs[1], f"_mean_{unit}", "mean over the trial")):
        pos, neg = np.zeros(len(show)), np.zeros(len(show))
        for g in groups:
            v = show[g + suf].to_numpy(float)
            b = np.where(v >= 0, pos, neg)
            ax.bar(x, v, bottom=b, color=_GROUP_COLOURS.get(g, "#999999"), width=0.8, label=g.replace("_", " "), edgecolor="white", linewidth=0.3)
            pos += np.where(v >= 0, v, 0); neg += np.where(v < 0, v, 0)
        ax.plot(x, show["total" + suf].to_numpy(float), "k_", ms=14, mew=2, label="total |JCF|")
        if iv is not None and curves:
            t = next(iter(curves.values()))[0]
            ref = np.interp(t, iv[0], iv[1])
            ax.axhline(ref.max() if "peak" in suf else ref.mean(), color="k", ls="--", lw=1.2, label="in vivo" + (" peak" if "peak" in suf else " mean"))
        ax.set_xticks(x); ax.set_xticklabels(labels, rotation=60, ha="right", fontsize=8)
        ax.set_ylabel(f"{target} contact force ({unit})"); ax.set_title(ttl, fontsize=10); ax.axhline(0, color="k", lw=0.6)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=min(7, len(l)), fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.955))
    fig.suptitle(f"mew sensitivity: muscle-group contributions to the {target} contact force, per run (label = what differs from the baseline)", fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    p = _fig(sens_dir, "sensitivity_contributions.png"); fig.savefig(p, dpi=130); plt.close(fig); written.append(p)
    return written


#: SO contribution sources (joint_contact_forces/contributions/so.sto, side prefix removed) -> the mew groups above
_SO_GROUPS = {"Gluteus_maximus": "Gluteus_maximus", "Gluteus_medius": "Gluteus_med+min", "Gluteus_minimus": "Gluteus_med+min",
              "Adductor_Magnus": "Adductors", "Adductors_(l/b/gr)": "Adductors", "Biceps_Femoris": "Hamstrings",
              "Semimembranosus": "Hamstrings", "Semitendinosus": "Hamstrings", "Rectus_Femoris": "Rectus_femoris", "Vasti": "Vasti",
              "Gastrocnemius": "Triceps_surae", "Soleus": "Triceps_surae", "Iliopsoas": "Iliopsoas"}


def _so_groups(path, target):
    """so.sto (per source, <joint>/<source>/along in N) -> (time, {group: N}) for ``target``, in the mew groups.
    As in pyosim.jra: a source outside the groups that reaches 2 % of |F| keeps its own name."""
    from bioscout.pyosim.jra import _split_other
    cols, d = _read_sto(path)
    other = {}
    side = target.rsplit("_", 1)[-1].upper()                    # hip_r -> R: the other leg's muscles go to Other_muscles
    out = {}
    for k, c in enumerate(cols):
        p = c.split("/")
        if len(p) != 3 or p[0] != target or p[2] != "along":
            continue
        src = p[1]
        if src.startswith("Non-muscle"):
            g = "Intersegmental"
        elif src == "Reserve_actuators":
            g = src
        else:
            g = _SO_GROUPS.get(src[2:], "Other_muscles") if src.startswith(side + "_") else "Other_muscles"
        if g == "Other_muscles":
            mine = src.startswith(side + "_") or src.endswith("_" + side.lower())      # this leg; the rest = one band
            nm = (src[2:] if src[:2] in ("R_", "L_") else src[:-2]) if mine else "Other_leg"
            other[nm] = other.get(nm, 0.0) + d[:, k]
        else:
            out[g] = out.get(g, 0.0) + d[:, k]
    if other:
        own, rest = _split_other(other, sum(out.values()) + sum(other.values()))
        out.update(own)
        if np.any(rest):
            out["Other_muscles"] = rest
    return d[:, cols.index("time")], out


def _stack(ax, x, grp, order, colour):
    """Stacked bands that split at 0; returns the sum of the bands."""
    pos, neg, tot = np.zeros(len(x)), np.zeros(len(x)), np.zeros(len(x))
    for g in order:
        if g not in grp:
            continue
        v = np.asarray(grp[g], float)
        tot += v
        up, dn = np.clip(v, 0, None), np.clip(v, None, 0)
        ax.fill_between(x, pos, pos + up, color=colour.get(g, "#999999"), lw=0, label=g.replace("_", " "))
        if dn.min() < 0:
            ax.fill_between(x, neg + dn, neg, color=colour.get(g, "#999999"), lw=0)
        pos += up; neg += dn
    return tot


#: a run counts as "best" only if its muscles make the moments: peak unmatched moment (reserve) at most this, N m
BEST_MAX_RESIDUAL = 5.0


def _best(df, metric="invivo_rmse_BW"):
    """Lowest in-vivo RMSE among runs whose peak reserve <= BEST_MAX_RESIDUAL (else among all runs; else the baseline)."""
    if metric not in df or not df[metric].notna().any():
        return str(df.loc[df["kind"] == "baseline", "run"].iloc[0])
    ok = df[df[metric].notna()]
    if "peak_abs_residual_Nm" in ok:
        good = ok[ok["peak_abs_residual_Nm"] <= BEST_MAX_RESIDUAL]
        if len(good):
            ok = good
    return str(ok.loc[ok[metric].idxmin(), "run"])


def _cols_of(trial_dir, sens_dir, df, metric="invivo_rmse_BW"):
    """The figures' columns: SO, the trial's own mew (if any), the best sensitivity run -> [(key, title)], best."""
    best = _best(df, metric)
    cols = [("so", "SO (OpenSim static optimisation)")]
    if os.path.isfile(os.path.join(trial_dir, "joint_contact_forces", "contributions", "mew.sto")):
        lab = "mew, the iteration's own setup"
        try:
            from .setup_xml import read_setup
            r = read_setup(os.path.join(trial_dir, "muscle_forces", "mew", "setup_mew.xml"))
            lab += "\n(" + ", ".join(f"{k} {v:g}" for k, v in r["weights"].items()) + f", effort {r['effort']}, passive {str(r['passive']).lower()})"
        except Exception:                                        # noqa: BLE001
            pass
        cols.append(("own", lab))
    # the actual best (lowest in-vivo RMSE, whatever its reserves), then the best with low reserves (2026-12-03)
    top = str(df.loc[df[metric].idxmin(), "run"]) if metric in df and df[metric].notna().any() else best
    res = lambda r: (lambda v: f", peak reserve {float(v.iloc[0]):.0f} N m" if len(v) and np.isfinite(v.iloc[0]) else "")(
        df.loc[df["run"] == r, "peak_abs_residual_Nm"] if "peak_abs_residual_Nm" in df else df.loc[[]])
    if top != best:
        cols.append(("run:" + top, f"mew, best run (any reserves{res(top)}):\n{top}"))
    cols.append(("run:" + best, f"mew, best run with reserves <= {BEST_MAX_RESIDUAL:g} N m{res(best)}:\n{best}"))
    return cols, best


def _legend(fig, axs):
    h = {}
    for ax in np.ravel(axs):
        for hh, ll in zip(*ax.get_legend_handles_labels()):
            h.setdefault(ll, hh)
    fig.legend(list(h.values()), list(h), loc="upper center", ncol=min(8, len(h)), fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.995))


def _best_vs_so(sens_dir, trial_dir, df, target, body_mass, iv, metric="invivo_rmse_BW"):
    """sensitivity_best_vs_so.png: hip / knee / ankle contact force (rows) with the muscle-group contributions stacked,
    for SO, the trial's own mew and the best mew run (columns; best = lowest in-vivo RMSE, else the baseline).
    In vivo (dashed) on the measured joint's row (2026-12-03)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    so = os.path.join(trial_dir, "joint_contact_forces", "contributions", "so.sto")
    if not os.path.isfile(so):
        raise FileNotFoundError(f"no SO contributions ({so}): run the so stage first")
    cols, best = _cols_of(trial_dir, sens_dir, df, metric)
    side = target.rsplit("_", 1)[-1]
    joints = [f"{j}_{side}" for j in ("hip", "knee", "ankle")]
    src = {"so": so, "own": os.path.join(trial_dir, "joint_contact_forces", "contributions", "mew.sto")}

    def data(key, j):
        if key.startswith("run:"):
            bc, bd = _read_sto(os.path.join(_runs(sens_dir), key[4:], "JRA_ReactionLoads_contrib.sto"))
            return bd[:, bc.index("time")], {c.split("|", 1)[1]: bd[:, k] for k, c in enumerate(bc) if c.startswith(j + "|")}
        return _so_groups(src[key], j)
    D = {(k, j): data(k, j) for k, _ in cols for j in joints}
    bw = (body_mass or 0) * 9.80665 or 1.0
    unit = "BW" if body_mass else "N"
    tail = ("Other_muscles", "Ligaments", "Reserve_actuators")
    allg = {g for v in D.values() for g in v[1]}
    order = [g for g in _GROUP_COLOURS if g not in tail and g in allg]
    extra = sorted(allg - set(_GROUP_COLOURS) - {"Other_leg"})
    order += extra + (["Other_leg"] if "Other_leg" in allg else []) + [g for g in tail if g in allg]
    from bioscout.plot.muscle_style import MuscleStyle
    _st = MuscleStyle()
    colour = {**{g: _st.color(g) for g in extra}, **_GROUP_COLOURS, "Other_leg": "#c9d6c3"}
    fig, axs = plt.subplots(len(joints), len(cols), figsize=(6.3 * len(cols), 3.6 * len(joints) + 1.4), sharex=True, sharey="row", squeeze=False)
    for r, j in enumerate(joints):
        for c, (key, ttl) in enumerate(cols):
            ax = axs[r][c]; t, grp = D[(key, j)]
            x = 100 * (t - t[0]) / (t[-1] - t[0])
            tot = _stack(ax, x, {g: v / bw for g, v in grp.items()}, order, colour)
            ax.plot(x, tot, "k-", lw=1.8, label="total |JCF|")
            note = f"peak {tot.max():.2f} {unit}"
            if iv is not None and j == target:
                ref = np.interp(t, iv[0], iv[1])
                ax.plot(x, ref, "k--", lw=1.4, label="in vivo")
                ok = (t >= iv[0][0]) & (t <= iv[0][-1])
                if body_mass and ok.sum() > 3:
                    note += f", RMSE vs in vivo {np.sqrt(np.mean((tot[ok] - ref[ok]) ** 2)):.2f} BW"
            ax.set_title((f"{ttl}\n" if r == 0 else "") + f"{j}: {note}", fontsize=9)
            ax.axhline(0, color="k", lw=0.6); ax.set_xlim(0, 100)
            if c == 0:
                ax.set_ylabel(f"{j} contact force ({unit})")
            if r == len(joints) - 1:
                ax.set_xlabel("% of trial window")
    _legend(fig, axs)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    p = _fig(sens_dir, "sensitivity_best_vs_so.png"); fig.savefig(p, dpi=130); plt.close(fig)
    written = [p]
    try:
        written += _moments_vs_so(sens_dir, trial_dir, cols, best, side, body_mass)
    except Exception as e:                                       # noqa: BLE001
        print(f"      ! sensitivity_muscle_moments.png skipped ({type(e).__name__}: {e})")
    return written


def _moments_vs_so(sens_dir, trial_dir, cols, best, side, body_mass):
    """sensitivity_muscle_moments.png: the same columns, rows = hip flexion / adduction / rotation, knee angle /
    adduction (where the model has it), ankle angle; the muscle groups' moments stacked, inverse dynamics solid.
    SO and the trial's own mew: their _MuscleMoments_<dof>.sto; the best run: its MuscleForces.sto x the
    trial's moment arms (muscle_analysis). Reserves are not in the stacks (2026-12-03)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from bioscout.plot.muscle_style import MuscleStyle
    from bioscout.pyosim.jra import _split_other
    st = MuscleStyle()
    MA = os.path.join(trial_dir, "muscle_analysis")
    dofs = [d for d in ("hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "knee_adduction", "ankle_angle")
            if os.path.isfile(os.path.join(MA, f"_MuscleAnalysis_MomentArm_{d}_{side}.sto"))]
    idc, idd = _read_sto(os.path.join(trial_dir, "external_biomechanics", "inverse_dynamics.sto"))
    kg = float(body_mass) if body_mass else 1.0
    unit = "N m/kg" if body_mass else "N m"
    dirs = {"so": os.path.join(trial_dir, "muscle_forces", "so"), "own": os.path.join(trial_dir, "muscle_forces", "mew")}

    def per_muscle(key, q):
        if key.startswith("run:"):
            fc, fd = _read_sto(os.path.join(_runs(sens_dir), key[4:], "MuscleForces.sto"))
            ac, ad = _read_sto(os.path.join(MA, f"_MuscleAnalysis_MomentArm_{q}.sto"))
            t = fd[:, 0]
            return t, {m: fd[:, k] * np.interp(t, ad[:, 0], ad[:, ac.index(m)]) for k, m in enumerate(fc) if m in ac and m != "time"}
        c, d = _read_sto(os.path.join(dirs[key], f"_MuscleMoments_{q}.sto"))
        return d[:, 0], {m: d[:, k] for k, m in enumerate(c) if m != "time"}

    D, allg = {}, set()
    for d in dofs:
        q = f"{d}_{side}"
        for key, _ in cols:
            try:
                t, mm = per_muscle(key, q)
            except Exception:                                    # noqa: BLE001
                continue
            grp, other = {}, {}
            for m, v in mm.items():
                if not np.any(v):
                    continue
                g = st.group_of(m)
                if g == "Other muscles":
                    other[m[:-2] if m.endswith(("_r", "_l")) else m] = v
                else:
                    grp[g] = grp.get(g, 0) + v
            if other:
                ref = np.abs(sum(grp.values(), np.zeros(len(t)))) + sum(np.abs(v) for v in other.values())
                own, rest = _split_other(other, ref)
                grp.update(own)
                if np.any(rest):
                    grp["Other muscles"] = rest
            D[(key, d)] = (t, {g: v / kg for g, v in grp.items()})
            allg |= set(grp)
    order = [g for g in st.order() if g in allg and g != "Other muscles"]
    order += sorted(allg - set(order) - {"Other muscles"}) + (["Other muscles"] if "Other muscles" in allg else [])
    colour = {g: st.color(g) for g in order}
    fig, axs = plt.subplots(len(dofs), len(cols), figsize=(6.3 * len(cols), 2.7 * len(dofs) + 1.4), sharex=True, sharey="row", squeeze=False)
    for r, d in enumerate(dofs):
        q = f"{d}_{side}"
        for c, (key, ttl) in enumerate(cols):
            ax = axs[r][c]
            if (key, d) not in D:
                ax.set_axis_off(); continue
            t, grp = D[(key, d)]
            x = 100 * (t - t[0]) / (t[-1] - t[0])
            tot = _stack(ax, x, grp, order, colour)
            ax.plot(x, tot, color="0.35", lw=1.2, ls=":", label="sum of muscles")
            note = ""
            if f"{q}_moment" in idc:
                idm = np.interp(t, idd[:, 0], idd[:, idc.index(f"{q}_moment")]) / kg
                ax.plot(x, idm, "k-", lw=1.6, label="inverse dynamics")
                note = f"  RMSE muscles vs ID {np.sqrt(np.mean((tot - idm) ** 2)):.3f} {unit}"
            ax.set_title((f"{ttl}\n" if r == 0 else "") + q + note, fontsize=9)
            ax.axhline(0, color="k", lw=0.6); ax.set_xlim(0, 100)
            if c == 0:
                ax.set_ylabel(f"{d.replace('_angle', '').replace('_', ' ')} ({unit})")
            if r == len(dofs) - 1:
                ax.set_xlabel("% of trial window")
    _legend(fig, axs)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    p = _fig(sens_dir, "sensitivity_muscle_moments.png"); fig.savefig(p, dpi=130); plt.close(fig)
    return [p]


def _figures(sens_dir, df, curves, iv, runs, varied, outs, target, so=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    written = []
    base = next(s for s, kind in runs if kind == "baseline")
    # 1. each setting varied alone: the measured joint's contact force
    oat = list(varied)
    if oat and curves:
        n = len(oat); nc = min(3, n); nr = int(np.ceil(n / nc))
        fig, axs = plt.subplots(nr, nc, figsize=(5.2 * nc, 3.6 * nr), squeeze=False)
        for ax, k in zip(axs.ravel(), oat):
            vals = sorted({s[k] if s[k] is not None else 0.0 for s, _ in runs}, key=lambda v: (isinstance(v, str), v))
            cm = plt.get_cmap("viridis")
            for i, v in enumerate(vals):
                s = {**base, k: (None if (k == "max_reserve" and not v) else v)}
                tg = tag(s)
                if tg in curves:
                    t, y = curves[tg]
                    ax.plot(100 * (t - t[0]) / (t[-1] - t[0]), y, color=cm(i / max(1, len(vals) - 1)), lw=1.6,
                            label=f"{k} = {'none (unbounded)' if k == 'max_reserve' and not v else v}" + ("  (baseline)" if tg == tag(base) else ""))
            if so is not None and curves:
                t = next(iter(curves.values()))[0]
                ok = (np.asarray(so[0]) >= t[0] - 1e-6) & (np.asarray(so[0]) <= t[-1] + 1e-6)
                ts, ys = np.asarray(so[0])[ok], np.asarray(so[1])[ok]
                if len(ts) > 2:
                    ax.plot(100 * (ts - t[0]) / (t[-1] - t[0]), ys, color="#d62728", lw=1.6, label="SO (OpenSim)")
            if iv is not None and curves:
                t = next(iter(curves.values()))[0]
                ax.plot(100 * (t - t[0]) / (t[-1] - t[0]), np.interp(t, iv[0], iv[1]), "k--", lw=1.4, label="in vivo")
            ax.set_title(f"{k} varied alone", fontsize=10); ax.set_xlabel("% of trial window"); ax.set_ylabel(f"{target} JCF (BW)")
            ax.set_ylim(bottom=0); ax.legend(fontsize=7, frameon=False)
        for ax in axs.ravel()[len(oat):]:
            ax.axis("off")
        fig.suptitle("mew sensitivity: every setting varied alone, the others at the setup's values", fontsize=11)
        fig.tight_layout(); p = _fig(sens_dir, "sensitivity.png"); fig.savefig(p, dpi=130); plt.close(fig); written.append(p)
    # 2. main effects over all runs
    if varied and outs:
        fig, axs = plt.subplots(len(outs), len(varied), figsize=(2.6 * len(varied) + 1, 2.2 * len(outs) + 0.6), squeeze=False)
        for r, o in enumerate(outs):
            for c, k in enumerate(varied):
                ax = axs[r][c]
                g = df.groupby(k, dropna=False)[o]
                m, sd = g.mean(), g.std(ddof=0).fillna(0)
                x = np.arange(len(m))
                ax.errorbar(x, m.values, yerr=sd.values, marker="o", ms=4, lw=1.2, capsize=2, color="#1f4fbf")
                ax.set_xticks(x); ax.set_xticklabels([str(v) for v in m.index], fontsize=7)
                if r == len(outs) - 1:
                    ax.set_xlabel(k, fontsize=9)
                if c == 0:
                    ax.set_ylabel(o.replace("_", " "), fontsize=7)
                ax.tick_params(axis="y", labelsize=7)
        fig.suptitle(f"mew sensitivity: mean ± SD of each output over the {len(df)} runs, by the value of each setting", fontsize=10)
        fig.tight_layout(); p = _fig(sens_dir, "sensitivity_effects.png"); fig.savefig(p, dpi=130); plt.close(fig); written.append(p)
    return written


def run_sensitivity(trial_dir, model, base, spec, *, mass=None, out_name=None, jobs=1, keep=KEEP, replace=False,
                    verbose=True):
    """Run every design of ``spec`` around ``base`` for one trial and summarise. -> dict(dir, runs, failed, written)."""
    from .bioscout_adapter import output_dir, read_session_yaml
    trial_dir = os.path.abspath(str(trial_dir))
    say = print if verbose else (lambda *a, **k: None)
    root = output_dir(trial_dir, create=False)
    if out_name:
        root = os.path.join(os.path.dirname(root), f"mew_{out_name}")
    sub = spec.get("folder") or "sensitivity"
    sens = os.path.join(root, sub)
    os.makedirs(sens, exist_ok=True)
    _migrate(sens, say=print if verbose else (lambda *a, **k: None))
    body_mass = mass if mass is not None else read_session_yaml(trial_dir).get("body_mass")
    runs = designs(base, spec)
    todo = [(s, kind) for s, kind in runs
            if replace or os.environ.get("BIOSCOUT_SENS_REPLACE") == "1" or not os.path.isfile(os.path.join(_runs(sens), tag(s), "JRA_ReactionLoads.sto"))]
    say(f"  [mew sensitivity] {os.path.basename(trial_dir)}: {len(runs)} runs ({spec['mode']}; "
        + ", ".join(f"{k} x{len(v)}" for k, v in spec["values"].items()) + f"), {len(todo)} to do, jobs={jobs}")
    jobs_list = [(trial_dir, str(model), body_mass, (out_name, os.path.join(sub, RUNS, tag(s))), s, tuple(keep or ()))
                 for s, _ in todo]
    failed = []
    if jobs and jobs > 1 and len(jobs_list) > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=int(jobs)) as ex:
            for n, (tg, err) in enumerate(ex.map(_one, jobs_list), 1):
                if err:
                    failed.append((tg, err))
                if n % 25 == 0 or n == len(jobs_list):
                    say(f"      {n}/{len(jobs_list)} done")
    else:
        for n, j in enumerate(jobs_list, 1):
            tg, err = _one(j)
            if err:
                failed.append((tg, err))
            if n % 25 == 0 or n == len(jobs_list):
                say(f"      {n}/{len(jobs_list)} done")
    for tg, err in failed[:5]:
        say(f"      ! {tg}: {err}")
    written = summarise(sens, trial_dir, runs, body_mass, say=say)
    say(f"  [mew sensitivity] -> {sens}  ({len(runs) - len(failed)} ok, {len(failed)} failed)")
    return {"dir": sens, "runs": len(runs), "failed": failed, "written": written}
