"""bioscout's own setup files are YAML (2026-12-03); .xml in a project's setupFiles/ is OpenSim's or CEINMS's.

A bioscout setup is either one step's settings (a mew cost function: alpha, beta, ..., optionally a `sensitivity:`
block) or a project sensitivity holding every step it varies::

    bioscout: 3.3.3
    name: sensitivity_pyosim01
    iteration: gpk_v4_016_pyosim
    mode: one_at_a_time
    jobs: 4
    trials: {H2R_sensitivity/11_08_15: [Gehen_01, Gehen_02]}
    mew: {baseline: {alpha: 100, ...}, values: {alpha: [10, 100, 1000], ...}}
    so:  {baseline: {reserve: 1, ...}, values: {reserve: [1, 5, 20], ...}}

`step(path, "mew")` gives a step's (baseline, values, mode, folder) from either kind of file. The older XML
versions are still read by each step's own reader.
"""
from __future__ import annotations

import os


def is_yaml(path) -> bool:
    return str(path).lower().endswith((".yaml", ".yml"))


def load(path) -> dict:
    import yaml
    with open(path, encoding="utf-8") as fh:
        d = yaml.safe_load(fh) or {}
    if not isinstance(d, dict):
        raise ValueError(f"{path}: not a mapping")
    return d


def step(path, name):
    """-> (baseline dict, values dict or None, mode, folder). Project file: its <name> block, mode and name;
    step file: the top-level keys as the baseline and its `sensitivity:` block."""
    d = load(path)
    if isinstance(d.get(name), dict) and ("baseline" in d[name] or "values" in d[name]):
        b = d[name]
        return (dict(b.get("baseline") or {}), dict(b.get("values") or {}) or None,
                str(b.get("mode") or d.get("mode") or "one_at_a_time").lower(), str(b.get("folder") or d.get("name") or "sensitivity"))
    sens = d.get("sensitivity") if isinstance(d.get("sensitivity"), dict) else None
    base = {k: v for k, v in d.items() if k not in ("sensitivity", "bioscout", "name", "output")}
    if sens:
        return (base, dict(sens.get("values") or {}) or None, str(sens.get("mode") or "one_at_a_time").lower(),
                str(sens.get("folder") or "sensitivity"))
    return base, None, "one_at_a_time", "sensitivity"


DOC = "https://github.com/basgoncalves/bioscout/blob/main/docs/guide/yaml-files.md"


def dump(path, data):
    """Write ``data`` as YAML with the bioscout version first."""
    import yaml
    from bioscout.xmlroot import version
    out = {"bioscout": version(), **{k: v for k, v in data.items() if k != "bioscout"}}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(f"bioscout: {out.pop('bioscout')}  # see documentation in {DOC}\n")   # the description lives in the docs
        yaml.safe_dump(out, fh, sort_keys=False, allow_unicode=True, default_flow_style=None)
    return path
