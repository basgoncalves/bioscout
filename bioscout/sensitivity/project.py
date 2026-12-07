"""Project-level sensitivity: setup file, per-trial sweeps, pooled mixed-model analysis (2026-12-03).

setupFiles/setup_sensitivity.xml::

    <BioScout Version="3.3.3">
        <ProjectSensitivity>
            <step>mew</step>                         <!-- scale | ik | id | so | jra | mew -->
            <iteration>gpk_v4_016</iteration>
            <setup>setup_mew_sensitivity2.xml</setup> <!-- the step's own file with the values (setupFiles/) -->
            <jobs>4</jobs>
            <trials session="H2R_sensitivity/11_08_15">Gehen_01 Gehen_02</trials>   <!-- one line per session; * = all -->
        </ProjectSensitivity>
    </BioScout>

The per-trial sweeps are run by ``bioscout simulate <session> <step> --iteration .. --trial .. --setup ..
--sensitivity <jobs>`` (one process per session), so every rule of a normal run holds (engine of the iteration,
runs already on disk are kept). The pooled results go to <project>/results/<name>/{results,figures}/.
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

STEPS = ("scale", "ik", "id", "so", "jra", "ceinms", "mew", "cmc", "moco")
DONE = ("id", "mew", "so", "ceinms", "cmc", "moco")



def _jra_file(run_dir):
    """A run's joint reaction file: OpenSim JRA_ReactionLoads.sto, pyosim jra_so.sto (SO), or the older name."""
    for f in ("JRA_ReactionLoads.sto", "jra_so.sto", "JointReaction_ReactionLoads.sto"):
        p = os.path.join(run_dir, f)
        if os.path.isfile(p):
            return p
    return os.path.join(run_dir, "JRA_ReactionLoads.sto")

def read_setup(path):
    """-> {"steps", "step", "iteration", "setup", "jobs", "name", "trials": [(session, [trial patterns])]}.
    YAML (bioscout's format, 2026-12-03): one file, every step it varies as its own block (mew:, so:, ...).
    XML (older): one step, its values in a second file named by <setup>."""
    from bioscout.setupfile import is_yaml, load
    if is_yaml(path):
        d = load(path)
        steps = [k for k in STEPS if isinstance(d.get(k), dict)]
        if not steps:
            raise ValueError(f"{path}: no step block ({', '.join(STEPS)}) with baseline / values")
        tr = d.get("trials") or {}
        if not isinstance(tr, dict) or not tr:
            raise ValueError(f"{path}: trials: {{<participant>/<session>: [trial, ...]}} is empty")
        if not d.get("iteration"):
            raise ValueError(f"{path}: iteration: is empty")
        return {"steps": steps, "step": steps[0], "iteration": str(d["iteration"]), "setup": path,
                "jobs": int(d.get("jobs") or 1), "name": d.get("name"),
                "trials": [(str(k).replace("\\", "/").strip("/"),
                            [str(x) for x in (v if isinstance(v, (list, tuple)) else str(v or "*").split())] or ["*"])
                           for k, v in tr.items()]}
    el = ET.parse(path).getroot().find("ProjectSensitivity")
    if el is None:
        raise ValueError(f"{path}: no <ProjectSensitivity> element")
    get = lambda k: (el.findtext(k) or "").strip()                                      # noqa: E731
    step = get("step").lower()
    if step not in STEPS:
        raise ValueError(f"{path}: <step> must be one of {', '.join(STEPS)}, not {step!r}")
    trials = []
    for t in el.findall("trials"):
        ses = (t.get("session") or "").strip().replace("\\", "/").strip("/")
        if not ses:
            raise ValueError(f"{path}: <trials> needs session=\"<participant>/<session>\"")
        trials.append((ses, (t.text or "*").replace(",", " ").split() or ["*"]))
    if not trials:
        raise ValueError(f"{path}: no <trials session=...> line")
    if not get("iteration"):
        raise ValueError(f"{path}: <iteration> is empty")
    return {"steps": [step], "step": step, "iteration": get("iteration"), "setup": get("setup"),
            "jobs": int(get("jobs") or 1), "trials": trials, "name": None}


def write_setup(path, step, iteration, setup, trials, jobs=4):
    """``trials``: {session: [trial names or patterns]}."""
    from bioscout.xmlroot import new_root
    root = new_root()                  # <BioScout Version="<bioscout version>">
    el = ET.SubElement(root, "ProjectSensitivity")
    el.append(ET.Comment(" step: scale | ik | id | so | jra | mew (so and mew are implemented) "))
    ET.SubElement(el, "step").text = step
    ET.SubElement(el, "iteration").text = iteration
    el.append(ET.Comment(" the step's own settings file with a <sensitivity> section (project setupFiles/) "))
    ET.SubElement(el, "setup").text = setup
    ET.SubElement(el, "jobs").text = str(jobs)
    el.append(ET.Comment(" one line per session: <participant>/<session>, trial names or patterns (* = all) "))
    for ses, ts in trials.items():
        ET.SubElement(el, "trials", session=ses).text = " ".join(ts)
    ET.indent(root, space="\t")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)
    return path


def _project(project_dir):
    return os.path.abspath(project_dir)


def _setup_path(project, p):
    if os.path.isabs(p) and os.path.isfile(p):
        return p
    for c in (os.path.join(project, p), os.path.join(project, "setupFiles", p)):
        if os.path.isfile(c):
            return c
    raise FileNotFoundError(f"sensitivity setup not found: {p} (looked in {project} and its setupFiles/)")


def _trial_dirs(project, cfg):
    """-> [(session label, session dir, trial name, trial dir)] of the iteration, patterns expanded."""
    out = []
    for ses, pats in cfg["trials"]:
        sdir = os.path.join(project, "simulations", ses)
        idir = os.path.join(sdir, "3_iterations", cfg["iteration"])
        edir = os.path.join(sdir, "2_experimental")
        names = sorted({os.path.basename(p) for pat in pats for p in glob.glob(os.path.join(edir, pat)) if os.path.isdir(p)})
        if not names:
            raise FileNotFoundError(f"{ses}: no trial matches {pats} in {edir}")
        for n in names:
            out.append((ses, sdir, n, os.path.join(idir, n)))
    return out


def _folder(step_setup, step):
    """The per-trial sweep folder named in the step's own setup (<sensitivity folder=...>), default 'sensitivity'."""
    try:
        el = ET.parse(step_setup).getroot().find(".//sensitivity")
        return (el.get("folder") if el is not None else None) or "sensitivity"
    except Exception:                                            # noqa: BLE001
        return "sensitivity"


def run_project(project_dir, setup, name=None, jobs=None, analyse_only=False, log=print, steps=None):
    """Run every step's per-trial sweeps (unless ``analyse_only``), then each step's pooled analysis into
    <project>/results/<name>/ (name: the call's, else the file's `name:`). -> dict(dir, written)."""
    import shutil
    project = _project(project_dir)
    sfile = _setup_path(project, setup)
    from bioscout.setupfile import is_yaml, load as _load
    if is_yaml(sfile) and isinstance(_load(sfile).get("engine"), dict):      # engine sensitivity (engines.py)
        from bioscout.sensitivity.engines import run as _run_engines
        return _run_engines(project, sfile, log=log, analyse_only=analyse_only)
    cfg = read_setup(sfile)
    name = name or cfg.get("name")
    if not name:
        raise ValueError("no results name: give --name or `name:` in the setup")
    todo = [s for s in cfg["steps"] if s not in DONE]
    if todo:
        raise NotImplementedError(f"sensitivity of {', '.join(todo)} is not implemented yet (implemented: {', '.join(DONE)})")
    rows = _trial_dirs(project, cfg)
    try:                                                         # BioScout live lists this project's sessions while it runs
        from bioscout.plot import live as _live
        _live.begin([r[3] for r in rows], label=f"sensitivity {name}")
    except Exception:                                            # noqa: BLE001
        _live = None
    out = os.path.join(project, "results", name)
    os.makedirs(out, exist_ok=True)
    ext = os.path.splitext(sfile)[1].lower() or ".yaml"
    shutil.copy2(sfile, os.path.join(out, "sensitivity" + ext))              # the one file this analysis used
    written = []
    for st in cfg["steps"]:
        step_setup = sfile if cfg["setup"] == sfile else (_setup_path(project, cfg["setup"]) if cfg["setup"] else None)
        if st == "mew" and not step_setup:
            raise ValueError(f"{sfile}: no mew values")
        if step_setup and step_setup != sfile:
            shutil.copy2(step_setup, os.path.join(out, os.path.basename(step_setup)))   # older XML pair
        if not analyse_only and (not steps or st in steps):
            by_ses = {}
            for ses, sdir, tn, _ in rows:
                by_ses.setdefault(sdir, []).append(tn)
            for sdir, tns in by_ses.items():
                if _live:
                    try:
                        _live.step([r[3] for r in rows if r[1] == sdir][0], label=f"{st} sensitivity")
                    except Exception:                            # noqa: BLE001
                        pass
                if st in ("id", "ceinms", "cmc", "moco"):           # their own runners: no full stage first
                    cmd = [sys.executable, "-m", f"bioscout.simulate.{st}_sensitivity", sdir, "--iteration", cfg["iteration"],
                           "--trial", ",".join(tns), "--setup", step_setup]
                    if st in ("id", "cmc", "moco"):
                        cmd += ["--jobs", str(jobs or cfg["jobs"])]
                else:
                    cmd = [sys.executable, "-m", "bioscout", "simulate", sdir, st, "--iteration", cfg["iteration"],
                           "--trial", ",".join(tns), "--sensitivity", str(jobs or cfg["jobs"])]
                    if step_setup:
                        cmd += ["--setup", step_setup]
                log(f"[sensitivity] {st}: {os.path.relpath(sdir, project)}: {', '.join(tns)}")
                r = subprocess.run(cmd, cwd=project)
                if r.returncode:
                    log(f"[sensitivity] {st}: {os.path.relpath(sdir, project)} ended with exit code {r.returncode}")
        c = dict(cfg, step=st)
        written += analyse(project, c, rows, name, step_setup, log=log)["written"]
    if _live:
        try:
            _live.end()
        except Exception:                                        # noqa: BLE001
            pass
    from bioscout.sensitivity.viewer import write_html
    h = write_html(out, name)
    if h:
        written.append(h); log(f"[sensitivity] interactive page -> {h}")
    return {"dir": out, "written": written}


def analyse(project, cfg, rows, name, step_setup=None, log=print):
    """Pool every trial's sensitivity.csv -> <project>/results/<name>/: results/sensitivity_all.csv,
    sensitivity_model*.csv, figures/sensitivity_model.png (mixed model: random intercept per trial)."""
    import pandas as pd
    from bioscout.stats import effects_report
    from bioscout.setupfile import is_yaml
    if cfg["step"] in ("id", "so", "ceinms", "cmc", "moco"):
        folder = "sensitivity"                              # so_sensitivity writes muscle_forces/so/sensitivity
    elif step_setup and is_yaml(step_setup):
        from bioscout.setupfile import step as _st
        folder = _st(step_setup, cfg["step"])[3]
    else:
        folder = _folder(step_setup, cfg["step"]) if step_setup else "sensitivity"
    parts = []
    for ses, sdir, tn, tdir in rows:
        base = os.path.join(tdir, "muscle_forces", cfg["step"], folder)
        csv = next((p for p in (os.path.join(base, "results", "sensitivity.csv"), os.path.join(base, "sensitivity.csv"))
                    if os.path.isfile(p)), None)
        if not csv:
            log(f"[sensitivity] {ses} {tn}: no sensitivity.csv in {base} -- left out")
            continue
        d = pd.read_csv(csv)
        d.insert(0, "trial", tn); d.insert(0, "session", ses); d.insert(0, "participant", ses.split("/")[0])
        d.insert(0, "unit", f"{ses}/{tn}")
        parts.append(d)
    if not parts:                                            # this step was never swept here: skip it, keep the others
        log(f"[sensitivity] {cfg['step']}: no trial has a sensitivity.csv yet -- step left out of the page")
        return {"written": []}
    df = pd.concat(parts, ignore_index=True)
    out = os.path.join(project, "results", name)
    res, fig = os.path.join(out, "results"), os.path.join(out, "figures")
    os.makedirs(res, exist_ok=True); os.makedirs(fig, exist_ok=True)
    p_all = os.path.join(res, f"{cfg['step']}_sensitivity_all.csv"); df.to_csv(p_all, index=False)
    known = ("alpha", "beta", "gamma", "delta", "zeta", "effort", "passive", "max_reserve", "tendon", "tendon_stiffness",
             "rho", "zeta_hip", "zeta_knee", "zeta_ankle",
             "reserve", "exponent", "physiology", "strength", "filter", "shape_A", "kp_scale", "window", "reserve_leg", "w_effort", "w_jcf", "w_emg", "mesh_interval",
             "cop_ap", "cop_ml", "grf_filter", "kin_filter")       # every step's settings
    settings = [c for c in known if c in df and df[c].astype(str).nunique() > 1]
    target = next((c[:-len("_peak_BW")] for c in df.columns if c.endswith("_peak_BW")), "hip_r")
    outs = [c for c in ("invivo_rmse_BW", "invivo_peak_error_BW", "peak_abs_residual_Nm", "peak_abs_reserve_Nm", "id_rmse_Nm") if c in df]
    ivp = _invivo_peaks(df, rows, cfg, folder)                    # each trial's in vivo peak over its window
    written = [p_all]
    written += effects_report(df, outs, settings, fig, csv_dir=res, interactions=(df["kind"] == "grid").any(),
                              name=f"{cfg['step']}_sensitivity",
                              title=f"{name}: {cfg['step']} on {cfg['iteration']}, {df['unit'].nunique()} trials of "
                                    f"{df['participant'].nunique()} participant(s)", groups="unit",
                              absolute=f"{target}_peak_BW", reference=ivp, units=True)
    try:
        written += _forces_figure(df, rows, cfg, folder, settings, fig, name)
    except Exception as e:                                       # noqa: BLE001
        log(f"[sensitivity] {cfg['step']}_forces.png skipped ({type(e).__name__}: {e})")
    try:                                                         # data of the interactive sensitivity.html
        from bioscout.sensitivity.viewer import step_payload
        written.append(step_payload(df, rows, cfg, folder, settings, os.path.join(res, f"{cfg['step']}_sensitivity_contrasts.csv"),
                                    os.path.join(res, f"{cfg['step']}_viewer.json")))
    except Exception as e:                                       # noqa: BLE001
        log(f"[sensitivity] {cfg['step']}_viewer.json skipped ({type(e).__name__}: {e})")
    log(f"[sensitivity] pooled {len(df)} runs of {df['unit'].nunique()} trial(s) -> {out}")
    return {"dir": out, "written": written}


def _invivo_peaks(df, rows, cfg, folder):
    """Each trial's in vivo peak (BW) over the time window of its baseline run. -> list."""
    import numpy as np
    from bioscout.simulate.mew.bioscout_adapter import read_session_yaml
    from bioscout.simulate.mew.sensitivity import _invivo
    from bioscout.simulate.mew import jcf as _jcf
    out = []
    for ses, sdir, tn, tdir in rows:
        try:
            u = f"{ses}/{tn}"
            b = df[(df["unit"] == u) & (df["kind"] == "baseline")]["run"]
            if not len(b):
                continue
            y = read_session_yaml(tdir) or {}
            side = str(y.get("instrumented_side") or "r")[:1].lower()
            mj = str(y.get("instrumented_joint") or "hip").lower()
            rd = os.path.join(tdir, "muscle_forces", cfg["step"], folder)
            rd = os.path.join(rd, "iterations") if os.path.isdir(os.path.join(rd, "iterations")) else rd
            t, _ = _jcf.contact_force_magnitude(_jra_file(os.path.join(rd, b.iloc[0])), f"{mj}_{side}", y.get("body_mass"))
            v = _invivo(tdir, mj)
            if v is None:
                continue
            ok = (v[0] >= t[0]) & (v[0] <= t[-1])
            if ok.sum() > 2:
                out.append(float(np.max(v[1][ok])))
        except Exception:                                        # noqa: BLE001
            continue
    return out


def _curve(path, joint, mass, n=101):
    """|joint contact force| (BW) of a reaction-load file on 0..100 % of its time window, or None."""
    import numpy as np
    from bioscout.simulate.mew import jcf as _jcf
    try:
        t, y = _jcf.contact_force_magnitude(path, joint, mass)
    except Exception:                                            # noqa: BLE001
        return None
    t, y = np.asarray(t, float), np.asarray(y, float)
    if len(t) < 3:
        return None
    return np.interp(np.linspace(t[0], t[-1], n), t, y)


def _forces_figure(df, rows, cfg, folder, settings, fig_dir, name):
    """<step>_forces.png: one panel per setting, each value's contact force at the measured joint as the mean over
    the trials (band = range over the trials), in vivo dashed, the trials' SO red -- the pooled sensitivity.png."""
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from bioscout.simulate.mew.bioscout_adapter import read_session_yaml
    from bioscout.simulate.mew.sensitivity import _invivo
    base = df[df["kind"] == "baseline"].iloc[0]
    info = {}
    for ses, sdir, tn, tdir in rows:
        y = read_session_yaml(tdir) or {}
        side = str(y.get("instrumented_side") or "r")[:1].lower()
        joint = f"{str(y.get('instrumented_joint') or 'hip').lower()}_{side}"
        rd = os.path.join(tdir, "muscle_forces", cfg["step"], folder)
        info[f"{ses}/{tn}"] = dict(tdir=tdir, mass=y.get("body_mass") or __import__("bioscout.sensitivity.viewer", fromlist=["x"])._session_mass(tdir), joint=joint,
                                   runs=os.path.join(rd, "iterations") if os.path.isdir(os.path.join(rd, "iterations")) else rd)
    joint = next(iter(info.values()))["joint"]

    def run_curve(u, run):
        I = info[u]
        for f in ("JRA_ReactionLoads.sto", "jra_so.sto", "JointReaction_ReactionLoads.sto"):
            p = os.path.join(I["runs"], run, f)
            if os.path.isfile(p):
                return _curve(p, I["joint"], I["mass"])
        return None
    # reference curves per trial: in vivo and the trial's own SO
    iv, so = [], []
    for u, I in info.items():
        c = _curve(os.path.join(I["tdir"], "joint_contact_forces", "jra_so.sto"), I["joint"], I["mass"])
        if c is not None:
            so.append(c)
        v = _invivo(I["tdir"], I["joint"].split("_")[0])
        if v is not None and len(v[0]) > 2:
            # in vivo over the trial's window: the window of any run of this trial
            r0 = df[(df["unit"] == u)]["run"].iloc[0]
            p0 = _jra_file(os.path.join(I["runs"], r0))
            if os.path.isfile(p0):
                from bioscout.simulate.mew import jcf as _jcf
                t, _ = _jcf.contact_force_magnitude(p0, I["joint"], I["mass"])
                tt = np.linspace(t[0], t[-1], 101)
                iv.append(np.interp(tt, v[0], v[1]))
    x = np.linspace(0, 100, 101)
    n = len(settings); nc = min(3, n); nr = int(np.ceil(n / nc))
    fig, axs = plt.subplots(nr, nc, figsize=(5.4 * nc, 3.7 * nr), squeeze=False, sharex=True)
    cm = plt.get_cmap("viridis")
    for ax, k in zip(axs.ravel(), settings):
        same = np.ones(len(df), bool)
        for g in settings:
            if g != k:
                same &= (df[g].astype(str) == str(base[g])).to_numpy()
        sub = df[same]
        vals = sorted(sub[k].astype(str).unique(), key=lambda s: (_f(s) is None, _f(s) if _f(s) is not None else s))
        for i, v in enumerate(vals):
            cs = [c for c in (run_curve(r.unit, r.run) for r in sub[sub[k].astype(str) == v].itertuples()) if c is not None]
            if not cs:
                continue
            C = np.vstack(cs); m = C.mean(0); col = cm(i / max(1, len(vals) - 1))
            lab = "none (unbounded)" if k == "max_reserve" and _f(v) == 0 else v
            ax.fill_between(x, C.min(0), C.max(0), color=col, alpha=0.15, lw=0)
            ax.plot(x, m, color=col, lw=1.6, label=f"{k} = {lab}" + ("  (baseline)" if v == str(base[k]) else "") + f"  n={len(cs)}")
        if so:
            ax.plot(x, np.mean(so, 0), color="#d62728", lw=1.6, label=f"SO (n={len(so)})")
        if iv:
            ax.plot(x, np.mean(iv, 0), "k--", lw=1.4, label=f"in vivo (n={len(iv)})")
        ax.set_title(f"{k} varied alone", fontsize=10); ax.set_ylabel(f"{joint} JCF (BW)"); ax.set_ylim(bottom=0)
        ax.legend(fontsize=6.5, frameon=False)
    for ax in axs.ravel()[n:]:
        ax.axis("off")
    for ax in axs[-1]:
        ax.set_xlabel("% of trial window")
    fig.suptitle(f"{name}: {cfg['step']} on {cfg['iteration']} -- mean over {len(info)} trials (band = range over the "
                 f"trials), each setting varied alone, the others at the baseline", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    p = os.path.join(fig_dir, f"{cfg['step']}_forces.png"); fig.savefig(p, dpi=130); plt.close(fig)
    return [p]


def _f(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None
