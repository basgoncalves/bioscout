"""<project>/summary_project.html -- every session of a project on one page (2026-12-01).

How well each model iteration fits, per participant and trial: the best iteration of each trial
(JCF vs the implant at the participant's instrumented joint, or the muscles' moment vs inverse
dynamics, or activation vs EMG) and the mean per participant. Each participant links to its own
session page (simulations/<subject>/<session>/summary.html).

The curves come from the sessions' summary caches (4_outputs/.session_summary_cache.json, as
written by ``bioscout plot session_summary``), so a build after the session pages is quick.

    bioscout plot project_summary <project folder> [--sessions H2R,H3L]
"""
from __future__ import annotations

import glob
import json
import os
import sys

from bioscout.plot.trial_summary import _inert, _read

SUMMARY = "summary_project.html"

#: trial-name task -> the project's task name (one name per task across sessions recorded in another language)
TASK_ALIASES = {"Treppab": "Stairsdown", "Treppauf": "Stairsup", "Walking": "Gehen", "Walk": "Gehen"}


def task_of(trial):
    """The task of a trial, from its name (Gehen_01 -> Gehen, Treppab_02 -> Stairsdown); None for static trials."""
    import re
    t = re.sub(r"_\d+$", "", str(trial))
    t = TASK_ALIASES.get(t, t)
    return None if t.lower() in ("static", "") else t


def session_tasks(ses):
    """{task: number of trials} of a session's session.yaml (every trial, run or not)."""
    import yaml
    try:
        with open(os.path.join(ses, "session.yaml"), encoding="utf-8") as fh:
            trials = (yaml.safe_load(fh) or {}).get("trials") or {}
    except Exception:                                            # noqa: BLE001
        return {}
    out = {}
    for t in trials:
        k = task_of(t)
        if k:
            out[k] = out.get(k, 0) + 1
    return out


def sessions_of(project):
    """simulations/<subject>/<session> folders that have a session.yaml, sorted."""
    return sorted(os.path.dirname(y) for y in glob.glob(os.path.join(project, "simulations", "*", "*", "session.yaml")))


def collect_project(project, log=None, only=None):
    from bioscout.plot.session_summary import collect_session
    project = os.path.abspath(str(project))
    out = {"title": os.path.basename(project), "sessions": []}
    meshes = {}          # iteration -> bone meshes, once: the first session's scaled model (other participants' bones drawn at its size)
    for ses in sessions_of(project):
        subj = os.path.basename(os.path.dirname(ses))
        if only and subj not in only:
            continue
        try:
            d = collect_session(ses, log=log)
        except Exception as e:                                   # noqa: BLE001
            if log:
                log(f"  [project summary] {subj}: skipped ({type(e).__name__}: {e})")
            continue
        tasks = session_tasks(ses)
        _eng = {i["name"]: (i.get("engine") or "opensim") for i in d["iterations"]}
        for tr in d["trials"]:
            tr["task"] = task_of(tr["trial"]) or tr.get("task")        # one task name per kind across the project
            # engine that ran this trial (2026-12-02): its timing.json if there is one, else the iteration's engine
            tr["engine"] = _eng.get(tr.get("it"), "opensim")
            try:
                import json as _json
                with open(os.path.join(ses, "3_iterations", str(tr.get("it")), str(tr["trial"]), "timing.json"), encoding="utf-8") as _f:
                    tr["engine"] = str(_json.load(_f).get("engine") or tr["engine"])
            except (OSError, ValueError, TypeError):
                pass
        if not d["trials"] and not tasks:
            continue
        for i in d["iterations"]:
            if i.get("meshz") and i["name"] not in meshes:
                meshes[i["name"]] = i["meshz"]
        joint = d.get("joint") or ("knee" if subj[:1].upper() == "K" else "hip")
        out["sessions"].append({"label": f"{subj}/{os.path.basename(ses)}", "path": ses,
                                "href": os.path.relpath(os.path.join(ses, "summary.html"), project).replace(os.sep, "/"),
                                "side": d["side"], "joint": joint, "tasks": tasks,
                                "iterations": [{k: i.get(k) for k in ("name", "label", "color", "engine", "actuators")} for i in d["iterations"]],
                                "trials": d["trials"]})
        if log:
            log(f"  [project summary] {subj}: {len(d['trials'])} runs")
    out["meshz"] = meshes
    try:                                                         # the "literature" overlay (plot/literature.py)
        from bioscout.plot.literature import payload as _lit
        out["literature"] = _lit()
    except Exception:                                            # noqa: BLE001
        out["literature"] = None
    return out


BOOT = r"""
const txt = (id) => document.getElementById(id).textContent.replace(/<#!\//g, "</");
const blob = (s) => URL.createObjectURL(new Blob([s], { type: "text/javascript" }));
try {
  const simfigs = blob(txt("js-simfigs"));
  const summary = blob(txt("js-summary").replace(/(["'])\.\/simfigs\.js\1/g, JSON.stringify(simfigs)));
  const session = blob(txt("js-session").replace(/(["'])\.\/summaryhtml\.js\1/g, JSON.stringify(summary)));
  await new Promise((ok, no) => { const s = document.createElement("script"); s.src = blob(txt("js-plotly")); s.onload = ok; s.onerror = no; document.head.appendChild(s); });
  const skin = blob(txt("js-skin").replace(/(["'])\.\/sessionhtml\.js\1/g, JSON.stringify(session)));   // the session summary's look
  const { projectPageV2 } = await import(skin);
  await projectPageV2(JSON.parse(txt("data")), document.body);
} catch (e) { document.body.innerHTML = `<p style="font:14px system-ui;padding:40px;color:#b00">project summary could not be built: ${e}</p>`; }
"""


def build(project, log=None, only=None):
    d = collect_project(project, log=log, only=only)
    for s in d["sessions"]:
        s.pop("path", None)
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            f"<title>{d['title'].replace('<', '')} -- project summary</title></head><body>"
            "<p style='font:14px system-ui;padding:40px;color:#888'>loading the project summary ...</p>\n"
            f"<script type=text/plain id=data>{_inert(json.dumps(d))}</script>\n"
            f"<script type=text/plain id=js-simfigs>{_inert(_read('simfigs.js'))}</script>\n"
            f"<script type=text/plain id=js-summary>{_inert(_read('summaryhtml.js'))}</script>\n"
            f"<script type=text/plain id=js-session>{_inert(_read('sessionhtml.js'))}</script>\n"
            f"<script type=text/plain id=js-skin>{_inert(_read('sessionskin_v2.js'))}</script>\n"
            f"<script type=text/plain id=js-plotly>{_inert(_read('plotly-2.35.2.min.js'))}</script>\n"
            f"<script type=module>{BOOT}</script></body></html>")


def write(project, log=None, only=None):
    try:
        p = os.path.join(os.path.abspath(str(project)), SUMMARY)
        txt = build(project, log=log, only=only)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            f.write(txt)
        os.replace(p + ".tmp", p)
        if log:
            log(f"  [project summary] {p} ({len(txt) / 1e6:.1f} MB)")
        return p
    except Exception as e:                                       # noqa: BLE001
        if log:
            log(f"  [project summary] not written ({type(e).__name__}: {e})")
        return None


def main(argv=None):
    """bioscout plot project_summary PROJECT [--sessions H2R,H3L]   (the folder holding simulations/)"""
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(main.__doc__)
        return 0 if argv else 2
    only = None
    if "--sessions" in argv:
        k = argv.index("--sessions"); only = set(argv[k + 1].split(",")); argv = argv[:k] + argv[k + 2:]
    bad = 0
    for a in argv:
        if not os.path.isdir(os.path.join(a, "simulations")):
            print(f"[project summary] no simulations/ in {a}")
            bad += 1
            continue
        bad += write(a, log=print, only=only) is None
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
