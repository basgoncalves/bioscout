"""Hip ligament validation for ``bioscout model validate`` (runs only when the model has Ligaments).

For each OpenSim ``Ligament`` on the chosen side:

  * effective linear stiffness k = curve slope x pcsa_force / resting_length (N/mm), compared with the
    measured stiffness (validation/literature_ligaments.csv: Hewitt 2002 capsular ligaments,
    J Pediatr Orthop 2007 teres): ratio and whether it falls within mean +/- SD;
  * strain and force over the hip range of motion, one coordinate at a time (others at 0):
    flexion -30..120 deg, adduction -40..30 deg, rotation -40..40 deg;
  * peak force vs the failure load where one is known (teres 882 N);
  * whether it ever becomes taut within a walking range (flexion -20..40, adduction -10..10,
    rotation -15..15) -- a ligament that never loads in gait does nothing in a gait simulation;
  * total ligament moment about hip_flexion at -30..0 deg vs the late-stance passive band (Silder 2007).

Writes ligaments.csv (per ligament), ligament_checks.csv (pass / warn per check), ligament_rom.png and
ligament_moment.png into the model's validation folder. Needs ``import opensim``.
"""
from __future__ import annotations

import csv
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

LIT_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "validation", "literature_ligaments.csv")
SWEEPS = {"hip_flexion": (-30, 120), "hip_adduction": (-40, 30), "hip_rotation": (-40, 40)}
GAIT = {"hip_flexion": (-20, 40), "hip_adduction": (-10, 10), "hip_rotation": (-15, 15)}


def _lit(path=LIT_CSV):
    rows = [r for r in csv.DictReader(l for l in open(path, encoding="utf-8") if not l.startswith("#"))]
    f = lambda v: float(v) if v not in (None, "") else None
    return {(r["ligament"], r["kind"]): {k: f(r[k]) for k in ("mean", "sd", "lo", "hi", "deg_lo", "deg_hi")} | {"ref": r["ref"]}
            for r in rows}


def _ligaments(m, side):
    import opensim as osim
    fs = m.getForceSet(); out = []
    for i in range(fs.getSize()):
        L = osim.Ligament.safeDownCast(fs.get(i))
        if L is not None and L.getName().endswith(side) and L.get_appliesForce():
            out.append(L)
    return out


def _path(L):
    import opensim as osim
    for get in ("updPath", "upd_GeometryPath", "updGeometryPath", "getGeometryPath"):
        if hasattr(L, get):
            p = getattr(L, get)()
            gp = osim.GeometryPath.safeDownCast(p)
            return gp if gp is not None else p
    raise AttributeError("no GeometryPath on " + L.getName())


def _slope(L):
    """F / pcsa per unit strain in the linear region of the ligament's own force-length curve."""
    import opensim as osim
    f = L.get_force_length_curve()
    e = np.linspace(0.06, 0.10, 3)
    v = [f.calcValue(osim.Vector(1, float(x))) for x in e]
    return (v[-1] - v[0]) / (e[-1] - e[0])


def run_ligament_validation(model_path, out_dir, side="_r", lit_csv=LIT_CSV, log=print):
    """-> dict with the output paths, or None when the model has no Ligaments on ``side``."""
    import opensim as osim
    try:
        from bioscout.model.opensim_base import _quiet_model
        m = _quiet_model(str(model_path))
    except Exception:                                            # noqa: BLE001
        m = osim.Model(str(model_path))
    s = m.initSystem()
    ligs = _ligaments(m, side)
    if not ligs:
        log(f"[ligaments] no Ligament on side {side}: skipped")
        return None
    lit = _lit(lit_csv)
    cs = m.getCoordinateSet()
    hip = {c: cs.get(c + side) for c in SWEEPS if cs.contains(c + side)}
    os.makedirs(out_dir, exist_ok=True)

    def pose(vals):
        for c, q in hip.items():
            q.setValue(s, np.radians(vals.get(c, 0.0)), False)
        m.assemble(s); m.realizeVelocity(s)

    rows, checks, curves = [], [], {}
    for L in ligs:
        name = L.getName(); base = name[: -len(side)]
        L0 = L.get_resting_length(); pcsa = L.get_pcsa_force()
        k = _slope(L) * pcsa / (L0 * 1000.0)                     # N/mm
        ref = lit.get((base, "stiffness"))
        rec = {"ligament": name, "resting_length_mm": round(L0 * 1000, 1), "pcsa_force_N": round(pcsa, 1),
               "stiffness_N_per_mm": round(k, 1)}
        if ref:
            rec |= {"lit_stiffness_mean": ref["mean"], "lit_stiffness_sd": ref["sd"], "stiffness_ratio": round(k / ref["mean"], 2)}
            ok = ref["sd"] is not None and abs(k - ref["mean"]) <= ref["sd"]
            checks.append((name, "stiffness within literature mean +/- SD", "pass" if ok else "warn",
                           f"{k:.1f} N/mm vs {ref['mean']} +/- {ref['sd']} [{ref['ref']}]"))
        else:
            checks.append((name, "stiffness reference", "info", "no reference value"))
        peak, taut_gait = 0.0, False
        for c, (lo, hi) in SWEEPS.items():
            if c not in hip:
                continue
            ang = np.arange(lo, hi + 0.1, 2.0); F = []; E = []
            for a in ang:
                pose({c: a})
                l = _path(L).getLength(s)
                E.append(100 * (l / L0 - 1)); F.append(L.computeTension(s) if hasattr(L, "computeTension") else L.getTension(s))
            F = np.array(F); E = np.array(E)
            curves[(name, c)] = (ang, F, E)
            peak = max(peak, float(F.max()))
            g = (ang >= GAIT[c][0]) & (ang <= GAIT[c][1])
            taut_gait |= bool((F[g] > 1.0).any())
        rec |= {"peak_force_rom_N": round(peak, 1), "taut_in_gait_range": taut_gait}
        checks.append((name, "becomes taut within the walking range", "pass" if taut_gait else "warn",
                       "flexion -20..40, adduction -10..10, rotation -15..15 deg, one at a time"))
        fail = lit.get((base, "failure"))
        if fail:
            ok = peak < fail["mean"]
            checks.append((name, "peak force over the ROM below failure load", "pass" if ok else "warn",
                           f"{peak:.0f} N vs {fail['mean']:.0f} N [{fail['ref']}]"))
        rows.append(rec)

    # total moment about hip flexion
    mom = None
    if "hip_flexion" in hip:
        q = hip["hip_flexion"]; ang = np.arange(-30, 0.1, 1.0); M = []
        for a in ang:
            pose({"hip_flexion": a})
            M.append(sum((L.computeTension(s) if hasattr(L, "computeTension") else L.getTension(s)) * _path(L).computeMomentArm(s, q) for L in ligs))
        mom = (ang, np.array(M))
        band = lit.get(("all", "moment"))
        if band:
            sel = (ang >= band["deg_lo"]) & (ang <= band["deg_hi"])
            mag = np.abs(mom[1][sel])
            ok = bool(((mag >= band["lo"]) & (mag <= band["hi"])).any())
            checks.append(("all", "total hip-flexion moment in the late-stance passive band", "pass" if ok else "warn",
                           f"|M| {mag.min():.1f}..{mag.max():.1f} N m at {band['deg_lo']:.0f}..{band['deg_hi']:.0f} deg vs "
                           f"{band['lo']:.0f}-{band['hi']:.0f} N m [{band['ref']}]"))

    # files
    p_rows = os.path.join(out_dir, "ligaments.csv")
    keys = sorted({k for r in rows for k in r}, key=lambda k: list(rows[0]).index(k) if k in rows[0] else 99)
    with open(p_rows, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(rows)
    p_chk = os.path.join(out_dir, "ligament_checks.csv")
    with open(p_chk, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["ligament", "check", "result", "detail"]); w.writerows(checks)

    fig, ax = plt.subplots(2, len(SWEEPS), figsize=(5 * len(SWEEPS), 7), squeeze=False)
    for j, c in enumerate(SWEEPS):
        for L in ligs:
            if (L.getName(), c) not in curves:
                continue
            a, F, E = curves[(L.getName(), c)]
            ax[0, j].plot(a, F, label=L.getName()); ax[1, j].plot(a, E, label=L.getName())
            fail = lit.get((L.getName()[: -len(side)], "failure"))
            if fail:
                ax[0, j].axhline(fail["mean"], ls=":", c="k", lw=0.8)
        for i in (0, 1):
            ax[i, j].axvspan(*GAIT[c], color="0.9", zorder=0)
        ax[0, j].set_title(c + side); ax[1, j].set_xlabel("angle (deg); grey = walking range")
    ax[0, 0].set_ylabel("force (N)"); ax[1, 0].set_ylabel("strain (%)"); ax[0, -1].legend(fontsize=8)
    fig.tight_layout(); p_rom = os.path.join(out_dir, "ligament_rom.png"); fig.savefig(p_rom, dpi=110); plt.close(fig)

    p_mom = None
    if mom is not None:
        fig, a = plt.subplots(figsize=(6, 4))
        a.plot(mom[0], mom[1], "k-", label="model (all ligaments)")
        band = lit.get(("all", "moment"))
        if band:
            for sgn in (-1, 1):
                a.fill_between([band["deg_lo"], band["deg_hi"]], sgn * band["lo"], sgn * band["hi"], color="tab:green", alpha=0.2)
            a.plot([], [], color="tab:green", alpha=0.4, lw=8, label=f"late-stance passive band [{band['ref']}]")
        a.axhline(0, c="0.6", lw=0.8); a.set_xlabel(f"hip_flexion{side} (deg)"); a.set_ylabel("moment (N m)"); a.legend(fontsize=8)
        fig.tight_layout(); p_mom = os.path.join(out_dir, "ligament_moment.png"); fig.savefig(p_mom, dpi=110); plt.close(fig)

    nw = sum(1 for c in checks if c[2] == "warn")
    log(f"[ligaments] {len(ligs)} ligament(s), {nw} warning(s) -> {p_chk}")
    return {"ligaments": p_rows, "checks": p_chk, "rom": p_rom, "moment": p_mom}
