"""Knee TKA contact FE (FEBio) driven by OpenSim kinematics and in vivo loads.

Pipeline per stance instant:
  1. geometry   : GPK femoral component (rigid) + tibial insert (deformable UHMWPE)
                  from models/<...>/geometry_febio (made by bioscout.simulate.febio.geometry (`bioscout model febio-geometry`))
  2. pose       : femoral component placed in the TIBIAL-PLATEAU frame at the IK knee
                  flexion/adduction, using the GPK Lerner_knee_<side> splines read from the .osim
  3. seat       : femur moved along the tibial axis until it just touches the insert
                  (the GPK kinematic splines leave a 0-9 mm gap that grows with flexion)
  4. load       : rigid femur, rotations fixed, translations free, loaded by the JCF
                  vector (+ optional varus/valgus moment with that rotation freed)
  5. solve      : FEBio 4, static, frictionless sliding-elastic contact
  6. post       : contact pressure map, peak / mean pressure, contact area, medial/lateral
                  force split, insert von Mises stress and max principal strain

Units inside the FE model: mm, N, MPa. The tibial-plateau frame is OpenSim's:
x anterior, y superior (tibial axis), z to the RIGHT (= medial for a left knee).
"""
from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, asdict
from pathlib import Path

import numpy as np
import pyvista as pv

# ============================================================================ inputs

def read_mot(path):
    """OpenSim .mot/.sto -> dict of column -> np.array."""
    lines = Path(path).read_text().splitlines()
    i = next(k for k, l in enumerate(lines) if l.strip().lower() == "endheader")
    cols = lines[i + 1].split()
    data = np.array([[float(v) for v in l.split()] for l in lines[i + 2:] if l.strip()])
    return {c: data[:, j] for j, c in enumerate(cols)}


DEFAULT_COLUMNS = dict(fx="knee_measured_fx", fy="knee_measured_fy", fz="knee_measured_fz",
                       mf="knee_measured_my", bw="knee_measured_f_BW")


@dataclass
class LoadMap:
    """How a knee-load file maps onto the tibial-plateau frame (x ant, y sup, z right).

    frame="orthoload": OrthoLoad instrumented knee -- forces ON the tibial tray in the
        implant frame, +x lateral (left knees mirrored), +y anterior, +z superior,
        mf = moment about the implant y (anterior) axis. Fz<0 is compression.
    frame="tibia": the columns are already x anterior / y superior / z right, mf about x.
    lateral_sign / moment_sign flip the medial-lateral sense if the split comes out mirrored.
    """
    frame: str = "orthoload"
    columns: dict = field(default_factory=lambda: dict(DEFAULT_COLUMNS))
    lateral_sign: float = 1.0
    moment_sign: float = 1.0


def load_to_tibial(mot, side="l", lm: LoadMap = None):
    """Knee load file -> dict time, F (n,3) tibial frame [N], M_frontal (n,) [N·m], F_BW."""
    lm = lm or LoadMap()
    d = read_mot(mot)
    c = {**DEFAULT_COLUMNS, **(lm.columns or {})}
    fx, fy, fz = d[c["fx"]], d[c["fy"]], d[c["fz"]]
    mf = d.get(c.get("mf"), np.zeros_like(fx))
    if lm.frame == "orthoload":
        lat_to_right = -1.0 if side == "l" else 1.0          # lateral is -z for a left knee
        F = np.c_[fy, fz, lm.lateral_sign * lat_to_right * fx]
        M = lm.moment_sign * lat_to_right * mf
    elif lm.frame == "tibia":
        F = np.c_[fx, fy, lm.lateral_sign * fz]
        M = lm.moment_sign * mf
    else:
        raise ValueError(f"unknown load frame {lm.frame!r} (orthoload | tibia)")
    return dict(time=d["time"], F=F, M_frontal=M, F_BW=d.get(c.get("bw")))


invivo_to_tibial = load_to_tibial          # old name used by tests/febio_contact


def pick_instants(time, Fmag, frac=0.3):
    """Stance instants worth solving, inside the longest run where |F| > frac*max
    (the measured stance; a trailing piece of the previous stance is ignored):
    first peak (weight acceptance), midstance valley, second peak (push-off)."""
    from scipy.signal import find_peaks
    on = Fmag > frac * Fmag.max()
    runs, s0 = [], None
    for i, v in enumerate(np.r_[on, False]):
        if v and s0 is None:
            s0 = i
        elif not v and s0 is not None:
            runs.append((s0, i)); s0 = None
    a, b = max(runs, key=lambda r: r[1] - r[0])
    seg = Fmag[a:b]
    pk, _ = find_peaks(seg, distance=max(1, len(seg) // 5), prominence=0.03 * seg.max())
    pk = sorted(sorted(pk, key=lambda i: -seg[i])[:2])
    out = {}
    if len(pk) == 2:
        out = {"peak1": a + pk[0], "midstance": a + pk[0] + int(np.argmin(seg[pk[0]:pk[1] + 1])),
               "peak2": a + pk[1]}
    elif len(pk) == 1:
        out = {"peak": a + pk[0]}
    out = {"heel_strike": a, **out, "toe_off": b - 1}
    return {k: dict(index=int(v), time=float(time[v])) for k, v in out.items()}


# ============================================================================ knee pose

def _spline_xy(fn):
    return (np.array(fn.findtext("x").split(), float), np.array(fn.findtext("y").split(), float))


def knee_pose_from_osim(osim, side="l", joint=None):
    """Return f(knee_angle_rad, knee_adduction_rad) -> 4x4 pose of tibial_plat_<side>
    IN the femoral_cond_<side> frame (GPK Lerner knee: tibial_plat == sagittal frame)."""
    from scipy.interpolate import CubicSpline
    joint = joint or f"Lerner_knee_{side}"
    root = ET.parse(osim).getroot()
    j = next(c for c in root.iter("CustomJoint") if c.get("name") == joint)
    ax = {t.get("name"): t for t in j.iter("TransformAxis")}

    def fun(t):
        f = t.find("function")
        f = list(f)[0] if f is not None else list(t)[-1]    # OpenSim 4: <SimmSpline name="function">
        if f.tag in ("SimmSpline", "NaturalCubicSpline"):
            x, y = _spline_xy(f)
            return CubicSpline(x, y, bc_type="natural")
        if f.tag == "LinearFunction":
            a, b = map(float, f.findtext("coefficients").split())
            return lambda q: a * q + b
        if f.tag == "Constant":
            v = float(f.findtext("value"))
            return lambda q: v
        raise ValueError(f.tag)

    r1, r3 = fun(ax["rotation1"]), fun(ax["rotation3"])
    t1, t2 = fun(ax["translation1"]), fun(ax["translation2"])
    a1 = np.array(ax["rotation1"].findtext("axis").split(), float)
    a3 = np.array(ax["rotation3"].findtext("axis").split(), float)

    def rot(axis, q):
        axis = axis / np.linalg.norm(axis)
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        return np.eye(3) + np.sin(q) * K + (1 - np.cos(q)) * K @ K

    def pose(knee_angle, knee_add=0.0):
        T = np.eye(4)
        # body-fixed sequence rotation1 -> rotation2(const 0) -> rotation3
        T[:3, :3] = rot(a1, r1(knee_angle)) @ rot(a3, r3(knee_add))
        T[:3, 3] = [float(t1(knee_angle)), float(t2(knee_angle)), 0.0]
        return T

    return pose

# ============================================================================ geometry

@dataclass
class Geometry:
    femur: pv.UnstructuredGrid       # rigid femoral component, tibial frame, mm
    insert: pv.UnstructuredGrid      # deformable insert, tibial frame, mm
    tray_top_y: float                # mm, insert base plane


def load_parts(geom_dir, side="l"):
    """Femoral component tets + tibial insert tets (the thin upper piece of tib_plat).
    Both returned in their own body frames, metres."""
    g = Path(geom_dir)
    fem = pv.read(g / f"femoral_cond_{side}_tet.vtu")
    tib = pv.read(g / f"tibial_plat_{side}_tet.vtu")
    pieces = sorted(tib.split_bodies(), key=lambda b: b.bounds[3])   # by top y
    insert = pieces[-1].cast_to_unstructured_grid()                    # uppermost = insert
    tray = pieces[0] if len(pieces) > 1 else None
    return fem.cast_to_unstructured_grid(), insert, tray


def place(fem, insert, pose_T_tib_in_fem, gap_mm=-0.02, settle=True,
          ap_range=18.0, ml_range=4.0, step=1.5):
    """Express both in the tibial frame (mm) and seat the femur on the insert along +y.
    gap_mm<0 = small initial interference, so contact is active from the first
    iteration (a force-loaded rigid body with no contact has zero stiffness)."""
    Tinv = np.linalg.inv(pose_T_tib_in_fem)
    F = fem.copy(); F.points = (F.points @ Tinv[:3, :3].T + Tinv[:3, 3]) * 1000
    I = insert.copy(); I.points = I.points * 1000
    # seat by bisection on a vertical shift: min signed distance of the insert's
    # surface to the femoral surface = gap_mm (negative = interference)
    fs = F.extract_surface(algorithm="dataset_surface")
    top = I.extract_surface(algorithm="dataset_surface")
    top = pv.PolyData(top.points[top.points[:, 1] > top.points[:, 1].max() - 8.0])  # upper 8 mm

    def mind(shift, dx=0.0, dz=0.0):
        f = fs.copy(); f.points += [dx, shift, dz]
        return float(top.compute_implicit_distance(f)["implicit_distance"].min())

    def seat(dx=0.0, dz=0.0, iters=40):
        lo, hi = -30.0, 30.0                  # vertical shift, mm
        if mind(hi, dx, dz) < gap_mm:
            return np.inf
        for _ in range(iters):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if mind(mid, dx, dz) < gap_mm else (lo, mid)
        return hi

    # The GPK kinematic splines are not fitted to these implant surfaces, so at a given
    # flexion the femur can land on the insert rim. settle=True slides it AP/ML to where
    # it sits LOWEST (the dish bottom), which is where a compressive load drives it.
    dx = dz = 0.0
    if settle:
        best = (seat(0, 0, 15), 0.0, 0.0)
        for x in np.arange(-ap_range, ap_range + 1e-9, step):
            for z in np.arange(-ml_range, ml_range + 1e-9, step):
                h = seat(x, z, 15)
                if h < best[0]:
                    best = (h, x, z)
        _, dx, dz = best
        for x in (dx - step / 2, dx + step / 2):            # one refinement ring
            for z in (dz - step / 2, dz, dz + step / 2):
                h = seat(x, z, 15)
                if h < best[0]:
                    best = (h, x, z)
        _, dx, dz = best
    hi = seat(dx, dz)
    d = -hi                                   # how far the femur moved DOWN to touch
    F.points += [dx, hi, dz]
    place.last = dict(settle_dx_mm=float(dx), settle_dz_mm=float(dz), seat_dy_mm=float(hi))
    return F, I, float(d)

# ============================================================================ FEBio writer

@dataclass
class FEOptions:
    E_uhmwpe: float = 685.0          # MPa
    nu_uhmwpe: float = 0.46
    material: str = "neo-Hookean"    # or "isotropic elastic"
    friction: float = 0.0
    base_tol_mm: float = 0.3         # insert nodes within this of the base are fixed
    free_varus: bool = False         # True: free rotation about anterior axis + apply M_frontal (untested)
    free_ap_ml: bool = False         # free AP/ML translation (needs conforming insert)
    steps: int = 20
    penalty: float = 1.0
    auto_penalty: int = 1
    two_pass: int = 0
    tolerance: float = 0.2
    symmetric: bool = False          # True only for solvers without unsymmetric support (skyline)
    linear_solver: str | None = None # None = FEBio default (Pardiso in FEBio Studio builds)


def _surface_faces(grid, keep=None):
    s = grid.extract_surface(pass_pointid=True, algorithm="dataset_surface")
    s = s.compute_normals(cell_normals=True, point_normals=False, auto_orient_normals=True)
    f = s.faces.reshape(-1, 4)[:, 1:]
    ids = s["vtkOriginalPointIds"][f]
    n = s["Normals"]
    m = keep(n, s.cell_centers().points) if keep else np.ones(len(f), bool)
    return ids[m]


def write_feb(path, F, I, load_N, M_frontal_Nmm=0.0, opt: FEOptions = FEOptions(), title=""):
    """FEBio 4.0 input. F rigid femoral component, I deformable insert (tibial frame, mm)."""
    nI, nF = I.n_points, F.n_points
    tI = I.cells_dict[pv.CellType.TETRA]; tF = F.cells_dict[pv.CellType.TETRA]
    off = nI
    ins_top = _surface_faces(I, lambda n, c: n[:, 1] > 0.2)
    fem_bot = _surface_faces(F, lambda n, c: n[:, 1] < -0.1) + off
    ymin = I.points[:, 1].min()
    base = np.where(I.points[:, 1] < ymin + opt.base_tol_mm)[0]
    com = F.points.mean(axis=0)

    def nodes(P, o):
        return "\n".join(f'\t\t\t<node id="{o+i+1}">{p[0]:.6f},{p[1]:.6f},{p[2]:.6f}</node>' for i, p in enumerate(P))

    def elems(T, o, eo):
        return "\n".join(f'\t\t\t<elem id="{eo+i+1}">{",".join(str(o+j+1) for j in t)}</elem>' for i, t in enumerate(T))

    def surf(Fc):
        return "\n".join(f'\t\t\t<tri3 id="{i+1}">{",".join(str(j+1) for j in f)}</tri3>' for i, f in enumerate(Fc))

    mat_ins = (f'<material id="1" name="UHMWPE" type="{opt.material}">\n\t\t\t<density>1e-9</density>'
               f'\n\t\t\t<E>{opt.E_uhmwpe}</E>\n\t\t\t<v>{opt.nu_uhmwpe}</v>\n\t\t</material>')
    fixed = dict(Rx_dof=0 if opt.free_ap_ml else 1, Ry_dof=0, Rz_dof=0 if opt.free_ap_ml else 1,
                 Ru_dof=0 if opt.free_varus else 1, Rv_dof=1, Rw_dof=1)
    fx, fy, fz = load_N
    rigid_loads = [("Fy", "Ry", fy)]
    if opt.free_ap_ml:
        rigid_loads += [("Fx", "Rx", fx), ("Fz", "Rz", fz)]
    if opt.free_varus:
        rigid_loads += [("Mx", "Ru", M_frontal_Nmm)]
    rl = "\n".join(
        f'\t\t<rigid_load name="{n}" type="{"rigid_force" if d in ("Rx","Ry","Rz") else "rigid_moment"}">\n'
        f'\t\t\t<rb>2</rb>\n\t\t\t<dof>{d}</dof>\n\t\t\t<value lc="1">{v:.4f}</value>\n'
        + ('\t\t\t<load_type>0</load_type>\n' if d in ("Rx","Ry","Rz") else '') +
        '\t\t</rigid_load>' for n, d, v in rigid_loads)
    dt = 1.0 / opt.steps
    xml = f'''<?xml version="1.0" encoding="ISO-8859-1"?>
<!-- {title} -->
<febio_spec version="4.0">
	<Module type="solid"/>
	<Control>
		<analysis>STATIC</analysis>
		<time_steps>{opt.steps}</time_steps>
		<step_size>{dt}</step_size>
		<plot_zero_state>0</plot_zero_state>
		<solver type="solid">
			<max_refs>25</max_refs>
			<diverge_reform>1</diverge_reform>
			<symmetric_stiffness>{int(opt.symmetric)}</symmetric_stiffness>
			{f'<linear_solver type="{opt.linear_solver}"/>' if opt.linear_solver else ''}
			<qn_method type="BFGS"><max_ups>0</max_ups></qn_method>
		</solver>
		<time_stepper type="default">
			<max_retries>10</max_retries>
			<opt_iter>15</opt_iter>
			<dtmin>{dt/100}</dtmin>
			<dtmax>{dt}</dtmax>
			<aggressiveness>0</aggressiveness>
			<cutback>0.5</cutback>
		</time_stepper>
	</Control>
	<Material>
		{mat_ins}
		<material id="2" name="femoral_component" type="rigid body">
			<density>1e-9</density>
			<center_of_mass>{com[0]:.4f},{com[1]:.4f},{com[2]:.4f}</center_of_mass>
		</material>
	</Material>
	<Mesh>
		<Nodes name="all">
{nodes(I.points, 0)}
{nodes(F.points, off)}
		</Nodes>
		<Elements type="tet4" name="insert">
{elems(tI, 0, 0)}
		</Elements>
		<Elements type="tet4" name="femur">
{elems(tF, off, len(tI))}
		</Elements>
		<Surface name="insert_top">
{surf(ins_top)}
		</Surface>
		<Surface name="femur_bottom">
{surf(fem_bot)}
		</Surface>
		<NodeSet name="insert_base">{",".join(str(i+1) for i in base)}</NodeSet>
		<SurfacePair name="tf_contact">
			<primary>insert_top</primary>
			<secondary>femur_bottom</secondary>
		</SurfacePair>
	</Mesh>
	<MeshDomains>
		<SolidDomain name="insert" mat="UHMWPE"/>
		<SolidDomain name="femur" mat="femoral_component"/>
	</MeshDomains>
	<Boundary>
		<bc name="fix_base" node_set="insert_base" type="zero displacement">
			<x_dof>1</x_dof>
			<y_dof>1</y_dof>
			<z_dof>1</z_dof>
		</bc>
	</Boundary>
	<Rigid>
		<rigid_bc name="fix_femur" type="rigid_fixed">
			<rb>2</rb>
{chr(10).join(f"			<{k}>{v}</{k}>" for k, v in fixed.items())}
		</rigid_bc>
{rl}
	</Rigid>
	<Contact>
		<contact name="tibiofemoral" surface_pair="tf_contact" type="sliding-elastic">
			<laugon>0</laugon>
			<tolerance>{opt.tolerance}</tolerance>
			<penalty>{opt.penalty}</penalty>
			<auto_penalty>{opt.auto_penalty}</auto_penalty>
			<two_pass>{opt.two_pass}</two_pass>
			<fric_coeff>{opt.friction}</fric_coeff>
			<search_radius>1</search_radius>
			<symmetric_stiffness>{int(opt.symmetric)}</symmetric_stiffness>
			<seg_up>0</seg_up>
		</contact>
	</Contact>
	<LoadData>
		<load_controller id="1" name="ramp" type="loadcurve">
			<interpolate>SMOOTH</interpolate>
			<points>
				<pt>0,0</pt>
				<pt>1,1</pt>
			</points>
		</load_controller>
	</LoadData>
	<Output>
		<plotfile type="febio">
			<var type="displacement"/>
			<var type="stress"/>
			<var type="Lagrange strain"/>
			<var type="contact pressure"/>
			<var type="contact gap"/>
			<var type="rigid force"/>
		</plotfile>
		<logfile>
			<node_data data="ux;uy;uz" file="nodes_u.txt" delim=","/>
			<element_data data="sx;sy;sz;sxy;syz;sxz;Ex;Ey;Ez;Exy;Eyz;Exz" elem_set="insert" file="insert_se.txt" delim=","/>
			<face_data data="contact pressure" surface="insert_top" file="contact_pressure.txt" delim=","/>
			<rigid_body_data data="x;y;z;Fx;Fy;Fz;Mx;My;Mz" item="2" file="femur_rb.txt" delim=","/>
		</logfile>
	</Output>
</febio_spec>
'''
    Path(path).write_text(xml)
    meta = dict(n_insert_nodes=nI, insert_top_faces=ins_top.tolist(), n_base=len(base),
                load_N=list(map(float, load_N)), M_frontal_Nmm=float(M_frontal_Nmm), options=asdict(opt))
    Path(path).with_suffix(".json").write_text(json.dumps(meta))
    return path

# ============================================================================ run + parse

def run_febio(feb, exe="febio4", threads=None, timeout=3600):
    feb = Path(feb)
    env = None
    if threads:
        import os
        env = {**os.environ, "OMP_NUM_THREADS": str(threads)}
    r = subprocess.run([exe, "-i", feb.name, "-silent"], cwd=feb.parent, env=env,
                       capture_output=True, text=True, timeout=timeout)
    log = feb.with_suffix(".log")
    ok = log.exists() and "N O R M A L   T E R M I N A T I O N" in log.read_text(errors="ignore")
    return dict(ok=ok, returncode=r.returncode, stdout=r.stdout[-2000:], stderr=r.stderr[-2000:])


def _last_block(path):
    """FEBio logfile data: blocks start with '*Step' lines; return the last block's rows."""
    rows, cur = None, []
    for line in Path(path).read_text().splitlines():
        if line.startswith("*Step"):
            cur = []
            rows = cur
        elif line.startswith("*"):
            continue
        elif line.strip() and rows is not None:
            cur.append([float(v) for v in line.replace(",", " ").split()])
    return np.array(rows) if rows else None


def postprocess(feb, I, side="l"):
    """Contact pressure map + insert stress/strain at the final (full-load) step."""
    feb = Path(feb); d = feb.parent
    meta = json.loads(feb.with_suffix(".json").read_text())
    faces = np.array(meta["insert_top_faces"])
    u = _last_block(d / "nodes_u.txt")[: meta["n_insert_nodes"], 1:4]
    P = I.points + u
    tri = P[faces]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    cen = tri.mean(axis=1)
    cp = _last_block(d / "contact_pressure.txt")[:, 1]
    inc = cp > 1e-3
    # medial: z>0 is RIGHT; medial = right for a left knee
    zmid = 0.5 * (I.points[:, 2].min() + I.points[:, 2].max())
    medial = (cen[:, 2] > zmid) if side == "l" else (cen[:, 2] < zmid)
    Fn = cp * area
    se = _last_block(d / "insert_se.txt")[:, 1:]
    s = se[:, :6]; E = se[:, 6:]
    sx, sy, sz, sxy, syz, sxz = s.T
    vm = np.sqrt(0.5 * ((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2) + 3 * (sxy ** 2 + syz ** 2 + sxz ** 2))
    Emax = np.array([np.linalg.eigvalsh([[a, d_, f], [d_, b, e], [f, e, c]]).max()
                     for a, b, c, d_, e, f in E])
    Emin = np.array([np.linalg.eigvalsh([[a, d_, f], [d_, b, e], [f, e, c]]).min()
                     for a, b, c, d_, e, f in E])
    rb = _last_block(d / "femur_rb.txt")
    res = dict(
        peak_pressure_MPa=float(cp.max()),
        mean_pressure_MPa=float((cp[inc] * area[inc]).sum() / max(area[inc].sum(), 1e-9)),
        contact_area_mm2=float(area[inc].sum()),
        contact_area_medial_mm2=float(area[inc & medial].sum()),
        contact_area_lateral_mm2=float(area[inc & ~medial].sum()),
        force_medial_N=float(Fn[medial].sum()), force_lateral_N=float(Fn[~medial].sum()),
        medial_fraction=float(Fn[medial].sum() / max(Fn.sum(), 1e-9)),
        contact_force_total_N=float(Fn.sum()),
        applied_load_N=meta["load_N"],
        peak_vonmises_MPa=float(vm.max()), p99_vonmises_MPa=float(np.percentile(vm, 99)),
        peak_max_principal_strain=float(Emax.max()), peak_min_principal_strain=float(Emin.min()),
        femur_rigid_final=rb[-1, 1:].tolist() if rb is not None and len(rb) else None,
    )
    # fields for plotting / ParaView
    G = I.copy(); G.points = P
    G.cell_data["von_mises_MPa"] = vm; G.cell_data["E_max_principal"] = Emax; G.cell_data["E_min_principal"] = Emin
    G.save(d / "insert_result.vtu")
    top = pv.PolyData.from_regular_faces(P, faces); top.cell_data["contact_pressure_MPa"] = cp
    top.save(d / "insert_contact_pressure.vtp")
    (d / "summary.json").write_text(json.dumps(res, indent=2))
    return res, top, G

# ============================================================================ plots

def plot_pressure(top, title, path, vmax=None):
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    tri = top.points[top.faces.reshape(-1, 4)[:, 1:]]
    cp = top.cell_data["contact_pressure_MPa"]
    fig, ax = plt.subplots(figsize=(6, 4.6))
    pc = PolyCollection(tri[:, :, [2, 0]], array=cp, cmap="magma", edgecolors="none")
    pc.set_clim(0, vmax or max(cp.max(), 1e-3))
    ax.add_collection(pc); ax.autoscale(); ax.set_aspect("equal")
    ax.set_xlabel("z (mm, + right)"); ax.set_ylabel("x (mm, + anterior)")
    ax.set_title(title, fontsize=10)
    fig.colorbar(pc, ax=ax, label="contact pressure (MPa)")
    fig.tight_layout(); fig.savefig(path, dpi=150); plt.close(fig)

# ============================================================================ one instant

def run_instant(out_dir, geom_dir, osim, side, knee_angle_rad, knee_add_rad, F_N, M_Nm,
                opt: FEOptions = FEOptions(), exe="febio4", label="", run=True):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    fem, ins, _ = load_parts(geom_dir, side)
    pose = knee_pose_from_osim(osim, side)
    F, I, gap = place(fem, ins, pose(knee_angle_rad, knee_add_rad))
    feb = write_feb(out / "model.feb", F, I, F_N, M_Nm * 1000, opt,
                    title=f"{label} knee_angle={np.degrees(knee_angle_rad):.1f} deg")
    info = dict(**getattr(place, "last", {}), label=label, knee_angle_deg=float(np.degrees(knee_angle_rad)),
                knee_add_deg=float(np.degrees(knee_add_rad)), seat_shift_mm=gap,
                F_N=list(map(float, F_N)), M_frontal_Nm=float(M_Nm))
    (out / "instant.json").write_text(json.dumps(info, indent=2))
    if not run:
        return info
    r = run_febio(feb, exe)
    info["febio"] = r
    if r["ok"]:
        res, top, _ = postprocess(feb, I, side)
        info.update(res)
        plot_pressure(top, f"{label}  |F|={np.linalg.norm(F_N):.0f} N  peak {res['peak_pressure_MPa']:.1f} MPa",
                      out / "contact_pressure.png")
    (out / "instant.json").write_text(json.dumps(info, indent=2, default=str))
    return info
