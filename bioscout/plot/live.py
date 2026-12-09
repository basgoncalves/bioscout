"""bioscout.plot.live -- a live results page while a ``bioscout`` command runs.

The same page as BioScout Web's "Live results" panel (+ MEW and CMC) (bioscout_web
``src/summaryhtml.js``: GRF, joint angles, pelvis residuals, joint contact
forces, muscle contributions, activations vs EMG, fibre lengths; SO / CEINMS /
MOCO / Compare, right / left), fed from the trial folders on disk and redrawn
after every step.

How it runs:
  * ONE small server per computer (http://127.0.0.1:8790), started in the
    background by the first command that wants it; it outlives the command, so
    the page keeps the final results, and every later command reuses it. It
    stops by itself after 2 h without a page asking.
  * A command tells it what it is doing through ``~/.bioscout/live.json``
    (trials of the run + the trial / step running now): :func:`begin`,
    :func:`step`. The page follows the running trial (untick "follow" to stay).
  * The page's JavaScript is bioscout/plot/summary_web/summaryhtml.js -- the one
    copy, also used by summary.html and (via jsDelivr) by bioscout_web -- so all
    three show exactly the same figures. No bioscout_web folder is needed.

Off: ``live_results: false`` in ``bioscout -settings`` (or BIOSCOUT_LIVE=0).
bioscout_web folder: ``web_dir`` (BIOSCOUT_WEB_DIR); empty = ../bioscout_web
next to the bioscout repo.

    python -m bioscout.plot.live serve      the server (what begin() starts)
    python -m bioscout.plot.live open TRIAL show one trial folder now
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import urlopen

PORT = int(os.environ.get("BIOSCOUT_LIVE_PORT", 8790))
URL = f"http://127.0.0.1:{PORT}/"
IDLE_S = 2 * 3600
SUMMARY_WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "summary_web")
SUMMARY = "summary_live.html"  # no longer written (2026-11-25); <trial>/summary.html (plot/trial_summary.py) is the only saved page
_STATE_LOCK = threading.Lock()
_opened = False


# --------------------------------------------------------------------- setup --
def enabled():
    return os.environ.get("BIOSCOUT_LIVE", "1").strip().lower() not in ("0", "false", "off", "no")


def state_path():
    return os.path.join(os.path.expanduser("~"), ".bioscout", "live.json")


def web_dir():
    """bioscout_web folder (has src/summaryhtml.js), or None."""
    cands = [os.environ.get("BIOSCOUT_WEB_DIR", "")]
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cands += [os.path.join(os.path.dirname(repo), "bioscout_web"), os.path.join(repo, "bioscout_web")]
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "src", "summaryhtml.js")):
            return os.path.abspath(c)
    return None


def _read_state():
    try:
        with open(state_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:                                            # noqa: BLE001
        return {"trials": [], "current": None, "step": "", "t": 0}


RUN_STALE_S = 2 * 3600          # a run whose last step is older than this is taken as gone (killed, crashed)


def _pid_alive(pid):
    """True unless the process is known to be gone (a crash or a closed terminal leaves no 'ended' mark)."""
    try:
        pid = int(pid)
        if os.name == "nt":
            import ctypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            code = ctypes.c_ulong()
            ok = k.GetExitCodeProcess(h, ctypes.byref(code)); k.CloseHandle(h)
            return not ok or code.value == 259             # STILL_ACTIVE
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, ValueError):
        return False
    except Exception:                                            # noqa: BLE001
        return True


def _runs(s):
    """{pid: {current, step, t, trials}} of the commands still running (ended, stale or dead ones dropped)."""
    now = time.time()
    return {k: r for k, r in (s.get("runs") or {}).items()
            if not r.get("ended") and now - float(r.get("t") or 0) < RUN_STALE_S and _pid_alive(k)}


def _mine(s, **kw):
    """Update this command's entry (and the top-level 'latest' fields the older pages read)."""
    runs = _runs(s)
    me = runs.setdefault(str(os.getpid()), {})
    me.update(kw, t=time.time())
    s["runs"] = runs
    s.update({k: v for k, v in kw.items() if k in ("trials", "current", "step")}, t=time.time())


def end():
    """The command finished: the page stops marking it as running. Never raises."""
    try:
        with _STATE_LOCK:
            s = _read_state()
            r = (s.get("runs") or {}).get(str(os.getpid()))
            if r is not None:
                r["ended"] = True
                s["runs"] = _runs(s)
                if s.get("current") == r.get("current"):
                    s["step"] = ""
                _write_state(s)
    except Exception:                                            # noqa: BLE001
        pass


def _write_state(s):
    p = state_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(s, fh)
    os.replace(tmp, p)


# ------------------------------------------------------------ command side ---
def _code_stamp():
    """Newest mtime of the code the server runs: a server started before an update
    keeps serving with the old file names, so it is restarted when this changes."""
    here = os.path.dirname(os.path.abspath(__file__))
    pk = os.path.dirname(here)
    fs = [__file__, os.path.join(pk, "simulate", "jra_files.py"), os.path.join(pk, "simulate", "mf_files.py"),
          # what builds the pages' data (2026-12-02: a new field, e.g. "literature", never reached a running server)
          *(os.path.join(here, n) for n in ("session_summary.py", "project_summary.py", "session_reduce.py", "literature.py"))]
    return max((os.path.getmtime(f) for f in fs if os.path.isfile(f)), default=0.0)


def stop():
    """Stop a running server (``python -m bioscout.plot.live stop``)."""
    try:
        with urlopen(URL + "shutdown", timeout=2) as r:
            r.read()
    except Exception:                                            # noqa: BLE001
        pass
    for _ in range(20):
        if not _alive():
            return True
        time.sleep(0.15)
    # a server too old to have /shutdown: end the process listening on the port
    try:
        pids = set()
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True).stdout
            for ln in out.splitlines():
                f = ln.split()
                if len(f) >= 5 and f[1].endswith(f":{PORT}") and f[3].upper() == "LISTENING":
                    pids.add(f[4])
            for pid in pids:
                subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True)
        else:
            out = subprocess.run(["lsof", "-ti", f"tcp:{PORT}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
            for pid in out.split():
                subprocess.run(["kill", pid], capture_output=True)
    except Exception:                                            # noqa: BLE001
        pass
    for _ in range(20):
        if not _alive():
            return True
        time.sleep(0.15)
    _to_terminal(f"[live] an older live server is still running on port {PORT}; close it "
                 f"(netstat -ano | grep {PORT} -> taskkill //PID <pid> //F)")
    return False


def _alive():
    try:
        with urlopen(URL + "health", timeout=0.7) as r:
            return json.loads(r.read().decode())
    except Exception:                                            # noqa: BLE001
        return None


def _spawn():
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    env = dict(os.environ)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    subprocess.Popen([sys.executable, "-m", "bioscout.plot.live", "serve"], env=env, **kw)
    for _ in range(40):
        time.sleep(0.15)
        if _alive():
            return True
    return False


def _to_terminal(msg):
    """Print to the real terminal while the run log has stdout (2026-11-26).

    sys.__stdout__ is the original console stream: with hide_opensim_output (fd 1 and 2
    redirected into the log) writing to it on Windows raised "[WinError 6] The handle is
    invalid" on every call. bioscout keeps a working handle to the terminal for exactly this
    (utils.shared.console_stream); anything that still fails goes to the log instead."""
    try:
        from bioscout.utils.shared import console_stream
        print(msg, file=console_stream(), flush=True)
        return
    except Exception:                                            # noqa: BLE001
        pass
    try:
        print(msg, flush=True)
    except Exception:                                            # noqa: BLE001
        pass


def begin(trial_paths, label="", verbose=False):
    """A command starts: register its trials, make sure the server runs, open the
    page unless one is already open. Never raises; returns the URL or None."""
    global _opened
    if not enabled():
        return None
    try:
        trials = [os.path.abspath(t) for t in trial_paths if t]
        with _STATE_LOCK:
            s = _read_state()
            _mine(s, trials=trials or s.get("trials", []), current=(trials[0] if trials else s.get("current")),
                  step=label or "", cmd=" ".join(os.path.basename(a) if i == 0 else a for i, a in enumerate(sys.argv)),
                  t0=time.time())
            _write_state(s)
        h = _alive()
        if h and abs(float(h.get("code", 0)) - _code_stamp()) > 1:   # bioscout was updated: restart it
            stop()
            h = None
        if verbose:
            print(f"[live] page code {SUMMARY_WEB}; state {state_path()}; server "
                  f"{'running' if h else 'not running -> starting it'}", flush=True)
        if not h and not _spawn():
            print("[live] could not start the live results server")
            return None
        h = _alive() or {}
        _vscode = os.environ.get("TERM_PROGRAM", "").lower() == "vscode"
        if verbose or not _opened:              # once per command, even when a page is already open
            # only the link, no browser popping up; in VS Code's terminal the link also opens in its integrated browser on Ctrl+click
            # (workbench.browser.openLocalhostLinks, on by default)
            _to_terminal(f"[live] live results: {URL}" + ("   (Ctrl+click: VS Code tab)" if _vscode else ""))
        _opened = True
        return URL
    except Exception as e:                                       # noqa: BLE001
        print(f"[live] skipped: {type(e).__name__}: {e}")
        return None


def step(trial_path, label=""):
    """The command moves on to ``label`` of ``trial_path`` (the page follows it)."""
    if not enabled():
        return
    try:
        tp = os.path.abspath(trial_path)
        with _STATE_LOCK:
            s = _read_state()
            tr = list(((s.get("runs") or {}).get(str(os.getpid())) or {}).get("trials") or [])
            if tp not in tr:
                tr.append(tp)
            _mine(s, trials=tr, current=tp, step=label or "")
            _write_state(s)
        if not _opened:
            begin([tp], label)
    except Exception:                                            # noqa: BLE001
        pass


# ------------------------------------------------------------- the data ------
def _session_of(trial):
    """(session_dir, iteration, trial) of a 3_iterations/<it>/<trial> folder."""
    trial = os.path.normpath(trial)
    it_dir = os.path.dirname(trial)
    ses = os.path.dirname(os.path.dirname(it_dir))
    return ses, os.path.basename(it_dir), os.path.basename(trial)


def _cfg(ses):
    try:
        import yaml
        with open(os.path.join(ses, "session.yaml"), encoding="utf-8") as fh:
            return __import__('bioscout.session.steps', fromlist=['flat_iterations']).flat_iterations(yaml.safe_load(fh) or {})      # step-grouped iterations -> flat
    except Exception:                                            # noqa: BLE001
        return {}


def _sto_text(time_, cols):
    """{name: array} on time_ -> OpenSim .sto text (tab separated)."""
    names = list(cols)
    out = [f"live\nversion=1\nnRows={len(time_)}\nnColumns={len(names) + 1}\ninDegrees=no\nendheader",
           "\t".join(["time"] + names)]
    for i, t in enumerate(time_):
        out.append("\t".join([f"{t:.6f}"] + [f"{float(cols[n][i]):.6g}" for n in names]))
    return "\n".join(out) + "\n"


def _moments_contrib(trial, method, force_file):
    """'<q>|<muscle>', '<q>|reserve', '<q>|ID' per coordinate from
    muscle_forces/<method>/_MuscleMoments_<q>.sto -- the page's *_moments_contrib.sto."""
    import numpy as np
    from bioscout.simulate import mf_files as mf
    from bioscout.plot.task_figure import read_sto
    idf = os.path.join(trial, "external_biomechanics", "inverse_dynamics.sto")
    if not os.path.isfile(idf):
        return None
    idm, _ = read_sto(idf)
    fr = read_sto(force_file)[0] if force_file and os.path.isfile(force_file) else None
    tb, cols = None, {}
    for q in [f"{d}_{s}" for d in ("hip_flexion", "hip_adduction", "hip_rotation", "knee_angle",
                                   "ankle_angle", "subtalar_angle") for s in "rl"]:
        p = mf.pick(os.path.join(trial, mf.moments(method, q)))
        if not os.path.isfile(p) or f"{q}_moment" not in idm.columns:
            continue
        mm, _ = read_sto(p)
        t = mm["time"].to_numpy(float)
        if tb is None:
            tb = t
        tot = np.zeros_like(tb)
        for m in mm.columns:
            if m == "time":
                continue
            v = np.interp(tb, t, mm[m].to_numpy(float))
            if np.any(np.abs(v) > 1e-6):
                cols[f"{q}|{m}"] = v
                tot += v
        idv = np.interp(tb, idm["time"].to_numpy(float), idm[f"{q}_moment"].to_numpy(float))
        if fr is not None and f"{q}_reserve" in fr.columns:
            res = np.interp(tb, fr["time"].to_numpy(float), fr[f"{q}_reserve"].to_numpy(float))
        else:
            res = idv - tot
        cols[f"{q}|reserve"] = res
        cols[f"{q}|ID"] = idv
    return _sto_text(tb, cols) if cols else None


def _contrib(path):
    """contributions/<method>.sto -> '<joint>_<side>|<Group>' along-|JCF| sums (N)."""
    import pandas as pd
    from bioscout.core.jcf_contributions import read_contributions, stack_group
    df, _ = read_contributions(path)
    # group per distinct source (a few hundred), not per row (millions): mapping every row through
    # stack_group took ~0.4 s per file
    grp = {s: stack_group(s).replace(" ", "_").replace("(", "").replace(")", "") for s in df["source"].unique()}
    df = df.assign(g=df["source"].map(grp))
    w = df.groupby(["time", "joint", "g"])["along_total"].sum().unstack(["joint", "g"]).sort_index()
    cols = {f"{j}|{g}": w[(j, g)].to_numpy(float) for (j, g) in w.columns}
    return _sto_text(w.index.to_numpy(float), cols)


def _newest(pattern):
    hits = glob.glob(pattern)
    return max(hits, key=os.path.getmtime) if hits else None


def collect(trial, cfg=None, contrib=None):
    """{files, mass, emgMap, title, side, stamp} for one trial folder (bioscout layout),
    with the file names bioscout_web's summaryData() expects.

    ``cfg`` (the session.yaml dict, read here when None) and ``contrib`` (the reader of a
    contributions file, :func:`_contrib` when None) let a caller that goes through many trials
    of one session parse session.yaml once and bring its own reader (plot/session_summary_v2.py)."""
    from bioscout.simulate import mf_files as mf
    from bioscout.simulate import jra_files as jf
    trial = os.path.abspath(trial)
    ses, it, tn = _session_of(trial)
    cfg = _cfg(ses) if cfg is None else cfg
    J = os.path.join(trial, jf.DIR)
    eb = os.path.join(trial, "external_biomechanics")
    ex = os.path.join(ses, "2_experimental", tn)
    src = {   # page name -> file on disk
        "joint_angles.mot": os.path.join(eb, "joint_angles.mot"),
        "inverse_dynamics.sto": os.path.join(eb, "inverse_dynamics.sto"),
        "body_positions.sto": os.path.join(eb, "body_positions.sto"),     # written at IK; the 3D view
        "body_orientations.sto": os.path.join(eb, "body_orientations.sto"),   # quaternions; with them the bones are drawn
        "ik_marker_errors_all.sto": os.path.join(eb, "_ik_marker_errors_all.sto"),
        "grf.mot": os.path.join(ex, "grf.mot"),
        "emg.mot": os.path.join(ex, "emg.mot"),
        "invivo_jcf.mot": os.path.join(ex, "invivo_jcf.mot"),   # instrumented implant (Charite, OrthoLoad)
        "_MuscleAnalysis_NormalizedFiberLength.sto": os.path.join(trial, "muscle_analysis",
                                                                  "_MuscleAnalysis_NormalizedFiberLength.sto"),
    }
    for f in glob.glob(os.path.join(trial, "muscle_analysis", "_MuscleAnalysis_MomentArm_*.sto")):
        if re.search(r"MomentArm_(hip_flexion|hip_adduction|hip_rotation|knee_angle|knee_adduction|ankle_angle|subtalar_angle)_[rl]\.sto$", f):
            src[os.path.basename(f)] = f
    so = mf.pick(os.path.join(trial, mf.method_dir("so")))
    ce = mf.pick(os.path.join(trial, mf.method_dir("ceinms")))
    mo = mf.pick(os.path.join(trial, mf.method_dir("moco")))
    # mew: MEW = the plain muscle_forces/mew; every variant muscle_forces/mew_<out_name> (e.g. mew_so_like,
    # mew_so_like_jcf1) is its own method on the pages, key "mew_<out_name>" (2026-11-27)
    _mw0 = mf.pick(os.path.join(trial, mf.method_dir("mew")))
    mw = _mw0 if os.path.isfile(os.path.join(_mw0, "MuscleForces.sto")) else _mw0
    mw_key = "mew"
    mw_variants = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(trial, mf.DIR, "mew_*", "MuscleForces.sto")))
    cm = mf.pick(os.path.join(trial, mf.method_dir("cmc")))
    cm_f = next((f for f in (os.path.join(cm, "CMC_Actuation_force_resampled.sto"),
                             os.path.join(cm, "CMC_Actuation_force.sto")) if os.path.isfile(f)), None)
    ce_exe = _newest(os.path.join(ce, "Execution*", "MuscleForces.sto"))
    ce_exe = os.path.dirname(ce_exe) if ce_exe else None
    meth = {
        "so": ("SO_StaticOptimization_force.sto", os.path.join(so, "StaticOptimization_force.sto"),
               "SO_StaticOptimization_activation.sto", os.path.join(so, "StaticOptimization_activation.sto")),
        "ceinms": ("CEINMS_forces.sto", ce_exe and os.path.join(ce_exe, "MuscleForces.sto"),
                   "CEINMS_activations.sto", ce_exe and os.path.join(ce_exe, "Activations.sto")),
        "moco": ("MOCO_forces.sto", os.path.join(mo, "moco_force.sto"),
                 "MOCO_activations.sto", os.path.join(mo, "moco_activation.sto")),
        "mew": ("MEW_forces.sto", os.path.join(mw, "MuscleForces.sto"),
                "MEW_activations.sto", os.path.join(mw, "Activations.sto")),
        "cmc": ("CMC_forces.sto", cm_f, "CMC_activations.sto", None),   # activations live in CMC_states
    }
    for m, (fn, fp, an, ap) in meth.items():
        if fp:
            src[fn] = fp
        if ap:
            src[an] = ap
        src[f"jra_{m}.sto"] = (os.path.join(mw, "JRA_ReactionLoads.sto") if m == "mew"
                               else jf.pick(os.path.join(J, jf.output(m))))
        src[f"jra_{m}_contrib.sto"] = jf.pick(os.path.join(J, jf.contributions(mw_key if m == "mew" else m, "sto")))
    for _d in mw_variants:                                       # each mew variant: <key>__forces.sto, jra_<key>.sto, ...
        _k = os.path.basename(_d)
        src[f"{_k}__forces.sto"] = os.path.join(_d, "MuscleForces.sto")
        src[f"{_k}__activations.sto"] = os.path.join(_d, "Activations.sto")
        src[f"{_k}__forces_passive.sto"] = os.path.join(_d, "MuscleForcesPassive.sto")
        src[f"jra_{_k}.sto"] = os.path.join(_d, "JRA_ReactionLoads.sto")
        src[f"jra_{_k}_contrib.sto"] = jf.pick(os.path.join(J, jf.contributions(_k, "sto")))
    src["_LigamentMoments.sto"] = os.path.join(trial, "muscle_analysis", "_LigamentMoments.sto")   # model Ligaments (N m)
    src["_LigamentForces.sto"] = os.path.join(trial, "muscle_analysis", "_LigamentForces.sto")     # per ligament: N, strain %
    # passive fibre force (N) as the solver itself computed it -- SO has none (no passive in OpenSim SO)
    src["CEINMS_forces_passive.sto"] = ce_exe and os.path.join(ce_exe, "MuscleForcesPassive.sto")
    src["MEW_forces_passive.sto"] = os.path.join(mw, "MuscleForcesPassive.sto")
    src["MOCO_forces_passive.sto"] = os.path.join(mo, "moco_force_passive.sto")
    present = {k: v for k, v in src.items() if v and os.path.isfile(v)}
    mom_files = [f for d in (so, ce, mo, mw, cm, *mw_variants) for f in glob.glob(os.path.join(d, "_MuscleMoments_*.sto"))]
    stamp = max([os.path.getmtime(v) for v in present.values()] +
                [os.path.getmtime(f) for f in mom_files] + [0.0])
    files, skipped = {}, []
    for k, v in present.items():
        try:
            if k.endswith("_contrib.sto"):
                files[k] = (contrib or _contrib)(v)
            else:
                with open(v, encoding="utf-8", errors="replace") as fh:
                    files[k] = fh.read()
        except Exception as e:                                   # noqa: BLE001
            # say so: a silently dropped contributions file left the summary pages'
            # contribution panels empty (2026-11-25, missing scipy in that environment)
            print(f"  [summary] {os.path.basename(trial)}: {k} skipped ({type(e).__name__}: {e})")
            skipped.append(k)
    if "body_orientations.sto" in files:        # the model's bone meshes, thinned (plot/meshpack.py; cached per model)
        try:
            from bioscout.plot.model_summary import _model_path
            from bioscout.plot import meshpack as _mp
            _m = _model_path(ses, it, cfg)
            if _m and os.path.isfile(_m):
                files["model_meshes.json"] = _mp.pack_json(_m, cache_dir=os.path.join(ses, "4_outputs", ".mesh_cache"))
        except Exception as e:                                   # noqa: BLE001 -- the stick figure is drawn instead
            print(f"  [summary] {os.path.basename(trial)}: bone meshes skipped ({type(e).__name__}: {e})")
    try:
        mc = _moments_contrib(trial, "so", present.get("SO_StaticOptimization_force.sto"))
        if mc:
            files["SO_StaticOptimization_moments_contrib.sto"] = mc
    except Exception:                                            # noqa: BLE001
        pass
    emg_map = cfg.get("emg_map") or {}
    side = str((cfg.get("instrumented_side") or cfg.get("measured_side")) or cfg.get("implanted_side") or "").lower()[:1]
    if side not in ("r", "l"):
        sides = [m[-1] for ms in emg_map.values() for m in (ms or []) if re.search(r"_[rl]$", m)]
        side = "l" if sides and sides.count("l") > len(sides) / 2 else "r"
    title = f"{cfg.get('subject') or os.path.basename(os.path.dirname(ses))} · {cfg.get('session') or os.path.basename(ses)} · {tn} · {it}"
    try:                                    # bioscout's EMG classifier labels for this trial
        from bioscout.plot.session_summary import _emg_quality
        emg_q = _emg_quality(ses).get(tn, {})
    except Exception:                       # noqa: BLE001
        emg_q = {}
    return dict(files=files, mass=float(cfg.get("body_mass") or 0), emgMap=emg_map, title=title,
                side=side, stamp=stamp, emgQuality=emg_q,
                sources=sorted(set(present.values()) | set(mom_files)), skipped=skipped)   # for the session-summary cache


def _sessions_list(state):
    """Every session of the project(s) bioscout ran in (simulations/<subject>/<session>), with the iterations and
    trials that have results: [{path, label, its: {iteration: [trials]}}], the running session first."""
    import glob
    cur = state.get("current")
    seen, out = set(), []
    runs = list(_runs(state).values())
    roots = [_session_of(p)[0] for p in ([cur] if cur else []) + [r.get("current") for r in runs if r.get("current")]
             + list(state.get("trials") or [])]
    for ses in roots:
        sims = os.path.dirname(os.path.dirname(ses))
        for y in [os.path.join(ses, "session.yaml")] + sorted(glob.glob(os.path.join(sims, "*", "*", "session.yaml"))):
            sd = os.path.dirname(y)
            if sd in seen or not os.path.isfile(y):
                continue
            seen.add(sd)
            its = {}
            for eb in sorted(glob.glob(os.path.join(sd, "3_iterations", "*", "*", "external_biomechanics"))):
                td = os.path.dirname(eb)
                its.setdefault(os.path.basename(os.path.dirname(td)), []).append(os.path.basename(td))
            proj = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(sd))))   # <project>/simulations/<subj>/<ses>
            out.append(dict(path=sd, project=proj, label=f"{proj} · {os.path.basename(os.path.dirname(sd))}/{os.path.basename(sd)}", its=its,
                            tags={it: _it_tags(os.path.join(sd, "3_iterations", it), tns) for it, tns in its.items()}))
    return out


#: what an iteration's trials hold, shown next to its name in the iteration menu (2026-12-07)
_TAGS = (("ID", ("external_biomechanics/inverse_dynamics.sto",)),
         ("SO", ("muscle_forces/so/StaticOptimization_force.sto", "muscle_forces/so/SO_StaticOptimization_force.sto")),
         ("CEINMS", ("muscle_forces/ceinms/*/MuscleForces.sto",)),
         ("mew", ("muscle_forces/mew/MuscleForces.sto",)),
         ("CMC", ("muscle_forces/cmc/*.sto",)), ("Moco", ("muscle_forces/moco/moco_force.sto",)),
         ("JRA", ("joint_contact_forces/jra_*.sto",)),
         ("sens", ("muscle_forces/*/sensitivity/sensitivity.csv", "muscle_forces/mew/*/sensitivity.csv")))


def _it_tags(it_dir, trials):
    """["ID", "SO", "JRA", ...]: the results any trial of the iteration has (a few globs, cached by folder mtime)."""
    import glob
    key = (it_dir, max((os.path.getmtime(os.path.join(it_dir, t)) for t in trials if os.path.isdir(os.path.join(it_dir, t))), default=0))
    if key in _TAG_CACHE:
        return _TAG_CACHE[key]
    out = [n for n, pats in _TAGS if any(glob.glob(os.path.join(it_dir, t, p)) for t in trials for p in pats)]
    _TAG_CACHE[key] = out
    return out


_TAG_CACHE = {}


def _tid(p):
    ses, it, tn = _session_of(p)
    return f"{os.path.basename(os.path.dirname(ses))}/{os.path.basename(ses)}/{it}/{tn}"


# ---------------------------------------------------------------- the page ---
PAGE_TRIAL = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>BioScout live - one run</title>
<style>body{margin:0}#livebar{display:flex;gap:12px;align-items:center;padding:5px 14px;font:13px system-ui,Segoe UI,sans-serif;background:#101114;color:#e8e8ea;border-bottom:1px solid #33343a;flex-wrap:wrap}
#livebar select{font:inherit;background:#1c1d21;color:inherit;border:1px solid #33343a;border-radius:6px;padding:2px 6px;max-width:28vw}
#livebar select.run{border-color:#e02424;box-shadow:0 0 0 1px #e02424}#livebar a{color:#9ab}#livebar .sub{color:#9a9aa2}
.rundot{display:inline-block;width:14px;height:14px;border-radius:50%;background:#e02424;animation:runpulse 1.4s infinite;vertical-align:-2px;margin-right:6px}
@keyframes runpulse{0%{box-shadow:0 0 0 0 rgba(224,36,36,.7)}70%{box-shadow:0 0 0 9px rgba(224,36,36,0)}100%{box-shadow:0 0 0 0 rgba(224,36,36,0)}}
#wait{padding:40px;color:#9a9aa2;font:14px system-ui}</style>
<script src="/bs/plotly-2.35.2.min.js"></script></head><body>
<div id="livebar"><b>BioScout live</b>
  session <select id="ses"></select> iteration <select id="it"></select> trial <select id="tr"></select>
  <label><input type="checkbox" id="follow" checked> follow the running run</label><span id="st" class="sub"></span>
  <span style="flex:1"></span><a href="/project">project view</a> <a href="/">&larr; session view</a></div>
<div id="host"><div id="wait">waiting for a bioscout command ...</div></div>
<script type="module">
import { sessionPageV2 as sessionPage } from "/bs/sessionskin_v2.js";   // sessionhtml.js in the summary_v2 look (2026-12-01)
const $ = (id) => document.getElementById(id), host = $("host"), st = $("st"), fol = $("follow");
let L = [], run = null, shown = "", stamp = 0, lastStep = "", lastFetch = 0, busy = false, api = null;
// the step tags (ID · SO · CEINMS ...) in small capitals: an <option> takes plain text only, no smaller font for part of it
const SC = "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ", small = (x) => String(x).replace(/[a-z]/gi, (c) => SC[c.toLowerCase().charCodeAt(0) - 97]);
const DOT = "● ";                                     // red dot in the dropdowns = what is running now
let R = [];                                                // every running command: [{ses, it, trial, step, t}], newest first
function fill(sel, items, pick, isRun, tagOf) {
  const tg = (v) => { const t = tagOf ? tagOf(v) : null; return t && t.length ? "\u2003\u2009" + small(t.join(" · ")) : (tagOf ? "\u2003" + small("(empty)") : ""); };
  const key = items.join("|") + "#" + items.map(isRun).join("") + items.map(tg).join("");
  if (sel.dataset.k !== key) { sel.innerHTML = items.map((v) => `<option value="${v}" ${isRun(v) ? 'style="color:#e02424;font-weight:600"' : (tagOf && !(tagOf(v) || []).length ? 'style="color:#77787f"' : "")}>${isRun(v) ? DOT : ""}${v}${tg(v)}</option>`).join(""); sel.dataset.k = key; }
  if (pick && items.includes(pick)) sel.value = pick;
  sel.classList.toggle("run", isRun(sel.value));
}
function menus(want) {
  const S = L.find((x) => x.path === want.ses) || L[0]; if (!S) return null;
  fill($("ses"), L.map((x) => x.path), S.path, (v) => R.some((r) => r.ses === v));
  [...$("ses").options].forEach((o) => { const x = L.find((y) => y.path === o.value); if (x) o.textContent = (R.some((r) => r.ses === x.path) ? DOT : "") + x.label; });
  const its = Object.keys(S.its), it = its.includes(want.it) ? want.it : its[0];
  fill($("it"), its, it, (v) => R.some((r) => r.ses === S.path && r.it === v), (v) => (S.tags || {})[v] || []);
  const trs = S.its[it] || [], tr = trs.includes(want.trial) ? want.trial : trs[0];
  fill($("tr"), trs, tr, (v) => R.some((r) => r.ses === S.path && r.it === it && r.trial === v));
  return { ses: S.path, it, trial: tr };
}
const pick = () => ({ ses: $("ses").value, it: $("it").value, trial: $("tr").value });
for (const id of ["ses", "it", "tr"]) $(id).onchange = () => { fol.checked = false; const w = menus(pick()); show(w, true); };
async function show(w, force) {
  if (!w || !w.it || !w.trial || busy) return;
  const key = `${w.ses}|${w.it}|${w.trial}`;
  if (!force && key === shown && Date.now() - lastFetch < 30000 && (run ? run.step : "") === lastStep) return;
  busy = true; lastFetch = Date.now(); lastStep = run ? run.step : "";
  try {
    const d = await (await fetch(`/session?ses=${encodeURIComponent(w.ses)}&it=${encodeURIComponent(w.it)}&trial=${encodeURIComponent(w.trial)}&since=${key === shown ? stamp : 0}`)).json();
    if (d.error) st.textContent = d.error;
    else if (!d.unchanged) {
      stamp = d.stamp; shown = key; d.single = true;
      d.running = R.filter((r) => r.ses === w.ses);
      const y = key === shown ? scrollY : 0, root = document.createElement("div"); host.replaceChildren(root);
      if (!d.trials.length) root.innerHTML = `<div id="wait">${w.it} / ${w.trial}: no results yet -- the page fills in as the steps finish.</div>`;
      else { api = await sessionPage(d, root); scrollTo(0, y); }
    }
  } catch (e) { st.textContent = "could not read: " + e; }
  busy = false;
}
async function tick() {
  let s;
  try { s = await (await fetch("/status")).json(); L = await (await fetch("/sessions")).json(); }
  catch { st.textContent = "server stopped -- the page shows the last results"; return setTimeout(tick, 10000); }
  R = s.runs || []; run = R[0] || null;
  const now = Date.now() / 1000;
  st.innerHTML = R.length ? R.map((r) => `<span class="rundot"></span>${(L.find((x) => x.path === r.ses) || { label: "" }).label} · <b>${r.it}</b> · ${r.trial} · ${r.step} (${Math.round(now - r.t)}s ago)`).join(" &nbsp; ") : "idle";
  const w = menus(fol.checked && run ? run : (shown ? pick() : (run || {})));
  if (api && api.setRunning && w) api.setRunning(R.filter((r) => r.ses === w.ses && r.it === w.it && r.trial === w.trial));   // red dot on the step running now
  await show(w, false);
  setTimeout(tick, 3000);
}
tick();
</script></body></html>"""


# The live page (2026-12-01): the SESSION summary (summary_web/sessionhtml.js) of the session that is running, rebuilt
# whenever a step finishes; a red dot in the table marks the iteration running now. The older one-trial view is at /trial.
PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>BioScout live</title>
<style>body{margin:0}#livebar{display:flex;gap:12px;align-items:center;padding:5px 14px;font:13px system-ui,Segoe UI,sans-serif;background:#101114;color:#e8e8ea;border-bottom:1px solid #33343a;flex-wrap:wrap}
#livebar select{font:inherit;background:#1c1d21;color:inherit;border:1px solid #33343a;border-radius:6px;padding:2px 6px;max-width:40vw}
#livebar select.run{border-color:#e02424;box-shadow:0 0 0 1px #e02424}#livebar a{color:#9ab}#livebar .sub{color:#9a9aa2}
.rundot{display:inline-block;width:14px;height:14px;border-radius:50%;background:#e02424;box-shadow:0 0 0 0 rgba(224,36,36,.7);animation:runpulse 1.4s infinite;vertical-align:-2px;margin-right:6px}
@keyframes runpulse{0%{box-shadow:0 0 0 0 rgba(224,36,36,.7)}70%{box-shadow:0 0 0 9px rgba(224,36,36,0)}100%{box-shadow:0 0 0 0 rgba(224,36,36,0)}}
#wait{padding:40px;color:#9a9aa2;font:14px system-ui}
#livebar{position:sticky;top:0;z-index:1000} #host header{top:var(--lb,0px)!important}
#wrap{display:flex}#runs{width:250px;flex:none;position:sticky;top:var(--lb,0px);height:calc(100vh - var(--lb,0px));overflow:auto;background:#16171b;color:#e8e8ea;font:12px system-ui,Segoe UI,sans-serif;border-right:1px solid #33343a}
#runs h4{margin:8px 10px 4px;font-size:12px;color:#9a9aa2;text-transform:uppercase}#runs .r{padding:7px 10px;border-bottom:1px solid #26272c;cursor:pointer}
/* live layout (2026-12-08): the summary table on top (about 10 rows, drag to resize), then 3D | JCF | kinematics | moments,
   the last three in ONE scroll box */
#host .topbox{grid-template-columns:minmax(300px,0.8fr) minmax(0,2.4fr)!important}
#host .topbox > #tabcol{grid-column:1 / -1;max-width:none!important} #host .topbox > .tabtog{display:none}
#host #tab .tabscroll{height:330px;max-height:none!important;resize:vertical;min-height:120px} #host .topbox > .m3l{grid-column:1}
#host .liveplots{grid-column:2;height:min(74vh,720px);overflow-y:auto;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;align-items:start;min-width:0}
#host .liveplots > div{display:flex;flex-direction:column;gap:6px;min-width:0}
#host .liveplots .m3r{height:auto!important} #host .liveplots .grid{display:flex!important;flex-direction:column;gap:6px;padding:0!important}
#host .liveplots .p{height:230px!important;flex:none!important;min-height:0}
#host .topbox > .livekq{grid-column:1 / -1;margin:0;padding:0} #host .livekq h2 ~ h2,#host .livekq > p.note ~ h2{display:none}
#host .liveplots h3{margin:2px 4px;font-size:12px;color:#9a9aa2;font-weight:500}
#runs .r:hover,#runs .r.on{background:#23242a}#runs .c{color:#9a9aa2;word-break:break-all;font-size:11px;margin-top:3px}#host{flex:1;min-width:0}</style>
<script src="/bs/plotly-2.35.2.min.js"></script></head><body>
<div id="livebar"><b>BioScout live</b> session <select id="ses"></select>
<label><input type="checkbox" id="follow" checked> follow the running command</label><span id="st" class="sub">connecting ...</span><span style="flex:1"></span><a href="/project" title="every session of the project">project view</a> <a href="/trial" title="one run at a time">single run view</a></div>
<div id="wrap"><aside id="runs"><h4>running now</h4><div id="rl"></div></aside><div id="host"><div id="wait">waiting for a bioscout command ...</div></div></div>
<script type="module">
import { sessionPageV2 as sessionPage } from "/bs/sessionskin_v2.js";   // sessionhtml.js in the summary_v2 look (2026-12-01)
const $ = (id) => document.getElementById(id), st = $("st"), host = $("host"), sel = $("ses"), fol = $("follow");
let stamp = 0, api = null, shown = "", lastKey = "", lastFetch = 0, busy = false, L = [], R = [];
sel.onchange = () => { fol.checked = false; lastKey = ""; tick0(); };
function menu(want) {
  const runSes = new Set(R.map((r) => r.ses)), key = L.map((x) => x.path + (runSes.has(x.path) ? "*" : "")).join("|");
  if (sel.dataset.k !== key) { sel.innerHTML = L.map((x) => `<option value="${x.path}" ${runSes.has(x.path) ? 'style="color:#e02424;font-weight:600"' : ""}>${runSes.has(x.path) ? "● " : ""}${x.label}</option>`).join(""); sel.dataset.k = key; }
  if (want && L.some((x) => x.path === want)) sel.value = want;
  sel.classList.toggle("run", runSes.has(sel.value));
  return sel.value;
}
async function tick0() {
  let s;
  try { s = await (await fetch("/status")).json(); L = await (await fetch("/sessions")).json(); }
  catch { st.textContent = "server stopped -- the page shows the last results"; return false; }
  R = s.runs || [];
  const _q = new URLSearchParams(location.search).get("ses");            // /?ses=<path> (links from the project view)
  if (_q && !sel.dataset.q) { sel.dataset.q = "1"; fol.checked = false; }
  const ses = menu(fol.checked && R.length ? R[0].ses : (sel.value || _q || (R[0] || {}).ses));
  const here = R.filter((r) => r.ses === ses), now = Date.now() / 1000;
  st.innerHTML = R.length ? R.map((r) => `<span class="rundot"></span>${(L.find((x) => x.path === r.ses) || { label: "" }).label} · <b>${r.it}</b> · ${r.step} (${Math.round(now - r.t)}s ago)`).join(" &nbsp; ")
    : "idle -- no bioscout command running";
  const fmt = (x) => x >= 3600 ? `${Math.floor(x / 3600)}h${String(Math.floor(x % 3600 / 60)).padStart(2, "0")}` : x >= 60 ? `${Math.floor(x / 60)}m` : `${Math.round(x)}s`;
  const meth = (st_) => { const u = String(st_ || "").toUpperCase(); return ["CEINMS", "MEW", "CMC", "MOCO"].find((m) => u.includes(m)) || "SO"; };
  const where = (p) => { const q = String(p || "").split(String.fromCharCode(92)).join("/").split("/"), k = q.lastIndexOf("simulations");
    return k > 0 ? [q[k - 1], q[k + 1], q[k + 2]] : q.slice(-3); };        // project, subject, session
  $("rl").innerHTML = R.length ? R.map((r) => { const [pj, sb, se] = where(r.ses), m = meth(r.step);
    return `<div class="r ${r.ses === ses ? "on" : ""}" data-s="${r.ses}" data-it="${r.it}" data-tr="${r.trial || ""}" data-me="${m.toLowerCase()}" title="${r.step}"><span class="rundot"></span>${pj} · ${sb} · ${se} · <b>${r.it}</b> · ${r.trial || ""} · ${m}</div>`; }).join("")
    : '<div class="r">idle</div>';
  $("rl").querySelectorAll(".r[data-s]").forEach((e) => e.onclick = async () => {
    fol.checked = false; const same = sel.value === e.dataset.s; sel.value = e.dataset.s;
    if (!same) { lastKey = ""; await tick0(); } focusRun(e.dataset.it, e.dataset.tr, e.dataset.me); });
  if (api && api.setRunning) api.setRunning(here);
  // re-read when this session's running step changes or another session is picked, else every 30 s
  const key = ses + "|" + here.map((r) => r.it + r.trial + r.step).join(";");
  if (ses && !busy && (key !== lastKey || Date.now() - lastFetch > 30000)) {
    busy = true; lastKey = key; lastFetch = Date.now();
    try {
      const d = await (await fetch(`/session?ses=${encodeURIComponent(ses)}&since=${ses === shown ? stamp : 0}`)).json();
      if (d.error) st.textContent = d.error;
      else if (!d.unchanged) {
        const y = ses === shown ? scrollY : 0; stamp = d.stamp; shown = ses; d.running = here;
        const root = document.createElement("div"); host.replaceChildren(root);           // a fresh root each time: no doubled event handlers
        if (!d.trials.length) root.innerHTML = `<div id="wait">${d.title}: no results yet -- the page fills in as the steps finish.</div>`;
        else { api = await sessionPage(d, root); liveLayout(root); scrollTo(0, y); }
      }
    } catch (e) { st.textContent = "could not read the session: " + e; }
    busy = false;
  }
  return true;
}
function liveLayout(root) {   // 3D | JCF | kinematics | moments, one scroll for the three plot columns (live page only)
  const tb = root.querySelector(".topbox"), jcf = root.querySelector(".m3r"), kin = root.querySelector("#kin"), mom = root.querySelector("#mom_hip");
  if (!tb || tb.querySelector(".liveplots")) return;
  const sec = kin && kin.parentElement !== tb ? kin.parentElement : null;   // the kinematics + moments section (its coordinate picker)
  const box = document.createElement("div"); box.className = "liveplots";
  const col = (title, el) => { const c = document.createElement("div"); c.insertAdjacentHTML("beforeend", `<h3>${title}</h3>`); if (el) c.appendChild(el); box.appendChild(c); };
  col("joint contact force", jcf); col("joint kinematics", kin); col("joint moments (N m/kg)", mom && mom.parentElement);
  if (sec && sec !== root) { sec.classList.add("livekq"); tb.insertBefore(sec, tb.querySelector(".m3l")); }   // above the 3D view
  tb.appendChild(box);
  setTimeout(() => window.dispatchEvent(new Event("resize")), 50);    // Plotly: redraw at the new widths
}
function focusRun(it, trial, me) {   // a "running now" card: show only that iteration and trial
  const root = host.firstElementChild; if (!root) return;
  const set = (g, v) => root.querySelectorAll(`input[data-g=${g}]`).forEach((el) => {
    const on = el.value === v; if (el.checked !== on) { el.checked = on; el.dispatchEvent(new Event("change", { bubbles: true })); } });
  if (it) set("it", it); if (trial) set("tr", trial);
  if (me) { const r = root.querySelector(`input[name=me][value=${me}]`);         // the method that is running
    if (r && !r.checked) { r.checked = true; r.dispatchEvent(new Event("change", { bubbles: true })); } }
}
const _lb = () => document.documentElement.style.setProperty("--lb", $("livebar").offsetHeight + "px");   // frozen top bar
addEventListener("resize", _lb); _lb();
async function tick() { const ok = await tick0(); setTimeout(tick, ok ? 3000 : 10000); }
tick();
</script></body></html>"""


PAGE_PROJECT = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>BioScout live - project</title>
<style>body{margin:0}#livebar{display:flex;gap:12px;align-items:center;padding:5px 14px;font:13px system-ui,Segoe UI,sans-serif;background:#101114;color:#e8e8ea;border-bottom:1px solid #33343a}
#livebar select{font:inherit;background:#1c1d21;color:inherit;border:1px solid #33343a;border-radius:6px;padding:2px 6px}#livebar a{color:#9ab}</style>
<script src="/bs/plotly-2.35.2.min.js"></script></head><body>
<div id="livebar"><b>BioScout live</b> project <select id="proj"></select><button id="re">refresh</button><span style="flex:1"></span><a href="/">session view</a><a href="/trial">single run view</a></div>
<div id="host"><p style="padding:40px;color:#888;font:14px system-ui">reading the project ...</p></div>
<script type="module">
import { projectPageV2 as projectPage } from "/bs/sessionskin_v2.js";   // sessionhtml.js in the session summary's look
const sel = document.getElementById("proj"), host = document.getElementById("host");
async function load(p) {
  host.innerHTML = '<p style="padding:40px;color:#888;font:14px system-ui">reading the project (every session) ...</p>';
  const d = await (await fetch("/projectdata?proj=" + encodeURIComponent(p || ""))).json();
  if (d.error) { host.innerHTML = `<p style="padding:40px;color:#b00">${d.error}</p>`; return; }
  sel.innerHTML = d.projects.map((x) => `<option value="${x}">${x.split(/[\\/]/).pop()}</option>`).join("");
  const cur = d.projects.find((x) => x.split(/[\\/]/).pop() === d.title); if (cur) sel.value = cur;
  const root = document.createElement("div"); host.replaceChildren(root); await projectPage(d, root);
}
sel.onchange = () => load(sel.value); document.getElementById("re").onclick = () => load(sel.value);
load(new URLSearchParams(location.search).get("proj") || "");
</script></body></html>"""


class _H(BaseHTTPRequestHandler):
    srv = None

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        u = urlparse(self.path)
        S = self.server
        if u.path != "/save":
            return self._send(404, b"", "text/plain")
        p = S.paths.get((parse_qs(u.query).get("trial") or [""])[0])
        if not p or not os.path.isdir(p):
            return self._send(404, json.dumps({"error": "unknown trial"}))
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if 0 < n < 200_000_000 else b""
        if not body.lstrip().lower().startswith(b"<!doctype html"):
            return self._send(400, json.dumps({"error": "not a page"}))
        # No copy in the trial folder any more (2026-11-25): <trial>/summary.html (plot/trial_summary.py)
        # is the one saved page; a second summary_live.html there was confusing. Accepted and dropped,
        # so older open pages that still POST here don't error.
        return self._send(200, json.dumps({"ok": True, "path": os.path.join(p, "summary.html")}))

    def do_GET(self):
        u = urlparse(self.path)
        S = self.server
        if u.path == "/health":
            return self._send(200, json.dumps({"ok": True, "last_poll": S.last_poll, "code": S.code}))
        if u.path == "/shutdown":
            self._send(200, json.dumps({"ok": True}))
            threading.Thread(target=S.shutdown, daemon=True).start()
            return None
        if u.path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if u.path == "/trial":
            return self._send(200, PAGE_TRIAL, "text/html; charset=utf-8")
        if u.path == "/project":
            return self._send(200, PAGE_PROJECT, "text/html; charset=utf-8")
        if u.path == "/projectdata":                            # a project of the running command(s): every session
            S.last_poll = time.time()
            want = (parse_qs(u.query).get("proj") or [""])[0]
            projs = {os.path.dirname(os.path.dirname(os.path.dirname(x["path"]))) for x in _sessions_list(_read_state())}
            if want not in projs:
                want = next(iter(sorted(projs)), "")
            if not want:
                return self._send(200, json.dumps({"error": "no bioscout command has run yet"}))
            try:
                from bioscout.plot.project_summary import collect_project
                with S.ses_lock:
                    d = collect_project(want)
                for x in d["sessions"]:
                    x["href"] = "/?ses=" + x.pop("path")
                d["projects"] = sorted(projs)
                return self._send(200, json.dumps(d))
            except Exception as e:                               # noqa: BLE001
                return self._send(200, json.dumps({"error": f"{type(e).__name__}: {e}"}))
        if u.path == "/session":                                # the running session, as <session>/summary.html gets it
            S.last_poll = time.time()
            s = _read_state()
            cur = s.get("current") or next(iter(s.get("trials") or []), None)
            q = parse_qs(u.query)
            want, it, tr = [(q.get(k) or [""])[0] for k in ("ses", "it", "trial")]
            if not cur and not want:
                return self._send(200, json.dumps({"error": "no bioscout command has run yet"}))
            try:
                import zlib
                from bioscout.plot.session_summary import collect_session
                rr = sorted(_runs(s).values(), key=lambda r: -float(r.get("t") or 0))
                ses = _session_of(rr[0]["current"])[0] if rr and rr[0].get("current") else (_session_of(cur)[0] if cur else "")
                if want:                                        # a session of the list (/sessions) only
                    ok = {x["path"] for x in _sessions_list(s)}
                    if want not in ok:
                        return self._send(200, json.dumps({"error": "unknown session"}))
                    ses = want
                with S.ses_lock:                                # one read at a time (per-trial cache on disk makes repeats cheap)
                    d = collect_session(ses, only=(it, tr) if it and tr else None)
                stamp = zlib.crc32("|".join(f"{t['it']}/{t['trial']}:{len(t['r'])}:{t['r'][:32]}{t['r'][-32:]}"
                                            for t in d["trials"]).encode()) + 1
                since = float((parse_qs(u.query).get("since") or ["0"])[0] or 0)
                if since and since == stamp:
                    return self._send(200, json.dumps({"unchanged": True}))
                d["stamp"] = stamp
                return self._send(200, json.dumps(d))
            except Exception as e:                               # noqa: BLE001
                return self._send(200, json.dumps({"error": f"{type(e).__name__}: {e}"}))
        if u.path == "/sessions":                               # what the single-run view's dropdowns offer
            return self._send(200, json.dumps(_sessions_list(_read_state())))
        if u.path == "/status":
            S.last_poll = time.time()
            s = _read_state()
            trials = [dict(id=_tid(p), path=p) for p in s.get("trials", []) if os.path.isdir(p)]
            S.paths = {t["id"]: t["path"] for t in trials}
            cur = s.get("current")
            runs = [dict(ses=_session_of(r["current"])[0], it=_session_of(r["current"])[1], trial=_session_of(r["current"])[2],
                         step=r.get("step", ""), t=r.get("t", 0), pid=k, cmd=r.get("cmd", ""), t0=r.get("t0", r.get("t", 0)),
                         n=len(r.get("trials") or []))
                    for k, r in _runs(s).items() if r.get("current")]
            runs.sort(key=lambda r: -r["t"])
            return self._send(200, json.dumps(dict(trials=trials, current=_tid(cur) if cur else None,
                                                   step=s.get("step", ""), t=s.get("t", 0), runs=runs)))
        if u.path == "/data":
            q = parse_qs(u.query)
            p = S.paths.get((q.get("trial") or [""])[0])
            if not p:
                return self._send(404, json.dumps({"error": "unknown trial"}))
            since = float((q.get("since") or ["0"])[0] or 0)
            try:
                c = S.cache.get(p)
                fresh = collect(p) if c is None or self._stamp(p) > c["stamp"] else c
                S.cache[p] = fresh
                if since and fresh["stamp"] <= since:
                    return self._send(200, json.dumps({"unchanged": True}))
                return self._send(200, json.dumps(fresh))
            except Exception as e:                               # noqa: BLE001
                return self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}))
        if u.path.startswith("/bs/"):
            root = SUMMARY_WEB
            f = os.path.normpath(os.path.join(root, u.path[len("/bs/"):]))
            if not f.startswith(root) or not os.path.isfile(f):
                return self._send(404, b"", "text/plain")
            ctype = ("text/javascript" if f.endswith((".js", ".mjs")) else
                     "text/css" if f.endswith(".css") else "application/octet-stream")
            with open(f, "rb") as fh:
                return self._send(200, fh.read(), ctype)
        return self._send(404, b"", "text/plain")

    @staticmethod
    def _stamp(p):
        """Newest mtime under the trial's result folders + its experimental data (cheap)."""
        ses, _, tn = _session_of(p)
        best = 0.0
        for root in (p, os.path.join(ses, "2_experimental", tn)):
            for dp, dn, fn in os.walk(root):
                dn[:] = [d for d in dn if not d.startswith(("_", "."))]
                for f in fn:
                    if f.endswith((".sto", ".mot")):
                        try:
                            best = max(best, os.path.getmtime(os.path.join(dp, f)))
                        except OSError:
                            pass
        return best


def serve():
    web = SUMMARY_WEB
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), _H)
    httpd.web, httpd.paths, httpd.cache = web, {}, {}
    httpd.ses_lock = threading.Lock()
    httpd.last_poll, httpd.started, httpd.code = 0.0, time.time(), _code_stamp()

    def watchdog():
        while True:
            time.sleep(60)
            if time.time() - max(httpd.last_poll, httpd.started, float(_read_state().get("t", 0))) > IDLE_S:
                httpd.shutdown()
                return
    threading.Thread(target=watchdog, daemon=True).start()
    httpd.serve_forever()
    return 0


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve")
    sub.add_parser("stop")
    o = sub.add_parser("open")
    o.add_argument("trial", nargs="+", help="3_iterations/<iteration>/<trial> folder(s)")
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        return serve()
    if a.cmd == "stop":
        print("[live] server stopped" if stop() else "[live] no server running / could not stop it")
        return 0
    global _opened
    _opened = False
    os.environ["BIOSCOUT_LIVE"] = "1"
    for t in a.trial:
        if not os.path.isdir(os.path.join(t, "external_biomechanics")):
            print(f"[live] not a trial folder (no external_biomechanics/): {t}", flush=True)
    url = begin(a.trial, "", verbose=True)
    print(f"[live] {'open ' + url if url else 'FAILED'}", flush=True)
    return 0 if url else 1


if __name__ == "__main__":
    raise SystemExit(main())
