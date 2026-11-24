"""bioscout.simulate.moco.io -- .sto writing (OpenSim SO layout, so JRA / plots read Moco like SO)."""
from __future__ import annotations

from typing import Sequence

import numpy as np


def write_sto(path: str, time: Sequence[float], labels: Sequence[str], data, name: str = "moco",
              in_degrees: bool = False) -> str:
    data = np.asarray(data, float)
    with open(path, "w") as fh:
        fh.write(f"{name}\nversion=1\nnRows={len(time)}\nnColumns={len(labels) + 1}\n"
                 f"inDegrees={'yes' if in_degrees else 'no'}\nendheader\n")
        fh.write("time\t" + "\t".join(labels) + "\n")
        for t, row in zip(time, data):
            fh.write(f"{t:.8g}\t" + "\t".join(f"{v:.8g}" for v in row) + "\n")
    return path


def read_sto(path: str):
    """-> (labels without time, time array, data array)."""
    with open(path) as fh:
        lines = fh.read().splitlines()
    i = next(k for k, l in enumerate(lines) if l.strip().lower() == "endheader")
    labs = lines[i + 1].split("\t")
    a = np.loadtxt(lines[i + 2:], ndmin=2)
    return labs[1:], a[:, 0], a[:, 1:]
