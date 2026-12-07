"""Sensitivity of OpenSim Moco (MocoInverse) to its settings (2026-12-04).

By the iteration's engine (CLAUDE.md: never mix): OpenSim iterations run OpenSim Moco (bioscout.simulate.moco) and
OpenSim JointReaction; pyosim iterations run bioscout.pyosim.moco (a MocoInverse in pure Python: rigid tendon,
whole trial as one QP, needs `pip install osqp`) and pyosim JRA. No OpenSim import on the pyosim path.

Settings (project sensitivity .yaml, block ``moco:`` with ``baseline:`` / ``values:``)::

    reserve_leg    optimal force (N m) of the solved leg's reserves
    w_effort       weight of the effort goal (sum of squared excitations)
    w_jcf          weight of the joint reaction goal at the instrumented joint (0 = off)
    w_emg          EMG tracking weight (0 = off; needs the trial's normalised EMG)
    passive        passive fibre force (true / false)
    mesh_interval  mesh interval (s)

Runs: <trial>/muscle_forces/moco/sensitivity/<tag>/ (moco_force.sto, Reserves.sto, JRA_ReactionLoads.sto);
sensitivity.csv next to them.

    python -m bioscout.simulate.moco_sensitivity <session> --iteration <it> --trial A,B --setup <yaml> [--jobs N]
"""
import argparse
import itertools
import os
import sys

import numpy as np

PARAMS = ("reserve_leg", "w_effort", "w_jcf", "w_emg", "passive", "mesh_interval")
DEFAULTS = {"reserve_leg": 1.0, "w_effort": 1.0, "w_jcf": 0.0, "w_emg": 0.0, "passive": False, "mesh_interval": 0.02}
MODES = ("one_at_a_time", "grid", "both")
JRA_NAME = "JRA_ReactionLoads.sto"


def _val(k, v):
    if k == "passive":
        return v if isinstance(v, bool) else str(v).strip().lower() in ("true", "1", "yes")
    return float(v)


def read_setup(path):
    from bioscout.setupfile import step
    b, vals, mode, _f = step(path, "moco")
    base = dict(DEFAULTS)
    for k, v in (b or {}).items():
        if k not in PARAMS:
            raise ValueError(f"{path}: unknown Moco setting {k!r}; known: {', '.join(PARAMS)}")
        base[k] = _val(k, v)
    if not vals:
        raise ValueError(f"{path}: moco: has no values")
    bad = [k for k in vals if k not in PARAMS]
    if bad:
        raise ValueError(f"{path}: unknown Moco sensitivity setting(s) {bad}; known: {', '.join(PARAMS)}")
    if mode not in MODES:
        raise ValueError(f"{path}: mode must be one of {', '.join(MODES)}")
    return base, {"mode": mode, "values": {k: [_val(k, x) for x in (v if isinstance(v, (list, tuple)) else [v])]
                                           for k, v in vals.items()}}


def _num(v):
    return f"{float(v):g}".replace(".", "p").replace("-", "m")


def tag(s):
    return (f"r{_num(s['reserve_leg'])}_e{_num(s['w_effort'])}_j{_num(s['w_jcf'])}_g{_num(s['w_emg'])}"
            f"_p{int(bool(s['passive']))}_m{_num(s['mesh_interval'])}")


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


def _one_pyosim(job):
    """One pyosim MocoInverse (bioscout.pyosim.moco) + pyosim JRA. -> (tag, error or None)."""
    d, trial_dir, model, emg, side, joint, s, (ik, idf, grf, emg_map, mass) = job[:8]
    try:
        from bioscout.pyosim import moco as _pm, jra as _jra
        from bioscout.pyosim.io import read_sto, write_mot
        os.makedirs(d, exist_ok=True)
        _pm.run(model, ik, idf, d, emg_mot=emg if emg and os.path.isfile(emg) else None, emg_map=emg_map, side=side,
                body_mass=mass, w_effort=float(s["w_effort"]), w_emg=float(s["w_emg"]), w_jcf=float(s["w_jcf"]),
                jcf_joint=joint, reserve_leg=float(s["reserve_leg"]), passive=bool(s["passive"]),
                mesh_interval=float(s["mesh_interval"]), log=lambda *_: None)
        f = os.path.join(d, "moco_force.sto")
        cols, D, _ = read_sto(f)
        rc = [k for k, c in enumerate(cols) if c.endswith("_reserve")]
        write_mot(os.path.join(d, "Reserves.sto"), ["time"] + [cols[k] for k in rc],
                  np.column_stack([D[:, cols.index("time")]] + [D[:, k] for k in rc]), name="Reserves", degrees=False)
        _jra.run(model, ik, f, grf, os.path.join(d, JRA_NAME), log=lambda *_: None)
        return os.path.basename(d), None
    except Exception as e:                                       # noqa: BLE001
        return os.path.basename(d), f"{type(e).__name__}: {e}"


def _one(job):
    """One MocoInverse + OpenSim JointReaction (its own process when jobs > 1). -> (tag, error or None)."""
    if len(job) > 7:
        return _one_pyosim(job)
    d, trial_dir, model, emg, side, joint, s = job
    try:
        from bioscout.simulate.moco.cli import config_for_trial
        from bioscout.simulate.moco import runner as _run, post as _post
        from bioscout.simulate.moco.io import read_sto, write_sto
        os.makedirs(d, exist_ok=True)
        use_emg = float(s["w_emg"]) > 0 and emg and os.path.isfile(emg)
        cfg = config_for_trial(trial_dir, out_dir=d, model=model, emg=emg if use_emg else None,
                               side=side, w_effort=float(s["w_effort"]), w_emg=float(s["w_emg"]) if use_emg else 0.0,
                               w_jcf=float(s["w_jcf"]), jcf_joint=joint, reserve_leg=float(s["reserve_leg"]),
                               passive=bool(s["passive"]), mesh_interval=float(s["mesh_interval"]))
        cfg.trial_dir = ""                                       # no post (figures, trial JRA): this run only
        _run.run(cfg, replace=True, verbose=False)
        f = os.path.join(d, "moco_force.sto")
        if not os.path.isfile(f):
            return os.path.basename(d), "Moco wrote no force file"
        labs, t, F = read_sto(f)
        rc = [k for k, c in enumerate(labs) if c.endswith("_reserve")]
        write_sto(os.path.join(d, "Reserves.sto"), t, [labs[k] for k in rc], F[:, rc], "Reserves")
        if not _post.jra(trial_dir, model, cfg.grf_file, moco_dir=d, out_dir=d):
            return os.path.basename(d), "JointReaction wrote no result"
        return os.path.basename(d), None
    except Exception as e:                                       # noqa: BLE001
        return os.path.basename(d), f"{type(e).__name__}: {e}"


def run_trial(itr, tn, setup, jobs=1, replace=False, log=print):
    import pandas as pd
    from bioscout.simulate.mew import jcf as _jcf
    from bioscout.simulate.mew.sensitivity import _invivo
    from bioscout.sensitivity.viewer import _session_mass
    pyo = itr.engine == "pyosim"                                 # pyosim: bioscout.pyosim.moco; opensim: OpenSim Moco
    base, spec = read_setup(setup)
    t = itr.trial(tn, force_type="CEINMS") if pyo else itr.trial(tn)
    model = os.path.abspath(os.path.join(t.path, str(t.model_dir)))
    emg = os.path.join(itr.session_dir, "2_experimental", tn, "emg_filtered_normalised.mot")
    extra = ()
    if pyo:
        ab = lambda p: os.path.abspath(os.path.join(t.path, str(p)))   # noqa: E731
        try:
            from bioscout.session.config import resolve_emg_map
            emg_map = resolve_emg_map(itr._cfg, itr.iteration)
        except Exception:                                        # noqa: BLE001
            emg_map = None
        _ce = ab(getattr(t, "ceinms_excitations", "") or "")
        emg = _ce if os.path.isfile(_ce) else emg
    mass = (itr.trial_config(tn) or {}).get("body_mass") or _session_mass(t.path)
    y = itr._cfg or {}
    side = str(y.get("instrumented_side") or "r")[:1].lower()
    mj = str(y.get("instrumented_joint") or "hip").lower()
    target = f"{mj}_{side}"
    if pyo:
        extra = ((ab(t.ik), ab(t.id), ab(t.setup_grf), emg_map, mass),)
    sens = os.path.join(t.path, "muscle_forces", "moco", "sensitivity")
    os.makedirs(sens, exist_ok=True)
    runs = designs(base, spec)
    todo = [(os.path.join(sens, tag(s)), t.path, model, emg, side, mj, s) + extra for s, _ in runs
            if replace or not os.path.isfile(os.path.join(sens, tag(s), JRA_NAME))]
    log(f"  [Moco sensitivity] {tn} ({'pyosim' if pyo else 'OpenSim'}): {len(runs)} runs ({spec['mode']}), {len(todo)} to do, jobs={jobs}")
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
            if pyo:
                from bioscout.pyosim.io import read_sto as _rs
                _c, _D, _ = _rs(os.path.join(d, "Reserves.sto")); rl, R = _c[1:], _D[:, 1:]
            else:
                from bioscout.simulate.moco.io import read_sto
                rl, _t, R = read_sto(os.path.join(d, "Reserves.sto"))
            k = [i for i, c in enumerate(rl) if c.endswith(f"_{side}_reserve")]
            if k:
                row["peak_abs_reserve_Nm"], row["mean_abs_reserve_Nm"] = float(np.abs(R[:, k]).max()), float(np.abs(R[:, k]).mean())
        except Exception as e:                                   # noqa: BLE001
            row["error"] = f"{type(e).__name__}: {e}"
        rows.append(row)
    p = os.path.join(sens, "sensitivity.csv")
    pd.DataFrame(rows).to_csv(p, index=False)
    log(f"  [Moco sensitivity] -> {sens}")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bioscout.simulate.moco_sensitivity",
                                 description="OpenSim Moco sensitivity of one OpenSim iteration's trials")
    ap.add_argument("session")
    ap.add_argument("--iteration", required=True)
    ap.add_argument("--trial", required=True, help="comma-separated trial names")
    ap.add_argument("--setup", required=True, help="sensitivity .yaml with a moco: block")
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
            print(f"[Moco sensitivity] {tn}: {type(e).__name__}: {e}", file=sys.stderr); rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
