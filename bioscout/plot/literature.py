"""Literature curves for the summary pages' "literature" overlay.

Reads bioscout's literature database (``model/inspect/validation/literature_curves.csv``, the file
:mod:`bioscout.model.inspect.literature_jcf` overlays on the matplotlib figures) and returns the walking
joint-contact-force curves as 101 points over each study's own x axis, in body weights:

    {"toe_off": 62, "task": "gehen|walk|gait",
     "jcf": {"hip": [{"source", "label", "stance_only", "mean": [...101], "lower": [...] | None, "upper": ...}], "knee": [...]}}

The pages (``summary_web/sessionhtml.js``: session summary, project summary, live page) draw them on the
JCF plots when "literature" is ticked in the header. A study's x axis is the gait cycle (0 = heel strike)
unless ``stance_only``; the page maps it onto the trial window (stance or whole gait cycle, picked there).
Plain csv + numpy: no pandas, no OpenSim.
"""
from __future__ import annotations

import csv
import os

CSV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "model", "inspect", "validation", "literature_curves.csv")
TOE_OFF = 62          # % of the gait cycle taken as toe-off when a gait-cycle curve is put on a stance window
TASK = "gehen|walk|gait"

#: joint -> (source, entity, condition, label, stance_only). The walking curves of literature_jcf.WALKING_CONDITIONS.
WALKING = {
    "hip": [
        ("Bergmann2001", "hip", "walk_4kmh", "Bergmann 2001 · in vivo implant, 4 km/h", False),
        ("Hoang", "hip", "assisted_minmoment", "Hoang · assisted gait, minimum moment (stance only)", True),
        ("Giarmatzis2015", "hip", "6kmh", "Giarmatzis 2015 · model, 6 km/h", False),
    ],
    "knee": [
        ("Richards2018", "knee", "walk_normal", "Richards 2018 · total knee, normal walking (citation to confirm)", False),
    ],
}


def _resample(x, y, n=101):
    import numpy as np
    x, y = np.asarray(x, float), np.asarray(y, float)
    k = np.argsort(x)
    x, y = x[k], y[k]
    xs = np.linspace(0, 100, n)
    out = np.interp(xs, x, y)
    return [None if (v < x[0] - 1e-9 or v > x[-1] + 1e-9) else round(float(o), 3) for v, o in zip(xs, out)]


def payload(csv_path=None):
    """The dict above, or None when the database is missing / unreadable (the pages then show no button)."""
    try:
        rows = {}
        with open(csv_path or CSV, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if not r["variable"].endswith("contact_force"):
                    continue
                k = (r["source"], r["entity"], r["condition"], r["series"])
                f_ = 0.01 if r["y_unit"] == "%BW" else 1.0
                rows.setdefault(k, ([], []))
                rows[k][0].append(float(r["x"]))
                rows[k][1].append(float(r["y"]) * f_)
        out = {"toe_off": TOE_OFF, "task": TASK, "jcf": {}}
        for joint, studies in WALKING.items():
            for src, ent, cond, label, stance in studies:
                get = lambda s: rows.get((src, ent, cond, s))            # noqa: E731
                c = get("mean") or get("curve")
                if not c:
                    continue
                lo, up = get("lower"), get("upper")
                out["jcf"].setdefault(joint, []).append({
                    "source": src, "label": label, "stance_only": stance, "mean": _resample(*c),
                    "lower": _resample(*lo) if lo and up else None, "upper": _resample(*up) if lo and up else None})
        return out if out["jcf"] else None
    except Exception:                                                    # noqa: BLE001
        return None
