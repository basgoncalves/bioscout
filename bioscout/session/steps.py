"""session.yaml iteration blocks grouped by STEP (2026-12-03).

    iterations:
      gpk_v4_016:
        engine: opensim
        info:    {label, color, group}
        scale:   {model_generic, model_scaled, markerset, scale_tool, static_trial, mvic_scaling, ...}
        ik:      {weights}
        ma:      {}
        so:      {actuators, actuators_template, residuals_from_id, sensitivity}
        jra:     {contributions}
        ceinms:  {alpha, beta, gamma, emg_quality_drop, ..., emg_map, calibration, calibrated}
        mew:     {setup}

The code reads ONE flat block per iteration (``model_scaled``, ``so_actuators``, ``ik_weights``, ``label`` ...):
:func:`flatten` turns a step-grouped block into that, :func:`nest` the other way. Old flat files keep working;
a key written flat next to a step section wins (that is what a ``session.set(...)`` edit writes). No imports
beyond the standard library: every reader of session.yaml can use it.
"""
from __future__ import annotations

#: step section -> {key in the section: flat key}. A section may also be a flat key holding a dict of its own
#: (so, ceinms, mew): its keys not listed here stay in that dict.
SECTIONS = {
    "info": {"label": "label", "color": "color", "group": "group"},
    "scale": {k: k for k in ("model_generic", "model_scaled", "markerset", "scale_tool", "static_trial", "linear_scaling",
                             "marker_placer", "muscle_opt", "opt_neval", "mvic_scaling", "mvic_factor", "fmax_scaling",
                             "height", "marker_weights", "marker_aliases", "scale_measurements", "body_mass",
                             "preserve_mass_distribution")},
    "ik": {"weights": "ik_weights"},
    "id": {},
    "ma": {},
    "so": {"actuators": "so_actuators", "actuators_template": "so_actuators_template",
           "residuals_from_id": "so_residuals_from_id"},
    "jra": {"contributions": "jra_contributions"},
    "ceinms": {"emg_map": "emg_map", "calibration": "calibration", "calibrated": "calibrated"},
    "mew": {},
}
ALIASES = {"scaling": "scale", "inverse_kinematics": "ik", "inverse_dynamics": "id", "muscle_analysis": "ma"}
#: sections that are also flat keys holding a dict (their remaining keys stay there)
KEEP_DICT = ("so", "ceinms", "mew")
TOP = ("engine",)


def is_nested(block) -> bool:
    return isinstance(block, dict) and any(isinstance(block.get(s), dict) and (s in ("info", "scale", "ik", "id", "ma", "jra")
                                           or s in ALIASES or any(k in block[s] for k in SECTIONS.get(s, {})))
                                           for s in list(SECTIONS) + list(ALIASES))


def _controls_in(a):
    """so.actuators: controls_min / controls_max -> the [min, max] list the code reads."""
    if isinstance(a, dict) and ("controls_min" in a or "controls_max" in a):
        a = dict(a)
        lo, hi = a.pop("controls_min", -1), a.pop("controls_max", 1)
        a["controls"] = [lo, hi]
    return a


def _controls_out(a):
    """so.actuators: controls: [min, max] -> controls_min / controls_max (written that way)."""
    if isinstance(a, dict) and isinstance(a.get("controls"), (list, tuple)) and len(a["controls"]) == 2:
        out = {}
        for k, v in a.items():
            if k == "controls":
                out["controls_min"], out["controls_max"] = v[0], v[1]
            else:
                out[k] = v
        return out
    return a


def flatten(block):
    """Step-grouped iteration block -> the flat block the code reads. A flat block comes back unchanged."""
    if not isinstance(block, dict):
        return block
    out, flat = {}, {}
    for k, v in block.items():
        sec = ALIASES.get(k, k)
        if sec in SECTIONS and isinstance(v, dict):
            rest = {}
            for kk, vv in v.items():
                if kk in SECTIONS[sec]:
                    out[SECTIONS[sec][kk]] = vv
                else:
                    rest[kk] = vv
            if sec in KEEP_DICT:
                if rest:
                    out[sec] = {**out.get(sec, {}), **rest}
            elif rest:
                out.setdefault("_unknown", {})[sec] = rest
        else:
            flat[k] = v
    out.update(flat)                                  # a flat key next to a section wins
    if "so_actuators" in out:
        out["so_actuators"] = _controls_in(out["so_actuators"])
    unk = out.pop("_unknown", None)
    if unk:
        for sec, kv in unk.items():
            for kk, vv in kv.items():
                out.setdefault(f"{sec}_{kk}", vv)     # unknown section keys: kept, reported by the key check
    return out


def nest(block):
    """Flat iteration block -> step-grouped (engine first, then info, scale, ik, id, ma, so, jra, ceinms, mew)."""
    b = flatten(block)
    out = {k: b.pop(k) for k in TOP if k in b}
    inv = {flat: (sec, key) for sec, m in SECTIONS.items() for key, flat in m.items()}
    secs = {s: {} for s in SECTIONS}
    for k in list(b):
        if k in inv:
            s, kk = inv[k]
            secs[s][kk] = b.pop(k)
    for s in KEEP_DICT:
        if isinstance(b.get(s), dict):
            secs[s].update(b.pop(s))
    if "actuators" in secs["so"]:
        secs["so"]["actuators"] = _controls_out(secs["so"]["actuators"])
    for s, d in secs.items():
        if d:
            out[s] = d
    out.update(b)                                     # anything else stays flat at the end
    return out


def flat_iterations(cfg):
    """A session.yaml dict with every iteration block flattened (a copy; the input is not changed)."""
    if not isinstance(cfg, dict):
        return cfg
    its = cfg.get("iterations")
    if not isinstance(its, dict):
        return cfg
    return {**cfg, "iterations": {k: (flatten(v) if isinstance(v, dict) else v) for k, v in its.items()}}


def convert_file(path, backup=True, to="nested"):
    """Rewrite a session.yaml with its iterations grouped by step (``to="nested"``) or flat. Every other part of
    the file is kept; YAML comments and anchors are NOT (PyYAML), so a backup is written next to it first.
    -> the path written, or None when nothing changed."""
    import datetime
    import shutil
    import yaml
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    d = yaml.safe_load(text) or {}
    its = d.get("iterations")
    if not isinstance(its, dict):
        return None
    new = {k: ((nest(v) if to == "nested" else flatten(v)) if isinstance(v, dict) else v) for k, v in its.items()}
    if new == its:
        return None
    if backup:
        shutil.copy2(path, f"{path}.bak_before_{to}_{datetime.date.today().isoformat()}")
    d["iterations"] = new
    class _D(yaml.SafeDumper):                       # no &id001 anchors for repeated values
        def ignore_aliases(self, data):
            return True
    with open(path, "w", encoding="utf-8", newline="") as fh:
        yaml.dump(d, fh, Dumper=_D, sort_keys=False, allow_unicode=True, default_flow_style=False)
    return path


def main(argv=None):
    """bioscout session nest <session.yaml | session folder | project folder> ... [--flat] [--no-backup]"""
    import argparse
    import glob
    import os
    ap = argparse.ArgumentParser(prog="bioscout session nest",
                                 description="rewrite session.yaml iterations grouped by step (info, scale, ik, so, ...)")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--flat", action="store_true", help="the other way: back to flat keys")
    ap.add_argument("--no-backup", action="store_true")
    a = ap.parse_args(argv)
    files = []
    for p in a.paths:
        if os.path.isfile(p):
            files.append(p)
        else:
            files += sorted(glob.glob(os.path.join(p, "**", "session.yaml"), recursive=True))
    n = 0
    for f in files:
        try:
            if convert_file(f, backup=not a.no_backup, to="flat" if a.flat else "nested"):
                print(f"[session nest] {f}"); n += 1
        except Exception as e:                                   # noqa: BLE001
            print(f"[session nest] {f}: {type(e).__name__}: {e}")
    print(f"[session nest] {n} of {len(files)} file(s) rewritten")
    return 0
