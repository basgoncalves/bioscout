"""EMG processing as a sensitivity input (2026-12-07): the whole chain redone from the c3d's raw EMG.

    band-pass [emg_bp_low, emg_bp_high] -> optional notch (emg_notch Hz) -> full-wave rectify
    -> low-pass envelope (emg_lowpass) -> normalise (emg_norm: session | trial) -> emg_gain (session.yaml) -> [0, 1]

``session``: each channel divided by its maximum envelope over every c3d of the session (the static trial included),
as bioscout's own run_emg_normalise; ``trial``: by its maximum within the trial itself.

The raw signal is read from ``<session>/1_c3dfiles/<trial>.c3d`` at the analog rate (e.g. 2000 Hz). With
``emg_source: mot`` (or when there is no c3d) the trial's ``2_experimental/<trial>/emg.mot`` is used instead, at the
rate it is stored at, which is how bioscout itself builds emg_filtered_normalised.mot.

The envelope is put on the time grid and in the column order of the trial's own emg_filtered_normalised.mot, so CEINMS
and mew read it exactly as the original. Files:
``<session>/2_experimental/_sensitivity_emg/<tag>/<trial>.mot`` (+ maxemg.txt of that setting), made once per setting.

Plain Python (numpy, scipy, c3d): used by OpenSim and pyosim iterations alike.
"""
import os

import numpy as np

KEYS = ("emg_bp_low", "emg_bp_high", "emg_notch", "emg_lowpass", "emg_norm")
DEFAULTS = {"emg_bp_low": 20.0, "emg_bp_high": 450.0, "emg_notch": 0.0, "emg_lowpass": 6.0, "emg_norm": "session"}
ORDER = 4                                                        # Butterworth order of every stage (x2 forward-back)


def is_default(s, base=None):
    """True when the run uses the trial's own excitations (no EMG setting differs from the baseline)."""
    base = base or {}
    return all(str(s.get(k, base.get(k, DEFAULTS[k]))) == str(base.get(k, DEFAULTS[k])) for k in KEYS) and not base.get("_redo")


def _num(v):
    return f"{float(v):g}".replace(".", "p").replace("-", "m")


def tag(s):
    g = lambda k: s.get(k, DEFAULTS[k])                          # noqa: E731
    return (f"bp{_num(g('emg_bp_low'))}-{_num(g('emg_bp_high'))}_n{_num(g('emg_notch'))}_lp{_num(g('emg_lowpass'))}"
            f"_{str(g('emg_norm'))[0]}_{str(s.get('emg_source', 'c3d'))}")


def _read_mot(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        L = fh.read().splitlines()
    k = next(i for i, l in enumerate(L) if l.strip().lower() == "endheader")
    cols = L[k + 1].split()
    D = np.array([[float(x) for x in l.split()] for l in L[k + 2:] if l.strip()])
    return cols, D


def _write_mot(path, cols, D, name="emg"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"{name}\nversion=1\nnRows={len(D)}\nnColumns={len(cols)}\ninDegrees=no\nendheader\n")
        fh.write("\t".join(cols) + "\n")
        np.savetxt(fh, D, fmt="%.8f", delimiter="\t")


def _canon(label):
    import re
    return re.sub(r"[.\s]", "_", str(label).strip())


def raw_emg(session_dir, trial, channels, source="c3d"):
    """(t, {channel: signal}) at the recorded rate, t from 0 as bioscout's export (reset_time)."""
    c3d_path = os.path.join(session_dir, "1_c3dfiles", f"{trial}.c3d")
    if source == "c3d" and os.path.isfile(c3d_path):
        import warnings
        import c3d
        with open(c3d_path, "rb") as fh:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore")
                try:
                    r = c3d.Reader(fh)
                except AssertionError:                           # c3d>=0.6 is strict about the header scale
                    c3d.Reader._check_metadata = lambda self: None
                    fh.seek(0); r = c3d.Reader(fh)
                labels = [_canon(l) for l in r.analog_labels]
                blocks = [np.asarray(a) for _, _, a in r.read_frames()]
        A = np.concatenate([b if b.ndim == 2 else b[:, None] for b in blocks], axis=1)     # (channels, samples)
        fs = float(r.point_rate) * (A.shape[1] / max(len(blocks), 1))
        t = np.arange(A.shape[1]) / fs
        return t, {c: A[labels.index(c)].astype(float) for c in channels if c in labels}
    cols, D = _read_mot(os.path.join(session_dir, "2_experimental", trial, "emg.mot"))
    t = D[:, cols.index("time")]
    return t - t[0], {c: D[:, cols.index(c)] for c in channels if c in cols}


def envelope(x, fs, s):
    """One channel through the chain of setting s."""
    from scipy.signal import butter, filtfilt, iirnotch
    nyq = 0.5 * fs
    lo, hi = float(s.get("emg_bp_low", DEFAULTS["emg_bp_low"])), float(s.get("emg_bp_high", DEFAULTS["emg_bp_high"]))
    hi = min(hi, 0.95 * nyq)                                     # a 200 Hz file cannot hold a 450 Hz band
    b, a = butter(ORDER, [lo / nyq, hi / nyq], btype="band")
    y = filtfilt(b, a, x - np.mean(x))
    nf = float(s.get("emg_notch", 0) or 0)
    if nf and nf < nyq:
        bn, an = iirnotch(nf, 30.0, fs)
        y = filtfilt(bn, an, y)
    b, a = butter(ORDER, float(s.get("emg_lowpass", DEFAULTS["emg_lowpass"])) / nyq, btype="low")
    return np.clip(filtfilt(b, a, np.abs(y)), 0.0, None)


def _trials_with_emg(session_dir, source):
    """Every trial of the session with EMG (static included): from the c3d folder, else 2_experimental."""
    c3d_dir = os.path.join(session_dir, "1_c3dfiles")
    if source == "c3d" and os.path.isdir(c3d_dir):
        return sorted(os.path.splitext(f)[0] for f in os.listdir(c3d_dir) if f.lower().endswith(".c3d"))
    ex = os.path.join(session_dir, "2_experimental")
    return sorted(d for d in os.listdir(ex) if os.path.isfile(os.path.join(ex, d, "emg.mot")))


def excitations(session_dir, trial, s, log=print):
    """The trial's excitation file for setting s (made once) -> path."""
    import yaml
    s = {**DEFAULTS, **{k: v for k, v in s.items() if k in KEYS or k == "emg_source"}}
    src = str(s.get("emg_source", "c3d"))
    out_dir = os.path.join(session_dir, "2_experimental", "_sensitivity_emg", tag(s))
    out = os.path.join(out_dir, f"{trial}.mot")
    if os.path.isfile(out):
        return out
    ref = os.path.join(session_dir, "2_experimental", trial, "emg_filtered_normalised.mot")
    rcols, R = _read_mot(ref)                                    # time grid and column order CEINMS expects
    chans = [c for c in rcols if c != "time"]
    cfg = yaml.safe_load(open(os.path.join(session_dir, "session.yaml"), encoding="utf-8")) or {}
    gain = {k: float(v) for k, v in (cfg.get("emg_gain") or {}).items()}

    def env_of(tn):
        t, X = raw_emg(session_dir, tn, chans, src)
        fs = 1.0 / float(np.median(np.diff(t)))
        return t, {c: envelope(x, fs, s) for c, x in X.items()}

    if s["emg_norm"] == "session":
        mx_file = os.path.join(out_dir, "maxemg.txt")
        if os.path.isfile(mx_file):
            mx = {l.split("\t")[0]: float(l.split("\t")[1]) for l in open(mx_file) if not l.startswith(("#", "channel"))}
        else:
            mx = {c: 0.0 for c in chans}
            for tn in _trials_with_emg(session_dir, src):
                try:
                    _t, E = env_of(tn)
                except Exception as e:                           # noqa: BLE001
                    log(f"[emg sensitivity] {tn}: skipped for the session max ({type(e).__name__}: {e})")
                    continue
                for c, e in E.items():
                    mx[c] = max(mx[c], float(e.max()))
            os.makedirs(out_dir, exist_ok=True)
            with open(mx_file, "w") as fh:
                fh.write(f"# session max of the envelope, setting {tag(s)}\nchannel\tmax\n")
                fh.writelines(f"{c}\t{v:.6g}\n" for c, v in mx.items())
    t, E = env_of(trial)
    tr = R[:, 0]                                                 # both clocks start at the c3d's first frame (export reset_time)
    cols, data = ["time"], [R[:, 0]]
    for c in chans:
        e = E.get(c)
        if e is None:
            cols.append(c); data.append(R[:, rcols.index(c)]); continue
        m = mx.get(c, 0.0) if s["emg_norm"] == "session" else float(e.max())
        v = np.interp(tr, t, e) / (m if m > 1e-12 else 1.0)
        cols.append(c); data.append(np.clip(v * gain.get(c, 1.0), 0.0, 1.0))
    _write_mot(out, cols, np.column_stack(data), name=f"emg {tag(s)}")
    return out
