"""MocoInverse in pure Python (2026-12-04): the whole trial solved at once, as OpenSim Moco's MocoInverse,
for pyosim iterations. NOT OpenSim Moco: rigid tendon (no fibre / tendon states), one activation time constant,
and the joint-reaction goal is the crossing-force proxy of mew (sum of the muscle forces crossing the joint).

Unknowns over the mesh points k = 0..N-1: activations a (N x M), excitations e (N x M), reserves r (N x C).

    min  w_E sum e^2 + w_EMG sum_EMG (a - a_EMG)^2 + sum (r / r_opt)^2 + w_J sum_k (F_cross,k / BW)^2
    s.t. R_k (G_k a_k + P_k) + r_k = M_ID,k                 (every coordinate, every mesh point)
         (a_{k+1} - a_k) / dt = (e_{k+1} - a_{k+1}) / tau     (activation dynamics, implicit Euler)
         0 <= a, e <= 1

Everything is linear in (a, e, r): one sparse bounded least squares (scipy lsq_linear), the equality
constraints as heavily weighted rows. Muscle geometry, force-length-velocity and EMG come from
bioscout.pyosim.ceinms.Problem (the same as pyosim CEINMS).
"""
import os

import numpy as np
from scipy import sparse
from scipy.optimize import lsq_linear

from .ceinms import Problem
from .io import write_mot

JOINTS = (("hip", ("hip_flexion", "hip_adduction", "hip_rotation")), ("knee", ("knee_angle",)),
          ("ankle", ("ankle_angle", "subtalar_angle")))


def run(model_path, coords_mot, id_sto, out_dir, emg_mot=None, emg_map=None, side="r", body_mass=None,
        w_effort=1.0, w_emg=0.0, w_jcf=0.0, jcf_joint="hip", reserve_leg=1.0, reserve_strong=1000.0,
        passive=False, mesh_interval=0.02, tau=0.03, hard=1e3, log=print):
    """-> (time, muscle names, forces, activations); writes moco_force.sto and moco_activation.sto."""
    pb = Problem(model_path, coords_mot, id_sto, emg_mot if w_emg > 0 else None, log=lambda *_: None,
                 emg_map=emg_map, passive=passive)
    t = pb.t
    tm = np.arange(t[0], t[-1] + 1e-9, mesh_interval) if mesh_interval and mesh_interval > 0 else t
    if tm[-1] < t[-1] - 1e-9:
        tm = np.append(tm, t[-1])
    ip = lambda A: np.stack([np.interp(tm, t, A[:, j]) for j in range(A.shape[1])], 1)        # noqa: E731
    G, P, Mid = ip(pb.G), ip(pb.P), ip(pb.M)
    R = np.stack([np.stack([np.interp(tm, t, pb.R[:, c, m]) for m in range(pb.R.shape[2])], 1)
                  for c in range(pb.R.shape[1])], 1)                                          # (N, C, M)
    aE = None
    if w_emg > 0 and pb.u_emg is not None:
        ae = pb.a_emg(-1.0)
        aE = np.stack([np.interp(tm, t, ae[:, m]) if np.isfinite(ae[0, m]) else np.full(len(tm), np.nan)
                       for m in range(ae.shape[1])], 1)
    N, C, M = R.shape
    ropt = np.array([reserve_leg if c.endswith(f"_{side}") else reserve_strong for c in pb.coords])
    na, ne = N * M, N * M
    nv = na + ne + N * C
    ia = lambda k, m: k * M + m                                  # noqa: E731
    ie = lambda k, m: na + k * M + m                             # noqa: E731
    ir = lambda k, c: na + ne + k * C + c                        # noqa: E731
    # two row sets: equality constraints (E x = d) and least-squares goals (|G x - g|^2)
    sets = {"eq": ([], [], [], [], [0]), "goal": ([], [], [], [], [0])}

    def _add(which, entries, b):
        rows, cols, vals, rhs, n = sets[which]
        for j, v in entries:
            rows.append(n[0]); cols.append(j); vals.append(v)
        rhs.append(b); n[0] += 1
    eq = lambda e, b: _add("eq", e, b)                           # noqa: E731
    add = lambda e, b: _add("goal", e, b)                        # noqa: E731

    # moments: R (G a + P) + r = M_ID  (scaled by the coordinate's moment range, then weighted hard)
    sc = 1.0 / np.maximum(np.ptp(Mid, axis=0), 1.0)
    for k in range(N):
        for c in range(C):
            w = sc[c]
            ent = [(ia(k, m), w * R[k, c, m] * G[k, m]) for m in range(M) if abs(R[k, c, m] * G[k, m]) > 1e-9]
            ent.append((ir(k, c), w * ropt[c]))                  # r = ropt * control
            eq(ent, w * (Mid[k, c] - R[k, c] @ P[k]))
    # activation dynamics (implicit Euler): a_{k+1} (1 + dt/tau) - a_k - (dt/tau) e_{k+1} = 0
    for k in range(N - 1):
        dt = tm[k + 1] - tm[k]; g = dt / tau
        for m in range(M):
            eq([(ia(k + 1, m), 1 + g), (ia(k, m), -1.0), (ie(k + 1, m), -g)], 0.0)
    # goals
    sE = np.sqrt(w_effort * mesh_interval)
    for k in range(N):
        for m in range(M):
            add([(ie(k, m), sE)], 0.0)
        for c in range(C):
            add([(ir(k, c), np.sqrt(mesh_interval))], 0.0)       # sum (r/ropt)^2 = sum control^2
    if aE is not None:
        sg = np.sqrt(w_emg * mesh_interval)
        for k in range(N):
            for m in range(M):
                if np.isfinite(aE[k, m]):
                    add([(ia(k, m), sg)], sg * aE[k, m])
    if w_jcf > 0:
        bw = (float(body_mass) * 9.80665) if body_mass else 700.0
        idx = [j for j, c in enumerate(pb.coords) if c.endswith(f"_{side}") and any(c.startswith(p) for n, ps in JOINTS
                                                                                  if n == jcf_joint for p in ps)]
        sj = np.sqrt(w_jcf * mesh_interval) / bw
        for k in range(N):
            cross = np.max(np.abs(R[k, idx, :]), axis=0) > 1e-3 if idx else np.zeros(M, bool)
            if cross.any():
                add([(ia(k, m), sj * G[k, m]) for m in np.where(cross)[0]], -sj * float(P[k, cross].sum()))
    mk = lambda w: sparse.csr_matrix((w[2], (w[0], w[1])), shape=(w[4][0], nv))   # noqa: E731
    E, Gg = mk(sets["eq"]), mk(sets["goal"])
    d, gg = np.asarray(sets["eq"][3]), np.asarray(sets["goal"][3])
    lo = np.concatenate([np.zeros(na + ne), np.full(N * C, -1e9)])
    hi = np.concatenate([np.ones(na + ne), np.full(N * C, 1e9)])
    log(f"[moco-py] {N} mesh points x {M} muscles x {C} coordinates: {nv} unknowns, {E.shape[0]} constraints, {Gg.shape[0]} goal rows")
    try:
        import osqp                                              # a QP solver: exact constraints, fast
        Pm = sparse.triu((Gg.T @ Gg) * 2 + sparse.eye(nv) * 1e-9, format="csc")
        q = -2 * (Gg.T @ gg)
        Am = sparse.vstack([E, sparse.eye(nv)], format="csc")
        qp = osqp.OSQP()
        qp.setup(Pm, q, Am, np.concatenate([d, lo]), np.concatenate([d, hi]), verbose=False, eps_abs=1e-5, eps_rel=1e-5,
                 max_iter=50000, polish=True, scaling=20)
        res = qp.solve()
        x = res.x
        log(f"[moco-py] OSQP: {res.info.status}, {res.info.iter} iterations")
    except ImportError:                                          # no osqp: weighted least squares (slower, approximate)
        A = sparse.vstack([E * hard, Gg], format="csr")
        sol = lsq_linear(A, np.concatenate([d * hard, gg]), bounds=(lo, hi), method="trf", lsmr_tol="auto", max_iter=10000)
        x = sol.x
        log("[moco-py] osqp not installed (pip install osqp): weighted least squares, the moments only approximately matched")
    a = x[:na].reshape(N, M); e = x[na:na + ne].reshape(N, M); u = x[na + ne:].reshape(N, C)
    F = a * G + P
    r = u * ropt
    resid = Mid - (np.einsum("ncm,nm->nc", R, F) + r)
    log(f"[moco-py] moments matched to {np.abs(resid).max():.3f} N m (max)")
    os.makedirs(out_dir, exist_ok=True)
    write_mot(os.path.join(out_dir, "moco_force.sto"), ["time"] + pb.names + [c + "_reserve" for c in pb.coords],
              np.column_stack([tm, F, r]), name="moco_force (pyosim)", degrees=False)
    write_mot(os.path.join(out_dir, "moco_activation.sto"), ["time"] + pb.names, np.column_stack([tm, a]),
              name="moco_activation (pyosim)", degrees=False)
    write_mot(os.path.join(out_dir, "moco_excitation.sto"), ["time"] + pb.names, np.column_stack([tm, e]),
              name="moco_excitation (pyosim)", degrees=False)
    return tm, pb.names, F, a
