"""bioscout.plot.muscle_style — ONE place for muscle groups and colours (2026-11-24).

Every stacked muscle figure (JCF contribution stacks, muscle-moment stacks, model
summaries) takes its groups and colours from here, so a muscle has the same colour
in every figure of a project.

Defaults live in this file. A project overrides them in ``project.yaml``, a session
in its ``session.yaml`` (session wins), with the same block in both::

    muscle_style:
      split_pct: 2                 # muscles of "Other muscles" carrying >= 2 % of the
                                   # total get their own band (0 = never split)
      groups:                      # group -> muscle-name prefixes (side suffix stripped)
        Adductors: [addbrev, addlong, addmag]
      group_colors:                # any matplotlib colour
        Vasti: "#6cc070"
      muscle_colors:               # single muscles shown on their own band
        tfl: "#e6c229"

Only what differs needs writing; ``groups`` replaces a group's prefix list entirely,
colours are merged key by key.

    import bioscout as bs
    st = bs.plot.muscle_style.load(session_dir)          # or a project dir / None (cwd)
    st.group_of("glmax1_r")  -> "Gluteus maximus"
    st.color("Vasti"), st.color("tfl_r")                 # group or single muscle
    st.split(names, share_pct)                           # which "Other muscles" get their own band
    bs.plot.muscle_style.stack_fill(ax, x, columns, colors)
"""
from __future__ import annotations

import copy
import os
import re

#: groups of the paper (Goncalves et al.) -- prefixes of the muscle names
GROUPS = {
    "Adductors": ["addbrev", "addlong", "addmag"],
    "Gluteus maximus": ["glmax"],
    "Gluteus med+min": ["glmed", "glmin"],
    "Hamstrings": ["bflh", "bfsh", "semimem", "semiten"],
    "Iliopsoas": ["iliacus", "psoas"],
    "Rectus femoris": ["recfem"],
    "Gastrocnemius": ["gaslat", "gasmed"],
    "Soleus": ["soleus"],
    "Vasti": ["vasint", "vaslat", "vasmed"],
}

#: group colours (Okabe-Ito based, colour-blind safe) + the non-muscle bands
GROUP_COLORS = {
    "Intersegmental": "#b8a27a", "Adductors": "#2bb5c0", "Gluteus maximus": "#a266b1",
    "Gluteus med+min": "#5d8cb3", "Hamstrings": "#6b2f73", "Iliopsoas": "#dd7036",
    "Rectus femoris": "#2f6b43", "Gastrocnemius": "#a41e23", "Soleus": "#e8787b",
    "Triceps surae": "#7a1418", "Vasti": "#6cc070",
    "Other muscles": "0.8", "Reserve actuators": "0.35", "Ligaments": "#00897b", "Other leg (lumped)": "#c9d6c3",
}

#: single muscles split out of "Other muscles"; chosen to differ from every group colour
MUSCLE_COLORS = {
    "tfl": "#e6c229", "piri": "#7a4a1e", "sart": "#f2a3d8", "grac": "#1f2a80",
    "pect": "#9bbf2a", "quad_fem": "#5a5a5a", "perlong": "#ffd8a8", "perbrev": "#c0b8e8",
    "tibant": "#00a6d6", "tibpost": "#b07aa1",
}

#: used, in order, for split muscles with no colour in MUSCLE_COLORS
SPARE = ["#00e5ff", "#ff00aa", "#808000", "#ff7f50", "#008080", "#8c564b", "#bcbd22", "#17becf", "#4b0082", "#9467bd"]

SPLIT_PCT = 2.0
OTHER = "Other muscles"


def stem(muscle):
    """'glmax1_r' -> 'glmax1' (side suffix stripped)."""
    return re.sub(r"_[rl]$", "", str(muscle))


class MuscleStyle:
    def __init__(self, groups=None, group_colors=None, muscle_colors=None, split_pct=SPLIT_PCT, source=()):
        self.groups = copy.deepcopy(groups if groups is not None else GROUPS)
        self.group_colors = dict(group_colors if group_colors is not None else GROUP_COLORS)
        self.muscle_colors = dict(muscle_colors if muscle_colors is not None else MUSCLE_COLORS)
        self.split_pct = float(split_pct)
        self.source = list(source)                # yaml files applied, for the log
        self._spare = {}

    # ---------------------------------------------------------------- lookup
    def group_of(self, muscle):
        b = stem(muscle)
        for g, pre in self.groups.items():
            if any(b.startswith(p) for p in pre):
                return g
        return OTHER

    def order(self, extra_front=("Intersegmental",), extra_back=(OTHER, "Other leg (lumped)", "Reserve actuators")):
        return list(extra_front) + list(self.groups) + list(extra_back)

    def color(self, name):
        """colour of a group, or of a single muscle (side suffix ignored)."""
        if name in self.group_colors:
            return self.group_colors[name]
        b = stem(name)
        if b in self.muscle_colors:
            return self.muscle_colors[b]
        if b not in self._spare:
            used = set(self.muscle_colors.values())
            free = [c for c in SPARE if c not in used and c not in self._spare.values()]
            self._spare[b] = free[0] if free else "0.6"
        return self._spare[b]

    def split(self, muscles, share_pct):
        """Muscles of "Other muscles" whose share (%, any frame / arm) reaches split_pct,
        largest first. ``share_pct``: [M] or [..., M] array aligned with ``muscles``."""
        import numpy as np
        if self.split_pct <= 0:
            return []
        s = np.asarray(share_pct, float).reshape(-1, len(muscles)).max(0)
        idx = [i for i in np.argsort(-s) if self.group_of(muscles[i]) == OTHER and s[i] >= self.split_pct]
        return [int(i) for i in idx]

    # ---------------------------------------------------------------- merge
    def update(self, block, source=None):
        if not block:
            return self
        if not isinstance(block, dict):
            raise ValueError(f"muscle_style in {source} must be a mapping")
        for g, pre in (block.get("groups") or {}).items():
            if pre is None:
                self.groups.pop(g, None)                    # `Group: null` removes a group
            else:
                self.groups[g] = [str(p) for p in pre]
        self.group_colors.update({str(k): str(v) for k, v in (block.get("group_colors") or {}).items()})
        self.muscle_colors.update({stem(k): str(v) for k, v in (block.get("muscle_colors") or {}).items()})
        if block.get("split_pct") is not None:
            self.split_pct = float(block["split_pct"])
        if source:
            self.source.append(str(source))
        return self


def _block(path):
    import yaml
    with open(path, encoding="utf-8") as fh:
        d = yaml.safe_load(fh) or {}
    return d.get("muscle_style") if isinstance(d, dict) else None


def load(start=None):
    """Defaults <- project.yaml <- session.yaml. ``start``: a session folder (or anything
    inside one), a project folder, or None (cwd)."""
    from bioscout.project_config import find_project_yaml
    st = MuscleStyle()
    start = os.path.abspath(start or os.getcwd())
    py = find_project_yaml(start)
    if py:
        st.update(_block(py), py)
    d = start if os.path.isdir(start) else os.path.dirname(start)
    for _ in range(6):                               # nearest session.yaml at or above start
        f = os.path.join(d, "session.yaml")
        if os.path.isfile(f):
            st.update(_block(f), f)
            break
        if py and os.path.dirname(py) == d:
            break
        p = os.path.dirname(d)
        if p == d:
            break
        d = p
    return st


def stack_fill(ax, x, columns, colors, hatches=None):
    """Stacked bands that split at 0: positive parts stack up, negative parts down.
    ``columns``: list of [T] arrays (bottom band first). Returns the (pos, neg) tops."""
    import numpy as np
    pos = np.zeros(len(x))
    neg = np.zeros(len(x))
    hatches = hatches or [None] * len(columns)
    for v, col, h in zip(columns, colors, hatches):
        v = np.asarray(v, float)
        vp, vn = np.clip(v, 0, None), np.clip(v, None, 0)
        kw = dict(color=col, lw=0, hatch=h, edgecolor="white" if h else None)
        ax.fill_between(x, pos, pos + vp, **kw)
        ax.fill_between(x, neg, neg + vn, **kw)
        pos, neg = pos + vp, neg + vn
    return pos, neg
