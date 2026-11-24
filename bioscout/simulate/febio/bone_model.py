"""Elastic bone + TKA model: femur and tibia segments with the implant tied in.

Parts (tibial-plateau frame, mm, N, MPa):
    femur bone   distal femur segment (len_femur above the joint line), the bone inside the
                 femoral component's box cuts filled in; outer `cortex_mm` cortical, rest
                 trabecular; top `cap_mm` = rigid cap that carries the knee load
    femoral comp CoCr, tied to the femur bone, sliding contact on the insert
    insert       UHMWPE, tied to the tray
    tray         Ti (plate + stem), tied to the tibia bone
    tibia bone   proximal tibia segment, resected at the tray plate, stem hole removed;
                 distal cut fixed
Load: knee force (+ optional frontal moment) on the femoral cap; cap rotations fixed
(varus free with free_varus), AP/ML fixed unless free_ap_ml.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np
import pyvista as pv

from . import knee_contact as kc

TET = pv.CellType.TETRA


@dataclass
class BoneOptions:
    len_femur: float = 120.0        # mm of femur kept above the joint line
    len_tibia: float = 120.0        # mm of tibia kept below the tray plate
    cap_mm: float = 8.0             # rigid loading cap at the femur top
    cortex_mm: float = 3.0
    E_cortical: float = 17000.0
    E_trabecular: float = 500.0
    nu_bone: float = 0.3
    E_cocr: float = 210000.0
    nu_cocr: float = 0.3
    E_ti: float = 110000.0
    nu_ti: float = 0.3
    E_uhmwpe: float = 685.0
    nu_uhmwpe: float = 0.46
    fill_edge: float = 4.0          # mm, tet size of the box-cut bone fill
    free_varus: bool = False
    free_ap_ml: bool = False
    roi_mm: float = 60.0            # stats only within this distance of the knee centre
    steps: int = 8                  # auto-stepper still cuts back if needed
    symmetric: bool = False
    linear_solver: str | None = None


# ----------------------------------------------------------------------------- helpers

def _ug(points, tets):
    return pv.UnstructuredGrid({TET: np.asarray(tets, int)}, np.asarray(points, float))


def _keep(grid, mask):
    """Sub-grid of the tets where mask is True (unused nodes dropped)."""
    t = grid.cells_dict[TET][mask]
    used, inv = np.unique(t, return_inverse=True)
    return _ug(grid.points[used], inv.reshape(t.shape))


def _centroids(grid):
    t = grid.cells_dict[TET]
    return grid.points[t].mean(axis=1)


def _inside(points, closed_surface):
    return pv.PolyData(points).compute_implicit_distance(closed_surface)["implicit_distance"] < 0


def _tet(surface, edge):
    import tetgen
    tg = tetgen.TetGen(surface.triangulate().clean())
    vol = edge ** 3 / (6 * np.sqrt(2))
    tg.tetrahedralize(order=1, mindihedral=10, minratio=1.5, maxvolume=vol * 2, quality=True)
    return tg.grid


def _ray_hits(surface, pts, d):
    """For every point, does a ray in direction d hit the surface?"""
    out = np.zeros(len(pts), bool)
    for i, p in enumerate(pts):
        hit, _ = surface.ray_trace(p, p + d * 200.0, first_point=True)
        out[i] = len(hit) > 0
    return out


def _surface_tris(grid, cells=None):
    """Outer boundary triangles of a tet grid as node-index triples, outward wound."""
    s = grid.extract_surface(pass_pointid=True, algorithm="dataset_surface")
    s = s.compute_normals(cell_normals=True, point_normals=False, auto_orient_normals=True)
    f = s.faces.reshape(-1, 4)[:, 1:]
    return s["vtkOriginalPointIds"][f], s["Normals"], s.cell_centers().points


def kc_remesh(surface, edge):
    from .geometry import remesh, repair
    return repair(remesh(repair(surface), edge))


# ----------------------------------------------------------------------------- build

def build_parts(geom_dir, osim, side, pose_T, opt: BoneOptions, femur_offset_y=-0.404):
    """Return dict of parts (pv grids in the tibial frame, mm) + placement info."""
    g = Path(geom_dir)
    fem_comp, insert, tray = kc.load_parts(g, side)
    F, I, _ = kc.place(fem_comp, insert, pose_T)          # seated component, tibial frame
    sh = getattr(kc.place, "last", {})
    shift = np.array([sh.get("settle_dx_mm", 0.0), sh.get("seat_dy_mm", 0.0), sh.get("settle_dz_mm", 0.0)])
    Tinv = np.linalg.inv(pose_T)

    def to_tib(P_fc_m):                                    # femoral_cond frame (m) -> tibial mm
        return (P_fc_m @ Tinv[:3, :3].T + Tinv[:3, 3]) * 1000 + shift

    # --- femur bone segment ------------------------------------------------- #
    femur = pv.read(g / f"{side}_femur_tet.vtu") if (g / f"{side}_femur_tet.vtu").exists() \
        else pv.read(g / f"femur_{side}_tet.vtu")
    femur = femur.cast_to_unstructured_grid().copy()
    femur.points = femur.points - np.array([0, femur_offset_y, 0])   # femur -> femoral_cond frame
    femur.points = to_tib(femur.points)
    comp_s = F.extract_surface(algorithm="dataset_surface").triangulate()
    hull = pv.PolyData(comp_s.points).delaunay_3d().extract_surface(algorithm="dataset_surface").triangulate()
    hull = kc_remesh(hull, opt.fill_edge)
    # femur long axis ~ the femoral_cond y axis expressed in the tibial frame
    ax = Tinv[:3, :3] @ np.array([0, 1.0, 0])
    joint = F.points.mean(axis=0)
    c = _centroids(femur)
    along = (c - joint) @ ax
    keep = (along < opt.len_femur) & (along > -60)
    keep &= ~_inside(c, hull)                                   # replaced by the box-cut fill
    shaft = _keep(femur, keep)

    # box-cut fill: hull minus component, only where the component wraps it (cavity)
    fill = _tet(hull, opt.fill_edge)
    cf = _centroids(fill)
    in_comp = _inside(cf, comp_s)
    cav = ~in_comp
    cav &= _ray_hits(comp_s, cf, -ax)                          # component below (distal)
    fill = _keep(fill, cav)

    # --- tibia bone segment --------------------------------------------------- #
    tib = pv.read(g / f"tibia_{side}_tet.vtu").cast_to_unstructured_grid().copy()
    tib.points = tib.points * 1000
    tray_g = (tray.cast_to_unstructured_grid().copy() if tray is not None else None)
    tray_g.points = tray_g.points * 1000
    tp = tray_g.points
    # underside of the tray plate: lowest 0.5 mm slice whose ML width is ~full plate width
    full = np.ptp(tp[:, 2])
    y_cut = None
    for y in np.arange(tp[:, 1].min(), tp[:, 1].max(), 0.5):
        sl = tp[(tp[:, 1] >= y) & (tp[:, 1] < y + 0.5)]
        if len(sl) > 3 and np.ptp(sl[:, 2]) > 0.85 * full:
            y_cut = float(y)
            break
    ct = _centroids(tib)
    tray_s = tray_g.extract_surface(algorithm="dataset_surface").triangulate()
    keep = (ct[:, 1] < y_cut) & (ct[:, 1] > y_cut - opt.len_tibia) & ~_inside(ct, tray_s)
    tibia = _keep(tib, keep)

    return dict(femur_shaft=shaft, femur_fill=fill, femoral_component=F, insert=I,
                tray=tray_g, tibia=tibia), dict(axis=ax.tolist(), joint=joint.tolist(),
                                                y_cut=y_cut, shift=shift.tolist())


# ----------------------------------------------------------------------------- write

def write_feb(path, parts, info, load_N, M_Nmm, opt: BoneOptions, title=""):
    names = ["femur_shaft", "femur_fill", "femoral_component", "insert", "tray", "tibia"]
    off, node_off, elem_off = {}, 0, 0
    N_xml, E_xml = [], []
    mats, doms = [], []
    ax = np.array(info["axis"]); joint = np.array(info["joint"])

    # materials: 1 cortical 2 trabecular 3 CoCr 4 UHMWPE 5 Ti 6 rigid cap
    mats = [
        f'<material id="1" name="cortical" type="isotropic elastic"><density>1e-9</density><E>{opt.E_cortical}</E><v>{opt.nu_bone}</v></material>',
        f'<material id="2" name="trabecular" type="isotropic elastic"><density>1e-9</density><E>{opt.E_trabecular}</E><v>{opt.nu_bone}</v></material>',
        f'<material id="3" name="CoCr" type="isotropic elastic"><density>1e-9</density><E>{opt.E_cocr}</E><v>{opt.nu_cocr}</v></material>',
        f'<material id="4" name="UHMWPE" type="neo-Hookean"><density>1e-9</density><E>{opt.E_uhmwpe}</E><v>{opt.nu_uhmwpe}</v></material>',
        f'<material id="5" name="Ti" type="isotropic elastic"><density>1e-9</density><E>{opt.E_ti}</E><v>{opt.nu_ti}</v></material>',
    ]
    blocks = []                                              # (block name, mat name, tets(global))
    gpts = []
    meta = {}
    for n in names:
        g = parts[n]
        off[n] = node_off
        gpts.append(g.points)
        t = g.cells_dict[TET] + node_off
        if n in ("femur_shaft", "femur_fill", "tibia"):
            # cortical shell vs trabecular core by distance to the bone's own surface
            s = g.extract_surface(algorithm="dataset_surface")
            c = _centroids(g)
            d = np.abs(pv.PolyData(c).compute_implicit_distance(s)["implicit_distance"])
            cort = d < opt.cortex_mm
            if n == "femur_fill":
                cort[:] = False                              # cut cancellous bone under the component
            if n == "femur_shaft":
                cap = (c - joint) @ ax > opt.len_femur - opt.cap_mm
                blocks.append((f"{n}_cap", "cap", t[cap]))
                cort &= ~cap
                trab = ~cort & ~cap
            else:
                trab = ~cort
            blocks.append((f"{n}_cortical", "cortical", t[cort]))
            blocks.append((f"{n}_trabecular", "trabecular", t[trab]))
        else:
            blocks.append((n, {"femoral_component": "CoCr", "insert": "UHMWPE", "tray": "Ti"}[n], t))
        node_off += g.n_points
    P = np.vstack(gpts)
    cap_nodes = np.unique(next(b[2] for b in blocks if b[0] == "femur_shaft_cap"))
    # Reference point of the loaded cap: directly ABOVE the knee (insert centre in x/z) at
    # cap height, so the applied force acts along a line through the contact. Using the
    # cap centroid instead put the force ~50 mm off the contact at 28 deg flexion, and the
    # locked cap rotations then bent the shaft like a cantilever (stress peak at the cap).
    ins = parts["insert"].points
    com = P[cap_nodes].mean(axis=0)
    com[0], com[2] = ins[:, 0].mean(), ins[:, 2].mean()
    mats.append(f'<material id="6" name="cap" type="rigid body"><density>1e-9</density><center_of_mass>{com[0]:.4f},{com[1]:.4f},{com[2]:.4f}</center_of_mass></material>')

    nodes = "\n".join(f'\t\t\t<node id="{i+1}">{p[0]:.5f},{p[1]:.5f},{p[2]:.5f}</node>' for i, p in enumerate(P))
    el_xml, eid = [], 0
    for bname, mname, t in blocks:
        if not len(t):
            continue
        rows = []
        for tt in t:
            eid += 1
            rows.append(f'\t\t\t<elem id="{eid}">{tt[0]+1},{tt[1]+1},{tt[2]+1},{tt[3]+1}</elem>')
        el_xml.append(f'\t\t<Elements type="tet4" name="{bname}">\n' + "\n".join(rows) + '\n\t\t</Elements>')
        doms.append(f'\t\t<SolidDomain name="{bname}" mat="{mname}"/>')

    def surf(name, part, keep=None):
        f, n_, c = _surface_tris(parts[part])
        m = keep(n_, c) if keep else np.ones(len(f), bool)
        f = f[m] + off[part]
        meta[name] = f.tolist()
        return (f'\t\t<Surface name="{name}">\n' + "\n".join(
            f'\t\t\t<tri3 id="{i+1}">{a+1},{b+1},{c_+1}</tri3>' for i, (a, b, c_) in enumerate(f))
                + '\n\t\t</Surface>')

    y_ins_top = parts["insert"].points[:, 1].max()
    surfaces = [
        surf("insert_top", "insert", lambda n, c: n[:, 1] > 0.2),
        surf("comp_outer", "femoral_component", lambda n, c: n[:, 1] < -0.1),
        surf("insert_bottom", "insert", lambda n, c: n[:, 1] < -0.5),
        surf("tray_all", "tray"),
        surf("tibia_all", "tibia"),
        surf("comp_all", "femoral_component"),
        surf("fill_all", "femur_fill"),
        surf("shaft_all", "femur_shaft"),
    ]
    base = np.where(parts["tibia"].points[:, 1] < parts["tibia"].points[:, 1].min() + 1.0)[0] + off["tibia"]

    def tie(name, prim, sec, tol=1.5):
        return (f'\t\t<contact name="{name}" surface_pair="{name}" type="tied-elastic">\n'
                f'\t\t\t<laugon>0</laugon><tolerance>0.2</tolerance><gaptol>-1</gaptol>'
                f'<penalty>1</penalty><auto_penalty>1</auto_penalty><symmetric_stiffness>{int(opt.symmetric)}</symmetric_stiffness>'
                f'<search_tol>0.01</search_tol><search_radius>{tol}</search_radius>\n'
                f'\t\t</contact>'), (f'\t\t<SurfacePair name="{name}"><primary>{prim}</primary>'
                                     f'<secondary>{sec}</secondary></SurfacePair>')

    ties = [tie("tie_insert_tray", "insert_bottom", "tray_all", 1.0),
            tie("tie_tray_tibia", "tibia_all", "tray_all", 4.0),
            tie("tie_fill_comp", "fill_all", "comp_all", 2.0),
            tie("tie_shaft_fill", "fill_all", "shaft_all", 4.0),
            tie("tie_shaft_comp", "shaft_all", "comp_all", 2.0)]
    pairs = [p for _, p in ties] + [
        '\t\t<SurfacePair name="tf_contact"><primary>insert_top</primary><secondary>comp_outer</secondary></SurfacePair>']
    contacts = [c for c, _ in ties] + [
        '\t\t<contact name="tibiofemoral" surface_pair="tf_contact" type="sliding-elastic">'
        f'<laugon>0</laugon><tolerance>0.2</tolerance><penalty>1</penalty><auto_penalty>1</auto_penalty>'
        f'<two_pass>0</two_pass><fric_coeff>0</fric_coeff><search_radius>1</search_radius>'
        f'<symmetric_stiffness>{int(opt.symmetric)}</symmetric_stiffness><seg_up>0</seg_up></contact>']

    fixed = dict(Rx_dof=0 if opt.free_ap_ml else 1, Ry_dof=0, Rz_dof=0 if opt.free_ap_ml else 1,
                 Ru_dof=0 if opt.free_varus else 1, Rv_dof=1, Rw_dof=1)
    loads = [("Fy", "Ry", load_N[1])]
    if opt.free_ap_ml:
        loads += [("Fx", "Rx", load_N[0]), ("Fz", "Rz", load_N[2])]
    if opt.free_varus:
        loads += [("Mx", "Ru", M_Nmm)]
    rl = "\n".join(
        f'\t\t<rigid_load name="{n}" type="{"rigid_force" if d in ("Rx","Ry","Rz") else "rigid_moment"}">'
        f'<rb>cap</rb><dof>{d}</dof><value lc="1">{v:.4f}</value>'
        + ('<load_type>0</load_type>' if d in ("Rx", "Ry", "Rz") else '') + '</rigid_load>'
        for n, d, v in loads)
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
			<max_retries>10</max_retries><opt_iter>15</opt_iter>
			<dtmin>{dt/100}</dtmin><dtmax>{dt}</dtmax><aggressiveness>0</aggressiveness><cutback>0.5</cutback>
		</time_stepper>
	</Control>
	<Material>
		{chr(10).join(chr(9)*2 + m for m in mats)}
	</Material>
	<Mesh>
		<Nodes name="all">
{nodes}
		</Nodes>
{chr(10).join(el_xml)}
{chr(10).join(surfaces)}
		<NodeSet name="tibia_base">{",".join(str(i+1) for i in base)}</NodeSet>
{chr(10).join(pairs)}
	</Mesh>
	<MeshDomains>
{chr(10).join(doms)}
	</MeshDomains>
	<Boundary>
		<bc name="fix_tibia" node_set="tibia_base" type="zero displacement"><x_dof>1</x_dof><y_dof>1</y_dof><z_dof>1</z_dof></bc>
	</Boundary>
	<Rigid>
		<rigid_bc name="fix_cap" type="rigid_fixed"><rb>cap</rb>{"".join(f"<{k}>{v}</{k}>" for k, v in fixed.items())}</rigid_bc>
{rl}
	</Rigid>
	<Contact>
{chr(10).join(contacts)}
	</Contact>
	<LoadData>
		<load_controller id="1" name="ramp" type="loadcurve"><interpolate>SMOOTH</interpolate><points><pt>0,0</pt><pt>1,1</pt></points></load_controller>
	</LoadData>
	<Output>
		<plotfile type="febio">
			<var type="displacement"/><var type="stress"/><var type="Lagrange strain"/>
			<var type="contact pressure"/><var type="contact gap"/><var type="rigid force"/>
		</plotfile>
		<logfile>
			<node_data data="ux;uy;uz" file="nodes_u.txt" delim=","/>
			<element_data data="sx;sy;sz;sxy;syz;sxz;Ex;Ey;Ez;Exy;Eyz;Exz" file="elem_se.txt" delim=","/>
			<face_data data="contact pressure" surface="insert_top" file="contact_pressure.txt" delim=","/>
		</logfile>
	</Output>
</febio_spec>
'''
    Path(path).write_text(xml)
    eranges, k = {}, 0
    for bname, _, t in blocks:
        if len(t):
            eranges[bname] = [k, k + len(t)]
            k += len(t)
    meta.update(n_nodes=int(len(P)), node_offsets=off, elem_ranges=eranges,
                load_N=list(map(float, load_N)), M_Nmm=float(M_Nmm), options=asdict(opt))
    Path(path).with_suffix(".json").write_text(json.dumps(meta))
    return path


# ----------------------------------------------------------------------------- post

def postprocess(feb, parts, side="l"):
    feb = Path(feb); d = feb.parent
    meta = json.loads(feb.with_suffix(".json").read_text())
    u = kc._last_block(d / "nodes_u.txt")[:, 1:4]
    names = ["femur_shaft", "femur_fill", "femoral_component", "insert", "tray", "tibia"]
    P0 = np.vstack([parts[n].points for n in names])
    P = P0 + u[: len(P0)]
    # contact on the insert
    faces = np.array(meta["insert_top"])
    tri = P[faces]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    cen = tri.mean(axis=1)
    cp = kc._last_block(d / "contact_pressure.txt")[:, 1]
    inc = cp > 1e-3
    I0 = parts["insert"].points
    zmid = 0.5 * (I0[:, 2].min() + I0[:, 2].max())
    medial = (cen[:, 2] > zmid) if side == "l" else (cen[:, 2] < zmid)
    Fn = cp * area
    se = kc._last_block(d / "elem_se.txt")[:, 1:]
    s, E = se[:, :6], se[:, 6:]
    sx, sy, sz, sxy, syz, sxz = s.T
    vm = np.sqrt(0.5 * ((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2) + 3 * (sxy ** 2 + syz ** 2 + sxz ** 2))
    ev = np.linalg.eigvalsh(np.stack([np.stack([E[:, 0], E[:, 3], E[:, 5]], -1),
                                      np.stack([E[:, 3], E[:, 1], E[:, 4]], -1),
                                      np.stack([E[:, 5], E[:, 4], E[:, 2]], -1)], -2))
    res = dict(peak_pressure_MPa=float(cp.max()),
               mean_pressure_MPa=float((cp[inc] * area[inc]).sum() / max(area[inc].sum(), 1e-9)),
               contact_area_mm2=float(area[inc].sum()),
               medial_fraction=float(Fn[medial].sum() / max(Fn.sum(), 1e-9)),
               contact_force_total_N=float(Fn.sum()), applied_load_N=meta["load_N"])
    # vtu with everything
    G = _ug(P, np.vstack([_BLOCKS[b] for b in meta["elem_ranges"]]))
    # Region of interest: bone within roi_mm of the knee centre. The loaded cap (femur top)
    # and the fixed tibia end are boundary conditions -- their local stress peaks are
    # St-Venant artefacts, not bone loading, so they are left out of the statistics.
    roi = float(meta["options"].get("roi_mm", 60.0))
    centre = parts["insert"].points.mean(axis=0)
    in_roi = np.linalg.norm(G.cell_centers().points - centre, axis=1) < roi
    per = {}
    for b, (a, z) in meta["elem_ranges"].items():
        if "cap" in b:
            continue
        m = in_roi[a:z]
        if not m.any():
            continue
        v, e = vm[a:z][m], ev[a:z][m]
        per[b] = dict(p99_vonmises_MPa=float(np.percentile(v, 99)), peak_vonmises_MPa=float(v.max()),
                      p99_max_principal_microstrain=float(np.percentile(e[:, 2], 99) * 1e6),
                      p1_min_principal_microstrain=float(np.percentile(e[:, 0], 1) * 1e6))
    res["parts"] = per
    res["roi_mm"] = roi
    G.cell_data["in_roi"] = in_roi.astype(np.uint8)
    G.cell_data["von_mises_MPa"] = vm
    G.cell_data["E_max_principal"] = ev[:, 2]
    G.cell_data["E_min_principal"] = ev[:, 0]
    G.cell_data["block"] = np.concatenate([np.full(z - a, i) for i, (a, z) in enumerate(meta["elem_ranges"].values())])
    G.save(d / "model_result.vtu")
    top = pv.PolyData.from_regular_faces(P, faces); top.cell_data["contact_pressure_MPa"] = cp
    top.save(d / "insert_contact_pressure.vtp")
    (d / "summary.json").write_text(json.dumps(res, indent=2))
    return res, top, G


_BLOCKS = {}


def run_instant(out_dir, geom_dir, osim, side, knee_angle_rad, knee_add_rad, F_N, M_Nm,
                opt: BoneOptions = BoneOptions(), exe="febio4", label="", run=True, log=print):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    pose = kc.knee_pose_from_osim(osim, side)
    parts, info = build_parts(geom_dir, osim, side, pose(knee_angle_rad, knee_add_rad), opt)
    log("    parts: " + ", ".join(f"{k} {v.n_cells} tets" for k, v in parts.items()))
    feb = write_feb(out / "model.feb", parts, info, F_N, M_Nm * 1000, opt,
                    title=f"{label} bone model, knee {np.degrees(knee_angle_rad):.1f} deg")
    # remember block tets for post (same order as written)
    _BLOCKS.clear()
    _reblock(parts, opt, info)
    res = dict(label=label, knee_angle_deg=float(np.degrees(knee_angle_rad)), **info)
    if not run:
        return res
    r = kc.run_febio(feb, exe)
    res["febio"] = r
    if r["ok"]:
        s, top, _ = postprocess(feb, parts, side)
        res.update(s)
        kc.plot_pressure(top, f"{label} (bone model) peak {s['peak_pressure_MPa']:.1f} MPa",
                         out / "contact_pressure.png")
    (out / "instant.json").write_text(json.dumps(res, indent=2, default=str))
    return res


def _reblock(parts, opt, info):
    """Recompute the element blocks exactly as write_feb did (for post-processing)."""
    names = ["femur_shaft", "femur_fill", "femoral_component", "insert", "tray", "tibia"]
    ax = np.array(info["axis"]); joint = np.array(info["joint"])
    node_off = 0
    for n in names:
        g = parts[n]
        t = g.cells_dict[TET] + node_off
        if n in ("femur_shaft", "femur_fill", "tibia"):
            s = g.extract_surface(algorithm="dataset_surface")
            c = _centroids(g)
            dd = np.abs(pv.PolyData(c).compute_implicit_distance(s)["implicit_distance"])
            cort = dd < opt.cortex_mm
            if n == "femur_fill":
                cort[:] = False
            if n == "femur_shaft":
                cap = (c - joint) @ ax > opt.len_femur - opt.cap_mm
                _BLOCKS[f"{n}_cap"] = t[cap]
                cort &= ~cap
                trab = ~cort & ~cap
            else:
                trab = ~cort
            _BLOCKS[f"{n}_cortical"] = t[cort]
            _BLOCKS[f"{n}_trabecular"] = t[trab]
        else:
            _BLOCKS[n] = t
        node_off += g.n_points
