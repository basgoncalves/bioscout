"""setup_mew.xml: the cost function of a mew run (as OpenSim's setup_SO.xml is for static optimisation).

    J(a) = alpha |W (R F(a) - M)|^2 + beta * effort + gamma |a - a_EMG|^2 (EMG muscles)
         + delta |a - a_previous|^2 + zeta * sum_joints (crossing muscle force / BW)^2

The file holds ONLY that: the five weights, what the effort term is, whether the passive fibre force is
in F(a), and the reserve bound. There are no modes or tiers in it: a static-optimisation-like run is
gamma = 0 (EMG not used), an EMG-informed one gamma > 0.

A session names its setup per iteration (session.yaml ``iterations.<it>.mew: {setup: ..., output: ...}``,
the file in the project's setupFiles/); every run writes the values it ran with next to its results as
``setup_mew.xml``. Plain XML, no OpenSim (2026-12-02).
"""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET

WEIGHTS = ("alpha", "beta", "gamma", "delta", "zeta", "rho", "zeta_hip", "zeta_knee", "zeta_ankle")
DEFAULTS = {"alpha": 100.0, "beta": 1.0, "gamma": 0.0, "delta": 0.5, "zeta": 0.0,
            "rho": 1.0, "zeta_hip": 1.0, "zeta_knee": 1.0, "zeta_ankle": 1.0,
            "effort": "activation", "passive": True, "max_reserve": None, "tendon_stiffness": "rigid"}
_HELP = {"alpha": "moment tracking: weight on the squared error between muscle and inverse-dynamics moments "
                  "(each coordinate divided by its own 95th-percentile moment)",
         "beta": "effort: weight on the effort term below",
         "gamma": "EMG tracking: weight on (activation - EMG-derived activation)^2 of the muscles with EMG; 0 = EMG not used",
         "delta": "smoothing: weight on the change of activation from the previous frame; 0 = every frame on its own, as OpenSim's SO",
         "zeta": "joint load: weight on the squared sum of the muscle forces crossing each joint, in body weights; 0 = off",
         "rho": "reserve cost (only with max_reserve, the constrained form): rho * sum (reserve / max_reserve)^2",
         "zeta_hip": "hip multiplier of zeta (joint load weight at the hip = zeta x this)",
         "zeta_knee": "knee multiplier of zeta",
         "zeta_ankle": "ankle multiplier of zeta",
         "effort": "what beta multiplies: activation = sum a^2 | force = sum (muscle force / body weight)^2 | moment = sum of each muscle's squared moments (normalised as the tracking term)",
         "passive": "true = the passive fibre force is part of the muscle force; false = active force only, as OpenSim's SO",
         "max_reserve": "empty = tracking form: no reserves, the moments are tracked softly (alpha) and what is left is reported; "
                        "a number = constrained form: R F(a) + r = M_ID exactly, one reserve per coordinate bounded at +- that many "
                        "N m and costing rho (r / max_reserve)^2; alpha is not used",
         "tendon_stiffness": "rigid = rigid tendon: fibre length = MTU length - tendon slack length (fast, exact in one pass) | "
                             "a number = compliant tendon (Thelen 2003) with that many times its stiffness (1 = Thelen, 2 = the same "
                             "force at half the strain); the fibre length comes from the fibre-tendon force equilibrium (slower)"}


def _txt(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return f"{v:g}" if isinstance(v, float) else str(v)


def write_setup(path, values, *, name=None, sensitivity=None):
    """Write a setup. ``values``: any of alpha/beta/gamma/delta/zeta/effort/passive/max_reserve (rest: DEFAULTS).
    A .yaml path writes YAML (bioscout's own format, 2026-12-03); .xml the older XML."""
    values = dict(values or {})
    if "tendon" in values:                                   # analyse_trial's (tendon, stiffness) -> the one setting
        values["tendon_stiffness"] = ("rigid" if str(values.pop("tendon")).lower() in ("rigid", "stiff")
                                      else float(values.get("tendon_stiffness") or 1.0))
    v = {**DEFAULTS, **{k: x for k, x in values.items() if k in DEFAULTS}}
    keys = [k for k in DEFAULTS if k != ("alpha" if v.get("max_reserve") else "rho")]   # only the form's own weight
    from bioscout.setupfile import is_yaml, dump
    if is_yaml(path):
        d = {"name": name} if name else {}
        d.update({k: v[k] for k in keys})
        if sensitivity:
            d["sensitivity"] = {"mode": sensitivity.get("mode", "one_at_a_time"),
                                **({"folder": sensitivity["folder"]} if sensitivity.get("folder") else {}),
                                "values": {k: list(vs) for k, vs in sensitivity.get("values", {}).items()}}
        return dump(path, d)
    from bioscout.xmlroot import new_root
    root = new_root()                  # <BioScout Version="<bioscout version>">
    tool = ET.SubElement(root, "MewTool", name=str(name or ""))
    tool.append(ET.Comment(" J(a) = alpha |W (R F(a) - M)|^2 + beta * effort + gamma |a - a_EMG|^2 "
                           "+ delta |a - a_previous|^2 + zeta * sum_joints (crossing force / BW)^2 "))
    for k in keys:
        tool.append(ET.Comment(" " + _HELP[k] + " "))
        ET.SubElement(tool, k).text = _txt(v[k])
    tool.append(ET.Comment(" results folder. Empty = the folder this file is in (a run's own setup_mew.xml) or, for a setup in "
                           "setupFiles/, the trial's muscle_forces/mew. One mew per iteration: nothing else is accepted "))
    ET.SubElement(tool, "output").text = ""
    if sensitivity:                                          # {"mode": ..., "values": {setting: [values]}} (sensitivity.py)
        tool.append(ET.Comment(" sensitivity analysis (the mew stage with its sensitivity flag): values to try per setting. "
                               "one_at_a_time = each value alone, the rest as above; grid = every combination; both "))
        box = ET.SubElement(tool, "sensitivity", mode=str(sensitivity.get("mode", "one_at_a_time")))
        if sensitivity.get("folder"):
            box.set("folder", str(sensitivity["folder"]))
        for k, vs in sensitivity.get("values", {}).items():
            ET.SubElement(box, k).text = " ".join("none" if v is None else _txt(v) for v in vs)
    ET.indent(root, space="\t")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)
    return path


RIGID = ("rigid", "stiff", "inf", "infinite", "none", "")


def tendon_of(stiffness, legacy_tendon=None):
    """The one tendon setting (2026-12-03): tendon_stiffness = rigid | a number (x Thelen 2003 stiffness, compliant tendon).
    -> (tendon, stiffness) as analyse_trial takes them. ``legacy_tendon``: an older file's <tendon> rigid|compliant."""
    s = "rigid" if stiffness is None else str(stiffness).strip().lower()
    if str(legacy_tendon or "").strip().lower() in ("rigid", "stiff"):      # older files: <tendon>rigid</tendon> wins
        return "rigid", 1.0
    if s in RIGID:
        lt = str(legacy_tendon or "rigid").strip().lower()
        return ("compliant", 1.0) if lt in ("compliant", "elastic") else ("rigid", 1.0)
    k = float(s)
    if k <= 0:
        raise ValueError(f"tendon_stiffness must be rigid or a positive number, not {stiffness!r}")
    return "compliant", k


def _form_check(path, given, max_reserve):
    """alpha belongs to the tracking form (max_reserve none), rho to the constrained form (max_reserve set):
    a setup giving the other form's weight is refused (2026-12-03)."""
    if max_reserve is not None and "alpha" in given:
        raise ValueError(f"{path}: alpha is the moment-tracking weight of the tracking form (max_reserve none); with "
                         f"max_reserve {max_reserve:g} the moments are a constraint (R F(a) + r = M_ID): remove alpha "
                         "(the reserves' cost is rho)")
    if max_reserve is None and "rho" in given:
        raise ValueError(f"{path}: rho is the reserve cost of the constrained form; with max_reserve none there are no "
                         "reserves (the moments are tracked with alpha): remove rho or set max_reserve")


def _from_dict(path, b):
    """The YAML version of read_setup: a {setting: value} mapping -> analyse_trial keywords."""
    extra = sorted(k for k in b if k not in DEFAULTS and k not in ("output", "tendon"))
    if extra:
        raise ValueError(f"{path}: unknown mew setting(s) {extra}; a mew setup holds only {', '.join(DEFAULTS)}")
    g = lambda k: DEFAULTS[k] if b.get(k) is None or b.get(k) == "" else b[k]               # noqa: E731
    eff = str(g("effort"))
    if eff not in ("activation", "force", "moment"):
        raise ValueError(f"{path}: effort must be activation, force or moment, not {eff!r}")
    ten, tk = tendon_of(b.get("tendon_stiffness"), b.get("tendon"))
    mr = b.get("max_reserve")
    mr = None if mr in (None, "", "none", 0, "0") else float(mr)
    pas = g("passive")
    pas = pas if isinstance(pas, bool) else str(pas).lower() in ("true", "1", "yes")
    _form_check(path, {k for k in b if b.get(k) not in (None, "")}, mr)
    return {"weights": {k: float(g(k)) for k in WEIGHTS}, "effort": eff, "passive": pas, "max_reserve": mr,
            "tendon": ten, "tendon_stiffness": tk}


def read_setup(path):
    """setup_mew.yaml (or the older setup_mew.xml) -> the keyword arguments of ``analyse_trial`` it sets:
    ``{"weights": {alpha..zeta}, "effort": ..., "passive": ..., "max_reserve": ...}`` (an empty element = its default).
    A project sensitivity .yaml gives its mew baseline."""
    from bioscout.setupfile import is_yaml, step
    if is_yaml(path):
        return _from_dict(path, step(path, "mew")[0])
    tool = ET.parse(path).getroot().find("MewTool")
    if tool is None:
        raise ValueError(f"{path}: no <MewTool> element")
    known = set(DEFAULTS) | {"sensitivity", "output", "tendon"}                  # <sensitivity>: sensitivity.read_sensitivity
    extra = sorted(c.tag for c in tool if isinstance(c.tag, str) and c.tag not in known)
    if extra:
        raise ValueError(f"{path}: unknown element(s) {extra}; a mew setup holds only {', '.join(DEFAULTS)}")
    get = lambda k: (tool.findtext(k) or "").strip()
    _out = get("output").replace("\\", "/").rstrip("/")
    if _out and os.path.basename(_out) != "mew":
        raise ValueError(f"{path}: <output> {_out!r}: one mew per iteration, the results are always in muscle_forces/mew (leave it empty)")
    w = {k: (float(get(k)) if get(k) else DEFAULTS[k]) for k in WEIGHTS}
    eff = get("effort") or DEFAULTS["effort"]
    ten, tk = tendon_of(get("tendon_stiffness") or None, get("tendon") or None)
    if eff not in ("activation", "force", "moment"):
        raise ValueError(f"{path}: effort must be activation, force or moment, not {eff!r}")
    _mr = float(get("max_reserve")) if get("max_reserve") and get("max_reserve").lower() != "none" and float(get("max_reserve")) != 0 else None
    _form_check(path, {k for k in WEIGHTS if get(k)}, _mr)
    return {"weights": w, "effort": eff,
            "passive": (get("passive").lower() in ("true", "1", "yes")) if get("passive") else DEFAULTS["passive"],
            "max_reserve": _mr, "tendon": ten,
            "tendon_stiffness": tk}
