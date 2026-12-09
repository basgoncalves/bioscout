"""Engine sensitivity figures (2026-12-08): the same sensitivity of one step, run once per engine, in ONE figure each.

    <step>_forces.png       one panel per setting: the measured joint's contact force for each value (colour), one line
                            style per engine (OpenSim solid, pyosim dashed), mean over the trials; in vivo black dotted
    <step>_sensitivity.png  one row per setting value (baseline included), per engine side by side:
                            peak contact force (BW), RMSE vs in vivo (BW) and the change of the peak vs that engine's
                            own baseline (%); bars = mean over the trials, whiskers = range

Read only: the per-engine project sensitivities' <results>/<name>/results/<step>_viewer.json (written by
``bioscout sensitivity``), so the sensitivities are separate runs (one per engine, same settings) and this only
draws them together. Called by engines.py from the engines setup's block

    sensitivity:
      opensim: sensitivity_opensim01      # results/<name> of each engine's sensitivity
      pyosim: sensitivity_pyosim01
      steps: [so]                         # default: every step both have
"""
from __future__ import annotations

import json
import os

import numpy as np

ENGINE_STYLE = {"opensim": dict(ls="-", c="#e8853d", m="o", label="OpenSim"), "pyosim": dict(ls="--", c="#4c9be8", m="s", label="pyosim")}


def _load(results_dir, step):
    p = os.path.join(results_dir, "results", f"{step}_viewer.json")
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _keys(d):
    """[(setting, value, key)] in order, baseline first; value of the baseline = its baseline value."""
    out = [("baseline", None, "baseline")]
    for k in d.get("keys") or []:
        if k != "baseline" and "|" in k:
            s, v = k.split("|", 1)
            out.append((s, v, k))
    return out


def _mean(units, by_unit):
    C = [np.asarray(by_unit[u], float) for u in units if u in (by_unit or {})]
    return (np.mean(C, 0), np.min(C, 0), np.max(C, 0), len(C)) if C else None


def figures(sens, out_dir, steps=None, log=print):
    """sens: {engine: results/<name> folder}. -> the figure paths."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out_dir, exist_ok=True)
    engines = [e for e in sens if os.path.isdir(sens[e])]
    if len(engines) < 2:
        log(f"[engines] sensitivity figures skipped: need two engines' sensitivity results, have {engines}")
        return []
    steps = steps or sorted(set.intersection(*[{f.split("_viewer")[0] for f in os.listdir(os.path.join(sens[e], "results"))
                                                if f.endswith("_viewer.json")} for e in engines]))
    written = []
    for step in steps:
        D = {e: _load(sens[e], step) for e in engines}
        if any(v is None for v in D.values()):
            log(f"[engines] {step}: no {step}_viewer.json for {[e for e, v in D.items() if v is None]}, skipped")
            continue
        d0 = D[engines[0]]
        J = d0["ij"]
        settings = [s for s in d0["settings"] if all(s in D[e]["settings"] for e in engines)]
        base = d0["baseline"]
        diff = {e: [s for s in settings if str(D[e]["baseline"].get(s)) != str(base.get(s))] for e in engines}
        if any(diff.values()):
            log(f"[engines] {step}: the engines' baselines differ in {diff} -- compared anyway")
        units = sorted(set.intersection(*[set(D[e]["units"]) for e in engines]))
        iv = _mean(units, d0.get("invivo") or {})
        x = np.linspace(0, 100, 101)

        # ---- <step>_forces.png ----
        n = len(settings); nc = min(3, n); nr = int(np.ceil(n / nc))
        fig, axs = plt.subplots(nr, nc, figsize=(5.6 * nc, 3.9 * nr), squeeze=False, sharex=True)
        cm = plt.get_cmap("viridis")
        for ax, s in zip(axs.ravel(), settings):
            vals = [base[s]] + [v for (ss, v, _k) in _keys(d0) if ss == s and v != str(base[s])]
            vals = sorted(dict.fromkeys(vals), key=lambda v: (_num(v) is None, _num(v) if _num(v) is not None else v))
            for i, v in enumerate(vals):
                col = cm(i / max(1, len(vals) - 1))
                for e in engines:
                    k = "baseline" if v == str(base[s]) else f"{s}|{v}"
                    m = _mean(units, ((D[e]["curves"].get(J) or {}).get(k)) or {})
                    if m is None:
                        continue
                    st = ENGINE_STYLE.get(e, dict(ls=":", c="k", label=e))
                    ax.plot(x, m[0], color=col, ls=st["ls"], lw=1.6,
                            label=f"{v}{' (baseline)' if v == str(base[s]) else ''}" if e == engines[0] else None)
            if iv is not None:
                ax.plot(x, iv[0], color="k", ls=":", lw=1.6, label="in vivo")
            for e in engines:
                st = ENGINE_STYLE.get(e, dict(ls=":", label=e))
                ax.plot([], [], color="#777", ls=st["ls"], label=st["label"])
            ax.set_title(f"{s} varied alone", fontsize=10); ax.set_ylabel(f"{J} JCF (BW)"); ax.set_ylim(bottom=0)
            ax.legend(fontsize=6.5, frameon=False, ncol=2)
        for ax in axs.ravel()[n:]:
            ax.axis("off")
        for ax in axs[-1]:
            ax.set_xlabel("% of trial window")
        fig.suptitle(f"{step}: " + " vs ".join(ENGINE_STYLE.get(e, {"label": e})["label"] for e in engines)
                     + f" -- mean over {len(units)} trials, each setting varied alone (colour = value, line = engine)", fontsize=10)
        fig.tight_layout(rect=(0, 0, 1, 0.96))
        p = os.path.join(out_dir, f"{step}_forces.png"); fig.savefig(p, dpi=130); plt.close(fig); written.append(p)

        # ---- <step>_sensitivity.png ----
        rows = [("baseline", str(base[settings[0]]) if settings else "", "baseline")] + \
               [(s, v, k) for (s, v, k) in _keys(d0) if s in settings]
        labels = ["baseline"] + [f"{s} = {v}" for (s, v, _k) in rows[1:]]

        def stat(e, k, what):
            M = (D[e]["metrics"].get(k) or {})
            vals = [((M.get(u) or {}).get(J) or {}).get(what) for u in units]
            vals = [v for v in vals if v is not None]
            return (np.mean(vals), np.min(vals), np.max(vals)) if vals else None
        cols = [("peak", f"peak {J} JCF (BW)", "#3b6fb6"), ("rmse", f"RMSE vs in vivo (BW)", "#3b6fb6"),
                ("chg", "peak change vs own baseline (%)", "#c0392b")]
        fig, axs = plt.subplots(1, 3, figsize=(15, 0.36 * len(rows) + 1.6), sharey=True)
        y = np.arange(len(rows)); h = 0.8 / len(engines)
        for ci, (what, title, _c) in enumerate(cols):
            ax = axs[ci]
            for ei, e in enumerate(engines):
                st = ENGINE_STYLE.get(e, dict(c="#888", label=e))
                b0 = stat(e, "baseline", "peak")
                for ri, (_s, _v, k) in enumerate(rows):
                    if what == "chg":
                        a = stat(e, k, "peak")
                        r = None if (a is None or b0 is None or b0[0] == 0) else (100 * (a[0] - b0[0]) / b0[0],) * 3
                    else:
                        r = stat(e, k, what)
                    if r is None:
                        continue
                    yy = ri - 0.2 + 0.4 * ei / max(1, len(engines) - 1)
                    ax.errorbar(r[0], yy, xerr=None if what == "chg" else [[r[0] - r[1]], [r[2] - r[0]]],
                                fmt=st.get("m", "o"), ms=6, color=st["c"], mec="#c0392b" if what == "chg" else st["c"],
                                mew=1.2, ecolor=st["c"], elinewidth=1.2, capsize=2.5,
                                label=st["label"] if ri == 0 else None)
                    ax.text(r[0] if what == "chg" else r[2], yy, f"  {r[0]:+.1f}" if what == "chg" else f"  {r[0]:.2f}", va="center", fontsize=6.5)
            if what == "peak" and iv is not None:
                ax.axvline(float(np.mean([np.max(np.asarray(d0["invivo"][u])) for u in units if u in d0["invivo"]])),
                           color="k", ls=":", lw=1.2, label="in vivo peak")
            if what == "chg":
                ax.axvline(0, color="#c0392b", lw=0.8)
            ax.set_title(title, fontsize=10, color="#c0392b" if what == "chg" else "#1f3b66")
            ax.grid(axis="x", alpha=0.3)
            for ri in range(len(rows) - 1):
                ax.axhline(ri + 0.5, color="#ddd", lw=0.6)
            if ci == 0:
                ax.legend(fontsize=7, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.06), ncol=3)
        axs[0].set_yticks(y); axs[0].set_yticklabels(labels, fontsize=7.5); axs[0].invert_yaxis()
        fig.suptitle(f"{step} sensitivity: " + " vs ".join(ENGINE_STYLE.get(e, {"label": e})["label"] for e in engines)
                     + f" (markers = mean over {len(units)} trials, whiskers = range; marker shape = engine)", fontsize=10)
        fig.tight_layout(rect=(0, 0, 1, 0.95))
        p = os.path.join(out_dir, f"{step}_sensitivity.png"); fig.savefig(p, dpi=130); plt.close(fig); written.append(p)
        log(f"[engines] {step}: {', '.join(os.path.basename(w) for w in written[-2:])} -> {out_dir}")
    return written
