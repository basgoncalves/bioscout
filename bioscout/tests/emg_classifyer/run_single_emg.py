"""Run the EMG quality classifier on ONE emg.mot file.

Self-running: needs only numpy, scipy, pandas and matplotlib plus the
classifier itself, found in this order:

  1. ``bioscout.emg.classifyer`` (bioscout installed or on the path), else
  2. a ``classifyer.py`` copied next to this script, else
  3. ``bioscout/emg/classifyer.py`` of the repo this script sits in.

So to share it, send this file together with ``bioscout/emg/classifyer.py``.
The classifier is used unchanged; only the file reading lives here, so
nothing from the rest of bioscout is needed.

Usage::

    python run_single_emg.py                      # default example file
    python run_single_emg.py path/to/emg.mot
    python run_single_emg.py path/to/emg.mot --channels "-"   # only names containing "-"
    python run_single_emg.py path/to/emg.mot --out results/

Writes ``emg_quality.csv`` and ``emg_quality_signals.png`` next to the file
(or into ``--out``), and prints the labels.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DEFAULT = (HERE.parents[2] / "example_data" / "running" / "Athlete008"
           / "session1" / "run_baseline1" / "emg.mot")


def _load_classifier():
    try:
        from bioscout.emg import classifyer as c
        return c
    except ImportError:
        pass
    import importlib.util
    for f in (HERE / "classifyer.py",                       # copy sent alongside
              HERE.parents[1] / "emg" / "classifyer.py"):  # repo checkout
        if f.is_file():
            spec = importlib.util.spec_from_file_location("classifyer", f)
            c = importlib.util.module_from_spec(spec)
            sys.modules["classifyer"] = c
            spec.loader.exec_module(c)
            return c
    raise ImportError("classifyer.py not found: install bioscout or put "
                      "classifyer.py next to this script")


def read_mot(path: Path):
    """OpenSim .mot/.sto -> (time, {column: values}), time column dropped."""
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    start = next((i + 1 for i, ln in enumerate(lines)
                  if ln.strip().lower() == "endheader"), 0)
    header = lines[start].split()
    data = np.array([[float(x) for x in ln.split()]
                     for ln in lines[start + 1:] if ln.strip()], float)
    if data.size == 0:
        raise ValueError(f"no data rows in {path}")
    return data[:, 0], {n: data[:, j] for j, n in enumerate(header) if j > 0}


def run(path, channels: str | None = None, out_dir=None, thresholds=None):
    """Classify every channel of one emg.mot; returns the results DataFrame."""
    import pandas as pd
    c = _load_classifier()
    path = Path(path)
    time, chans = read_mot(path)
    chans = {k: v for k, v in chans.items()
             if k.lower() != "time"
             and not k.endswith(("_rectified", "_bandpass", "_envelope"))
             and (channels is None or re.search(channels, k))}
    if not chans:
        raise ValueError(f"no channels left in {path} (filter {channels!r})")

    # Exports are often zero-padded to the full trial length (Athlete008: data
    # only 4.3-5.0 s of 6.15 s). Exact-zero padding is not a baseline -- it
    # would put the "quiet" level at 0 and every SNR near 200 dB -- so keep
    # only the rows where any channel is non-zero.
    X = np.column_stack(list(chans.values()))
    live = np.where((X != 0).any(axis=1))[0]
    if live.size == 0:
        raise ValueError(f"{path}: every channel is zero")
    a, b = live[0], live[-1] + 1
    if a > 0 or b < len(time):
        print(f"trimmed zero padding: data {time[a]:.3f}-{time[b - 1]:.3f} s "
              f"of {time[0]:.3f}-{time[-1]:.3f} s")
    time = time[a:b]
    chans = {k: v[a:b] for k, v in chans.items()}

    fs = 1.0 / float(np.median(np.diff(time)))
    feats = {k: c.channel_features(v, fs) for k, v in chans.items()}
    med = float(np.median([f["rms"] for f in feats.values()]))
    trial = path.parent.name
    rows = []
    for k, f in feats.items():
        lab, sc, why = c.classify_channel(f, med, thresholds)
        rows.append(c.ChannelQuality(trial, k, lab, sc, why, f).row())
    df = pd.DataFrame(rows)

    out = Path(out_dir) if out_dir else path.parent
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "emg_quality.csv", index=False)
    plot_grid(c, df, time, chans, fs, out / "emg_quality_signals.png", title=str(path))
    return df


def plot_grid(c, df, time, chans, fs, out_png, title="", ncols=4):
    """One cell per channel in file order, same look as the classifier's
    signal matrix (grey band-passed, coloured envelope, tinted by label)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    colours = {"good": "#2ca02c", "usable": "#ff7f0e", "bad": "#d62728"}
    res = df.set_index("channel")
    names = list(chans)
    ncols = min(ncols, len(names))
    nrows = -(-len(names) // ncols)
    fig, axs = plt.subplots(nrows, ncols, figsize=(3.2 * ncols, 1.5 * nrows + 0.8),
                            squeeze=False)
    for ax in axs.flat:
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_visible(False)
    for ax, ch in zip(axs.flat, names):
        ax.set_visible(True)
        lab, snr = res.at[ch, "label"], res.at[ch, "snr_db"]
        col = colours[lab]
        bp, env = c._process(chans[ch], fs)
        ax.set_facecolor(matplotlib.colors.to_rgba(col, 0.12))
        ax.plot(time, bp, lw=0.4, color="0.55")
        ax.plot(time, env, lw=1.3, color=col)
        for sp in ax.spines.values():
            sp.set_edgecolor(col); sp.set_linewidth(2)
        ax.set_title(ch, fontsize=8, loc="left")
        ax.text(0.98, 0.95, f"{lab} {snr:.0f} dB", transform=ax.transAxes,
                ha="right", va="top", fontsize=7, color=col, weight="bold")
    counts = df["label"].value_counts()
    fig.suptitle(f"{title}\nEMG channel quality — good {counts.get('good', 0)}, "
                 f"usable {counts.get('usable', 0)}, bad {counts.get('bad', 0)} "
                 "(grey: band-passed, colour: envelope)", fontsize=9)
    fig.tight_layout()
    fig.savefig(out_png, dpi=120)
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser(description="EMG quality for one emg.mot")
    ap.add_argument("emg_file", nargs="?", default=str(DEFAULT))
    ap.add_argument("--channels", default=None,
                    help="regex; keep only channels whose name matches")
    ap.add_argument("--out", default=None, help="output folder (default: next to file)")
    a = ap.parse_args(argv)
    df = run(a.emg_file, a.channels, a.out)
    print(f"{a.emg_file}\n")
    print(df[["channel", "label", "score", "snr_db", "detail"]].to_string(index=False))
    print("\n" + df["label"].value_counts().to_string())
    print(f"\nwritten: {Path(a.out) if a.out else Path(a.emg_file).parent}"
          "/emg_quality.csv, emg_quality_signals.png")


if __name__ == "__main__":
    main()
