"""Sensitivity of Static Optimisation (OpenSim or pyosim, by the iteration's engine) to its settings (2026-12-02). The SO twin of
``bioscout.simulate.mew.sensitivity``: same setup pattern, same summary files.

A bioscout file in the project's setupFiles/ (NOT OpenSim's setup_SO.xml, which bioscout writes per trial)::

    <BioScout Version="3.3.3">
        <SOSensitivity>
            <reserve>1</reserve>            <!-- the baseline -->
            <exponent>2</exponent>
            <physiology>true</physiology>
            <strength>1</strength>
            <filter>6</filter>
            <sensitivity mode="both">       <!-- one_at_a_time | grid | both -->
                <reserve>1 5 20 50</reserve>
                <exponent>2 3</exponent>
                <physiology>true false</physiology>
                <strength>0.75 1 1.5</strength>
                <filter>6 10</filter>
            </sensitivity>
        </SOSensitivity>
    </BioScout>

    reserve      optimal force (N m) of the reserve actuators: the `default` of the iteration's so_actuators rule
                 (the pelvis residuals, knee_adduction, ... keep what the rule says)
    exponent     StaticOptimization activation_exponent (2 = sum of squared activations)
    physiology   use_muscle_physiology: the force-length-velocity state limits each muscle
    strength     every muscle's max_isometric_force x this (a copy of the model, in the run's folder)
    filter       low-pass cut-off (Hz) of the coordinates before SO

session.yaml: ``iterations.<it>.so: {sensitivity: setup_so_sensitivity.xml}``; run with
``bioscout simulate <session> so --iteration <it> --trial <trial> --sensitivity [JOBS]``.

Every run is a full OpenSim Static Optimisation + OpenSim JointReaction in
``<trial>/muscle_forces/so/sensitivity/<tag>/`` (tag = r1_e2_p1_s1_f6). The trial's own
muscle_forces/so result is never touched. Summary files next to the runs: sensitivity.csv,
sensitivity_effects.csv, sensitivity_pairs.csv, sensitivity.png, sensitivity_effects.png and
sensitivity_contributions.csv/.png.

Engine = the iteration's (2026-12-03, CLAUDE.md: never mix): an OpenSim iteration runs OpenSim SO + JointReaction
per combination; a pyosim iteration runs ``bioscout.pyosim.so`` + ``bioscout.pyosim.jra`` (no OpenSim import) and
also writes the muscle-group contributions (``contributions_pyosim/``, pyosim on pyosim forces). An OpenSim
iteration gets no contributions here (no pyosim on OpenSim forces).
"""
from __future__ import annotations

import itertools
import os
import re
import shutil
import xml.etree.ElementTree as ET

import numpy as np

PARAMS = ("reserve", "exponent", "physiology", "strength", "filter", "calibrated", "fmax")
DEFAULTS = {"reserve": 1.0, "exponent": 2.0, "physiology": True, "strength": 1.0, "filter": 6.0, "calibrated": False,
            "fmax": "model"}
#: fmax: where the max isometric forces start from (2026-12-07), before strength multiplies them --
#:   model       the iteration's SO model as it is (with its mvic_scaling, e.g. scaled_mvicx3.00.osim)
#:   scaled      the scaled model, mvic_scaling ignored (x1: the generic forces, as ScaleTool leaves them)
#:   handsfield  the scaled model with every force x Handsfield (2014) volume ratio / Lopt ratio for the session's
#:               body mass and height (bioscout.model.scale_muscle_forces)
#: calibrated: true = the muscles of the iteration's CEINMS calibration (<iteration>/ceinms_calibration/
#: subjectCalibrated.xml: max isometric force x strength coefficient, optimal fibre and tendon slack lengths) in
#: place of the scaled model's (2026-12-07, reviewer control "SO with the calibrated parameters").
MODES = ("one_at_a_time", "grid", "both")
SO_FORCE = "StaticOptimization_force.sto"
JRA_NAME = "jra_so.sto"


def _parse(k, s):
    s = s.strip().lower()
    if k == "fmax":
        if s not in ("model", "scaled", "handsfield"):
            raise ValueError(f"SO sensitivity fmax: model, scaled or handsfield, not {s!r}")
        return s
    return (s in ("true", "1", "yes")) if k in ("physiology", "calibrated") else float(s)


def read_setup(path):
    """-> (base {setting: value}, spec {"mode", "values"} or None). YAML: a project sensitivity file's `so:` block
    or a step file (2026-12-03); XML: the older <SOSensitivity>."""
    from bioscout.setupfile import is_yaml, step
    if is_yaml(path):
        b, vals, mode, _folder = step(path, "so")
        base = dict(DEFAULTS)
        for k, x in b.items():
            if k not in PARAMS:
                raise ValueError(f"{path}: unknown SO sensitivity setting {k!r}; known: {', '.join(PARAMS)}")
            base[k] = _parse(k, str(x))
        if not vals:
            return base, None
        if mode not in MODES:
            raise ValueError(f"{path}: sensitivity mode must be one of {', '.join(MODES)}, not {mode!r}")
        spec = {k: [_parse(k, str(x)) for x in (v if isinstance(v, (list, tuple)) else [v])] for k, v in vals.items()}
        bad = [k for k in spec if k not in PARAMS]
        if bad:
            raise ValueError(f"{path}: unknown SO sensitivity setting(s) {bad}; known: {', '.join(PARAMS)}")
        return base, {"mode": mode, "values": spec}
    tool = ET.parse(path).getroot().find("SOSensitivity")
    if tool is None:
        raise ValueError(f"{path}: no <SOSensitivity> element")
    base = dict(DEFAULTS)
    for k in PARAMS:
        s = (tool.findtext(k) or "").strip()
        if s:
            base[k] = _parse(k, s)
    el = tool.find("sensitivity")
    if el is None:
        return base, None
    mode = (el.get("mode") or "one_at_a_time").strip().lower()
    if mode not in MODES:
        raise ValueError(f"{path}: sensitivity mode must be one of {', '.join(MODES)}, not {mode!r}")
    vals = {}
    for c in el:
        if not isinstance(c.tag, str):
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
    return base, {"mode": mode, "values": vals}


def write_setup(path, base=None, spec=None):
    b = {**DEFAULTS, **(base or {})}
    txt = lambda v: ("true" if v else "false") if isinstance(v, bool) else f"{float(v):g}"
    from bioscout.xmlroot import new_root
    root = new_root()                  # <BioScout Version="<bioscout version>">
    tool = ET.SubElement(root, "SOSensitivity")
    notes = {"reserve": "optimal force (N m) of the reserve actuators: the default of the iteration's so_actuators rule",
             "exponent": "StaticOptimization activation_exponent (2 = sum of squared activations)",
             "physiology": "use_muscle_physiology: force-length-velocity limits each muscle",
             "strength": "every muscle's max_isometric_force x this",
             "filter": "low-pass cut-off (Hz) of the coordinates before SO"}
    tool.append(ET.Comment(" the baseline: one OpenSim Static Optimisation + JointReaction per combination below "))
    for k in PARAMS:
        tool.append(ET.Comment(" " + notes[k] + " "))
        ET.SubElement(tool, k).text = txt(b[k])
    if spec:
        tool.append(ET.Comment(" one_at_a_time = each value alone, the rest at the baseline; grid = every combination; both "))
        box = ET.SubElement(tool, "sensitivity", mode=spec.get("mode", "one_at_a_time"))
        for k, vs in spec["values"].items():
            ET.SubElement(box, k).text = " ".join(txt(v) for v in vs)
    ET.indent(root, space="\t")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)
    return path


def _num(v):
    return f"{float(v):g}".replace(".", "p")


def tag(s):
    return (f"r{_num(s['reserve'])}_e{_num(s['exponent'])}_p{int(bool(s['physiology']))}_s{_num(s['strength'])}_f{_num(s['filter'])}"
            + ("_cal" if s.get("calibrated") else "")
            + ("" if s.get("fmax", "model") == "model" else "_" + {"scaled": "x1", "handsfield": "hf"}[s["fmax"]]))


def designs(base, spec):
    base = {**DEFAULTS, **(base or {})}
    out, seen = [], set()

    def add(s, kind):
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


def _strength_model(model, factor, out):
    """A copy of the model with every max_isometric_force x factor (plain text: nothing else changes)."""
    with open(model, encoding="utf-8") as fh:
        t = fh.read()
    t, n = re.subn(r"(<max_isometric_force>)\s*([-+0-9.eE]+)\s*(</max_isometric_force>)",
                   lambda m: f"{m.group(1)}{float(m.group(2)) * factor:.10g}{m.group(3)}", t)
    if not n:
        raise ValueError(f"no <max_isometric_force> in {model}")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(t)
    return out


def calibrated_model(model, subject_xml, out):
    """A copy of ``model`` with the muscles of a CEINMS calibrated subject: max_isometric_force = maxIsometricForce x
    strengthCoefficient, optimal_fiber_length, tendon_slack_length (plain XML). -> out."""
    if os.path.isfile(out) and os.path.getmtime(out) >= max(os.path.getmtime(model), os.path.getmtime(subject_xml)):
        return out
    sub = {}
    for m in ET.parse(subject_xml).getroot().iter("mtu"):
        g = lambda k: float(m.findtext(k))                       # noqa: E731
        try:
            sub[m.findtext("name").strip()] = (g("maxIsometricForce") * g("strengthCoefficient"),
                                               g("optimalFibreLength"), g("tendonSlackLength"))
        except (TypeError, ValueError, AttributeError):
            continue
    tree = ET.parse(model); n = 0
    for el in tree.getroot().iter():
        nm = el.get("name")
        if nm in sub and el.find("max_isometric_force") is not None:
            f0, lo, lt = sub[nm]
            el.find("max_isometric_force").text = f"{f0:.10g}"
            if el.find("optimal_fiber_length") is not None:
                el.find("optimal_fiber_length").text = f"{lo:.10g}"
            if el.find("tendon_slack_length") is not None:
                el.find("tendon_slack_length").text = f"{lt:.10g}"
            n += 1
    if not n:
        raise ValueError(f"no muscle of {model} is in {subject_xml}")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tree.write(out, encoding="UTF-8", xml_declaration=True)
    return out


def fmax_model(model, fmax, sens, trial_path, log=print):
    """The SO model of an fmax setting (see DEFAULTS). -> path."""
    if fmax == "model":
        return model
    x1 = re.sub(r"_mvicx[0-9.]+(?=(_|\.osim))", "", model)
    if not os.path.isfile(x1):
        raise FileNotFoundError(f"fmax {fmax}: the x1 model {x1} is not there (the iteration's model is {model})")
    if fmax == "scaled":
        return x1
    import yaml
    from bioscout.model import scale_muscle_forces as _smf
    sd = trial_path
    while sd and not os.path.isfile(os.path.join(sd, "session.yaml")):
        sd = os.path.dirname(sd) if os.path.dirname(sd) != sd else None
    cfg = yaml.safe_load(open(os.path.join(sd, "session.yaml"), encoding="utf-8")) if sd else {}
    mass, h = float(cfg.get("body_mass")), cfg.get("height")
    it = os.path.basename(os.path.dirname(os.path.abspath(trial_path)))
    gen = ((cfg.get("iterations") or {}).get(it) or {}).get("model_generic")
    gpath = None
    if gen:                                                       # relative to the project (the folder with project.yaml)
        pd_ = sd
        while pd_ and not os.path.isfile(os.path.join(pd_, "project.yaml")):
            pd_ = os.path.dirname(pd_) if os.path.dirname(pd_) != pd_ else None
        for base in ([pd_] if pd_ else []) + [sd]:
            for cand in (os.path.join(base, gen), os.path.join(base, "initial_submission", gen)):
                if os.path.isfile(cand):
                    gpath = cand; break
            if gpath:
                break
    out = os.path.join(sens, "_models", "handsfield.osim")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    _smf.scale_max_isometric_force(x1, out, mass, float(h) if h else None, generic_model=gpath)
    log(f"  [SO sensitivity] Handsfield forces: {mass:g} kg, {h} m"
        + (f", Lopt ratio vs {os.path.basename(gpath)}" if gpath else ", volume ratio only (generic model not found)")
        + f" -> {os.path.relpath(out, trial_path)}")
    return out


def _subject_calibrated(t):
    """<iteration>/ceinms_calibration/subjectCalibrated.xml of the trial ``t``, or None."""
    p = os.path.join(os.path.dirname(os.path.abspath(t.path)), "ceinms_calibration", "subjectCalibrated.xml")
    return p if os.path.isfile(p) else None


def _ik_range(ik):
    try:
        with open(ik, encoding="utf-8", errors="replace") as fh:
            L = fh.read().splitlines()
        k = next(i for i, l in enumerate(L) if l.strip().lower() == "endheader")
        tt = [float(l.split()[0]) for l in L[k + 2:] if l.strip()]
        return tt[0], tt[-1]
    except Exception:                                            # noqa: BLE001
        return None, None


def _one_pyosim(job):
    """One pyosim SO + pyosim JRA (a pyosim iteration: no OpenSim anywhere). -> (tag, error or None)."""
    (d, model, ik, idsto, grf, act_spec, _jsrc, s, _eng) = job
    try:
        from bioscout.simulate import so_actuators as _soa
        from bioscout.simulate.so_files import migrate_dir, pick as _pick
        from bioscout.simulate.mf_files import pick as _mfp
        from bioscout.pyosim import so as _so, jra as _jra
        from bioscout.pyosim.model import Model
        os.makedirs(d, exist_ok=True)
        t0, t1 = _ik_range(ik)
        act = os.path.join(d, "actuators_so.xml")
        _soa.write_for_run(act_spec, model, idsto, act, t0, t1, reserve=s.get("reserve"))
        quiet = lambda *_: None
        _so.run(Model(model), ik, idsto, d, actuators=act, cutoff=float(s["filter"]), log=quiet, prefix="SO",
                exponent=float(s["exponent"]), physiology=bool(s["physiology"]), strength=float(s["strength"]))
        migrate_dir(d)
        force = _pick(_mfp(os.path.join(d, SO_FORCE)))
        if not os.path.isfile(force):
            return os.path.basename(d), "pyosim SO wrote no force file"
        _jra.run(model, ik, force, grf, os.path.join(d, JRA_NAME), log=quiet)
        if not os.path.isfile(os.path.join(d, JRA_NAME)):
            return os.path.basename(d), "pyosim JRA wrote no result"
        return os.path.basename(d), None
    except Exception as e:                                       # noqa: BLE001
        return os.path.basename(d), f"{type(e).__name__}: {e}"


def _one(job):
    """One OpenSim SO + JointReaction (its own process when jobs > 1). -> (tag, error or None)."""
    if job[-1] == "pyosim":
        return _one_pyosim(job)
    (d, model, ik, idsto, grf, act_spec, jra_setup_src, s, _eng) = job
    try:
        from bioscout.simulate import opensim as _os
        from bioscout.simulate import so_actuators as _soa
        from bioscout.simulate.so_files import pick as _pick
        from bioscout.simulate.mf_files import pick as _mfp
        os.makedirs(d, exist_ok=True)
        t0 = t1 = None
        try:
            with open(ik, encoding="utf-8", errors="replace") as fh:
                L = fh.read().splitlines()
            k = next(i for i, l in enumerate(L) if l.strip().lower() == "endheader")
            tt = [float(l.split()[0]) for l in L[k + 2:] if l.strip()]
            t0, t1 = tt[0], tt[-1]
        except Exception:                                        # noqa: BLE001
            pass
        mdl = model if float(s["strength"]) == 1.0 else _strength_model(model, float(s["strength"]), os.path.join(d, "model_strength.osim"))
        act = os.path.join(d, "actuators_so.xml")
        _soa.write_for_run(act_spec, mdl, idsto, act, t0, t1, reserve=s.get("reserve"))
        jm, fs, _ = _soa.plan(mdl, act)                           # muscles-only model: the file is the ONE actuator source
        _os.run_so(osim_modelPath=jm, ik_output=ik, grf_xml=grf, setup_xml=os.path.join(d, "setup_SO.xml"),
                   actuators=fs, resultsDir=d, activation_exponent=float(s["exponent"]),
                   use_muscle_physiology=bool(s["physiology"]), lowpass=float(s["filter"]))
        force = _pick(_mfp(os.path.join(d, SO_FORCE)))
        if not os.path.isfile(force):
            return os.path.basename(d), "Static Optimisation wrote no force file (see opensim.log in the run folder)"
        jm, fs, _ = _soa.plan(mdl, act)
        jsetup = os.path.join(d, "setup_JRA.xml")
        if jra_setup_src and os.path.isfile(jra_setup_src):
            shutil.copyfile(jra_setup_src, jsetup)
        _os.run_jra(osim_modelPath=jm, ik_output=ik, grf_xml=grf, setup_xml=jsetup,
                    actuators=[os.path.abspath(fs)] if fs else None, muscle_force_path=force,
                    saveFileName=os.path.join(d, JRA_NAME))
        if not os.path.isfile(os.path.join(d, JRA_NAME)):
            return os.path.basename(d), "JointReaction wrote no result"
        return os.path.basename(d), None
    except Exception as e:                                       # noqa: BLE001
        return os.path.basename(d), f"{type(e).__name__}: {e}"


def _pyosim_contributions(d, model, ik, grf, say):
    """contributions_pyosim/ of one run: bioscout.pyosim.jra on the run's OpenSim SO forces (an analysis; reads
    the OpenSim files, writes only its own folder). -> the contrib file or None."""
    out = os.path.join(d, "contributions_pyosim")
    f = os.path.join(out, "JRA_ReactionLoads_contrib.sto")
    if os.path.isfile(f):
        return f
    try:
        from bioscout.simulate.mew import jcf as _jcf
        from bioscout.simulate.so_files import pick as _pick
        from bioscout.simulate.mf_files import pick as _mfp
        mdl = os.path.join(d, "model_strength.osim")
        _jcf.run_joint_reaction(mdl if os.path.isfile(mdl) else model, ik, grf, _pick(_mfp(os.path.join(d, SO_FORCE))), out, verbose=False)
        return f if os.path.isfile(f) else None
    except Exception as e:                                       # noqa: BLE001
        say(f"      ! {os.path.basename(d)}: pyosim contributions skipped ({type(e).__name__}: {e})")
        return None


def summarise(sens_dir, trial_dir, runs, body_mass, model=None, ik=None, grf=None, contributions=True, say=print,
              joints=("hip_r", "hip_l", "knee_r", "knee_l"), engine="opensim"):
    import pandas as pd
    from bioscout.simulate.mew import jcf as _jcf
    from bioscout.simulate.mew import sensitivity as _ms
    from bioscout.simulate.mew.bioscout_adapter import find_session_dir
    side, mj = "r", "hip"
    try:
        import yaml
        cfg = yaml.safe_load(open(os.path.join(find_session_dir(trial_dir), "session.yaml"), encoding="utf-8")) or {}
        side, mj = str(cfg.get("instrumented_side") or "r"), str(cfg.get("instrumented_joint") or "hip")
    except Exception:                                            # noqa: BLE001
        pass
    target = f"{mj}_{side}"
    iv = _ms._invivo(trial_dir, mj)
    bw = (body_mass or 0) * 9.80665 or 1.0
    base = next(s for s, kind in runs if kind == "baseline")
    rows, curves, crow = [], {}, []
    for s, kind in runs:
        tg = tag(s)
        d = os.path.join(sens_dir, tg)
        row = {"run": tg, "kind": kind, **{k: s[k] for k in PARAMS}}
        jf = os.path.join(d, JRA_NAME)
        if not os.path.isfile(jf):
            row["error"] = "no result"
            rows.append(row)
            continue
        try:
            for j in joints:
                try:
                    t, f = _jcf.contact_force_magnitude(jf, j, body_mass)
                except KeyError:
                    continue
                t, f = np.asarray(t, float), np.asarray(f, float)
                row[f"{j}_peak_BW"], row[f"{j}_mean_BW"] = float(f.max()), float(f.mean())
                if j == target:
                    curves[tg] = (t, f)
                    if iv is not None:
                        ref = np.interp(t, iv[0], iv[1]); ok = (t >= iv[0][0]) & (t <= iv[0][-1])
                        if ok.sum() > 3:
                            e = f[ok] - ref[ok]
                            row["invivo_rmse_BW"] = float(np.sqrt(np.mean(e ** 2)))
                            row["invivo_peak_error_BW"] = float(f[ok].max() - ref[ok].max())
                            ss = float(np.sum((ref[ok] - ref[ok].mean()) ** 2))
                            row["invivo_r2"] = float(1 - np.sum(e ** 2) / ss) if ss > 0 else np.nan
            from bioscout.simulate.so_files import pick as _pick
            from bioscout.simulate.mf_files import pick as _mfp
            cols, F = _ms._read_sto(_pick(_mfp(os.path.join(d, SO_FORCE))))
            res = [k for k, c in enumerate(cols) if c.endswith("_reserve")]
            if res:
                row["mean_abs_reserve_Nm"] = float(np.mean(np.abs(F[:, res])))
                row["peak_abs_reserve_Nm"] = float(np.max(np.abs(F[:, res])))
            if contributions and model and ik:
                cf = _pyosim_contributions(d, model, ik, grf, say)
                if cf:
                    c2, C = _ms._read_sto(cf)
                    idx = {c.split("|", 1)[1]: k for k, c in enumerate(c2) if c.startswith(target + "|")}
                    if idx:
                        tot = sum(C[:, k] for k in idx.values())
                        ip = int(np.argmax(tot))
                        r2 = {"run": tg, "kind": kind,
                              "changed": ", ".join(f"{k}={s[k]}" for k in PARAMS if s[k] != base[k]) or "baseline",
                              "peak_time_pct": 100.0 * ip / max(1, len(tot) - 1),
                              "total_at_peak_BW": tot[ip] / bw, "total_mean_BW": tot.mean() / bw}
                        for g, k in idx.items():
                            r2[f"{g}_at_peak_BW"] = C[ip, k] / bw
                            r2[f"{g}_mean_BW"] = C[:, k].mean() / bw
                        crow.append(r2)
        except Exception as e:                                   # noqa: BLE001
            row["error"] = f"{type(e).__name__}: {e}"
        rows.append(row)
    df = pd.DataFrame(rows)
    written = []
    p = os.path.join(sens_dir, "sensitivity.csv"); df.to_csv(p, index=False); written.append(p)
    outs = [c for c in (f"{target}_peak_BW", "invivo_rmse_BW", "invivo_peak_error_BW", "invivo_r2", "mean_abs_reserve_Nm") if c in df]
    varied = [k for k in PARAMS if df[k].nunique() > 1]
    eff = [{"setting": k, "value": v, "n_runs": len(g), **{f"{o}_mean": g[o].mean() for o in outs},
            **{f"{o}_sd": g[o].std(ddof=0) for o in outs}} for k in varied for v, g in df.groupby(k, dropna=False)]
    if eff:
        p = os.path.join(sens_dir, "sensitivity_effects.csv"); pd.DataFrame(eff).to_csv(p, index=False); written.append(p)
    metric = "invivo_rmse_BW" if "invivo_rmse_BW" in df else f"{target}_peak_BW"
    if metric in df:
        grid = df[df["kind"] == "grid"] if (df["kind"] == "grid").any() else df
        pairs = [{"setting_1": a, "value_1": va, "setting_2": b, "value_2": vb, "n_runs": len(g),
                  f"{metric}_mean": g[metric].mean(), f"{metric}_min": g[metric].min()}
                 for a, b in itertools.combinations(varied, 2) for (va, vb), g in grid.groupby([a, b], dropna=False)]
        if pairs:
            p = os.path.join(sens_dir, "sensitivity_pairs.csv"); pd.DataFrame(pairs).to_csv(p, index=False); written.append(p)
    try:
        written += _figures(sens_dir, df, curves, iv, runs, varied, outs, target, crow, engine)
    except Exception as e:                                       # noqa: BLE001
        say(f"      ! sensitivity figures skipped ({type(e).__name__}: {e})")
    if crow:
        p = os.path.join(sens_dir, "sensitivity_contributions.csv"); pd.DataFrame(crow).to_csv(p, index=False); written.append(p)
    if "invivo_rmse_BW" in df and df["invivo_rmse_BW"].notna().any():
        b = df.loc[df["invivo_rmse_BW"].idxmin()]
        say(f"      lowest in-vivo RMSE: {b['run']}  ({b['invivo_rmse_BW']:.2f} BW, peak {b.get(target + '_peak_BW', float('nan')):.2f} BW)")
    return written


def _figures(sens_dir, df, curves, iv, runs, varied, outs, target, crow, engine="opensim"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd
    from bioscout.simulate.mew.sensitivity import _GROUP_COLOURS
    written = []
    base = next(s for s, kind in runs if kind == "baseline")
    pct = lambda t: 100 * (t - t[0]) / (t[-1] - t[0])
    if varied and curves:
        n = len(varied); nc = min(3, n); nr = int(np.ceil(n / nc))
        fig, axs = plt.subplots(nr, nc, figsize=(5.2 * nc, 3.6 * nr), squeeze=False)
        for ax, k in zip(axs.ravel(), varied):
            vals = sorted({s[k] for s, _ in runs})
            cm = plt.get_cmap("viridis")
            for i, v in enumerate(vals):
                tg = tag({**base, k: v})
                if tg in curves:
                    t, y = curves[tg]
                    ax.plot(pct(t), y, color=cm(i / max(1, len(vals) - 1)), lw=1.6, label=f"{k} = {v}" + ("  (baseline)" if tg == tag(base) else ""))
            if iv is not None:
                t = next(iter(curves.values()))[0]
                ax.plot(pct(t), np.interp(t, iv[0], iv[1]), "k--", lw=1.4, label="in vivo")
            ax.set_title(f"{k} varied alone", fontsize=10); ax.set_xlabel("% of trial window"); ax.set_ylabel(f"{target} JCF (BW)")
            ax.set_ylim(bottom=0); ax.legend(fontsize=7, frameon=False)
        for ax in axs.ravel()[len(varied):]:
            ax.axis("off")
        fig.suptitle(f"Static Optimisation sensitivity ({engine}): every setting varied alone, the others at the baseline", fontsize=11)
        fig.tight_layout(); p = os.path.join(sens_dir, "sensitivity.png"); fig.savefig(p, dpi=130); plt.close(fig); written.append(p)
    if varied and outs:
        fig, axs = plt.subplots(len(outs), len(varied), figsize=(2.6 * len(varied) + 1, 2.2 * len(outs) + 0.6), squeeze=False)
        for r, o in enumerate(outs):
            for c, k in enumerate(varied):
                ax = axs[r][c]; g = df.groupby(k, dropna=False)[o]; m, sd = g.mean(), g.std(ddof=0).fillna(0); x = np.arange(len(m))
                ax.errorbar(x, m.values, yerr=sd.values, marker="o", ms=4, lw=1.2, capsize=2, color="#1f4fbf")
                ax.set_xticks(x); ax.set_xticklabels([str(v) for v in m.index], fontsize=7); ax.tick_params(axis="y", labelsize=7)
                if r == len(outs) - 1:
                    ax.set_xlabel(k, fontsize=9)
                if c == 0:
                    ax.set_ylabel(o.replace("_", " "), fontsize=7)
        fig.suptitle(f"Static Optimisation sensitivity: mean ± SD of each output over the {len(df)} runs, by the value of each setting", fontsize=10)
        fig.tight_layout(); p = os.path.join(sens_dir, "sensitivity_effects.png"); fig.savefig(p, dpi=130); plt.close(fig); written.append(p)
    if crow:
        cd = pd.DataFrame(crow)
        groups = [c[:-len("_at_peak_BW")] for c in cd.columns if c.endswith("_at_peak_BW") and not c.startswith("total_")]
        groups.sort(key=lambda g: -abs(cd[f"{g}_mean_BW"]).mean())
        show = cd if len(cd) <= 40 else pd.concat([cd[cd["kind"] != "grid"], cd[cd["kind"] == "grid"].nsmallest(max(1, 40 - int((cd["kind"] != "grid").sum())), "total_at_peak_BW")])
        labels = list(show["changed"]) if (show["kind"] != "grid").all() else list(show["run"])
        fig, axs = plt.subplots(1, 2, figsize=(max(11, 0.55 * len(show) + 5), 6.2))
        x = np.arange(len(show))
        for ax, suf, ttl in ((axs[0], "_at_peak_BW", "at each run's peak contact force"), (axs[1], "_mean_BW", "mean over the trial")):
            pos, neg = np.zeros(len(show)), np.zeros(len(show))
            for g in groups:
                v = show[g + suf].to_numpy(float)
                ax.bar(x, v, bottom=np.where(v >= 0, pos, neg), color=_GROUP_COLOURS.get(g, "#999999"), width=0.8, label=g.replace("_", " "), edgecolor="white", linewidth=0.3)
                pos += np.where(v >= 0, v, 0); neg += np.where(v < 0, v, 0)
            ax.plot(x, show["total" + suf].to_numpy(float), "k_", ms=14, mew=2, label="total |JCF|")
            if iv is not None and curves:
                t = next(iter(curves.values()))[0]; ref = np.interp(t, iv[0], iv[1])
                ax.axhline(ref.max() if "peak" in suf else ref.mean(), color="k", ls="--", lw=1.2, label="in vivo" + (" peak" if "peak" in suf else " mean"))
            ax.set_xticks(x); ax.set_xticklabels(labels, rotation=60, ha="right", fontsize=8)
            ax.set_ylabel(f"{target} contact force (BW)"); ax.set_title(ttl, fontsize=10); ax.axhline(0, color="k", lw=0.6)
        h, l = axs[0].get_legend_handles_labels()
        fig.legend(h, l, loc="upper center", ncol=min(7, len(l)), fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.955))
        fig.suptitle(f"Static Optimisation sensitivity: muscle-group contributions to the {target} contact force (pyosim)", fontsize=11)
        fig.tight_layout(rect=(0, 0, 1, 0.9))
        p = os.path.join(sens_dir, "sensitivity_contributions.png"); fig.savefig(p, dpi=130); plt.close(fig); written.append(p)
    return written


def run_so_sensitivity(t, setup_file, *, jobs=1, replace=False, contributions=True, body_mass=None, log=print):
    """Run the setup's designs for the trial ``t`` (a bioscout Analyse trial of an OpenSim iteration) and summarise."""
    engine = "pyosim" if getattr(t, "_is_pyosim", lambda: False)() else "opensim"
    base, spec = read_setup(setup_file)
    if not spec:
        raise ValueError(f"{setup_file}: no <sensitivity> section")
    ap = lambda p: p if os.path.isabs(str(p)) else os.path.join(t.path, str(p))
    act_spec = getattr(t, "so_actuators", None)
    if not isinstance(act_spec, dict):                           # a fixed actuators file (2026-12-07)
        f = ap(getattr(t, "actuators_so", "") or "")
        if not os.path.isfile(f):
            raise ValueError("so --sensitivity needs the iteration's so_actuators (a rule with `default:`, or an actuators file)")
        act_spec = {"file": f}
    ik, idsto, grf, model = ap(t.ik), ap(t.id), ap(t.setup_grf), str(t.model_dir)
    for what, p in (("joint angles", ik), ("inverse dynamics", idsto), ("GRF setup", grf), ("model", model)):
        if not os.path.isfile(p):
            raise FileNotFoundError(f"so --sensitivity: {what} not found ({p}); run exbiomec first")
    sens = os.path.join(t.path, "muscle_forces", "so", "sensitivity")
    os.makedirs(sens, exist_ok=True)
    runs = designs(base, spec)
    todo = [s for s, _ in runs if replace or os.environ.get("BIOSCOUT_SENS_REPLACE") == "1" or not os.path.isfile(os.path.join(sens, tag(s), JRA_NAME))]
    log(f"  [SO sensitivity] {os.path.basename(t.path)} ({engine}): {len(runs)} runs ({spec['mode']}; "
        + ", ".join(f"{k} x{len(v)}" for k, v in spec["values"].items()) + f"), {len(todo)} to do, jobs={jobs}")
    jsrc = ap(t.setup_jra) if getattr(t, "setup_jra", None) else None
    if not (jsrc and os.path.isfile(jsrc)):
        jsrc = os.path.join(str(getattr(t, "setup_dir", "")), "setup_JRA.xml")
    cal = None
    if any(s.get("calibrated") for s in todo):
        sx = _subject_calibrated(t)
        if not sx:
            raise FileNotFoundError("so sensitivity calibrated: true needs <iteration>/ceinms_calibration/subjectCalibrated.xml "
                                    "(run the CEINMS calibration of this iteration first)")
        cal = calibrated_model(model, sx, os.path.join(sens, "_models", "calibrated.osim"))
        log(f"  [SO sensitivity] calibrated muscles: {os.path.relpath(sx, t.path)} -> {os.path.relpath(cal, t.path)}")
    fm = {f: fmax_model(model, f, sens, t.path, log) for f in {s.get("fmax", "model") for s in todo if not s.get("calibrated")}}
    jobs_list = [(os.path.join(sens, tag(s)), cal if s.get("calibrated") else fm[s.get("fmax", "model")], ik, idsto, grf,
                  dict(act_spec), jsrc, s, engine) for s in todo]
    failed = []

    def done(n, tg, err):
        if err:
            failed.append((tg, err))
        log(f"      {n}/{len(jobs_list)}  {tg}  " + ("ok" if not err else f"FAILED: {err}"))

    if jobs and int(jobs) > 1 and len(jobs_list) > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=int(jobs)) as ex:
            for n, (tg, err) in enumerate(ex.map(_one, jobs_list), 1):
                done(n, tg, err)
    else:
        for n, j in enumerate(jobs_list, 1):
            done(n, *_one(j))
    written = summarise(sens, t.path, runs, body_mass, model=model, ik=ik, grf=grf,
                        contributions=contributions and engine == "pyosim", say=log, engine=engine)
    log(f"  [SO sensitivity] -> {sens}  ({len(runs) - len(failed)} ok, {len(failed)} failed)")
    return {"dir": sens, "runs": len(runs), "failed": failed, "written": written}
