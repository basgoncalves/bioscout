"""Bone meshes of a model, small enough to embed in a summary page (the pages' 3D view).

    pack(model.osim) -> {body: {"v": [x, y, z, ...] in 0.1 mm (body frame), "f": [i, j, k, ...]}}

Plain XML + numpy, no OpenSim: every ``<Mesh>`` attached to a body (directly, or through a
PhysicalOffsetFrame of that body) is read from its ASCII ``.vtp``, scaled by its
``scale_factors``, moved into the body frame and thinned by vertex clustering to about
``target`` triangles. Meshes are looked for beside the model, in its ``Geometry/`` folder and
in bioscout's generic models. A mesh that cannot be found or read is left out.
"""
from __future__ import annotations

import glob
import json
import os
import xml.etree.ElementTree as ET

import numpy as np

TARGET = 500          # triangles per mesh (25-30 meshes -> ~15 000 triangles a model)


def _rot_xyz(a):
    """Body-fixed X-Y-Z rotation, as OpenSim's <orientation>."""
    cx, cy, cz = np.cos(a); sx, sy, sz = np.sin(a)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rx @ Ry @ Rz


def _vec(txt, default):
    try:
        v = [float(x) for x in (txt or "").split()]
        return np.array(v if len(v) == 3 else default, float)
    except ValueError:
        return np.array(default, float)


def read_vtp(path):
    """(points (n, 3), triangles (m, 3)) of an ASCII VTK PolyData file; polygons are fanned."""
    root = ET.parse(path).getroot()
    piece = root.find(".//Piece")
    pts = piece.find("Points/DataArray")
    if (pts.get("format") or "ascii") != "ascii":
        raise ValueError("not an ASCII .vtp")
    P = np.array(pts.text.split(), float).reshape(-1, 3)
    polys = piece.find("Polys")
    arr = {d.get("Name"): d for d in polys.findall("DataArray")}
    conn = np.array(arr["connectivity"].text.split(), np.int64)
    offs = np.array(arr["offsets"].text.split(), np.int64)
    n = np.diff(np.concatenate([[0], offs]))
    if len(n) and (n == 3).all():
        return P, conn.reshape(-1, 3)
    tris, s = [], 0
    for k in n:
        c = conn[s:s + k]; s += k
        for j in range(1, k - 1):
            tris.append((c[0], c[j], c[j + 1]))
    return P, np.array(tris, np.int64).reshape(-1, 3)


def decimate(P, F, target=TARGET):
    """Vertex clustering on a grid, coarsened until there are at most ``target`` triangles."""
    if len(F) <= target:
        return P, F
    lo, hi = P.min(0), P.max(0)
    diag = float(np.linalg.norm(hi - lo)) or 1.0
    best = None
    for k in (48, 40, 32, 26, 22, 18, 15, 12, 10, 8, 6, 5, 4):
        cell = diag / k
        key = np.floor((P - lo) / cell).astype(np.int64)
        _, inv = np.unique(key, axis=0, return_inverse=True)
        inv = inv.ravel()
        nv = int(inv.max()) + 1
        V = np.zeros((nv, 3)); cnt = np.zeros(nv)
        np.add.at(V, inv, P); np.add.at(cnt, inv, 1)
        V /= cnt[:, None]
        T = inv[F]
        T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])]
        T = np.unique(np.sort(T, axis=1), axis=0) if len(T) else T      # two-sided shading: winding is free
        best = (V, T)
        if len(T) <= target:
            break
    V, T = best
    used = np.unique(T)
    remap = -np.ones(len(V), np.int64); remap[used] = np.arange(len(used))
    return V[used], remap[T]


def _search_dirs(model_path):
    d = os.path.dirname(os.path.abspath(model_path))
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = [d, os.path.join(d, "Geometry"), os.path.join(os.path.dirname(d), "Geometry")]
    out += sorted(glob.glob(os.path.join(here, "models", "generic", "*", "Geometry")))
    return [x for x in out if os.path.isdir(x)]


def pack(model_path, target=TARGET):
    root = ET.parse(model_path).getroot()
    dirs = _search_dirs(model_path)
    cache, out = {}, {}
    for body in root.iter("Body"):
        Vs, Fs, n0, parts, nf = [], [], 0, [], 0
        # (mesh, rotation, translation) of every mesh of this body
        items = [(m, np.eye(3), np.zeros(3)) for m in body.findall("./attached_geometry/Mesh")]
        for fr in body.iter("PhysicalOffsetFrame"):
            R, p = _rot_xyz(_vec(fr.findtext("orientation"), (0, 0, 0))), _vec(fr.findtext("translation"), (0, 0, 0))
            items += [(m, R, p) for m in fr.findall("./attached_geometry/Mesh")]
        for m, R, p in items:
            name = (m.findtext("mesh_file") or "").strip()
            if not name or not name.lower().endswith(".vtp"):
                continue
            if name not in cache:
                f = next((os.path.join(x, name) for x in dirs if os.path.isfile(os.path.join(x, name))), None)
                try:
                    if f:
                        _P, _F = read_vtp(f)       # large surfaces (ribs, pelvis, skull) keep twice the triangles
                        cache[name] = decimate(_P, _F, target * 2 if len(_F) > 8000 else target)
                    else:
                        cache[name] = None
                except Exception:                                   # noqa: BLE001 -- binary / odd file: left out
                    cache[name] = None
            if cache[name] is None:
                continue
            P, F = cache[name]
            P = (P * _vec(m.findtext("scale_factors"), (1, 1, 1))) @ R.T + p
            Vs.append(P); Fs.append(F + n0); n0 += len(P)
            parts.append([os.path.basename(name), nf]); nf += len(F)      # mesh file -> its first triangle (to hide e.g. the skull)
        if Vs:
            V = np.rint(np.vstack(Vs) * 1e4).astype(int)            # 0.1 mm
            out[body.get("name")] = {"v": V.ravel().tolist(), "f": np.vstack(Fs).ravel().astype(int).tolist(), "p": parts}
    return out


def pack_json(model_path, cache_dir=None, target=TARGET):
    """JSON text of pack(model_path); kept in ``cache_dir`` until the model file changes."""
    model_path = os.path.abspath(model_path)
    cf = None
    if cache_dir:
        cf = os.path.join(cache_dir, os.path.splitext(os.path.basename(model_path))[0] + f".meshes{target}c.json")
        try:
            if os.path.getmtime(cf) >= os.path.getmtime(model_path):
                with open(cf, encoding="utf-8") as fh:
                    return fh.read()
        except OSError:
            pass
    txt = json.dumps(pack(model_path, target), separators=(",", ":"))
    if cf:
        try:
            os.makedirs(cache_dir, exist_ok=True)
            with open(cf, "w", encoding="utf-8") as fh:
                fh.write(txt)
        except OSError:
            pass
    return txt
