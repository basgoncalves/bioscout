"""Sensitivity of CEINMS execution to its settings (2026-12-03), uncalibrated model.

pyosim iterations only (CLAUDE.md: never mix engines): bioscout.pyosim.ceinms.Problem is built once per trial
(moment arms, force-length-velocity, EMG envelopes) and solved for every combination, then bioscout.pyosim.jra
gives the joint reaction loads. CEINMS.exe (OpenSim iterations) is not done here: NotImplementedError.

Settings (project sensitivity .yaml, block ``ceinms:`` with ``baseline:`` / ``values:``)::

    alpha     moment tracking, N m^2 (CEINMS's own weighting: alpha * sum (M_muscles - M_ID)^2)
    beta      effort: beta * sum a^2
    gamma     EMG tracking: gamma * sum (a - a_EMG)^2 over the muscles with EMG
    shape_A   EMG-to-activation non-linearity A in [-3, 0) (a = (e^(A u) - 1) / (e^A - 1))
    strength  every max isometric force x this (uncalibrated model: 1)

Runs: <trial>/muscle_forces/ceinms/sensitivity/<tag>/ (CEINMS_forces.sto, Reserves.sto = what the muscles did not
make, JRA_ReactionLoads.sto); sensitivity.csv next to them, as the SO and mew sweeps.

    python -m bioscout.simulate.ceinms_sensitivity <session> --iteration <it> --trial A,B --setup <yaml>
"""
import argparse
import itertools
import os
import sys

import numpy as np

PARAMS = ("alpha", "beta", "gamma", "shape_A", "strength")
DEFAULTS = {"alpha": 1.0, "beta": 1.0, "gamma": 30.0, "shape_A": -1.0, "strength": 1.0}
MODES = ("one_at_a_time", "grid", "both")
JRA_NAME = "JRA_ReactionLoads.sto"


def read_setup(path):
    """-> (baseline, {"mode", "values"})."""
    from bioscout.setupfile import step
    b, vals, mode, _f = step(path, "ceinms")
    base = dict(DEFAULTS)
    for k, v in (b or {}).items():
        if k not in PARAMS:
            raise ValueError(f"{path}: unknown CEINMS setting {k!r}; known: {', '.join(PARAMS)}")
        base[k] = float(v)
    if not vals:
        raise ValueError(f"{path}: ceinms: has no values")
    bad = [k for k in vals if k not in PARAMS]
    if bad:
        raise ValueError(f"{path}: unknown CEINMS sensitivity setting(s) {bad}; known: {', '.join(PARAMS)}")
    if mode not in MODES:
        raise ValueError(f"{path}: mode must be one of {', '.join(MODES)}")
    return base, {"mode": mode, "values": {k: [float(x) for x in (v if isinstance(v, (list, tuple)) else [v])]
                                           for k, v in vals.items()}}


def _num(v):
    return f"{float(v):g}".replace(".", "p").replace("-", "m")


def tag(s):
    return f"a{_num(s['alpha'])}_b{_num(s['beta'])}_g{_num(s['gamma'])}_A{_num(s['shape_A'])}_s{_num(s['strength'])}"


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


def run_trial(itr, tn, setup, replace=False, log=print):
    """All the setup's runs for one trial of a pyosim iteration -> the sensitivity folder."""
    import pandas as pd
    from bioscout.pyosim import ceinms as _pc, jra as _jra
    from bioscout.pyosim.io import write_mot
    from bioscout.simulate.mew import jcf as _jcf
    from bioscout.simulate.mew.sensitivity import _invivo
    from bioscout.sensitivity.viewer import _session_mass
    if itr.engine != "pyosim":
        raise NotImplementedError("CEINMS sensitivity runs on pyosim iterations only (CEINMS.exe: not yet)")
    base, spec = read_setup(setup)
    t = itr.trial(tn, force_type="CEINMS")
    ab = lambda p: os.path.abspath(os.path.join(t.path, str(p)))
    model, ik, idf, emg, grf = ab(t.model_dir), ab(t.ik), ab(t.id), ab(t.ceinms_excitations), ab(t.setup_grf)
    for what, p in (("joint angles", ik), ("inverse dynamics", idf), ("model", model), ("GRF setup", grf)):
        if not os.path.isfile(p):
            raise FileNotFoundError(f"ceinms sensitivity: {what} not found ({p}); run the earlier steps first")
    if not os.path.isfile(emg):
        emg = os.path.join(itr.session_dir, "2_experimental", tn, "emg_filtered_normalised.mot")
    try:
        from bioscout.session.config import resolve_emg_map
        emg_map = resolve_emg_map(itr._cfg, itr.iteration)
    except Exception:                                            # noqa: BLE001
        emg_map = None
    mass = (itr.trial_config(tn) or {}).get("body_mass") or _session_mass(t.path)
    y = itr._cfg or {}
    side = str(y.get("instrumented_side") or "r")[:1].lower()
    mj = str(y.get("instrumented_joint") or "hip").lower()
    target = f"{mj}_{side}"
    sens = os.path.join(t.path, "muscle_forces", "ceinms", "sensitivity")
    os.makedirs(sens, exist_ok=True)
    runs = designs(base, spec)
    quiet = lambda *_: None
    log(f"  [CEINMS sensitivity] {tn} (pyosim, uncalibrated): {len(runs)} runs ({spec['mode']}); EMG: "
        + (os.path.basename(emg) if os.path.isfile(emg) else "none"))
    pb = _pc.Problem(model, ik, idf, emg if os.path.isfile(emg) else None, log=quiet, emg_map=emg_map)
    iv = _invivo(t.path, mj)
    rows = []
    for n, (s, kind) in enumerate(runs, 1):
        tg = tag(s)
        d = os.path.join(sens, tg)
        jf = os.path.join(d, JRA_NAME)
        row = {"run": tg, "kind": kind, **{k: s[k] for k in PARAMS}}
        try:
            if replace or not os.path.isfile(jf):
                os.makedirs(d, exist_ok=True)
                A = float(s["shape_A"])
                X, F, Mm = pb.solve(s["alpha"], s["beta"], s["gamma"], strength=np.full(len(pb.names), float(s["strength"])), A=A)
                _pc._write(pb, d, "", X, F, Mm, A)
                write_mot(os.path.join(d, "Reserves.sto"), ["time"] + [c + "_reserve" for c in pb.coords],
                          np.column_stack([pb.t, pb.M - Mm]), name="Reserves", degrees=False)
                write_mot(os.path.join(d, "NormFibreLengths.sto"), ["time"] + list(pb.names),
                          np.column_stack([pb.t, pb.nl]), name="Normalised fibre lengths", degrees=False)
                _jra.run(model, ik, os.path.join(d, "CEINMS_forces.sto"), grf, jf, log=quiet)
                rmse, er = pb.scores(X, Mm, A)
                with open(os.path.join(d, "scores.txt"), "w") as fh:
                    fh.write(f"{float(np.mean(rmse / np.maximum(np.ptp(pb.M, axis=0), 1.0)) * 100)} {er}\n")
            sc = open(os.path.join(d, "scores.txt")).read().split()
            row["moment_rmse_pct_range"], row["emg_rmse"] = float(sc[0]), float(sc[1])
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
            res = np.abs(pb.M - np.einsum("ncm,nm->nc", pb.R, F))
            row["peak_abs_residual_Nm"], row["mean_abs_residual_Nm"] = float(res.max()), float(res.mean())
            log(f"      {n}/{len(runs)}  {tg}  ok")
        except Exception as e:                                   # noqa: BLE001
            row["error"] = f"{type(e).__name__}: {e}"
            log(f"      {n}/{len(runs)}  {tg}  FAILED: {row['error']}")
        rows.append(row)
    p = os.path.join(sens, "sensitivity.csv")
    pd.DataFrame(rows).to_csv(p, index=False)
    log(f"  [CEINMS sensitivity] -> {sens}")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bioscout.simulate.ceinms_sensitivity",
                                 description="CEINMS (pyosim, uncalibrated) sensitivity of one iteration's trials")
    ap.add_argument("session")
    ap.add_argument("--iteration", required=True)
    ap.add_argument("--trial", required=True, help="comma-separated trial names")
    ap.add_argument("--setup", required=True, help="sensitivity .yaml with a ceinms: block")
    ap.add_argument("--replace", action="store_true")
    a = ap.parse_args(argv)
    from bioscout.session.recording import Session
    s = Session(a.session)
    itr = s.iteration(a.iteration)
    rc = 0
    for tn in [x for x in a.trial.split(",") if x]:
        try:
            run_trial(itr, tn, os.path.abspath(a.setup), replace=a.replace or os.environ.get("BIOSCOUT_SENS_REPLACE") == "1")
        except Exception as e:                                   # noqa: BLE001
            print(f"[CEINMS sensitivity] {tn}: {type(e).__name__}: {e}", file=sys.stderr); rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
