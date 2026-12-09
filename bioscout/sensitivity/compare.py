"""Compare existing iterations in one sensitivity figure (2026-12-07): no new simulations.

Project sensitivity .yaml, block ``compare:``::

    compare:
      baseline: gpkv4                       # the reference row
      iterations: [gpkv4_020c, gpkv4_mri, gpkv4_ceinms_so, ...]
      solver: {gpkv4_ceinms_so: ceinms}     # which JRA each iteration's row reads: so (default) | ceinms
      labels: {gpkv4_ceinms_so: "D CEINMS no EMG, calibrated"}     # optional row names

Every trial of ``trials:`` is read from each iteration: peak hip / knee / ankle contact force (BW) of the side
(session.yaml instrumented_side, default r) from joint_contact_forces/jra_<solver>.sto, the peak reserve in % of the
DoF's ID range (SO: its *_reserve columns; CEINMS: inverse dynamics minus the CEINMS muscle moments, i.e. what the
JRA's reserves had to add), and the change of each peak against the baseline iteration. -> figures/compare_sensitivity.png
(blue: absolute, red: change), results/compare_sensitivity_all.csv.
"""
import os

import numpy as np

JOINTS = ("hip", "knee", "ankle")
KNEE = ("knee", "tibial_plat_weld", "walker_knee", "Lerner_knee")
DOFS = {"hip": ("hip_flexion", "hip_adduction", "hip_rotation"), "knee": ("knee_angle",), "ankle": ("ankle_angle",)}


def _peak(jf, joint, side, mass):
    from bioscout.simulate.mew import jcf as _jcf
    for name in (KNEE if joint == "knee" else (joint,)):
        try:
            _t, f = _jcf.contact_force_magnitude(jf, f"{name}_{side}", mass)
            return float(np.max(f))
        except KeyError:
            continue
    return np.nan


def _reserve_pct(tdir, solver, side):
    """Peak |reserve| / range of the DoF's ID moment x 100, max over the leg DoFs of the side."""
    from bioscout.sensitivity.viewer import _sto
    idf = os.path.join(tdir, "external_biomechanics", "inverse_dynamics.sto")
    if not os.path.isfile(idf):
        return np.nan
    ic, I = _sto(idf)
    ti = I[:, ic.index("time")]
    out = []
    if solver == "so":
        f = next((os.path.join(tdir, "muscle_forces", "so", x) for x in ("StaticOptimization_force.sto", "SO_StaticOptimization_force.sto")
                  if os.path.isfile(os.path.join(tdir, "muscle_forces", "so", x))), None)
        if not f:
            return np.nan
        rc, R = _sto(f)
        for ds in DOFS.values():
            for q in ds:
                c, k = f"{q}_{side}_reserve", f"{q}_{side}_moment"
                if c in rc and k in ic:
                    out.append(100 * np.max(np.abs(R[:, rc.index(c)])) / max(np.ptp(I[:, ic.index(k)]), 1e-6))
    else:                                                        # CEINMS: ID minus its muscle moments (_MuscleMoments_<dof>.sto)
        for ds in DOFS.values():
            for q in ds:
                mf, k = os.path.join(tdir, "muscle_forces", "ceinms", f"_MuscleMoments_{q}_{side}.sto"), f"{q}_{side}_moment"
                if not (os.path.isfile(mf) and k in ic):
                    continue
                mc, M = _sto(mf)
                tm = M[:, mc.index("time")]
                mm = M[:, [j for j, c in enumerate(mc) if c != "time"]].sum(1)
                ok = (ti >= tm[0]) & (ti <= tm[-1])
                r = I[ok, ic.index(k)] - np.interp(ti[ok], tm, mm)
                out.append(100 * np.max(np.abs(r)) / max(np.ptp(I[:, ic.index(k)]), 1e-6))
    return float(max(out)) if out else np.nan


def run(project, setup, name, rows_of, log=print):
    """rows_of(iteration) -> [(session label, session dir, trial, trial dir)]. -> files written."""
    import pandas as pd
    from bioscout.setupfile import load
    from bioscout.simulate.mew.bioscout_adapter import read_session_yaml
    from bioscout.sensitivity.viewer import _session_mass
    from bioscout.stats import effects_report
    c = load(setup).get("compare") or {}
    base = str(c.get("baseline") or "")
    its = [base] + [str(x) for x in (c.get("iterations") or []) if str(x) != base]
    solver = {str(k): str(v).lower() for k, v in (c.get("solver") or {}).items()}
    labels = {str(k): str(v) for k, v in (c.get("labels") or {}).items()}
    if not base or len(its) < 2:
        raise ValueError(f"{setup}: compare: needs baseline: and iterations:")
    recs = []
    for it in its:
        sv = solver.get(it, "so")
        try:
            rows = rows_of(it)
        except Exception as e:                                   # noqa: BLE001
            log(f"[compare] {it}: {type(e).__name__}: {e} -- left out"); continue
        for ses, _sdir, tn, tdir in rows:
            jf = os.path.join(tdir, "joint_contact_forces", f"jra_{sv}.sto")
            if not os.path.isfile(jf):
                log(f"[compare] {it} {tn}: no jra_{sv}.sto -- left out"); continue
            y = read_session_yaml(tdir) or {}
            side = str(y.get("instrumented_side") or "r")[:1].lower()
            mass = y.get("body_mass") or _session_mass(tdir)
            r = {"unit": f"{ses}/{tn}", "trial": tn, "iteration": labels.get(it, it), "_it": it, "solver": sv,
                 "kind": "baseline" if it == base else "one_at_a_time"}
            for j in JOINTS:
                r[f"{j}_{side}_peak_BW"] = _peak(jf, j, side, mass)
            r["peak_reserve_pct"] = _reserve_pct(tdir, sv, side)
            recs.append(r)
    df = pd.DataFrame(recs)
    if df.empty or not (df["kind"] == "baseline").any():
        raise RuntimeError(f"compare: no results of the baseline iteration {base}")
    pk = [k for k in df.columns if k.endswith("_peak_BW")]
    b = df[df.kind == "baseline"].set_index("unit")
    for k in pk:
        j = k.split("_")[0]
        df[f"{j}_change_pct"] = [100 * (v / b.loc[u, k] - 1) if u in b.index and b.loc[u, k] else np.nan for u, v in zip(df.unit, df[k])]
    out = os.path.join(project, "results", name)
    res, fig = os.path.join(out, "results"), os.path.join(out, "figures")
    os.makedirs(res, exist_ok=True); os.makedirs(fig, exist_ok=True)
    p = os.path.join(res, "compare_sensitivity_all.csv"); df.to_csv(p, index=False)
    written = [p]
    written += effects_report(df, [k for k in df.columns if k.endswith("_change_pct")], ["iteration"], fig, csv_dir=res,
                              interactions=False, name="compare_sensitivity", groups="unit", units=True,
                              absolute=pk + ["peak_reserve_pct"],
                              title=f"{name}: iterations against {labels.get(base, base)}, {df['unit'].nunique()} trial(s)")
    log(f"[compare] {len(its)} iterations, {df['unit'].nunique()} trial(s) -> {fig}")
    return written
