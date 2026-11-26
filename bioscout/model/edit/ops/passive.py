"""Passive structures: ligaments along a path, and passive coordinate torques.

Packaged 2026-11-25 from the GPK passive-hip tests (the GPK_v5 dev folder, since removed).

Two different things, and the difference matters for joint contact force:

* ``ligament`` / ``hip_ligaments`` add OpenSim ``Ligament`` elements: a passive
  force ALONG A PATH between two bodies (points + optional wrap), with a
  normalised force-length curve. Like a muscle, the force crosses the joint, so
  the JRA sees it as compression. On H2R (v5b/v5b2) this made the 2nd hip JCF
  peak worse (5.2-5.8 BW vs 4.68 for GPK_v4_017).
* ``passive_torque`` adds an ``ExpressionBasedCoordinateForce``: a generalised
  torque on one coordinate with no line of action, so it never compresses the
  joint (v5a: 4.68 -> 4.31 BW). Useful as a lumped passive moment, not a
  physical ligament.

Every op here is OpenSim-API (``needs_opensim=True``); ``import opensim`` lives
inside the functions so the registry stays importable without it.
"""
from __future__ import annotations

from pathlib import Path

from ..spec import OpResult, Param, op

__all__ = ["HIP_LIGAMENTS", "LIG_STRAIN", "LIG_CURVE", "add_ligament",
           "ligament_moment"]

#: Hip capsular ligaments, right side, GPK pelvis / femur frames (m); left = z mirrored.
#: Landmarks: iliofemoral bands from just below the AIIS to the upper (sup) and lower
#: (inf) intertrochanteric line; pubofemoral superior pubic ramus -> inferior neck;
#: ischiofemoral posterior-inferior acetabular rim -> trochanteric fossa.
HIP_LIGAMENTS = {
    "iliofem_sup": ((-0.030, -0.050, 0.090), (0.012, -0.030, 0.045)),
    "iliofem_inf": ((-0.030, -0.050, 0.088), (0.008, -0.065, 0.025)),
    "pubofem":     ((-0.030, -0.088, 0.052), (-0.005, -0.055, 0.020)),
    "ischiofem":   ((-0.085, -0.095, 0.060), (-0.020, -0.020, 0.035)),
}
#: Ligamentum teres, placed RELATIVE TO EACH MODEL'S HIP CENTRE (right side; left = z mirrored), so it lands
#: right on scaled models too. Pelvis: floor of the acetabular fossa toward the notch, ~28 mm from the hip centre
#: (beyond the femoral head surface -- a pelvis point AT the joint centre gives a ligament whose length never
#: changes, i.e. no force ever). Femur (frame origin = head centre): fovea capitis, on the medial head surface,
#: slightly below and behind the centre. Taut in adduction (+ external rotation): resting length at hip
#: adduction TERES_ENGAGE. Weak (~200 N failure load).
TERES = {"pelvis_rel_hip": (-0.003, -0.014, -0.024), "femur": (-0.0045, -0.0068, -0.021),
         "pcsa": 200.0, "engage": ("hip_adduction", 10.0)}
MIN_LENGTH_CHANGE = 0.001     # m: a ligament whose path changes less over its joint's range can never load
MIN_CENTRE_DIST = 0.010       # m: an attachment closer than this to the joint centre has no lever arm

#: Ligaments in front of the femoral head (wrapped over RF_at_femhead_<s> when present).
ANTERIOR = ("iliofem_sup", "iliofem_inf", "pubofem")
#: Normalised force-length curve: x = length / resting length - 1 (strain), y = F / pcsa_force.
#: Toe region to ~4 % strain, then linear; zero when slack.
LIG_STRAIN = (0.0, 0.02, 0.04, 0.06, 0.08, 0.10, 0.20)
LIG_CURVE = (0.0, 0.05, 0.20, 0.40, 0.60, 0.80, 1.80)
#: Measured linear-region stiffness (N/mm) of each ligament, for hip_ligaments(stiffness_factor=...).
#: iliofem_sup / iliofem_inf / ischiofem: Hewitt et al. 2002, J Arthroplasty 17(1), human cadaver bone-ligament-bone.
#: teres: J Pediatr Orthop 2007;27(4):408-410, immature porcine (pilot). pubofem: no data (keeps pcsa_force).
LIG_STIFFNESS_REF = {"iliofem_sup": 97.8, "iliofem_inf": 100.7, "ischiofem": 36.9, "lig_teres": 86.0}


def _curve_slope():
    """Slope of LIG_CURVE in its linear region (F/pcsa per unit strain): stiffness = slope * pcsa / L0."""
    return (LIG_CURVE[5] - LIG_CURVE[3]) / (LIG_STRAIN[5] - LIG_STRAIN[3])


def pcsa_for_stiffness(k_n_per_mm, resting_length_m):
    """pcsa_force (N) that gives a Ligament of this resting length the stiffness k (N/mm)."""
    return k_n_per_mm * 1000.0 * resting_length_m / _curve_slope()


# ------------------------------------------------------------------ helpers
def _path_of(L):
    """The ligament's GeometryPath across OpenSim 4.x API variants."""
    import opensim as osim
    for get in ("updPath", "upd_GeometryPath", "updGeometryPath"):
        if hasattr(L, get):
            p = getattr(L, get)()
            gp = osim.GeometryPath.safeDownCast(p)
            return gp if gp is not None else p
    raise AttributeError("cannot reach the Ligament's GeometryPath on this OpenSim version")


def _length(L, s):
    for f in ("getLength",):
        if hasattr(L, f):
            return getattr(L, f)(s)
    return _path_of(L).getLength(s)


def _tension(L, s):
    for f in ("computeTension", "getTension"):
        if hasattr(L, f):
            try:
                return getattr(L, f)(s)
            except Exception:                                # noqa: BLE001
                continue
    return float("nan")


def add_ligament(m, name, origin_body, origin, insertion_body, insertion,
                 pcsa_force, resting_length=0.05, wraps=(), strain=LIG_STRAIN,
                 curve=LIG_CURVE):
    """Append one ``Ligament`` to an ``osim.Model`` (not yet finalised). Returns it."""
    import opensim as osim
    L = osim.Ligament()
    L.setName(name)
    gp = _path_of(L)
    gp.appendNewPathPoint(f"{name}-P1", m.getBodySet().get(origin_body), osim.Vec3(*origin))
    gp.appendNewPathPoint(f"{name}-P2", m.getBodySet().get(insertion_body), osim.Vec3(*insertion))
    sp = osim.SimmSpline()
    for x, y in zip(strain, curve):
        sp.addPoint(1.0 + x, y)
    L.set_force_length_curve(sp)
    L.set_pcsa_force(float(pcsa_force))
    L.set_resting_length(float(resting_length))
    m.addForce(L)
    for body, wrap in wraps:
        gp.addPathWrap(m.getBodySet().get(body).getWrapObject(wrap))
    return L


def _hip_centre(m, side):
    """Hip joint centre on the pelvis (the hip_<side> parent offset translation), as a tuple (m)."""
    import opensim as osim
    j = m.getJointSet().get(f"hip_{side}")
    f = osim.PhysicalOffsetFrame.safeDownCast(j.getParentFrame())
    v = f.get_translation() if f is not None else j.get_frames(0).get_translation()
    return (v[0], v[1], v[2])


def _joint_coords(m, bodies):
    """Unlocked rotational coordinates of every joint whose child body is one of ``bodies``."""
    out = []
    for i in range(m.getJointSet().getSize()):
        j = m.getJointSet().get(i)
        if j.getChildFrame().findBaseFrame().getName() in bodies:
            for k in range(j.numCoordinates()):
                c = j.get_coordinates(k)
                if not c.get_locked() and c.getMotionType() == 1:
                    out.append(c.getName())
    return out


def length_range(m, name, coords, span_deg=30.0, n=7):
    """(min, max) path length (m) of ligament ``name`` sweeping each coordinate in ``coords`` over
    +-span_deg (one at a time, the others at their defaults)."""
    import numpy as np
    import opensim as osim
    s = m.initSystem()
    L = osim.Ligament.safeDownCast(m.getForceSet().get(name))
    vals = [_length(L, s)]
    for cn in coords:
        q = m.getCoordinateSet().get(cn)
        q0 = q.getValue(s)
        for a in np.linspace(-span_deg, span_deg, n):
            q.setValue(s, np.radians(a)); m.realizePosition(s); vals.append(_length(L, s))
        q.setValue(s, q0)
    return min(vals), max(vals)


def _check_loadable(m, names, model, opname):
    """Refuse ligaments that can never carry load: path length (almost) independent of the joint,
    i.e. an attachment at the joint centre. Returns an OpResult on failure, else None."""
    bad = []
    for n in names:
        import opensim as osim
        L = osim.Ligament.safeDownCast(m.getForceSet().get(n))
        gp = _path_of(L)
        bodies = set()
        for i in range(gp.getPathPointSet().getSize()):
            bodies.add(gp.getPathPointSet().get(i).getParentFrame().findBaseFrame().getName())
        coords = _joint_coords(m, bodies)
        lo, hi = length_range(m, n, coords)
        if hi - lo < MIN_LENGTH_CHANGE:
            bad.append(f"{n} (length {lo*1000:.1f}-{hi*1000:.1f} mm over +-30 deg of {', '.join(coords) or 'no coordinate'})")
            continue
        # an attachment within MIN_CENTRE_DIST of the joint's rotation centre: its lever arm is ~0, the
        # ligament mostly pulls straight through the joint (2026-11-26: a teres from the hip centre)
        s0 = m.initSystem()
        for i in range(m.getJointSet().getSize()):
            j = m.getJointSet().get(i)
            pb, cb = j.getParentFrame().findBaseFrame().getName(), j.getChildFrame().findBaseFrame().getName()
            if {pb, cb} <= bodies:
                c = j.getChildFrame().getPositionInGround(s0)
                for k in range(gp.getPathPointSet().getSize()):
                    pp = gp.getPathPointSet().get(k)
                    g = pp.getLocationInGround(s0)
                    d = sum((g[i3] - c[i3]) ** 2 for i3 in range(3)) ** 0.5
                    if d < MIN_CENTRE_DIST:
                        bad.append(f"{n}: {pp.getName()} is {d*1000:.1f} mm from the {j.getName()} centre "
                                   f"(min {MIN_CENTRE_DIST*1000:.0f} mm)")
    if bad:
        return OpResult(False, opname, str(model), reason=(
            "ligament attachment at (or very near) the joint's rotation centre -- its length barely changes and it "
            "has no lever arm, so it cannot resist any motion. Move that point onto the bone surface: " + "; ".join(bad)))
    return None


def _set_rest_at(m, names, coordinate, angle_deg):
    """Resting length of each named ligament = its path length with ``coordinate``
    at ``angle_deg`` (all other coordinates at their defaults). Returns {name: m}."""
    import numpy as np
    import opensim as osim
    s = m.initSystem()
    q = m.getCoordinateSet().get(coordinate)
    q.setValue(s, np.radians(angle_deg))
    m.realizePosition(s)
    rest = {n: _length(osim.Ligament.safeDownCast(m.getForceSet().get(n)), s) for n in names}
    for n, v in rest.items():
        osim.Ligament.safeDownCast(m.updForceSet().get(n)).set_resting_length(v)
    return rest


def ligament_moment(model_or_path, names, coordinate, angles_deg=(0, -5, -10, -15, -20)):
    """{angle: total moment (N m)} of the named ligaments about ``coordinate``."""
    import numpy as np
    import opensim as osim
    m = osim.Model(str(model_or_path)) if not hasattr(model_or_path, "initSystem") else model_or_path
    s = m.initSystem()
    q = m.getCoordinateSet().get(coordinate)
    out = {}
    for a in angles_deg:
        q.setValue(s, np.radians(a))
        m.realizeVelocity(s)
        tot = 0.0
        for n in names:
            L = osim.Ligament.safeDownCast(m.getForceSet().get(n))
            tot += _tension(L, s) * _path_of(L).computeMomentArm(s, q)
        out[a] = tot
    return out


def _write_and_check(m, model, out, opname, names, messages, changed):
    from bioscout.model.opensim_base import _quiet_model
    m.finalizeConnections()
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    m.printToXML(str(out))
    chk = _quiet_model(str(out))
    have = {chk.getForceSet().get(i).getName() for i in range(chk.getForceSet().getSize())}
    missing = [n for n in names if n not in have]
    if missing:
        return OpResult(False, opname, str(model), str(out),
                        reason=f"did not survive the write: {missing}")
    try:
        chk.initSystem()
    except Exception as e:                                   # noqa: BLE001
        return OpResult(False, opname, str(model), str(out),
                        reason=f"model does not initialise: {type(e).__name__}: {e}")
    return OpResult(True, opname, str(model), str(out), changed=changed, messages=messages)


def _sides(sides):
    s = str(sides or "rl").lower()
    bad = set(s) - set("rl")
    if bad or not s:
        raise ValueError(f"sides must be r, l or rl, got {sides!r}")
    return s


# ------------------------------------------------------------------ ops
@op("ligament",
    verb="passive",
    summary="Add one OpenSim Ligament between two bodies (passive force along a path)",
    delegates_to="opensim.Ligament + GeometryPath.appendNewPathPoint",
    suffix="_{ligament_name}",
    notes=("A ligament's force runs along its path across the joint, so the JRA "
           "counts it as compression (unlike passive_torque). resting_length: give "
           "it in metres, or set engage_coordinate + engage_deg to take the path "
           "length at that angle. pcsa_force scales the normalised curve "
           "(toe to ~4 % strain, then linear, 0 when slack)."),
    params=[
        Param("ligament_name", "str", required=True, help="Ligament name, e.g. iliofem_sup_r"),
        Param("origin_body", "str", required=True, choices_from="bodies", help="Body of the origin"),
        Param("origin", "list[float]", required=True, unit="m", help="Origin x y z in its body frame"),
        Param("insertion_body", "str", required=True, choices_from="bodies", help="Body of the insertion"),
        Param("insertion", "list[float]", required=True, unit="m", help="Insertion x y z in its body frame"),
        Param("pcsa_force", "float", default=953.0, unit="N",
              help="Force scale of the curve (v5b: 953 N = v5a's 11 N m at -10 deg hip extension)"),
        Param("resting_length", "float", default=None, unit="m",
              help="Length where it starts to carry load (default: from engage_*)"),
        Param("engage_coordinate", "str", default=None, choices_from="coordinates",
              help="Coordinate for the resting length, e.g. hip_flexion_r"),
        Param("engage_deg", "float", default=0.0, unit="deg",
              help="Angle of engage_coordinate where the ligament becomes taut"),
        Param("wrap", "list[str]", default=None,
              help="Optional BODY WRAP pairs to wrap over, e.g. femur_r RF_at_femhead_r"),
    ])
def ligament(model, out, *, ligament_name, origin_body, origin, insertion_body, insertion,
             pcsa_force=953.0, resting_length=None, engage_coordinate=None,
             engage_deg=0.0, wrap=None, **_):
    from bioscout.model.opensim_base import _quiet_model
    name = ligament_name
    if resting_length is None and not engage_coordinate:
        return OpResult(False, "ligament", str(model),
                        reason="give resting_length or engage_coordinate (+ engage_deg)")
    w = list(wrap or [])
    if len(w) % 2:
        return OpResult(False, "ligament", str(model), reason="wrap needs BODY WRAP pairs")
    m = _quiet_model(str(model))
    if m.getForceSet().contains(name):
        return OpResult(False, "ligament", str(model), reason=f"{name} already in the model")
    add_ligament(m, name, origin_body, [float(v) for v in origin], insertion_body,
                 [float(v) for v in insertion], pcsa_force, resting_length or 0.05,
                 wraps=list(zip(w[0::2], w[1::2])))
    m.finalizeConnections()
    fail = _check_loadable(m, [name], model, "ligament")
    if fail is not None:              # OpResult is falsy when it failed
        return fail
    if resting_length is None:
        rest = _set_rest_at(m, [name], engage_coordinate, float(engage_deg))[name]
    else:
        rest = float(resting_length)
    msg = [f"[model-edit] {name}: {origin_body} -> {insertion_body}, pcsa {pcsa_force:g} N, "
           f"resting length {rest*1000:.1f} mm"]
    return _write_and_check(m, model, out, "ligament", [name], msg,
                            {name: dict(resting_length=rest, pcsa_force=pcsa_force)})


@op("hip_ligaments",
    verb="passive",
    summary="Add the hip capsular ligaments (iliofemoral sup/inf, pubofemoral, ischiofemoral)",
    delegates_to="ligament (HIP_LIGAMENTS landmarks)",
    suffix="_hipligs",
    notes=("Landmarks in GPK pelvis/femur frames (HIP_LIGAMENTS); check them on a "
           "non-GPK model. Each resting length = its path length with "
           "hip_flexion_<s> at engage_deg (0 = taut from neutral; v5b2 used 'slack "
           "whenever the hip is flexed'). On H2R walking these raised the 2nd hip "
           "JCF peak -- they compress the joint. The moment about hip flexion at "
           "0..-20 deg is reported so pcsa_force can be tuned (Silder 2007: "
           "~15-20 N m passive in late stance)."),
    params=[
        Param("ligaments", "list[str]", default=["iliofem_sup", "iliofem_inf"],
              help="Which: iliofem_sup iliofem_inf pubofem ischiofem"),
        Param("sides", "choice", default="rl", choices=("r", "l", "rl"), help="Which hip(s)"),
        Param("pcsa_force", "float", default=953.0, unit="N", help="Force scale per ligament"),
        Param("engage_deg", "float", default=0.0, unit="deg",
              help="hip_flexion angle where each becomes taut (negative = extension)"),
        Param("teres", "bool", default=False,
              help="Also add the ligamentum teres (TERES: fossa floor -> fovea, relative to this model's hip centre, "
                   "200 N, resting length at 10 deg hip adduction)"),
        Param("wrap_femhead", "bool", default=True,
              help="Wrap the anterior ones over RF_at_femhead_<s> (GPK_v4_017+) when the model has it"),
        Param("stiffness_factor", "float", default=None,
              help="Set each pcsa_force so the ligament is this many times its measured stiffness "
                   "(LIG_STIFFNESS_REF; pcsa = factor * k * L0 / curve slope). None = pcsa_force / TERES pcsa as given; "
                   "ligaments without data keep them."),
    ])
def hip_ligaments(model, out, *, ligaments=("iliofem_sup", "iliofem_inf"), sides="rl",
                  pcsa_force=953.0, engage_deg=0.0, wrap_femhead=True, teres=False,
                  stiffness_factor=None, **_):
    from bioscout.model.opensim_base import _quiet_model
    try:
        sides = _sides(sides)
    except ValueError as e:
        return OpResult(False, "hip_ligaments", str(model), reason=str(e))
    unknown = [n for n in ligaments if n not in HIP_LIGAMENTS]
    if unknown:
        return OpResult(False, "hip_ligaments", str(model),
                        reason=f"unknown ligament(s) {unknown}; known {list(HIP_LIGAMENTS)}")
    m = _quiet_model(str(model))
    names, wrapped = [], []
    for s in sides:
        k = 1 if s == "r" else -1
        fem = m.getBodySet().get(f"femur_{s}")
        has_wrap = wrap_femhead and fem.getWrapObjectSet().contains(f"RF_at_femhead_{s}")
        for n in ligaments:
            # only the anterior bands cross the anterior femoral-head cylinder (quadrant +x)
            wrap_this = has_wrap and n in ANTERIOR
            p, f = HIP_LIGAMENTS[n]
            nm = f"{n}_{s}"
            if m.getForceSet().contains(nm):
                return OpResult(False, "hip_ligaments", str(model), reason=f"{nm} already in the model")
            add_ligament(m, nm, "pelvis", (p[0], p[1], k * p[2]), f"femur_{s}",
                         (f[0], f[1], k * f[2]), pcsa_force,
                         wraps=[(f"femur_{s}", f"RF_at_femhead_{s}")] if wrap_this else ())
            names.append(nm)
            if wrap_this:
                wrapped.append(nm)
    teres_names = []
    if teres:
        for s in sides:
            k = 1 if s == "r" else -1
            hx, hy, hz = _hip_centre(m, s)
            p = TERES["pelvis_rel_hip"]; f = TERES["femur"]
            nm = f"lig_teres_{s}"
            if m.getForceSet().contains(nm):
                return OpResult(False, "hip_ligaments", str(model), reason=f"{nm} already in the model")
            add_ligament(m, nm, "pelvis", (hx + p[0], hy + p[1], hz + k * p[2]), f"femur_{s}",
                         (f[0], f[1], k * f[2]), TERES["pcsa"])
            teres_names.append(nm)
    m.finalizeConnections()
    fail = _check_loadable(m, names + teres_names, model, "hip_ligaments")
    if fail is not None:              # OpResult is falsy when it failed
        return fail
    rest, msg = {}, []
    for s in sides:
        rest.update(_set_rest_at(m, [n for n in names if n.endswith(f"_{s}")],
                                 f"hip_flexion_{s}", float(engage_deg)))
        if teres:
            rest.update(_set_rest_at(m, [f"lig_teres_{s}"], f"{TERES['engage'][0]}_{s}", TERES["engage"][1]))
    names = names + teres_names
    pcsa = {}
    import opensim as _osim
    for n in names:
        L = _osim.Ligament.safeDownCast(m.getForceSet().get(n))
        key = n[:-2]
        if stiffness_factor is not None and key in LIG_STIFFNESS_REF:
            L.set_pcsa_force(float(pcsa_for_stiffness(float(stiffness_factor) * LIG_STIFFNESS_REF[key], rest[n])))
        pcsa[n] = L.get_pcsa_force()
    if stiffness_factor is not None:
        msg.append(f"[model-edit] pcsa from {float(stiffness_factor):g} x measured stiffness: " + ", ".join(
            f"{n} {pcsa[n]:.0f} N (k {_curve_slope() * pcsa[n] / rest[n] / 1000:.0f} N/mm, L0 {rest[n]*1000:.1f} mm)"
            + ("" if n[:-2] in LIG_STIFFNESS_REF else " [no reference: kept]") for n in names))
    for s in sides:
        mom = ligament_moment(m, [n for n in names if n.endswith(f"_{s}")], f"hip_flexion_{s}")
        msg.append(f"[model-edit] hip_flexion_{s} ligament moment: " +
                   ", ".join(f"{a} deg {v:.1f} N m" for a, v in mom.items()))
    msg.insert(0, f"[model-edit] added {len(names)} ligament(s) {names}, pcsa {pcsa_force:g} N, "
                  f"taut from {engage_deg:g} deg" + (f", wrapped: {wrapped}" if wrapped else ""))
    return _write_and_check(m, model, out, "hip_ligaments", names, msg,
                            {n: dict(resting_length=rest[n], pcsa_force=pcsa[n]) for n in names})


@op("passive_torque",
    verb="passive",
    summary="Add a one-sided exponential passive torque on a coordinate (no line of action)",
    delegates_to="opensim.ExpressionBasedCoordinateForce",
    suffix="_ptorque",
    notes=("M = k * (exp(-a*(q - q0)) - 1) for q < q0, 0 above (direction=negative), "
           "or mirrored for direction=positive. v5a: hip_flexion, k 10.8 N m, a 4 /rad, "
           "q0 0 -> 11 / 20 / 33 N m at -10 / -15 / -20 deg. A generalised force "
           "never compresses the joint in the JRA -- a modelling shortcut, not a "
           "ligament."),
    params=[
        Param("coordinates", "list[str]", required=True, choices_from="coordinates",
              help="e.g. hip_flexion_r hip_flexion_l"),
        Param("k", "float", default=10.8, unit="N.m", help="Scale"),
        Param("a", "float", default=4.0, unit="1/rad", help="Exponential gain"),
        Param("q0_deg", "float", default=0.0, unit="deg", help="Angle where it starts"),
        Param("direction", "choice", default="negative", choices=("negative", "positive"),
              help="Acts below q0 (negative, e.g. hip extension) or above it"),
    ])
def passive_torque(model, out, *, coordinates, k=10.8, a=4.0, q0_deg=0.0,
                   direction="negative", **_):
    import math
    import opensim as osim
    from bioscout.model.opensim_base import _quiet_model
    m = _quiet_model(str(model))
    q0 = math.radians(float(q0_deg))
    if direction == "negative":
        expr = f"{k}*(exp(-{a}*(q-({q0})))-1)*step(({q0})-q)"
    else:
        expr = f"-{k}*(exp({a}*(q-({q0})))-1)*step(q-({q0}))"
    names = []
    for c in coordinates:
        if not m.getCoordinateSet().contains(c):
            return OpResult(False, "passive_torque", str(model), reason=f"no coordinate {c}")
        nm = f"passive_{c}"
        if m.getForceSet().contains(nm):
            return OpResult(False, "passive_torque", str(model), reason=f"{nm} already in the model")
        f = osim.ExpressionBasedCoordinateForce(c, expr)
        f.setName(nm)
        m.addForce(f)
        names.append(nm)
    pts = [-20, -15, -10, -5, 0] if direction == "negative" else [0, 5, 10, 15, 20]
    def val(deg):
        q = math.radians(deg)
        if direction == "negative":
            return k * (math.exp(-a * (q - q0)) - 1) if q < q0 else 0.0
        return -k * (math.exp(a * (q - q0)) - 1) if q > q0 else 0.0
    msg = [f"[model-edit] {names}: M = {expr}",
           "[model-edit] " + ", ".join(f"{d} deg {val(d):.1f} N m" for d in pts)]
    return _write_and_check(m, model, out, "passive_torque", names, msg,
                            {n: dict(expression=expr) for n in names})
