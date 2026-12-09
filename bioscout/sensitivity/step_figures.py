"""Per-metric sensitivity figures of one step (2026-12-08): results/<name>/figures/<step>/

    1_moments.png      muscle moments (sum of the muscles) vs inverse dynamics, per coordinate
    2_reserves.png     reserve moments vs inverse dynamics, per coordinate
    3_activations.png  muscle activations vs EMG (the muscles with an electrode)
    4_forces.png       muscle-group forces (curves) and their rank (peak force order)
    5_jcf.png          joint contact forces (hip, knee, ankle; in vivo at the measured joint)

Every figure: one row per setting (each varied alone, the others at the baseline), one column per signal with a
curve per value (colour = value, the baseline thick), and a last column with that figure's metric for every value
of the setting -- the sensitivity of THAT metric to the setting. Curves are the mean over the trials.

Read only: <results>/<name>/results/<step>_viewer.json (bioscout sensitivity). Drawn by sensitivity.project after the
viewer json is written; also ``python -m bioscout.sensitivity.step_figures <results/<name>> [step ...]``.
"""
from __future__ import annotations

import json
import os

import numpy as np

COORDS = ("hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "knee_adduction", "ankle_angle", "subtalar_angle")
RESERVE = "Reserve_actuators"
X = np.linspace(0, 100, 101)


#: one hue per setting, as sensitivity.html (TC): every value of a row is a shade of its setting's colour
TC = {"reserve": "#e07be0", "max_reserve": "#e07be0", "reserve_leg": "#e07be0", "exponent": "#e6c229", "effort": "#e6c229",
      "physiology": "#9fa8ff", "passive": "#9fa8ff", "strength": "#8bc34a", "rho": "#8bc34a", "filter": "#2ec4b6",
      "window": "#2ec4b6", "mesh_interval": "#2ec4b6", "alpha": "#4e9bff", "beta": "#f5a623", "gamma": "#c77dff",
      "delta": "#2ec4b6", "zeta": "#ff8c42", "tendon_stiffness": "#7fb3d5", "shape_A": "#c77dff", "kp_scale": "#4e9bff",
      "cop_ap": "#e07be0", "cop_ml": "#c77dff", "grf_filter": "#ff8c42", "kin_filter": "#2ec4b6", "fmax": "#8bc34a"}
_FALLBACK = ["#4e9bff", "#f5a623", "#c77dff", "#2ec4b6", "#ff8c42", "#8bc34a", "#e07be0"]
BASE_COL = "#222222"


def _shades(setting, n, i_setting=0):
    """n shades (dark -> light) of the setting's colour."""
    import colorsys
    h = TC.get(setting) or _FALLBACK[i_setting % len(_FALLBACK)]
    r, g, b = (int(h[k:k + 2], 16) / 255 for k in (1, 3, 5))
    hh, _l, ss = colorsys.rgb_to_hls(r, g, b)
    ls = [0.5] if n <= 1 else list(np.linspace(0.30, 0.72, n))
    return [colorsys.hls_to_rgb(hh, l, max(ss, 0.55)) for l in ls]


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _values(d, s):
    """[(value, key)] of one setting, baseline included, in order."""
    b = str(d["baseline"][s])
    vals = {b: "baseline"}
    for k in d.get("keys") or []:
        if k.startswith(s + "|"):
            vals[k.split("|", 1)[1]] = k
    return sorted(vals.items(), key=lambda p: (_num(p[0]) is None, _num(p[0]) if _num(p[0]) is not None else p[0]))


def _arr(v):
    return None if v is None else np.asarray(v, float)


def _rmse(a, b):
    return None if a is None or b is None else float(np.sqrt(np.nanmean((a - b) ** 2)))


def _settings_box(d, title):
    """The text of the settings box: what is shown, the baseline, the values tested and how many subjects / trials."""
    units = list(d.get("units") or [])
    subjects = sorted({u.split("/")[0] for u in units})
    base = d.get("baseline") or {}
    lines = [f"{d['step'].upper()} sensitivity -- {title}",
             f"iteration {d['iteration']}   |   subjects N = {len(subjects)} ({', '.join(subjects)})   |   trials N = {len(units)}"
             f"   |   curves = mean over the trials",
             "baseline: " + ",  ".join(f"{k} = {v}" for k, v in base.items()),
             "varied one at a time (the others at baseline):"]
    for k in d.get("settings") or []:
        vals = [v for v, _key in _values(d, k)]
        lines.append(f"   {k:<16} " + ", ".join(f"[{v}]" if v == str(base.get(k)) else v for v in vals))
    lines.append("[ ] = baseline value")
    return "\n".join(lines)


def _grid(d, title, signals, curve, ref, metric, metric_label, path, ylab, ref_label="reference", rank=None):
    """rows = settings, cols = signals + metric column (+ rank column)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    settings = list(d["settings"])
    signals = [s for s in signals if any(curve("baseline", s) is not None for _ in [0])]
    if not signals:
        return None
    nc = len(signals) + 1 + (1 if rank else 0)
    box = _settings_box(d, title)
    box_in = 0.14 * (box.count("\n") + 1) + 0.35          # inches the settings box takes on top
    fig_h = 2.5 * len(settings) + box_in
    fig, axs = plt.subplots(len(settings), nc, figsize=(3.1 * nc, fig_h), squeeze=False)
    cm = plt.get_cmap("viridis")
    for r, s in enumerate(settings):
        vals = _values(d, s)
        others = [v for v, k in vals if k != "baseline"]
        sh = _shades(s, len(others), r)
        cols = {v: (BASE_COL if k == "baseline" else sh[others.index(v)]) for v, k in vals}
        for c, sig in enumerate(signals):
            ax = axs[r, c]
            for v, k in vals:
                y = curve(k, sig)
                if y is not None:
                    ax.plot(X, y, color=cols[v], lw=2.2 if k == "baseline" else 1.2, label=f"{v}" + (" (base)" if k == "baseline" else ""))
            rf = ref(sig)                                   # the reference on top, so it shows where the runs lie on it
            if rf is not None:
                ax.plot(X, rf, color="#d62728", ls="--", lw=1.3, label=ref_label, zorder=5)
            ax.axhline(0, color="#bbb", lw=0.5)
            if r == 0:
                ax.set_title(sig.replace("_", " "), fontsize=9)
            if c == 0:
                ax.set_ylabel(f"{s}\n{ylab}", fontsize=8, color=TC.get(s, "#333"))
            if r == len(settings) - 1:
                ax.set_xlabel("% of trial window", fontsize=7)
            ax.tick_params(labelsize=7)
            if c == len(signals) - 1:
                ax.legend(fontsize=6, frameon=False, loc="best")
        ax = axs[r, len(signals)]                           # the metric of this figure, per value
        ys = np.arange(len(vals))
        for i, (v, k) in enumerate(vals):
            m = metric(k)
            if m is not None:
                ax.plot(m, i, "o", color=cols[v], ms=7, mec="k" if k == "baseline" else cols[v])
                ax.text(m, i, f"  {m:.3g}", va="center", fontsize=6.5)
        ax.set_yticks(ys); ax.set_yticklabels([v for v, _ in vals], fontsize=7); ax.invert_yaxis()
        ax.grid(axis="x", alpha=0.3); ax.tick_params(labelsize=7)
        ax.ticklabel_format(axis="x", useOffset=False, style="plain")
        ms = [m for m in (metric(k) for _v, k in vals) if m is not None]
        if ms:                                               # a range that shows "no change" as no change
            lo, hi = min(ms), max(ms); pad = max(0.15 * (hi - lo), 0.05 * max(abs(hi), 1e-9), 1e-3)
            ax.set_xlim(lo - pad, hi + 3 * pad)
        if r == 0:
            ax.set_title(metric_label, fontsize=9, color="#1f3b66")
        if rank:
            rank(axs[r, -1], vals, r == 0)
    fig.tight_layout(rect=(0, 0, 1, 1 - box_in / fig_h))
    fig.text(0.01, 0.995, box, ha="left", va="top", fontsize=8, family="monospace",
             bbox=dict(boxstyle="round,pad=0.5", fc="#f4f6fa", ec="#9aa3b2"))
    fig.savefig(path, dpi=120); plt.close(fig)
    return path


def figures(results_dir, step, log=print):
    p = os.path.join(results_dir, "results", f"{step}_viewer.json")
    if not os.path.isfile(p):
        log(f"[sensitivity] {step}: no {os.path.basename(p)}, per-metric figures skipped")
        return []
    d = json.load(open(p, encoding="utf-8"))
    out = os.path.join(results_dir, "figures", step)
    os.makedirs(out, exist_ok=True)
    MC, IDM, ST = d.get("mcontrib") or {}, d.get("idm") or {}, d.get("mstate") or {}
    coords = [c for c in COORDS if c in MC and c in IDM]
    written = []

    # 1. muscle moments vs ID
    def mmom(k, c):
        g = (MC.get(c) or {}).get(k)
        return None if not g else np.sum([np.asarray(v, float) for n, v in g.items() if n != RESERVE], 0)

    def m1(k):
        e = [_rmse(mmom(k, c), _arr(IDM.get(c))) for c in coords]
        e = [x for x in e if x is not None]
        return float(np.mean(e)) if e else None
    written.append(_grid(d, "muscle moments vs inverse dynamics", coords, mmom, lambda c: _arr(IDM.get(c)), m1,
                         "RMSE muscles vs ID (N m)\nmean over coordinates", os.path.join(out, "1_moments.png"), "N m", "ID"))

    # 2. reserves vs ID
    def res(k, c):
        g = (MC.get(c) or {}).get(k) or {}
        return _arr(g.get(RESERVE)) if RESERVE in g else (np.zeros(101) if g else None)

    def m2(k):
        e = []
        for c in coords:
            r, i = res(k, c), _arr(IDM.get(c))
            if r is not None and i is not None and np.max(np.abs(i)) > 0:
                e.append(100 * np.max(np.abs(r)) / np.max(np.abs(i)))
        return float(np.max(e)) if e else None
    written.append(_grid(d, "reserve moments vs inverse dynamics", coords, res, lambda c: _arr(IDM.get(c)), m2,
                         "peak |reserve| (% of peak |ID|)\nworst coordinate", os.path.join(out, "2_reserves.png"), "N m", "ID"))

    # 3. activations vs EMG
    A, E = ST.get("mact") or {}, ((ST.get("memg") or {}).get("EMG")) or {}
    mus, seen = [], []                                        # one muscle per electrode (a channel maps to several muscles)
    for m in E:
        if m in (A.get("baseline") or {}) and not any(np.allclose(E[m], E[o]) for o in seen):
            mus.append(m); seen.append(m)
    mus = mus[:6]

    def m3(k):
        e = [_rmse(_arr((A.get(k) or {}).get(m)), _arr(E.get(m))) for m in mus]
        e = [x for x in e if x is not None]
        return float(np.mean(e)) if e else None
    if mus:
        written.append(_grid(d, "muscle activations vs EMG", mus, lambda k, m: _arr((A.get(k) or {}).get(m)),
                             lambda m: _arr(E.get(m)), m3, "RMSE activation vs EMG\nmean over these muscles",
                             os.path.join(out, "3_activations.png"), "activation", "EMG"))
    else:
        log(f"[sensitivity] {step}: no EMG in the viewer data, 3_activations.png skipped")

    # 4. muscle-group forces + rank
    F = ST.get("fa") or {}
    groups = sorted((F.get("baseline") or {}), key=lambda g: -np.max(F["baseline"][g]))[:6]

    def order(k):
        f = F.get(k) or {}
        return sorted(f, key=lambda g: -np.max(f[g])) if f else None
    base_order = order("baseline") or []

    def m4(k):                                                # Spearman rank correlation of the peak forces vs baseline
        o = order(k)
        if not o:
            return None
        common = [g for g in base_order if g in o]
        if len(common) < 3:
            return None
        a = np.array([base_order.index(g) for g in common], float); b = np.array([o.index(g) for g in common], float)
        return float(np.corrcoef(a, b)[0, 1])

    def rank_panel(ax, vals, first):
        gs = base_order[:8]
        M = np.full((len(vals), len(gs)), np.nan)
        for i, (_v, k) in enumerate(vals):
            o = order(k) or []
            for j, g in enumerate(gs):
                if g in o:
                    M[i, j] = o.index(g) + 1
        ax.imshow(M, cmap="viridis_r", aspect="auto", vmin=1, vmax=max(len(base_order), 2))
        for i in range(M.shape[0]):
            for j in range(M.shape[1]):
                if not np.isnan(M[i, j]):
                    ax.text(j, i, f"{int(M[i, j])}", ha="center", va="center", fontsize=6.5,
                            color="k" if M[i, j] <= len(base_order) / 2 else "w")
        ax.set_yticks(range(len(vals))); ax.set_yticklabels([v for v, _ in vals], fontsize=7)
        ax.set_xticks(range(len(gs))); ax.set_xticklabels([g.replace("_", " ") for g in gs], rotation=55, ha="right", fontsize=6)
        if first:
            ax.set_title("rank of peak force (1 = largest)", fontsize=9)
    if groups:
        written.append(_grid(d, "muscle-group forces (active) and their rank", groups, lambda k, g: _arr((F.get(k) or {}).get(g)),
                             lambda g: None, m4, "rank correlation vs baseline\n(Spearman, peak force)",
                             os.path.join(out, "4_forces.png"), "force (BW)", rank=rank_panel))

    # 5. joint contact forces
    C, IV = d.get("curves") or {}, d.get("invivo") or {}
    joints = [j for j in ("hip", "knee", "ankle") if j in C]
    iv = np.mean([np.asarray(v, float) for v in IV.values()], 0) if IV else None

    def jcf(k, j):
        u = (C.get(j) or {}).get(k) or {}
        return np.mean([np.asarray(v, float) for v in u.values()], 0) if u else None

    def m5(k):
        if iv is not None and d["ij"] in joints:
            return _rmse(jcf(k, d["ij"]), iv)
        y = jcf(k, joints[0]) if joints else None
        return None if y is None else float(np.max(y))
    written.append(_grid(d, "joint contact forces", joints, jcf, lambda j: iv if j == d["ij"] else None, m5,
                         f"RMSE {d['ij']} vs in vivo (BW)" if iv is not None else "peak (BW)",
                         os.path.join(out, "5_jcf.png"), "BW", "in vivo"))
    written = [w for w in written if w]
    log(f"[sensitivity] {step}: {len(written)} per-metric figures -> {out}")
    return written


if __name__ == "__main__":
    import sys
    r = sys.argv[1]
    for st in sys.argv[2:] or ["so"]:
        figures(r, st)
