"""Sensitivity of inverse dynamics, and of everything after it, to errors in its inputs (2026-12-04).

Every run perturbs the trial's ground reaction data, runs inverse dynamics on it, then static optimisation and the
joint reaction with the iteration's own SO settings, all with the iteration's engine (CLAUDE.md: never mixed):
a pyosim iteration uses bioscout.pyosim id / so / jra, an OpenSim iteration OpenSim's tools.

Settings (project sensitivity .yaml, block ``id:`` with ``baseline:`` / ``values:``)::

    cop_ap      centre-of-pressure error, mm, + = anterior (the walking direction, from pelvis_tx)
    cop_ml      centre-of-pressure error, mm, + = lateral (away from the midline, per foot)
    grf_filter  low-pass cut-off of the forces and free moments, Hz (4th-order zero-lag Butterworth); 0 = as stored
    kin_filter  low-pass cut-off of the coordinates in ID and SO, Hz (OpenSim's default 6)

The centre-of-pressure shift is a constant offset on every plate while it is loaded (vertical force > 10 N); force
and free moment stay as measured, as a mislocated plate or a wrong plate origin would give.

Runs: <trial>/muscle_forces/id/sensitivity/<tag>/ (grf.mot, GRF.xml, inverse_dynamics.sto, the SO files, jra_so.sto);
sensitivity.csv next to them, as the other sweeps.

    python -m bioscout.simulate.id_sensitivity <session> --iteration <it> --trial A,B --setup <yaml> [--jobs N]
"""
import argparse
import itertools
import os
import sys
import xml.etree.ElementTree as ET

import numpy as np

PARAMS = ("cop_ap", "cop_ml", "grf_filter", "kin_filter", "fmax")
DEFAULTS = {"cop_ap": 0.0, "cop_ml": 0.0, "grf_filter": 0.0, "kin_filter": 6.0, "fmax": "model"}   # fmax: as the SO sweep
MODES = ("one_at_a_time", "grid", "both")
JRA_NAME = "jra_so.sto"
ID_NAME = "inverse_dynamics.sto"
ID_DOFS = ("hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "ankle_angle")
LOADED_N = 10.0


def read_setup(path):
    """-> (baseline, {"mode", "values"})."""
    from bioscout.setupfile import step
    b, vals, mode, _f = step(path, "id")
    base = dict(DEFAULTS)
    for k, v in (b or {}).items():
        if k not in PARAMS:
            raise ValueError(f"{path}: unknown ID setting {k!r}; known: {', '.join(PARAMS)}")
        base[k] = str(v).strip().lower() if k == "fmax" else float(v)
    if not vals:
        raise ValueError(f"{path}: id: has no values")
    bad = [k for k in vals if k not in PARAMS]
    if bad:
        raise ValueError(f"{path}: unknown ID sensitivity setting(s) {bad}; known: {', '.join(PARAMS)}")
    if mode not in MODES:
        raise ValueError(f"{path}: mode must be one of {', '.join(MODES)}")
    return base, {"mode": mode, "values": {k: [(str(x).strip().lower() if k == "fmax" else float(x)) for x in (v if isinstance(v, (list, tuple)) else [v])]
                                           for k, v in vals.items()}}


def _num(v):
    return f"{float(v):g}".replace(".", "p").replace("-", "m")


def tag(s):
    return (f"ap{_num(s['cop_ap'])}_ml{_num(s['cop_ml'])}_gf{_num(s['grf_filter'])}_kf{_num(s['kin_filter'])}"
            + ("" if s.get("fmax", "model") == "model" else "_" + {"scaled": "x1", "handsfield": "hf"}[s["fmax"]]))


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


# ------------------------------------------------------------------ the perturbed ground reaction data
def _read_mot(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        L = fh.read().splitlines()
    k = next(i for i, l in enumerate(L) if l.strip().lower() == "endheader")
    cols = L[k + 1].split()
    data = np.array([[float(x) for x in l.split()] for l in L[k + 2:] if l.strip()])
    return L[:k + 1], cols, data


def _write_mot(path, head, cols, data):
    head = [f"nRows={len(data)}" if l.lower().startswith(("nrows", "datarows")) else l for l in head]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(head) + "\n" + "\t".join(cols) + "\n")
        for r in data:
            fh.write("\t".join(f"{v:.6f}" for v in r) + "\n")


def _walk_sign(ik):
    """+1 when the pelvis moves towards +x over the trial, -1 towards -x (anterior = the walking direction)."""
    try:
        _h, cols, D = _read_mot(ik)
        x = D[:, cols.index("pelvis_tx")]
        return -1.0 if x[-1] - x[0] < 0 else 1.0
    except Exception:                                            # noqa: BLE001
        return 1.0


def perturbed_grf(src_xml, ik, out_dir, s):
    """Write <out_dir>/grf.mot and GRF.xml: the trial's loads with the run's centre-of-pressure error and force filter.
    -> the new GRF.xml."""
    tree = ET.parse(src_xml); root = tree.getroot()
    el = root.find("ExternalLoads")
    df = (el.findtext("datafile") or "").strip()
    src_mot = df if os.path.isabs(df) else os.path.join(os.path.dirname(os.path.abspath(src_xml)), df)
    head, cols, D = _read_mot(src_mot)
    t = D[:, cols.index("time")]
    fwd = _walk_sign(ik)
    ap, ml, fc = float(s["cop_ap"]) / 1000.0, float(s["cop_ml"]) / 1000.0, float(s["grf_filter"])
    for ef in el.iter("ExternalForce"):
        g = lambda k: (ef.findtext(k) or "").strip()             # noqa: E731
        fid, pid, tid, body = g("force_identifier"), g("point_identifier"), g("torque_identifier"), g("applied_to_body")
        if fid + "y" not in cols:
            continue
        loaded = np.abs(D[:, cols.index(fid + "y")]) > LOADED_N   # before filtering: the plate's own contact window
        if fc > 0:
            from scipy.signal import butter, filtfilt
            fs = 1.0 / float(np.median(np.diff(t)))
            if fc >= 0.5 * fs:
                raise ValueError(f"grf_filter {fc:g} Hz is not below the loads' Nyquist frequency ({0.5 * fs:.0f} Hz)")
            b, a = butter(2, fc / (0.5 * fs))                    # forward and back: 4th order, zero lag
            for ident in (fid, tid):
                for ax in "xyz":
                    if ident and ident + ax in cols:
                        k = cols.index(ident + ax)
                        D[:, k] = filtfilt(b, a, D[:, k])
        if pid and (ap or ml):
            lat = (1.0 if body.endswith("_r") else -1.0) * fwd   # lateral: +z for the right foot when walking towards +x
            if pid + "x" in cols:
                D[loaded, cols.index(pid + "x")] += fwd * ap
            if pid + "z" in cols:
                D[loaded, cols.index(pid + "z")] += lat * ml
    os.makedirs(out_dir, exist_ok=True)
    _write_mot(os.path.join(out_dir, "grf.mot"), head, cols, D)
    el.find("datafile").text = "grf.mot"
    out_xml = os.path.join(out_dir, "GRF.xml")
    tree.write(out_xml, encoding="utf-8", xml_declaration=True)
    return out_xml


# ------------------------------------------------------------------ one run
def _one(job):
    """Perturbed loads -> ID -> SO -> JRA, all with the iteration's engine. -> (tag, error or None)."""
    (d, model, ik, grf_src, act_spec, jsrc, s, engine) = job
    try:
        from bioscout.simulate import so_sensitivity as _sos
        grf = perturbed_grf(grf_src, ik, d, s)
        idsto = os.path.join(d, ID_NAME)
        kin = float(s["kin_filter"])
        if engine == "pyosim":
            from bioscout.pyosim import id as _id
            from bioscout.pyosim.model import Model
            _id.run(Model(model), ik, grf, idsto, cutoff=kin, log=lambda *_: None, body_positions=False)
        else:
            from bioscout.simulate import opensim as _os
            _os.run_id(osimModelPath=model, ikOutputPath=ik, grfXmlPath=grf, setupXmlPath=os.path.join(d, "setup_ID.xml"),
                       lowpass=kin)
        if not os.path.isfile(idsto):
            return os.path.basename(d), "inverse dynamics wrote no result"
        so = {**_sos.DEFAULTS, "reserve": (None if "file" in act_spec else float(act_spec.get("default", _sos.DEFAULTS["reserve"]))),
              "filter": kin}                                     # a fixed actuators file is kept as it is
        return _sos._one((d, model, ik, idsto, grf, dict(act_spec), jsrc, so, engine))
    except Exception as e:                                       # noqa: BLE001
        return os.path.basename(d), f"{type(e).__name__}: {e}"


def _id_curves(path, side):
    """{dof: (t, moment)} of the instrumented leg from an inverse_dynamics.sto."""
    from bioscout.sensitivity.viewer import _sto
    cols, D = _sto(path)
    t = D[:, cols.index("time")]
    return {q: (t, D[:, cols.index(f"{q}_{side}_moment")]) for q in ID_DOFS if f"{q}_{side}_moment" in cols}


def run_trial(itr, tn, setup, jobs=1, replace=False, log=print):
    """All the setup's runs for one trial -> the sensitivity folder's sensitivity.csv."""
    import pandas as pd
    from bioscout.simulate.mew import jcf as _jcf
    from bioscout.simulate.mew.sensitivity import _invivo
    from bioscout.sensitivity.viewer import _reserve_peaks, _session_mass
    engine = "pyosim" if itr.engine == "pyosim" else "opensim"
    base, spec = read_setup(setup)
    t = itr.trial(tn)
    ab = lambda p: p if os.path.isabs(str(p)) else os.path.abspath(os.path.join(t.path, str(p)))   # noqa: E731
    model, ik, grf = ab(t.model_dir), ab(t.ik), ab(t.setup_grf)
    for what, p in (("joint angles", ik), ("model", model), ("GRF setup", grf)):
        if not os.path.isfile(p):
            raise FileNotFoundError(f"id sensitivity: {what} not found ({p}); run exbiomec first")
    act_spec = getattr(t, "so_actuators", None)
    if not isinstance(act_spec, dict):                           # a fixed actuators file (2026-12-07)
        f = ab(getattr(t, "actuators_so", "") or "")
        if not os.path.isfile(f):
            raise ValueError("id sensitivity needs the iteration's so_actuators (a rule with `default:`, or an actuators file)")
        act_spec = {"file": f}
    jsrc = ab(t.setup_jra) if getattr(t, "setup_jra", None) else None
    if not (jsrc and os.path.isfile(jsrc)):
        jsrc = os.path.join(str(getattr(t, "setup_dir", "")), "setup_JRA.xml")
    mass = (itr.trial_config(tn) or {}).get("body_mass") or _session_mass(t.path)
    y = itr._cfg or {}
    side = str(y.get("instrumented_side") or "r")[:1].lower()
    mj = str(y.get("instrumented_joint") or "hip").lower()
    target = f"{mj}_{side}"
    sens = os.path.join(t.path, "muscle_forces", "id", "sensitivity")
    os.makedirs(sens, exist_ok=True)
    runs = designs(base, spec)
    todo = [s for s, _ in runs if replace or not os.path.isfile(os.path.join(sens, tag(s), JRA_NAME))]
    log(f"  [ID sensitivity] {tn} ({engine}): {len(runs)} runs ({spec['mode']}; "
        + ", ".join(f"{k} x{len(v)}" for k, v in spec["values"].items()) + f"), {len(todo)} to do, jobs={jobs}")
    from bioscout.simulate.so_sensitivity import fmax_model
    fm = {f: fmax_model(model, f, sens, t.path, log) for f in {s.get("fmax", "model") for s in todo}}
    job_list = [(os.path.join(sens, tag(s)), fm[s.get("fmax", "model")], ik, grf, dict(act_spec), jsrc, s, engine) for s in todo]
    errors = {}

    def done(n, tg, err):
        if err:
            errors[tg] = err
        log(f"      {n}/{len(job_list)}  {tg}  " + ("ok" if not err else f"FAILED: {err}"))

    if jobs and int(jobs) > 1 and len(job_list) > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=int(jobs)) as ex:
            for n, (tg, err) in enumerate(ex.map(_one, job_list), 1):
                done(n, tg, err)
    else:
        for n, j in enumerate(job_list, 1):
            done(n, *_one(j))

    iv = _invivo(t.path, mj)
    try:
        ref = _id_curves(os.path.join(sens, tag(base), ID_NAME), side)
    except Exception:                                            # noqa: BLE001
        ref = {}
    rows = []
    for s, kind in runs:
        tg = tag(s); d = os.path.join(sens, tg)
        row = {"run": tg, "kind": kind, **{k: s[k] for k in PARAMS}}
        try:
            if tg in errors:
                raise RuntimeError(errors[tg])
            tt, f = _jcf.contact_force_magnitude(os.path.join(d, JRA_NAME), target, mass)
            row[f"{target}_peak_BW"], row[f"{target}_mean_BW"] = float(f.max()), float(f.mean())
            if iv is not None:
                r = np.interp(tt, iv[0], iv[1]); ok = (tt >= iv[0][0]) & (tt <= iv[0][-1])
                if ok.sum() > 3:
                    e = f[ok] - r[ok]
                    row["invivo_rmse_BW"] = float(np.sqrt(np.mean(e ** 2)))
                    row["invivo_peak_error_BW"] = float(f[ok].max() - r[ok].max())
            rp = _reserve_peaks(d, side)
            if rp:
                row["peak_abs_reserve_Nm"] = float(max(rp.values()))
            cur = _id_curves(os.path.join(d, ID_NAME), side)
            sq = []
            for q, (tq, m) in cur.items():
                row[f"id_{q}_peak_Nm"] = float(np.max(np.abs(m)))
                if q in ref:
                    sq.append(np.mean((m - np.interp(tq, ref[q][0], ref[q][1])) ** 2))
            if sq:
                row["id_rmse_Nm"] = float(np.sqrt(np.mean(sq)))       # leg moments vs the baseline run's
        except Exception as e:                                   # noqa: BLE001
            row["error"] = f"{type(e).__name__}: {e}"
        rows.append(row)
    p = os.path.join(sens, "sensitivity.csv")
    pd.DataFrame(rows).to_csv(p, index=False)
    log(f"  [ID sensitivity] -> {sens}  ({len(runs) - len(errors)} ok, {len(errors)} failed)")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bioscout.simulate.id_sensitivity",
                                 description="inverse-dynamics input sensitivity (centre of pressure, filters) of one iteration's trials")
    ap.add_argument("session")
    ap.add_argument("--iteration", required=True)
    ap.add_argument("--trial", required=True, help="comma-separated trial names")
    ap.add_argument("--setup", required=True, help="sensitivity .yaml with an id: block")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--replace", action="store_true")
    a = ap.parse_args(argv)
    from bioscout.session.recording import Session
    itr = Session(a.session).iteration(a.iteration)
    rc = 0
    for tn in [x for x in a.trial.split(",") if x]:
        try:
            run_trial(itr, tn, os.path.abspath(a.setup), jobs=a.jobs,
                      replace=a.replace or os.environ.get("BIOSCOUT_SENS_REPLACE") == "1")
        except Exception as e:                                   # noqa: BLE001
            print(f"[ID sensitivity] {tn}: {type(e).__name__}: {e}", file=sys.stderr); rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
