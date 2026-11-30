"""Refit the 020b patella correction (pyosim; ~1 min). Writes coef_020b.json next to this file.

    python fit_020b.py [--src GPK_v4_020.osim]
"""
import argparse, json, os, sys
import numpy as np
from scipy.optimize import least_squares
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, *[".."] * 6)))   # repo root (C:\Git\bioscout)
from bioscout.pyosim.model import Model
from bioscout.pyosim.muscles import Paths
from make_020b import apply, AX

MUS = {"vaslat": "vastus_lateralis", "vasint": "vastus_intermedius",
       "vasmed": "vastus_medialis", "recfem": "rectus_femoris"}
LIM = {"rotation1": np.radians(10), "translation1": 0.005, "translation2": 0.005}
XR = np.radians(np.linspace(-145, 10, 30))


def literature(csv):
    lit = {}
    for l in open(csv):
        p = l.strip().split(",")
        if len(p) > 8 and p[0] == "moment_arm" and p[2] == "knee_angle" and p[4] == "ChenFranklin2024" \
                and p[1] in MUS.values():
            lit.setdefault(p[1], []).append((float(p[6]), -float(p[7]) * 10, float(p[8]) * 10))  # deg, mm, SD mm
    return {k: np.array(v) for k, v in lit.items()}


def knee_ma(txt, lit, side="r", tmp="_fit_tmp.osim"):
    fn = os.path.join(HERE, tmp); open(fn, "w", encoding="utf-8").write(txt)
    m = Model(fn); p = Paths(m, fn); os.remove(fn)
    out = {}
    for s, l in MUS.items():
        Q = np.zeros((len(lit[l]), len(m.coord_order)))
        Q[:, m.coord_order.index(f"knee_angle_{side}")] = np.radians(lit[l][:, 0])
        _, R = p.moment_arms(p.kin.couple(Q), [f"knee_angle_{side}"])
        out[s] = R[:, 0, p.names.index(f"{s}_{side}")] * 1000
    return out


def unpack(v):
    return {ax: v[3 * k:3 * k + 3] * (1 if ax == "rotation1" else 0.01) for k, ax in enumerate(AX)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "GPK_v4_020.osim"))
    ap.add_argument("--lit", default=os.path.join(HERE, *[".."] * 4, "model", "inspect", "validation",
                                                  "literature_moment_arms.csv"))
    a = ap.parse_args()
    txt = open(a.src, encoding="utf-8").read(); lit = literature(a.lit)

    def res(v):
        c = unpack(v); r = knee_ma(apply(txt, c, sides=("r",)), lit)
        e = np.concatenate([r[s] - lit[l][:, 1] for s, l in MUS.items()])
        pen = np.concatenate([np.maximum(0, np.abs(np.polyval(c[ax], XR)) / LIM[ax] - 1) * 30 for ax in AX])
        return np.concatenate([e, pen])

    r = least_squares(res, np.zeros(9), diff_step=1e-3, max_nfev=200)
    c = unpack(r.x)
    json.dump({ax: c[ax].tolist() for ax in AX} | {"note": "np.polyval coefficients in knee angle (rad); "
               "rotation1 in rad, translations in m; added to the GPK_v4_020 fem_pat splines"},
              open(os.path.join(HERE, "coef_020b.json"), "w"), indent=1)
    rr = knee_ma(apply(txt, c, sides=("r",)), lit)
    for s, l in MUS.items():
        print(f"{s}: RMSE {np.sqrt(np.mean((rr[s] - lit[l][:, 1]) ** 2)):.1f} mm")


if __name__ == "__main__":
    main()
