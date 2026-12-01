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
    fs = [__file__, os.path.join(pk, "simulate", "jra_files.py"), os.path.join(pk, "simulate", "mf_files.py")]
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
            s.update(trials=trials or s.get("trials", []), current=(trials[0] if trials else s.get("current")),
                     step=label or "", t=time.time())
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
            tr = s.get("trials") or []
            if tp not in tr:
                tr.append(tp)
            s.update(trials=tr, current=tp, step=label or "", t=time.time())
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
            return yaml.safe_load(fh) or {}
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


def collect(trial):
    """{files, mass, emgMap, title, side, stamp} for one trial folder (bioscout layout),
    with the file names bioscout_web's summaryData() expects."""
    from bioscout.simulate import mf_files as mf
    from bioscout.simulate import jra_files as jf
    trial = os.path.abspath(trial)
    ses, it, tn = _session_of(trial)
    cfg = _cfg(ses)
    J = os.path.join(trial, jf.DIR)
    eb = os.path.join(trial, "external_biomechanics")
    ex = os.path.join(ses, "2_experimental", tn)
    src = {   # page name -> file on disk
        "joint_angles.mot": os.path.join(eb, "joint_angles.mot"),
        "inverse_dynamics.sto": os.path.join(eb, "inverse_dynamics.sto"),
        "ik_marker_errors_all.sto": os.path.join(eb, "_ik_marker_errors_all.sto"),
        "grf.mot": os.path.join(ex, "grf.mot"),
        "emg.mot": os.path.join(ex, "emg.mot"),
        "invivo_jcf.mot": os.path.join(ex, "invivo_jcf.mot"),   # instrumented implant (Charite, OrthoLoad)
        "_MuscleAnalysis_NormalizedFiberLength.sto": os.path.join(trial, "muscle_analysis",
                                                                  "_MuscleAnalysis_NormalizedFiberLength.sto"),
    }
    for f in glob.glob(os.path.join(trial, "muscle_analysis", "_MuscleAnalysis_MomentArm_*.sto")):
        if re.search(r"MomentArm_(hip_flexion|hip_adduction|hip_rotation|knee_angle|ankle_angle|subtalar_angle)_[rl]\.sto$", f):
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
                files[k] = _contrib(v)
            else:
                with open(v, encoding="utf-8", errors="replace") as fh:
                    files[k] = fh.read()
        except Exception as e:                                   # noqa: BLE001
            # say so: a silently dropped contributions file left the summary pages'
            # contribution panels empty (2026-11-25, missing scipy in that environment)
            print(f"  [summary] {os.path.basename(trial)}: {k} skipped ({type(e).__name__}: {e})")
            skipped.append(k)
    try:
        mc = _moments_contrib(trial, "so", present.get("SO_StaticOptimization_force.sto"))
        if mc:
            files["SO_StaticOptimization_moments_contrib.sto"] = mc
    except Exception:                                            # noqa: BLE001
        pass
    emg_map = cfg.get("emg_map") or {}
    side = str(cfg.get("measured_side") or cfg.get("implanted_side") or "").lower()[:1]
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


def _tid(p):
    ses, it, tn = _session_of(p)
    return f"{os.path.basename(os.path.dirname(ses))}/{os.path.basename(ses)}/{it}/{tn}"


# ---------------------------------------------------------------- the page ---
PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>BioScout live</title>
<style>body{margin:0;font:13px system-ui,Segoe UI,sans-serif;background:#141518;color:#e8e8ea}
#bar{display:flex;gap:12px;align-items:center;padding:6px 12px;border-bottom:1px solid #33343a;height:38px;box-sizing:border-box}
select{font:inherit;background:#1c1d21;color:inherit;border:1px solid #33343a;border-radius:6px;padding:2px 6px;max-width:50vw}
.sub{color:#9a9aa2}iframe{border:0;width:100%;height:calc(100vh - 38px);display:block;background:#141518}
#wait{padding:40px;color:#9a9aa2}</style></head><body>
<div id="bar"><b>BioScout live</b><select id="trial"></select>
<label><input type="checkbox" id="follow" checked> follow the running trial</label><span class="sub" id="st"></span></div>
<iframe id="f"></iframe>
<script type="module">
import { summaryData, summaryHtml, plotlyInline } from "/bs/summaryhtml.js";
const sel = document.getElementById("trial"), fol = document.getElementById("follow"),
      st = document.getElementById("st"), fr = document.getElementById("f");
const plotly = await plotlyInline();
let shown = "", page = false, stamp = 0;
sel.onchange = () => { fol.checked = false; };
const wait = (msg) => { fr.srcdoc = `<body style="background:#141518;color:#9a9aa2;font:14px system-ui;padding:40px">${msg}</body>`; page = false; };
async function tick() {
  let s;
  try { s = await (await fetch("/status")).json(); }
  catch { st.textContent = "server stopped -- the page shows the last results"; return setTimeout(tick, 10000); }
  const ids = s.trials.map((t) => t.id);
  if (sel.options.length !== ids.length || [...sel.options].some((o, i) => o.value !== ids[i]))
    sel.innerHTML = ids.map((id) => `<option value="${id}">${id}</option>`).join("");
  const want = (fol.checked && s.current) ? s.current : (sel.value || s.current || ids[0]);
  if (want && sel.value !== want) sel.value = want;
  const age = s.t ? Math.round(Date.now() / 1000 - s.t) : null;
  st.textContent = s.step ? `running: ${s.step} (${age}s ago)` : "";
  if (want) {
    try {
      const d = await (await fetch(`/data?trial=${encodeURIComponent(want)}&since=${want === shown ? stamp : 0}`)).json();
      if (!d.unchanged) {
        const D = summaryData(d.files || {}, { mass: d.mass, emgMap: d.emgMap, measuredSide: d.side, emgQuality: d.emgQuality });
        if (!D) wait(`${d.title || want}: no inverse kinematics yet -- the page fills in as the steps finish.`);
        else if (want !== shown || !page) { fr.srcdoc = summaryHtml(D, { title: d.title, side: d.side, plotly }); page = true; }
        else fr.contentWindow && fr.contentWindow.postMessage({ type: "bioscout-summary", D, title: d.title }, "*");
        shown = want; stamp = d.stamp;
        // keep <trial>/summary.html (self-contained, Plotly inline) in step with what is shown
        if (D) fetch(`/save?trial=${encodeURIComponent(want)}`, { method: "POST",
          body: summaryHtml(D, { title: d.title, side: d.side, plotly }) }).catch(() => {});
      }
    } catch (e) { st.textContent = "could not read " + want + ": " + e; }
  } else wait("waiting for a bioscout command ...");
  setTimeout(tick, 3000);
}
tick();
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
        if u.path == "/status":
            S.last_poll = time.time()
            s = _read_state()
            trials = [dict(id=_tid(p), path=p) for p in s.get("trials", []) if os.path.isdir(p)]
            S.paths = {t["id"]: t["path"] for t in trials}
            cur = s.get("current")
            return self._send(200, json.dumps(dict(trials=trials, current=_tid(cur) if cur else None,
                                                   step=s.get("step", ""), t=s.get("t", 0))))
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
