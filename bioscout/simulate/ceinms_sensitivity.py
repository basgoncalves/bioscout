"""Sensitivity of CEINMS execution to its settings and to the EMG processing (2026-12-03, CEINMS.exe 2026-12-07).

Each iteration's own engine (CLAUDE.md: never mixed):

* pyosim iteration: bioscout.pyosim.ceinms.Problem (uncalibrated muscles), built once per EMG input, then
  bioscout.pyosim.jra.
* OpenSim iteration: CEINMS.exe on the trial's own CEINMS execution (muscle_forces/ceinms/ceinms_setup.xml, cfg,
  inputData.xml and the subject they name: the calibrated one when the iteration was calibrated), then OpenSim's
  JointReaction with the SO actuator columns added, as bioscout's CEINMS stage does. Run the iteration's CEINMS stage
  once first.

Settings (project sensitivity .yaml, block ``ceinms:`` with ``baseline:`` / ``values:``)::

    alpha     moment tracking (CEINMS: alpha * sum (M_muscles - M_ID)^2)
    beta      effort: beta * sum a^2
    gamma     EMG tracking: gamma * sum (a - a_EMG)^2 over the muscles with EMG
    shape_A   EMG-to-activation non-linearity A in [-3, 0) (pyosim only; CEINMS.exe reads it from the subject)
    subject   calibrated (the execution's own subject, default) | uncalibrated (ceinms_calibration/subjectUncalibrated.xml)
    strength  every strength coefficient (CEINMS.exe) / max isometric force (pyosim) x this
    emg_bp_low, emg_bp_high, emg_notch, emg_lowpass, emg_norm
              the EMG chain (bioscout.sensitivity.emg_inputs), redone from the c3d's raw EMG. With none of them in
              the baseline, the baseline uses the trial's own emg_filtered_normalised.mot.

Runs: <trial>/muscle_forces/ceinms/sensitivity/<tag>/ (forces, activations, fibre lengths, Reserves.sto = what the
muscles did not make, JRA_ReactionLoads.sto); sensitivity.csv next to them, as the SO and mew sweeps.

    python -m bioscout.simulate.ceinms_sensitivity <session> --iteration <it> --trial A,B --setup <yaml> [--jobs N]
"""
import argparse
import itertools
import os
import shutil
import sys
import xml.etree.ElementTree as ET

import numpy as np

EMG_KEYS = ("emg_bp_low", "emg_bp_high", "emg_notch", "emg_lowpass", "emg_norm")
PARAMS = ("alpha", "beta", "gamma", "shape_A", "strength", "subject") + EMG_KEYS
DEFAULTS = {"alpha": 1.0, "beta": 1.0, "gamma": 30.0, "shape_A": -1.0, "strength": 1.0, "subject": "calibrated"}
MODES = ("one_at_a_time", "grid", "both")
JRA_NAME = "JRA_ReactionLoads.sto"


def _val(k, v):
    return str(v).strip().lower() if k in ("emg_norm", "subject") else float(v)


def read_setup(path):
    """-> (baseline, {"mode", "values"}). EMG settings only appear in the baseline when it gives them."""
    from bioscout.setupfile import step
    b, vals, mode, _f = step(path, "ceinms")
    base = dict(DEFAULTS)
    for k, v in (b or {}).items():
        if k == "emg_source":
            base[k] = str(v).strip().lower(); continue
        if k not in PARAMS:
            raise ValueError(f"{path}: unknown CEINMS setting {k!r}; known: {', '.join(PARAMS)}")
        base[k] = _val(k, v)
    if not vals:
        raise ValueError(f"{path}: ceinms: has no values")
    bad = [k for k in vals if k not in PARAMS]
    if bad:
        raise ValueError(f"{path}: unknown CEINMS sensitivity setting(s) {bad}; known: {', '.join(PARAMS)}")
    if mode not in MODES:
        raise ValueError(f"{path}: mode must be one of {', '.join(MODES)}")
    return base, {"mode": mode, "values": {k: [_val(k, x) for x in (v if isinstance(v, (list, tuple)) else [v])]
                                           for k, v in vals.items()}}


def _num(v):
    return f"{float(v):g}".replace(".", "p").replace("-", "m")


def uses_chain(s):
    return any(k in s for k in EMG_KEYS)


def tag(s):
    from bioscout.sensitivity import emg_inputs as _ei
    t = f"a{_num(s['alpha'])}_b{_num(s['beta'])}_g{_num(s['gamma'])}_A{_num(s['shape_A'])}_s{_num(s['strength'])}"
    t += "_uncal" if str(s.get("subject", "")).lower() == "uncalibrated" else ""
    return t + ("_" + _ei.tag(s) if uses_chain(s) else "")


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


def _emg_file(itr, tn, own, s, log):
    if not uses_chain(s):
        return own
    from bioscout.sensitivity import emg_inputs as _ei
    return _ei.excitations(itr.session_dir, tn, s, log=log)


def _sto(p):
    from bioscout.sensitivity.viewer import _sto as _r
    return _r(p)


def _metrics(row, d, jf, target, mass, iv, M_err=None, emg_err=None):
    from bioscout.simulate.mew import jcf as _jcf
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
    if M_err is not None:
        row["moment_rmse_pct_range"] = M_err
    if emg_err is not None:
        row["emg_rmse"] = emg_err
    rp = os.path.join(d, "Reserves.sto")
    if os.path.isfile(rp):
        c, R = _sto(rp)
        r = np.abs(R[:, 1:])
        row["peak_abs_residual_Nm"], row["mean_abs_residual_Nm"] = float(r.max()), float(r.mean())


# ------------------------------------------------------------------ CEINMS.exe (OpenSim iterations)
def _abs_paths(xml_in, xml_out, base_dir, keys, set_=None):
    """Copy an XML with the text of ``keys`` (tag names, any depth) made absolute against base_dir; set_: {tag: text}."""
    tree = ET.parse(xml_in); root = tree.getroot()
    for el in root.iter():
        if el.tag in keys and (el.text or "").strip() and not os.path.isabs(el.text.strip()):
            el.text = os.path.normpath(os.path.join(base_dir, el.text.strip()))
    for k, v in (set_ or {}).items():
        e = root.find(".//" + k)
        if e is None:
            raise ValueError(f"{os.path.basename(xml_in)} has no <{k}>")
        e.text = str(v)
    tree.write(xml_out, encoding="utf-8", xml_declaration=True)
    return xml_out


def _one_exe(job):
    """One CEINMS.exe execution + OpenSim JointReaction. -> (tag, error or None)."""
    d, src, s, emg, tdict = job
    try:
        from bioscout import utils
        from bioscout.simulate.ceinms.commands import ceinms_terminal
        os.makedirs(d, exist_ok=True)
        cdir = os.path.dirname(src["setup"])
        root = ET.parse(src["setup"]).getroot()
        subj = os.path.normpath(os.path.join(cdir, root.findtext("subjectFile").strip()))
        if str(s.get("subject", "")).lower() == "uncalibrated":          # the iteration's uncalibrated muscles
            subj = os.path.join(os.path.dirname(subj), "subjectUncalibrated.xml")
            if not os.path.isfile(subj):
                raise FileNotFoundError(f"subject: uncalibrated needs {subj}")
        # subject: every strength coefficient x strength
        st = ET.parse(subj)
        for e in st.getroot().iter("strengthCoefficient"):
            e.text = f"{float(e.text) * float(s['strength']):.6f}"
        st.write(os.path.join(d, "subject.xml"), encoding="utf-8", xml_declaration=True)
        _abs_paths(src["cfg"], os.path.join(d, "ceinms_cfg.xml"), cdir, (),
                   {"alpha": f"{float(s['alpha']):g}", "beta": f"{float(s['beta']):g}", "gamma": f"{float(s['gamma']):g}"})
        keys = ("muscleTendonLengthFile", "excitationsFile", "momentArmsFile", "externalTorquesFile", "motionFile", "externalLoadsFile")
        _abs_paths(src["input"], os.path.join(d, "inputData.xml"), cdir, keys, {"excitationsFile": emg})
        setup = os.path.join(d, "ceinms_setup.xml")
        _abs_paths(src["setup"], setup, cdir, ("excitationGeneratorFile",),
                   {"subjectFile": os.path.join(d, "subject.xml"), "inputDataFile": os.path.join(d, "inputData.xml"),
                    "executionFile": os.path.join(d, "ceinms_cfg.xml"), "outputDirectory": d})
        ceinms_terminal(executable_path=utils.CEINMS_EXE, setupXML_path=setup)
        if not os.path.isfile(os.path.join(d, "MuscleForces.sto")):
            return os.path.basename(d), "CEINMS.exe wrote no MuscleForces.sto (see out.txt in the run folder)"
        _jra_exe(d, tdict)
        if not os.path.isfile(os.path.join(d, JRA_NAME)):
            return os.path.basename(d), "JointReaction wrote no result"
        return os.path.basename(d), None
    except Exception as e:                                       # noqa: BLE001
        return os.path.basename(d), f"{type(e).__name__}: {e}"


def _jra_exe(d, T):
    """OpenSim JointReaction on the run's CEINMS forces, with the SO actuator columns (reserves = ID - muscle moment,
    pelvis residuals / GRF from SO) added as bioscout's CEINMS stage adds them."""
    import pandas as pd
    from bioscout.simulate import opensim as _os, so_actuators as _soa
    from bioscout.utils import load_any_data_file, write_sto_file
    ce = load_any_data_file(os.path.join(d, "MuscleForces.sto"))
    so = load_any_data_file(T["so_forces"]); idm = load_any_data_file(T["id"])
    t = ce["time"].to_numpy(float)
    acts = {}
    for e in ET.parse(T["actuators"]).getroot().iter():
        if e.tag.endswith("Actuator") and e.get("name") and e.findtext("coordinate"):
            acts[e.get("name")] = e.findtext("coordinate").strip()
    muscles = [c for c in ce.columns if c != "time" and c not in acts]
    out = ce[["time"] + muscles].copy()
    res = {}
    for a, coord in acts.items():
        col = coord + ("_force" if coord.endswith(("_tx", "_ty", "_tz")) else "_moment")
        if col not in idm.columns:
            continue
        mid = np.interp(t, idm["time"].to_numpy(float), idm[col].to_numpy(float))
        f = os.path.join(T["ma"], f"_MuscleAnalysis_MomentArm_{coord}.sto")
        mm = np.zeros_like(t)
        if os.path.isfile(f):
            ma = load_any_data_file(f); tm = ma["time"].to_numpy(float)
            for m in muscles:
                if m in ma.columns:
                    mm += np.interp(t, tm, ma[m].to_numpy(float)) * out[m].to_numpy(float)
        out[a] = mid - mm; res[coord + "_reserve"] = mid - mm
    for c in so.columns:
        if c != "time" and c not in out.columns and c not in muscles:
            out[c] = np.interp(t, so["time"].to_numpy(float), so[c].to_numpy(float))
    forces = os.path.join(d, "MuscleForces_jra.sto")
    write_sto_file(out, forces)
    write_sto_file(pd.DataFrame({"time": t, **res}), os.path.join(d, "Reserves.sto"))
    jm, fs, _ = _soa.plan(T["model"], T["actuators"])
    setup = os.path.join(d, "setup_JRA.xml")
    shutil.copyfile(T["setup_jra"], setup)
    _os.run_jra(osim_modelPath=jm, ik_output=T["ik"], grf_xml=T["grf"], setup_xml=setup,
                actuators=[os.path.abspath(fs)] if fs else None, muscle_force_path=forces,
                saveFileName=os.path.join(d, JRA_NAME))


def _exe_scores(d, src_input, emg, emg_map):
    """(moment RMSE % of each coordinate's ID range, EMG RMSE of the EMG-driven muscles) of a CEINMS.exe run."""
    from bioscout.utils import load_any_data_file
    m_err = e_err = None
    try:
        tq = load_any_data_file(os.path.join(d, "Torques.sto"))
        ext = ET.parse(src_input).getroot().findtext("externalTorquesFile").strip()
        ext = ext if os.path.isabs(ext) else os.path.normpath(os.path.join(os.path.dirname(src_input), ext))
        idm = load_any_data_file(ext)
        t = tq["time"].to_numpy(float); v = []
        for c in tq.columns:
            k = c if c in idm.columns else c + "_moment"
            if c == "time" or k not in idm.columns:
                continue
            ref = np.interp(t, idm["time"].to_numpy(float), idm[k].to_numpy(float))
            v.append(np.sqrt(np.mean((tq[c].to_numpy(float) - ref) ** 2)) / max(np.ptp(ref), 1.0) * 100)
        m_err = float(np.mean(v)) if v else None
    except Exception:                                            # noqa: BLE001
        pass
    try:
        ex = load_any_data_file(os.path.join(d, "Activations.sto")); E = load_any_data_file(emg)
        t = ex["time"].to_numpy(float); v = []
        for ch, ms in (emg_map or {}).items():
            if ch not in E.columns:
                continue
            ref = np.interp(t, E["time"].to_numpy(float), E[ch].to_numpy(float))
            for m in ms:
                if m in ex.columns:
                    v.append(np.sqrt(np.mean((ex[m].to_numpy(float) - ref) ** 2)))
        e_err = float(np.mean(v)) if v else None
    except Exception:                                            # noqa: BLE001
        pass
    return m_err, e_err


def _run_exe(itr, tn, t, base, runs, sens, todo, jobs, emg_own, emg_map, log):
    ab = lambda p: p if os.path.isabs(str(p)) else os.path.abspath(os.path.join(t.path, str(p)))   # noqa: E731
    cdir = os.path.join(t.path, "muscle_forces", "ceinms")
    src = {"setup": os.path.join(cdir, "ceinms_setup.xml"), "cfg": os.path.join(cdir, "ceinms_cfg.xml"),
           "input": os.path.join(cdir, "inputData.xml")}
    miss = [k for k, p in src.items() if not os.path.isfile(p)]
    if miss:
        raise FileNotFoundError(f"ceinms sensitivity (CEINMS.exe): {', '.join(os.path.basename(src[k]) for k in miss)} not in "
                                f"{cdir}; run this iteration's ceinms stage on {tn} once first")
    from bioscout.simulate import so_actuators as _soa                                       # noqa: F401
    T = {"so_forces": ab(t.so_forces), "id": ab(t.id), "ma": ab(t.ma), "actuators": ab(t.actuators_so),
         "model": str(t.model_dir), "ik": ab(t.ik), "grf": ab(t.setup_grf),
         "setup_jra": next((p for p in (ab(getattr(t, "setup_jra_ceinms", "") or ""), ab(getattr(t, "setup_jra", "") or ""),
                                         os.path.join(str(getattr(t, "setup_dir", "")), "setup_JRA.xml")) if os.path.isfile(p)), None)}
    for k in ("so_forces", "id", "actuators", "ik", "grf"):
        if not os.path.isfile(T[k]):
            raise FileNotFoundError(f"ceinms sensitivity (CEINMS.exe): {k} not found ({T[k]}); run so first")
    job_list = [(os.path.join(sens, tag(s)), src, s, _emg_file(itr, tn, emg_own, s, log), T) for s in todo]
    errors = {}
    if jobs and int(jobs) > 1 and len(job_list) > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=int(jobs)) as ex:
            for n, (tg, err) in enumerate(ex.map(_one_exe, job_list), 1):
                errors[tg] = err; log(f"      {n}/{len(job_list)}  {tg}  " + ("ok" if not err else f"FAILED: {err}"))
    else:
        for n, j in enumerate(job_list, 1):
            tg, err = _one_exe(j)
            errors[tg] = err; log(f"      {n}/{len(job_list)}  {tg}  " + ("ok" if not err else f"FAILED: {err}"))
    return src, {k: v for k, v in errors.items() if v}


def run_trial(itr, tn, setup, replace=False, jobs=1, log=print):
    """All the setup's runs for one trial -> the sensitivity folder."""
    import pandas as pd
    from bioscout.simulate.mew.sensitivity import _invivo
    from bioscout.sensitivity.viewer import _session_mass
    engine = "pyosim" if itr.engine == "pyosim" else "opensim"
    base, spec = read_setup(setup)
    t = itr.trial(tn, force_type="CEINMS")
    ab = lambda p: p if os.path.isabs(str(p)) else os.path.abspath(os.path.join(t.path, str(p)))   # noqa: E731
    emg_own = ab(t.ceinms_excitations)
    if not os.path.isfile(emg_own):
        emg_own = os.path.join(itr.session_dir, "2_experimental", tn, "emg_filtered_normalised.mot")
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
    todo = [s for s, _ in runs if replace or not os.path.isfile(os.path.join(sens, tag(s), JRA_NAME))]
    log(f"  [CEINMS sensitivity] {tn} ({'CEINMS.exe' if engine == 'opensim' else 'pyosim, uncalibrated'}): {len(runs)} runs "
        f"({spec['mode']}), {len(todo)} to do; EMG baseline: "
        + ("EMG chain " + __import__("bioscout.sensitivity.emg_inputs", fromlist=["tag"]).tag(base) if uses_chain(base)
           else os.path.relpath(emg_own, itr.session_dir)))
    iv = _invivo(t.path, mj)
    rows, errors = [], {}
    if engine == "opensim":
        src, errors = _run_exe(itr, tn, t, base, runs, sens, todo, jobs, emg_own, emg_map, log)
        for s, kind in runs:
            tg = tag(s); d = os.path.join(sens, tg)
            row = {"run": tg, "kind": kind, **{k: s.get(k) for k in PARAMS}}
            try:
                if tg in errors:
                    raise RuntimeError(errors[tg])
                me, ee = _exe_scores(d, src["input"], _emg_file(itr, tn, emg_own, s, log), emg_map)
                _metrics(row, d, os.path.join(d, JRA_NAME), target, mass, iv, me, ee)
            except Exception as e:                               # noqa: BLE001
                row["error"] = f"{type(e).__name__}: {e}"
            rows.append(row)
    else:
        from bioscout.pyosim import ceinms as _pc, jra as _jra
        from bioscout.pyosim.io import write_mot
        model, ik, idf, grf = ab(t.model_dir), ab(t.ik), ab(t.id), ab(t.setup_grf)
        for what, p in (("joint angles", ik), ("inverse dynamics", idf), ("model", model), ("GRF setup", grf)):
            if not os.path.isfile(p):
                raise FileNotFoundError(f"ceinms sensitivity: {what} not found ({p}); run the earlier steps first")
        quiet = lambda *_: None                                  # noqa: E731
        problems = {}
        for n, (s, kind) in enumerate(runs, 1):
            tg = tag(s); d = os.path.join(sens, tg); jf = os.path.join(d, JRA_NAME)
            row = {"run": tg, "kind": kind, **{k: s.get(k) for k in PARAMS}}
            try:
                emg = _emg_file(itr, tn, emg_own, s, log)
                if emg not in problems:                          # one problem per EMG input
                    problems[emg] = _pc.Problem(model, ik, idf, emg if os.path.isfile(emg) else None, log=quiet, emg_map=emg_map)
                pb = problems[emg]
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
                _metrics(row, d, jf, target, mass, iv, float(sc[0]), float(sc[1]))
                log(f"      {n}/{len(runs)}  {tg}  ok")
            except Exception as e:                               # noqa: BLE001
                row["error"] = f"{type(e).__name__}: {e}"; errors[tg] = row["error"]
                log(f"      {n}/{len(runs)}  {tg}  FAILED: {row['error']}")
            rows.append(row)
    p = os.path.join(sens, "sensitivity.csv")
    pd.DataFrame(rows).to_csv(p, index=False)
    log(f"  [CEINMS sensitivity] -> {sens}  ({len(runs) - len(errors)} ok, {len(errors)} failed)")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bioscout.simulate.ceinms_sensitivity",
                                 description="CEINMS sensitivity of one iteration's trials (CEINMS.exe or pyosim, by the iteration's engine)")
    ap.add_argument("session")
    ap.add_argument("--iteration", required=True)
    ap.add_argument("--trial", required=True, help="comma-separated trial names")
    ap.add_argument("--setup", required=True, help="sensitivity .yaml with a ceinms: block")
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
            print(f"[CEINMS sensitivity] {tn}: {type(e).__name__}: {e}", file=sys.stderr); rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
