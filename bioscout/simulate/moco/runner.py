"""bioscout.simulate.moco.runner -- build the model, solve MocoInverse, export SO-style .sto files.

Outputs in cfg.out_path:
    moco_config.json        the MocoConfig used
    moco_solution.sto       Moco's own trajectory (controls, multipliers; kinematics re-inserted)
    moco_activation.sto     activations of the solved leg's muscles (OpenSim SO layout)
    moco_force.sto          tendon forces of the solved leg + every reserve's generalised force
                            (OpenSim SO layout: feed it to a JointReaction analysis like StaticOptimization_force.sto)
    moco_summary.json       success, objective and its breakdown, solve time
"""
from __future__ import annotations

import json
import os
import re
import time as _time
from typing import Dict, List, Optional

import numpy as np

from .config import MocoConfig
from .io import write_sto, read_sto


def check() -> Dict[str, Optional[str]]:
    """What is available. Printed by `bioscout simulate moco check`."""
    out = {"opensim": None, "moco": None, "casadi_solver": None}
    try:
        import opensim as osim
        out["opensim"] = osim.GetVersion()
        out["moco"] = "ok" if hasattr(osim, "MocoInverse") and hasattr(osim, "MocoJointReactionGoal") else None
        out["casadi_solver"] = "ok" if hasattr(osim, "MocoCasADiSolver") else None
    except Exception as e:                              # pragma: no cover
        out["opensim"] = None
        out["error"] = str(e)
    return out


# ------------------------------------------------------------------ model
def build_model(cfg: MocoConfig):
    """ModelProcessor: the solved leg keeps its muscles (DeGroote-Fregly, rigid tendon); the other leg's muscles
    go; every free coordinate gets a reserve (solved leg weak, the rest strong); locked coordinates' joints become
    welds and loop-closing weld constraints are dropped (Moco has no locked coordinates)."""
    import opensim as osim
    side, other = cfg.side, ("l" if cfg.side == "r" else "r")
    m = osim.Model(cfg.model_path)
    fs = m.updForceSet()
    for i in reversed(range(fs.getSize())):
        f = fs.get(i)
        if f.getConcreteClassName().endswith("Muscle") and f.getName().endswith(f"_{other}"):
            fs.remove(i)
    m.finalizeConnections()
    s = m.initSystem()
    cs = m.getCoordinateSet()
    free = [cs.get(i).getName() for i in range(cs.getSize())
            if not (cs.get(i).getLocked(s) or cs.get(i).isConstrained(s))]
    weld = sorted({cs.get(i).getJoint().getName() for i in range(cs.getSize()) if cs.get(i).getLocked(s)})
    con = m.updConstraintSet()
    for i in reversed(range(con.getSize())):
        if con.get(i).getConcreteClassName() == "WeldConstraint":
            con.remove(i)
    for n in free:
        act = osim.CoordinateActuator(n)
        act.setName(f"{n}_reserve")
        act.setOptimalForce(cfg.reserve_leg if n.endswith(f"_{side}") else cfg.reserve_strong)
        act.setMinControl(-np.inf)
        act.setMaxControl(np.inf)
        m.addForce(act)
    m.finalizeConnections()
    proc = osim.ModelProcessor(m)
    if weld:
        sv = osim.StdVectorString()
        for j in weld:
            sv.append(j)
        proc.append(osim.ModOpReplaceJointsWithWelds(sv))
    proc.append(osim.ModOpAddExternalLoads(cfg.grf_file))
    proc.append(osim.ModOpIgnoreTendonCompliance())
    proc.append(osim.ModOpReplaceMusclesWithDeGrooteFregly2016())
    if not cfg.passive:
        proc.append(osim.ModOpIgnorePassiveFiberForcesDGF())
    proc.append(osim.ModOpScaleActiveFiberForceCurveWidthDGF(1.5))
    return proc


def _kinematics(cfg: MocoConfig, model=None):
    """IK low-passed like OpenSim SO; with a model: radians + speeds as an absolute-path states table."""
    import opensim as osim
    from scipy.signal import butter, filtfilt
    labs, t, a = read_sto(cfg.ik_file)
    with open(cfg.ik_file) as fh:
        deg = "inDegrees=yes" in fh.read(600).replace(" ", "")
    if cfg.lowpass and cfg.lowpass > 0:
        bb, aa = butter(4, cfg.lowpass / (0.5 / np.mean(np.diff(t))))
        a = filtfilt(bb, aa, a, axis=0)
    if model is None:
        return labs, t, a, deg
    out = osim.TimeSeriesTable(list(t))
    cs = model.getCoordinateSet()
    for i in range(cs.getSize()):
        c = cs.get(i)
        if c.getName() not in labs:
            continue
        q = a[:, labs.index(c.getName())]
        if deg and c.getMotionType() == 1:
            q = np.deg2rad(q)
        p = c.getAbsolutePathString()
        out.appendColumn(p + "/value", osim.Vector(list(q)))
        out.appendColumn(p + "/speed", osim.Vector(list(np.gradient(q, t))))
    return out


def _emg_goal(cfg: MocoConfig):
    import opensim as osim
    labs, t, a = read_sto(cfg.emg_file)
    ref = osim.TimeSeriesTable(list(t))
    goal = osim.MocoControlTrackingGoal("emg_tracking")
    goal.setWeight(cfg.w_emg)
    n = 0
    for ch, muscles in (cfg.emg_map or {}).items():
        if ch not in labs:
            continue
        col = osim.Vector(list(np.clip(a[:, labs.index(ch)], 0, 1)))
        for mname in muscles or []:
            if not mname.endswith(f"_{cfg.side}"):
                continue
            lab = f"{mname}__{ch}"
            ref.appendColumn(lab, col)
            goal.setReferenceLabel(f"/forceset/{mname}", lab)
            if cfg.emg_scale:
                goal.addScaleFactor(f"scale_{mname}", f"/forceset/{mname}", osim.MocoBounds(*cfg.emg_scale))
            n += 1
    if not n:
        raise ValueError("EMG tracking asked but no emg_map channel/muscle matched the EMG file and the model side")
    goal.setReference(osim.TableProcessor(ref))
    goal.setAllowUnusedReferences(True)
    return goal


# ------------------------------------------------------------------ logging
def _log_terminal() -> bool:
    """bioscout user setting `log_terminal` (or --verbose / BIOSCOUT_VERBOSE=1)."""
    if os.environ.get("BIOSCOUT_VERBOSE") == "1":
        return True
    try:
        from bioscout import user_settings as _us
        return bool(_us.load().get("log_terminal"))
    except Exception:
        return True


class _to_log:
    """Send everything written to the process's stdout/stderr -- including OpenSim's C++ logger and Ipopt,
    which bypass sys.stdout -- to `path` while the block runs (file-descriptor level)."""

    def __init__(self, path: str, active: bool):
        self.path, self.active = path, active

    def __enter__(self):
        if not self.active:
            return self
        import sys
        for s in (sys.stdout, sys.stderr):
            try:
                s.flush()
            except Exception:
                pass
        self.f = open(self.path, "a", buffering=1)
        self.saved = (os.dup(1), os.dup(2))
        os.dup2(self.f.fileno(), 1)
        os.dup2(self.f.fileno(), 2)
        # Python's own prints go to the same file: on a Windows console sys.stdout
        # writes through the console handle, which no longer matches fd 1 after the
        # dup2 -> "[WinError 6] The handle is invalid" on the first print
        self.py = (sys.stdout, sys.stderr)
        sys.stdout = sys.stderr = self.f
        return self

    def __exit__(self, *exc):
        if not self.active:
            return False
        import sys
        for s in (sys.stdout, sys.stderr):
            try:
                s.flush()
            except Exception:
                pass
        sys.stdout, sys.stderr = self.py
        os.dup2(self.saved[0], 1)
        os.dup2(self.saved[1], 2)
        os.close(self.saved[0])
        os.close(self.saved[1])
        self.f.close()
        return False


# ------------------------------------------------------------------ run
def run(cfg: MocoConfig, replace: bool = True, verbose: bool = True) -> Dict[str, str]:
    """Solve and export. Returns {key: path}. With log_terminal false (bioscout settings) OpenSim / Ipopt
    output goes to <out>/moco.log only; the terminal shows the start, the log path and the result."""
    quiet = not _log_terminal()
    out_ = os.path.abspath(cfg.out_path)
    os.makedirs(out_, exist_ok=True)
    log = os.path.join(out_, "moco.log")
    if verbose:
        print(f"[Moco] solving {cfg.time[0]:.3f}-{cfg.time[1]:.3f} s, w_emg {cfg.w_emg:g}, w_jcf {cfg.w_jcf:g}"
              + (f" -- details in {log}" if quiet else ""), flush=True)
    # import BEFORE stdout/stderr are redirected: opensim/__init__ prints on import,
    # and on Windows that print into the dup2'd handle raises "[WinError 6] The handle is invalid"
    import opensim  # noqa: F401
    with _to_log(log, quiet):
        files = _run(cfg, replace, verbose=False)
        if cfg.trial_dir:                                    # JRA + figures, like after SO
            from .post import post as _post
            files.update({k: v for k, v in _post(cfg, cfg.trial_dir, log=print).items() if v})
    files["log"] = log
    if verbose:
        try:
            sm = json.load(open(files["summary"]))
            print(f"[Moco] {'solved' if sm['success'] else 'NOT converged (' + sm['status'] + ')'} in "
                  f"{sm['solve_seconds']:.0f} s, objective {sm['objective']:.4g} -> {out_}")
        except Exception:
            pass
    return files


def _run(cfg: MocoConfig, replace: bool = True, verbose: bool = True) -> Dict[str, str]:
    import opensim as osim
    out = os.path.abspath(cfg.out_path)
    os.makedirs(out, exist_ok=True)
    files = {"config": cfg.to_json(os.path.join(out, "moco_config.json"))}
    if not replace and os.path.isfile(os.path.join(out, "moco_force.sto")):
        if verbose:
            print(f"[Moco] results exist: {out}")
        return {k: os.path.join(out, f"moco_{k}.sto") for k in ("solution", "activation", "force")}
    proc = build_model(cfg)
    inv = osim.MocoInverse()
    inv.setName("bioscout_moco")
    inv.setModel(proc)
    tp = osim.TableProcessor(cfg.ik_file)
    if cfg.lowpass and cfg.lowpass > 0:
        tp.append(osim.TabOpLowPassFilter(cfg.lowpass))
    tp.append(osim.TabOpUseAbsoluteStateNames())
    inv.setKinematics(tp)
    inv.set_initial_time(float(cfg.time[0]))
    inv.set_final_time(float(cfg.time[1]))
    inv.set_mesh_interval(cfg.mesh_interval)
    inv.set_kinematics_allow_extra_columns(True)
    inv.set_minimize_sum_squared_activations(False)
    study = inv.initialize()
    problem = study.updProblem()
    problem.updGoal("excitation_effort").setWeight(cfg.w_effort)
    if cfg.w_emg > 0:
        problem.addGoal(_emg_goal(cfg))
    if cfg.w_jcf > 0:
        g = osim.MocoJointReactionGoal("jcf", cfg.w_jcf)
        g.setJointPath(f"/jointset/{cfg.jcf_joint}_{cfg.side}")
        g.setLoadsFrame("child")
        if cfg.jcf_frame:
            g.setExpressedInFramePath(cfg.jcf_frame)
        g.setReactionMeasures(["force-x", "force-y", "force-z"])
        problem.addGoal(g)
    solver = osim.MocoCasADiSolver.safeDownCast(study.updSolver())
    solver.resetProblem(problem)
    solver.set_optim_max_iterations(int(cfg.max_iterations))
    solver.set_optim_convergence_tolerance(cfg.tolerance)
    solver.set_optim_constraint_tolerance(cfg.tolerance)
    t0 = _time.time()
    sol = study.solve()
    ok = sol.success()
    if not ok:
        sol.unseal()                                     # keep the last iterate for inspection
    dt = _time.time() - t0
    # put the kinematics back so outputs can be evaluated
    model = proc.process()
    model.initSystem()
    sol.insertStatesTrajectory(_kinematics(cfg, model), False)
    files["solution"] = os.path.join(out, "moco_solution.sto")
    sol.write(files["solution"])
    # tendon forces + activations of the solved leg, reserve forces
    tab = study.analyze(sol, osim.StdVectorString([".*\\|tendon_force", ".*\\|activation",
                                                   ".*\\|passive_fiber_force"]))
    labs = list(tab.getColumnLabels())
    tt = np.array(tab.getIndependentColumn())
    M = tab.getMatrix().to_numpy()
    mus = [l.split("|")[0].split("/")[-1] for l in labs if l.endswith("|tendon_force")]
    F = np.column_stack([M[:, labs.index(f"/forceset/{m}|tendon_force")] for m in mus])
    A = np.column_stack([M[:, labs.index(f"/forceset/{m}|activation")] for m in mus])
    cn = list(sol.getControlNames())
    C = sol.getControlsTrajectory().to_numpy()
    ts = np.array(sol.getTimeMat()) if hasattr(sol, "getTimeMat") else np.array(sol.getTime().to_numpy())
    res = [c for c in cn if c.endswith("_reserve")]
    fsx = model.getForceSet()
    R_ = np.column_stack([np.interp(tt, ts, C[:, cn.index(c)]) *
                          osim.CoordinateActuator.safeDownCast(fsx.get(c.split("/")[-1])).getOptimalForce() for c in res])
    rnames = [c.split("/")[-1] for c in res]
    files["activation"] = write_sto(os.path.join(out, "moco_activation.sto"), tt, mus, A, "moco_activation")
    files["force"] = write_sto(os.path.join(out, "moco_force.sto"), tt, mus + rnames, np.column_stack([F, R_]),
                               "moco_force")
    # passive fibre force of each muscle (N): what the solve actually used -- all zero unless --passive
    # (ModOpIgnorePassiveFiberForcesDGF); the summary page draws it next to the total force
    try:
        Pp = np.column_stack([M[:, labs.index(f"/forceset/{m}|passive_fiber_force")] for m in mus])
        if not cfg.passive:
            Pp = np.zeros_like(Pp)
        files["force_passive"] = write_sto(os.path.join(out, "moco_force_passive.sto"), tt, mus, Pp,
                                           "moco_force_passive")
    except Exception:                                            # noqa: BLE001
        pass
    br = {}
    try:
        for i in range(problem.createRep().getNumGoals() if False else 0):
            pass
    except Exception:
        pass
    summary = dict(success=bool(ok), status=sol.getStatus(), objective=float(sol.getObjective()),
                   solve_seconds=round(dt, 1), weights=dict(effort=cfg.w_effort, emg=cfg.w_emg, jcf=cfg.w_jcf),
                   time=list(cfg.time), side=cfg.side)
    files["summary"] = os.path.join(out, "moco_summary.json")
    with open(files["summary"], "w") as fh:
        json.dump(summary, fh, indent=2)
    if verbose:
        print(f"[Moco] {'solved' if ok else 'NOT converged (' + sol.getStatus() + ')'} in {dt:.0f} s, "
              f"objective {sol.getObjective():.4g} -> {out}")
    return files
