"""Maximum muscle moments: every muscle at full activation, across each joint's range.

For every lower-limb coordinate (hip flexion / adduction / rotation, knee, ankle,
subtalar) the coordinate is swept (all others at 0), each muscle is set to
activation 1 and equilibrated (velocity 0), and its moment about that coordinate,
force x moment arm, is recorded -- signed, so a flexor and an extensor show on
opposite sides of 0. One panel per coordinate; one line per muscle, coloured by
muscle group, the strongest contributors labelled; thick black = the sum of all
positive and of all negative muscle moments (the model's isometric strength in each
direction), with the literature MVC band (literature_strength.csv) where it exists.

Writes into the validation folder:
    validation_max_muscle_moments.png
    validation_max_muscle_moments.csv   peak + / - moment (N·m) and the angle of the peak,
                                        per muscle and coordinate

    python -m bioscout.model.inspect.max_moments --model GPK_v4_019.osim --out validation/GPK_v4_019

Called from run_moment_arm_inspection (STEP 6). Requires ``import opensim``.
"""
from __future__ import annotations

import argparse
import csv
import os
import re

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .core import LOG

#: coordinate -> (sweep range in deg, label of the + direction, label of the - direction)
COORDS = {
    "hip_flexion":    ((-30, 120), "flexion", "extension"),
    "hip_adduction":  ((-40, 25), "adduction", "abduction"),
    "hip_rotation":   ((-40, 40), "internal rot.", "external rot."),
    "knee_angle":     ((-120, 0), "extension", "flexion"),      # GPK/Rajagopal: flexion negative
    "ankle_angle":    ((-40, 30), "dorsiflexion", "plantarflexion"),
    "subtalar_angle": ((-20, 20), "inversion", "eversion"),
}
#: literature_strength.csv joint_action -> (coordinate, sign of that action on the coordinate)
LIT_ACTIONS = {   # name in literature_strength.csv -> (coordinate, sign on it, x sign: lit angle -> model angle)
    "Hip flexion": ("hip_flexion", 1, 1), "Hip extension": ("hip_flexion", -1, 1),
    "Hip adduction": ("hip_adduction", 1, 1), "Hip abduction": ("hip_adduction", -1, 1),
    "Hip internal rotation": ("hip_rotation", 1, 1), "Hip external rotation": ("hip_rotation", -1, 1),
    "Knee extension": ("knee_angle", 1, -1), "Knee flexion": ("knee_angle", -1, -1),   # lit: flexion +
    "Ankle dorsiflexion": ("ankle_angle", 1, 1), "Ankle plantarflexion": ("ankle_angle", -1, 1),
}
TOP_N = 6           # muscles labelled per panel and direction


def _group(muscle):
    from bioscout.core.jcf_contributions import stack_group
    return stack_group(re.sub(r"_[rl]$", "", muscle))


def _colors():
    from bioscout.core.jcf_contributions import _stack_colors
    return _stack_colors()


def _sweep(mam, coord_name, muscles, degs):
    """{muscle: signed moment (N·m) at each angle}, all muscles at activation 1."""
    model, state = mam.model, mam.state
    coord = mam.coord_set.get(coord_name)
    handles = {m: mam.muscles.get(m) for m in muscles}
    assemble = mam._assemble_needed(coord_name)
    out = {m: np.full(len(degs), np.nan) for m in muscles}
    mam.reset_pose()
    for k, d in enumerate(degs):
        mam._set_coord(coord, np.deg2rad(d), assemble=assemble)
        for h in handles.values():
            try:
                h.setActivation(state, 1.0)
            except Exception:                                    # noqa: BLE001
                pass
        try:
            model.equilibrateMuscles(state)
            model.realizeDynamics(state)
        except Exception:                                        # noqa: BLE001
            try:
                model.realizeVelocity(state)
            except Exception:                                    # noqa: BLE001
                pass
        for m, h in handles.items():
            try:
                r = h.computeMomentArm(state, coord)
                if abs(r) > 1e-5:
                    out[m][k] = h.getActuation(state) * r
            except Exception:                                    # noqa: BLE001
                pass
    mam.reset_pose()
    return {m: v for m, v in out.items() if np.any(np.isfinite(v))}


def run_max_moments(model_path, out_dir, side="_r", n=36, lit_csv=None):
    """Draw validation_max_muscle_moments.png (+ .csv). Returns the figure path."""
    from .moment_arms import MomentArmModel
    from .strength import load_strength_lit
    os.makedirs(out_dir, exist_ok=True)
    mam = MomentArmModel(model_path)
    present = {mam.coord_set.get(i).getName() for i in range(mam.coord_set.getSize())}
    muscles = [m for m in mam.all_muscle_names() if m.endswith(side)]
    lit = load_strength_lit(lit_csv, test="isometric") if lit_csv and os.path.isfile(lit_csv) else {}
    col = _colors()
    coords = [c for c in COORDS if c + side in present]
    ncol = 3
    nrow = int(np.ceil(len(coords) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(6.2 * ncol, 4.6 * nrow), squeeze=False)
    rows = [("coordinate", "muscle", "group", "peak_pos_Nm", "angle_pos_deg", "peak_neg_Nm", "angle_neg_deg")]
    used_groups = set()
    for i, c in enumerate(coords):
        ax = axes[i // ncol][i % ncol]
        (lo, hi), pos_lab, neg_lab = COORDS[c]
        rng = mam.coord_set.get(c + side)
        lo = max(lo, np.rad2deg(rng.getRangeMin())); hi = min(hi, np.rad2deg(rng.getRangeMax()))
        deg = np.linspace(lo, hi, n)
        mom = _sweep(mam, c + side, muscles, deg)
        if not mom:
            ax.axis("off")
            continue
        pos_tot = np.nansum([np.clip(v, 0, None) for v in mom.values()], axis=0)
        neg_tot = np.nansum([np.clip(v, None, 0) for v in mom.values()], axis=0)
        peak = {m: np.nanmax(np.abs(v)) for m, v in mom.items()}
        top_p = sorted([m for m in mom if np.nanmax(mom[m]) > 0], key=lambda m: -np.nanmax(mom[m]))[:TOP_N]
        top_n = sorted([m for m in mom if np.nanmin(mom[m]) < 0], key=lambda m: np.nanmin(mom[m]))[:TOP_N]
        for m, v in sorted(mom.items(), key=lambda kv: peak[kv[0]]):
            g = _group(m)
            used_groups.add(g)
            big = m in top_p or m in top_n
            ax.plot(deg, v, color=col.get(g, "0.6"), lw=1.6 if big else 0.8, alpha=1.0 if big else 0.55)
            if big:
                k = int(np.nanargmax(np.abs(v)))
                ax.annotate(m[:-2], (deg[k], v[k]), fontsize=6, color=col.get(g, "0.3"),
                            xytext=(2, 2), textcoords="offset points")
            ip, ineg = int(np.nanargmax(v)), int(np.nanargmin(v))
            rows.append((c, m, g, f"{max(v[ip], 0):.1f}", f"{deg[ip]:.0f}",
                         f"{min(v[ineg], 0):.1f}", f"{deg[ineg]:.0f}"))
        ax.plot(deg, pos_tot, color="k", lw=2.4)
        ax.plot(deg, neg_tot, color="k", lw=2.4)
        for act, (lc, sg, xs) in LIT_ACTIONS.items():
            if lc != c or act not in lit:
                continue
            band = lit[act][1]
            a = xs * np.array([p[0] for p in band]); m_ = sg * np.array([p[1] for p in band])
            s_ = np.array([p[2] for p in band])
            ax.fill_between(a, m_ - s_, m_ + s_, color="#e377c2", alpha=0.25, lw=0)
            ax.plot(a, m_, color="#e377c2", lw=1.6)
        ax.axhline(0, color="0.4", lw=0.6)
        ax.set_title(f"{c}{side}", fontsize=10)
        ax.set_xlabel(f"{c} (deg)", fontsize=8)
        ax.set_ylabel(f"moment (N·m)   + {pos_lab} / − {neg_lab}", fontsize=8)
        ax.grid(True, alpha=0.3)
        ax.tick_params(labelsize=7)
        LOG.info("MAX MOMENTS %-16s +%.0f / %.0f N·m (sum of muscles, peak)", c,
                 float(np.nanmax(pos_tot)), float(np.nanmin(neg_tot)))
    for j in range(len(coords), nrow * ncol):
        axes[j // ncol][j % ncol].axis("off")
    from bioscout.core.jcf_contributions import STACK_ORDER
    h = [plt.Line2D([], [], color=col.get(g, "0.6"), lw=2, label=g) for g in STACK_ORDER if g in used_groups]
    h += [plt.Line2D([], [], color="k", lw=2.4, label="sum of muscles (+ / −)")]
    if lit:
        h += [plt.Line2D([], [], color="#e377c2", lw=1.6, label="MVC literature (mean ± SD)")]
    fig.legend(handles=h, loc="lower center", ncol=min(len(h), 7), fontsize=9, frameon=False)
    base = os.path.splitext(os.path.basename(model_path))[0]
    fig.suptitle(f"Maximum isometric muscle moments (activation 1, equilibrated) -- {base} (side {side})",
                 fontsize=13)
    fig.tight_layout(rect=[0, 0.05, 1, 0.97])
    p = os.path.join(out_dir, "validation_max_muscle_moments.png")
    fig.savefig(p, dpi=130)
    plt.close(fig)
    with open(os.path.join(out_dir, "validation_max_muscle_moments.csv"), "w", newline="") as f:
        csv.writer(f).writerows(rows)
    LOG.info("max muscle moments figure + csv saved in %s", out_dir)
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--side", default="_r")
    ap.add_argument("--n", type=int, default=36)
    ap.add_argument("--literature", default=os.path.join(os.path.dirname(__file__), "validation",
                                                         "literature_strength.csv"))
    a = ap.parse_args(argv)
    print(run_max_moments(a.model, a.out, side=a.side, n=a.n, lit_csv=a.literature))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
