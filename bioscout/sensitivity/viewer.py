"""Interactive sensitivity page (2026-12-03): <project>/results/<name>/sensitivity.html.

Per step (so, mew) the forest plot of `<step>_sensitivity_contrasts.csv` (each setting's values against its
baseline value); hovering a point shows the contact force at the measured joint of that run against the baseline
run (each trial thin, mean thick, in vivo dashed, the trial's own SO red) and their difference. A click pins it.
Data: `results/<step>_viewer.json`, written by the pooled analysis; the page is self-contained (data inline,
Plotly from the CDN)."""
import json
import os

import numpy as np

from bioscout.sensitivity.project import _curve


def _lab(k, v):
    s = "none" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)
    try:
        if k == "max_reserve" and float(s) == 0:
            return "none (unbounded)"
    except ValueError:
        pass
    return s


JOINTS = ("hip", "knee", "ankle")
KNEE = ("tibial_plat_weld", "walker_knee", "knee", "Lerner_knee")      # tibiofemoral contact, by model


def _session_mass(trial_dir):
    """body_mass of the session.yaml above a trial folder (sessions keep it at the top level)."""
    try:
        import yaml
        from bioscout.simulate.mew.bioscout_adapter import find_session_dir
        with open(os.path.join(find_session_dir(trial_dir), "session.yaml"), encoding="utf-8") as fh:
            return (yaml.safe_load(fh) or {}).get("body_mass")
    except Exception:                                            # noqa: BLE001
        return None


def _sto(path):
    from bioscout.simulate.mew.sensitivity import _read_sto
    return _read_sto(path)


def _reserve_peaks(run_dir, side):
    """{joint: peak |reserve| (N m)} of a run: mew Reserves.sto or SO's *_reserve columns."""
    out = {}
    for f in ("Reserves.sto", "StaticOptimization_force.sto", "SO_StaticOptimization_force.sto"):
        p = os.path.join(run_dir, f)
        if not os.path.isfile(p):
            continue
        try:
            cols, F = _sto(p)
        except Exception:                                        # noqa: BLE001
            continue
        for j in JOINTS:
            ks = [k for k, c in enumerate(cols) if c.endswith("_reserve") and c.endswith(f"_{side}_reserve")
                  and (j in c or (j == "ankle" and "subtalar" in c))]
            if ks:
                out[j] = round(float(np.max(np.abs(F[:, ks]))), 3)
        break
    return out


MGROUPS = (("Adductors", ("addbrev", "addlong", "addmag")), ("Gluteus_maximus", ("glmax",)),
           ("Gluteus_med+min", ("glmed", "glmin")), ("Hamstrings", ("bflh", "bfsh", "semimem", "semiten")),
           ("Iliopsoas", ("iliacus", "psoas")), ("Rectus_femoris", ("recfem",)),
           ("Triceps_surae", ("gaslat", "gasmed", "soleus")), ("Vasti", ("vasint", "vaslat", "vasmed")))
DOFS = ("hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "knee_adduction", "ankle_angle", "subtalar_angle")
FORCE_FILES = ("MuscleForces.sto", "StaticOptimization_force.sto", "SO_StaticOptimization_force.sto", "CEINMS_forces.sto",
               "CMC_Actuation_force.sto", "moco_force.sto")


def _mgroup(m):
    s = m.lower()
    for g, pre in MGROUPS:
        if s.startswith(pre):
            return g
    return "Other_muscles"


def _moment_contrib(fdir, tdir, side, cache, acc, key):
    """Per DoF of the side: the muscle groups' moments (sum r x F, N m) and the reserve, on 0..100 %."""
    f = next((os.path.join(fdir, x) for x in FORCE_FILES if os.path.isfile(os.path.join(fdir, x))), None)
    if not f:
        return
    try:
        cols, F = _sto(f)
    except Exception:                                            # noqa: BLE001
        return
    t = F[:, cols.index("time")]
    x = np.linspace(t[0], t[-1], 101)
    res = {}
    rf = os.path.join(fdir, "Reserves.sto")
    if os.path.isfile(rf):
        try:
            rc, R = _sto(rf)
            res = {c[:-len("_reserve")]: np.interp(x, R[:, rc.index("time")], R[:, k]) for k, c in enumerate(rc) if c.endswith("_reserve")}
        except Exception:                                        # noqa: BLE001
            res = {}
    for dof in DOFS:
        dn = f"{dof}_{side}"
        if (tdir, dn) not in cache:
            p = os.path.join(tdir, "muscle_analysis", f"_MuscleAnalysis_MomentArm_{dn}.sto")
            try:
                cache[(tdir, dn)] = _sto(p) if os.path.isfile(p) else None
            except Exception:                                    # noqa: BLE001
                cache[(tdir, dn)] = None
        ma = cache[(tdir, dn)]
        if ma is None:
            continue
        mc, MA = ma
        tm = MA[:, mc.index("time")]
        g = {}
        for k, c in enumerate(cols):
            if c == "time":
                continue
            if c.endswith("_reserve") or c in ("FX", "FY", "FZ", "MX", "MY", "MZ") or c.startswith("lumbar"):
                if c == f"{dn}_reserve":
                    res.setdefault(dn, np.interp(x, t, F[:, k]))
                continue
            if c not in mc:
                continue
            r = np.interp(x, tm, MA[:, mc.index(c)])
            if np.abs(r).max() < 1e-4:
                continue
            g[_mgroup(c)] = g.get(_mgroup(c), 0) + r * np.interp(x, t, F[:, k])
        if dn in res:
            g["Reserve_actuators"] = res[dn]
        for gn, v in g.items():
            acc.setdefault((dof, key, gn), []).append(v)


def _kinematics(fdir, tdir, side, acc, key, arms=False):
    """Joint angles (deg) of the side on the run's window (the run's own joint_angles.mot if it has one, else the
    trial's) -> acc[("ik", key, dof)]; arms: the moment arms (m) of every muscle crossing a DoF ->
    acc[("ma", "baseline", "<muscle> @ <dof>")] (geometry: the same in every run)."""
    f = next((os.path.join(fdir, x) for x in FORCE_FILES if os.path.isfile(os.path.join(fdir, x))), None)
    if not f:
        return
    try:
        cols, F = _sto(f)
        t = F[:, cols.index("time")]
    except Exception:                                            # noqa: BLE001
        return
    x = np.linspace(t[0], t[-1], 101)
    ik = next((p for p in (os.path.join(fdir, "joint_angles.mot"), os.path.join(tdir, "external_biomechanics", "joint_angles.mot"))
               if os.path.isfile(p)), None)
    if ik:
        try:
            ic, Q = _sto(ik)
            ti = Q[:, ic.index("time")]
            for dof in DOFS:
                c = f"{dof}_{side}"
                if c in ic:
                    acc.setdefault(("ik", key, dof), []).append(np.interp(x, ti, Q[:, ic.index(c)]))
        except Exception:                                        # noqa: BLE001
            pass
    if not arms:
        return
    for dof in DOFS:
        p = os.path.join(tdir, "muscle_analysis", f"_MuscleAnalysis_MomentArm_{dof}_{side}.sto")
        if not os.path.isfile(p):
            continue
        try:
            mc, MA = _sto(p)
        except Exception:                                        # noqa: BLE001
            continue
        tm = MA[:, mc.index("time")]
        for k, c in enumerate(mc):
            if c != "time" and c.endswith("_" + side) and np.abs(MA[:, k]).max() >= 1e-4:
                acc.setdefault(("ma", "baseline", f"{c} @ {dof}"), []).append(np.interp(x, tm, MA[:, k]))


STATE_FILES = {"act": ("Activations.sto", "StaticOptimization_activation.sto", "SO_StaticOptimization_activation.sto",
                       "CEINMS_activations.sto", "moco_activation.sto"),
               "lfn": ("NormFibreLengths.sto",),
               "fa": ("MuscleForcesActive.sto",), "fp": ("MuscleForcesPassive.sto",)}


def _emg_of(tdir, cache):
    """{muscle: (t, normalised EMG)} of a trial from its emg_map (session.yaml) and EMG file; cached per trial."""
    if tdir in cache:
        return cache[tdir]
    out = {}
    try:
        from bioscout.simulate.mew.bioscout_adapter import discover_trial, read_session_yaml
        f, mp = discover_trial(tdir).get("emg"), (read_session_yaml(tdir) or {}).get("emg_map") or {}
        if f and os.path.isfile(f) and mp:
            cols, E = _sto(f)
            t = E[:, cols.index("time")]
            for ch, ms in mp.items():
                c = next((c for c in cols if c == ch or c.endswith(ch) or ch.endswith(c)), None)
                if c is None:
                    continue
                for m in (ms if isinstance(ms, (list, tuple)) else [ms]):
                    out[str(m)] = (t, E[:, cols.index(c)])
    except Exception:                                            # noqa: BLE001
        out = {}
    cache[tdir] = out
    return out


def _state(fdir, side, bw, acc, key, emg=None):
    """Per muscle group of the side, on 0..100 %: mean activation (act), mean normalised fibre length (lfn), summed
    active (fa) and passive (fp) muscle force in BW. Without the active/passive split the total force is fa."""
    files = {k: next((os.path.join(fdir, f) for f in fs if os.path.isfile(os.path.join(fdir, f))), None)
             for k, fs in STATE_FILES.items()}
    if not files["fa"]:
        files["fa"] = next((os.path.join(fdir, x) for x in FORCE_FILES if os.path.isfile(os.path.join(fdir, x))), None)
    for kind, f in files.items():
        if not f:
            continue
        try:
            cols, A = _sto(f)
        except Exception:                                        # noqa: BLE001
            continue
        t = A[:, cols.index("time")]
        x = np.linspace(t[0], t[-1], 101)
        g = {}
        for k, c in enumerate(cols):
            if c == "time" or not c.lower().endswith("_" + side) or c.endswith("_reserve") or c.startswith("lumbar"):
                continue
            g.setdefault(_mgroup(c), []).append(np.interp(x, t, A[:, k]))
            if kind in ("lfn", "fa"):                            # per muscle too: the curves panel's muscle menu (2026-12-08)
                acc.setdefault(("m" + kind, key, c), []).append(np.interp(x, t, A[:, k]) / (bw if kind == "fa" else 1.0))
            if kind == "act":                                    # one muscle at a time in the viewer, EMG behind it
                acc.setdefault(("mact", key, c), []).append(np.interp(x, t, A[:, k]))
                if emg and c in emg and key == "baseline":
                    te, ye = emg[c]
                    acc.setdefault(("memg", "EMG", c), []).append(np.interp(x, te, ye))
        for gn, vs in g.items():
            v = np.sum(vs, 0) / bw if kind in ("fa", "fp") else np.mean(vs, 0)
            acc.setdefault((kind, key, gn), []).append(v)


def _reserve_pct(run_dir, tdir, side, mass):
    """({joint: peak |reserve| / range of the DoF's ID moment x 100, max over the joint's DoFs}, failed frames %): a frame
    fails when a reserve sits at its bound (|r| >= 0.99 x the optimal force of actuators_so.xml, SO runs) or a pelvis
    residual force exceeds 1 BW. The run's own inverse_dynamics.sto when it has one (id step)."""
    import xml.etree.ElementTree as ET
    out, fail = {}, None
    rf = next((os.path.join(run_dir, f) for f in ("Reserves.sto", "StaticOptimization_force.sto", "SO_StaticOptimization_force.sto")
               if os.path.isfile(os.path.join(run_dir, f))), None)
    idf = os.path.join(run_dir, "inverse_dynamics.sto")
    idf = idf if os.path.isfile(idf) else os.path.join(tdir, "external_biomechanics", "inverse_dynamics.sto")
    if not rf or not os.path.isfile(idf):
        return out, fail
    try:
        rc, R = _sto(rf); ic, I = _sto(idf)
    except Exception:                                            # noqa: BLE001
        return out, fail
    jd = {"hip": ("hip_flexion", "hip_adduction", "hip_rotation"), "knee": ("knee_angle", "knee_adduction"), "ankle": ("ankle_angle", "subtalar_angle")}
    for j, ds in jd.items():
        v = []
        for q in ds:
            c, k = f"{q}_{side}_reserve", f"{q}_{side}_moment"
            if c in rc and k in ic:
                v.append(100 * float(np.max(np.abs(R[:, rc.index(c)]))) / max(float(np.ptp(I[:, ic.index(k)])), 1e-6))
        if v:
            out[j] = round(max(v), 3)
    bad = np.zeros(len(R), bool)
    act = os.path.join(run_dir, "actuators_so.xml")
    if os.path.isfile(act):
        try:
            for e in ET.parse(act).getroot().iter():
                nm, of, mc = e.get("name"), e.findtext("optimal_force"), (e.findtext("max_control") or "1").strip()
                if nm in rc and of and "inf" not in mc.lower():      # only bounded actuators can sit at their bound
                    bad |= np.abs(R[:, rc.index(nm)]) >= 0.99 * float(of) * abs(float(mc))
        except Exception:                                        # noqa: BLE001
            pass
    if mass:
        for c in ("FX", "FY", "FZ"):
            if c in rc:
                bad |= np.abs(R[:, rc.index(c)]) > float(mass) * 9.80665
    fail = round(100 * float(bad.mean()), 2)
    return out, fail


def _id_moments(tdir, side):
    p = os.path.join(tdir, "external_biomechanics", "inverse_dynamics.sto")
    out = {}
    if not os.path.isfile(p):
        return out
    try:
        cols, D = _sto(p)
    except Exception:                                            # noqa: BLE001
        return out
    t = D[:, cols.index("time")]
    for dof in DOFS:
        c = f"{dof}_{side}_moment"
        if c in cols:
            out[dof] = (t, D[:, cols.index(c)])
    return out


def _idm(info, units, df, jra_file):
    """Mean inverse-dynamics moment per DoF over the trials, on each trial's baseline window (0..100 %)."""
    from bioscout.simulate.mew import jcf as _jcf
    acc = {}
    for u in units:
        I = info[u]
        bl = df[(df["unit"] == u) & (df["kind"] == "baseline")]["run"]
        jf = jra_file(os.path.join(I["runs"], bl.iloc[0])) if len(bl) else None
        if not jf:
            continue
        t0, _ = _jcf.contact_force_magnitude(jf, f"hip_{I['side']}", None)
        x = np.linspace(t0[0], t0[-1], 101)
        for dof, (t, m) in _id_moments(I["tdir"], I["side"]).items():
            acc.setdefault(dof, []).append(np.interp(x, t, m))
    return {d: [round(float(v), 3) for v in np.mean(np.vstack(c), 0)] for d, c in acc.items()}


def _contrib_means(acc):
    out = {}
    for (j, key, g), cs in acc.items():
        m = np.mean(np.vstack(cs), 0)
        if np.abs(m).max() > 1e-3:
            out.setdefault(j, {}).setdefault(key, {})[g] = [round(float(v), 4) for v in m]
    return out


def step_payload(df, rows, cfg, folder, settings, contrasts_csv, out_json):
    """Per run and trial, for the hip, knee and ankle of the instrumented side: the contact force curve, its peak,
    and against in vivo (where measured) the RMSE and peak error; the peak reserve at that joint. -> out_json."""
    from bioscout.simulate.mew.bioscout_adapter import read_session_yaml
    from bioscout.simulate.mew.sensitivity import _invivo
    step = cfg["step"]
    info = {}
    for ses, sdir, tn, tdir in rows:
        y = read_session_yaml(tdir) or {}
        mass = y.get("body_mass") or _session_mass(tdir)
        side = str(y.get("instrumented_side") or "r")[:1].lower()
        rd = os.path.join(tdir, "muscle_forces", step, folder)
        info[f"{ses}/{tn}"] = dict(tdir=tdir, mass=mass, side=side,
                                   ij=str(y.get("instrumented_joint") or "hip").lower(),
                                   runs=os.path.join(rd, "iterations") if os.path.isdir(os.path.join(rd, "iterations")) else rd)
    units = [u for u in info if u in set(df["unit"])]
    r4 = lambda a: [round(float(x), 4) for x in a]

    def jra_file(d):
        for f in ("JRA_ReactionLoads.sto", "jra_so.sto", "JointReaction_ReactionLoads.sto"):
            if os.path.isfile(os.path.join(d, f)):
                return os.path.join(d, f)
        return None

    def curves_of(u, path):
        I = info[u]
        out = {}
        if path:
            for j in JOINTS:
                for name in KNEE if j == "knee" else (j,):
                    c = _curve(path, f"{name}_{I['side']}", I["mass"])
                    if c is not None:
                        out[j] = c
                        break
        return out

    # in vivo per trial (instrumented joint only), on the baseline run's window
    iv = {}
    for u in units:
        I = info[u]
        bl = df[(df["unit"] == u) & (df["kind"] == "baseline")]["run"]
        jf = jra_file(os.path.join(I["runs"], bl.iloc[0])) if len(bl) else None
        v = _invivo(I["tdir"], I["ij"])
        if jf and v is not None and len(v[0]) > 2:
            from bioscout.simulate.mew import jcf as _jcf
            t, _ = _jcf.contact_force_magnitude(jf, f"{I['ij']}_{I['side']}", I["mass"])
            iv[u] = np.interp(np.linspace(t[0], t[-1], 101), v[0], v[1])

    def metrics(u, cs, rdir):
        I = info[u]
        m = {}
        res = _reserve_peaks(rdir, I["side"]) if rdir else {}
        rpct, fail = _reserve_pct(rdir, I["tdir"], I["side"], I["mass"]) if rdir else ({}, None)
        for j, c in cs.items():
            e = {"peak": round(float(c.max()), 4)}
            if j in rpct:
                e["rpct"] = rpct[j]
            if fail is not None:
                e["fail"] = fail
            if j == I["ij"] and u in iv:
                e["rmse"] = round(float(np.sqrt(np.mean((c - iv[u]) ** 2))), 4)
                e["perr"] = round(float(c.max() - iv[u].max()), 4)
            if j in res:
                e["reserve"] = res[j]
            m[j] = e
        return m

    d = df.copy()
    for k in settings:
        d[k] = [_lab(k, v) for v in d[k]]
    base = d[d["kind"] == "baseline"].iloc[0]
    rowsets = {"baseline": d[d["kind"] == "baseline"]}
    for k in settings:
        for v in d[k].unique():
            if v == base[k]:
                continue
            m = d[k] == v
            for g in settings:
                if g != k:
                    m &= d[g] == base[g]
            if m.any():
                rowsets[f"{k}|{v}"] = d[m]
    curves, mets, runs, contrib = {}, {}, {}, {}
    acc = {}                                                     # (joint, key, group) -> [curves of the trials]
    macc, ma_cache = {}, {}                                      # (dof, key, group) -> [moment curves]
    sacc = {}                                                    # (kind, key, group) -> [activation / fibre / force curves]
    emg_cache = {}
    bw_of = lambda u: (float(info[u]["mass"]) * 9.80665) if info[u]["mass"] else 1.0         # noqa: E731

    def add_contrib(u, key, cfile):
        I = info[u]
        if not cfile:
            return
        try:
            cols, C = _sto(cfile)
        except Exception:                                        # noqa: BLE001
            return
        tt = C[:, cols.index("time")]
        bw = (float(I["mass"]) * 9.80665) if I["mass"] else 1.0
        x = np.linspace(tt[0], tt[-1], 101)
        for j in JOINTS:
            pre = f"{j}_{I['side']}|"
            for k, c in enumerate(cols):
                if c.startswith(pre):
                    acc.setdefault((j, key, c[len(pre):]), []).append(np.interp(x, tt, C[:, k]) / bw)

    def contrib_file(d, extra=()):
        for f in ("JRA_ReactionLoads_contrib.sto", "jra_so_contrib.sto", os.path.join("contributions_pyosim", "JRA_ReactionLoads_contrib.sto")) + tuple(extra):
            if os.path.isfile(os.path.join(d, f)):
                return os.path.join(d, f)
        return None
    for key, sub in rowsets.items():
        for r in sub.itertuples():
            if r.unit not in info:
                continue
            rdir = os.path.join(info[r.unit]["runs"], r.run)
            cs = curves_of(r.unit, jra_file(rdir))
            for j, c in cs.items():
                curves.setdefault(j, {}).setdefault(key, {})[r.unit] = r4(c)
            mets.setdefault(key, {})[r.unit] = metrics(r.unit, cs, rdir)
            _e = getattr(r, "emg_rmse", None)
            if _e is not None and np.isfinite(float(_e)):
                mets[key][r.unit]["_emg"] = round(float(_e), 4)
            runs.setdefault(key, {})[r.unit] = r.run
            add_contrib(r.unit, key, contrib_file(rdir))
            _moment_contrib(rdir, info[r.unit]["tdir"], info[r.unit]["side"], ma_cache, macc, key)
            _state(rdir, info[r.unit]["side"], bw_of(r.unit), sacc, key, _emg_of(info[r.unit]["tdir"], emg_cache))
            _kinematics(rdir, info[r.unit]["tdir"], info[r.unit]["side"], sacc, key, arms=(key == "baseline"))
    # the trial's own SO (mew tab) as a reference row and curve
    so = {}
    if step != "so":
        for u in units:
            I = info[u]
            p = os.path.join(I["tdir"], "joint_contact_forces", "jra_so.sto")
            cs = curves_of(u, p if os.path.isfile(p) else None)
            for j, c in cs.items():
                so.setdefault(j, {})[u] = r4(c)
            if cs:
                mets.setdefault("SO", {})[u] = metrics(u, cs, os.path.join(I["tdir"], "muscle_forces", "so"))
                add_contrib(u, "SO", contrib_file(os.path.join(I["tdir"], "joint_contact_forces")))
                _moment_contrib(os.path.join(I["tdir"], "muscle_forces", "so"), I["tdir"], I["side"], ma_cache, macc, "SO")
                _state(os.path.join(I["tdir"], "muscle_forces", "so"), I["side"], bw_of(u), sacc, "SO")
    for key, mu in mets.items():                                 # peak change vs the trial's baseline run, %
        for u, mj in mu.items():
            bm = (mets.get("baseline") or {}).get(u) or {}
            for j, e in mj.items():
                if isinstance(e, dict) and "peak" in e and (bm.get(j) or {}).get("peak"):
                    e["dpk"] = round(100 * (e["peak"] / bm[j]["peak"] - 1), 3)
    idm_runs = {}                                                # id step: every run has its own inverse dynamics
    if step == "id":
        racc = {}
        for key, sub in rowsets.items():
            for r in sub.itertuples():
                if r.unit not in info:
                    continue
                p = os.path.join(info[r.unit]["runs"], r.run, "inverse_dynamics.sto")
                if not os.path.isfile(p):
                    continue
                try:
                    cols, D = _sto(p)
                except Exception:                                # noqa: BLE001
                    continue
                t = D[:, cols.index("time")]; x = np.linspace(t[0], t[-1], 101)
                for dof in DOFS:
                    c = f"{dof}_{info[r.unit]['side']}_moment"
                    if c in cols:
                        racc.setdefault((key, dof), []).append(np.interp(x, t, D[:, cols.index(c)]))
        for (key, dof), cs in racc.items():
            idm_runs.setdefault(key, {})[dof] = [round(float(v), 3) for v in np.mean(np.vstack(cs), 0)]
    pay = {"step": step, "iteration": cfg["iteration"], "joints": list(JOINTS), "idm_runs": idm_runs,
           "ij": next(iter(info.values()))["ij"] if info else "hip", "units": units, "settings": settings,
           "baseline": {k: str(base[k]) for k in settings}, "keys": list(rowsets), "curves": curves,
           "metrics": mets, "runs": runs,
           "contrib": _contrib_means(acc), "mcontrib": _contrib_means(macc), "mstate": _contrib_means(sacc), "idm": _idm(info, units, df, jra_file), "invivo": {u: r4(v) for u, v in iv.items()}, "so": so}
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(pay, fh, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    return out_json


def write_html(out_dir, name, steps=("id", "so", "ceinms", "mew", "cmc", "moco")):
    """sensitivity.html from every results/<step>_viewer.json there. -> path or None."""
    import glob
    data = []
    for st in steps:                                             # <step>_viewer.json, or <step>__<iteration>_viewer.json
        for p in sorted(glob.glob(os.path.join(out_dir, "results", f"{st}_viewer.json"))
                        + glob.glob(os.path.join(out_dir, "results", f"{st}__*_viewer.json"))):
            with open(p, encoding="utf-8") as fh:
                data.append(json.load(fh))
    if not data:
        return None
    html = _PAGE.replace("__TITLE__", name).replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
    out = os.path.join(out_dir, "sensitivity.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    return out


_PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>__TITLE__ - sensitivity</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
<style>
:root{--bg:#fafafa;--fg:#222;--card:#fff;--line:#ddd;--mute:#666;--btn:#fff;--btnb:#bbb}
html[data-theme=dark]{--bg:#16181d;--fg:#e4e6eb;--card:#1f2228;--line:#353a44;--mute:#9aa0aa;--btn:#2a2e36;--btnb:#4a505c}
body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:0;color:var(--fg);background:var(--bg)}
header{padding:10px 16px;background:var(--card);border-bottom:1px solid var(--line);display:flex;gap:16px;align-items:center;flex-wrap:wrap}
header h1{font-size:17px;margin:0 12px 0 0}
.tabs button,.seg button,#theme{border:1px solid var(--btnb);background:var(--btn);color:var(--fg);padding:5px 12px;cursor:pointer;font-size:13px}
.tabs button.on,.seg button.on{background:#1f4fbf;color:#fff;border-color:#1f4fbf}
.tabs button:first-child,.seg button:first-child{border-radius:4px 0 0 4px}.tabs button:last-child,.seg button:last-child{border-radius:0 4px 4px 0}
main{display:grid;grid-template-columns:minmax(520px,1.25fr) minmax(420px,1fr);gap:10px;padding:10px}
#theme{border-radius:4px;margin-left:auto}
.card{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:6px}
#info{font-size:13px;padding:6px 10px;line-height:1.5}
#info table{border-collapse:collapse;margin-top:4px}#info td,#info th{border-bottom:1px solid var(--line);padding:2px 8px;text-align:right}
#info th:first-child,#info td:first-child{text-align:left}
.note{font-size:12px;color:var(--mute)}
#legend{font-size:12px;line-height:1.45;padding:6px 10px 2px;color:var(--mute)}
#legend b{color:var(--fg)}#legend .eq{color:var(--fg);margin:2px 0 8px;font-size:15px;overflow-x:auto}
#legend .katex{color:var(--fg)}
#legend .it .katex{color:inherit}
#legend span.it{display:inline-block;margin-right:14px}
table.cmp{border-collapse:collapse;font-size:12px;width:100%}table.cmp td,table.cmp th{border-bottom:1px solid var(--line);padding:3px 6px;text-align:left}
#legend select,#legend button{background:var(--btn);color:var(--fg);border:1px solid var(--btnb);border-radius:4px;padding:2px 6px}
#legend .basebox{margin-top:8px;padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:var(--bg)}
#legend .chip{display:inline-block;margin:4px 6px 0 0;padding:2px 8px;border-radius:10px;background:var(--btn);border:1px solid var(--btnb);color:var(--fg);font-size:12px}
</style></head><body>
<header><h1>__TITLE__</h1><span class="tabs" id="tabs"></span>
<span class="seg" id="joints"></span>
<span class="note">each row: one run (mean of the trials, 95 % CI, trials as small dots); click a dot or a label to see its curves, a heading to see all its values</span><button id="theme">🌙 dark</button></header>
<section id="trials" style="display:none;padding:10px"><div class="card" id="trhead"></div>
<div id="trcols" style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:10px"></div></section>
<main id="mainview"><div class="card"><div id="legend"></div><div id="forest"></div></div>
<div><div class="card"><div id="sigbar" style="display:flex;gap:8px;align-items:center;margin-bottom:6px;font-size:13px">show
<select id="sigA"></select><select id="sigV"></select></div><div id="curves"></div></div><div class="card" id="contribcard"><div id="contrib"></div></div><div class="card" id="info"></div></div></main>
<script>
const DATA=__DATA__;
// several iterations in one analysis (2026-12-07): each (step, iteration) is its own tab; d.method is the step
const MULTI=new Set(DATA.map(d=>d.iteration)).size>1;
DATA.forEach(d=>{d.method=d.method||d.step;if(MULTI&&!String(d.step).includes("@"))d.step=d.method+"@"+d.iteration;});
const MM=d=>d.method||d.step, LBL=d=>MULTI?MM(d).toUpperCase()+" · "+d.iteration:MM(d).toUpperCase();
let S=0, unit="abs", pinned=null, cur=null;
let dark=(()=>{try{const v=localStorage.getItem("bioscout_theme");if(v)return v==="dark";}catch(e){}
 return matchMedia&&matchMedia("(prefers-color-scheme: dark)").matches;})();
const TH=()=>dark?{fg:"#e4e6eb",grid:"#353a44",zero:"#8a909a",base:"#e4e6eb",run:"#6b9bff",ci:"#8a909a",iv:"#e4e6eb"}
 :{fg:"#222",grid:"#e5e5e5",zero:"#888",base:"#000",run:"#1f4fbf",ci:"#999",iv:"#000"};
const themeLay=l=>Object.assign(l,{paper_bgcolor:"rgba(0,0,0,0)",plot_bgcolor:"rgba(0,0,0,0)",font:{color:TH().fg}});
function applyTheme(){document.documentElement.dataset.theme=dark?"dark":"light";
 document.getElementById("theme").textContent=dark?"☀️ light":"🌙 dark";}
document.getElementById("theme").onclick=()=>{dark=!dark;try{localStorage.setItem("bioscout_theme",dark?"dark":"light");}catch(e){}
 applyTheme();draw();};
applyTheme();
const nice=s=>s.replace(/_BW$/," (BW)").replace(/_Nm$/," (N·m)").replace(/_/g," ");
const tabs=document.getElementById("tabs");
DATA.forEach((d,i)=>{const b=document.createElement("button");b.textContent=MULTI?LBL(d):LBL(d)+" ("+d.iteration+")";
 b.onclick=()=>{S=i;pinned=null;cur=null;draw();};tabs.appendChild(b);});
{const b=document.createElement("button");b.textContent="COMPARE";b.onclick=()=>{S=DATA.length;draw();};tabs.appendChild(b);}
{const b=document.createElement("button");b.textContent="INDIVIDUAL TRIALS";b.onclick=()=>{S=DATA.length+1;draw();};tabs.appendChild(b);}
const DESC={
 mew:{eq:String.raw`\min_{\mathbf a\in[0,1]^{n},\ \mathbf r}\ \textcolor{@beta}{\beta}\,\textcolor{@effort}{E(\mathbf a)}+\textcolor{@zeta}{\sum_{j}\lambda_{j}\Big(\frac{F_{j}}{\mathrm{BW}}\Big)^{2}}+\textcolor{@gamma}{\gamma\,\lVert\mathbf a-\mathbf a_{\mathrm{EMG}}\rVert^{2}}+\textcolor{@delta}{\delta\,\lVert\mathbf a-\mathbf a_{t-1}\rVert^{2}}+\textcolor{@rho}{\rho\sum_{c}\Big(\frac{r_{c}}{r_{\max}}\Big)^{2}}\quad\text{s.t.}\quad R\,F(\mathbf a)+\mathbf r=M_{\mathrm{ID}},\ \ |r_c|\le\textcolor{@max_reserve}{r_{\max}}`,
  eq2:String.raw`\text{without }\textcolor{@max_reserve}{r_{\max}}\text{ (max\_reserve none): tracking form}\quad \min_{\mathbf a}\ \textcolor{@alpha}{\alpha\,\big\lVert W\,(R\,F(\mathbf a)-M_{\mathrm{ID}})\big\rVert^{2}}+\textcolor{@beta}{\beta}\,\textcolor{@effort}{E(\mathbf a)}+\dots`,
  J:[String.raw`J(\mathbf a)`,"the cost mew minimises at every frame, solving for the muscle activations a; F(a): muscle forces, R: moment arms, M_ID: inverse-dynamics moments, F_j: summed muscle force crossing joint j"],
  rho:[String.raw`\rho`,"reserve cost (constrained form)"],
  zeta_hip:[String.raw`\lambda_{\mathrm{hip}}`,"λ multiplier at the hip"],zeta_knee:[String.raw`\lambda_{\mathrm{knee}}`,"λ multiplier at the knee"],
  zeta_ankle:[String.raw`\lambda_{\mathrm{ankle}}`,"λ multiplier at the ankle"],
  W:[String.raw`W`,"diagonal weight per coordinate = 1 / its 95th-percentile |M_ID| over the trial, so a 10 % moment error costs the same at the ankle as at the hip"],
  alpha:[String.raw`\alpha`,"moment tracking weight (tracking form only)"],beta:[String.raw`\beta`,"effort weight"],
  gamma:[String.raw`\gamma`,"EMG tracking weight (0 = no EMG)"],delta:[String.raw`\delta`,"smoothing: change of activation between frames"],
  zeta:[String.raw`\lambda`,"joint-load weight (setting: zeta); λ_j = λ × zeta_<joint>, F_j = summed muscle force crossing joint j"],
  effort:[String.raw`E(\mathbf a)`,String.raw`effort — activation: \(\sum_m a_m^{2}\), force: \(\sum_m (F_m/\mathrm{BW})^{2}\), moment: \(\sum_m\lVert W\,\mathbf r_m F_m\rVert^{2}\)`],passive:["passive","passive fibre force included"],
  max_reserve:["max_reserve","reserve bound per coordinate, N·m (none = unbounded, moments tracked softly)"],
  tendon_stiffness:["tendon_stiffness","rigid, or a number: compliant tendon with that many × the Thelen 2003 stiffness"],emg_filter:["f_EMG","EMG envelope low-pass (Hz) of the EMG-tracking term; its runs track EMG (γ = 30 if the baseline has γ 0); 0 = the trial's own envelope"]},
 ceinms:{eq:String.raw`\begin{aligned}\min_{\mathbf a\in[0,1]^{n}}\ \ &\textcolor{@alpha}{\alpha\sum_{c}\Big(\sum_{m} r_{cm}\,F_m(a_m)-M^{\mathrm{ID}}_{c}\Big)^{2}}+\textcolor{@beta}{\beta\sum_{m} a_m^{2}}+\textcolor{@gamma}{\gamma\sum_{m\in\mathcal{E}}\big(a_m-a_m^{\mathrm{EMG}}\big)^{2}}\\[4pt]\text{with}\ \ &F_m(a_m)=\textcolor{@strength}{s}\,F_{0,m}\,a_m\,f_L(\tilde\ell_m)\,f_V(\tilde v_m)\cos\varphi_m,\qquad a_m^{\mathrm{EMG}}=\frac{e^{\textcolor{@shape_A}{A}\,u_m}-1}{e^{\textcolor{@shape_A}{A}}-1}\end{aligned}`,
  J:["uncalibrated","pyosim CEINMS execution, rigid tendon, no calibration (s = 1 unless varied); u_m: EMG envelope (0–1) of the muscles with EMG, ℰ; r_cm: moment arm of muscle m about coordinate c; no reserves: what the muscles do not make is the residual"],
  alpha:[String.raw`\alpha`,"moment tracking weight, N·m² (CEINMS's own scale)"],beta:[String.raw`\beta`,"effort weight"],
  gamma:[String.raw`\gamma`,"EMG tracking weight"],shape_A:[String.raw`A`,"EMG-to-activation non-linearity (−3 … 0)"],
  strength:["strength","every max isometric force F₀ ×"]},
 moco:{eq:String.raw`\min_{\mathbf e(t)}\ \int_{t_0}^{t_1}\Big(\textcolor{@w_effort}{w_E\sum_m e_m^{2}}+\textcolor{@w_emg}{w_{EMG}\sum_{m\in\mathcal E}(a_m-a_m^{\mathrm{EMG}})^{2}}+\textcolor{@w_jcf}{w_J\,\lVert F^{\mathrm{JCF}}_{j}\rVert^{2}}\Big)dt\quad\text{s.t. the model's dynamics follow }q_{\mathrm{exp}}(t),\ \ \textcolor{@reserve_leg}{\mathbf r}\text{ reserves}`,
  J:["MocoInverse","OpenSim Moco: direct collocation over the whole trial (mesh Δt), muscle activation dynamics and the prescribed motion; reserves on every coordinate (solved leg: r, the rest strong)"]},
 cmc:{eq:String.raw`\begin{aligned}&\ddot q^{*}=\ddot q_{\mathrm{exp}}+k_v(\dot q_{\mathrm{exp}}-\dot q)+\textcolor{@kp_scale}{k_p}(q_{\mathrm{exp}}-q)\quad\text{every }\textcolor{@window}{T}\text{ s}\\[3pt]&\min_{\mathbf a,\mathbf r}\ \sum_m a_m^{2}+\sum_c u_c^{2}\quad\text{s.t.}\quad R\,F(\mathbf a)+\textcolor{@reserve}{\mathbf r}=\tau^{*}(\ddot q^{*})\end{aligned}`,
  J:["pyosim CMC","forward simulation: every window T a static optimisation picks the excitations that make the model follow the measured motion (PD-corrected accelerations q̈*); rigid tendon"],
  reserve:[String.raw`\mathbf r`,"reserve actuators: optimal force (N·m)"],kp_scale:[String.raw`k_p`,"tracking gains × (k_v × its square root)"],
  window:[String.raw`T`,"CMC window (s)"],passive:["passive","passive fibre force included"],filter:["filter","low-pass cut-off of the coordinates (Hz)"]},
 id:{eq:String.raw`M_{\mathrm{ID}}=\mathrm{ID}\big(\mathbf q_{\textcolor{@kin_filter}{f_q}},\ \mathbf F_{\textcolor{@grf_filter}{f_F}},\ \mathbf{CoP}+\textcolor{@cop_ap}{\Delta_{AP}}+\textcolor{@cop_ml}{\Delta_{ML}}\big)\ \rightarrow\ \text{SO}\ \rightarrow\ \text{JRA}`,
  J:[String.raw`M_{\mathrm{ID}}`,"inverse-dynamics moments from the coordinates q and the ground reaction force F applied at the centre of pressure; every run changes one input, then static optimisation and the joint reaction follow with the iteration's own settings"],
  cop_ap:[String.raw`\Delta_{AP}`,"centre-of-pressure error, mm, + = anterior (walking direction)"],cop_ml:[String.raw`\Delta_{ML}`,"centre-of-pressure error, mm, + = lateral"],
  grf_filter:[String.raw`f_F`,"low-pass cut-off of the forces and free moments, Hz (0 = as stored)"],kin_filter:[String.raw`f_q`,"low-pass cut-off of the coordinates in ID and SO, Hz"]},
 so:{eq:String.raw`\min_{\mathbf a}\ \sum_{m} a_m^{\,\textcolor{@exponent}{p}}\quad\text{s.t.}\quad R\,F(\mathbf a)+\textcolor{@reserve}{\mathbf r}=M_{\mathrm{ID}}`,
  J:[String.raw`\textstyle\sum a_m^{p}`,"cost SO minimises at every frame over the muscle activations a_m (0–1), while muscle moments R F(a) plus reserves r reproduce the inverse-dynamics moments M_ID"],
  reserve:[String.raw`\mathbf r`,"reserve actuators: optimal force (N·m)"],exponent:[String.raw`p`,"activation exponent"],
  physiology:["physiology","force-length-velocity limits each muscle (off: F = a·F₀)"],
  strength:["strength",String.raw`every max isometric force F₀ ×`],filter:["filter","low-pass cut-off of the coordinates (Hz)"]}};
const tex=(t,disp)=>{try{return katex.renderToString(t,{throwOnError:false,displayMode:!!disp});}catch(e){return t;}};
const im=s=>s.replace(/\\\((.+?)\\\)/g,(_,t)=>tex(t));
const sym=s=>/^[a-z_]+$/i.test(s)?`<b>${s}</b>`:tex(s);
function legend(){const d=DATA[S], L=DESC[MM(d)]||{};
 document.getElementById("legend").innerHTML=(L.eq?`<div class="eq">${tex(paint(L.eq),true)}</div>`:"")+(L.eq2?`<div class="eq" style="font-size:12px">${tex(paint(L.eq2),true)}</div>`:"")
  +(L.J?`<div style="margin-bottom:4px">${sym(L.J[0])}: ${L.J[1]}</div>`:"")
  +(L.W?`<div style="margin-bottom:4px">${tex(L.W[0])}: ${L.W[1]}</div>`:"")
  +d.settings.map(k=>L[k]?`<span class="it"><span style="color:${TC[k]||"inherit"}">${sym(L[k][0])}</span>: ${im(L[k][1])}</span>`:"").join("")
  +`<div class="basebox"><b>Baseline settings</b> (every row changes one of them, the others stay here):<br>`
  +d.settings.map(k=>`<span class="chip" style="border-color:${TC[k]||"var(--btnb)"}"><span style="color:${TC[k]||"inherit"}">${HEAD[k]||k}</span> = <b>${d.baseline[k]}</b></span>`).join("")+`</div>`
  +`<div style="margin-top:4px">Dotted line: baseline; grey band and dashed line: in vivo peak (range and mean of the trials)</div>`;}
let J=null, CAT={};
const ORDER=["fmax","emg_bp_low","emg_bp_high","emg_notch","emg_lowpass","emg_norm","calibrated","cop_ap","cop_ml","grf_filter","kin_filter","emg_filter","w_effort","w_emg","w_jcf","reserve_leg","mesh_interval","kp_scale","window","alpha","beta","effort","gamma","delta","zeta","zeta_hip","zeta_knee","zeta_ankle","rho","max_reserve","passive","tendon","tendon_stiffness",
 "reserve","exponent","physiology","strength","shape_A","filter"];
DATA.forEach(d=>d.settings.sort((a,b)=>(ORDER.indexOf(a)+99*(ORDER.indexOf(a)<0))-(ORDER.indexOf(b)+99*(ORDER.indexOf(b)<0))));
// the view (tab, joint, selection, scroll) survives a reload
let CMP={crit:"rmse",n:5,steps:null,sel:null}, CM={mode:"jcf",dof:"hip_flexion"}, IT={unit:null,run:{},mode:"trial",step:null};
const VKEY="bioscout_sens_view:"+document.title;
function saveView(){try{localStorage.setItem(VKEY,JSON.stringify({S,J,cur,y:window.scrollY,cmp:CMP,cm:CM,it:IT,task:TASK}));}catch(e){}}
let _v=null;try{_v=JSON.parse(localStorage.getItem(VKEY)||"null");}catch(e){}
if(_v){if(_v.S<=DATA.length+1)S=_v.S;if(_v.cmp)CMP=Object.assign(CMP,_v.cmp);if(_v.cm)CM=Object.assign(CM,_v.cm);if(_v.it)IT=Object.assign(IT,_v.it);J=_v.J||null;cur=_v.cur||null;TASK=_v.task||null;}
window.addEventListener("beforeunload",saveView);
const TC={fmax:"#ff7eb6",emg_bp_low:"#7fb3d5",emg_bp_high:"#5b8fd0",emg_notch:"#2ab7ca",emg_lowpass:"#9fa8ff",emg_norm:"#c77dff",calibrated:"#e6c229",emg_filter:"#9fa8ff",cop_ap:"#ff8c42",cop_ml:"#c77dff",grf_filter:"#2ec4b6",kin_filter:"#e6c229",alpha:"#4e9bff",beta:"#f5a623",gamma:"#c77dff",delta:"#2ec4b6",zeta:"#ff8c42",zeta_hip:"#ff8c42",zeta_knee:"#e0a060",zeta_ankle:"#c8753a",
 rho:"#8bc34a",effort:"#e6c229",passive:"#9fa8ff",max_reserve:"#e07be0",tendon_stiffness:"#7fb3d5",tendon:"#7fb3d5",
 reserve:"#e07be0",exponent:"#e6c229",shape_A:"#c77dff",kp_scale:"#4e9bff",window:"#2ec4b6",reserve_leg:"#e07be0",w_effort:"#f5a623",w_jcf:"#ff8c42",w_emg:"#c77dff",mesh_interval:"#2ec4b6",physiology:"#9fa8ff",strength:"#8bc34a",filter:"#2ec4b6"};
function hsl(hex){let r=parseInt(hex.slice(1,3),16)/255,g=parseInt(hex.slice(3,5),16)/255,b=parseInt(hex.slice(5,7),16)/255;
 const mx=Math.max(r,g,b),mn=Math.min(r,g,b);let h=0,s=0,l=(mx+mn)/2;
 if(mx!==mn){const d=mx-mn;s=l>.5?d/(2-mx-mn):d/(mx+mn);h=mx===r?(g-b)/d+(g<b?6:0):mx===g?(b-r)/d+2:(r-g)/d+4;h*=60;}return[h,s*100,l*100];}
function shade(f,i,n){const [h,s_]=hsl(TC[f]||"#6b9bff");const l=n<=1?58:30+45*i/(n-1);return `hsl(${h.toFixed(0)},${Math.max(s_,55).toFixed(0)}%,${l.toFixed(0)}%)`;}
function keyCol(d,k){if(k==="SO")return"#ff4d5a";if(k==="baseline")return TH().base;const f=k.split("|")[0];
 const ks=d.keys.filter(x=>x.startsWith(f+"|"));return shade(f,ks.indexOf(k),ks.length);}
const paint=t=>t.replace(/@([A-Za-z_]+)/g,(_,k)=>TC[k]||"#888");
const HEAD={fmax:"F_max start (model = with mvic_scaling, scaled = x1, handsfield)",emg_bp_low:"EMG band-pass, low corner (Hz)",emg_bp_high:"EMG band-pass, high corner (Hz)",emg_notch:"EMG notch (Hz, 0 = none)",emg_lowpass:"EMG envelope low-pass (Hz)",emg_norm:"EMG normalisation",calibrated:"calibrated muscles (CEINMS)",emg_filter:"f_EMG · EMG envelope low-pass (Hz)",cop_ap:"Δ_AP · CoP error, anterior (mm)",cop_ml:"Δ_ML · CoP error, lateral (mm)",grf_filter:"f_F · GRF low-pass (Hz)",kin_filter:"f_q · coordinate low-pass (Hz)",alpha:"α · moment tracking weight",beta:"β · effort weight",gamma:"γ · EMG tracking weight",delta:"δ · smoothing",
 zeta:"λ · joint-load weight",zeta_hip:"λ hip multiplier",zeta_knee:"λ knee multiplier",zeta_ankle:"λ ankle multiplier",
 rho:"ρ · reserve cost",effort:"E(a) · effort mode",passive:"passive fibre force",max_reserve:"r_max · reserve bound (N·m)",
 tendon:"tendon",tendon_stiffness:"tendon stiffness (× Thelen)",
 reserve:"r · reserve strength (N·m)",exponent:"p · activation exponent",physiology:"muscle physiology",strength:"strength (× F₀)",filter:"filter (Hz)",shape_A:"A · EMG shape",kp_scale:"k_p · tracking gain (× tasks)",window:"T · CMC window (s)",
 reserve_leg:"r · reserve strength (N·m)",w_effort:"w_E · effort weight",w_jcf:"w_J · joint reaction weight",w_emg:"w_EMG · EMG tracking weight",mesh_interval:"Δt · mesh interval (s)"};
const COLS_IV=[["peak","peak JCF (BW)"],["rmse","RMSE vs in vivo (BW)"],["perr","peak error vs in vivo (BW)"],["rpct","peak reserve (% of the DoF's ID range)"]];
const COLS_NO=[["peak","peak JCF (BW)"],["dpk","peak JCF change vs baseline (%)"],["rpct","peak reserve (% of the DoF's ID range)"],["fail","failed frames (%)"]];
let COLS=COLS_IV;
const hasIV=d=>d&&Object.keys(d.invivo||{}).length>0;
// tasks (2026-12-07): a trial's task is its name without the repetition number (Squat_35kg_01 -> Squat_35kg)
const taskOf=u=>String(u).split("/").pop().replace(/_\d+$/,"");
let TASK=null;
function applyTask(){DATA.forEach(d=>{d._allU=d._allU||d.units.slice();d.units=TASK?d._allU.filter(u=>taskOf(u)===TASK):d._allU.slice();if(!d.units.length)d.units=d._allU.slice();});}
function taskButtons(jb){const ts=[...new Set(DATA.flatMap(d=>(d._allU||d.units).map(taskOf)))];if(ts.length<2)return;
 const sp=document.createElement("span");sp.style.marginLeft="14px";sp.innerHTML=`<span class="note">task</span> `;jb.appendChild(sp);
 [null,...ts].forEach(t=>{const b=document.createElement("button");b.textContent=t||"all tasks";b.className=t===TASK?"on":"";b.onclick=()=>{TASK=t;saveView();draw();};jb.appendChild(b);});}
function stats(v){v=v.filter(x=>x!=null&&isFinite(x));if(!v.length)return null;const n=v.length,m=v.reduce((a,b)=>a+b,0)/n;
 if(n<2)return{m,lo:null,hi:null,v};const sd=Math.sqrt(v.reduce((a,b)=>a+(b-m)**2,0)/(n-1));
 const t=[0,12.71,4.30,3.18,2.78,2.57,2.45,2.36,2.31,2.26,2.23][n-1]||1.96;return{m,lo:m-t*sd/Math.sqrt(n),hi:m+t*sd/Math.sqrt(n),v};}
function draw(){ applyTask(); COLS=hasIV(DATA[Math.min(S,DATA.length-1)])?COLS_IV:COLS_NO; document.getElementById("forest").style.display="";
 document.getElementById("mainview").style.display=""; document.getElementById("trials").style.display="none"; if(S===DATA.length+1){drawTrials();return;} if(S>=DATA.length){drawCompare();return;} legend();
 [...tabs.children].forEach((b,i)=>b.classList.toggle("on",i===S));
 const d=DATA[S], T=TH(); if(!J||!d.joints.includes(J))J=d.ij;
 const jb=document.getElementById("joints"); jb.innerHTML="";
 d.joints.forEach(j=>{const b=document.createElement("button");b.textContent=j;b.className=j===J?"on":"";b.onclick=()=>{J=j;draw();};jb.appendChild(b);});
 taskButtons(jb);
 const keys=d.keys.concat(d.metrics.SO?["SO"]:[]);
 const lab=k=>k==="baseline"?"<b>baseline</b>":k==="SO"?"<b>SO (trial's own)</b>":(()=>{const [f,v]=k.split("|");return v+"\u200b".repeat(d.settings.indexOf(f)+1);})();
 // categories top to bottom: baseline, then one heading per setting with its values, a gap between groups
 const ALLL="<b>▸ all runs</b>"; const cats=[ALLL,"<b>baseline</b>"]; let gap=0; const sp=()=>" ".repeat(++gap);
 CAT={}; CAT[ALLL]="ALL"; CAT[cats[1]]="baseline";
 if(keys.includes("SO")){cats.push(lab("SO"));CAT[lab("SO")]="SO";}           // SO right under the baseline
 d.settings.forEach(f=>{const ks=keys.filter(k=>k.startsWith(f+"|"));if(!ks.length)return;
  const h=`<span style="font-size:12px;color:${TC[f]||"inherit"}"><b>${HEAD[f]||f}</b></span>`;
  cats.push(sp(),h);CAT[h]="G|"+f;ks.forEach(k=>{cats.push(lab(k));CAT[lab(k)]=k;});});
 const traces=[], layout={height:Math.max(440,22*(keys.length+2*d.settings.length+1)+120),margin:{l:230,r:10,t:60,b:40},showlegend:false,hovermode:"closest",annotations:[],shapes:[]};
 const n=COLS.length;
 COLS.forEach(([c,title],jx)=>{
  const ax=jx?String(jx+1):"", w=1/n, x0=jx*w+0.012, x1=(jx+1)*w-0.012;
  layout["xaxis"+ax]={domain:[x0,x1],zeroline:c==="perr",zerolinecolor:T.zero,gridcolor:T.grid,tickfont:{size:10}};
  layout["yaxis"+ax]={anchor:"x"+ax,categoryorder:"array",categoryarray:cats.slice().reverse(),showticklabels:jx===0,tickfont:{size:11},type:"category",gridcolor:T.grid};
  layout.annotations.push({text:title,xref:"x"+ax+" domain",yref:"paper",x:0.5,y:1.0,yshift:8,showarrow:false,font:{size:12},xanchor:"center",yanchor:"bottom"});
  const S_=keys.map(k=>stats(d.units.map(u=>(((d.metrics[k]||{})[u]||{})[J]||{})[c])));
  if(S_.every(s=>!s)){layout["xaxis"+ax].showticklabels=false;layout["xaxis"+ax].range=[0,1];
   traces.push({type:"scatter",mode:"markers",xaxis:"x"+ax,yaxis:"y"+ax,x:[0.5],y:[cats[1]],marker:{opacity:0},hoverinfo:"skip",showlegend:false});
   layout.annotations.push({text:c==="reserve"?"no reserves":"no in vivo at the "+J,xref:"x"+ax+" domain",yref:"paper",x:0.5,y:0.5,showarrow:false,font:{size:11,color:T.zero}});return;}
  if(c==="peak"&&J===d.ij){const pk=d.units.filter(u=>d.invivo[u]).map(u=>Math.max(...d.invivo[u]));
   if(pk.length){const mn=Math.min(...pk),mx=Math.max(...pk),mm=pk.reduce((a,b)=>a+b,0)/pk.length;
    layout.shapes.push({type:"rect",xref:"x"+ax,yref:"y"+ax+" domain",x0:mn,x1:mx,y0:0,y1:1,fillcolor:"#9a9a9a",opacity:.3,line:{width:0},layer:"below"});
    layout.shapes.push({type:"line",xref:"x"+ax,yref:"y"+ax+" domain",x0:mm,x1:mm,y0:0,y1:1,line:{color:T.iv,dash:"dash",width:1.4}});}}
  const bs=S_[keys.indexOf("baseline")];
  if(bs)layout.shapes.push({type:"line",xref:"x"+ax,yref:"y"+ax+" domain",x0:bs.m,x1:bs.m,y0:0,y1:1,line:{color:T.base,dash:"dot",width:1}});
  const col=k=>keyCol(d,k);
  keys.forEach((k,i)=>{const s=S_[i];if(!s)return;
   traces.push({type:"scatter",mode:"markers",xaxis:"x"+ax,yaxis:"y"+ax,x:s.v,y:s.v.map(()=>lab(k)),marker:{size:5,color:col(k),opacity:.35},hoverinfo:"skip",customdata:s.v.map(()=>k)});
   traces.push({type:"scatter",mode:"markers",xaxis:"x"+ax,yaxis:"y"+ax,x:[s.m],y:[lab(k)],customdata:[k],marker:{size:10,color:col(k)},
    error_x:{type:"data",symmetric:false,array:[s.hi==null?0:s.hi-s.m],arrayminus:[s.lo==null?0:s.m-s.lo],color:T.ci,thickness:1.2,width:0},
    text:[`${lab(k)}<br>${title}: ${fmt(s.m)}`+(s.lo!=null?` (95 % CI ${fmt(s.lo)} – ${fmt(s.hi)})`:"")+`<br>trials: ${s.v.map(fmt).join(", ")}`],hoverinfo:"text"});});
 });
 Plotly.react("forest",traces,themeLay(layout),{displaylogo:false,responsive:true,displayModeBar:false});
 const f=document.getElementById("forest");
 f.removeAllListeners&&f.removeAllListeners("plotly_hover");f.removeAllListeners&&f.removeAllListeners("plotly_click");
 f.on("plotly_click",e=>show(e.points[0].customdata));
 // the y-axis labels (values and headings) are clickable too
 const hook=()=>f.querySelectorAll(".yaxislayer-above .ytick text").forEach(t=>{
   const sel=CAT[t.__data__&&t.__data__.text!==undefined?t.__data__.text:t.textContent];
   const lbl=(t.__data__&&t.__data__.text)||"";const key=CAT[lbl];
   if(key){t.style.cursor="pointer";t.style.pointerEvents="all";t.onclick=()=>show(key);}});
 hook(); f.on("plotly_afterplot",hook);
 show(cur&&(keys.includes(cur)||cur.startsWith("G|")||cur==="ALL")?cur:"ALL");
}
const fmt=v=>v==null?"–":(Math.abs(v)>=100?v.toFixed(0):v.toPrecision(3));
function mean(arrs){arrs=arrs.filter(a=>a);if(!arrs.length)return null;return arrs[0].map((_,i)=>arrs.reduce((s,a)=>s+a[i],0)/arrs.length);}
const GC={Intersegmental:"#b5a57c",Adductors:"#2ab7ca",Gluteus_maximus:"#b04fc4","Gluteus_med+min":"#5b8fd0",Hamstrings:"#9b3fb0",
 Iliopsoas:"#ee6c2f",Rectus_femoris:"#2f9e5f",Triceps_surae:"#d0284f",Vasti:"#58c26a",Other_muscles:"#9e9e9e",Ligaments:"#12a08a",Reserve_actuators:"#777777"};
const gcol=(g,i)=>GC[g]||["#e6c229","#7fb3d5","#ff8c42","#c77dff","#46c37b","#ff7eb6"][i%6];
const SMODES=[["jcf","JCF contributions"],["moment","moment contributions"],["act","activations"],["lfn","norm. fibre lengths"],["force","muscle forces"]];
const segHtml=()=>`<span class="seg">${SMODES.map(([m,t])=>`<button data-m="${m}" class="${CM.mode===m?"on":""}">${t}</button>`).join("")}</span>`;
function drawAct(d, ks, box){
 // one muscle at a time: its activation per run, the measured EMG (normalised envelope) behind it as a grey area
 const T=TH(), x=[...Array(101).keys()], MA=(d.mstate||{}).mact||{}, EG=(((d.mstate||{}).memg||{}).EMG)||{};
 ks=ks.filter(k=>MA[k]);
 const mus=[...new Set(ks.flatMap(k=>Object.keys(MA[k])))].sort((a,b)=>(EG[b]?1:0)-(EG[a]?1:0)||a.localeCompare(b));
 if(!mus.length){box.insertAdjacentHTML("beforeend",`<div class="note" style="padding:8px">no activations for these runs</div>`);return;}
 if(!CM.mus||!mus.includes(CM.mus))CM.mus=mus[0];
 const bar=document.createElement("div");bar.style.padding="0 8px 6px";
 bar.innerHTML=`muscle <select id="mussel">${mus.map(m=>`<option value="${m}" ${m===CM.mus?"selected":""}>${m}${EG[m]?" (EMG)":""}</option>`).join("")}</select>
  <span class="note">&nbsp; grey area: EMG envelope (normalised, mean of the trials), where the muscle has a channel</span>`;
 box.appendChild(bar); bar.querySelector("#mussel").onchange=e=>{CM.mus=e.target.value;saveView();REDRAW();};
 const e=EG[CM.mus];
 ks.forEach((k,n)=>{const div=document.createElement("div");box.appendChild(div);
  const nm=NAMES[k]||(k==="baseline"?"baseline":k==="SO"?"SO (trial's own)":k.replace("|"," = ")), a=MA[k][CM.mus], c=k==="baseline"?T.base:(COLK[k]||keyCol(d,k)), tr=[];
  if(e)tr.push({x,y:e,mode:"lines",fill:"tozeroy",line:{color:"rgba(150,150,150,0.6)",width:1},fillcolor:"rgba(150,150,150,0.25)",name:"EMG",showlegend:n===0,hovertemplate:"EMG %{y:.2f}<extra></extra>"});
  if(a)tr.push({x,y:a,mode:"lines",line:{color:c,width:2.4},name:"activation",showlegend:n===0,hovertemplate:"activation %{y:.2f}<extra></extra>"});
  Plotly.react(div,tr,themeLay({hovermode:"x unified",hoverlabel:{font:{size:11,color:dark?"#ffffff":"#000000"},bgcolor:dark?"rgba(22,24,29,0.97)":"rgba(255,255,255,0.97)",bordercolor:dark?"#6b7280":"#9ca3af"},
   height:n===0?280:200,margin:{l:55,r:10,t:n===0?60:28,b:n===ks.length-1?40:20},
   title:{text:`<b style="color:${c}">${nm}</b>: ${CM.mus} activation`,font:{size:12},x:0.01,xanchor:"left",y:n===0?0.97:0.95},
   xaxis:{gridcolor:T.grid,showticklabels:n===ks.length-1,title:n===ks.length-1?{text:"% of trial window",font:{size:11}}:undefined},
   yaxis:{gridcolor:T.grid,range:[0,1.02],title:{text:"0–1",font:{size:10}}},legend:{font:{size:10},orientation:"h",x:0,y:1.0,yanchor:"bottom",yref:"paper"}}),
   {displaylogo:false,responsive:true,displayModeBar:false});});
}
function drawState(d, ks, box){
 if(CM.mode==="act")return drawAct(d,ks,box);
 // per muscle group of the instrumented side: activation / normalised fibre length (lines), or active + passive force (stack)
 const T=TH(), x=[...Array(101).keys()], S0=d.mstate||{}, kind=CM.mode, frc=kind==="force";
 const A=S0[frc?"fa":kind]||{}, P=frc?(S0.fp||{}):{};
 ks=ks.filter(k=>A[k]);
 if(!ks.length){box.insertAdjacentHTML("beforeend",`<div class="note" style="padding:8px">no ${kind==="act"?"activations":kind==="lfn"?"normalised fibre lengths (NormFibreLengths.sto: mew and pyosim SO runs; re-run them with --replace)":"muscle forces"} for these runs</div>`);return;}
 const groups=[...new Set(ks.flatMap(k=>Object.keys(A[k])))];
 let hi=0; ks.forEach(k=>x.forEach(i=>{let s=0;groups.forEach(g=>{const a=(A[k][g]||[])[i]||0,p=((P[k]||{})[g]||[])[i]||0;s=Math.max(s,a,p);});hi=Math.max(hi,s);}));
 const unit=kind==="act"?"activation (0–1)":kind==="lfn"?"fibre length / optimal":"muscle force (BW)";
 ks.forEach((k,n)=>{const div=document.createElement("div");box.appendChild(div);
  const nm=NAMES[k]||(k==="baseline"?"baseline":k==="SO"?"SO (trial's own)":k.replace("|"," = ")), tr=[];
  groups.forEach((g,gi)=>{const c=gcol(g,gi), a=A[k][g]; if(!a)return;
   if(frc){tr.push({x,y:a,mode:"lines",line:{color:c,width:2},name:g.replace(/_/g," "),legendgroup:g,showlegend:n===0,
     hovertemplate:`${g.replace(/_/g," ")} active %{y:.2f} BW<extra></extra>`});
    const p=(P[k]||{})[g]; if(p&&p.some(v=>v>1e-3))tr.push({x,y:p,mode:"lines",line:{color:c,width:1.4,dash:"dot"},
     name:g.replace(/_/g," ")+" passive",legendgroup:g,showlegend:false,hovertemplate:`${g.replace(/_/g," ")} passive %{y:.2f} BW<extra></extra>`});}
   else tr.push({x,y:a,mode:"lines",line:{color:c,width:2},name:g.replace(/_/g," "),legendgroup:g,showlegend:n===0,hovertemplate:`${g.replace(/_/g," ")} %{y:.2f}<extra></extra>`});});
  if(kind==="lfn")tr.push({x:[0,100],y:[1,1],mode:"lines",line:{color:T.base,width:1,dash:"dot"},name:"optimal length",showlegend:n===0,hoverinfo:"skip"});
  Plotly.react(div,tr,themeLay({hovermode:"x unified",hoverlabel:{font:{size:11,color:dark?"#ffffff":"#000000"},bgcolor:dark?"rgba(22,24,29,0.97)":"rgba(255,255,255,0.97)",bordercolor:dark?"#6b7280":"#9ca3af"},height:n===0?330:230,margin:{l:55,r:10,t:n===0?100:30,b:n===ks.length-1?40:20},
   title:{text:`<b style="color:${COLK[k]||keyCol(d,k)}">${nm}</b>: ${unit} per muscle group (${frc?"sum of the group's muscles; solid = active, dotted = passive":"mean of the group's muscles"})`,font:{size:12},x:0.01,xanchor:"left",y:n===0?0.98:0.95},
   xaxis:{gridcolor:T.grid,showticklabels:n===ks.length-1,title:n===ks.length-1?{text:"% of trial window",font:{size:11}}:undefined},
   yaxis:{gridcolor:T.grid,range:kind==="act"?[0,Math.min(1,hi*1.08)||1]:kind==="lfn"?[Math.min(0.4,...ks.flatMap(k=>groups.flatMap(g=>A[k][g]||[1]))),Math.max(1.4,hi*1.05)]:[0,hi*1.05||1],title:{text:unit,font:{size:10}}},
   legend:{font:{size:10},orientation:"h",x:0,y:1.0,yanchor:"bottom",yref:"paper"}}),{displaylogo:false,responsive:true,displayModeBar:false});});
}
function drawContrib(d, ks, boxEl, noHead){
 const T=TH(), x=[...Array(101).keys()], mom=CM.mode==="moment", box=boxEl||document.getElementById("contrib");
 if(["act","lfn","force"].includes(CM.mode)){box.innerHTML="";
  if(!noHead){const h=document.createElement("div");h.style.padding="4px 8px 14px";h.innerHTML=segHtml();box.appendChild(h);
   h.querySelectorAll("button").forEach(b=>b.onclick=()=>{CM.mode=b.dataset.m;saveView();REDRAW();});}
  drawState(d,ks,box);return;}
 const C=(mom?(d.mcontrib||{})[CM.dof]:(d.contrib||{})[J])||{};
 const dofs=[...new Set(DATA.flatMap(q=>Object.keys(q.mcontrib||{})))];
 const head=document.createElement("div");head.style.padding="4px 8px 14px";
 head.innerHTML=segHtml()
  +(mom?` &nbsp; DoF <select id="dofsel">${dofs.map(o=>`<option ${o===CM.dof?"selected":""}>${o}</option>`).join("")}</select>`:"");
 ks=ks.filter(k=>C[k]); box.innerHTML=""; if(!noHead)box.appendChild(head);
 head.querySelectorAll("button").forEach(b=>b.onclick=()=>{CM.mode=b.dataset.m;saveView();REDRAW();});
 const ds=head.querySelector("#dofsel"); if(ds)ds.onchange=e=>{CM.dof=e.target.value;saveView();REDRAW();};
 if(!ks.length){box.insertAdjacentHTML("beforeend",`<div class="note" style="padding:8px">no ${mom?"moment contributions for "+CM.dof:"contributions for the "+J}</div>`);return;}
 const ID0=mom?((d.idm||{})[CM.dof]||(DATA[S]||DATA[0]).idm[CM.dof]||null):null, unit=mom?"N·m":"BW";
 const groups=[...new Set(ks.flatMap(k=>Object.keys(C[k])))];
 let lo=0,hi=0; ks.forEach(k=>x.forEach(i=>{let p=0,q=0;Object.values(C[k]).forEach(v=>{if(v[i]>0)p+=v[i];else q+=v[i];});hi=Math.max(hi,p);lo=Math.min(lo,q);}));
 const tot=k=>x.map(i=>Object.values(C[k]).reduce((a,v)=>a+v[i],0));
 hi=Math.max(hi,...ks.map(k=>Math.max(...tot(k))));
 ks.forEach((k,n)=>{const div=document.createElement("div");box.appendChild(div);
  const ID=mom?((((d.idm_runs||{})[k])||{})[CM.dof]||ID0):null;      // id tab: the run's own inverse dynamics
  const nm=NAMES[k]||(k==="baseline"?"baseline":k==="SO"?"SO (trial's own)":k.replace("|"," = "));
  // stacked: positive parts stack up from 0, negative parts down from 0 (a group can be both over the trial)
  const tr=[];
  groups.filter(g=>C[k][g]).forEach(g=>{const c=gcol(g,groups.indexOf(g)), v=C[k][g];
   [["pos",v.map(y=>Math.max(y,0))],["neg",v.map(y=>Math.min(y,0))]].forEach(([sg,y],q)=>{
    if(!y.some(z=>Math.abs(z)>1e-4))return;
    tr.push({x,y,mode:"lines",stackgroup:sg,line:{color:c,width:0.5},fillcolor:c,name:g.replace(/_/g," "),legendgroup:g,
     showlegend:n===0&&(q===0||!v.some(z=>z>1e-4)),hoverinfo:"skip"});});});
  // one hover box per frame: total, muscles, then every group from the largest to the smallest
  const NONM=new Set(["Intersegmental","Ligaments","Reserve_actuators"]), gs=Object.keys(C[k]);
  const hov=x.map(i=>{const tt=gs.reduce((a,g)=>a+C[k][g][i],0), mu=gs.filter(g=>!NONM.has(g)).reduce((a,g)=>a+C[k][g][i],0);
   const pc=v=>tt?` (${(100*v/tt).toFixed(0)} %)`:"";
   const L=[`<b>${i} % — total ${mom?"moment":"JCF"}: ${tt.toFixed(2)} ${unit}</b>`,`<b>muscles: ${mu.toFixed(2)} ${unit}${pc(mu)}</b>`];
   if(ID)L.push(`inverse dynamics: ${ID[i].toFixed(2)} ${unit}`);
   gs.slice().sort((a,b)=>Math.abs(C[k][b][i])-Math.abs(C[k][a][i])).forEach(g=>{const v=C[k][g][i];if(Math.abs(v)<5e-3)return;
    L.push(`<span style="color:${gcol(g,groups.indexOf(g))}">■</span> ${g.replace(/_/g," ")}: ${v.toFixed(2)} ${unit}${pc(v)}`);});
   return L.join("<br>");});
  if(ID)tr.push({x,y:ID,mode:"lines",line:{color:T.base,width:2.6},name:"inverse dynamics",legendgroup:"id",showlegend:n===0,hoverinfo:"skip"});
  tr.push({x,y:tot(k),mode:"lines",line:{color:"#ff4d5a",width:2.6,dash:"dash"},name:mom?"total muscle moment":"total JCF",legendgroup:"tot",showlegend:n===0,
   customdata:hov,hovertemplate:"%{customdata}<extra></extra>",
   hoverlabel:{font:{color:dark?"#ffffff":"#000000"},bgcolor:dark?"rgba(22,24,29,0.97)":"rgba(255,255,255,0.97)"}});
  Plotly.react(div,tr,themeLay({hovermode:"x",hoverlabel:{align:"left",font:{size:11,color:dark?"#ffffff":"#000000"},bgcolor:dark?"rgba(22,24,29,0.97)":"rgba(255,255,255,0.97)",bordercolor:dark?"#6b7280":"#9ca3af"},height:n===0?330:220,margin:{l:55,r:10,t:n===0?100:28,b:n===ks.length-1?40:20},
   title:{text:`<b style="color:${COLK[k]||keyCol(d,k)}">${nm}</b>: `+(mom?`muscle moments about ${CM.dof} (${unit})`:`contributions to the ${J} contact force`),font:{size:12},x:0.01,xanchor:"left",y:n===0?0.98:0.95},
   xaxis:{gridcolor:T.grid,showticklabels:n===ks.length-1,title:n===ks.length-1?{text:"% of trial window",font:{size:11}}:undefined},
   yaxis:{gridcolor:T.grid,range:[Math.min(lo,ID?Math.min(...ID):0)*1.05,Math.max(hi,ID?Math.max(...ID):0)*1.05],title:{text:unit,font:{size:10}},zeroline:true,zerolinecolor:T.zero},
   legend:{font:{size:10},orientation:"h",x:0,y:1.0,yanchor:"bottom",yref:"paper"}}),{displaylogo:false,responsive:true,displayModeBar:false});});
}
const CRIT={rmse:["JCF error: RMSE vs in vivo (BW)",1],combo:["JCF error + moment error (% of in vivo peak + % of peak ID)",1],perr:["peak JCF error: |peak − in vivo peak| (BW)",1],
 reserve:["moment error: peak |reserve / residual| (N·m)",1],resp:["moment error: peak reserve, % of peak ID moment",1],_emg:["EMG error: RMSE of activation vs EMG",1],peak:["peak JCF (BW)",1]};
function ivPeak(d){const p=d.units.filter(u=>d.invivo[u]).map(u=>Math.max(...d.invivo[u]));return p.length?p.reduce((a,b)=>a+b,0)/p.length:null;}
function combo(d,k){const r=cval(d,k,"rmse"), q=resPct(d,k), p=ivPeak(d);return r==null||q==null||!p?null:100*r/p+q;}
function cval(d,k,c){if(c==="resp")return resPct(d,k);if(c==="combo")return combo(d,k);const v=d.units.map(u=>{const m=(d.metrics[k]||{})[u]||{};const x=c==="_emg"?m._emg:((m[J]||{})[c]);return x==null?null:(c==="perr"?Math.abs(x):x);}).filter(x=>x!=null);
 return v.length?v.reduce((a,b)=>a+b,0)/v.length:null;}
const JDOF={hip:["hip_flexion","hip_adduction","hip_rotation"],knee:["knee_angle","knee_adduction"],ankle:["ankle_angle","subtalar_angle"]};
function idPeak(d){const v=(JDOF[J]||[]).map(q=>((d.idm||{})[q]||[]).reduce((a,b)=>Math.max(a,Math.abs(b)),0));return v.length?Math.max(...v):0;}
function resPct(d,k){const r=cval(d,k,"reserve"), p=idPeak(d);return r==null||!p?null:100*r/p;}
function itemName(d,k){return k==="baseline"?"baseline":k==="SO"?"SO (trial's own)":k.replace("|"," = ");}
function drawCompare(){
 [...tabs.children].forEach((b,i)=>b.classList.toggle("on",i===S));
 const T=TH(), d0=DATA[0]; if(!J)J=d0.ij;
 const jb=document.getElementById("joints"); jb.innerHTML="";
 d0.joints.forEach(j=>{const b=document.createElement("button");b.textContent=j;b.className=j===J?"on":"";b.onclick=()=>{J=j;draw();};jb.appendChild(b);});
 if(!CMP.steps)CMP.steps=DATA.map(d=>d.step);
 // every run of every step, scored on the chosen criterion
 let items=[]; let soDone=false;
 DATA.forEach(d=>{if(!CMP.steps.includes(d.step))return;
  d.keys.concat(d.metrics.SO&&!soDone?["SO"]:[]).forEach(k=>{if(k==="SO")soDone=true;const v=cval(d,k,CMP.crit);if(v!=null)items.push({d,k,v,id:d.step+"::"+k});});});
 items.sort((a,b)=>a.v-b.v);
 // per method: its own best and worst (SO's trial run counts with the step that carries it)
 const per=DATA.filter(d=>CMP.steps.includes(d.step)).map(d=>{const it=items.filter(z=>z.d===d);const n=Math.min(CMP.n,Math.ceil(it.length/2));
  return {d,best:it.slice(0,n),worst:it.slice(-n).reverse()};});
 if(!CMP.sel||!CMP.sel.length)CMP.sel=per.map(p=>p.best[0]).filter(Boolean).map(x=>x.id);
 const stepCol={id:"#ff8c42",so:"#ff4d5a",ceinms:"#c77dff",mew:"#4e9bff",cmc:"#2ec4b6",moco:"#e6c229"};
 const opt=Object.entries(CRIT).map(([c,[t]])=>`<option value="${c}" ${c===CMP.crit?"selected":""}>${t}</option>`).join("");
 const row=(x,i)=>{const on=CMP.sel.includes(x.id);return `<tr><td><input type="checkbox" data-id="${x.id}" ${on?"checked":""}></td><td>${i+1}</td>
  <td><span style="color:${stepCol[MM(x.d)]||"inherit"}">${x.k==="SO"?"SO":LBL(x.d)}</span></td>
  <td><span style="color:${keyCol(x.d,x.k)}">●</span> ${itemName(x.d,x.k)}</td><td style="text-align:right">${fmt(x.v)}</td>
  <td style="text-align:right">${fmt(resPct(x.d,x.k))}</td></tr>`;};
 document.getElementById("legend").innerHTML=`<div class="basebox"><b>Best and worst runs of each method: SO, CEINMS, MEW</b> at the <b>${J}</b> (mean of the trials)<br>
  rank by <select id="crit">${opt}</select> &nbsp; show <select id="ncmp">${[3,5,10,20].map(v=>`<option ${v===CMP.n?"selected":""}>${v}</option>`).join("")}</select> best / worst &nbsp;
  ${DATA.map(d=>`<label><input type="checkbox" class="stp" value="${d.step}" ${CMP.steps.includes(d.step)?"checked":""}> ${LBL(d)}</label>`).join(" ")}
  &nbsp; <button id="clr">clear selection</button><div class="note">tick runs to plot them on the right (default: the best of each method); lower = better (peak JCF: lower peak)</div></div>`;
 const tab=(ttl,arr)=>`<div style="flex:1;min-width:240px"><h4 style="margin:6px 0">${ttl}</h4><table class="cmp"><tr><th></th><th>#</th><th>step</th><th>run</th><th>${CRIT[CMP.crit][0]}</th><th>peak reserve<br>(% of peak ID)</th></tr>${arr.map(row).join("")}</table></div>`;
 Plotly.purge("forest");
 const F=document.getElementById("forest");
 F.innerHTML=items.length?per.filter(p=>p.best.length).map(p=>`<div style="padding:4px 10px 10px"><h3 style="margin:8px 0 2px;color:${stepCol[MM(p.d)]}">${LBL(p.d)}</h3>
   <div style="display:flex;gap:16px;flex-wrap:wrap">${tab("best",p.best)}${tab("worst",p.worst)}</div></div>`).join(""):`<div class="note" style="padding:10px">no runs have this value at the ${J}${CMP.crit==="_emg"?" (EMG error: CEINMS only)":""}</div>`;
 document.getElementById("crit").onchange=e=>{CMP.crit=e.target.value;CMP.sel=null;saveView();draw();};
 document.getElementById("ncmp").onchange=e=>{CMP.n=+e.target.value;CMP.sel=null;saveView();draw();};
 document.getElementById("clr").onclick=()=>{CMP.sel=[" "];saveView();draw();};
 document.querySelectorAll(".stp").forEach(c=>c.onchange=()=>{CMP.steps=[...document.querySelectorAll(".stp")].filter(x=>x.checked).map(x=>x.value);CMP.sel=null;saveView();draw();});
 F.querySelectorAll("input[data-id]").forEach(c=>c.onchange=()=>{const id=c.dataset.id;CMP.sel=CMP.sel.filter(z=>z!==id&&z!==" ");if(c.checked)CMP.sel.push(id);saveView();drawCompare();});
 // curves of the ticked runs
 const x=[...Array(101).keys()], U=d0.units, pick=CMP.sel.map(id=>items.find(z=>z.id===id)).filter(Boolean);
 const tr=[]; const mi=J===d0.ij?mean(U.map(u=>d0.invivo[u])):null;
 if(mi)tr.push({x,y:mi,mode:"lines",line:{color:T.iv,dash:"dash",width:1.6},name:"in vivo"});
 const dashes=["solid","dot","dashdot","longdash"];
 pick.forEach((p,i)=>{const C=p.k==="SO"?((p.d.so||{})[J]||{}):(((p.d.curves[J]||{})[p.k])||{});const m=mean(p.d.units.map(u=>C[u]));if(!m)return;
  tr.push({x,y:m,mode:"lines",line:{color:p.k==="SO"?"#ff4d5a":(stepCol[MM(p.d)]||T.run),width:2.4,dash:dashes[Math.floor(i/1)%dashes.length]},
   name:`${p.k==="SO"?"SO":LBL(p.d)}: ${itemName(p.d,p.k)} (${fmt(p.v)})`});});
 Plotly.react("curves",tr,themeLay({height:520,margin:{l:55,r:10,t:90,b:45},title:{text:"selected runs — "+J,font:{size:14},x:0.5,xanchor:"center",y:0.98,yanchor:"top"},
  xaxis:{gridcolor:T.grid,title:{text:"% of trial window",font:{size:11}}},yaxis:{gridcolor:T.grid,title:{text:J+" contact force (BW)",font:{size:11}},rangemode:"tozero"},
  legend:{font:{size:10},orientation:"h",x:0,xanchor:"left",y:1.02,yanchor:"bottom"}}),{displaylogo:false,responsive:true});
 drawContribMulti(pick);
 let h=`<b>selected runs</b> at the <b>${J}</b>, mean of the trials<table><tr><th>step</th><th>run</th>`+COLS.map(c=>`<th>${c[1]}</th>`).join("")+`<th>peak reserve (% of peak ID)</th><th>EMG error</th></tr>`;
 pick.forEach(p=>{const st=c=>cval(p.d,p.k,c);h+=`<tr><td>${p.k==="SO"?"SO":LBL(p.d)}</td><td>${itemName(p.d,p.k)}</td>`+COLS.map(c=>`<td>${fmt(c[0]==="perr"?(()=>{const v=p.d.units.map(u=>((((p.d.metrics[p.k]||{})[u])||{})[J]||{}).perr).filter(z=>z!=null);return v.length?v.reduce((a,b)=>a+b,0)/v.length:null;})():st(c[0]))}</td>`).join("")+`<td>${fmt(resPct(p.d,p.k))}</td><td>${fmt(st("_emg"))}</td></tr>`;});
 document.getElementById("info").innerHTML=h+"</table>";
 setTimeout(saveView,0);
}
function drawTrials(){
 [...tabs.children].forEach((b,i)=>b.classList.toggle("on",i===S));
 document.getElementById("mainview").style.display="none"; document.getElementById("trials").style.display="";
 const T=TH(), d0=DATA[0], U=d0.units; if(!J)J=d0.ij; if(!IT.unit||!U.includes(IT.unit))IT.unit=U[0];
 const jb=document.getElementById("joints"); jb.innerHTML="";
 d0.joints.forEach(j=>{const b=document.createElement("button");b.textContent=j;b.className=j===J?"on":"";b.onclick=()=>{J=j;draw();};jb.appendChild(b);});
 const stepCol={id:"#ff8c42",so:"#ff4d5a",ceinms:"#c77dff",mew:"#4e9bff",cmc:"#2ec4b6",moco:"#e6c229"};
 DATA.forEach(d=>{if(!IT.run[d.step]||!d.keys.includes(IT.run[d.step]))IT.run[d.step]="baseline";});
 const mom=CM.mode==="moment", dofs=[...new Set(DATA.flatMap(q=>Object.keys(q.mcontrib||{})))];
 if(!IT.step||!DATA.some(d=>d.step===IT.step))IT.step=DATA[0].step;
 const byM=IT.mode==="method", dM=DATA.find(d=>d.step===IT.step);
 document.getElementById("trhead").innerHTML=`<div style="padding:6px 10px">
  <span class="seg"><button data-v="trial" class="${byM?"":"on"}">same trial, every method</button><button data-v="method" class="${byM?"on":""}">same method, every trial</button></span> &nbsp;
  at the <b>${J}</b> &nbsp;
  ${byM?`method <select id="itm">${DATA.map(d=>`<option value="${d.step}" ${d.step===IT.step?"selected":""}>${LBL(d)}</option>`).join("")}</select>
   run <select id="itmr">${dM.keys.map(q=>`<option value="${q}" ${q===IT.run[dM.step]?"selected":""}>${itemName(dM,q)}</option>`).join("")}</select>`
  :`trial <select id="itu">${U.map(u=>`<option value="${u}" ${u===IT.unit?"selected":""}>${u}</option>`).join("")}</select>`} &nbsp;
  ${segHtml()}
  ${mom?`&nbsp; DoF <select id="itdof">${dofs.map(o=>`<option ${o===CM.dof?"selected":""}>${o}</option>`).join("")}</select>`:""}
  <div class="note">in vivo dashed, the trial's own SO red; the curves are per trial, the contributions the mean of the trials</div></div>`;
 const _u=document.getElementById("itu"); if(_u)_u.onchange=e=>{IT.unit=e.target.value;saveView();draw();};
 const _m=document.getElementById("itm"); if(_m)_m.onchange=e=>{IT.step=e.target.value;saveView();draw();};
 const _mr=document.getElementById("itmr"); if(_mr)_mr.onchange=e=>{IT.run[IT.step]=e.target.value;saveView();draw();};
 document.querySelectorAll("#trhead .seg button[data-v]").forEach(b=>b.onclick=()=>{IT.mode=b.dataset.v;saveView();draw();});
 document.querySelectorAll("#trhead .seg button[data-m]").forEach(b=>b.onclick=()=>{CM.mode=b.dataset.m;saveView();draw();});
 const dsel=document.getElementById("itdof"); if(dsel)dsel.onchange=e=>{CM.dof=e.target.value;saveView();draw();};
 const u=IT.unit, x=[...Array(101).keys()], iv=J===d0.ij?d0.invivo[u]:null;
 const soT=((DATA.find(d=>d.so&&d.so[J])||{}).so||{})[J]||{};
 // columns: (method, trial) pairs
 const colsDef=byM?U.map(uu=>({d:dM,u:uu})):DATA.map(d=>({d,u}));
 const curv=colsDef.map(c=>((((c.d.curves[J]||{})[IT.run[c.d.step]])||{})[c.u])||null);
 let hi=0; curv.concat(colsDef.map(c=>J===d0.ij?d0.invivo[c.u]:null),colsDef.map(c=>soT[c.u])).forEach(c=>{if(c)hi=Math.max(hi,...c);});
 const cols=document.getElementById("trcols"); cols.innerHTML=""; cols.style.gridTemplateColumns=`repeat(${colsDef.length},minmax(0,1fr))`;
 colsDef.forEach(({d,u},i)=>{ const iv=J===d0.ij?d0.invivo[u]:null;
  const col=document.createElement("div"); col.className="card"; col.style.minWidth="0"; cols.appendChild(col);
  const k=IT.run[d.step], m=((((d.metrics[k]||{})[u])||{})[J])||{};
  col.innerHTML=`<div style="padding:6px 8px">`+(byM?`<b style="color:${stepCol[MM(d)]};font-size:15px">${u.split("/").pop()}</b> <span class="note">${LBL(d)}: ${itemName(d,k)}</span>`
   :`<b style="color:${stepCol[MM(d)]};font-size:15px">${LBL(d)}</b> &nbsp;
   <select class="itr" data-s="${d.step}">${d.keys.map(q=>`<option value="${q}" ${q===k?"selected":""}>${itemName(d,q)}</option>`).join("")}</select>`)+`
   <table class="cmp" style="margin-top:6px"><tr><th>peak JCF</th><th>RMSE vs in vivo</th><th>peak error</th><th>peak reserve</th></tr>
   <tr><td>${fmt(m.peak)} BW</td><td>${fmt(m.rmse)} BW</td><td>${fmt(m.perr)} BW</td><td>${fmt(m.reserve)} N·m</td></tr></table></div>
   <div class="pl"></div><div class="ct"></div>`;
  const tr=[];if(iv)tr.push({x,y:iv,mode:"lines",line:{color:T.iv,dash:"dash",width:1.5},name:"in vivo"});
  if(soT[u])tr.push({x,y:soT[u],mode:"lines",line:{color:"#ff4d5a",width:1.2},name:"SO (trial's own)"});
  if(curv[i])tr.push({x,y:curv[i],mode:"lines",line:{color:stepCol[MM(d)],width:2.6},name:itemName(d,k)});
  Plotly.react(col.querySelector(".pl"),tr,themeLay({height:360,margin:{l:45,r:8,t:10,b:70},
   xaxis:{gridcolor:T.grid,title:{text:"% of trial window",font:{size:10}}},yaxis:{gridcolor:T.grid,range:[0,hi*1.08],title:{text:J+" contact force (BW)",font:{size:10}}},
   legend:{font:{size:10},orientation:"h",x:0,y:-0.25}}),{displaylogo:false,responsive:true,displayModeBar:false});
  const id="t"+i; NAMES[id]=itemName(d,k); COLK[id]=stepCol[MM(d)];
  const fake={contrib:{},mcontrib:{},idm:d.idm}; fake.contrib[J]={}; fake.mcontrib[CM.dof]={};
  const C=((d.contrib||{})[J]||{})[k]; if(C)fake.contrib[J][id]=C;
  const M=((d.mcontrib||{})[CM.dof]||{})[k]; if(M)fake.mcontrib[CM.dof][id]=M;
  fake.mstate={memg:(d.mstate||{}).memg}; Object.entries(d.mstate||{}).forEach(([q,o])=>{if(o[k])(fake.mstate[q]=fake.mstate[q]||{})[id]=o[k];});
  drawContrib(fake,[id],col.querySelector(".ct"),true);
 });
 cols.querySelectorAll(".itr").forEach(c=>c.onchange=()=>{IT.run[c.dataset.s]=c.value;saveView();draw();});
 setTimeout(saveView,0);
}
function drawContribMulti(pick){
 // one stacked plot per selected run, all on one scale (drawContrib's layout, runs from different steps)
 const fake={contrib:{},mcontrib:{},keys:[],idm:(pick[0]||{d:DATA[0]}).d.idm}; fake.contrib[J]={}; fake.mcontrib[CM.dof]={};
 const ks=pick.map((p,i)=>{const id="c"+i;const C=((p.d.contrib||{})[J]||{})[p.k];if(C)fake.contrib[J][id]=C;
  const M=((p.d.mcontrib||{})[CM.dof]||{})[p.k];if(M)fake.mcontrib[CM.dof][id]=M;
  fake.mstate=fake.mstate||{memg:(p.d.mstate||{}).memg}; Object.entries(p.d.mstate||{}).forEach(([q,o])=>{if(o[p.k])(fake.mstate[q]=fake.mstate[q]||{})[id]=o[p.k];});NAMES[id]=(p.k==="SO"?"SO":LBL(p.d))+": "+itemName(p.d,p.k);COLK[id]=p.k==="SO"?"#ff4d5a":keyCol(p.d,p.k);return id;});
 drawContrib(fake,ks);
}
const NAMES={}, COLK={};
const REDRAW=()=>{if(S>=DATA.length)draw();else show(cur||"ALL");};
// the curves panel's two menus (2026-12-08): what (analysis) and which (variable)
const SIGA=[["jcf","joint contact force (BW)"],["ik","joint angles (deg)"],["mom","joint moments: muscles (N·m)"],
 ["ma","moment arms (m)"],["mlfn","normalised fibre length"],["mact","activations"],["mfa","muscle force (BW)"]];
let SA="jcf", SV=null;
function sigVars(d,a){const ms=d.mstate||{};
 if(a==="jcf")return d.joints; if(a==="mom")return Object.keys(d.mcontrib||{});
 if(a==="ma")return Object.keys((ms.ma||{}).baseline||{}).sort();
 return Object.keys((ms[a]||{}).baseline||{}).sort();}
function sigMenus(d){const A=document.getElementById("sigA"),V=document.getElementById("sigV");if(!A)return;
 A.innerHTML=SIGA.filter(([a])=>sigVars(d,a).length).map(([a,l])=>`<option value="${a}"${a===SA?" selected":""}>${l}</option>`).join("");
 if(!sigVars(d,SA).length)SA="jcf"; const vs=sigVars(d,SA); if(SA==="jcf")SV=J; if(!vs.includes(SV))SV=vs.includes(d.ij)?d.ij:vs[0];
 V.innerHTML=vs.map(v=>`<option${v===SV?" selected":""}>${v}</option>`).join("");
 A.onchange=()=>{SA=A.value;SV=null;show(cur||"ALL");}; V.onchange=()=>{SV=V.value;if(SA==="jcf"){J=SV;draw();}else show(cur||"ALL");};}
// {key: {unit: curve}} of the chosen signal (unit-less signals are already trial means: one pseudo unit "_")
function sigCurves(d){if(SA==="jcf")return d.curves[J]||{};const o={};
 if(SA==="mom"){const M=(d.mcontrib||{})[SV]||{};Object.entries(M).forEach(([k,g])=>{const gs=Object.entries(g).filter(([n])=>n!=="Reserve_actuators").map(([,v])=>v);
  if(gs.length)o[k]={_:gs[0].map((_,i)=>gs.reduce((a,v)=>a+v[i],0))};});return o;}
 const S0=((d.mstate||{})[SA])||{};Object.entries(S0).forEach(([k,g])=>{if(g[SV])o[k]={_:g[SV]};});return o;}
function sigRef(d){if(SA==="mom"){const v=(d.idm||{})[SV];return v?{y:v,name:"inverse dynamics"}:null;}
 if(SA==="mact"){const v=(((d.mstate||{}).memg||{}).EMG||{})[SV];return v?{y:v,name:"EMG"}:null;}return null;}
function show(key){
 cur=key; setTimeout(saveView,0); const T=TH(), d=DATA[S], x=[...Array(101).keys()]; sigMenus(d);
 const C=sigCurves(d), U=SA==="jcf"?d.units:["_"];
 const SOc=(d.so||{})[J]||{}, avg=o=>mean(U.map(u=>(o||{})[u]));
 const group=key.startsWith("G|")?key.slice(2):null, all=key==="ALL";
 const sel=all?d.keys.slice():group?["baseline"].concat(d.keys.filter(k=>k.startsWith(group+"|"))):(key==="baseline"?["baseline"]:["baseline",key]);
 const tr=[], mi=(SA==="jcf"&&J===d.ij)?mean(d.units.map(u=>d.invivo[u])):null, ms=SA==="jcf"?avg(SOc):null;
 if(mi)tr.push({x,y:mi,mode:"lines",line:{color:T.iv,dash:"dash",width:1.6},name:"in vivo"});
 const rf=sigRef(d); if(rf)tr.push({x,y:rf.y,mode:"lines",line:{color:T.iv,dash:"dash",width:1.6},name:rf.name});
 if(ms)tr.push({x,y:ms,mode:"lines",line:{color:"#ff4d5a",width:key==="SO"?2.6:1.4},name:"SO (trial's own)"});
 const pal=["#6b9bff","#f2a93b","#46c37b","#c77dff","#2ec4d6","#ff7eb6","#b5b54a"];
 sel.forEach((k,i)=>{if(k==="SO")return;const m=avg(C[k]);if(!m)return;
  const nm=k==="baseline"?"baseline ("+(group?d.baseline[group]:"all at baseline")+")":k.replace("|"," = ");
  const f=k.split("|")[0];
  tr.push({x,y:m,mode:"lines",line:{color:keyCol(d,k),width:k==="baseline"?2.4:(all?1.4:2.4)},name:nm,
   legendgroup:all?f:undefined,legendgrouptitle:all&&k!=="baseline"&&d.keys.filter(x=>x.startsWith(f+"|"))[0]===k?{text:HEAD[f]||f,font:{size:10,color:TC[f]}}:undefined});});
 const title=all?"all runs":group?(HEAD[group]||group)+": every value":(key==="baseline"?"baseline":key==="SO"?"SO (trial's own)":key.replace("|"," = ")+" vs baseline");
 Plotly.react("curves",tr,themeLay({height:520,margin:{l:55,r:10,t:90,b:45},
  title:{text:title+" — "+(SA==="jcf"?J:SV),font:{size:14},x:0.5,xanchor:"center",y:0.98,yanchor:"top"},
  xaxis:{gridcolor:T.grid,title:{text:"% of trial window",font:{size:11}}},yaxis:{gridcolor:T.grid,title:{text:SA==="jcf"?J+" contact force (BW)":(SIGA.find(a=>a[0]===SA)||["",""])[1],font:{size:11}},rangemode:(SA==="jcf"||SA==="mact"||SA==="mfa")?"tozero":"normal"},
  legend:all?{font:{size:10},orientation:"v",x:1.01,xanchor:"left",y:1,groupclick:"toggleitem"}:{font:{size:11},orientation:"h",x:0,xanchor:"left",y:1.02,yanchor:"bottom"}}),{displaylogo:false,responsive:true});
 if(all)Plotly.relayout("curves",{"margin.r":190,height:Math.max(520,16*sel.length+120)});
 drawContrib(d, all?["baseline","SO"]:(key==="SO"?["baseline","SO"]:sel.concat(sel.includes("SO")?[]:["SO"])));
 const rowsT=group?sel:(key==="SO"?["baseline","SO"]:sel);
 let h=`<b>${title}</b> &nbsp; at the <b>${J}</b>, mean of the trials<table><tr><th>run</th>`+COLS.map(c=>`<th>${c[1]}</th>`).join("")+"</tr>";
 rowsT.forEach(k=>{const st=c=>{const v=U.map(u=>((((d.metrics[k]||{})[u])||{})[J]||{})[c]).filter(v=>v!=null);return v.length?v.reduce((a,b)=>a+b,0)/v.length:null;};
  h+=`<tr><td><span style="color:${keyCol(d,k)}">●</span> ${k==="baseline"?"baseline":k==="SO"?"SO (trial's own)":k.replace("|"," = ")}</td>`+COLS.map(c=>`<td>${fmt(st(c[0]))}</td>`).join("")+"</tr>";});
 document.getElementById("info").innerHTML=h+"</table>";
}
draw();
if(_v&&_v.y)setTimeout(()=>window.scrollTo(0,_v.y),300);
</script></body></html>
"""
