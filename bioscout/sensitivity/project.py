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
import re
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
        its = [str(x) for x in d["iteration"]] if isinstance(d["iteration"], (list, tuple)) else [str(d["iteration"])]
        return {"steps": steps, "step": steps[0], "iteration": its[0], "iterations": its, "setup": path,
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
    for c in (os.path.join(project, p), os.path.join(project, "setupFiles", p), os.path.abspath(p)):   # also: relative to the cwd
        if os.path.isfile(c):
            return c
    raise FileNotFoundError(f"sensitivity setup not found: {p} (looked in {project}, its setupFiles/ and the current folder)")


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
    """See _run_project; then the setup's compare: block (existing iterations side by side, no simulation)."""
    steps_run = [x for x in (steps or []) if x != "compare"] or (None if not steps else ["__none__"])
    r = _run_project(project_dir, setup, name, jobs, analyse_only, log, steps_run)
    project = _project(project_dir)
    sfile = _setup_path(project, setup)
    from bioscout.setupfile import is_yaml, load as _load
    if is_yaml(sfile) and isinstance(_load(sfile).get("compare"), dict) and (not steps or "compare" in steps):
        from bioscout.sensitivity import compare as _cmp
        cfg = read_setup(sfile)
        nm = name or cfg.get("name")
        try:
            r["written"] = r.get("written", []) + _cmp.run(project, sfile, nm, lambda it: _trial_dirs(project, dict(cfg, iteration=it)), log=log)
        except Exception as e:                                   # noqa: BLE001
            log(f"[compare] skipped: {type(e).__name__}: {e}")
    return r


def _run_project(project_dir, setup, name=None, jobs=None, analyse_only=False, log=print, steps=None):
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
    if len(cfg.get("iterations") or []) > 1:                     # several iterations: one pass each, one page
        written = []
        for it in cfg["iterations"]:
            log(f"[sensitivity] ===== iteration {it} =====")
            r = _run_iteration(project, sfile, dict(cfg, iteration=it, iterations=[it], tag=it), name, jobs, analyse_only, log, steps)
            written += r["written"]
        from bioscout.sensitivity.viewer import write_html
        h = write_html(os.path.join(project, "results", name), name)
        if h:
            written.append(h); log(f"[sensitivity] interactive page -> {h}")
        return {"dir": os.path.join(project, "results", name), "written": written}
    return _run_iteration(project, sfile, cfg, name, jobs, analyse_only, log, steps)


def _run_iteration(project, sfile, cfg, name, jobs, analyse_only, log, steps, page=True):
    import shutil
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
                    if st in ("id", "ceinms", "cmc", "moco"):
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
    if not cfg.get("tag"):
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
        d.insert(1, "task", re.sub(r"_\d+$", "", tn))           # Squat_35kg_01 -> Squat_35kg
        parts.append(d)
    if not parts:                                            # this step was never swept here: skip it, keep the others
        log(f"[sensitivity] {cfg['step']}: no trial has a sensitivity.csv yet -- step left out of the page")
        return {"written": []}
    df = pd.concat(parts, ignore_index=True)
    out = os.path.join(project, "results", name)
    res, fig = os.path.join(out, "results"), os.path.join(out, "figures")
    os.makedirs(res, exist_ok=True); os.makedirs(fig, exist_ok=True)
    key = cfg["step"] + (f"__{cfg['tag']}" if cfg.get("tag") else "")      # <step>__<iteration> with several iterations
    p_all = os.path.join(res, f"{key}_sensitivity_all.csv"); df.to_csv(p_all, index=False)
    known = ("alpha", "beta", "gamma", "delta", "zeta", "effort", "passive", "max_reserve", "tendon", "tendon_stiffness",
             "rho", "zeta_hip", "zeta_knee", "zeta_ankle",
             "reserve", "exponent", "physiology", "strength", "filter", "shape_A", "kp_scale", "window", "reserve_leg", "w_effort", "w_jcf", "w_emg", "mesh_interval",
             "cop_ap", "cop_ml", "grf_filter", "kin_filter", "emg_filter", "calibrated",
             "emg_bp_low", "emg_bp_high", "emg_notch", "emg_lowpass", "emg_norm", "subject", "fmax")       # every step's settings
    settings = [c for c in known if c in df and df[c].astype(str).nunique() > 1]
    target = next((c[:-len("_peak_BW")] for c in df.columns if c.endswith("_peak_BW")), "hip_r")
    _add_reserve_pct(df, rows, cfg, folder)                       # peak reserve, % of each DoF's inverse-dynamics range
    _add_baseline_change(df, target)                              # without in vivo: peak JCF change vs the baseline run
    try:                                                          # the per-metric figures' comparisons, per run (2026-12-08)
        _add_comparisons(df, rows, cfg, folder, log)
    except Exception as e:                                        # noqa: BLE001
        log(f"[sensitivity] comparisons skipped ({type(e).__name__}: {e})")
    # in the order of figures/<step>/1..5: each column of 0_effects.png sums up one of them
    outs = [c for c in ("moment_rmse_Nm", "id_rmse_Nm", "emg_rmse", "force_rank_rho", "invivo_rmse_BW", "invivo_peak_error_BW",
                        "peak_change_pct") if c in df and df[c].notna().any()]
    ivp = _invivo_peaks(df, rows, cfg, folder)                    # each trial's in vivo peak over its window
    written = [p_all]
    written += effects_report(df, outs, settings, fig, csv_dir=res, interactions=(df["kind"] == "grid").any(),
                              name=f"{key}_sensitivity",
                              title=f"{name}: {cfg['step']} on {cfg['iteration']}, {df['unit'].nunique()} trials of "
                                    f"{df['participant'].nunique()} participant(s)", groups="unit",
                              absolute=["peak_reserve_pct", f"{target}_peak_BW", "knee_peak_BW", "ankle_peak_BW"], reference=ivp, units=True)
    # several tasks: every task pooled above (trial = block, so the task is absorbed by it), and each task on its own
    if df["task"].nunique() > 1:
        for task, dt in df.groupby("task"):
            try:
                written += effects_report(dt, outs, settings, fig, csv_dir=res, interactions=(dt["kind"] == "grid").any(),
                                          name=f"{key}_sensitivity_{task}",
                                          title=f"{name}: {cfg['step']} on {cfg['iteration']}, {task}, {dt['unit'].nunique()} trials",
                                          groups="unit", absolute=[f"{target}_peak_BW", "peak_reserve_pct"],
                                          reference=None, units=True)
            except Exception as e:                               # noqa: BLE001
                log(f"[sensitivity] {key} {task}: model skipped ({type(e).__name__}: {e})")
    # <step>_forces.png dropped 2026-12-08: figures/<step>/5_jcf.png (step_figures) shows it, with knee/ankle and the settings
    try:                                                         # data of the interactive sensitivity.html
        from bioscout.sensitivity.viewer import step_payload
        written.append(step_payload(df, rows, cfg, folder, settings, os.path.join(res, f"{key}_sensitivity_contrasts.csv"),
                                    os.path.join(res, f"{key}_viewer.json")))
    except Exception as e:                                       # noqa: BLE001
        log(f"[sensitivity] {cfg['step']}_viewer.json skipped ({type(e).__name__}: {e})")
    import shutil                                                # the effects figure joins its step's folder: figures/<step>/0_effects*.png
    moved = []
    for w in written:
        b = os.path.basename(str(w))
        if str(w).endswith(".png") and os.path.dirname(str(w)) == fig and b.startswith(f"{key}_sensitivity"):
            dst = os.path.join(fig, key, "0_effects" + b[len(f"{key}_sensitivity"):])
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(w, dst); moved.append(dst)
        else:
            moved.append(w)
    written = moved
    try:                                                         # per-metric figures: figures/<step>/1_moments.png ... 5_jcf.png
        from bioscout.sensitivity.step_figures import figures as _step_figs
        written += _step_figs(out, key, log=log)
    except Exception as e:                                       # noqa: BLE001
        log(f"[sensitivity] figures/{key}/ skipped ({type(e).__name__}: {e})")
    log(f"[sensitivity] pooled {len(df)} runs of {df['unit'].nunique()} trial(s) -> {out}")
    return {"dir": out, "written": written}


LEG_DOFS = ("hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "ankle_angle")


def _add_reserve_pct(df, rows, cfg, folder):
    """df["peak_reserve_pct"]: per run, the largest over the leg DoFs of peak |reserve| / range of that DoF's ID moment
    x 100 (the run's own inverse dynamics on the id step). Reserves: Reserves.sto, else the *_reserve columns of SO."""
    import numpy as np
    from bioscout.sensitivity.viewer import _sto
    tdirs = {f"{ses}/{tn}": tdir for ses, _s, tn, tdir in rows}
    out = []
    for r in df.itertuples():
        v = np.nan
        try:
            td = tdirs[r.unit]
            rd = os.path.join(td, "muscle_forces", cfg["step"], folder)
            rd = os.path.join(rd, "iterations", r.run) if os.path.isdir(os.path.join(rd, "iterations")) else os.path.join(rd, r.run)
            rf = next((os.path.join(rd, f) for f in ("Reserves.sto", "StaticOptimization_force.sto", "SO_StaticOptimization_force.sto")
                       if os.path.isfile(os.path.join(rd, f))), None)
            idf = os.path.join(rd, "inverse_dynamics.sto")
            idf = idf if os.path.isfile(idf) else os.path.join(td, "external_biomechanics", "inverse_dynamics.sto")
            if rf and os.path.isfile(idf):
                rc, R = _sto(rf); ic, I = _sto(idf)
                best = []
                for k, c in enumerate(rc):
                    if not c.endswith("_reserve"):
                        continue
                    q = c[:-len("_reserve")]
                    if not q.startswith(LEG_DOFS) or q + "_moment" not in ic:
                        continue
                    m = I[:, ic.index(q + "_moment")]
                    best.append(100 * float(np.max(np.abs(R[:, k]))) / max(float(np.ptp(m)), 1e-6))
                v = max(best) if best else np.nan
        except Exception:                                        # noqa: BLE001
            pass
        out.append(v)
    df["peak_reserve_pct"] = out


def _add_baseline_change(df, target):
    """df["peak_change_pct"]: each run's peak contact force against its trial's baseline run, % (for trials without in
    vivo, e.g. the powerlifting tasks)."""
    import numpy as np
    col = f"{target}_peak_BW"
    if col not in df:
        return
    b = df[df["kind"] == "baseline"].set_index("unit")[col]
    df["peak_change_pct"] = [100 * (v / b[u] - 1) if u in b.index and b[u] else np.nan for u, v in zip(df["unit"], df[col])]


def _add_comparisons(df, rows, cfg, folder, log=print):
    """Per run, the comparisons of the per-metric figures (figures/<step>/1..5), so 0_effects.png tests them too:
        moment_rmse_Nm     muscle moments (sum r x F) vs the trial's inverse dynamics, mean over the DoFs of the side
        emg_rmse           activations vs EMG, mean over the muscles with an electrode
        force_rank_rho     Spearman correlation of the muscles' peak forces with the trial's baseline run
        knee_peak_BW, ankle_peak_BW   the other joints' peak contact force"""
    import numpy as np
    from bioscout.simulate.mew.bioscout_adapter import read_session_yaml
    from bioscout.sensitivity import viewer as V
    cols = {k: [np.nan] * len(df) for k in ("moment_rmse_Nm", "emg_rmse", "force_rank_rho", "knee_peak_BW", "ankle_peak_BW")}
    info = {}
    for ses, sdir, tn, tdir in rows:
        y = read_session_yaml(tdir) or {}
        rd = os.path.join(tdir, "muscle_forces", cfg["step"], folder)
        info[f"{ses}/{tn}"] = dict(tdir=tdir, side=str(y.get("instrumented_side") or "r")[:1].lower(),
                                   mass=y.get("body_mass") or V._session_mass(tdir),
                                   runs=os.path.join(rd, "iterations") if os.path.isdir(os.path.join(rd, "iterations")) else rd)
    ma_cache, emg_cache, peaks = {}, {}, {}

    def id_curves(I, x):
        p = os.path.join(I["tdir"], "external_biomechanics", "inverse_dynamics.sto")
        if not os.path.isfile(p):
            return {}
        c, D = V._sto(p); t = D[:, c.index("time")]
        return {dof: np.interp(x, t, D[:, c.index(f"{dof}_{I['side']}_moment")]) for dof in V.DOFS
                if f"{dof}_{I['side']}_moment" in c}

    def muscle_peaks(rdir, side):
        f = next((os.path.join(rdir, x) for x in V.FORCE_FILES if os.path.isfile(os.path.join(rdir, x))), None)
        if not f:
            return None
        c, F = V._sto(f)
        return {m: float(np.max(np.abs(F[:, k]))) for k, m in enumerate(c)
                if m != "time" and m.endswith("_" + side) and not m.endswith("_reserve")}
    for i, r in enumerate(df.itertuples()):
        I = info.get(r.unit)
        if not I:
            continue
        rdir = os.path.join(I["runs"], str(r.run))
        try:
            acc = {}
            V._moment_contrib(rdir, I["tdir"], I["side"], ma_cache, acc, "k")
            f = next((os.path.join(rdir, x) for x in V.FORCE_FILES if os.path.isfile(os.path.join(rdir, x))), None)
            if f and acc:
                c, F = V._sto(f); t = F[:, c.index("time")]; x = np.linspace(t[0], t[-1], 101)
                idc = id_curves(I, x)
                e = []
                for dof in {k[0] for k in acc}:
                    mm = sum(np.mean(v, 0) for (d, _k, g), v in acc.items() if d == dof and g != "Reserve_actuators")
                    if dof in idc and not np.isscalar(mm):
                        e.append(float(np.sqrt(np.mean((mm - idc[dof]) ** 2))))
                if e:
                    cols["moment_rmse_Nm"][i] = float(np.mean(e))
            sacc = {}
            V._state(rdir, I["side"], 1.0, sacc, "k", V._emg_of(I["tdir"], emg_cache))
            # EMG is stored for the baseline key only: rebuild it for this run
            emg = V._emg_of(I["tdir"], emg_cache)
            e = []
            for (kind, _k, m), v in sacc.items():
                if kind == "mact" and m in emg and f:
                    te, ye = emg[m]; c, F = V._sto(f); t = F[:, c.index("time")]; x = np.linspace(t[0], t[-1], 101)
                    e.append(float(np.sqrt(np.mean((np.mean(v, 0) - np.interp(x, te, ye)) ** 2))))
            if e:
                cols["emg_rmse"][i] = float(np.mean(e))
            pk = muscle_peaks(rdir, I["side"])
            if pk:
                peaks[(r.unit, r.run)] = pk
            jf = _jra_file(rdir)
            for j in ("knee", "ankle"):
                cv = None
                for jn in ([f"{j}_{I['side']}", f"walker_knee_{I['side']}", f"Lerner_knee_{I['side']}"] if j == "knee" else [f"{j}_{I['side']}"]):
                    cv = _curve(jf, jn, I["mass"])
                    if cv is not None:
                        break
                if cv is not None:
                    cols[f"{j}_peak_BW"][i] = float(np.max(cv))
        except Exception as e:                                   # noqa: BLE001
            log(f"[sensitivity] comparisons of {r.unit} {r.run} skipped ({type(e).__name__}: {e})")
    base = {u: run for u, run, k in zip(df["unit"], df["run"], df["kind"]) if k == "baseline"}
    for i, r in enumerate(df.itertuples()):
        a, b = peaks.get((r.unit, r.run)), peaks.get((r.unit, base.get(r.unit)))
        if a and b:
            ms = [m for m in b if m in a]
            if len(ms) > 3:
                ra = np.argsort(np.argsort([-a[m] for m in ms])); rb = np.argsort(np.argsort([-b[m] for m in ms]))
                cols["force_rank_rho"][i] = float(np.corrcoef(ra, rb)[0, 1])
    for k, v in cols.items():
        if np.isfinite(np.asarray(v, float)).any() and k not in df:
            df[k] = v
    return [k for k in cols if k in df]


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
    p = os.path.join(fig_dir, f"{cfg['step']}{('__' + cfg['tag']) if cfg.get('tag') else ''}_forces.png"); fig.savefig(p, dpi=130); plt.close(fig)
    return [p]


def _f(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None
