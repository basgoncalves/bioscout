"""One trial's result files -> the 101-point curves the session page draws.

Python twin of ``summaryData`` (summary_web/summaryhtml.js) followed by ``reduce`` + the body
positions / orientations of ``sessionPage`` (summary_web/sessionhtml.js). The session summary
used to embed every trial's (thinned) .sto/.mot files and let the browser parse, filter and
normalise all of them each time the page opened; now that work is done once, here, when the page
is built, and the page only draws (2026-12-01).

Same input as the JavaScript (the ``files`` dict of :func:`bioscout.plot.live.collect`), same
output structure, checked number by number against it (``tests/test_session_reduce.py`` runs the
JavaScript with node when node is installed). The trial page and the live page still use
``summaryData`` itself: a change to what a curve IS must be made in both places.

Plain Python (no numpy, no OpenSim, no pyosim): both engines' results go through it.
"""
from __future__ import annotations

import math
import re

N = 101
NAN = float("nan")

METHODS = [
    dict(key="so", label="SO", act="SO_StaticOptimization_activation.sto", force="SO_StaticOptimization_force.sto",
         jra="jra_so.sto", contrib="jra_so_contrib.sto", mom="SO_StaticOptimization_moments_contrib.sto"),
    dict(key="ceinms", label="CEINMS", act="CEINMS_activations.sto", force="CEINMS_forces.sto",
         passive="CEINMS_forces_passive.sto", jra="jra_ceinms.sto", contrib="jra_ceinms_contrib.sto"),
    dict(key="moco", label="MOCO", act="MOCO_activations.sto", force="MOCO_forces.sto",
         passive="MOCO_forces_passive.sto", jra="jra_moco.sto", contrib="jra_moco_contrib.sto"),
    dict(key="mew", label="MEW", act="MEW_activations.sto", force="MEW_forces.sto",
         passive="MEW_forces_passive.sto", jra="jra_mew.sto", contrib="jra_mew_contrib.sto"),
    dict(key="cmc", label="CMC", act="CMC_activations.sto", force="CMC_forces.sto", jra="jra_cmc.sto",
         contrib="jra_cmc_contrib.sto"),
]
GROUPS = [("Gluteus_maximus", r"^glmax"), ("Gluteus_med+min", r"^gl(med|min)"), ("Iliopsoas", r"^(iliacus|psoas)"),
          ("Adductors", r"^add|^grac"), ("Hamstrings", r"^(bflh|bfsh|semimem|semiten)"), ("Rectus_femoris", r"^recfem"),
          ("Vasti", r"^vas"), ("Gastrocnemius", r"^gas"), ("Soleus", r"^soleus"), ("Tibialis_anterior", r"^tibant"),
          ("Other_muscles", r".")]
GROUPS = [(g, re.compile(p)) for g, p in GROUPS]
JOINTS = [
    dict(key="hip", coord="hip_flexion", jra=lambda s: re.compile(rf"^hip_{s}_on_femur_{s}_in_femur_{s}_f[xyz]$"),
         mk=["ASI", "PSI", "SACR", "PELV", "GTR", "THI"]),
    dict(key="knee", coord="knee_angle",
         jra=lambda s: re.compile(rf"^(tibial_plat_weld|walker_knee|knee)_{s}_on_.*_f[xyz]$|^Lerner_knee_{s}_on_.*_f[xyz]$"),
         mk=["THI", "FC", "KNE", "MCO", "LCO", "TIB", "TUTI", "SHANK"]),
    dict(key="ankle", coord="ankle_angle", jra=lambda s: re.compile(rf"^ankle_{s}_on_talus_{s}_in_talus_{s}_f[xyz]$"),
         mk=["TIB", "SHANK", "CAFI", "MAL", "MMA", "LMA", "HEE", "MT", "MET", "TOE"]),
]
MOMENT_DOFS = ["hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "knee_adduction", "ankle_angle", "subtalar_angle"]   # knee_adduction: models that have it (2026-12-03)
MA_COORDS = ["hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "knee_adduction", "ankle_angle", "subtalar_angle"]
KEY_MUSCLES = ["glmax1", "glmed1", "iliacus", "addlong", "recfem", "vaslat", "vasmed", "bflh", "semiten", "gasmed",
               "soleus", "tibant"]
KNEE = re.compile(r"(^|\|)knee_angle_([rl])(_moment|_force|_reserve)?(\||$)")
_MA_KNEE = re.compile(r"^_MuscleAnalysis_(MomentArm|Moment)_knee_angle_([rl])\.sto$")
_VAR = re.compile(r"^(mew_[^.]+?)__forces\.sto$")


def _fin(v):
    return v is not None and v == v and v not in (math.inf, -math.inf)


def group_of(m):
    b = re.sub(r"_[rl]$", "", m)
    return next(g for g, rx in GROUPS if rx.search(b))


def _num(x):
    try:
        return float(x)
    except ValueError:
        return NAN


class Sto:
    """An OpenSim .sto/.mot text: ``cols``, ``t`` and ``col(name)`` (None when absent)."""

    def __init__(self, text):
        L = re.split(r"\r?\n", text)
        h = next((i for i, l in enumerate(L) if l.strip().lower() == "endheader"), -1)
        self.cols = L[h + 1].split()
        self.rows = [[_num(x) for x in l.split()] for l in L[h + 2:] if l.strip()]
        self._ix = {}
        for i, c in enumerate(self.cols):
            self._ix.setdefault(c, i)
        self._c, self._neg = {}, None
        self.t = self.col("time")

    def col(self, n):
        if n not in self._c:
            i = self._ix.get(n)
            v = None if i is None else [r[i] if i < len(r) else NAN for r in self.rows]
            if v is not None and self._neg and self._neg(n):
                v = [-x for x in v]
            self._c[n] = v
        return self._c[n]


def interp(tx, ty, t):
    out, k, n = [0.0] * len(t), 0, len(tx)
    for i, x in enumerate(t):
        while k < n - 2 and tx[k + 1] < x:
            k += 1
        a = tx[k]
        b = tx[k + 1] if k + 1 < n else a
        f = min(1.0, max(0.0, (x - a) / (b - a))) if b > a else 0.0
        y1 = ty[k + 1] if k + 1 < len(ty) else ty[k]
        out[i] = ty[k] + f * (y1 - ty[k])
    return out


def _round(v, d):
    """JavaScript's Number.toFixed(d) (half away from zero on the decimal value)."""
    r = round(v, d)
    return 0.0 if r == 0 else r


def r3(a):
    return [(_round(v, 3) if _fin(v) else None) for v in a]


def norm(t, y, t0=None, t1=None, d=3):
    """y on time t -> 101 points over [t0, t1] (the trial's window), rounded to ``d`` decimals."""
    if not y or not t or len(t) < 2:
        return None
    t0 = t[0] if t0 is None else t0
    t1 = t[-1] if t1 is None else t1
    out, k, n = [None] * N, 0, len(t)
    for i in range(N):
        x = t0 + (t1 - t0) * i / (N - 1)
        while k < n - 2 and t[k + 1] < x:
            k += 1
        a, b, ya, yb = t[k], t[k + 1], y[k], y[k + 1]
        if ya is None or yb is None:
            continue
        v = ya + (yb - ya) * min(1.0, max(0.0, (x - a) / (b - a))) if b > a else ya
        out[i] = _round(v, d) if _fin(v) else None
    return out


# ---- EMG envelope (simfigs.js emgEnvelope): 20-450 Hz band-pass, rectify, 6 Hz low-pass ------------
def _biquad(fc, fs, kind):
    w = 2 * math.pi * min(fc, fs * 0.49) / fs
    c, al = math.cos(w), math.sin(w) / (2 * math.sqrt(0.5))
    a0 = 1 + al
    b = [(1 - c) / 2, 1 - c, (1 - c) / 2] if kind == "low" else [(1 + c) / 2, -(1 + c), (1 + c) / 2]
    return [v / a0 for v in b], [1, -2 * c / a0, (1 - al) / a0]


def _filt(x, ba):
    (b0, b1, b2), (_, a1, a2) = ba
    y = [0.0] * len(x)
    if not x:
        return y
    x1 = x2 = y1 = y2 = x[0]
    for n, xn in enumerate(x):
        v = b0 * xn + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, xn, y1, v
        y[n] = v
    return y


def _filtfilt(x, ba):
    return _filt(_filt(x, ba)[::-1], ba)[::-1]


def emg_envelope(x, t):
    fs = 1 / (((t[-1] - t[0]) / (len(t) - 1)) or 1e-3)
    y = [v if _fin(v) else 0.0 for v in x]
    if fs > 200:
        y = _filtfilt(y, _biquad(20, fs, "high"))
        y = _filtfilt(y, _biquad(min(450, fs * 0.45), fs, "low"))
    m = sum(y) / (len(y) or 1)
    return _filtfilt([abs(v - m) for v in y], _biquad(6, fs, "low"))


def _ckey(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def emg_column(cols, ch):
    return ch if ch in cols else next((c for c in cols if _ckey(c) == _ckey(ch)), None)


# ---- summaryData + reduce -----------------------------------------------------------------------
def reduce_trial(files, mass=0, emg_map=None, measured_side="", time_range=None):
    """-> {"R": curves, "B": body positions | None, "Q": body quaternions | None, "G": ground reaction
    vectors | None, "dur": window length (s), "mass"}, or None without IK."""
    mass = mass or 0
    raw = {}

    def S0(n):
        if n not in raw:
            raw[n] = Sto(files[n]) if files.get(n) else None
        return raw[n]

    # one knee sign convention (extension positive), per side: see summaryData
    flip = {"r": False, "l": False}
    for s in "rl":
        A = S0(f"_MuscleAnalysis_MomentArm_knee_angle_{s}.sto")
        q = [c for c in ((A.col(f"{m}_{s}") or A.col(m)) if A else None
                         for m in ("vaslat", "vasint", "vasmed", "recfem", "vas_lat", "vas_int", "vas_med", "rect_fem")) if c]
        if q:
            v = [x for c in q for x in c if _fin(x)]
            flip[s] = sum(v) / (len(v) or 1) < 0
            continue
        I = S0("joint_angles.mot") or S0("ik.mot")
        k = I.col(f"knee_angle_{s}") if I else None
        if k:
            flip[s] = sum(k) / len(k) > 0
    flipped = {}

    def S(n):
        if not (flip["r"] or flip["l"]):
            return S0(n)
        if n not in flipped:
            d = Sto(files[n]) if files.get(n) else None
            if d:
                ma = _MA_KNEE.match(n)
                if ma:
                    d._neg = (lambda c: c != "time") if flip[ma.group(2)] else None
                else:
                    d._neg = lambda c: bool((lambda m: m and flip[m.group(2)])(KNEE.search(c)))
            flipped[n] = d
        return flipped[n]

    ik = S("joint_angles.mot") or S("ik.mot")
    if not ik:
        return None
    idd, err = S("inverse_dynamics.sto"), S("ik_marker_errors_all.sto")
    tk = ik.t
    if idd and len(idd.t) > 2:
        lo, hi = idd.t[0] - 1e-9, idd.t[-1] + 1e-9
        in_win = lambda x: lo <= x <= hi                         # noqa: E731
    else:
        in_win = lambda x: True                                  # noqa: E731
    t = [x for x in tk if in_win(x)]
    if len(t) <= 2:
        t = tk
    # the trial's window in session.yaml (time_range) wins over whatever span the result files have, so a run
    # left over from an older, longer window is drawn over the current one -- not stretched (2026-12-03)
    if time_range and len(time_range) == 2:
        _w = [x for x in t if float(time_range[0]) - 1e-6 <= x <= float(time_range[1]) + 1e-6]
        if len(_w) > 2:
            t = _w
    bw = mass * 9.81 if mass else 0
    T = r3(t)                                                    # the page's time axis (summaryData's D.t)
    nm = lambda y, d=3: norm(T, y, d=d)                          # noqa: E731
    R = {"sides": {}, "methods": {}, "invivo": {}, "mlabels": {}, "kin": {}}
    R["kin"] = {c: nm(r3(interp(tk, ik.col(c), t))) for c in ik.cols if c != "time"}

    LIG = S("_LigamentMoments.sto")
    var = sorted({m.group(1) for m in (_VAR.match(n) for n in files) if m})
    methods = METHODS + [dict(key=k, label="MEW " + k[4:], act=k + "__activations.sto", force=k + "__forces.sto",
                              passive=k + "__forces_passive.sto", jra="jra_" + k + ".sto",
                              contrib="jra_" + k + "_contrib.sto") for k in var]
    methods = [dict(me, F=S(me["force"]), J=S(me["jra"]), C=S(me["contrib"]), Mc=S(me["mom"]) if me.get("mom") else None)
               for me in methods]
    for me in methods:
        R["methods"][me["key"]] = bool(me["F"] or me["J"])
        R["mlabels"][me["key"]] = me["label"]

    B = Q = None
    bp = S("body_positions.sto")
    if bp:
        names = []
        for c in bp.cols:
            if c.endswith("_x") and c[:-2] not in names and bp.col(c[:-2] + "_y") and bp.col(c[:-2] + "_z"):
                names.append(c[:-2])
        B = {b: [nm(r3(interp(bp.t, bp.col(f"{b}_{a}"), t))) for a in "xyz"] for b in names}
        bq = S0("body_orientations.sto")
        if bq:
            Q = {b: [nm([_round(v, 4) if _fin(v) else None for v in interp(bq.t, bq.col(f"{b}_{a}"), t)], 4)
                     for a in ("qw", "qx", "qy", "qz")] for b in names if bq.col(b + "_qw")} or None

    # ground reaction force vectors + points of application (summaryData's grf3), for the 3D view
    G, grf = [], S("grf.mot")
    if grf:
        for c in grf.cols:
            if not c.endswith("_vy") or "moment" in c:
                continue
            k = c[:-3]
            f, pp = [grf.col(f"{k}_v{a}") for a in "xyz"], [grf.col(f"{k}_p{a}") for a in "xyz"]
            if not (all(f) and all(pp)):
                continue
            F = [r3(interp(grf.t, v, t)) for v in f]
            if any(v is not None and v > 20 for v in F[1]):
                G.append({"F": [nm(v, 1) for v in F], "P": [nm(r3(interp(grf.t, v, t))) for v in pp]})

    def mom_groups(me, q, ma):
        """{group: moment per kg, unrounded} of one method about coordinate q (summaryData, both branches)."""
        grp, Mc, F = {}, me["Mc"], me["F"]
        if Mc and any(c.startswith(q + "|") for c in Mc.cols):
            for c in Mc.cols:
                if not c.startswith(q + "|") or c.endswith("|ID"):
                    continue
                mu = c[len(q) + 1:]
                g = "Reserve_actuators" if mu == "reserve" else group_of(mu)
                y, acc = interp(Mc.t, Mc.col(c), t), grp.setdefault(g, [0.0] * len(t))
                for i, v in enumerate(y):
                    acc[i] += v / (mass or 1)
            return grp, True
        if F and ma:
            for mu in F.cols:
                if mu == "time" or not ma.col(mu):
                    continue
                f, a = interp(F.t, F.col(mu), t), interp(ma.t, ma.col(mu), t)
                if not any(abs(x) > 1e-4 for x in a):
                    continue
                acc = grp.setdefault(group_of(mu), [0.0] * len(t))
                for i in range(len(t)):
                    acc[i] += f[i] * a[i] / (mass or 1)
            rs = F.col(f"{q}_reserve")
            if rs:
                grp["Reserve_actuators"] = [v / (mass or 1) for v in interp(F.t, rs, t)]
            return grp, True
        return grp, False

    tot = lambda gs: [sum((y[i] or 0) if _fin(y[i]) else 0 for y in gs) for i in range(len(t))]   # noqa: E731

    for s in "rl":
        o = {"joints": {}, "muscles": {}}
        for J in JOINTS:
            q, r = f"{J['coord']}_{s}", {"angle": None, "id": None, "m": {}, "rmse": None}
            if ik.col(q):
                r["angle"] = nm(r3(interp(tk, ik.col(q), t)))
            if err:
                Ls = s.upper()
                mk = [c for c in err.cols if c != "time" and any(p in c.upper() for p in J["mk"])
                      and (c.upper().startswith(Ls) or (J["key"] == "hip" and re.search("SACR", c, re.I)))]
                v = [x for c in mk for x, tt in zip(err.col(c), err.t) if in_win(tt) and _fin(x)]
                if v:
                    r["rmse"] = _round(1000 * math.sqrt(sum(x * x for x in v) / len(v)), 1)
            if idd and idd.col(f"{q}_moment"):
                r["id"] = nm(r3([(v / mass if mass else v) for v in interp(idd.t, idd.col(f"{q}_moment"), t)]))
            ma = S(f"_MuscleAnalysis_MomentArm_{q}.sto")
            for me in methods:
                m = {"jcf": None, "mom": None, "groups": {}, "mgroups": {}}
                grp, has = mom_groups(me, q, ma)
                if has:
                    mg = {g: r3(y) for g, y in grp.items()}
                    mt = r3(tot(list(grp.values())))
                    if LIG and LIG.col(q):
                        mg["Ligaments"] = r3([v / (mass or 1) for v in interp(LIG.t, LIG.col(q), t)])
                        mt = r3(tot(list(mg.values())))
                    m["mgroups"] = {g: nm(y) for g, y in mg.items()}
                    m["mom"] = nm(mt)
                if me["J"]:
                    rx = J["jra"](s)
                    cs = [c for c in me["J"].cols if rx.search(c)][:3]
                    if len(cs) == 3:
                        cc = [me["J"].col(c) for c in cs]
                        mag = [math.hypot(cc[0][i], cc[1][i], cc[2][i]) for i in range(len(me["J"].t))]
                        m["jcf"] = nm(r3([(v / bw if bw else v) for v in interp(me["J"].t, mag, t)]))
                if me["C"]:
                    pre = f"{J['key']}_{s}|"
                    for c in me["C"].cols:
                        if c.startswith(pre):
                            m["groups"][c[len(pre):]] = nm(r3([(v / bw if bw else v) for v in interp(me["C"].t, me["C"].col(c), t)]))
                r["m"][me["key"]] = m
            o["joints"][J["key"]] = r

        # muscles: the EMG-mapped ones first, then the key muscles (12 at most)
        nfl, emg = S("_MuscleAnalysis_NormalizedFiberLength.sto"), S("emg.mot")
        acts = {me["key"]: (S(me["act"]) if me.get("act") else None) for me in methods}
        ch_of = {}
        for ch, mus in (emg_map or {}).items():
            for m_ in mus or []:
                if m_.endswith("_" + s):
                    ch_of.setdefault(m_, ch)
        have = lambda m_: any(a and a.col(m_) for a in acts.values()) or bool(nfl and nfl.col(m_))   # noqa: E731
        lst = [m_ for m_ in dict.fromkeys(list(ch_of) + [k + "_" + s for k in KEY_MUSCLES]) if have(m_)][:12]
        env = {}
        for m_ in lst:
            mu = {"emg": None, "channel": None, "act": {}, "force": {}, "passive": {}, "nfl": None, "vel": None, "ma": {}}
            for k, a in acts.items():
                if a and a.col(m_):
                    mu["act"][k] = nm(r3(interp(a.t, a.col(m_), t)))
            if nfl and nfl.col(m_):
                L = interp(nfl.t, nfl.col(m_), t)
                mu["nfl"] = nm(r3(L))
                n_ = len(L)
                v = [(L[min(n_ - 1, i + 1)] - L[max(0, i - 1)]) / ((t[min(n_ - 1, i + 1)] - t[max(0, i - 1)]) or 1) for i in range(n_)]
                mu["vel"] = nm(r3([sum(v[max(0, i - 2):i + 3]) / len(v[max(0, i - 2):i + 3]) for i in range(n_)]))
            for qc in MA_COORDS:
                A = S(f"_MuscleAnalysis_MomentArm_{qc}_{s}.sto")
                if A and A.col(m_):
                    y = [1000 * v for v in interp(A.t, A.col(m_), t)]
                    if any(abs(v) > 1 for v in y):
                        mu["ma"][qc] = nm(r3(y))
            for me in methods:
                if not (me["F"] and me["F"].col(m_)):
                    continue
                mu["force"][me["key"]] = nm(r3(interp(me["F"].t, me["F"].col(m_), t)))
                Pf = S(me["passive"]) if me.get("passive") else None
                if Pf and Pf.col(m_):
                    mu["passive"][me["key"]] = nm(r3(interp(Pf.t, Pf.col(m_), t)))
            ch = ch_of.get(m_)
            col = emg_column(emg.cols, ch) if emg and ch else None
            if col:
                if col not in env:
                    e = emg_envelope(emg.col(col), emg.t)
                    srt = sorted(e)
                    top = srt[int(0.995 * (len(srt) - 1))] or 1
                    env[col] = [min(1.0, v / top) for v in e]
                mu["emg"], mu["channel"] = nm(r3(interp(emg.t, env[col], t))), ch
            o["muscles"][m_] = mu

        LF = S("_LigamentForces.sto")
        o["ligaments"] = {}
        if LF:
            for n_ in dict.fromkeys(c[:-6] for c in LF.cols if c.endswith("|force")):
                if not n_.endswith("_" + s):
                    continue
                g = lambda k: nm(r3(interp(LF.t, LF.col(f"{n_}|{k}"), t))) if LF.col(f"{n_}|{k}") else None   # noqa: E731
                o["ligaments"][n_] = {"force": g("force"), "strain": g("strain"), "AP": g("AP"), "ML": g("ML"), "V": g("V")}
        o["ligMoments"] = {}
        if LIG:
            order = lambda c: next((i for i, k in enumerate(("flexion", "adduction", "rotation")) if k in c), -1)   # noqa: E731
            for c in sorted((c for c in LIG.cols if c != "time" and c.endswith("_" + s) and c.startswith("hip_")), key=order):
                o["ligMoments"][c[:-2]] = nm(r3(interp(LIG.t, LIG.col(c), t)))
        o["moms"] = {}
        for d in MOMENT_DOFS:
            q = f"{d}_{s}"
            ma, idc, per = S(f"_MuscleAnalysis_MomentArm_{q}.sto"), (idd.col(f"{q}_moment") if idd else None), {}
            for me in methods:
                grp, _ = mom_groups(me, q, ma)
                if not grp:
                    continue
                if LIG and LIG.col(q):
                    grp["Ligaments"] = [v / (mass or 1) for v in interp(LIG.t, LIG.col(q), t)]
                per[me["key"]] = {g: nm(r3(y)) for g, y in grp.items()}
            if per:
                o["moms"][d] = {"id": nm(r3([(v / mass if mass else v) for v in interp(idd.t, idc, t)])) if idc else None, "m": per}
        R["sides"][s] = o

    iv = S("invivo_jcf.mot")
    if iv:
        joints = {}
        for j in ("hip", "knee", "ankle"):
            cBW, cN = iv.col(f"{j}_measured_f_BW"), iv.col(f"{j}_measured_f")
            y = list(cBW) if cBW and bw else [(v / bw if bw else v) for v in cN] if cN else None
            if y:
                joints[j] = norm(r3(iv.t), r3(y), T[0], T[-1])
        if joints:
            R["invivo"] = dict(joints, side=str(measured_side or "").lower()[:1])
    return {"R": R, "B": B, "Q": Q, "G": G or None, "dur": _round(t[-1] - t[0], 3), "mass": mass or None}
