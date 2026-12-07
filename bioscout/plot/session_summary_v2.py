"""<session>/summary.html -- the session summary: how it is BUILT and how it LOOKS (2026-12-01).

``bioscout plot session_summary``, ``Iteration.run`` and ``bioscout simulate`` all end up here
(``session_summary.write`` hands over to :func:`write`). ``session_summary.py`` keeps what both
share and what the live page reads: ``collect_session`` and its helpers.

The page is ``summary_web/sessionhtml.js`` drawn under the skin ``summary_web/sessionskin_v2.js``
(type, colours, section bar, highlight pickers, per-cell table colours). The numbers are the
ones ``session_summary.collect_session`` gives, key for key; this module only gets them faster:

  * session.yaml is parsed once per build, not once per trial (``live.collect(cfg=...)``).
  * A contributions file is summed per muscle group with numpy straight from the file
    (:func:`_contrib_fast`), instead of through a long pandas table. Same text out as
    ``live._contrib``.
  * ``session_reduce.reduce_trial`` runs with numpy versions of its three inner helpers
    (``interp``, ``norm``, ``r3``) that give the same floating-point numbers bit for bit
    (:func:`_fast_reduce`), and an interpolation asked for twice is done once.
  * The per-trial cache is keyed on the VALUES a trial's curves depend on (body mass, EMG map,
    instrumented side) and on session_reduce.py, where the curves are defined -- not on the
    modification time of session.yaml. Its paths are relative to the session folder.
  * Trials that have to be rebuilt can be spread over processes: ``jobs`` (``-j`` on the
    command line, where it is the default). In-process callers stay serial unless they ask.

    bioscout plot session_summary <session folder> [<session folder> ...] [-j N] [--no-cache]
"""
from __future__ import annotations

import base64
import glob
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import zlib

from bioscout.plot import session_summary as _v1
from bioscout.plot.trial_summary import _inert, _read

SUMMARY = "summary.html"                 # THE session summary since 2026-12-01 (was summary_v2.html beside the old page)
CACHE = os.path.join("4_outputs", ".session_summary_v2_cache.json")
CACHE_V = 4                        # bump when THIS file, live.collect or _thin change what a trial's curves are
HERE = os.path.dirname(os.path.abspath(__file__))
#: where a curve is defined: a change to this file empties the cache by itself. The other files a
#: trial goes through (this one, live.py, session_summary.py) also hold page and live-view code that
#: changes far more often than the numbers do, so for them the cache follows CACHE_V (2026-12-01:
#: every edit of the page's look made all trials be read again).
CODE = ("session_reduce.py",)


# ---- contributions/<method>.sto -> '<joint>_<side>|<Group>' sums (live._contrib, without pandas) --------
def _contrib_fast(path):
    """The text :func:`bioscout.plot.live._contrib` returns for a contributions .sto, computed
    with numpy from the file's wide table. Anything unusual about the file (a .csv, repeated
    column names, a ragged or empty table, NaN times, a missing column) goes to ``_contrib``."""
    import numpy as np
    from bioscout.core.jcf_contributions import stack_group
    from bioscout.plot.live import _contrib, _sto_text
    try:
        if str(path).lower().endswith(".csv"):
            raise ValueError
        names = {}
        with open(path) as f:
            for line in f:
                h = line.rstrip("\n")
                if h.startswith("source="):
                    k, n = h[len("source="):].split("=", 1)
                    names[k] = n
                if line.strip().lower() == "endheader":
                    break
            cols = f.readline().split()
            txt = f.read()
        import warnings
        with warnings.catch_warnings():                          # a token that is not a number: fewer values
            warnings.simplefilter("ignore")                      # come back, and the size test below sends
            data = np.fromstring(txt, dtype=float, sep=" ")      # the file to _contrib
        if data.size != len(txt.split()):
            raise ValueError
        if not cols or len(set(cols)) != len(cols) or data.size == 0 or data.size % len(cols):
            raise ValueError
        data = data.reshape(-1, len(cols))
        ix = {c: i for i, c in enumerate(cols)}
        t = data[:, ix["time"]]
        if not np.all(np.isfinite(t)):
            raise ValueError
        pairs = list(dict.fromkeys(tuple(c.split("/")[:2]) for c in cols if c.count("/") == 2))
        for j, k in pairs:                      # read_contributions needs all of these (KeyError otherwise)
            for a in ("fx", "fy", "fz", "along"):
                ix[f"{j}/{k}/{a}"]
            ix[f"{j}/total_mag"]
        tu, inv = np.unique(t, return_inverse=True)
        inv = inv.ravel()
        same = len(tu) == len(t) and bool(np.all(inv == np.arange(len(t))))
        grp, sums = {}, {}
        for j, k in pairs:
            src = names.get(k, k.replace("_", " "))
            if src not in grp:
                grp[src] = stack_group(src).replace(" ", "_").replace("(", "").replace(")", "")
            v = np.nan_to_num(data[:, ix[f"{j}/{k}/along"]], nan=0.0)       # a group sum skips NaN
            if not same:
                w = np.zeros(len(tu))
                np.add.at(w, inv, v)
                v = w
            key = (j, grp[src])
            sums[key] = sums[key] + v if key in sums else v.copy()
        return _sto_text(tu, {f"{j}|{g}": sums[(j, g)] for (j, g) in sorted(sums)})
    except Exception:                                            # noqa: BLE001
        return _contrib(path)


# ---- session_reduce.reduce_trial with numpy inner loops --------------------------------------------------
_FAST = None


def _fast_reduce():
    """``reduce_trial`` of a PRIVATE second copy of :mod:`bioscout.plot.session_reduce` whose
    ``interp``, ``norm`` and ``r3`` are replaced by the numpy versions below. The module the
    rest of bioscout imports is not touched; the logic of ``reduce_trial`` is not copied.

    Why the numbers are the same, not just close:
      * ``interp``: the original walks an index k forward through sorted times; for sorted
        input that k is ``searchsorted(tx[1:n-1], x, "left")``, and the same IEEE operations
        (``ty[k] + f * (ty[k+1] - ty[k])``) are then done on float64 arrays.
      * ``round(v, d)`` is the double nearest to n / 10**d, with n the integer nearest to the
        exact v * 10**d. ``rint(v * 10**d) / 10**d`` is that same double unless v * 10**d sits
        within rounding error of a tie or v is large; those few values go through ``round``.
      * unsorted / non-finite times, lengths that do not match and repeated time stamps go to
        the original functions.
    """
    global _FAST
    if _FAST is not None:
        return _FAST
    import numpy as np
    spec = importlib.util.find_spec("bioscout.plot.session_reduce")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    py_interp, py_norm, py_round, N = m.interp, m.norm, m._round, m.N
    plans, memo, nplans = {}, {}, {}

    def round_np(x, d):
        """float64 array -> ``_round(v, d)`` of each finite value, NaN elsewhere."""
        s = 10.0 ** d
        with np.errstate(invalid="ignore", over="ignore"):
            y = x * s
            r = np.rint(y)
            out = r / s + 0.0                                    # + 0.0: -0.0 -> 0.0, as _round
            fin = np.isfinite(x)
            risky = fin & ~((np.abs(np.abs(y - r) - 0.5) > 1e-6) & (np.abs(y) < 1e9))
        for i in np.flatnonzero(risky):
            out[i] = py_round(float(x[i]), d)
        out[~fin] = np.nan
        return out

    def to_list(a):
        if np.isnan(a).any():
            return [v if v == v else None for v in a.tolist()]
        return a.tolist()

    def r3(a):
        x = np.asarray(a, dtype=float)                           # None -> NaN -> None, as the original
        if x.ndim != 1:
            return m._py_r3(a)
        return to_list(round_np(x, 3))

    def interp(tx, ty, t):
        key = (id(tx), id(ty), id(t))
        hit = memo.get(key)
        if hit is not None:
            return hit[3][:]
        pk = (id(tx), id(t))
        plan = plans.get(pk)
        if plan is None:
            ok, K = False, None
            n = len(tx)
            try:
                TX, X = np.asarray(tx, dtype=float), np.asarray(t, dtype=float)
                if (n >= 2 and TX.ndim == 1 and X.ndim == 1 and np.isfinite(TX).all() and np.isfinite(X).all()
                        and np.all(np.diff(TX[1:n - 1]) >= 0) and np.all(np.diff(X) >= 0)):
                    K = np.searchsorted(TX[1:n - 1], X, side="left")
                    A, B = TX[K], TX[K + 1]
                    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
                        F = np.where(B > A, np.clip((X - A) / (B - A), 0.0, 1.0), 0.0)
                    ok = True
            except (TypeError, ValueError):
                ok = False
            plan = plans[pk] = (tx, t, ok, K, F if ok else None)   # tx, t kept alive: their ids stay theirs
        out = None
        if plan[2] and len(ty) == len(tx) and None not in ty:
            try:
                Y = np.asarray(ty, dtype=float)
                with np.errstate(invalid="ignore", over="ignore"):
                    out = (Y[plan[3]] + plan[4] * (Y[plan[3] + 1] - Y[plan[3]])).tolist()
            except (TypeError, ValueError):
                out = None
        if out is None:
            out = py_interp(tx, ty, t)
        memo[key] = (tx, ty, t, out)
        return out[:]

    def norm(t, y, t0=None, t1=None, d=3):
        if not y or not t or len(t) < 2:
            return None
        if len(y) != len(t):
            return py_norm(t, y, t0, t1, d)
        pk = (id(t), t0, t1)
        plan = nplans.get(pk)
        if plan is None:
            try:
                a0 = t[0] if t0 is None else t0
                a1 = t[-1] if t1 is None else t1
                K, F, k, n, ok = [0] * N, [0.0] * N, 0, len(t), True
                for i in range(N):
                    x = a0 + (a1 - a0) * i / (N - 1)
                    while k < n - 2 and t[k + 1] < x:
                        k += 1
                    a, b = t[k], t[k + 1]
                    if not b > a:                                # repeated time stamp: the original decides
                        ok = False
                        break
                    K[i], F[i] = k, min(1.0, max(0.0, (x - a) / (b - a)))
                plan = (t, ok, np.asarray(K), np.asarray(F)) if ok else (t, False, None, None)
            except TypeError:                                    # a None among the times
                plan = (t, False, None, None)
            nplans[pk] = plan
        if not plan[1]:
            return py_norm(t, y, t0, t1, d)
        try:
            Y = np.asarray(y, dtype=float)                       # None -> NaN -> None
        except (TypeError, ValueError):
            return py_norm(t, y, t0, t1, d)
        with np.errstate(invalid="ignore", over="ignore"):
            ya = Y[plan[2]]
            v = ya + (Y[plan[2] + 1] - ya) * plan[3]
        return to_list(round_np(v, d))

    m._py_r3, m.interp, m.norm, m.r3 = m.r3, interp, norm, r3

    def reduce_trial(files, mass=0, emg_map=None, measured_side="", time_range=None):
        try:
            return m.reduce_trial(files, mass, emg_map, measured_side, time_range)
        finally:                                                 # the plans are keyed on object ids of this trial
            plans.clear()
            memo.clear()
            nplans.clear()

    reduce_trial.module = m
    _FAST = reduce_trial
    return _FAST


# ---- one trial -------------------------------------------------------------------------------------------
def _rel(ses, p):
    return os.path.relpath(p, ses).replace(os.sep, "/")


def _sig(ses, sources, tdir):
    """[[path relative to the session, mtime_ns, size]] of a trial's source files and of the
    folders whose own mtime moves when a result file appears or disappears."""
    paths = [os.path.join(ses, s) for s in sources] + _v1._watch_dirs(ses, tdir)
    return [[_rel(ses, p), m, s] for p, m, s in _v1._signature(paths)]


def _one(ses, it, tdir, cfg, side):
    """One trial -> {"r": zlib+base64 curves | None, "sources", "sig", "keep", "msg"}."""
    from bioscout.plot.live import collect
    tn = os.path.basename(tdir)
    try:
        d = collect(tdir, cfg=cfg, contrib=_contrib_fast)
        d["files"].pop("model_meshes.json", None)                # the meshes are packed once per iteration
        files = {k: (v if k in _v1.KEEP_WHOLE else _v1._thin(v)) for k, v in d["files"].items()}
        _tr = ((cfg.get("trials") or {}).get(tn) or {}).get("time_range")       # session.yaml window (2026-12-03)
        red = _fast_reduce()(files, d.get("mass"), d.get("emgMap"), side, _tr)
    except Exception as e:                                       # noqa: BLE001
        return {"r": None, "msg": f"  [session summary] {it}/{tn}: skipped ({type(e).__name__}: {e})"}
    if red is None:                                              # no inverse kinematics: nothing to draw
        return {"r": None, "msg": None}
    z = base64.b64encode(zlib.compress(json.dumps(red, separators=(",", ":")).encode(), 6)).decode()
    srcs = [_rel(ses, p) for p in (d.get("sources") or [])]
    return {"r": z, "sources": srcs, "sig": _sig(ses, srcs, tdir), "msg": None,
            "keep": not d.get("skipped")}                        # a file that failed to read is retried next time


_W = {}


def _worker_init(ses, cfg, side):
    _W.update(ses=ses, cfg=cfg, side=side)
    _fast_reduce()


def _worker(job):
    it, tdir = job
    return _one(_W["ses"], it, tdir, _W["cfg"], _W["side"])


def _auto_jobs(n):
    """Processes for n trials: starting one costs a few seconds of imports (pandas, matplotlib
    through bioscout.core), so a handful of trials is quicker in this process."""
    return 1 if n < 8 or (os.cpu_count() or 1) < 3 else max(1, min(n // 4, (os.cpu_count() or 1) - 1, 8))


# ---- the session -----------------------------------------------------------------------------------------
def _code_stamp():
    h = hashlib.sha1()
    for f in CODE:
        try:
            with open(os.path.join(HERE, f), "rb") as fh:
                h.update(fh.read().replace(b"\r\n", b"\n"))
        except OSError:
            h.update(f.encode())
    return h.hexdigest()[:16]


def _inputs(cfg, side):
    """What of session.yaml a trial's curves depend on (the cache key next to its files)."""
    v = [float(cfg.get("body_mass") or 0), cfg.get("emg_map") or {}, side,
         {k: (c or {}).get("time_range") for k, c in (cfg.get("trials") or {}).items()}]     # windows (2026-12-03)
    return hashlib.sha1(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _load_cache(ses, code):
    empty = {"v": CACHE_V, "code": code, "trials": {}, "meshes": {}}
    try:
        with open(os.path.join(ses, CACHE), encoding="utf-8") as fh:
            c = json.load(fh)
        return c if c.get("v") == CACHE_V and c.get("code") == code else empty
    except Exception:                                            # noqa: BLE001
        return empty


def _save_cache(ses, cache):
    p = os.path.join(ses, CACHE)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(cache, fh)
        os.replace(p + ".tmp", p)
    except OSError:
        pass


def _mesh(ses, it, cfg, cache, new_cache):
    """zlib+base64 of the iteration's bone meshes (None without a model or without body
    orientations), kept in the cache until the model file changes."""
    from bioscout.plot.model_summary import _model_path
    try:
        mp = _model_path(ses, it, cfg)
        if not (mp and os.path.isfile(mp)):
            return None
        if not glob.glob(os.path.join(ses, "3_iterations", it, "*", "external_biomechanics", "body_orientations.sto")):
            return None
        st = os.stat(mp)
        sig = [_rel(ses, mp), st.st_mtime_ns, st.st_size]
        hit = (cache.get("meshes") or {}).get(it)
        if hit and hit.get("sig") == sig:
            z = hit["z"]
        else:
            from bioscout.plot import meshpack as _mp
            z = base64.b64encode(zlib.compress(_mp.pack_json(
                mp, cache_dir=os.path.join(ses, "4_outputs", ".mesh_cache")).encode(), 6)).decode()
        new_cache["meshes"][it] = {"sig": sig, "z": z}
        return z
    except Exception:                                            # noqa: BLE001 -- the stick figure is drawn instead
        return None


def collect_session(ses, log=None, use_cache=True, jobs=1, stats=None):
    """The dict :func:`bioscout.plot.session_summary.collect_session` returns, key for key.

    ``jobs``: processes for the trials that have to be rebuilt (1 = in this process;
    "auto" = up to 8, when there are at least 8 such trials). ``stats``: a dict that gets
    ``trials``, ``cached`` and ``jobs``."""
    from bioscout.plot.live import _cfg
    ses = os.path.abspath(str(ses))
    cfg = _cfg(ses)
    trial_cfg = cfg.get("trials") or {}
    out = {"title": f"{os.path.basename(os.path.dirname(ses))} / {os.path.basename(ses)}",
           "side": (lambda v: v if v in ("l", "r") else "r")(str((cfg.get("instrumented_side") or cfg.get("measured_side")) or cfg.get("implanted_side") or "r").strip().lower()[:1]),
           "joint": str(cfg.get("instrumented_joint") or ""),
           "iterations": [], "trials": []}
    out["emgQuality"] = _v1._emg_quality(ses)
    out["notes"] = str(cfg.get("summary_notes") or "")
    out["intro"] = _v1._intro(ses, cfg.get("summary_intro"))
    code, inputs = _code_stamp(), _inputs(cfg, out["side"])
    cache = _load_cache(ses, code) if use_cache else {"trials": {}, "meshes": {}}
    new_cache = {"v": CACHE_V, "code": code, "trials": {}, "meshes": {}}
    slots, todo = [], []                       # every trial in page order; the ones to rebuild
    for it, label, color, _engine in _v1._iterations(ses, cfg):
        tdirs = sorted(os.path.dirname(p) for p in
                       glob.glob(os.path.join(ses, "3_iterations", it, "*", "external_biomechanics")))
        if not tdirs:
            continue
        act, act_full = _v1._actuators_text((cfg.get("iterations") or {}).get(it), tdirs)
        out["iterations"].append({"name": it, "label": label, "color": color, "actuators": act, "actuatorsFull": act_full})
        for t in tdirs:
            tn = os.path.basename(t)
            key = f"{it}/{tn}"
            slot = {"it": it, "trial": tn, "task": str((trial_cfg.get(tn) or {}).get("type") or re.sub(r"_\d+$", "", tn)), "r": None}
            slots.append(slot)
            hit = cache["trials"].get(key)
            if hit and hit.get("inputs") == inputs and _sig(ses, hit["sources"], t) == hit["sig"]:
                slot["r"] = hit["r"]
                new_cache["trials"][key] = hit
            else:
                todo.append((slot, key, it, t))

    n_jobs = _auto_jobs(len(todo)) if jobs in (None, "auto", 0) else max(1, min(int(jobs), len(todo) or 1))
    results = None
    if n_jobs > 1:
        try:
            from concurrent.futures import ProcessPoolExecutor
            with ProcessPoolExecutor(n_jobs, initializer=_worker_init, initargs=(ses, cfg, out["side"])) as ex:
                results = list(ex.map(_worker, [(it, t) for _, _, it, t in todo]))
        except Exception as e:                                   # noqa: BLE001 -- no processes here: do it in this one
            if log:
                log(f"  [session summary] {n_jobs} processes not available ({type(e).__name__}: {e}); one process")
            results, n_jobs = None, 1
    if results is None:
        results = [_one(ses, it, t, cfg, out["side"]) for _, _, it, t in todo]
    for (slot, key, it, t), res in zip(todo, results):
        if res.get("msg") and log:
            log(res["msg"])
        slot["r"] = res["r"]
        if res["r"] and res.get("keep"):
            new_cache["trials"][key] = {"inputs": inputs, "sources": res["sources"], "sig": res["sig"], "r": res["r"]}
    out["trials"] = [s for s in slots if s["r"]]
    for i in out["iterations"]:
        z = _mesh(ses, i["name"], cfg, cache, new_cache)
        if z:
            i["meshz"] = z
    if use_cache:
        _save_cache(ses, new_cache)
    if stats is not None:
        stats.update(trials=len(out["trials"]), cached=len(slots) - len(todo), rebuilt=len(todo), jobs=n_jobs)
    return out


#: session_summary.BOOT plus one module: the skin, which imports sessionhtml.js and draws its page restyled
BOOT = r"""
const txt = (id) => document.getElementById(id).textContent.replace(/<#!\//g, "</");
const blob = (s) => URL.createObjectURL(new Blob([s], { type: "text/javascript" }));
const fail = (m) => { document.body.innerHTML = `<p style="font:14px system-ui;padding:40px;color:#b00">${m}</p>`; };
try {
  const simfigs = blob(txt("js-simfigs"));
  const summary = blob(txt("js-summary").replace(/(["'])\.\/simfigs\.js\1/g, JSON.stringify(simfigs)));
  const session = blob(txt("js-session").replace(/(["'])\.\/summaryhtml\.js\1/g, JSON.stringify(summary)));
  const skin = blob(txt("js-skin").replace(/(["'])\.\/sessionhtml\.js\1/g, JSON.stringify(session)));
  await new Promise((ok, no) => { const s = document.createElement("script"); s.src = blob(txt("js-plotly")); s.onload = ok; s.onerror = no; document.head.appendChild(s); });
  const { sessionPageV2 } = await import(skin);
  await sessionPageV2(JSON.parse(txt("data")), document.body);
} catch (e) { fail("session summary could not be built: " + e + (e && e.stack ? "<pre>" + e.stack + "</pre>" : "")); }
"""


def build(ses, log=None, use_cache=True, jobs=1, stats=None):
    """HTML text of ``<session>/summary.html``: the data of session_summary.collect_session, drawn by
    ``summary_web/sessionhtml.js`` under the skin ``summary_web/sessionskin_v2.js``."""
    d = collect_session(ses, log=log, use_cache=use_cache, jobs=jobs, stats=stats)
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            f"<title>{d['title'].replace('<', '')} -- session summary</title></head><body>"
            "<p style='font:14px system-ui;padding:40px;color:#888'>loading the session summary ...</p>\n"
            f"<script type=text/plain id=data>{_inert(json.dumps(d))}</script>\n"
            f"<script type=text/plain id=js-simfigs>{_inert(_read('simfigs.js'))}</script>\n"
            f"<script type=text/plain id=js-summary>{_inert(_read('summaryhtml.js'))}</script>\n"
            f"<script type=text/plain id=js-session>{_inert(_read('sessionhtml.js'))}</script>\n"
            f"<script type=text/plain id=js-skin>{_inert(_read('sessionskin_v2.js'))}</script>\n"
            f"<script type=text/plain id=js-plotly>{_inert(_read('plotly-2.35.2.min.js'))}</script>\n"
            f"<script type=module>{BOOT}</script></body></html>")


def write(ses, log=None, use_cache=True, jobs=1):
    """Write ``<session>/summary.html``. Never raises; returns the path or None."""
    try:
        t0, st = time.time(), {}
        p = os.path.join(os.path.abspath(str(ses)), SUMMARY)
        txt = build(ses, log=log, use_cache=use_cache, jobs=jobs, stats=st)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(txt)
        os.replace(tmp, p)
        if log:
            log(f"  [session summary] {p} ({len(txt) / 1e6:.1f} MB) in {time.time() - t0:.1f} s: "
                f"{st.get('trials', 0)} trials, {st.get('cached', 0)} unchanged (cache), {st.get('rebuilt', 0)} rebuilt"
                + (f" in {st['jobs']} processes" if st.get("jobs", 1) > 1 else ""))
        return p
    except Exception as e:                                       # noqa: BLE001
        if log:
            log(f"  [session summary] {os.path.basename(str(ses))}: not written ({type(e).__name__}: {e})")
        return None


def main(argv=None):
    """bioscout plot session_summary SESSION [SESSION ...] [-j N] [--no-cache]

    SESSION     a folder holding session.yaml; writes SESSION/summary.html
    -j N        processes for the trials that have to be rebuilt (default: up to 8)
    --no-cache  rebuild every trial"""
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(main.__doc__)
        return 0 if argv else 2
    jobs, use_cache, sessions = "auto", True, []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-j", "--jobs") and i + 1 < len(argv):
            jobs, i = int(argv[i + 1]), i + 1
        elif a.startswith("-j") and a[2:].isdigit():
            jobs = int(a[2:])
        elif a == "--no-cache":
            use_cache = False
        else:
            sessions.append(a)
        i += 1
    bad = 0
    for a in sessions:
        if not os.path.isfile(os.path.join(a, "session.yaml")):
            print(f"[session summary] no session.yaml in {a}")
            bad += 1
            continue
        bad += write(a, log=print, use_cache=use_cache, jobs=jobs) is None
    return 1 if bad or not sessions else 0


if __name__ == "__main__":
    raise SystemExit(main())
