"""Muscle activations per solver, next to the muscle-moment figures in muscle_forces/:

    muscle_forces/muscle_activations_<method>.png   one row per muscle, right (red) + left (blue),
                                                     the measured EMG envelope (grey) on its muscle
    muscle_forces/muscle_activations_compare.png    the same rows, one line style per solver
                                                     (SO solid, Moco dashed, CEINMS dotted, mew dash-dot, CMC)

Muscles: the EMG-mapped ones of session.yaml first, then one key muscle per group
(gluteus maximus/medius, iliopsoas, adductors, rectus femoris, vasti, hamstrings,
gastrocnemius, soleus, tibialis anterior). Activations 0-1; EMG from
2_experimental/<trial>/emg_filtered_normalised.mot (already normalised).

    python -m bioscout.plot.muscle_activations <trial folder>
"""
from __future__ import annotations

import glob
import os
import re

import numpy as np

KEY = ["glmax1", "glmed1", "iliacus", "addlong", "recfem", "vaslat", "vasmed",
       "bflh", "semiten", "gasmed", "soleus", "tibant"]
LS = {"so": "-", "moco": "--", "ceinms": ":", "mew": "-.", "cmc": (0, (6, 2, 1, 2, 1, 2))}
LABEL = {"so": "SO", "ceinms": "CEINMS", "moco": "Moco", "mew": "mew", "cmc": "CMC"}
MAX_ROWS = 24


def activation_file(trial, method):
    from bioscout.simulate import mf_files as mf
    d = mf.pick(os.path.join(trial, mf.method_dir(method)))
    cand = {"so": ["StaticOptimization_activation.sto", "SO_StaticOptimization_activation.sto"],
            "moco": ["moco_activation.sto"], "mew": ["Activations.sto"]}.get(method)
    if method == "ceinms":
        hits = glob.glob(os.path.join(d, "Execution*", "Activations.sto"))
        return max(hits, key=os.path.getmtime) if hits else None
    for c in cand or []:
        p = os.path.join(d, c)
        if os.path.isfile(p):
            return p
    return None


def _session(trial):
    return os.path.dirname(os.path.dirname(os.path.dirname(trial)))


def _cfg(trial):
    try:
        import yaml
        with open(os.path.join(_session(trial), "session.yaml"), encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    except Exception:                                            # noqa: BLE001
        return {}


def _muscles(acts, emg_map):
    """Base names (no _r/_l): EMG-mapped first, then the key muscles present."""
    have = {re.sub(r"_[rl]$", "", c) for df in acts.values() for c in df.columns if c != "time"}
    out = []
    for ms in (emg_map or {}).values():
        for m in ms or []:
            b = re.sub(r"_[rl]$", "", m)
            if b in have and b not in out:
                out.append(b)
    for k in KEY:
        if k in have and k not in out:
            out.append(k)
    return out[:MAX_ROWS]


def _emg_for(trial, emg_map):
    """{muscle_with_side: (t, envelope)} for the EMG-mapped muscles."""
    f = os.path.join(_session(trial), "2_experimental", os.path.basename(trial), "emg_filtered_normalised.mot")
    if not os.path.isfile(f) or not emg_map:
        return {}
    from bioscout.plot.task_figure import read_sto
    d, _ = read_sto(f)
    t = d["time"].to_numpy(float)
    out = {}
    for ch, ms in emg_map.items():
        col = ch if ch in d.columns else next((c for c in d.columns if c.endswith(ch) or ch in c), None)
        if not col:
            continue
        v = d[col].to_numpy(float)
        top = np.nanpercentile(v, 99.5) or 1.0
        for m in ms or []:
            out.setdefault(m, (t, np.clip(v / top, 0, None)))
    return out


def draw(trial, methods=None, log=print):
    """muscle_activations_<method>.png for every solver with activations, and
    muscle_activations_compare.png when there are two or more. Returns the paths."""
    import matplotlib.pyplot as plt
    from bioscout.plot.task_figure import TaskStrip, SIDE_COLOR, read_sto
    from bioscout.simulate import mf_files as mf
    trial = os.path.abspath(str(trial))
    methods = methods or list(mf.METHODS)
    files = {m: activation_file(trial, m) for m in methods}
    acts = {m: read_sto(f)[0] for m, f in files.items() if f}
    if not acts:
        return []
    cfg = _cfg(trial)
    emg_map = cfg.get("emg_map") or {}
    emg = _emg_for(trial, emg_map)
    mus = _muscles(acts, emg_map)
    strip = TaskStrip(trial, log=None)
    out_dir = os.path.join(trial, mf.DIR)
    os.makedirs(out_dir, exist_ok=True)
    made = []

    def rows_for(ms):
        rows = []
        for b in mus:
            def drw(a, b=b, ms=ms):
                for s in "rl":
                    e = emg.get(f"{b}_{s}")
                    if e is not None:
                        a.fill_between(e[0], 0, e[1], color=SIDE_COLOR[s], alpha=0.12, lw=0)
                        a.plot(e[0], e[1], color="0.55", lw=0.9)
                    for m in ms:
                        df = acts[m]
                        c = f"{b}_{s}"
                        if c in df.columns:
                            a.plot(df["time"].to_numpy(float), df[c].to_numpy(float),
                                   color=SIDE_COLOR[s], ls=LS[m] if len(ms) > 1 else "-", lw=1.4)
                a.set_ylim(0, 1.05)
            ch = [k for k, v in emg_map.items() if any(re.sub(r"_[rl]$", "", x) == b for x in (v or []))]
            rows.append(dict(draw=drw, ylabel="act.", height=0.8,
                             title=b + ("   EMG: " + ", ".join(sorted({re.sub(r'^.*EMG\d+_', '', c) for c in ch}))
                                        if ch else "")))
        return rows

    def legend(ms):
        h = [plt.Line2D([], [], color=SIDE_COLOR["r"], lw=1.4, label="right"),
             plt.Line2D([], [], color=SIDE_COLOR["l"], lw=1.4, label="left")]
        if emg:
            h.append(plt.Line2D([], [], color="0.55", lw=0.9, label="EMG envelope (normalised)"))
        if len(ms) > 1:
            return [h, [plt.Line2D([], [], color="0.35", ls=LS[m], lw=1.4, label=LABEL[m]) for m in ms]]
        return h

    for m in acts:
        p = os.path.join(out_dir, f"muscle_activations_{m}.png")
        made.append(strip.figure(rows_for([m]), p, legend=legend([m]), row_height=1.1))
    if len(acts) >= 2:
        ms = [m for m in mf.METHODS if m in acts]
        p = os.path.join(out_dir, "muscle_activations_compare.png")
        made.append(strip.figure(rows_for(ms), p, legend=legend(ms), row_height=1.1))
    if log:
        log(f"[muscle_forces] activations: {', '.join(os.path.basename(x) for x in made)}")
    return made


def main(argv=None):
    import argparse
    import matplotlib
    matplotlib.use("Agg")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("trial", nargs="+")
    a = ap.parse_args(argv)
    for t in a.trial:
        draw(t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
