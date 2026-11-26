"""Classify every EMG channel in a session as good / usable / bad.

Idea from Akhundov et al. (2019, J Exp Biol 222:jeb198101), "Development of a
deep neural network for automated electromyographic pattern classification".
They hand-labelled ~87,000 sEMG recordings into four classes and trained a
ResNet50 on images of the processed signal:

    good       high signal-to-noise ratio, clear bursts
    usable     low SNR, but individual bursts still distinguishable
    noise      bursts not distinguishable from noise
    no signal  neither noise nor bursts (flat / disconnected)

Here ``noise`` and ``no signal`` are both reported as **bad** (with the reason
kept in ``detail``), so the label set is good / usable / bad.

What this module is, and is not
-------------------------------
We have no labelled training set, so this is NOT the paper's network. It keeps
the paper's preprocessing (zero offset -> band-pass -> full-wave rectify ->
6 Hz zero-lag low-pass envelope) and its decision *criteria*, and turns those
criteria into explicit, measurable features with thresholds:

* envelope SNR (dB)  -- active level (95th pct) over baseline (quietest 10 %)
* bursts             -- contiguous envelope segments above baseline + 3 SD,
                        longer than ``min_burst_s``
* active fraction    -- share of the trial spent in bursts (≈1 means the
                        "burst" is really a raised noise floor)
* mains fraction     -- power within ±2 Hz of 50/60 Hz and harmonics
* motion fraction    -- raw power below 20 Hz
* clipping           -- share of samples at the channel's absolute maximum
* relative RMS       -- channel RMS / median RMS of the session's channels

Thresholds live in ``THRESHOLDS`` and can be overridden per call. Every result
carries the features and the reasons, so a label can always be checked by eye
(``emg_quality_signals.png`` shows every channel's signal with its label).
If labelled data become available, the feature table this writes is the
natural input for a trained classifier.

Sampling-rate caveat: some exports (e.g. Charité ``emg.mot``) are resampled
to ~100 Hz. Below ~500 Hz the band-pass and spectral checks cannot see the
real EMG band; the band is clamped to Nyquist, the spectral checks are
skipped, and ``low_fs`` is added to ``detail``. Labels on such data rest on
envelope SNR / bursts only -- treat them as indicative.

Usage::

    python -m bioscout.emg.classifyer <session_dir>

    from bioscout.emg.classifyer import classify_session
    df = classify_session(session_dir)

Writes ``<session>/2_experimental/emg_quality.csv`` and
``emg_quality_signals.png`` (channel x trial grid, signal drawn in each cell).
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np

__all__ = ["THRESHOLDS", "ChannelQuality", "channel_features",
           "classify_channel", "classify_trial", "classify_session", "main"]

LABELS = ("good", "usable", "bad")

#: Decision thresholds. Change per call with ``thresholds={...}``.
THRESHOLDS: Dict[str, float] = {
    "flat_rel_rms": 0.02,       # RMS < 2 % of session median -> no signal
    "good_snr_db": 15.0,        # envelope SNR for "good"
    "usable_snr_db": 6.0,       # below this bursts are not distinguishable
    "max_active_frac": 0.9,     # bursts covering >90 % = raised noise floor
    "good_mains_frac": 0.2,
    "bad_mains_frac": 0.5,
    "good_motion_frac": 0.3,
    "bad_motion_frac": 0.6,
    "good_clip_frac": 0.005,
    "bad_clip_frac": 0.05,
    "min_burst_s": 0.05,
    "min_fs_spectral": 500.0,   # Hz; below this skip mains/motion checks
}


@dataclass
class ChannelQuality:
    trial: str
    channel: str
    label: str
    score: float                       # 0 (bad) .. 1 (good), for sorting
    detail: List[str] = field(default_factory=list)
    features: Dict[str, float] = field(default_factory=dict)

    def row(self) -> dict:
        d = {"trial": self.trial, "channel": self.channel, "label": self.label,
             "score": round(self.score, 3), "detail": "; ".join(self.detail)}
        d.update({k: (round(v, 4) if isinstance(v, float) else v)
                  for k, v in self.features.items()})
        return d


# ------------------------------------------------------------ processing
def _process(x: np.ndarray, fs: float):
    """Paper chain: offset, band-pass 30-300 Hz (clamped), rectify, 6 Hz LP."""
    from scipy.signal import butter, filtfilt
    x = np.asarray(x, float)
    x = x - np.nanmean(x)
    x = np.nan_to_num(x)
    nyq = fs / 2.0
    lo, hi = 30.0, min(300.0, 0.9 * nyq)
    padlen = 3 * 5
    if hi > lo * 1.2 and len(x) > padlen * 2:
        b, a = butter(2, [lo / nyq, hi / nyq], btype="band")
        bp = filtfilt(b, a, x)
    else:                                  # fs too low for a band-pass
        bp = x
    rect = np.abs(bp)
    if 6.0 < 0.9 * nyq and len(x) > padlen * 2:
        b, a = butter(2, 6.0 / nyq, btype="low")
        env = filtfilt(b, a, rect)
    else:
        env = rect
    return bp, np.clip(env, 0, None)


def _band_frac(f, p, bands) -> float:
    tot = p.sum()
    if tot <= 0:
        return 0.0
    m = np.zeros_like(f, bool)
    for lo, hi in bands:
        m |= (f >= lo) & (f <= hi)
    return float(p[m].sum() / tot)


def _bursts(env: np.ndarray, fs: float, thr: float, min_s: float):
    on = env > thr
    if not on.any():
        return 0, 0.0
    d = np.diff(np.r_[0, on.astype(int), 0])
    starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
    lens = (ends - starts) / fs
    keep = lens >= min_s
    return int(keep.sum()), float(lens[keep].sum() * fs / len(env))


def channel_features(x: Sequence[float], fs: float,
                     min_burst_s: float = THRESHOLDS["min_burst_s"]) -> Dict[str, float]:
    """All quality features for one raw channel."""
    from scipy.signal import welch
    x = np.asarray(x, float)
    xc = x - np.nanmean(x)
    feats: Dict[str, float] = {"fs": float(fs), "n": int(len(x))}
    feats["rms"] = float(np.sqrt(np.nanmean(xc ** 2)))
    amax = np.nanmax(np.abs(x)) if len(x) else 0.0
    # one sample always sits at the max; only a plateau (>=3 samples) is clipping
    n_at_max = int(np.sum(np.isclose(np.abs(x), amax, rtol=1e-6))) if amax > 0 else 0
    feats["clip_frac"] = n_at_max / len(x) if n_at_max >= 3 else 0.0

    bp, env = _process(x, fs)
    # baseline = quietest 10 % of the envelope (sliding 0.2 s windows)
    w = max(1, int(0.2 * fs))
    if len(env) > w:
        mov = np.convolve(env, np.ones(w) / w, mode="valid")
        q = np.quantile(mov, 0.10)
        quiet = env[:len(mov)][mov <= q]
    else:
        quiet = env
    base, base_sd = float(np.mean(quiet)), float(np.std(quiet))
    active = float(np.quantile(env, 0.95))
    eps = 1e-12
    feats["snr_db"] = float(20 * np.log10((active + eps) / (base + eps)))
    n_b, frac = _bursts(env, fs, base + 3 * base_sd, min_burst_s)
    feats["n_bursts"] = n_b
    feats["active_frac"] = frac

    if len(xc) >= 64:
        f, p = welch(xc, fs=fs, nperseg=min(len(xc), int(fs)))
        mains = [(h * m - 2, h * m + 2) for m in (50, 60) for h in (1, 2, 3)]
        feats["mains_frac"] = _band_frac(f, p, mains)
        feats["motion_frac"] = _band_frac(f, p, [(0, 20)])
        c = np.cumsum(p)
        feats["median_freq"] = float(f[np.searchsorted(c, c[-1] / 2)]) if c[-1] > 0 else 0.0
    else:
        feats.update(mains_frac=np.nan, motion_frac=np.nan, median_freq=np.nan)
    return feats


# ------------------------------------------------------------ decision
def classify_channel(feats: Dict[str, float], session_median_rms: float,
                     thresholds: Optional[Dict[str, float]] = None):
    """(label, score, reasons) from one channel's features."""
    t = {**THRESHOLDS, **(thresholds or {})}
    why: List[str] = []
    spectral = feats["fs"] >= t["min_fs_spectral"]
    if not spectral:
        why.append(f"low_fs ({feats['fs']:.0f} Hz): spectral checks skipped")

    rel = feats["rms"] / session_median_rms if session_median_rms > 0 else 1.0
    feats["rel_rms"] = float(rel)
    if feats["rms"] == 0 or rel < t["flat_rel_rms"]:
        return "bad", 0.0, why + [f"no signal (RMS {rel:.1%} of session median)"]

    snr, nb, act = feats["snr_db"], feats["n_bursts"], feats["active_frac"]
    mains = feats.get("mains_frac", np.nan) if spectral else np.nan
    motion = feats.get("motion_frac", np.nan) if spectral else np.nan
    clip = feats["clip_frac"]

    bad = []
    if snr < t["usable_snr_db"]:
        bad.append(f"SNR {snr:.1f} dB < {t['usable_snr_db']}")
    if nb == 0:
        bad.append("no distinguishable bursts")
    if act > t["max_active_frac"]:
        bad.append(f"active {act:.0%} of trial (raised noise floor)")
    if np.isfinite(mains) and mains > t["bad_mains_frac"]:
        bad.append(f"mains {mains:.0%} of power")
    if np.isfinite(motion) and motion > t["bad_motion_frac"]:
        bad.append(f"motion artefact {motion:.0%} of power")
    if clip > t["bad_clip_frac"]:
        bad.append(f"clipped {clip:.1%}")

    # continuous score: SNR mapped 0..1 between usable and good, minus penalties
    s = np.clip((snr - t["usable_snr_db"]) / (t["good_snr_db"] - t["usable_snr_db"]), 0, 1)
    for v, lim in ((mains, t["bad_mains_frac"]), (motion, t["bad_motion_frac"]),
                   (clip, t["bad_clip_frac"])):
        if np.isfinite(v):
            s -= 0.3 * min(1.0, v / lim)
    score = float(np.clip(s, 0, 1))

    if bad:
        return "bad", min(score, 0.2), why + bad

    soft = []
    if snr < t["good_snr_db"]:
        soft.append(f"SNR {snr:.1f} dB < {t['good_snr_db']}")
    if np.isfinite(mains) and mains > t["good_mains_frac"]:
        soft.append(f"mains {mains:.0%}")
    if np.isfinite(motion) and motion > t["good_motion_frac"]:
        soft.append(f"motion {motion:.0%}")
    if clip > t["good_clip_frac"]:
        soft.append(f"clipped {clip:.1%}")
    if soft:
        return "usable", min(max(score, 0.3), 0.7), why + soft
    return "good", max(score, 0.7), why


# ------------------------------------------------------------ I/O
def _read_mot(path: Path):
    from bioscout.emg.analysis import read_emg_mot
    time, chans = read_emg_mot(path)
    from bioscout.emg.normalise import emg_channel_columns
    keep = emg_channel_columns(list(chans))
    return time, {k: chans[k] for k in keep}


def classify_trial(path, trial: Optional[str] = None,
                   thresholds: Optional[Dict[str, float]] = None,
                   session_median_rms: Optional[float] = None) -> List[ChannelQuality]:
    """Classify every channel in one raw ``emg.mot``."""
    path = Path(path)
    time, chans = _read_mot(path)
    fs = 1.0 / float(np.median(np.diff(time)))
    feats = {k: channel_features(v, fs) for k, v in chans.items()}
    med = session_median_rms if session_median_rms is not None else \
        float(np.median([f["rms"] for f in feats.values()])) if feats else 0.0
    out = []
    for k, f in feats.items():
        lab, sc, why = classify_channel(f, med, thresholds)
        out.append(ChannelQuality(trial or path.parent.name, k, lab, sc, why, f))
    return out


def classify_session(session_dir, emg_filename: str = "emg.mot",
                     thresholds: Optional[Dict[str, float]] = None,
                     write: bool = True):
    """Classify all channels of all trials under ``<session>/2_experimental``.

    The no-signal check uses the median RMS across *all* trials and channels
    of the session, so a channel that is dead in every trial is still caught.
    Returns a pandas DataFrame (one row per trial x channel).
    """
    import pandas as pd
    session_dir = Path(session_dir)
    exp = session_dir / "2_experimental"
    root = exp if exp.is_dir() else session_dir
    files = sorted(root.glob(f"*/{emg_filename}"))
    if not files:
        raise FileNotFoundError(f"no */{emg_filename} under {root}")

    rms = []
    for p in files:
        time, chans = _read_mot(p)
        rms += [float(np.sqrt(np.mean((v - v.mean()) ** 2))) for v in chans.values()]
    med = float(np.median(rms)) if rms else 0.0

    results: List[ChannelQuality] = []
    for p in files:
        res = classify_trial(p, p.parent.name, thresholds, med)
        results += res

    df = pd.DataFrame([r.row() for r in results])
    if write:
        df.to_csv(root / "emg_quality.csv", index=False)
        plot_signal_matrix(df, {p.parent.name: p for p in files},
                           root / "emg_quality_signals.png")
    return df


def plot_signal_matrix(df, files, out_png):
    """Same channel x trial grid, each cell showing the signal itself.

    Grey = band-passed signal, coloured line = envelope; the cell background
    is tinted by the label. ``files`` maps trial name -> emg.mot path.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    colours = {"good": "#2ca02c", "usable": "#ff7f0e", "bad": "#d62728"}
    lab = df.pivot(index="channel", columns="trial", values="label")
    snr = df.pivot(index="channel", columns="trial", values="snr_db").reindex_like(lab)
    nr, nc = lab.shape
    fig, axs = plt.subplots(nr, nc, figsize=(1.6 + 2.6 * nc, 0.6 + 1.5 * nr),
                            squeeze=False, sharey="row")
    for j, trial in enumerate(lab.columns):
        time, chans = _read_mot(Path(files[trial]))
        fs = 1.0 / float(np.median(np.diff(time)))
        for i, ch in enumerate(lab.index):
            ax = axs[i, j]
            label = lab.iat[i, j]
            ax.set_xticks([]); ax.set_yticks([])
            if not isinstance(label, str) or ch not in chans:
                ax.set_facecolor("0.92"); continue
            col = colours[label]
            bp, env = _process(chans[ch], fs)
            ax.set_facecolor(matplotlib.colors.to_rgba(col, 0.12))
            ax.plot(time, bp, lw=0.4, color="0.55")
            ax.plot(time, env, lw=1.3, color=col)
            for sp in ax.spines.values():
                sp.set_edgecolor(col); sp.set_linewidth(2)
            ax.text(0.98, 0.95, f"{label} {snr.iat[i, j]:.0f} dB",
                    transform=ax.transAxes, ha="right", va="top",
                    fontsize=7, color=col, weight="bold")
            if i == 0:
                ax.set_title(trial, fontsize=9)
            if j == 0:
                ax.set_ylabel(ch.replace("EMG_Channels_", ""), fontsize=8,
                              rotation=0, ha="right", va="center")
    fig.suptitle("EMG channel quality — signals (grey: band-passed, colour: envelope)",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(out_png, dpi=130)
    plt.close(fig)


def summary(df) -> str:
    """Channel x trial label grid as text."""
    grid = df.pivot(index="channel", columns="trial", values="label")
    return grid.to_string()


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("session_dir")
    ap.add_argument("--emg-file", default="emg.mot")
    a = ap.parse_args(argv)
    df = classify_session(a.session_dir, a.emg_file)
    print(summary(df))
    print("\n" + df["label"].value_counts().to_string())


if __name__ == "__main__":
    main()
