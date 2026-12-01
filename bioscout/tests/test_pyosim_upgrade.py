"""pyosim.upgrade: an OpenSim 3.x model upgraded to 4.x gives the same kinematics and muscle paths as
OpenSim's own 4.x save of the same model (Rajagopal2015 3.x vs Rajagopal_DeepHipMuscles 4.x)."""
import os
import shutil
import tempfile
import xml.etree.ElementTree as ET

import numpy as np

from bioscout.pyosim.model import Model
from bioscout.pyosim.upgrade import is_old, v4_path

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD = os.path.join(HERE, "models", "generic", "Rajagopal2015", "Rajagopal2015.osim")
REF = os.path.join(HERE, "models", "generic", "FBM_DeepHipMuscles", "Rajagopal_DeepHipMuscles.osim")
REROUTED = {"piri_r", "piri_l"}          # edited on purpose in the DeepHip model


def _paths(f):
    out = {}
    for m in ET.parse(f).getroot().iter():
        g = m.find("GeometryPath")
        if g is not None:
            out[m.get("name")] = [((p.findtext("socket_parent_frame") or "").split("/")[-1],
                                   np.array(p.findtext("location").split(), float))
                                  for p in g.find("PathPointSet/objects")]
    return out


def test_upgrade_matches_opensim_4():
    d = tempfile.mkdtemp()
    old = shutil.copy(OLD, d)
    a = Model(old)
    assert a.path == v4_path(old) and os.path.isfile(a.path) and not is_old(a.path)
    b = Model(REF)
    assert a.coord_order == b.coord_order and a.free == b.free
    rng = np.random.default_rng(0)
    for _ in range(30):
        q = {n: (0.1 * rng.standard_normal() if a.coords[n].translational else 0.6 * rng.uniform(*a.coords[n].range))
             for n in a.coord_order}
        Ta, Tb = a.body_transforms(q), b.body_transforms(q)
        for n in Tb:
            assert np.allclose(Ta[n][0], Tb[n][0], atol=1e-5) and np.allclose(Ta[n][1], Tb[n][1], atol=1e-5), n
    A, B = _paths(a.path), _paths(REF)
    for n in set(A) & set(B) - REROUTED:
        assert len(A[n]) == len(B[n]), n
        for (fa, pa), (fb, pb) in zip(A[n], B[n]):
            assert fa == fb and np.allclose(pa, pb, atol=1e-9), n
    assert Model(old).path == a.path          # second load reuses the _v4 file
