"""osim2febio -- turn an OpenSim model's Geometry folder into FEBio-ready geometry.

For every <Mesh> attached to a body (directly or through PhysicalOffsetFrames) it:
  1. reads the .vtp/.stl/.obj, applies the Mesh scale_factors and the offset-frame
     transforms, so every part is expressed in its BODY frame (what OpenSim uses);
  2. repairs it (closes holes, removes self-intersections -> watertight manifold);
  3. isotropic remesh (Botsch-Kobbelt) to near-equilateral triangles (target edge length per part);
  4. light Taubin smoothing (volume-preserving, no shrinkage);
  5. optionally tet-meshes it (TetGen, quality-constrained);
and writes geometry_febio/:
  <part>.stl            clean surface, metres, body frame
  <part>_tet.vtu        tet mesh (if --tet)
  <part>.feb            FEBio 4 <Mesh> fragment (Nodes / Elements / Surface)
  manifest.json         part -> body, source file, frame transform, quality stats
  report.csv            before/after: vertices, open edges, manifold, min angle, volume

Usage
  bioscout model febio-geometry MODEL.osim [--out DIR] [--bodies femur_l tibia_l]
                       [--edge 0.004] [--edge-map fem_cond.vtp=0.0012 tib_plat.vtp=0.0012]
                       [--tet] [--units mm]
Works on generic and scaled models (scaled models carry the scale_factors).
Needs: numpy, pyvista, pymeshfix, gpytoolbox, tetgen, meshio (pip install ...).
"""
from __future__ import annotations

import argparse
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pyvista as pv

# ----------------------------------------------------------------------------- osim parsing

def _vec(txt, n=3, default=0.0):
    if txt is None:
        return np.full(n, default)
    return np.array([float(v) for v in txt.split()][:n])


def _rot_xyz(o):
    """OpenSim body-fixed X-Y-Z rotation sequence -> 3x3."""
    cx, cy, cz = np.cos(o)
    sx, sy, sz = np.sin(o)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rx @ ry @ rz


def _T(translation, orientation):
    T = np.eye(4)
    T[:3, :3] = _rot_xyz(orientation)
    T[:3, 3] = translation
    return T


def collect_meshes(osim: Path):
    """Return [{part, body, file, scale, T_body}] for every Mesh in the BodySet."""
    root = ET.parse(osim).getroot()
    out = []
    for body in root.iter("Body"):
        bname = body.get("name")

        def walk(node, T):
            ag = node.find("attached_geometry")
            if ag is not None:
                for m in ag.findall("Mesh"):
                    f = m.findtext("mesh_file")
                    if f:
                        out.append(dict(part=m.get("name"), body=bname, file=f.strip(),
                                         scale=_vec(m.findtext("scale_factors"), default=1.0).tolist(),
                                         T_body=T.tolist()))
            comps = node.find("components")
            if comps is not None:
                for pof in comps.findall("PhysicalOffsetFrame"):
                    Tc = T @ _T(_vec(pof.findtext("translation")), _vec(pof.findtext("orientation")))
                    walk(pof, Tc)

        walk(body, np.eye(4))
    return out


def find_geometry(fname, osim: Path, extra=()):
    for d in [osim.parent / "Geometry", osim.parent, *map(Path, extra)]:
        p = d / fname
        if p.exists():
            return p
    return None

# ----------------------------------------------------------------------------- mesh cleaning

def stats(m: pv.PolyData):
    m = m.triangulate()
    q = m.cell_quality("min_angle")["min_angle"] if m.n_cells else np.array([0])
    closed = m.n_open_edges == 0
    return dict(n_points=m.n_points, n_cells=m.n_cells, open_edges=int(m.n_open_edges),
                manifold=bool(m.is_manifold), min_angle_deg=round(float(np.min(q)), 2),
                p5_angle_deg=round(float(np.percentile(q, 5)), 2),
                volume_m3=float(m.volume) if closed else None)


def _fix_one(m):
    import pymeshfix
    fix = pymeshfix.MeshFix(m.points, m.faces.reshape(-1, 4)[:, 1:])
    fix.repair(joincomp=True, remove_smallest_components=True)
    return pv.PolyData.from_regular_faces(fix.points, fix.faces)


def pieces(m: pv.PolyData, min_frac=0.002):
    """Connected pieces of a file (toes, vertebrae, both plateaus...), crumbs dropped."""
    m = m.triangulate().clean()
    parts = [p.extract_surface(algorithm="dataset_surface").triangulate().clean()
             for p in m.split_bodies()]
    total = sum(p.area for p in parts) or 1.0
    keep = [p for p in parts if p.n_cells >= 4 and p.area >= min_frac * total]
    return keep or [m]


def repair(m: pv.PolyData) -> pv.PolyData:
    """Watertight, no self-intersections (one piece)."""
    return _fix_one(m.triangulate().clean())


def remesh(m: pv.PolyData, edge: float, iters: int = 20) -> pv.PolyData:
    """Isotropic remeshing (Botsch & Kobbelt) to a target edge length (m).
    Gives near-equilateral triangles (min angle ~35 deg), which TetGen and
    FEBio contact both need."""
    import gpytoolbox as gp
    V = np.asarray(m.points, float)
    F = m.faces.reshape(-1, 4)[:, 1:].astype(np.int32)
    V2, F2 = gp.remesh_botsch(V, F, iters, edge, True)
    return pv.PolyData.from_regular_faces(V2, F2)


def clean_piece(m, edge, smooth_iter=10):
    m = repair(m)                                         # watertight, no self-intersections
    e = min(edge, np.sqrt(max(m.area, 1e-12)) / 6)        # small bones keep >= ~100 triangles
    m = remesh(m, e)                                      # uniform, well-shaped triangles
    s = m.smooth_taubin(n_iter=smooth_iter, pass_band=0.1)  # remove facet ridges of low-poly bones
    s = s if s.n_open_edges == 0 else m
    return repair(s)                                      # guarantee no self-intersection


def clean_surface(m, edge, smooth_iter=10):
    """Each connected piece cleaned on its own (merging first makes touching
    pieces intersect); returns the list of clean closed pieces."""
    out = []
    for p in pieces(m):
        try:
            out.append(clean_piece(p, edge, smooth_iter))
        except Exception as ex:
            print(f"    piece skipped: {ex}")
    return out


def tet(surfs, edge: float):
    """TetGen each closed piece, merge into one grid (pieces stay disconnected)."""
    import tetgen
    grids = []
    for m in surfs:
        tg = tetgen.TetGen(m)
        vol = (edge ** 3) / (6 * np.sqrt(2))              # regular tet of edge `edge`
        tg.tetrahedralize(order=1, mindihedral=10, minratio=1.5, maxvolume=vol * 2, quality=True)
        grids.append(tg.grid)
    return grids[0] if len(grids) == 1 else pv.merge(grids, merge_points=False)


# ----------------------------------------------------------------------------- FEBio output

def write_feb_fragment(path, part, surf, grid=None, scale=1.0, node0=1, elem0=1):
    """FEBio 4 <Mesh> fragment. Tet mesh -> Elements tet4 + outer Surface;
    surface only -> tri3 shell-free Surface for a rigid body (use as rigid shell)."""
    L = ['<Mesh>']
    if grid is not None:
        pts, cells = grid.points * scale, grid.cells_dict[pv.CellType.TETRA]
        L.append(f'  <Nodes name="{part}">')
        L += [f'    <node id="{node0+i}">{p[0]:.6g},{p[1]:.6g},{p[2]:.6g}</node>' for i, p in enumerate(pts)]
        L.append('  </Nodes>')
        L.append(f'  <Elements type="tet4" name="{part}">')
        L += [f'    <elem id="{elem0+i}">{",".join(str(node0+j) for j in c)}</elem>' for i, c in enumerate(cells)]
        L.append('  </Elements>')
        # outer surface faces mapped back onto the tet nodes
        s = grid.extract_surface(pass_pointid=True, algorithm="dataset_surface")
        ids = s["vtkOriginalPointIds"]
        faces = s.faces.reshape(-1, 4)[:, 1:]
        L.append(f'  <Surface name="{part}_surf">')
        L += [f'    <tri3 id="{i+1}">{",".join(str(node0+ids[j]) for j in f)}</tri3>' for i, f in enumerate(faces)]
        L.append('  </Surface>')
    else:
        pts = surf.points * scale
        faces = surf.faces.reshape(-1, 4)[:, 1:]
        L.append(f'  <Nodes name="{part}">')
        L += [f'    <node id="{node0+i}">{p[0]:.6g},{p[1]:.6g},{p[2]:.6g}</node>' for i, p in enumerate(pts)]
        L.append('  </Nodes>')
        L.append(f'  <Elements type="tri3" name="{part}">')
        L += [f'    <elem id="{elem0+i}">{",".join(str(node0+j) for j in f)}</elem>' for i, f in enumerate(faces)]
        L.append('  </Elements>')
        L.append(f'  <Surface name="{part}_surf">')
        L += [f'    <tri3 id="{i+1}">{",".join(str(node0+j) for j in f)}</tri3>' for i, f in enumerate(faces)]
        L.append('  </Surface>')
    L.append('</Mesh>')
    Path(path).write_text("\n".join(L) + "\n")

# ----------------------------------------------------------------------------- driver

SKIP = {"sphere"}          # marker/wrap display spheres, not anatomy

DEFAULT_EDGE = {           # metres; contact surfaces get a fine mesh
    "fem_cond.vtp": 0.0012,
    "tib_plat.vtp": 0.0012,
}


def run(osim, out=None, bodies=None, edge=0.004, edge_map=None, do_tet=False,
        units="m", geometry_dirs=()):
    osim = Path(osim)
    out = Path(out) if out else osim.parent / "geometry_febio"
    out.mkdir(parents=True, exist_ok=True)
    edge_map = {**DEFAULT_EDGE, **(edge_map or {})}
    scale = 1000.0 if units == "mm" else 1.0
    manifest, report = [], []
    items = collect_meshes(osim)
    bodies_per_file = {}
    for it in items:
        bodies_per_file.setdefault(it["file"], set()).add(it["body"])
    for item in items:
        if Path(item["file"]).stem in SKIP:
            continue
        if bodies and item["body"] not in bodies:
            continue
        src = find_geometry(item["file"], osim, geometry_dirs)
        if src is None:
            print(f"  ! {item['file']} not found, skipped")
            continue
        m = pv.read(src).extract_surface(algorithm="dataset_surface").triangulate()
        m.points = m.points * np.asarray(item["scale"])
        T = np.asarray(item["T_body"])
        m.points = m.points @ T[:3, :3].T + T[:3, 3]           # -> body frame
        before = stats(m)
        e = edge_map.get(item["file"], edge) * float(np.mean(item["scale"]))
        surfs = clean_surface(m, e)
        if not surfs:
            print(f"  ! {item['file']}: nothing survived cleaning")
            continue
        s = surfs[0] if len(surfs) == 1 else pv.merge(surfs, merge_points=False)
        after = stats(s)
        stem = Path(item["file"]).stem
        # name by geometry file (l_femur, tib_plat...); a file shared by several
        # bodies (fem_cond.vtp on femoral_cond_l/_r) is named by its body instead
        part = stem if len(bodies_per_file[item["file"]]) == 1 else item["body"]
        s_out = s.copy(); s_out.points = s_out.points * scale
        s_out.save(out / f"{part}.stl")
        grid = None
        if do_tet:
            try:
                grid = tet(surfs, e)
                g = grid.copy(); g.points = g.points * scale
                g.save(out / f"{part}_tet.vtu")
                after["n_tets"] = int(grid.n_cells)
            except Exception as ex:
                print(f"  ! tet {part}: {ex}")
        after["n_pieces"] = len(surfs)
        write_feb_fragment(out / f"{part}.feb", part, s, grid, scale)
        manifest.append(dict(part=part, body=item["body"], source=str(src.name),
                             frame="body", units=units, scale_factors=item["scale"],
                             T_body_from_mesh=item["T_body"], edge_m=e))
        report.append(dict(part=part, body=item["body"], source=src.name,
                           **{f"in_{k}": v for k, v in before.items()},
                           **{f"out_{k}": v for k, v in after.items()}))
        print(f"  {part:28s} {before['n_points']:6d} -> {after['n_points']:6d} pts  "
              f"open {before['open_edges']:3d}->{after['open_edges']}  "
              f"minang {before['min_angle_deg']:5.1f}->{after['min_angle_deg']:5.1f}"
              + (f"  tets {after['n_tets']}" if 'n_tets' in after else ""))
    (out / "manifest.json").write_text(json.dumps(dict(model=osim.name, parts=manifest), indent=2))
    if report:
        keys = sorted({k for r in report for k in r}, key=lambda k: (k not in ("part", "body", "source"), k))
        with open(out / "report.csv", "w", newline="") as f:
            w = csv.DictWriter(f, keys); w.writeheader(); w.writerows(report)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("osim")
    ap.add_argument("--out")
    ap.add_argument("--bodies", nargs="*")
    ap.add_argument("--edge", type=float, default=0.004, help="default target edge length (m)")
    ap.add_argument("--edge-map", nargs="*", default=[], help="file.vtp=edge_m overrides")
    ap.add_argument("--tet", action="store_true", help="also tet-mesh every part")
    ap.add_argument("--units", choices=["m", "mm"], default="m")
    ap.add_argument("--geometry-dir", nargs="*", default=[])
    a = ap.parse_args()
    em = {k: float(v) for k, v in (s.split("=") for s in a.edge_map)}
    print(run(a.osim, a.out, a.bodies, a.edge, em, a.tet, a.units, a.geometry_dir))


if __name__ == "__main__":
    main()
