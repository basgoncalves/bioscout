"""<session>/summary.html -- every iteration x trial of a session on one interactive page.

The session-level companion of ``<trial>/summary.html`` (:mod:`bioscout.plot.trial_summary`).
Each trial's result files are gathered by :func:`bioscout.plot.live.collect` and turned,
here, into the 101-point curves the page draws (:mod:`bioscout.plot.session_reduce`, the
Python twin of ``summaryData`` in ``summary_web/summaryhtml.js``); the page itself is
``summary_web/sessionhtml.js``, inlined with Plotly, so the file opens offline. The page
only draws: nothing is parsed or filtered when it opens (2026-12-01).

On the page: pick iterations, trials (or a whole task), method (SO / CEINMS / MOCO /
MEW / CMC) and side, and arrange them as

  * overlay       one curve per iteration x trial,
  * mean +/- SD   over the picked trials, one band per iteration,
  * difference    mean of each iteration minus a reference iteration,

for joint contact force (with the implant's in vivo curve when present), joint
angles, ID vs muscle moments, muscle-group contributions to the JCF peak and muscle
activations (with EMG), plus a table of peaks / RMSE / r2 vs in vivo per iteration.

Size: about 0.1 MB per iteration x trial (its curves, zlib-compressed), plus Plotly and
each model's bone meshes once. Before the curves are computed every .sto/.mot is thinned
to at most ``MAX_ROWS`` rows; raw EMG is kept whole because its envelope needs it.

Written at the end of every ``Iteration.run`` (next to the trial pages) and by

    bioscout plot session_summary <session folder> [<session folder> ...]
"""
from __future__ import annotations

import base64
import glob
import json
import os
import re
import sys
import zlib

from bioscout.plot.trial_summary import _inert, _read

SUMMARY = "summary.html"
MAX_ROWS = 150                     # the page draws 101 points per trial
KEEP_WHOLE = ("emg.mot",)          # the page computes the EMG envelope from the raw signal


def _thin(text, max_rows=MAX_ROWS):
    """An OpenSim .sto/.mot text with at most ``max_rows`` data rows (every k-th,
    plus the last). Anything without an ``endheader`` line is returned as is."""
    lines = text.splitlines()
    try:
        h = next(i for i, l in enumerate(lines) if l.strip().lower() == "endheader")
    except StopIteration:
        return text
    head, cols, rows = lines[:h + 1], lines[h + 1:h + 2], [l for l in lines[h + 2:] if l.strip()]
    k = max(1, -(-len(rows) // max_rows))
    keep = rows[::k]
    if keep[-1] is not rows[-1]:
        keep.append(rows[-1])
    keep = [_round_row(r) for r in keep]           # 5 significant digits: ~3x smaller once compressed
    head = [re.sub(r"^nRows=\d+", f"nRows={len(keep)}", l) for l in head]
    return "\n".join(head + cols + keep) + "\n"


def _round_row(row):
    out = []
    for v in row.split("\t") if "\t" in row else row.split():
        try:
            out.append(f"{float(v):.6g}" if not out else f"{float(v):.5g}")   # time keeps 6 digits
        except ValueError:
            out.append(v)
    return "\t".join(out)


def _iterations(ses, cfg):
    """[(name, label, color, engine)]: the OpenSim iterations first, then the pyosim ones, each group by name
    (gpk_v4_016, gpk_v4_017, ... natural order; 2026-12-02) -- whatever the order in session.yaml."""
    its = cfg.get("iterations") or {}
    on_disk = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ses, "3_iterations", "*"))
                     if os.path.isdir(p) and not os.path.basename(p).startswith(("_", ".")))
    names = [n for n in its if n in on_disk] + [n for n in on_disk if n not in its]
    eng = lambda n: ("pyosim" if str((its.get(n) or {}).get("engine") or ("pyosim" if n.endswith("_pyosim") else "opensim")).lower() == "pyosim"   # noqa: E731
                     else "opensim")
    nat = lambda n: [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", n)]                                                          # noqa: E731
    names.sort(key=lambda n: (eng(n) == "pyosim", nat(n)))
    return [(n, str((its.get(n) or {}).get("label") or n), str((its.get(n) or {}).get("color") or ""), eng(n))
            for n in names]


def _actuators_text(it_cfg, tdirs):
    """Short description of the SO actuators an iteration used, plus the full spec for the tooltip:
    from its trials' muscle_forces/so/actuators_so.xml (what SO really ran with), else session.yaml."""
    import statistics
    import xml.etree.ElementTree as ET
    spec = (it_cfg or {}).get("so_actuators")
    full = (", ".join(f"{k}: {v}" for k, v in spec.items()) if isinstance(spec, dict)
            else os.path.basename(str(spec)) if spec else "default actuators_so.xml (SO not run yet)")
    xml = next((os.path.join(t, "muscle_forces", "so", "actuators_so.xml") for t in tdirs
                if os.path.isfile(os.path.join(t, "muscle_forces", "so", "actuators_so.xml"))), None)
    if not xml:
        # no SO file to read (iteration not run in this session yet): the same wording from the session.yaml rule,
        # so one rule is one "actuator set" on the pages whichever session it is read from (2026-12-02)
        if isinstance(spec, dict) and spec.get("default") is not None:
            try:
                num = lambda v: float(v[0] if isinstance(v, (list, tuple)) else v)                       # noqa: E731
                d = num(spec["default"])
                parts = [f"reserves {d:.3g} N·m"]
                parts += [f"{k} {num(v):.3g}" for k, v in sorted(spec.items())
                          if k not in ("default", "controls") and not k.startswith(("pelvis_", "lumbar_")) and v is not None
                          and not str(v).strip().lower().endswith("pct") and abs(num(v) - d) > 1e-6 * max(1, d)]
                axis = {"pelvis_tx": "FX", "pelvis_ty": "FY", "pelvis_tz": "FZ"}
                pct = {c: str(spec[c]).strip() for c in axis if str(spec.get(c, "")).strip().lower().endswith("pct")}
                fixed = [num(spec[c]) for c in axis if c in spec and c not in pct and spec[c] is not None]
                rule = ", ".join(f"{axis[c]} {pct[c][:-3]} % of the trial's peak" for c in axis if c in pct)
                if fixed:
                    parts.append((f"residual F {min(fixed):.0f}–{max(fixed):.0f} N" if round(max(fixed)) != round(min(fixed)) else f"residual F {fixed[0]:.0f} N")
                                 + (f" ({rule})" if rule else ""))
                return " · ".join(parts), full
            except Exception:                                    # noqa: BLE001
                pass
        return (full if len(full) < 40 else full[:37] + "..."), full
    try:
        res, resid = {}, {}
        for e in ET.parse(xml).getroot().iter():
            f = e.findtext("optimal_force")
            if f is None or not e.get("name"):
                continue
            nm, v = e.get("name"), float(f)
            (res if nm.endswith("_reserve") else resid)[nm] = v
        parts = []
        if res:
            med = statistics.median(res.values())
            parts.append(f"reserves {med:.3g} N·m")
            odd = {}
            for k, v in res.items():
                if abs(v - med) > 1e-6 * max(1, med):
                    odd.setdefault(k[:-len("_reserve")].rstrip("_rl").rstrip("_"), []).append(v)
            parts += [f"{k} {min(v):.3g}" + (f"–{max(v):.3g}" if f"{max(v):.3g}" != f"{min(v):.3g}" else "") for k, v in sorted(odd.items())]
        else:
            parts.append("no reserves")
        pel = [v for k, v in resid.items() if k in ("FX", "FY", "FZ")]
        # a residual given as "<n>pct" in session.yaml is n % of each trial's own peak |ID|: its newtons differ from
        # trial to trial, so say the rule, not one trial's number (2026-12-02: the same spec showed up as several
        # "actuator sets" -- residual F 914-1000, 980-1000, 1000-1196 N -- depending on which trial was read)
        pct = {k: str(v).strip() for k, v in (spec.items() if isinstance(spec, dict) else []) if str(v).strip().lower().endswith("pct")}
        axis = {"pelvis_tx": "FX", "pelvis_ty": "FY", "pelvis_tz": "FZ"}
        if pel:
            fixed = [v for k, v in resid.items() if k in ("FX", "FY", "FZ") and k not in {axis[c] for c in pct if c in axis}]
            rule = ", ".join(f"{axis[c]} {pct[c][:-3]} % of the trial's peak" for c in axis if c in pct)
            pel = fixed or pel if rule else pel
            # residuals within 2 % of each other are one value (FY set from the trial: 1003 vs 1005 N is not another set)
            parts.append((f"residual F {min(pel):.0f}–{max(pel):.0f} N" if max(pel) > 1.02 * min(pel) else f"residual F {round(min(pel), -1):.0f} N")
                         + (f" ({rule})" if rule else ""))
        return " · ".join(parts), full
    except Exception:                                        # noqa: BLE001
        return full, full


def _intro(ses, spec):
    """session.yaml ``summary_intro``: one markdown file or a list of them (relative to the session
    folder, or absolute) -> [{"path", "md"}], shown as the page's first, "Intro", section. Read at
    build time, so the page shows the file as it is when the summary is rebuilt."""
    out = []
    for p in ([spec] if isinstance(spec, str) else list(spec or [])):
        f = p if os.path.isabs(str(p)) else os.path.normpath(os.path.join(ses, str(p)))
        try:
            with open(f, encoding="utf-8") as fh:
                out.append({"path": f, "md": fh.read()})
        except OSError as e:
            out.append({"path": f, "md": f"*{os.path.basename(f)}: not readable ({e.strerror})*"})
    return out


CACHE = os.path.join("4_outputs", ".session_summary_cache.json")


def _watch_dirs(ses, tdir):
    """Folders whose mtime changes when a result file appears/disappears for this trial."""
    tn = os.path.basename(tdir)
    out = [tdir, os.path.join(ses, "2_experimental", tn)]
    for sub in ("external_biomechanics", "muscle_analysis", "joint_contact_forces", "muscle_forces"):
        d = os.path.join(tdir, sub)
        out.append(d)
        if sub in ("muscle_forces", "joint_contact_forces") and os.path.isdir(d):
            out += [e.path for e in os.scandir(d) if e.is_dir()]
    return out


def _signature(paths):
    sig = []
    for p in paths:
        try:
            st = os.stat(p)
            sig.append([p, st.st_mtime_ns, st.st_size])
        except OSError:
            sig.append([p, None, None])
    return sig


def _load_cache(ses):
    try:
        with open(os.path.join(ses, CACHE), encoding="utf-8") as fh:
            c = json.load(fh)
        return c if c.get("v") == 6 else {"v": 6, "trials": {}}
    except Exception:                                            # noqa: BLE001
        return {"v": 6, "trials": {}}


def _save_cache(ses, cache):
    p = os.path.join(ses, CACHE)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(cache, fh)
        os.replace(p + ".tmp", p)
    except OSError:
        pass


def collect_session(ses, log=None, use_cache=True, only=None):
    """{title, side, mass, iterations:[...], trials:[{it, trial, task, r}]} for a session folder
    (r = zlib + base64 of :func:`bioscout.plot.session_reduce.reduce_trial`).
    only = (iteration, trial): that run alone (the live page's single-run view); the cache keeps the rest."""
    from bioscout.plot.live import _cfg, collect
    from bioscout.plot.session_reduce import reduce_trial
    ses = os.path.abspath(str(ses))
    cfg = _cfg(ses)
    trial_cfg = cfg.get("trials") or {}
    out = {"title": f"{os.path.basename(os.path.dirname(ses))} / {os.path.basename(ses)}",
           "side": (lambda v: v if v in ("l", "r") else "r")(str((cfg.get("instrumented_side") or cfg.get("measured_side")) or cfg.get("implanted_side") or "r").strip().lower()[:1]),   # implanted_side = old name (2026-11-27)
           "joint": str(cfg.get("instrumented_joint") or ""),
           "iterations": [], "trials": []}
    out["emgQuality"] = _emg_quality(ses)
    out["notes"] = str(cfg.get("summary_notes") or "")    # session.yaml summary_notes: shown under the table
    out["intro"] = _intro(ses, cfg.get("summary_intro"))   # session.yaml summary_intro: markdown file(s) -> "Intro" section
    try:                                                   # literature curves for the header's "literature" overlay (plot/literature.py)
        from bioscout.plot.literature import payload as _lit
        out["literature"] = _lit()
    except Exception:                                      # noqa: BLE001
        out["literature"] = None
    # per-trial cache (keyed on the mtimes of the trial's result files + folders): a rebuild only
    # re-reads the trials that changed (2026-12-01; was ~1000 opens for 36 runs every time)
    cache = _load_cache(ses) if use_cache else {"v": 6, "trials": {}}
    new_cache = {"v": 6, "trials": {}}
    common = [os.path.join(ses, "session.yaml"), os.path.join(ses, "2_experimental", "emg_quality.csv")]
    n_hit = 0
    meshes = {}          # iteration -> zlib+base64 of its model's bone meshes (once per model, for the 3D view)
    for it, label, color, engine in _iterations(ses, cfg):
        if only and it != only[0]:
            continue
        tdirs = sorted(os.path.dirname(p) for p in
                       glob.glob(os.path.join(ses, "3_iterations", it, "*", "external_biomechanics")))
        if not tdirs:
            continue
        _act, _act_full = _actuators_text((cfg.get("iterations") or {}).get(it), tdirs)
        out["iterations"].append({"name": it, "label": label, "color": color, "engine": engine, "actuators": _act, "actuatorsFull": _act_full})
        for t in tdirs:
            tn = os.path.basename(t)
            if only and tn != only[1]:
                continue
            key = f"{it}/{tn}"
            task = str((trial_cfg.get(tn) or {}).get("type") or re.sub(r"_\d+$", "", tn))
            hit = cache["trials"].get(key)
            if hit:
                sig = _signature(hit["sources"] + _watch_dirs(ses, t) + common)
                if sig == hit["sig"]:
                    new_cache["trials"][key] = hit
                    out["trials"].append({"it": it, "trial": tn, "task": task, "r": hit["r"]})
                    n_hit += 1
                    continue
            try:
                d = collect(t)
            except Exception as e:                               # noqa: BLE001
                if log:
                    log(f"  [session summary] {it}/{tn}: skipped ({type(e).__name__}: {e})")
                continue
            _mesh = d["files"].pop("model_meshes.json", None)
            if _mesh and it not in meshes:
                meshes[it] = base64.b64encode(zlib.compress(_mesh.encode(), 6)).decode()
            files = {k: (v if k in KEEP_WHOLE else _thin(v)) for k, v in d["files"].items()}
            try:                                 # the curves the page draws (was: the files, parsed in the browser)
                red = reduce_trial(files, d.get("mass"), d.get("emgMap"), out["side"],
                                   (trial_cfg.get(tn) or {}).get("time_range"))
            except Exception as e:                               # noqa: BLE001
                if log:
                    log(f"  [session summary] {it}/{tn}: skipped ({type(e).__name__}: {e})")
                continue
            if red is None:                      # no inverse kinematics: nothing to draw
                continue
            z = base64.b64encode(zlib.compress(json.dumps(red, separators=(",", ":")).encode(), 6)).decode()
            srcs = list(d.get("sources") or [])
            if not d.get("skipped"):                     # a file that failed to read is retried next time
                new_cache["trials"][key] = {"sources": srcs, "sig": _signature(srcs + _watch_dirs(ses, t) + common),
                                            "r": z}
            out["trials"].append({"it": it, "trial": tn, "task": task, "r": z})
    for _i in out["iterations"]:
        _z = meshes.get(_i["name"])
        if _z is None:                      # every trial of it came from the cache: read the mesh cache directly
            try:
                from bioscout.plot.model_summary import _model_path
                from bioscout.plot import meshpack as _mp
                _m = _model_path(ses, _i["name"], cfg)
                _has_q = glob.glob(os.path.join(ses, "3_iterations", _i["name"], "*", "external_biomechanics", "body_orientations.sto"))
                if _m and os.path.isfile(_m) and _has_q:
                    _z = base64.b64encode(zlib.compress(_mp.pack_json(
                        _m, cache_dir=os.path.join(ses, "4_outputs", ".mesh_cache")).encode(), 6)).decode()
            except Exception:                                    # noqa: BLE001
                _z = None
        if _z:
            _i["meshz"] = _z
    if use_cache:
        if only:                                # one run read: keep every other run's cache entry
            new_cache["trials"] = {**cache["trials"], **new_cache["trials"]}
        _save_cache(ses, new_cache)
        if log and n_hit:
            log(f"  [session summary] {n_hit}/{len(out['trials'])} trials unchanged (cache)")
    return out


def _emg_quality(ses):
    """{trial: {channel: {label, score, detail}}} from 2_experimental/emg_quality.csv (bioscout's EMG
    classifier: good / usable / bad), or {} when the session has none."""
    import csv
    p = os.path.join(ses, "2_experimental", "emg_quality.csv")
    out = {}
    if os.path.isfile(p):
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                out.setdefault(r.get("trial", ""), {})[r.get("channel", "")] = {
                    "label": (r.get("label") or "").strip().lower(), "score": r.get("score"),
                    "detail": r.get("detail") or ""}
    return out


BOOT = r"""
const txt = (id) => document.getElementById(id).textContent.replace(/<#!\//g, "</");
const blob = (s) => URL.createObjectURL(new Blob([s], { type: "text/javascript" }));
const fail = (m) => { document.body.innerHTML = `<p style="font:14px system-ui;padding:40px;color:#b00">${m}</p>`; };
try {
  const simfigs = blob(txt("js-simfigs"));
  const summary = blob(txt("js-summary").replace(/(["'])\.\/simfigs\.js\1/g, JSON.stringify(simfigs)));
  const session = blob(txt("js-session").replace(/(["'])\.\/summaryhtml\.js\1/g, JSON.stringify(summary)));
  await new Promise((ok, no) => { const s = document.createElement("script"); s.src = blob(txt("js-plotly")); s.onload = ok; s.onerror = no; document.head.appendChild(s); });
  const { sessionPage } = await import(session);
  await sessionPage(JSON.parse(txt("data")), document.body);
} catch (e) { fail("session summary could not be built: " + e + (e && e.stack ? "<pre>" + e.stack + "</pre>" : "")); }
"""


def build(ses, log=None):
    """HTML text of ``<session>/summary.html``: built by session_summary_v2 since 2026-12-01 (faster, new
    look); the page below is the old one, kept until nothing needs to compare with it."""
    from bioscout.plot import session_summary_v2 as _v2
    return _v2.build(ses, log=log)


def _build_v1(ses, log=None):
    """The page as it was before session_summary_v2 (plain sessionhtml.js)."""
    d = collect_session(ses, log=log)
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            f"<title>{d['title'].replace('<', '')} -- session summary</title></head><body>"
            "<p style='font:14px system-ui;padding:40px;color:#888'>loading the session summary ...</p>\n"
            f"<script type=text/plain id=data>{_inert(json.dumps(d))}</script>\n"
            f"<script type=text/plain id=js-simfigs>{_inert(_read('simfigs.js'))}</script>\n"
            f"<script type=text/plain id=js-summary>{_inert(_read('summaryhtml.js'))}</script>\n"
            f"<script type=text/plain id=js-session>{_inert(_read('sessionhtml.js'))}</script>\n"
            f"<script type=text/plain id=js-plotly>{_inert(_read('plotly-2.35.2.min.js'))}</script>\n"
            f"<script type=module>{BOOT}</script></body></html>")


def write(ses, log=None):
    """Write ``<session>/summary.html``. Never raises; returns the path or None.
    Done by session_summary_v2.write since 2026-12-01."""
    try:
        from bioscout.plot import session_summary_v2 as _v2
        return _v2.write(ses, log=log)
    except Exception as e:                                       # noqa: BLE001
        if log:
            log(f"  [session summary] {os.path.basename(str(ses))}: not written ({type(e).__name__}: {e})")
        return None


def _write_v1(ses, log=None):
    try:
        p = os.path.join(os.path.abspath(str(ses)), SUMMARY)
        txt = _build_v1(ses, log=log)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(txt)
        os.replace(tmp, p)
        if log:
            log(f"  [session summary] {p} ({len(txt) / 1e6:.1f} MB)")
        return p
    except Exception as e:                                       # noqa: BLE001
        if log:
            log(f"  [session summary] {os.path.basename(str(ses))}: not written ({type(e).__name__}: {e})")
        return None


def main(argv=None):
    """bioscout plot session_summary SESSION [SESSION ...] [-j N] [--no-cache]   (folders holding session.yaml)"""
    from bioscout.plot import session_summary_v2 as _v2
    return _v2.main(argv)


def _main_v1(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(main.__doc__)
        return 0 if argv else 2
    bad = 0
    for a in argv:
        if not os.path.isfile(os.path.join(a, "session.yaml")):
            print(f"[session summary] no session.yaml in {a}")
            bad += 1
            continue
        bad += write(a, log=print) is None
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
