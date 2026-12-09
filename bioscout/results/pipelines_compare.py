"""Three ways from markers to joint contact forces, on one trial (2026-12-07):

    OpenSim + SO     the OpenSim iteration's IK, ID and MA as they are on disk; OpenSim Static Optimisation and
                     JointReaction run HERE (in 4_outputs/.../opensim/, timed) on that IK -- the iteration is only read
    pyosim + mew     pyosim IK, ID, MA -> mew (SO-like cost by default) -> pyosim joint reaction
    mewtwo           the single pass (bioscout.simulate.mew.mewtwo): IK, ID, paths, SO, joint reaction

    bioscout results compare pipelines <session> --iteration gpk_v4_016 --trial Walking_01
    python -m bioscout.results.pipelines_compare <session> --iteration gpk_v4_016 --trial Walking_01   (the same)

An analysis script outside the iterations (CLAUDE.md): it reads the OpenSim iteration and writes only into
``<session>/4_outputs/pipelines_<iteration>_<trial>/`` -- the two pyosim pipelines run there, in their own folders
(pyosim_mew/<trial>/..., mewtwo/), on the iteration's scaled model so the three differ by the solvers only.

Output: pipelines.html (dark mode; time per step, hip / knee / ankle contact force against the in vivo force when
the trial has one), pipelines_times.csv, pipelines_metrics.csv, pipelines_jcf.csv.

Time of the OpenSim pipeline, per step: SO and JRA measured here (when opensim imports; --no-opensim skips it), IK, ID
and MA from the trial's timing.json -> the step's own files (setup xml written -> last result written) -> an estimate
(marked "est."), the contributions as OpenSim's one-JointReaction-per-muscle-group runs (estimated, not run).
"""
from __future__ import annotations

import glob
import json
import os
import time

import numpy as np

STEPS = ["read", "ik", "id", "ma", "forces", "jra", "contrib"]
STEP_LABEL = {"read": "read data", "ik": "IK", "id": "ID", "ma": "MA", "forces": "muscle forces", "jra": "JRA",
              "contrib": "JRA contributions"}
#: OpenSim on Bas's PC, H2R_mew/11_08_15 gpk_v4_016 Gehen_01 (67 frames, timing.json 2026-12-04): seconds per step
OPENSIM_REF = {"frames": 67, "ik": 22.006, "id": 5.776, "ma": 39.167, "so": 33.69, "jra": 16.555}
#: OpenSim contributions = one JointReaction per muscle group: 58 runs took 384 s on H2R gpk_v4_019f_k1 Gehen_01
#: (core/jcf_contributions.py), i.e. 23.2 x that trial's single JointReaction (16.6 s)
OPENSIM_CONTRIB_PER_JRA = 384.0 / 16.555
MEW_SO_LIKE = {"alpha": 100.0, "beta": 1.0, "gamma": 0.0, "delta": 0.0, "zeta": 0.0}
COLOURS = {"opensim": "#e8853d", "so": "#9b59b6", "mew": "#4c9be8", "mewtwo": "#52c98b", "invivo": "#b9bec9"}


# ------------------------------------------------------------------ small readers
def read_sto(path):
    from bioscout.pyosim.io import read_sto as _r
    c, d, _ = _r(path)
    return c, d


def _session(session_dir, iteration):
    import yaml
    cfg = yaml.safe_load(open(os.path.join(session_dir, "session.yaml"), encoding="utf-8")) or {}
    try:
        from bioscout.session.steps import flat_iterations
        cfg = flat_iterations(cfg)
    except Exception:                                            # noqa: BLE001 -- a flat session.yaml reads as it is
        pass
    it = (cfg.get("iterations") or {}).get(iteration)
    if not isinstance(it, dict):
        raise KeyError(f"iteration {iteration!r} is not in {session_dir}/session.yaml")
    project = os.path.normpath(os.path.join(session_dir, str(cfg.get("project_dir") or "../../..")))
    models = os.path.normpath(os.path.join(project, str(cfg.get("models_dir") or ".")))
    setup = os.path.normpath(os.path.join(project, str(cfg.get("setup_dir") or "setupFiles")))
    return cfg, it, project, models, setup


def _joint_cols(cols, side):
    """{hip|knee|ankle: [3 column indices of the force on the child]} of a joint reaction table, for one side."""
    out = {}
    for key in ("hip", "knee", "ankle"):
        names = sorted({c.split("_on_")[0] for c in cols if "_on_" in c and key in c.split("_on_")[0].lower()
                        and c.split("_on_")[0].endswith("_" + side)}, key=len)
        for j in names:
            k = [i for i, c in enumerate(cols) if c.startswith(j + "_on_") and c[-3:] in ("_fx", "_fy", "_fz")]
            if len(k) == 3:
                out[key] = k
                break
    return out


def _jcf(path, side, bw):
    """-> t, {hip|knee|ankle: |F| in BW}."""
    cols, d = read_sto(path)
    return d[:, 0], {k: np.linalg.norm(d[:, i], axis=1) / bw for k, i in _joint_cols(cols, side).items()}


def _invivo(exp_dir, joint):
    f = os.path.join(exp_dir, "invivo_jcf.mot")
    if not os.path.isfile(f):
        return None
    cols, d = read_sto(f)
    k = next((i for i, c in enumerate(cols) if c.lower() == f"{joint}_measured_f_bw"), None)
    return None if k is None else (d[:, 0], d[:, k])


# ------------------------------------------------------------------ OpenSim: read, never run
def _span(setup, results):
    """Seconds from a step's setup xml to its last result file (the tool itself), or None."""
    res = [r for r in results if os.path.isfile(r)]
    if not os.path.isfile(setup) or not res:
        return None
    s = max(os.path.getmtime(r) for r in res) - os.path.getmtime(setup)
    return round(s, 1) if 0 < s < 3600 else None


def opensim_times(trial_dir, frames, run=None):
    """{step: (seconds, how)}: how = measured (run here, or timing.json) | files (setup -> results) | est."""
    out = {k: (float(v), "measured") for k, v in (run or {}).items()}
    tj = os.path.join(trial_dir, "timing.json")
    sec = {}
    if os.path.isfile(tj):
        try:
            sec = (json.load(open(tj, encoding="utf-8")) or {}).get("seconds") or {}
        except Exception:                                        # noqa: BLE001
            sec = {}
    eb, ma = os.path.join(trial_dir, "external_biomechanics"), os.path.join(trial_dir, "muscle_analysis")
    spans = {"ik": _span(os.path.join(eb, "setup_IK.xml"), [os.path.join(eb, "joint_angles.mot")]),
             "id": _span(os.path.join(eb, "setup_ID.xml"), [os.path.join(eb, "inverse_dynamics.sto")]),
             "ma": _span(os.path.join(ma, "setup_MA.xml"), glob.glob(os.path.join(ma, "_MuscleAnalysis_*.sto")))}
    for k, src in (("ik", "ik"), ("id", "id"), ("ma", "ma"), ("forces", "so"), ("jra", "jra")):
        if k in out:
            continue
        if src in sec:
            out[k] = (float(sec[src]), "measured")
        elif spans.get(src):
            out[k] = (spans[src], "files")
    scale = (out["ma"][0] / OPENSIM_REF["ma"]) if "ma" in out else frames / OPENSIM_REF["frames"]
    for k, src in (("ik", "ik"), ("id", "id"), ("ma", "ma"), ("forces", "so"), ("jra", "jra")):
        out.setdefault(k, (round(OPENSIM_REF[src] * scale, 1), "est."))
    out["contrib"] = (round(OPENSIM_CONTRIB_PER_JRA * out["jra"][0], 1), "est.")
    return out


# ------------------------------------------------------------------ OpenSim SO + JRA, run here
def run_opensim_so(run_dir, os_trial, model, it, setup, grf_xml, t_range, log=print):
    """OpenSim StaticOptimization + JointReaction on the OpenSim iteration's own IK (read only), with the iteration's
    reserve rule, in ``run_dir``. -> {"forces": s, "jra": s}, the jra file. No pyosim on this path (CLAUDE.md)."""
    import shutil
    from bioscout.simulate import opensim as _os
    from bioscout.simulate import so_actuators as _soa
    from bioscout.simulate.so_files import pick as _pick
    os.makedirs(run_dir, exist_ok=True)
    eb = os.path.join(os_trial, "external_biomechanics")
    ik, idsto = os.path.join(eb, "joint_angles.mot"), os.path.join(eb, "inverse_dynamics.sto")
    for f in (ik, idsto, grf_xml):
        if not f or not os.path.isfile(f):
            raise FileNotFoundError(f"OpenSim SO needs the iteration's {f}")
    spec = it.get("so_actuators")
    act = os.path.join(run_dir, "actuators_so.xml")
    if isinstance(spec, dict):
        _soa.write_for_run(spec, model, idsto, act, *(t_range or (None, None)))
    elif spec and os.path.isfile(os.path.join(setup, str(spec))):
        shutil.copyfile(os.path.join(setup, str(spec)), act)
    else:
        act = None
    sec = {}
    t0 = time.perf_counter()
    jm, fs, note = _soa.plan(model, act)
    _os.run_so(osim_modelPath=jm, ik_output=ik, grf_xml=grf_xml, setup_xml=os.path.join(run_dir, "setup_SO.xml"),
               actuators=fs, resultsDir=run_dir)
    sec["forces"] = round(time.perf_counter() - t0, 3)
    force = _pick(os.path.join(run_dir, "StaticOptimization_force.sto"))
    if not os.path.isfile(force):
        force = next(iter(sorted(glob.glob(os.path.join(run_dir, "*StaticOptimization_force.sto")))), force)
    if not os.path.isfile(force):
        raise RuntimeError(f"OpenSim SO wrote no force file in {run_dir} (see its opensim.log)")
    log(f"  [OpenSim + SO] {STEP_LABEL['forces']:<18} {sec['forces']:7.2f} s   ({note})")
    jsetup = os.path.join(run_dir, "setup_JRA.xml")
    if os.path.isfile(os.path.join(setup, "setup_JRA.xml")):
        shutil.copyfile(os.path.join(setup, "setup_JRA.xml"), jsetup)
    out = os.path.join(run_dir, "jra_so.sto")
    t0 = time.perf_counter()
    _os.run_jra(osim_modelPath=jm, ik_output=ik, grf_xml=grf_xml, setup_xml=jsetup,
                actuators=[os.path.abspath(fs)] if fs else None, muscle_force_path=force, saveFileName=out)
    sec["jra"] = round(time.perf_counter() - t0, 3)
    if not os.path.isfile(out):
        raise RuntimeError(f"OpenSim JointReaction wrote no {out}")
    log(f"  [OpenSim + SO] {STEP_LABEL['jra']:<18} {sec['jra']:7.2f} s")
    return sec, out


# ------------------------------------------------------------------ pyosim + mew
def run_pyosim_mew(trial_dir, model, trc, tasks, markerset, grf_mot, grf_xml, t_range, mass, weights, log=print):
    """pyosim IK -> ID -> MA -> mew -> joint reaction (+ contributions), each timed. -> seconds, jra file, actuator inputs."""
    from bioscout.pyosim import ik, id as idt, ma, jra
    from bioscout.pyosim.io import write_mot
    from bioscout.simulate.mew.pipeline import analyse_trial
    quiet = lambda *a, **k: None                                  # noqa: E731
    eb, mad = os.path.join(trial_dir, "external_biomechanics"), os.path.join(trial_dir, "muscle_analysis")
    jd = os.path.join(trial_dir, "joint_contact_forces")
    for d in (eb, mad, jd):
        os.makedirs(d, exist_ok=True)
    sec, t0 = {"read": 0.0}, time.perf_counter()

    def lap(k):
        nonlocal t0
        sec[k] = round(time.perf_counter() - t0, 3); t0 = time.perf_counter()
        log(f"  [pyosim + mew] {STEP_LABEL[k]:<18} {sec[k]:7.2f} s")
    ik_mot, id_sto = os.path.join(eb, "joint_angles.mot"), os.path.join(eb, "inverse_dynamics.sto")
    ik.run(model, trc, tasks, ik_mot, t_range=t_range, log=quiet, markerset=markerset)
    lap("ik")
    idt.run(model, ik_mot, grf_xml, id_sto, loads_mot=grf_mot, cutoff=6.0, log=quiet, body_positions=False)
    lap("id")
    ma.run(model, ik_mot, mad, log=quiet)
    lap("ma")
    w = dict(weights["weights"])        # the whole mew setup (2026-12-08: before, only an empty weight set reached mew)
    r = analyse_trial(trial_dir, model, mass=mass, weights=w, smoothing=w.get("delta", 0.0),
                      passive=bool(weights.get("passive")), max_reserve=weights.get("max_reserve"),
                      effort=weights.get("effort", "activation"), tendon=weights.get("tendon", "rigid"),
                      tendon_stiffness=weights.get("tendon_stiffness", 1.0),
                      jcf=False, compare=False, plot=False, verbose=False)
    res = r["result"]
    forces = os.path.join(r["out_dir"], "JRA_forces.sto")         # the muscles + mew's own moment residual as reserves
    cols, data = ["time"] + list(res.muscles), [res.times] + [res.forces[:, k] for k in range(len(res.muscles))]
    if res.moment_residual is not None:
        for k, dof in enumerate(res.dofs):
            cols.append(f"{dof}_reserve"); data.append(res.moment_residual[:, k])
    write_mot(forces, cols, np.column_stack(data), name="ModelForces", degrees=False)
    lap("forces")
    st = jra._prepare(model, ik_mot, forces, grf_xml, grf_mot, 6.0, quiet)
    jcols, jdata, Fs = jra._joint_table(st, *jra._with_muscles(st, None))
    out = os.path.join(jd, "jra_mew.sto")
    write_mot(out, jcols, jdata, name="Joint Reaction Loads", degrees=False)
    lap("jra")
    mforce = {m: [(b, F) for b, F, _ in parts] for m, parts in st["mpull"].items()}
    jra._contributions(st["model"], st["bidx"], Fs, mforce, st["t"], out.replace(".sto", "_contrib.sto"), quiet)
    lap("contrib")
    resid = float(np.mean(np.abs(res.moment_residual))) if res.moment_residual is not None else float("nan")
    return sec, out, id_sto, resid


# ------------------------------------------------------------------ the comparison
def _metrics(t, f, iv, ref):
    """peak (BW) and, on the common time, RMSE / peak error against in vivo and against the reference pipeline."""
    m = {"peak_BW": float(np.max(f))}
    for key, other in (("invivo", iv), ("opensim", ref)):
        if other is None:
            continue
        to, fo = other
        lo, hi = max(t[0], to[0]), min(t[-1], to[-1])
        tt = np.linspace(lo, hi, 201)
        a, b = np.interp(tt, t, f), np.interp(tt, to, fo)
        m[f"rmse_{key}_BW"] = float(np.sqrt(np.mean((a - b) ** 2)))
        m[f"peak_error_{key}_BW"] = float(a.max() - b.max())
    return m


def compare(session_dir, iteration, trial, out_dir=None, mew_setup=None, replace=False, opensim=True, log=print):
    from bioscout.simulate.mew import mewtwo
    session_dir = os.path.abspath(session_dir)
    cfg, it, _project, models, setup = _session(session_dir, iteration)
    mass = float(cfg.get("body_mass") or 0) or None
    if not mass:
        raise ValueError("session.yaml has no body_mass")
    bw = mass * 9.80665
    side = str(cfg.get("instrumented_side") or "r")[:1].lower()
    joint = str(cfg.get("instrumented_joint") or "hip").lower()
    ms_ = str(it.get("model_scaled"))                           # as Iteration.resolve_model_file: absolute, iteration folder,
    model = next((os.path.normpath(p) for p in (ms_, os.path.join(session_dir, "3_iterations", iteration, ms_),
                                                 os.path.join(session_dir, ms_), os.path.join(models, ms_))   # session, models
                  if os.path.isfile(p)), os.path.join(models, ms_))
    exp = os.path.join(session_dir, "2_experimental", trial)
    trc = os.path.join(exp, "marker_experimental.trc")
    c3d = next((p for p in (os.path.join(session_dir, "1_c3dfiles", trial + ".c3d"), os.path.join(exp, trial + ".c3d"))
                if os.path.isfile(p)), None)
    grf_mot = os.path.join(exp, "grf.mot"); grf_xml = os.path.join(exp, "GRF.xml")
    grf_mot = grf_mot if os.path.isfile(grf_mot) else None
    grf_xml = grf_xml if grf_mot and os.path.isfile(grf_xml) else None
    os_trial = os.path.join(session_dir, "3_iterations", iteration, trial)
    # the same IK settings as the OpenSim run: the marker / coordinate tasks of its setup_IK.xml (a settings file,
    # read only), and the markers the scaled model carries (placed at scaling) -- the marker-set file only for a
    # model without markers
    tasks = next((p for p in (os.path.join(os_trial, "external_biomechanics", "setup_IK.xml"), os.path.join(setup, "IK_task_set.xml"))
                  if os.path.isfile(p)), None)
    markerset = os.path.join(setup, str(it.get("markerset") or ""))
    has_markers = "<Marker " in open(model, encoding="utf-8", errors="replace").read() if os.path.isfile(model) else True
    markerset = markerset if (os.path.isfile(markerset) and not has_markers) else None
    for need, what in ((model, "scaled model"), (trc, "marker_experimental.trc")):
        if not os.path.isfile(need):
            raise FileNotFoundError(f"{what} not found: {need}")
    tr = ((cfg.get("trials") or {}).get(trial) or {}).get("time_range")
    t_range = (float(tr[0]), float(tr[1])) if tr else None
    out_dir = os.path.abspath(out_dir or os.path.join(session_dir, "4_outputs", f"pipelines_{iteration}_{trial}"))
    os.makedirs(out_dir, exist_ok=True)
    weights = dict(weights=dict(MEW_SO_LIKE), effort="activation", passive=False, max_reserve=None, tendon="rigid",
                   tendon_stiffness=1.0)
    mew_name = "SO-like (alpha 100, beta 1, no EMG, no smoothing, active force only)"
    if mew_setup:                 # read_setup -> {"weights": {alpha..}, "effort", "passive", "max_reserve", "tendon", ...}
        from bioscout.simulate.mew.setup_xml import read_setup
        if not os.path.isfile(mew_setup):
            raise FileNotFoundError(f"mew setup not found: {mew_setup}")
        weights.update(read_setup(mew_setup))
        mew_name = os.path.basename(mew_setup)
    log(f"[pipelines] {cfg.get('subject')}/{cfg.get('session')} {iteration} {trial}: {os.path.basename(model)}, {mass:g} kg, "
        f"instrumented {joint}_{side}")

    # ---- pyosim + mew (its own folder; a finished run is reused unless replace) ----
    pm_trial = os.path.join(out_dir, "pyosim_mew", trial)
    pm_json = os.path.join(out_dir, "pyosim_mew", "seconds.json")
    pm_jra = os.path.join(pm_trial, "joint_contact_forces", "jra_mew.sto")
    pm_id = os.path.join(pm_trial, "external_biomechanics", "inverse_dynamics.sto")
    if replace or not (os.path.isfile(pm_json) and os.path.isfile(pm_jra)):
        sec, pm_jra, pm_id, resid = run_pyosim_mew(pm_trial, model, trc, tasks, markerset, grf_mot, grf_xml, t_range, mass, weights, log)
        json.dump({"seconds": sec, "mean_abs_residual_Nm": resid}, open(pm_json, "w"), indent=1)
    pm = json.load(open(pm_json))
    # ---- mewtwo: one pass, from the c3d when the session has it ----
    m2_dir = os.path.join(out_dir, "mewtwo"); os.makedirs(m2_dir, exist_ok=True)
    m2_json, m2_jra = os.path.join(m2_dir, "seconds.json"), os.path.join(m2_dir, "jra_so.sto")
    if replace or not (os.path.isfile(m2_json) and os.path.isfile(m2_jra)):
        acts = None
        spec = it.get("so_actuators")
        if isinstance(spec, dict):                                # the iteration's reserve rule, on pyosim's own ID
            from bioscout.simulate import so_actuators as _sa
            acts = _sa.write_for_run(spec, model, pm_id, os.path.join(m2_dir, "actuators_so.xml"),
                                     *(t_range or (None, None)))
        elif spec and os.path.isfile(os.path.join(setup, str(spec))):
            acts = os.path.join(setup, str(spec))
        kw = dict(tasks=tasks, markerset=markerset, actuators=acts, t_range=t_range, log=lambda *a, **k: None)
        r2 = (mewtwo.run(c3d, model, m2_dir, **kw) if c3d else
              mewtwo.run(trc, model, m2_dir, grf_mot=grf_mot, grf_xml=grf_xml, **kw))
        json.dump({"seconds": r2["seconds"], "input": "c3d" if c3d else "trc + grf.mot"}, open(m2_json, "w"), indent=1)
        for k in ("read", "ik", "id", "paths", "so", "jra", "contrib"):
            log(f"  [mewtwo]       {k:<18} {r2['seconds'].get(k, 0):7.2f} s")
    m2 = json.load(open(m2_json))
    s2 = m2["seconds"]
    m2_sec = {"read": s2.get("read", 0), "ik": s2["ik"], "id": s2["id"], "ma": s2["paths"], "forces": s2["so"],
              "jra": s2["jra"], "contrib": s2.get("contrib", 0)}

    # ---- pyosim + SO: pyosim's own static optimisation on the IK / ID / MA of the pyosim + mew run (shared steps timed once) ----
    ps_dir = os.path.join(out_dir, "pyosim_so"); os.makedirs(ps_dir, exist_ok=True)
    ps_json, ps_jra = os.path.join(ps_dir, "seconds.json"), os.path.join(ps_dir, "jra_so.sto")
    if replace or not (os.path.isfile(ps_json) and os.path.isfile(ps_jra)):
        from bioscout.pyosim import so as pso, jra
        from bioscout.pyosim.io import write_mot
        ik_mot = os.path.join(pm_trial, "external_biomechanics", "joint_angles.mot")
        acts = os.path.join(m2_dir, "actuators_so.xml"); acts = acts if os.path.isfile(acts) else None
        t0 = time.perf_counter()
        pso.run(model, ik_mot, pm_id, ps_dir, actuators=acts, t_range=t_range, log=lambda *a, **k: None)
        t1 = time.perf_counter()
        st = jra._prepare(model, ik_mot, os.path.join(ps_dir, "SO_StaticOptimization_force.sto"), grf_xml, grf_mot, 6.0, lambda *a, **k: None)
        jcols, jdata, _Fs = jra._joint_table(st, *jra._with_muscles(st, None))
        write_mot(ps_jra, jcols, jdata, name="Joint Reaction Loads", degrees=False)
        json.dump({"seconds": {"so": round(t1 - t0, 3), "jra": round(time.perf_counter() - t1, 3)}}, open(ps_json, "w"), indent=1)
        log(f"  [pyosim + SO]  forces {t1 - t0:7.2f} s, JRA {time.perf_counter() - t1:7.2f} s")
    ps = json.load(open(ps_json))["seconds"]
    ps_sec = {k: pm["seconds"].get(k, 0) for k in ("read", "ik", "id", "ma")}; ps_sec.update(forces=ps["so"], jra=ps["jra"], contrib=0)
    t_s, j_s = _jcf(ps_jra, side, bw)
    # ---- the three results ----
    t_m, j_m = _jcf(pm_jra, side, bw)
    t_2, j_2 = _jcf(m2_jra, side, bw)
    frames = len(t_m)
    engine = str(it.get("engine") or "opensim").lower()
    # ---- OpenSim SO + JRA, run in its own folder of the output (timed); a finished run is reused unless replace ----
    os_dir = os.path.join(out_dir, "opensim"); os_json = os.path.join(os_dir, "seconds.json")
    os_jra = os.path.join(os_dir, "jra_so.sto")
    os_run = None
    if opensim and engine == "opensim":
        if replace or not (os.path.isfile(os_json) and os.path.isfile(os_jra)):
            try:
                os_run, os_jra = run_opensim_so(os_dir, os_trial, model, it, setup, grf_xml, t_range, log)
                json.dump({"seconds": os_run}, open(os_json, "w"), indent=1)
            except ImportError as e:
                log(f"  [OpenSim + SO] skipped: opensim does not import here ({e})")
            except Exception as e:                               # noqa: BLE001 -- the pyosim part still reports
                log(f"  [OpenSim + SO] FAILED: {type(e).__name__}: {e}")
        if os.path.isfile(os_json):
            os_run = json.load(open(os_json))["seconds"]
    if not os.path.isfile(os_jra):                               # an SO + JRA the iteration already has
        os_jra = os.path.join(os_trial, "joint_contact_forces", "jra_so.sto")
    t_o, j_o = (_jcf(os_jra, side, bw) if os.path.isfile(os_jra) else (None, {}))
    os_t = opensim_times(os_trial, frames, os_run)
    iv = _invivo(exp, joint)

    pipes = [("opensim", "OpenSim + SO", t_o, j_o, {k: v[0] for k, v in os_t.items()}, {k: v[1] for k, v in os_t.items()}),
             ("so", "pyosim + SO", t_s, j_s, ps_sec, {}),
             ("mew", "pyosim + mew", t_m, j_m, pm["seconds"], {}),
             ("mewtwo", "pyosim + mewtwo", t_2, j_2, m2_sec, {})]
    import csv
    with open(os.path.join(out_dir, "pipelines_times.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["pipeline"] + STEPS + ["total", "estimated_steps"])
        for key, label, _t, _j, sec, how in pipes:
            w.writerow([label] + [sec.get(k, "") for k in STEPS] + [round(sum(float(sec.get(k, 0) or 0) for k in STEPS), 2),
                                                                   " ".join(k for k in STEPS if how.get(k) == "est.")])
    rows = []
    for key, label, t, j, _sec, _how in pipes:
        for jn in ("hip", "knee", "ankle"):
            if t is None or jn not in j:
                continue
            m = _metrics(t, j[jn], iv if jn == joint else None, (t_o, j_o[jn]) if (key != "opensim" and jn in j_o) else None)
            rows.append({"pipeline": label, "joint": f"{jn}_{side}", **{k: round(v, 3) for k, v in m.items()}})
    keys = ["pipeline", "joint", "peak_BW", "rmse_invivo_BW", "peak_error_invivo_BW", "rmse_opensim_BW", "peak_error_opensim_BW"]
    with open(os.path.join(out_dir, "pipelines_metrics.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(rows)
    tt = np.linspace(t_m[0], t_m[-1], 201)
    cols, data = ["time"], [tt]
    for key, label, t, j, _s, _h in pipes:
        for jn, f in (j or {}).items():
            cols.append(f"{key}_{jn}_{side}_BW"); data.append(np.interp(tt, t, f))
    if iv is not None:
        cols.append(f"invivo_{joint}_{side}_BW"); data.append(np.interp(tt, iv[0], iv[1]))
    np.savetxt(os.path.join(out_dir, "pipelines_jcf.csv"), np.column_stack(data), delimiter=",", header=",".join(cols), comments="", fmt="%.5f")

    page = _html(cfg, iteration, trial, side, joint, frames, pipes, rows, iv, os_t, os.path.isfile(os_jra), engine,
                 mew_name, pm.get("mean_abs_residual_Nm"), m2.get("input"), os.path.basename(model))
    html = os.path.join(out_dir, "pipelines.html")
    open(html, "w", encoding="utf-8").write(page)
    log(f"[pipelines] -> {html}")
    return html


# ------------------------------------------------------------------ the page
def _html(cfg, iteration, trial, side, joint, frames, pipes, rows, iv, os_t, has_os, engine, mew_name, resid, m2_input, model):
    tot = {key: sum(float(sec.get(k, 0) or 0) for k in STEPS) for key, _l, _t, _j, sec, _h in pipes}
    est = sorted({STEP_LABEL[k] for k, v in os_t.items() if v[1] == "est."}, key=list(STEP_LABEL.values()).index)
    th = "".join(f"<th>{STEP_LABEL[k]}</th>" for k in STEPS)
    body = ""
    for key, label, _t, _j, sec, how in pipes:
        tds = ""
        for k in STEPS:
            v = sec.get(k)
            tag = {"est.": '<sup class="e">est.</sup>', "files": '<sup class="f">files</sup>'}.get(how.get(k), "")
            tds += f"<td>{'–' if v in (None, '') else f'{float(v):.1f}'}{tag}</td>"
        sp = f"{tot['opensim'] / tot[key]:.0f}×" if key != "opensim" and tot[key] > 0 else "1×"
        body += (f'<tr><td><span class="dot" style="background:{COLOURS[key]}"></span>{label}</td>{tds}'
                 f"<td><b>{tot[key]:.1f}</b></td><td>{sp}</td></tr>")
    mrow = ""
    f3 = lambda r, k: "–" if r.get(k) is None else f"{r[k]:+.2f}" if "error" in k else f"{r[k]:.2f}"   # noqa: E731
    for r in rows:
        mrow += (f"<tr><td>{r['pipeline']}</td><td>{r['joint']}</td><td>{f3(r, 'peak_BW')}</td><td>{f3(r, 'rmse_invivo_BW')}</td>"
                 f"<td>{f3(r, 'peak_error_invivo_BW')}</td><td>{f3(r, 'rmse_opensim_BW')}</td><td>{f3(r, 'peak_error_opensim_BW')}</td></tr>")
    curves = {}
    for jn in ("hip", "knee", "ankle"):
        tr = []
        if iv is not None and jn == joint:
            tr.append(dict(name="in vivo", x=[round(float(v), 4) for v in iv[0]], y=[round(float(v), 4) for v in iv[1]], c=COLOURS["invivo"], dash="dot", w=3))
        for key, label, t, j, _s, _h in pipes:
            if t is not None and jn in (j or {}):
                tr.append(dict(name=label, x=[round(float(v), 4) for v in t], y=[round(float(v), 4) for v in j[jn]], c=COLOURS[key], dash="solid", w=2))
        if tr:
            curves[jn] = tr
    bars = [dict(name=STEP_LABEL[k], x=[float(sec.get(k, 0) or 0) for _k, _l, _t, _j, sec, _h in pipes]) for k in STEPS]
    labels = [l for _k, l, *_ in pipes]
    notes = [f"OpenSim + SO: StaticOptimization and JointReaction run in this folder (opensim/) on the iteration's own IK and "
             f"external loads, with its reserve rule; IK, ID and MA are the iteration's (read only), their times from timing.json, "
             f"else the step's own files (<sup class=f>files</sup>: setup xml written → last result written), else an estimate "
             f"(<sup class=e>est.</sup>)."]
    if est:
        notes.append(f"Estimated for OpenSim: {', '.join(est)}. SO and JRA = this trial's OpenSim MuscleAnalysis time × the ratio they had "
                     f"on H2R_mew gpk_v4_016 Gehen_01 (same PC, same model family: SO {OPENSIM_REF['so'] / OPENSIM_REF['ma']:.2f}×, "
                     f"JRA {OPENSIM_REF['jra'] / OPENSIM_REF['ma']:.2f}× MA); contributions = one JointReaction per muscle group "
                     f"({OPENSIM_CONTRIB_PER_JRA:.0f}× one JRA, as measured on H2R: 58 runs, 384 s).")
    if not has_os:
        notes.append("<b>No OpenSim joint reaction</b>: opensim did not import or SO / JRA failed (see the terminal), so the OpenSim curve "
                     "and the differences to it are missing and its SO / JRA times are estimates.")
    notes.append(f"pyosim + mew: mew cost {mew_name}; no reserve actuators (its moment residual, mean |{resid:.1f}| N m, is what the joint reaction gets as reserves)."
                 if resid is not None else f"pyosim + mew: mew cost {mew_name}.")
    notes.append(f"mewtwo: one process from {m2_input}; MA = following the muscle paths once (moment arms and the pulls of the joint reaction "
                 f"from the same pass); muscle forces = pyosim static optimisation with the iteration's reserve rule; contributions from the same pulls.")
    notes.append(f"All three on the iteration's scaled model ({model}); every run is in this folder (opensim/, pyosim_mew/, mewtwo/), nothing is written into the iteration.")
    data = json.dumps(dict(curves=curves, bars=bars, labels=labels, colours=[COLOURS[k] for k, *_ in pipes]))
    title = f"{cfg.get('subject')}/{cfg.get('session')} · {iteration} · {trial}"
    return f"""<!doctype html><html lang="en" data-theme="dark"><head><meta charset="utf-8">
<title>Pipelines · {title}</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>
html{{--bg:#f6f7f9;--fg:#1c1e22;--card:#fff;--line:#d9dde3;--mute:#5f6672;--btn:#eceef2;--btnb:#c3c8d1}}
html[data-theme=dark]{{--bg:#16181d;--fg:#e4e6eb;--card:#1f2228;--line:#353a44;--mute:#9aa0aa;--btn:#2a2e36;--btnb:#4a505c}}
body{{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,Segoe UI,sans-serif}}
main{{max-width:1180px;margin:0 auto;padding:22px 20px 60px}}
h1{{font-size:20px;margin:0 0 2px}} h2{{font-size:15px;margin:0 0 10px}} .sub{{color:var(--mute);margin-bottom:18px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:16px}}
table{{border-collapse:collapse;width:100%}} th,td{{padding:6px 10px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}}
th:first-child,td:first-child{{text-align:left}} th{{color:var(--mute);font-weight:600;font-size:12px}}
.dot{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px}}
sup{{font-size:10px;margin-left:3px}} sup.e{{color:#e8853d}} sup.f{{color:var(--mute)}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}} @media(max-width:900px){{.grid{{grid-template-columns:1fr}}}}
.plot{{height:300px}} #bars{{height:230px}} ul{{margin:0;padding-left:18px;color:var(--mute)}} li{{margin:4px 0}}
button{{float:right;background:var(--btn);color:var(--fg);border:1px solid var(--btnb);border-radius:7px;padding:5px 11px;cursor:pointer}}
.wrap{{overflow-x:auto}}
</style></head><body><main>
<button id="th">light / dark</button>
<h1>From markers to joint contact forces: three pipelines</h1>
<div class="sub">{title} · {frames} frames · instrumented {joint}_{side}</div>
<div class="card"><h2>Time per step (s)</h2><div class="wrap"><table><tr><th>pipeline</th>{th}<th>total</th><th>vs OpenSim</th></tr>{body}</table></div>
<div id="bars"></div></div>
<div class="card"><h2>Joint contact force ({side} side, body weights)</h2><div class="grid"><div id="p_hip" class="plot"></div><div id="p_knee" class="plot"></div><div id="p_ankle" class="plot"></div></div></div>
<div class="card"><h2>Peaks and differences (BW)</h2><div class="wrap"><table><tr><th>pipeline</th><th>joint</th><th>peak</th><th>RMSE vs in vivo</th><th>peak − in vivo</th><th>RMSE vs OpenSim</th><th>peak − OpenSim</th></tr>{mrow}</table></div></div>
<div class="card"><h2>How to read it</h2><ul>{''.join(f'<li>{n}</li>' for n in notes)}</ul></div>
</main><script>
const D={data};
let dark=(()=>{{try{{const v=localStorage.getItem("bioscout_theme");if(v)return v==="dark";}}catch(e){{}}return true;}})();
function lay(t,y){{const s=getComputedStyle(document.documentElement),fg=s.getPropertyValue("--fg").trim(),ln=s.getPropertyValue("--line").trim(),cd=s.getPropertyValue("--card").trim();
 return {{title:{{text:t,font:{{size:13,color:fg}}}},paper_bgcolor:"rgba(0,0,0,0)",plot_bgcolor:"rgba(0,0,0,0)",font:{{color:fg,size:11}},margin:{{l:46,r:10,t:34,b:38}},
 xaxis:{{gridcolor:ln,zerolinecolor:ln,title:y?"time (s)":"seconds"}},yaxis:{{gridcolor:ln,zerolinecolor:ln,title:y||"",automargin:true}},
 legend:{{orientation:"h",y:-0.22,font:{{size:10}}}},hoverlabel:{{bgcolor:cd,font:{{color:fg}},bordercolor:ln}},barmode:"stack"}};}}
function draw(){{document.documentElement.dataset.theme=dark?"dark":"light";
 for(const j of ["hip","knee","ankle"]){{const el=document.getElementById("p_"+j);if(!D.curves[j]){{el.style.display="none";continue;}}
  Plotly.react(el,D.curves[j].map(c=>({{x:c.x,y:c.y,name:c.name,mode:"lines",line:{{color:c.c,width:c.w,dash:c.dash}}}})),lay(j,"BW"),{{displayModeBar:false,responsive:true}});}}
 const pal=["#8892a0","#4c9be8","#52c98b","#e8c33d","#e8853d","#c96bd6","#e85d75"];
 Plotly.react("bars",D.bars.map((b,i)=>({{type:"bar",orientation:"h",name:b.name,y:D.labels,x:b.x,marker:{{color:pal[i%pal.length]}}}})),
  Object.assign(lay("",""),{{margin:{{l:120,r:10,t:8,b:60}},yaxis:{{autorange:"reversed",automargin:true}}}}),{{displayModeBar:false,responsive:true}});}}
document.getElementById("th").onclick=()=>{{dark=!dark;try{{localStorage.setItem("bioscout_theme",dark?"dark":"light");}}catch(e){{}}draw();}};
draw();
</script></body></html>"""


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="bioscout results compare pipelines",
                                 description="OpenSim + SO vs pyosim + mew vs mewtwo on one trial (times and joint contact forces)")
    ap.add_argument("session"); ap.add_argument("--iteration", required=True); ap.add_argument("--trial", required=True)
    ap.add_argument("--out", help="output folder (default <session>/4_outputs/pipelines_<iteration>_<trial>)")
    ap.add_argument("--mew-setup", help="a setup_mew xml (default: the SO-like cost)")
    ap.add_argument("--replace", action="store_true", help="run every pipeline again (OpenSim SO + JRA, pyosim + mew, mewtwo)")
    ap.add_argument("--no-opensim", action="store_true", help="do not run OpenSim SO + JRA (its times then estimated)")
    a = ap.parse_args(argv)
    compare(a.session, a.iteration, a.trial, out_dir=a.out, mew_setup=a.mew_setup, replace=a.replace, opensim=not a.no_opensim)
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
