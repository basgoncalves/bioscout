"""Joint reaction analysis in pure Python -- what OpenSim's JointReaction
analysis writes (Analyse_JRA_ReactionLoads.sto): for every joint, the force
and moment the joint applies to its CHILD body, expressed in the child body,
about the joint centre.

For the subtree S below a joint (its child body and everything further out):

    F_joint = sum_S m (a - g)              - F_external(S) - F_muscles(S)
    M_joint = sum_S (I alpha + w x I w + (c - P) x m (a - g))
              - sum (r - P) x F_external/muscles - T_external

with the muscle forces from static optimisation applied at the path points
along the straight segments of each path. Where a path wraps over a cylinder
or sphere, the two neighbouring path points are pulled toward the tangent
points instead of toward each other, and the wrap object's body takes the
tension at both tangent points (the frictionless contact force), as OpenSim's
GeometryPath does. Coordinate
actuators (reserves) act along the joint's own axes, not as reactions, so they
are left out, as OpenSim's reactions do.
"""
import os
import numpy as np
from .model import Model, Kinematics
from .muscles import read_muscles, read_ligaments, ligament_tension, force_nodes, Paths
from .io import read_sto, write_mot
from . import id as idtool


def _prepare(model_path, coords_mot, forces_sto, loads_xml, loads_mot=None, cutoff=6.0, log=print, wrapping=True):
    """Everything that does not depend on which muscles pull: kinematics, every body's inertial
    and gravity wrench, the external loads, and each muscle's force on each body it attaches to."""
    model = model_path if isinstance(model_path, Model) else Model(model_path)
    osim = model_path if isinstance(model_path, str) else model.path
    fc, fd, _ = read_sto(forces_sto)
    tf = fd[:, fc.index("time")]
    t, Q = idtool.read_coords(model, coords_mot)
    Q = idtool._lowpass(Q, t, cutoff)
    m = (t >= tf[0] - 1e-9) & (t <= tf[-1] + 1e-9)
    t, Q = t[m], Q[m]
    n = len(t)
    if n < 3:
        raise ValueError("the muscle forces and the joint angles do not overlap in time")
    mus = [mu for mu in read_muscles(osim) if mu["name"] in fc]
    log(f"[jra] {n} frames, {len(mus)} muscles with forces, {len(model.joints)} joints")
    # OpenSim Ligaments (2026-11-27): passive path forces of the model, applied like a muscle's tension.
    # Their tension is computed from the pose (as OpenSim's JointReaction does) -- a forces-file column
    # with the ligament's name is NOT used, the same rule as run_jra's _forces_without_ligaments.
    ligs = read_ligaments(osim)

    kin = Kinematics(model, [])
    names, C, R = idtool._body_state(model, Q, t, kin)
    bidx = {b: k for k, b in enumerate(names)}
    nb = len(names)
    mass = np.array([model.bodies[b]["mass"] for b in names])
    Iloc = np.zeros((nb, 3, 3))
    for k, b in enumerate(names):
        xx, yy, zz, xy, xz, yz = model.bodies[b]["inertia"]
        Iloc[k] = [[xx, xy, xz], [xy, yy, yz], [xz, yz, zz]]
    g = np.asarray(model.gravity)
    V = np.gradient(C, t, axis=0); A = np.gradient(V, t, axis=0)
    Rd = np.gradient(R, t, axis=0)
    S = np.einsum("nbij,nbkj->nbik", Rd, R)
    W = np.stack([S[..., 2, 1] - S[..., 1, 2], S[..., 0, 2] - S[..., 2, 0], S[..., 1, 0] - S[..., 0, 1]], -1) / 2
    AL = np.gradient(W, t, axis=0)
    Ig = np.einsum("nbij,bjk,nblk->nbil", R, Iloc, R)

    # every body's own wrench, about the ground origin: inertial - gravity - applied
    Fm = mass[None, :, None] * (A - g)                                      # (n, nb, 3)
    Mm = np.einsum("nbij,nbj->nbi", Ig, AL) + np.cross(W, np.einsum("nbij,nbj->nbi", Ig, W)) + np.cross(C, Fm)

    def apply(b, F, P, T=None):                                             # an applied force at P (ground)
        Fm[:, b] -= F; Mm[:, b] -= np.cross(P, F) + (0 if T is None else T)

    if loads_xml:
        datafile, forces = idtool.read_external_loads(loads_xml, loads_mot)
        if not os.path.isabs(datafile) and not os.path.isfile(datafile):
            datafile = os.path.join(os.path.dirname(loads_xml), datafile)
        cols, data, _ = read_sto(datafile)
        ts = data[:, cols.index("time")]
        for f in forces:
            if f["body"] not in bidx:
                continue
            F = idtool._xyz(cols, data, f["fid"], ts, t); P = idtool._xyz(cols, data, f["pid"], ts, t); T = idtool._xyz(cols, data, f["tid"], ts, t)
            if f["force_in"] != "ground":
                Rb = R[:, bidx[f["force_in"]]]; F = np.einsum("nij,nj->ni", Rb, F); T = np.einsum("nij,nj->ni", Rb, T)
            if f["point_in"] != "ground":
                k = bidx[f["point_in"]]; org = C[:, k] - R[:, k] @ model.bodies[f["point_in"]]["com"]
                P = org + np.einsum("nij,nj->ni", R[:, k], P)
            apply(bidx[f["body"]], F, P, T)

    TB = kin.bodies(Q)
    lforce = {}
    if ligs:
        P = Paths.__new__(Paths); P.m, P.mus, P.kin, P.names = model, ligs, kin, [x["name"] for x in ligs]
        Ls = P.lengths(Q)
        for k, lg in enumerate(ligs):
            lforce[lg["name"]] = ligament_tension(lg, Ls[:, k])
        log(f"[jra] {len(ligs)} ligaments, peak tension {max(v.max() for v in lforce.values()):.0f} N")
    mpull = {}                                    # muscle -> [(body, force on it (n,3), its moment about ground (n,3))]
    gpt = lambda b, loc: TB[b][1] + (TB[b][0] @ loc)
    nwrapped = 0
    for mu in mus + ligs:
        Fmag = lforce[mu["name"]] if mu["name"] in lforce else np.interp(t, tf, fd[:, fc.index(mu["name"])])
        X = [np.broadcast_to(gpt(b, loc), (n, 3)) for b, loc in mu["pts"]]
        if mu["wraps"] and wrapping:
            # the wrapped path, pose by pose: every node is pulled along its straight neighbours only
            wb = [(np.broadcast_to(TB[w["body"]][0], (n, 3, 3)), np.broadcast_to(TB[w["body"]][1], (n, 3))) for w in mu["wraps"]]
            acc = {}                                                            # body -> [force dir sum, moment arm sum]
            for f in range(n):
                frames = [(lambda x, Rb=Rb[f], pb=pb[f], w=w: w["R"].T @ (Rb.T @ (x - pb) - w["t"]),
                           lambda x, Rb=Rb[f], pb=pb[f], w=w: pb + Rb @ (w["t"] + w["R"] @ x))
                          for (Rb, pb), w in zip(wb, mu["wraps"])]
                nodes = force_nodes(mu, [x[f] for x in X], frames)
                for i, (P, b, _arc) in enumerate(nodes):
                    if b not in bidx:
                        continue
                    d = np.zeros(3)
                    if i + 1 < len(nodes) and not _arc:                         # straight to the next node
                        u = nodes[i + 1][0] - P; d += u / max(np.linalg.norm(u), 1e-9)
                    if i > 0 and not nodes[i - 1][2]:                           # straight from the previous node
                        u = nodes[i - 1][0] - P; d += u / max(np.linalg.norm(u), 1e-9)
                    a = acc.setdefault(bidx[b], [np.zeros((n, 3)), np.zeros((n, 3))])
                    a[0][f] += d; a[1][f] += np.cross(P, d)
            nwrapped += 1
            for b, (D, M) in acc.items():
                mpull.setdefault(mu["name"], []).append((b, Fmag[:, None] * D, Fmag[:, None] * M))
            continue
        U = [X[i + 1] - X[i] for i in range(len(X) - 1)]
        U = [u / np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-9) for u in U]
        for i, (b, _) in enumerate(mu["pts"]):
            if b not in bidx:
                continue
            d = (U[i] if i < len(U) else 0) - (U[i - 1] if i > 0 else 0)       # tension pulls toward both neighbours
            F = Fmag[:, None] * d
            mpull.setdefault(mu["name"], []).append((bidx[b], F, np.cross(X[i], F)))
    if nwrapped:
        log(f"[jra] {nwrapped} muscles follow their wrap objects")
    return dict(model=model, t=t, n=n, bidx=bidx, TB=TB, Fm=Fm, Mm=Mm, mpull=mpull, ligaments=set(lforce))


#: run_subsets tag whose set is computed with the model's Ligaments switched off (the ligament split)
NO_LIGAMENTS = "__no_ligaments__"


def _with_muscles(st, keep, ligaments=True):
    """Body wrenches with only the muscles in `keep` pulling (None = all). The model's Ligaments
    always pull (they are passive, like in every OpenSim JointReaction run) unless ligaments=False."""
    Fm, Mm = st["Fm"].copy(), st["Mm"].copy()
    ligs = st.get("ligaments", set())
    for name, parts in st["mpull"].items():
        if name in ligs:
            if not ligaments:
                continue
        elif keep is not None and name not in keep:
            continue
        for b, F, M in parts:
            Fm[:, b] -= F; Mm[:, b] -= M
    return Fm, Mm


def _joint_table(st, Fm, Mm):
    """Subtree sums -> every joint's reaction on its child, in the child: (cols, data, Fs)."""
    model, bidx, TB, n, t = st["model"], st["bidx"], st["TB"], st["n"], st["t"]
    Fs, Ms = Fm.copy(), Mm.copy()
    for j in reversed(model.joints):                                        # leaves first
        c, p = bidx.get(model._body_of(j.child)), bidx.get(model._body_of(j.parent))
        if c is not None and p is not None:
            Fs[:, p] += Fs[:, c]; Ms[:, p] += Ms[:, c]
    cols, out = ["time"], [t]
    for j in model.joints:
        cb = model._body_of(j.child); c = bidx[cb]
        Rc, oc = TB[cb]
        Rc = np.broadcast_to(Rc, (n, 3, 3))
        loc = (j.child.p if j.child.name != cb else np.zeros(3))
        P = oc + np.einsum("nij,j->ni", Rc, loc)
        F = Fs[:, c]; M = Ms[:, c] - np.cross(P, F)
        Fc = np.einsum("nji,nj->ni", Rc, F); Mc = np.einsum("nji,nj->ni", Rc, M)
        base = f"{j.name}_on_{cb}_in_{cb}"
        for lab, v in (("f", Fc), ("m", Mc)):
            for a, ax in enumerate("xyz"):
                cols.append(f"{base}_{lab}{ax}"); out.append(v[:, a])
        for a, ax in enumerate("xyz"):
            cols.append(f"{base}_p{ax}"); out.append(np.full(n, loc[a]))
    return cols, np.column_stack(out), Fs


def run(model_path, coords_mot, forces_sto, loads_xml, out_sto, loads_mot=None, cutoff=6.0, log=print, wrapping=True):
    """wrapping=False: straight lines between path points (the wrap objects ignored), as before 2026-11-26."""
    st = _prepare(model_path, coords_mot, forces_sto, loads_xml, loads_mot, cutoff, log, wrapping)
    cols, data, Fs = _joint_table(st, *_with_muscles(st, None))
    write_mot(out_sto, cols, data, name="Joint Reaction Loads", degrees=False)
    try:
        mforce = {m: [(b, F) for b, F, _ in parts] for m, parts in st["mpull"].items()}
        _contributions(st["model"], st["bidx"], Fs, mforce, st["t"], out_sto.replace(".sto", "_contrib.sto"), log)
    except Exception as e:                                   # the figure is optional
        log(f"[jra] contributions not written: {e}")
    log(f"[jra] wrote {os.path.basename(out_sto)}")
    return st["t"], cols


def run_subsets(model_path, coords_mot, forces_sto, loads_xml, subsets, loads_mot=None, cutoff=6.0, log=print, wrapping=True):
    """The joint reaction loads with only some muscles pulling, for many muscle sets at once:
    {tag: set of muscle names} -> {tag: (cols, data)}, each exactly what run() would write with
    the other muscles' forces set to zero. The loads are linear in the muscle forces, so the
    kinematics, inertia and external loads are computed once and each set only adds its muscles."""
    st = _prepare(model_path, coords_mot, forces_sto, loads_xml, loads_mot, cutoff, log, wrapping)
    out = {}
    for tag, keep in subsets.items():
        lig = not str(tag).startswith(NO_LIGAMENTS)
        cols, data, _ = _joint_table(st, *_with_muscles(st, set(keep), ligaments=lig))
        out[tag] = (cols, data)
    log(f"[jra] {len(out)} muscle sets from one pass")
    return out


# ------------------------------------------------------------------ contributions
GROUPS = [("Gluteus maximus", ("glmax", "glut_max")), ("Gluteus med+min", ("glmed", "glmin", "glut_med", "glut_min")),
          ("Adductors", ("add", "grac")), ("Hamstrings", ("bf", "semimem", "semiten", "bifem")),
          ("Iliopsoas", ("iliacus", "psoas")), ("Rectus femoris", ("recfem", "rect_fem")),
          ("Vasti", ("vas",)), ("Triceps surae", ("gas", "soleus", "med_gas", "lat_gas"))]


def _group(name, side):
    m = name.rsplit("_", 1)
    sd = m[1][:1] if len(m) == 2 and m[1][:1] in "rl" else None
    if sd and sd != side:
        return "Other leg (lumped)"
    stem = m[0] if sd else name
    for g, pre in GROUPS:
        if any(stem.startswith(p) for p in pre):
            return g
    return "Other muscles"


def _contributions(model, bidx, Fs, mforce, t, path, log):
    """Each muscle group's share of the hip / knee / ankle contact force: its force on the
    joint's distal subtree, projected on the total joint force (so the shares sum to |F|);
    what is left is 'Intersegmental' (inertia, gravity and the ground). Newtons."""
    children = {}
    for j in model.joints:
        children.setdefault(model._body_of(j.parent), []).append(model._body_of(j.child))
    def subtree(b):
        out, st = set(), [b]
        while st:
            x = st.pop(); out.add(x); st += children.get(x, [])
        return {bidx[x] for x in out if x in bidx}
    cols, data = ["time"], [t]
    for jn, body in (("hip", "femur"), ("knee", "tibia"), ("ankle", "talus")):
        for sd in ("r", "l"):
            b = f"{body}_{sd}"
            if b not in bidx:
                continue
            S = subtree(b); F = Fs[:, bidx[b]]
            u = F / np.maximum(np.linalg.norm(F, axis=1, keepdims=True), 1e-9)
            share = {}
            for mname, pts in mforce.items():
                v = sum((f for k, f in pts if k in S), np.zeros_like(F))
                if not np.any(v):
                    continue
                g = _group(mname, sd)
                share[g] = share.get(g, 0) + (-(v * u).sum(1))          # the joint pushes against the muscle's pull
            share["Intersegmental"] = np.linalg.norm(F, axis=1) - sum(share.values(), np.zeros(len(t)))
            for g, v in share.items():
                cols.append(f"{jn}_{sd}|{g.replace(' ', '_')}"); data.append(v)
    write_mot(path, cols, np.column_stack(data), name="Joint contact force contributions (N, projected on |F|)", degrees=False)
    log(f"[jra] wrote {os.path.basename(path)}")
