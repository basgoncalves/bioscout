"""Sensitivity of computed muscle control (CMC) to its settings (2026-12-04).

By the iteration's engine (CLAUDE.md: never mix): pyosim iterations run bioscout.pyosim.cmc + pyosim JRA; OpenSim
iterations run OpenSim's CMCTool (bioscout.simulate.opensim.run_forward, no replay) + OpenSim JointReaction
(``passive`` is the pyosim muscle model's switch: OpenSim's Millard muscles always have their passive force).

Settings (project sensitivity .yaml, block ``cmc:`` with ``baseline:`` / ``values:``)::

    reserve   optimal force (N m) of the reserves: the `default` of the iteration's so_actuators rule
    kp_scale  every tracking gain kp of the task file x this (kv x its square root: same damping ratio)
    window    CMC look-ahead window (s)
    passive   passive fibre force in the muscle force (true / false)
    filter    low-pass cut-off of the coordinates (Hz)

Runs: <trial>/muscle_forces/cmc/sensitivity/<tag>/ (CMC_Actuation_force.sto, Reserves.sto,
JRA_ReactionLoads.sto + contributions); sensitivity.csv next to them.

    python -m bioscout.simulate.cmc_sensitivity <session> --iteration <it> --trial A,B --setup <yaml> [--jobs N]
"""
import argparse
import itertools
import os
import re
import sys

import numpy as np

PARAMS = ("reserve", "kp_scale", "window", "passive", "filter")
DEFAULTS = {"reserve": 1.0, "kp_scale": 1.0, "window": 0.01, "passive": False, "filter": 6.0}
MODES = ("one_at_a_time", "grid", "both")
JRA_NAME = "JRA_ReactionLoads.sto"
FORCE = "CMC_Actuation_force.sto"


def _val(k, v):
    if k == "passive":
        return v if isinstance(v, bool) else str(v).strip().lower() in ("true", "1", "yes")
    return float(v)


def read_setup(path):
    from bioscout.setupfile import step
    b, vals, mode, _f = step(path, "cmc")
    base = dict(DEFAULTS)
    for k, v in (b or {}).items():
        if k not in PARAMS:
            raise ValueError(f"{path}: unknown CMC setting {k!r}; known: {', '.join(PARAMS)}")
        base[k] = _val(k, v)
    if not vals:
        raise ValueError(f"{path}: cmc: has no values")
    bad = [k for k in vals if k not in PARAMS]
    if bad:
        raise ValueError(f"{path}: unknown CMC sensitivity setting(s) {bad}; known: {', '.join(PARAMS)}")
    if mode not in MODES:
        raise ValueError(f"{path}: mode must be one of {', '.join(MODES)}")
    return base, {"mode": mode, "values": {k: [_val(k, x) for x in (v if isinstance(v, (list, tuple)) else [v])]
                                           for k, v in vals.items()}}


def _num(v):
    return f"{float(v):g}".replace(".", "p").replace("-", "m")


def tag(s):
    return f"r{_num(s['reserve'])}_kp{_num(s['kp_scale'])}_w{_num(s['window'])}_p{int(bool(s['passive']))}_f{_num(s['filter'])}"


def designs(base, spec):
    out, seen = [], set()

    def add(s, kind):
        if tag(s) not in seen:
            seen.add(tag(s)); out.append((dict(s), kind))
    add(base, "baseline")
    if spec["mode"] in ("one_at_a_time", "both"):
        for k, vs in spec["values"].items():
            for v in vs:
                add({**base, k: v}, "one_at_a_time")
    if spec["mode"] in ("grid", "both"):
        ks = list(spec["values"])
        for combo in itertools.product(*(spec["values"][k] for k in ks)):
            add({**base, **dict(zip(ks, combo))}, "grid")
    return out


def _scaled_tasks(src, scale, dst):
    """A copy of the task file with every kp x scale and kv x sqrt(scale)."""
    t = open(src, encoding="utf-8").read()
    f = lambda m, s: m.group(1) + " ".join(f"{float(x) * s:.6g}" for x in m.group(2).split()) + m.group(3)   # noqa: E731
    t = re.sub(r"(<kp>)([^<]*)(</kp>)", lambda m: f(m, scale), t)
    t = re.sub(r"(<kv>)([^<]*)(</kv>)", lambda m: f(m, np.sqrt(scale)) if m.group(2).strip() else m.group(0), t)
    with open(dst, "w", encoding="utf-8") as fh:
        fh.write(t)
    return dst


def _one_opensim(job):
    """One OpenSim CMCTool + OpenSim JointReaction (an OpenSim iteration). -> (tag, error or None)."""
    d, model, ik, idf, grf, tasks, act_spec, s, jsrc = job
    try:
        import shutil
        from bioscout.simulate import opensim as _os, so_actuators as _soa
        from bioscout.simulate.moco.io import read_sto, write_sto
        os.makedirs(d, exist_ok=True)
        act = os.path.join(d, "actuators_cmc.xml")
        _soa.build_from_spec({**act_spec, "default": float(s["reserve"])}, model, idf, act)
        tk = _scaled_tasks(tasks, float(s["kp_scale"]), os.path.join(d, "tasks_CMC.xml")) if tasks else None
        _os.run_forward(osim_modelPath=model, kinematics=ik, grf_xml=grf, actuators=act, tasks=tk, results_dir=d,
                        lowpass_cutoff=float(s["filter"]), cmc_time_window=float(s["window"]), replay=False)
        f0 = os.path.join(d, "cmc", FORCE)
        if not os.path.isfile(f0):
            return os.path.basename(d), "CMC wrote no force file (see the cmc/ folder's log)"
        shutil.copyfile(f0, os.path.join(d, FORCE))
        labs, t, F = read_sto(f0)
        rc = [k for k, c in enumerate(labs) if c.endswith("_reserve")]
        write_sto(os.path.join(d, "Reserves.sto"), t, [labs[k] for k in rc], F[:, rc], "Reserves")
        jm, fs, _ = _soa.plan(model, act)
        js = os.path.join(d, "setup_JRA.xml")
        if jsrc and os.path.isfile(jsrc):
            shutil.copyfile(jsrc, js)
        _os.run_jra(osim_modelPath=jm, ik_output=ik, grf_xml=grf, setup_xml=js,
                    actuators=[os.path.abspath(fs)] if fs else None, muscle_force_path=f0,
                    saveFileName=os.path.join(d, JRA_NAME))
        return os.path.basename(d), None if os.path.isfile(os.path.join(d, JRA_NAME)) else "JointReaction wrote no result"
    except Exception as e:                                       # noqa: BLE001
        return os.path.basename(d), _fail(d, e)


def _fail(d, e):
    msg = f"{type(e).__name__}: {e}"
    try:
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "error.txt"), "w", encoding="utf-8") as fh:
            fh.write(msg + "\n")
    except Exception:                                            # noqa: BLE001
        pass
    return msg


def _one(job):
    """One pyosim CMC + pyosim JRA (its own process when jobs > 1). -> (tag, error or None)."""
    if len(job) > 8:
        return _one_opensim(job)
    d, model, ik, idf, grf, tasks, act_spec, s = job
    try:
        from bioscout.pyosim import cmc as _cmc, jra as _jra
        from bioscout.pyosim.io import read_sto, write_mot
        from bioscout.simulate import so_actuators as _soa
        os.makedirs(d, exist_ok=True)
        act = os.path.join(d, "actuators_cmc.xml")
        _soa.build_from_spec({**act_spec, "default": float(s["reserve"])}, model, idf, act)
        tk = _scaled_tasks(tasks, float(s["kp_scale"]), os.path.join(d, "tasks_CMC.xml")) if tasks else None
        quiet = lambda *_: None                                 # noqa: E731
        _cmc.run(model, ik, grf, d, actuators=act, tasks=tk, cutoff=float(s["filter"]), window=float(s["window"]),
                 passive=bool(s["passive"]), log=quiet)
        f = os.path.join(d, FORCE)
        if not os.path.isfile(f):
            return os.path.basename(d), "CMC wrote no force file"
        cols, D, _ = read_sto(f)
        rc = [k for k, c in enumerate(cols) if c.endswith("_reserve") or c.endswith("_residual")]
        write_mot(os.path.join(d, "Reserves.sto"), ["time"] + [cols[k].replace("_residual", "_reserve") for k in rc],
                  np.column_stack([D[:, cols.index("time")]] + [D[:, k] for k in rc]), name="Reserves", degrees=False)
        _jra.run(model, ik, f, grf, os.path.join(d, JRA_NAME), log=quiet)
        return os.path.basename(d), None
    except Exception as e:                                       # noqa: BLE001
        return os.path.basename(d), _fail(d, e)


def run_trial(itr, tn, setup, jobs=1, replace=False, log=print):
    import pandas as pd
    from bioscout.simulate.mew import jcf as _jcf
    from bioscout.simulate.mew.sensitivity import _invivo
    from bioscout.sensitivity.viewer import _session_mass
    ops = itr.engine == "opensim"                               # OpenSim CMCTool + JointReaction; else pyosim
    base, spec = read_setup(setup)
    t = itr.trial(tn)
    ab = lambda p: os.path.abspath(os.path.join(t.path, str(p)))   # noqa: E731
    model, ik, idf, grf = ab(t.model_dir), ab(t.ik), ab(t.id), ab(t.setup_grf)
    for what, p in (("joint angles", ik), ("inverse dynamics", idf), ("model", model), ("GRF setup", grf)):
        if not os.path.isfile(p):
            raise FileNotFoundError(f"cmc sensitivity: {what} not found ({p}); run the earlier steps first")
    act_spec = getattr(t, "so_actuators", None)
    if not isinstance(act_spec, dict):
        raise ValueError("cmc sensitivity needs the iteration's so actuators as a rule (so: actuators: {default: ...})")
    sd = t.setup_dir() if callable(getattr(t, "setup_dir", None)) else str(getattr(t, "setup_dir", ""))
    proj = os.path.abspath(os.path.join(itr.session_dir, os.pardir, os.pardir, os.pardir))   # <project>/simulations/<p>/<s>
    dirs = [sd, os.path.join(proj, str((itr._cfg or {}).get("setup_dir") or "setupFiles")), os.path.join(proj, "setupFiles")]
    tasks = next((os.path.join(x, f) for x in dirs if x for f in ("tasks_CMC.xml", "tasks_RRA.xml")
                  if os.path.isfile(os.path.join(x, f))), None)
    if not tasks:
        raise FileNotFoundError(f"cmc sensitivity: no tasks_CMC.xml / tasks_RRA.xml in {dirs}: kp_scale would do nothing")
    mass = (itr.trial_config(tn) or {}).get("body_mass") or _session_mass(t.path)
    y = itr._cfg or {}
    side = str(y.get("instrumented_side") or "r")[:1].lower()
    mj = str(y.get("instrumented_joint") or "hip").lower()
    target = f"{mj}_{side}"
    sens = os.path.join(t.path, "muscle_forces", "cmc", "sensitivity")
    os.makedirs(sens, exist_ok=True)
    runs = designs(base, spec)
    jsrc = None
    if ops:
        jsrc = ab(t.setup_jra) if getattr(t, "setup_jra", None) else None
        if not (jsrc and os.path.isfile(jsrc)):
            jsrc = os.path.join(sd, "setup_JRA.xml")
    todo = [(os.path.join(sens, tag(s)), model, ik, idf, grf, tasks, dict(act_spec), s) + ((jsrc,) if ops else ())
            for s, _ in runs
            if replace or not os.path.isfile(os.path.join(sens, tag(s), JRA_NAME))]
    log(f"  [CMC sensitivity] {tn} ({'OpenSim' if ops else 'pyosim'}): {len(runs)} runs ({spec['mode']}), {len(todo)} to do, jobs={jobs}; "
        f"tasks: {os.path.basename(tasks) if tasks else 'none (kp 100, kv 20)'}")
    done = lambda n, tg, err: log(f"      {n}/{len(todo)}  {tg}  " + ("ok" if not err else f"FAILED: {err}"))   # noqa: E731
    if jobs > 1 and len(todo) > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            for n, r in enumerate(ex.map(_one, todo), 1):
                done(n, *r)
    else:
        for n, j in enumerate(todo, 1):
            done(n, *_one(j))
    iv = _invivo(t.path, mj)
    rows = []
    for s, kind in runs:
        tg = tag(s); d = os.path.join(sens, tg); jf = os.path.join(d, JRA_NAME)
        row = {"run": tg, "kind": kind, **{k: s[k] for k in PARAMS}}
        try:
            tt, f = _jcf.contact_force_magnitude(jf, target, mass)
            row[f"{target}_peak_BW"], row[f"{target}_mean_BW"] = float(f.max()), float(f.mean())
            if iv is not None:
                ref = np.interp(tt, iv[0], iv[1]); ok = (tt >= iv[0][0]) & (tt <= iv[0][-1])
                if ok.sum() > 3:
                    e = f[ok] - ref[ok]
                    row["invivo_rmse_BW"] = float(np.sqrt(np.mean(e ** 2)))
                    row["invivo_peak_error_BW"] = float(f[ok].max() - ref[ok].max())
                    ss = float(np.sum((ref[ok] - ref[ok].mean()) ** 2))
                    row["invivo_r2"] = float(1 - np.sum(e ** 2) / ss) if ss > 0 else np.nan
            if ops:
                from bioscout.simulate.moco.io import read_sto as _ms
                _l, _t, _R = _ms(os.path.join(d, "Reserves.sto")); rc, R = ["time"] + list(_l), np.column_stack([_t, _R])
            else:
                from bioscout.pyosim.io import read_sto
                rc, R, _ = read_sto(os.path.join(d, "Reserves.sto"))
            r = np.abs(R[:, [k for k, c in enumerate(rc) if c != "time" and not c.startswith("pelvis")]])
            if r.size:
                row["peak_abs_reserve_Nm"], row["mean_abs_reserve_Nm"] = float(r.max()), float(r.mean())
        except Exception as e:                                   # noqa: BLE001
            ef = os.path.join(d, "error.txt")
            row["error"] = open(ef, encoding="utf-8").read().strip() if os.path.isfile(ef) else f"{type(e).__name__}: {e}"
        rows.append(row)
    p = os.path.join(sens, "sensitivity.csv")
    pd.DataFrame(rows).to_csv(p, index=False)
    log(f"  [CMC sensitivity] -> {sens}")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bioscout.simulate.cmc_sensitivity",
                                 description="CMC (pyosim) sensitivity of one iteration's trials")
    ap.add_argument("session")
    ap.add_argument("--iteration", required=True)
    ap.add_argument("--trial", required=True, help="comma-separated trial names")
    ap.add_argument("--setup", required=True, help="sensitivity .yaml with a cmc: block")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--replace", action="store_true")
    a = ap.parse_args(argv)
    from bioscout.session.recording import Session
    itr = Session(a.session).iteration(a.iteration)
    rc = 0
    for tn in [x for x in a.trial.split(",") if x]:
        try:
            run_trial(itr, tn, os.path.abspath(a.setup), jobs=a.jobs, replace=a.replace or os.environ.get("BIOSCOUT_SENS_REPLACE") == "1")
        except Exception as e:                                   # noqa: BLE001
            print(f"[CMC sensitivity] {tn}: {type(e).__name__}: {e}", file=sys.stderr); rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
