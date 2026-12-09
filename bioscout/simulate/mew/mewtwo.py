"""mewtwo -- c3d to joint contact forces in one call, one process, one model (2026-12-07).

    python -m bioscout.simulate.mew.mewtwo <trial.c3d> --model <scaled.osim> --out <folder>
           [--tasks IK_task_set.xml] [--markerset markers.xml] [--actuators actuators_so.xml] [--time 0.07 1.16]
    python -m bioscout.simulate.mew.mewtwo <markers.trc> --grf grf.mot [--grf-xml GRF.xml] --model ... --out ...

    from bioscout.simulate.mew import mewtwo
    r = mewtwo.run("Walking_03.c3d", "scaled.osim", "out/", tasks="IK_task_set.xml", actuators="actuators_so.xml")
    r["jcf"]["hip_r"]          # |F| per frame, N         r["seconds"]  # time per stage

The pyosim engine end to end (no OpenSim, CLAUDE.md): markers and force plates straight from the c3d, inverse
kinematics, inverse dynamics, static optimisation, joint reaction. What one pass saves over the four separate steps:

* the muscle paths (wrap surfaces included) are followed ONCE per frame. Their pulls on the bodies give the joint
  reaction, and, through the bodies' Jacobians (virtual work), the moment arms static optimisation needs:
  r_k = sum_bodies Jv_k . d + Jw_k . (P - C) x d for a unit tension. The separate SO step instead re-evaluates every
  path at 2 perturbed poses per coordinate (~35 path evaluations per frame), which is most of its time.
* nothing is re-read or re-filtered between steps, and the model is parsed once.

The files of each step are still written (joint_angles.mot, grf.mot, GRF.xml, inverse_dynamics.sto,
SO_StaticOptimization_*.sto, jra_so.sto), named as the pyosim steps name them.

c3d conventions: markers in mm, lab Z up -> OpenSim (x, z, -y), metres. Force plates TYPE 2 (Fx Fy Fz Mx My Mz in the
plate's own frame, from its CORNERS): centre of pressure and free moment per plate, zero below ``threshold`` N.
Analog samples are averaged over each marker frame.
"""
import os
import time

import numpy as np

LAB2OSIM = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])     # lab (x, y, z up) -> OpenSim (x, y up, z)


# ------------------------------------------------------------------ c3d
def read_c3d(path, threshold=10.0):
    """-> dict(t (n,), markers {name: (n, 3) m, OpenSim axes}, plates [dict(F, P, T) each (n, 3), N / m / N m])."""
    import warnings
    import c3d
    with open(path, "rb") as fh, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            r = c3d.Reader(fh)
        except AssertionError:                                   # c3d >= 0.6 refuses a header / POINT:SCALE mismatch
            c3d.Reader._check_metadata = lambda self: None
            fh.seek(0); r = c3d.Reader(fh)
        labels = [str(l).strip().split(":")[-1] for l in r.point_labels]   # Vicon "Athlete_3:RASI" / "Bar:BL" -> "RASI" / "BL"
        pts, ana = [], []
        for _i, p, a in r.read_frames():
            pts.append(p[:, :5].copy()); ana.append(np.asarray(a).mean(axis=-1) if np.ndim(a) == 2 else np.asarray(a))
        rate = float(r.point_rate)
        unit = (r.get("POINT:UNITS").string_value if r.get("POINT:UNITS") else "mm").strip().lower()
        fp = r.get("FORCE_PLATFORM")
        plates_def = None
        if fp is not None and fp.get("USED") is not None and int(fp.get("USED").int16_value) > 0:
            aunits = [u.strip().lower() for u in r.get("ANALOG:UNITS").string_array] if r.get("ANALOG:UNITS") else []
            plates_def = (np.atleast_1d(fp.get("TYPE").int16_array), np.asarray(fp.get("CORNERS").float_array, float),
                          np.asarray(fp.get("ORIGIN").float_array, float), np.asarray(fp.get("CHANNEL").int16_array), aunits)
    P = np.stack(pts); A = np.stack(ana) if ana else np.zeros((len(P), 0))
    sc = {"mm": 1e-3, "cm": 1e-2, "m": 1.0}.get(unit, 1e-3)
    t = np.arange(len(P)) / rate
    markers = {}
    for k, n in enumerate(labels):
        if not n or n.startswith("*"):
            continue
        X = P[:, k, :3] * sc
        X[(P[:, k, 3] < 0) | ~np.isfinite(X).all(1) | (np.abs(P[:, k, :3]).sum(1) == 0)] = np.nan   # occluded
        markers[n] = X @ LAB2OSIM.T
    plates = []
    if plates_def:
        types, corners, origins, chans, aunits = plates_def
        for i in range(len(types)):
            if int(types[i]) != 2:
                raise NotImplementedError(f"force plate {i + 1} is TYPE {int(types[i])}; mewtwo reads TYPE 2 plates")
            ch = chans[i] - 1
            mom_sc = 1e-3 if (aunits and "mm" in aunits[ch[3]]) else 1.0
            F, M = A[:, ch[:3]], A[:, ch[3:]] * mom_sc
            c = corners[i] * sc                                   # corners 1..4: +x+y, -x+y, -x-y, +x-y of the plate
            ex = c[0] - c[1]; ex /= np.linalg.norm(ex)
            ey = c[0] - c[3]; ey /= np.linalg.norm(ey)
            Rp = np.column_stack([ex, ey, np.cross(ex, ey)])
            o = origins[i] * sc                                   # sensor origin below the surface (plate frame)
            on = np.abs(F[:, 2]) > threshold
            fz = np.where(on, F[:, 2], 1.0)
            x = -(M[:, 1] + o[2] * F[:, 0]) / fz + o[0]          # with ORIGIN (a, b, c); not verified for c != 0
            y = (M[:, 0] - o[2] * F[:, 1]) / fz + o[1]
            tz = M[:, 2] - x * F[:, 1] + y * F[:, 0]
            cop = c.mean(0) + np.outer(x, ex) + np.outer(y, ey)
            Fo = (F @ Rp.T) @ LAB2OSIM.T; Po = cop @ LAB2OSIM.T
            To = np.column_stack([np.zeros(len(t)), tz, np.zeros(len(t))])       # free moment about the vertical
            for v in (Fo, Po, To):
                v[~on] = 0.0
            plates.append(dict(F=Fo, P=Po, T=To))
    return dict(t=t, markers=markers, plates=plates, rate=rate)


def _write_grf(path, t, plates):
    from bioscout.pyosim.io import write_mot
    cols, data = ["time"], [t]
    for k, p in enumerate(plates, 1):
        for pre, v in ((f"ground_force_{k}_v", p["F"]), (f"ground_force_{k}_p", p["P"]), (f"ground_torque_{k}_", p["T"])):
            for a, ax in enumerate("xyz"):
                cols.append(pre + ax); data.append(v[:, a])
    write_mot(path, cols, np.column_stack(data), name="grf", degrees=False)


# ------------------------------------------------------------------ the pass
def moment_arms_from_pulls(st, model, names_c, muscles):
    """(n, len(names_c), len(muscles)) moment arms from the unit-tension pulls of jra._prepare (virtual work)."""
    from bioscout.pyosim import id as idt
    from bioscout.pyosim.model import Kinematics
    names = list(model.bodies)
    Jv, Jw = idt._jacobians_all(model, st["Q"], names, Kinematics(model, []))       # (n, nc, nb, 3)
    ci = [model.coord_order.index(c) for c in names_c]
    C = st["C"]
    R = np.zeros((st["n"], len(ci), len(muscles)))
    for m, name in enumerate(muscles):
        for b, D, M in st["mpull"].get(name, ()):
            R[:, :, m] += (np.einsum("nki,ni->nk", Jv[:, ci, b], D)
                           + np.einsum("nki,ni->nk", Jw[:, ci, b], M - np.cross(C[:, b], D)))
    return R


def run(c3d_path, model_path, out_dir, tasks=None, markerset=None, actuators=None, t_range=None, cutoff=6.0,
        threshold=10.0, strength=1.0, log=print, grf_mot=None, grf_xml=None, contributions=True, emg=None, emg_weight=0.0):
    """c3d -> joint contact forces. -> dict(t, coords, moments, muscle forces, activations, jcf {joint: |F| N}, seconds).

    A session without the c3d (OrthoLoad: marker_experimental.trc + grf.mot + GRF.xml): give the .trc as ``c3d_path``
    and the trial's ``grf_mot`` (+ ``grf_xml``; without it the plates are assigned to the feet from the solved pose).
    contributions: also write jra_so_contrib.sto (each muscle group's share of the hip / knee / ankle contact force,
    as pyosim's joint reaction writes it) from the same pulls; its time is the ``contrib`` stage."""
    from bioscout.pyosim import ik, id as idt, so, jra
    from bioscout.pyosim.io import write_mot, read_sto
    from bioscout.pyosim.model import Model
    from bioscout.pyosim.muscles import Paths
    os.makedirs(out_dir, exist_ok=True)
    sec, t0 = {}, time.perf_counter()

    def lap(k):
        nonlocal t0
        sec[k] = round(time.perf_counter() - t0, 3); t0 = time.perf_counter()
    quiet = lambda *a, **k: None                                  # noqa: E731

    # 1. data and model, once
    if str(c3d_path).lower().endswith(".trc"):                    # markers already exported; the forces come as grf.mot
        from bioscout.pyosim.io import read_trc
        tt, mk, _rate = read_trc(c3d_path)
        d = dict(t=tt, markers=mk, plates=[])
        if grf_xml and not grf_mot:
            raise ValueError("mewtwo: grf_xml needs the grf_mot it describes")
    else:
        d = read_c3d(c3d_path, threshold)
        grf_xml = None
        grf_mot = os.path.join(out_dir, "grf.mot")
        if d["plates"]:
            _write_grf(grf_mot, d["t"], d["plates"])
        else:
            grf_mot = None
    model = Model(model_path)
    if markerset:
        model.load_markerset(markerset)
    lap("read")

    # 2. inverse kinematics
    mw, ct = ik.read_tasks(tasks) if tasks else ({}, {})
    t, qs, errs, _used, _per = ik.solve(model, d["t"], d["markers"], mw, ct, t_range, quiet)
    rot = {n for n, c in model.coords.items() if not c.translational and c.coupled is None}
    ik_mot = os.path.join(out_dir, "joint_angles.mot")
    write_mot(ik_mot, ["time"] + model.coord_order,
              np.array([[ti] + [np.degrees(q[n]) if n in rot else q[n] for n in model.coord_order] for ti, q in zip(t, qs)]))
    lap("ik")

    # 3. inverse dynamics (plates -> feet from the solved pose)
    if grf_mot and not grf_xml:
        grf_xml = os.path.join(out_dir, "GRF.xml")
        idt.make_grf_xml(model, grf_mot, ik_mot, grf_xml, log=quiet)
    id_sto = os.path.join(out_dir, "inverse_dynamics.sto")
    _t, id_cols, M = idt.run(model, ik_mot, grf_xml, id_sto, loads_mot=grf_mot if grf_xml else None, cutoff=cutoff,
                             log=quiet, body_positions=False)
    lap("id")

    # 4. the muscle paths, once: unit-tension pulls on every body (what the joint reaction applies)
    paths = Paths(model, model.path)
    mnames = [m["name"] for m in paths.mus]
    unit = os.path.join(out_dir, "_unit_forces.sto")
    write_mot(unit, ["time"] + mnames, np.column_stack([t, np.ones((len(t), len(mnames)))]), name="unit", degrees=False)
    st = jra._prepare(model, ik_mot, unit, grf_xml, grf_mot if grf_xml else None, cutoff=cutoff, log=quiet)
    os.remove(unit)
    lap("paths")

    # 5. static optimisation on the moment arms those pulls give
    names_c = [c for c in model.free if not model.coords[c].locked]
    R = moment_arms_from_pulls(st, model, names_c, mnames)
    L = paths.lengths(st["Q"])                                    # musculotendon lengths (fibre length, force-length)

    class _Geometry:                                              # so.run asks its Paths for (lengths, moment arms)
        def __init__(self, *_a):
            self.mus = paths.mus

        def moment_arms(self, Q, coords):
            if len(Q) != len(L) or list(coords) != names_c:
                raise RuntimeError("mewtwo: static optimisation asked for other frames / coordinates than prepared")
            return L, R
    real = so.Paths
    so.Paths = _Geometry
    try:
        ts, _mn, forces, acts = so.run(model, ik_mot, id_sto, out_dir, actuators=actuators, cutoff=cutoff, log=quiet,
                                       prefix="SO", strength=strength, emg=emg, emg_weight=emg_weight)   # emg: EMG-assisted SO
    finally:
        so.Paths = real
    lap("so")

    # 5b. muscle contributions to the joint moments (force x moment arm), as OpenSim's _MuscleMoments_<dof>.sto (3.3.20)
    for j, c in enumerate(names_c):
        if not c.startswith(("hip_", "knee_", "ankle_", "subtalar_", "med_cond", "lat_cond")): continue
        mk = [k for k in range(len(mnames)) if np.abs(R[:, j, k]).max() > 1e-4]
        if mk:
            write_mot(os.path.join(out_dir, f"_MuscleMoments_{c}.sto"), ["time"] + [mnames[k] for k in mk],
                      np.column_stack([ts] + [forces[:, k] * R[:, j, k] for k in mk]), name="Muscle moments", degrees=False)

    # 6. joint reaction: the same pulls x the solved forces, reserves from SO
    fc, fd, _ = read_sto(os.path.join(out_dir, "SO_StaticOptimization_force.sto"))
    for k, name in enumerate(mnames):
        if name in st["mpull"] and name not in st.get("ligaments", ()):
            f = forces[:, k][:, None]
            st["mpull"][name] = [(b, f * D, f * Mo) for b, D, Mo in st["mpull"][name]]
    st["reserve"] = {c[:-len("_reserve")]: fd[:, k] for k, c in enumerate(fc) if c.endswith("_reserve")}
    cols, data, Fs = jra._joint_table(st, *jra._with_muscles(st, None))
    write_mot(os.path.join(out_dir, "jra_so.sto"), cols, data, name="Joint Reaction Loads", degrees=False)
    lap("jra")

    # 7. who makes the contact force: the same pulls, grouped (pyosim.jra's contribution file)
    if contributions:
        mforce = {m: [(b, F) for b, F, _ in parts] for m, parts in st["mpull"].items()}
        jra._contributions(st["model"], st["bidx"], Fs, mforce, st["t"], os.path.join(out_dir, "jra_so_contrib.sto"), quiet)
        lap("contrib")

    jcf = {}
    for j in model.joints:
        k = [i for i, c in enumerate(cols) if c.startswith(j.name + "_on_") and c[-3:] in ("_fx", "_fy", "_fz")]
        if len(k) == 3:
            jcf[j.name] = np.linalg.norm(data[:, k], axis=1)
    sec["total"] = round(sum(sec.values()), 3)
    log(f"[mewtwo] {os.path.basename(c3d_path)}: {len(t)} frames, {len(mnames)} muscles; " + ", ".join(f"{k} {v:.2f} s" for k, v in sec.items()))
    return dict(t=ts, coords=model.coord_order, q=qs, id_columns=id_cols, moments=M, muscles=mnames, forces=forces,
                activations=acts, jcf=jcf, seconds=sec, out_dir=out_dir, ik_rms=float(np.mean(errs[:, 0])))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m bioscout.simulate.mew.mewtwo", description="c3d -> joint contact forces (pyosim, one pass)")
    ap.add_argument("c3d", help="the trial's .c3d, or its marker .trc (then --grf, and --grf-xml if there is one)")
    ap.add_argument("--model", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--grf", help="grf.mot of a .trc trial"); ap.add_argument("--grf-xml", help="its ExternalLoads xml")
    ap.add_argument("--tasks"); ap.add_argument("--markerset"); ap.add_argument("--actuators")
    ap.add_argument("--time", nargs=2, type=float, metavar=("T0", "T1"))
    ap.add_argument("--mass", type=float, help="body mass (kg): peaks are printed in body weights")
    a = ap.parse_args(argv)
    r = run(a.c3d, a.model, a.out, tasks=a.tasks, markerset=a.markerset, actuators=a.actuators, t_range=tuple(a.time) if a.time else None,
            grf_mot=a.grf, grf_xml=a.grf_xml)
    bw = a.mass * 9.80665 if a.mass else None
    for j, f in r["jcf"].items():
        if j.startswith(("hip", "knee", "walker_knee", "ankle", "tibial_plat")):
            print(f"  {j:<24} peak {f.max() / bw:6.2f} BW" if bw else f"  {j:<24} peak {f.max():8.0f} N")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
