"""The bioscout command line: ten verbs instead of sixty-six flags.

    bioscout                 the verb list (the desktop GUI was removed in 3.1:
                             use BioScout Web, https://basgoncalves.github.io/bioscout-web/)
    bioscout help [VERB]     this, or one verb's detail
    bioscout init            start a project (folders, models, project.yaml)
    bioscout web             open BioScout Web in the browser (--local: a local checkout)
    bioscout settings        bioscout's settings (bioscout/settings.yaml); also -settings
    bioscout model           check / edit / compare / tune-ma / scale / tps / mri2msk
    bioscout simulate        run an OpenSim/CEINMS/Moco stage on a session
    bioscout session         new / export / classify / check-grf / ingest /
                             reset -- reads
                             the results `simulate` writes, so it comes after it
    bioscout plot            figures, summaries, Collings ranking
    bioscout utils           env / install / md2pdf / convert / qr_code / pylance

Why this module exists
----------------------
The flat parser had grown to 66 options. Nineteen of them were basketball shot
detection and fitness-tracker imports; of the remaining forty-seven, **twenty-five
existed only to modify another flag** — their help text literally began
``With --X:``. ``--top``, ``--side``, ``--metric`` and ``--skip`` mean nothing
without ``--collings``; ``--toc``, ``--bib`` and ``--keep-docx`` mean nothing
without ``--md2pdf``. A subcommand tree makes all twenty-five disappear from the
root help without deleting a single one: they live under the verb they belong to.

Two design rules, both load-bearing:

1. **This module imports nothing but the standard library.** ``bioscout -h`` used
   to run the conda env check and import ``utils.openSim`` before it could print
   a help screen. Help must be instant and must work in a broken environment —
   it is what you reach for when nothing else runs.
2. **The old flags still work.** They are hidden from help and print one line
   naming the new form. Two real projects drive bioscout by flag from shell
   scripts; breaking them to tidy a help screen is a bad trade. Drop the aliases
   one release after everything has migrated.

How a verb reaches the old code
-------------------------------
Most verbs are *translated*: the parsed subcommand is rewritten into the legacy
flag argv, and ``__main__.py`` proceeds exactly as before, reading it off the
module-global ``args`` the same way it always did. Verbs whose implementation
is already self-contained and dependency-light (``model check``, ``utils env``)
are dispatched directly and never load the scientific stack at all.
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional, Sequence, Tuple

__all__ = ["VERBS", "build_parser", "route", "main", "legacy_hint"]

#: Root verbs. ``__main__`` checks this before it builds the legacy parser.
VERBS = ("help", "init", "web", "settings", "model", "simulate", "session", "project",
         "plot", "results", "utils", "open", "update")

#: Subcommand -> the verb it lives under. These are the words people reach for
#: at the top level because that is where the old flags were (`bioscout --env`),
#: so a bare `bioscout env` should say where it went rather than "unknown".
NESTED = {
    "env": "utils env", "install": "utils install", "md2pdf": "utils md2pdf",
    "pylance": "utils pylance",
    "new": "session new", "edit": "session edit", "export": "session export",
    "classify": "session classify", "ingest": "session ingest",
    "check-grf": "session check-grf", "check_grf": "session check-grf",
    "reset": "session reset",
    "check": "model check", "compare": "model compare", "tune-ma": "model tune-ma",
    "scale": "model scale", "tps": "model tps", "project": "init --from-settings",
    "validate": "model validate", "joint-centres": "model joint-centres",
    "jc": "model jc", "measure": "model measure",
    "summary": "plot summary", "jcf": "plot jcf", "figures": "plot figures",
}

_EPILOG = """\
examples:
  bioscout simulate simulations/023/pre                        (scale if missing, IK/ID, MA, SO)
  bioscout simulate simulations/023/pre so --replace
  bioscout simulate simulations/023/pre rra --iteration gpk --trial Gehen_01
  bioscout simulate simulations/023/pre forward --iteration gpk --trial Gehen_01
  bioscout model check models --strict
  bioscout session new simulations/022/pre
  bioscout plot --list
  bioscout help session

every verb takes --help of its own:  bioscout model --help
"""


# --------------------------------------------------------------------------- #
# the tree
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bioscout", description="Biomechanical analysis: c3d to joint contact forces.",
        epilog=_EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="verb", metavar="VERB")

    # -- help ---------------------------------------------------------------- #
    h = sub.add_parser("help", help="show help for a verb")
    h.add_argument("topic", nargs="?", metavar="VERB")

    # -- update -------------------------------------------------------------- #
    sub.add_parser("update", add_help=False,
                   help="move/rename trial files to the current bioscout layout "
                        "(bioscout update [ROOT ...] [--dry-run] [-v])")

    # -- init ---------------------------------------------------------------- #
    i = sub.add_parser(
        "init", help="create a project: folders, models, templates, project.yaml",
        description="Creates the project skeleton (simulations/, models/, "
                    "setup_files/, logs/, results/) and a starter project.yaml. "
                    "With --from-settings it instead extracts project.yaml from "
                    "the project's EXISTING settings.py (the lab facts that differ "
                    "from bioscout's defaults) -- after a review run, that "
                    "settings.py can be deleted; see docs/IMPLEMENTATIONS.md §2.9.")
    i.add_argument("path", nargs="?", default=".", metavar="PROJECT_PATH")
    i.add_argument("--from-settings", action="store_true", dest="from_settings",
                   help="generate project.yaml from an existing settings.py "
                        "instead of scaffolding a new project")
    i.add_argument("--force", action="store_true",
                   help="with --from-settings: overwrite an existing project.yaml "
                        "(a .bak is kept). Without it: scaffold even when "
                        "models/, setup_files/ ... already exist and are not "
                        "empty (existing files are never overwritten)")

    # -- web / settings ------------------------------------------------------ #
    ed = sub.add_parser("edit", help="edit a text file (session.yaml, setup .xml ...) in a small window: Save / Save copy")
    ed.add_argument("path", help="the file to edit")
    ed.add_argument("--port", type=int, default=0, help="local port (default: any free one)")
    w = sub.add_parser("web", help="open BioScout Web (the app, in your browser)")
    w.add_argument("--local", nargs="?", const="", metavar="BIOSCOUT_WEB_DIR",
                   help="serve a local bioscout_web checkout instead of the hosted app "
                        "(default folder: BIOSCOUT_WEB_DIR, else C:/Git/bioscout_web)")
    w.add_argument("--port", type=int, default=8765, help="with --local (default 8765)")
    st = sub.add_parser("settings", help="this computer's bioscout settings "
                                          "(bioscout/settings.yaml): logs, terminal output, MA method ... "
                                          "`settings show`, `settings set NAME VALUE`, `settings get NAME`, `settings reset [NAME]`")
    st.add_argument("--show", action="store_true", help="print the values in effect")
    st.add_argument("--reset", action="store_true", help="rewrite the file with the defaults")

    # -- model --------------------------------------------------------------- #
    m = sub.add_parser("model", help="check, edit, compare and validate .osim models")
    ms = m.add_subparsers(dest="action", metavar="ACTION")

    mc = ms.add_parser("check", help="can every model still find its bone meshes?")
    mc.add_argument("path", nargs="*", metavar="FOLDER_OR_OSIM")
    mc.add_argument("--strict", action="store_true",
                    help="fail on anything not resolvable from the model's own folder")
    mc.add_argument("--search", action="append", metavar="DIR")
    mc.add_argument("--json", metavar="FILE")
    mc.add_argument("--project", metavar="PATH")
    mc.add_argument("-v", "--verbose", action="store_true")
    mc.add_argument("-q", "--quiet", action="store_true")

    me = ms.add_parser("edit", help="scale, set mass, change forces, moment arms, markers")
    me.add_argument("path", nargs="?", metavar="PROJECT_PATH")

    mp = ms.add_parser("compare", help="dimensions and segment masses across models")
    mp.add_argument("models", nargs="+", metavar="FOLDER_OR_OSIM")
    mp.add_argument("--scale-setups", nargs="+", metavar="LABEL=SETUP.xml",
                    help="ScaleTool setups, to report the scaling INTENT behind each")
    mp.add_argument("-o", "--out", metavar="FILE", help="write the tables to .xlsx/.csv")
    mp.add_argument("--figures", nargs="?", const=True, metavar="DIR")

    ma = ms.add_parser("tune-ma", help="adjust a muscle's moment arm, interactively")
    ma.add_argument("path", nargs="?", metavar="PROJECT_PATH")

    mv = ms.add_parser("validate", help="moment arms, fibre lengths, strength (+ hip ligaments if any) vs literature")
    mv.add_argument("-i", "--input", "--model", dest="model", required=True, metavar="OSIM",
                    help="the .osim model to validate (--model: old name)")
    mv.add_argument("-o", "--out", metavar="DIR",
                    help="output folder (default: validation/<model>/ next to the model)")
    mv.add_argument("--side", default="_r", choices=["_r", "_l"])

    ms.add_parser("mri2msk", help="personalised model from MRI bone segmentations (MRI2MSK: STAPLE, "
                                  "TPS warp, torsion, knee axis); `bioscout model mri2msk -h`",
                  add_help=False)
    mme = ms.add_parser("measure", help="measure bones from STLs, e.g. acetabular coverage",
                        add_help=False)
    mme.add_argument("measure_args", nargs=argparse.REMAINDER)

    mj = ms.add_parser("joint-centres", aliases=["jc"],
                       help="add Harrington hip / midpoint knee-ankle centres to a TRC")
    mj.add_argument("trc", metavar="TRC")
    mj.add_argument("-o", "--out", metavar="FILE")
    mj.add_argument("--alias", action="append", metavar="EXPECTED=ACTUAL",
                    help="marker this lab spells differently, e.g. "
                         "--alias LPSI=LSACR --alias RKNEL=RLFC. Without these "
                         "a lab using other names gets NO joint centres.")

    # `model scale` -- interactive, session-less; `session scale` is the
    # session.yaml-driven one.
    sc_ = ms.add_parser(
        "scale", help="scale a model by answering questions (interactive)",
        description="Needs no project and no settings.py: point it at a generic "
                    ".osim and a static .trc and it works out the rest, asking "
                    "only about what it cannot determine. Shows which "
                    "measurements it can build BEFORE running, and refuses when "
                    "the femurs or tibiae are not measured -- a near-empty "
                    "MeasurementSet scales every body by 1.0 and returns generic "
                    "geometry wearing the subject's mass, which no downstream "
                    "result can reveal.")
    sc_.add_argument("--setup", "--xml", "-xml", dest="setup", metavar="XML",
                     help="run an existing ScaleTool setup XML exactly as "
                          "written (e.g. the scale_setup.xml a previous run "
                          "left beside the model) and ask nothing. Reproduces "
                          "the DIMENSIONAL scaling; marker placement is a "
                          "separate pass, see `bioscout help model`.")
    sc_.add_argument("--model", metavar="OSIM", help="generic (unscaled) model")
    sc_.add_argument("--static", metavar="TRC", help="static-trial markers")
    sc_.add_argument("--markerset", metavar="XML",
                     help="marker set to put on the model (default: its own)")
    sc_.add_argument("--mass", type=float, metavar="KG",
                     help="subject mass; default is measured from the static "
                          "GRF when a grf.mot sits beside the .trc")
    sc_.add_argument("--grf", metavar="MOT",
                     help="static-trial grf.mot to weigh the subject from "
                          "(default: grf.mot beside the .trc)")
    sc_.add_argument("-o", "--out", metavar="OSIM", help="scaled model to write")
    sc_.add_argument("--alias", action="append", metavar="EXPECTED=ACTUAL",
                     help="marker this lab spells differently, e.g. "
                          "--alias LPSI=LSACR. Repeatable; skips the prompt.")
    sc_.add_argument("--no-placer", action="store_true",
                     help="skip marker placement (dimensional scaling only)")
    sc_.add_argument("--no-scaling", action="store_true",
                     help="place markers only, do not resize the model")
    sc_.add_argument("--dry-run", action="store_true",
                     help="decide everything and show the measurements; run nothing")
    sc_.add_argument("-y", "--yes", action="store_true",
                     help="do not prompt; fail rather than ask")

    mt = ms.add_parser("tps", help="build an MRI-personalised model (interactive)",
                       description="Warps a generic model onto MRI/3D-Slicer "
                                   "landmarks. What it produces IS a model, "
                                   "which is why it lives here rather than at "
                                   "the top level.")
    mt.add_argument("path", nargs="?", metavar="PROJECT_PATH")

    # -- simulate -------------------------------------------------------------- #
    # One form only (2026-12-01): `simulate SESSION [STAGE ...] [options]`. It has its own
    # parser (_simulate_parser) because stages and options may be mixed in any order, which
    # a sub-parser tree cannot read; route() hands it the whole tail. Listed here for `-h`.
    sub.add_parser("simulate", add_help=False,
                   help="run the pipeline, or the stages you name, on a session: "
                        "`simulate SESSION [STAGE ...] [--iteration A,B] [--trial T]`")

    # -- session ------------------------------------------------------------- #
    s = sub.add_parser("session",
                       help="create, export, classify, check-grf or reset a session")
    ss = s.add_subparsers(dest="action", metavar="ACTION")

    sn = ss.add_parser("new", help="scaffold session.yaml (opens a dialog)")
    sn.add_argument("path", nargs="?", metavar="SESSION_PATH",
                    help="session folder holding 1_c3dfiles/*.c3d")
    sn.add_argument("--from", dest="from_session", metavar="SESSION_PATH",
                    help="existing session.yaml to copy the lab constants from "
                         "(markerset, emg_map, ceinms)")
    sn.add_argument("--body-mass", type=float, metavar="KG")
    sn.add_argument("--no-gui", action="store_true",
                    help="do not open the dialog; take the values from these flags")

    sed_ = ss.add_parser("edit", help="edit an existing session.yaml in a form")
    sed_.add_argument("path", nargs="?", metavar="SESSION_PATH")
    sed_.add_argument("--no-gui", action="store_true",
                      help="do not open the editor (there is no flag equivalent yet)")

    se = ss.add_parser(
        "export", help="1_c3dfiles/*.c3d -> 2_experimental/<trial>/ (markers, GRF, EMG)",
        description="Reads each trial's .c3d from the session's 1_c3dfiles/ and "
                    "writes, per trial, into 2_experimental/<trial>/: "
                    "marker_experimental.trc, grf.mot + GRF.xml, emg.mot and the "
                    "filtered emg_filtered.mot. These are MODEL-INDEPENDENT "
                    "inputs shared by every iteration, which is why they live "
                    "beside the session and not inside 3_iterations/.")
    se.add_argument("path", metavar="SESSION_PATH")

    sc = ss.add_parser(
        "classify", help="what is each trial? (reads 2_experimental, writes a report)",
        description="Reads the markers and GRF already exported into "
                    "2_experimental/<trial>/ — so run `session export` first — "
                    "and works out what each trial IS (walking, running, squat, "
                    "jump, static...). Writes movement_detection.yaml + .png "
                    "into each trial's folder, plus movement_detection/"
                    "classification.csv (one row per trial), movement_detection/"
                    "trials_valid.csv (trial, valid true/false, reason) and "
                    "movement_detection/movement_detection.yaml (all trials "
                    "in one file). session.yaml is NEVER modified unless you "
                    "pass --write-yaml: disagreements are reported for you to "
                    "accept, not applied.")
    sc.add_argument("path", metavar="SESSION_PATH")
    sc.add_argument("--no-plots", action="store_true", help="skip the per-trial QC figures")
    sc.add_argument("--write-yaml", action="store_true",
                    help="also update session.yaml: trial types and time "
                         "ranges from the detection plus a `valid` tag per "
                         "trial (the old file is kept as "
                         "session.yaml.pre_detection); seeds one when the "
                         "session has none")

    sg = ss.add_parser(
        "check-grf", help="audit which foot each force plate is assigned to",
        description="Re-derives every trial's force-plate -> foot assignment "
                    "from the CURRENT grf.mot + marker TRC and reports where "
                    "the existing GRF.xml disagrees. GRF.xml is written once by "
                    "`session export` and never revisited, so it goes stale "
                    "whenever grf.mot is re-exported or the assignment logic is "
                    "fixed -- and a bilateral trial with both plates on one foot "
                    "gives that leg the whole body weight while the other gets "
                    "none, silently invalidating its ID / SO / JRA. Read-only "
                    "unless you pass --write.")
    sg.add_argument("path", nargs="?", default=".", metavar="PROJECT_OR_SESSION",
                    help="project root (default: the current folder)")
    sg.add_argument("--subject", default="*", help="limit to one subject, e.g. 009")
    sg.add_argument("--session", default="*", help="limit to one session, e.g. pre")
    sg.add_argument("--write", action="store_true",
                    help="regenerate the GRF.xml of every trial that changed")
    sg.add_argument("--csv", dest="csv_path", metavar="PATH",
                    help="where to write the audit table "
                         "(default: <project>/grf_xml_audit.csv)")

    si = ss.add_parser(
        "ingest", help="copy loose .c3d from a capture folder INTO a session",
        description="Takes a folder of raw captures straight off the rig "
                    "(Walk01.c3d, Squat02.c3d, ...) and files them into "
                    "simulations/<subject>/<session>/1_c3dfiles/, creating the "
                    "session folder if needed. This is the step BEFORE "
                    "`session export`: ingest puts the c3d where bioscout "
                    "looks for it, export turns it into trc/mot. Skip it if "
                    "you already copied the c3d in by hand.")
    si.add_argument("folder", metavar="C3D_FOLDER")
    si.add_argument("--subject", required=True)
    si.add_argument("--session", required=True)

    ssc = ss.add_parser(
        "scale", help="scale this session's model(s) from session.yaml",
        description="Builds the scaled model for one session, driven entirely "
                    "by its session.yaml: body_mass (the static GRF wins when "
                    "readable), static_trial, markerset, marker_aliases, and "
                    "each iteration's generic / so_model / linear_scaling / "
                    "marker_placer / mvic_factor. Nothing is typed on the "
                    "command line but WHICH session. Needs no settings.py and "
                    "no project root — just the session folder. `bioscout scale` "
                    "is the interactive, session-less equivalent.")
    ssc.add_argument("path", metavar="SESSION_PATH")
    ssc.add_argument("--iteration", metavar="NAME",
                     help="which model arm (default: every one on disk)")
    ssc.add_argument("--replace", action="store_true",
                     help="rebuild a model that already exists")

    sst = ss.add_parser(
        "stage", help="copy the captures session.yaml names into 1_c3dfiles/",
        description="bioscout reads a capture from <session>/1_c3dfiles/<trial>.c3d "
                    "and nowhere else -- `c3d_source:` in session.yaml is the "
                    "pointer for this copy, not a read path. Stages the trials, "
                    "the static trial, the CEINMS calibration trials and every "
                    "EMG-normalisation capture (the session MVC maximum spans "
                    "all of them). `session ingest` is the loose-folder version.")
    sst.add_argument("path", metavar="SESSION_PATH")
    sst.add_argument("--source", metavar="FOLDER", help="default: session.yaml's c3d_source")
    sst.add_argument("--apply", action="store_true", help="actually copy (default: report)")

    sw = ss.add_parser(
        "windows", help="per-trial time_range from the plates (or the movement detector)",
        description="Without a time_range, IK is solved over the WHOLE capture "
                    "-- of which the participant is in the volume for a second "
                    "or two -- and the session produces nothing. For a trial "
                    "that strikes a plate the window that matters is the stance "
                    "phase (--source grf, the default); for a lift or a squat "
                    "it is the movement detector (--source motion). Every "
                    "window is clipped to the span the markers support. "
                    "Existing windows are kept unless --force, and session.yaml "
                    "is edited as TEXT, so its comments survive.")
    sw.add_argument("path", metavar="SESSION_PATH")
    sw.add_argument("--source", default="grf", choices=["grf", "motion"])
    sw.add_argument("--pad", type=float, default=0.10, metavar="S")
    sw.add_argument("--grf-threshold", type=float, default=20.0, dest="grf_threshold",
                    metavar="N", help="newtons on a plate before it counts as loaded")
    sw.add_argument("--force", action="store_true", help="replace windows that exist")
    sw.add_argument("--trial", action="append", metavar="NAME",
                    help="only this trial (repeatable); default: every exported trial")
    sw.add_argument("--apply", action="store_true", help="write them (default: report)")

    ssd = ss.add_parser(
        "sides", help="which leg each trial loads -> `side:` in session.yaml",
        description="Read from GRF.xml's plate-to-foot assignment (worked out "
                    "at export from the CoP against the foot markers), "
                    "cross-checked against which plates actually carry load "
                    "inside the trial's window.")
    ssd.add_argument("path", metavar="SESSION_PATH")
    ssd.add_argument("--force", action="store_true", help="replace sides that exist")
    ssd.add_argument("--apply", action="store_true", help="write them (default: report)")

    sev = ss.add_parser("events", add_help=False,
                        help="list a trial's task events (hip drive, impact peak, "
                             "bottom of the squat ...) as events.yaml defines them")
    sev.add_argument("events_args", nargs=argparse.REMAINDER)

    sr = ss.add_parser("reset", help="strip trials back to inputs-only")
    sr.add_argument("--subject")
    sr.add_argument("--session")
    sr.add_argument("--trial")
    sr.add_argument("--dry-run", action="store_true", help="preview, touch nothing")
    sr.add_argument("--raw", action="store_true",
                    help="also prune inputs/ down to the raw c3d")

    # -- project ------------------------------------------------------------- #
    pr = sub.add_parser(
        "project", help="the project's own settings: edit, show, status",
        description="project.yaml holds the lab facts that differ from "
                    "bioscout's defaults (axes, EMG rig, muscle groups) and, "
                    "under `project:`, the facts about the project itself: the "
                    "roster, the session states, what a window or a batch "
                    "defaults to. `bioscout init` creates it.")
    prs = pr.add_subparsers(dest="action", metavar="ACTION")

    pre_ = prs.add_parser("edit", help="edit project.yaml in a form")
    pre_.add_argument("path", nargs="?", metavar="PROJECT_PATH")
    pre_.add_argument("--no-gui", action="store_true",
                      help="print the file instead of opening the editor")

    prsh = prs.add_parser("show", help="print project.yaml and where it was found")
    prsh.add_argument("path", nargs="?", metavar="PROJECT_PATH")

    prst = prs.add_parser(
        "status", help="what is on disk per session (runs nothing)")
    prst.add_argument("path", nargs="?", default=".", metavar="PROJECT_PATH")
    prst.add_argument("--subjects", metavar="IDS", help="comma-separated (default: the roster)")
    prst.add_argument("--sessions", metavar="NAMES", help="comma-separated, or 'all'")
    prst.add_argument("--iteration", metavar="NAME")
    prst.add_argument("-v", "--verbose", action="store_true", help="one row per trial")

    prre = prs.add_parser(
        "results", help="every time-varying result -> analysis-ready CSVs in <project>/results",
        description="One CSV per variable (EMG, joint angles/moments, muscle forces, "
                    "activations, lengths, moment arms, JCF ...), time-normalised per "
                    "cycle from movement_detection/cycles.csv. Opens in Excel, JASP, pandas.")
    from bioscout.results.export import add_arguments as _res_args
    _res_args(prre)

    # -- plot ---------------------------------------------------------------- #
    pl = sub.add_parser(
        "plot", help="figures from the results on disk",
        description="Anything that is not `summary`, `collings` or `kinematics` is taken as "
                    "figure keys, so `bioscout plot p01 s_all` and "
                    "`bioscout plot figures p01 s_all` are the same command.")
    pls = pl.add_subparsers(dest="action", metavar="ACTION")

    import argparse as _ap
    pjcc = pls.add_parser("jcf_coverage", add_help=False,
                          help="where a trial's contact forces land on the bones")
    pjcc.add_argument("jcf_coverage_args", nargs=_ap.REMAINDER)

    pjc = pls.add_parser("jcf", help="polar JCF direction/magnitude on the model's bones",
                         add_help=False)
    pjc.add_argument("jcf_args", nargs=_ap.REMAINDER)

    pk = pls.add_parser("kinematics", add_help=False,
                        help="joint angles + IK marker errors across a session's "
                             "iterations -> 4_outputs/kinematics")
    pk.add_argument("kinematics_args", nargs=_ap.REMAINDER)

    pms = pls.add_parser("model_summary", add_help=False,
                         help="manuscript-style figures comparing iterations "
                              "-> 4_outputs/<it1>_vs_<it2>")
    pms.add_argument("model_summary_args", nargs=_ap.REMAINDER)

    pts = pls.add_parser("trial_summary", add_help=False,
                         help="<trial>/summary.html for a trial folder (or every trial "
                              "under an iteration / session folder)")
    pts.add_argument("trial_summary_args", nargs=_ap.REMAINDER)

    pss = pls.add_parser("session_summary", add_help=False,
                         help="<session>/summary.html: every iteration x trial on one page "
                              "(overlay / mean +/- SD / difference)")
    pss.add_argument("session_summary_args", nargs=_ap.REMAINDER)

    pps = pls.add_parser("project_summary", add_help=False,
                         help="<project>/summary_project.html: every session, best iteration per trial")
    pps.add_argument("project_summary_args", nargs=_ap.REMAINDER)

    pss2 = pls.add_parser("session_summary_v2", add_help=False,
                          help="<session>/summary_v2.html: the session summary built faster "
                               "(same page; -j N processes, --no-cache)")
    pss2.add_argument("session_summary_v2_args", nargs=_ap.REMAINDER)

    pf = pls.add_parser("figures", help="draw catalogue figures by key (the default)")
    pf.add_argument("keys", nargs="*", metavar="KEY",
                    help="figure keys (p01, s_all, m_curves, mi_ma, ...) or a group name")
    pf.add_argument("--list", action="store_true", dest="list_figures",
                    help="print the catalogue and exit")
    pf.add_argument("--project", metavar="PATH")
    pf.add_argument("--session", metavar="PATH")
    pf.add_argument("--subject", metavar="ID")

    pm = pls.add_parser("summary", help="kinematics/kinetics summary figures")
    pm.add_argument("path", nargs="?", metavar="SETTINGS_OR_PROJECT")
    pm.add_argument("--overall", action="store_true",
                    help="only rebuild the overall plots in <project>/summary")
    pm.add_argument("--subject", metavar="ID")
    pm.add_argument("--trial", metavar="NAME")
    pm.add_argument("--project", metavar="PATH")

    pc = pls.add_parser("collings", help="Collings-style muscle ranking figure")
    pc.add_argument("path", nargs="?", metavar="SESSION_PATH")
    pc.add_argument("--skip", nargs="*", metavar="ITERATION",
                    help="iterations to leave out")
    pc.add_argument("--metric", metavar="PEAK|IMPULSE")
    pc.add_argument("--side", choices=["_r", "_l"])
    pc.add_argument("--top", type=int, metavar="N")
    pc.add_argument("-o", "--out", metavar="FILE")

    # -- utils --------------------------------------------------------------- #
    u = sub.add_parser("utils", help="environment, dependencies, docs, editor setup")
    us = u.add_subparsers(dest="action", metavar="ACTION")

    ue = us.add_parser("env", help="which conda env bioscout expects vs is running in")
    ue.add_argument("--create", action="store_true",
                    help="create the expected env and install into it")

    us.add_parser("install", help="install missing dependencies")

    um = us.add_parser("md2pdf", help="markdown -> PDF (no LaTeX needed)")
    um.add_argument("files", nargs="+", metavar="FILE.md")
    um.add_argument("--outdir", metavar="DIR")
    um.add_argument("--toc", action="store_true")
    um.add_argument("--bib", metavar="FILE.bib")
    um.add_argument("--keep-docx", action="store_true")

    uc = us.add_parser("convert", help="document conversions (docx_to_pdf)")
    ucs = uc.add_subparsers(dest="func", metavar="FUNC")
    ucd = ucs.add_parser("docx_to_pdf",
                         help="Word -> PDF keeping form fields fillable (needs LibreOffice)")
    ucd.add_argument("files", nargs="+", metavar="FILE.docx")
    ucd.add_argument("-o", "--outdir", metavar="DIR")
    ucd.add_argument("--no-forms", action="store_true", help="flat PDF, no fillable fields")

    uq = us.add_parser("qr_code", aliases=["qr"],
                       help="make a QR code for a link (prompts for link and save path)")
    uq.add_argument("link", nargs="?", metavar="URL")
    uq.add_argument("-o", "--out", metavar="FILE", help=".png / .svg / .pdf, or a folder")
    uq.add_argument("--scale", type=int, default=10, help="pixels per module (default 10)")

    up = us.add_parser("pylance", help="write .vscode/settings.json so 'import bioscout' resolves")
    up.add_argument("path", nargs="?", metavar="PROJECT_DIR")

    return p


# --------------------------------------------------------------------------- #
# legacy flags -> the verb that replaced them
# --------------------------------------------------------------------------- #
_LEGACY = {
    "--init": "bioscout init", "--gui": "bioscout web", "-g": "bioscout web",
    "--new-session": "bioscout session new", "--c3d-export": "bioscout session export",
    "--export-session": "bioscout session export",
    "--classifier": "bioscout session classify", "--classify": "bioscout session classify",
    "--ingest-c3d": "bioscout session ingest", "--reset": "bioscout session reset",
    "--model-edit": "bioscout model edit", "--model_edit": "bioscout model edit",
    "--edit": "bioscout model edit",
    "--compare-models": "bioscout model compare",
    "--compare_models": "bioscout model compare",
    "--change-moment-arms": "bioscout model tune-ma", "--ma": "bioscout model tune-ma",
    "--joint-centres": "bioscout model joint-centres",
    "--joint-centers": "bioscout model joint-centres", "--jc": "bioscout model joint-centres",
    "--tps": "bioscout model tps",
    "--summary": "bioscout plot summary", "--collings": "bioscout plot collings",
    "--env": "bioscout utils env", "--env-check": "bioscout utils env",
    "--env-create": "bioscout utils env --create", "--install": "bioscout utils install",
    "--md2pdf": "bioscout utils md2pdf", "--pylance-fix": "bioscout utils pylance",
    "--shots": "bioscout lab shots", "--load-report": "bioscout lab load-report",
    "--add_subject": "bioscout lab add-subject",
}


def legacy_hint(argv: Sequence[str]) -> Optional[str]:
    """One-line nudge for the first legacy flag in ``argv``, or None.

    Deliberately a hint and not a warning: these still work, and a script that
    prints a WARNING on every run trains people to ignore warnings.
    """
    for a in argv:
        new = _LEGACY.get(a.split("=")[0])
        if new:
            return f"[bioscout] `{a}` still works; the new form is `{new}`."
    return None


# --------------------------------------------------------------------------- #
# verb -> legacy argv
# --------------------------------------------------------------------------- #
def _flag(out: List[str], name: str, value, *, store_true: bool = False) -> None:
    """Append ``name`` (and its value) when the option was actually given."""
    if value in (None, False, "", []):
        return
    out.append(name)
    if not store_true:
        out.extend([str(v) for v in value] if isinstance(value, list) else [str(value)])


def _to_legacy(ns: argparse.Namespace) -> List[str]:      # noqa: C901 — a flat lookup table
    v, a = ns.verb, getattr(ns, "action", None)
    out: List[str] = []

    if v == "init":
        return ["--init", ns.path] + (["--init-force"] if getattr(ns, "force", False) else [])

    if v == "session":
        if a == "scale":
            out = ["--scale-session", ns.path]
            _flag(out, "--iteration", ns.iteration)
            _flag(out, "--replace", ns.replace, store_true=True)
            return out
        if a == "new":
            out = ["--new-session", ns.path or "."]
            _flag(out, "--from-session", ns.from_session)
            _flag(out, "--body-mass", ns.body_mass)
            return out
        if a == "edit":
            print("[session edit] needs a display — there is no flag equivalent. "
                  "Edit simulations/<subject>/<session>/session.yaml directly, or "
                  "use the GUI's File Editor tab.")
            return []
        if a == "export":
            return ["--c3d-export", ns.path]
        if a == "classify":
            out = ["--classifier", ns.path]
            _flag(out, "--no-plots", ns.no_plots, store_true=True)
            _flag(out, "--write-session-yaml", ns.write_yaml, store_true=True)
            return out
        if a == "ingest":
            return ["--ingest-c3d", ns.folder, "--subject", ns.subject,
                    "--session", ns.session]
        if a == "reset":
            out = ["--reset"]
            _flag(out, "--subject", ns.subject)
            _flag(out, "--session", ns.session)
            _flag(out, "--trial", ns.trial)
            _flag(out, "--reset-dry-run", ns.dry_run, store_true=True)
            _flag(out, "--reset-raw", ns.raw, store_true=True)
            return out

    if v == "model":
        if a == "edit":
            return ["--model-edit"] + ([ns.path] if ns.path else [])
        if a == "tune-ma":
            return ["--change-moment-arms"] + ([ns.path] if ns.path else [])
        if a == "compare":
            out = ["--compare-models"] + list(ns.models)
            _flag(out, "--scale-setups", ns.scale_setups)
            _flag(out, "-o", ns.out)
            if ns.figures is True:
                out.append("--figures")
            elif ns.figures:
                out += ["--figures", str(ns.figures)]
            return out
        if a == "tps":
            return ["--tps"] + ([ns.path] if ns.path else [])
        if a in ("joint-centres", "jc"):
            out = ["--joint-centres", ns.trc]
            _flag(out, "-o", ns.out)
            for a_ in (getattr(ns, "alias", None) or []):
                out += ["--alias", a_]
            return out

    if v == "model" and a == "scale":
        if ns.setup:
            out = ["--scale-setup", ns.setup]
            _flag(out, "--mass", ns.mass)
            return out
        out = ["--scale-model"]
        _flag(out, "--scale-generic", ns.model)
        _flag(out, "--static", ns.static)
        _flag(out, "--markerset", ns.markerset)
        _flag(out, "--mass", ns.mass)
        _flag(out, "--grf", ns.grf)
        _flag(out, "-o", ns.out)
        for a_ in (ns.alias or []):
            out += ["--alias", a_]
        _flag(out, "--no-placer", ns.no_placer, store_true=True)
        _flag(out, "--no-scaling", ns.no_scaling, store_true=True)
        _flag(out, "--dry-run", ns.dry_run, store_true=True)
        _flag(out, "-y", ns.yes, store_true=True)
        return out



    if v == "plot":
        if a == "summary":
            out = ["--summary"] + ([ns.path] if ns.path else [])
            _flag(out, "-overall", ns.overall, store_true=True)
            _flag(out, "-s", ns.subject)
            _flag(out, "-t", ns.trial)
            _flag(out, "-p", ns.project)
            return out
        if a == "collings":
            out = ["--collings"] + ([ns.path] if ns.path else [])
            _flag(out, "--skip", ns.skip)
            _flag(out, "--metric", ns.metric)
            _flag(out, "--side", ns.side)
            _flag(out, "--top", ns.top)
            _flag(out, "-o", ns.out)
            return out

    if v == "utils":
        if a == "install":
            return ["--install"]
        if a == "md2pdf":
            out = ["--md2pdf"] + list(ns.files)
            _flag(out, "--outdir", ns.outdir)
            _flag(out, "--toc", ns.toc, store_true=True)
            _flag(out, "--bib", ns.bib)
            _flag(out, "--keep-docx", ns.keep_docx, store_true=True)
            return out
        if a == "pylance":
            return ["--pylance-fix"] + ([ns.path] if ns.path else [])

    if v == "lab":
        if a == "shots":
            out = ["--shots", ns.video,
                   "--shooting-hand", ns.shooting_hand,
                   "--hoop-side", ns.hoop_side,
                   "--min-gap", str(ns.min_gap), "--n-points", str(ns.n_points)]
            _flag(out, "--poses", ns.poses)
            _flag(out, "--fps", ns.fps)
            _flag(out, "--yolo-model", ns.yolo_model)
            _flag(out, "--hoop", ns.hoop)
            return out
        if a == "load-report":
            out = ["--load-report", ns.inputs or "."]
            _flag(out, "--load-out", ns.out)
            _flag(out, "--hr-max", ns.hr_max)
            _flag(out, "--hr-rest", ns.hr_rest)
            _flag(out, "--age", ns.age)
            out += ["--sex", ns.sex]
            _flag(out, "--zepp-pull", ns.zepp_pull, store_true=True)
            _flag(out, "--strava-pull", ns.strava_pull, store_true=True)
            _flag(out, "--creds", ns.creds)
            return out
        if a == "add-subject":
            return ["--add_subject"] + ([ns.path] if ns.path else [])

    return out


# --------------------------------------------------------------------------- #
# verbs that need nothing heavy
# --------------------------------------------------------------------------- #
GUI_MOVED = ("The bioscout desktop GUI was removed in 3.1. For an interface use BioScout Web "
             "(https://basgoncalves.github.io/bioscout-web/) -- it opens the same project folders (project.yaml, session.yaml) "
             "in the browser. `bioscout help` lists the command-line verbs.")


WEB_URL = "https://basgoncalves.github.io/bioscout-web/"


def _web(ns):
    """`bioscout web`: open BioScout Web in the browser (hosted), or with --local serve a
    bioscout_web checkout on http://localhost:<port>/ and open that."""
    import webbrowser
    if getattr(ns, "local", None) is None:
        print(f"[bioscout] opening BioScout Web: {WEB_URL}")
        webbrowser.open(WEB_URL)
        return 0
    import functools
    import http.server
    d = ns.local or os.environ.get("BIOSCOUT_WEB_DIR") or "C:/Git/bioscout_web"
    if not os.path.isfile(os.path.join(d, "index.html")):
        print(f"[bioscout] no index.html in {d} -- pass the bioscout_web folder: bioscout web --local PATH")
        return 1
    url = f"http://localhost:{ns.port}/"
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=d)
    with http.server.ThreadingHTTPServer(("127.0.0.1", ns.port), handler) as srv:
        print(f"[bioscout] serving {d} at {url}  (Ctrl+C stops it)")
        webbrowser.open(url)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def _project_yaml_path(path=None):
    """The project.yaml to show/edit: a file, a project folder, or the nearest one
    above the current folder. Returns a Path that may not exist yet."""
    from pathlib import Path
    from bioscout.project_config import find_project_yaml
    if path:
        p = Path(path)
        if p.is_file() or p.suffix.lower() in (".yaml", ".yml"):
            return p
        if (p / "project.yaml").is_file():
            return p / "project.yaml"
        found = find_project_yaml(str(p))
        return Path(found) if found else p / "project.yaml"
    found = find_project_yaml()
    return Path(found) if found else Path.cwd() / "project.yaml"


def _direct(ns: argparse.Namespace) -> Optional[int]:
    """Run a verb here and return its exit code, or None to fall through.

    Only for implementations that are already self-contained: running them here
    means the scientific stack is never imported, so they work on a machine where
    the environment is half-built — which is exactly when you need them.
    """
    v, a = ns.verb, getattr(ns, "action", None)

    if v == "session" and a == "check-grf":
        # Self-contained: one module, its own report. Needs opensim only through
        # assign_grfs_to_feet, which is the thing being audited.
        from bioscout.session.grf_check import check_session
        _root = ns.path or "."
        _csv = ns.csv_path or os.path.join(_root, "grf_xml_audit.csv")
        _rows, _chg, _sus = check_session(root=_root, subject=ns.subject,
                                          session=ns.session, write=ns.write,
                                          csv_path=_csv)
        # Non-zero when something is actually wrong, so it is usable in a check
        # script: suspect trials are the real failure, a pending change is not.
        return 1 if _sus else 0

    if v == "init" and getattr(ns, "from_settings", False):
        # Imports the project's settings.py, which needs the full stack — but
        # the extraction itself is one call and prints its own verdict.
        from bioscout.project_config import init_project_yaml
        return init_project_yaml(ns.path, force=ns.force)

    if v == "utils" and a == "convert":
        if getattr(ns, "func", None) != "docx_to_pdf":
            print("usage: bioscout utils convert docx_to_pdf FILE.docx [-o DIR] [--no-forms]")
            return 2
        from bioscout.utils.convert import run_docx_to_pdf
        return run_docx_to_pdf(ns.files, ns.outdir, form_fields=not ns.no_forms)

    if v == "utils" and a in ("qr_code", "qr"):
        from bioscout.devtools.qrgen import make_qr
        return make_qr(ns.link, ns.out, scale=ns.scale)

    if v == "utils" and a == "env":
        from bioscout.devtools.envcheck import ensure
        st = ensure(create=bool(ns.create))
        return 0 if (st["match"] or st["env_exists"]) else 1

    if v == "edit":
        from bioscout.edit import edit
        return edit(ns.path, port=ns.port)

    if v == "web":
        return _web(ns)

    if v == "session" and a in ("stage", "windows", "sides"):
        if a == "stage":
            from bioscout.session.stage import stage_c3d
            stage_c3d(ns.path, source=ns.source, apply=ns.apply)
            return 0
        from bioscout.session import windows as _w
        if a == "windows":
            _w.set_time_ranges(ns.path, trials=ns.trial, source=ns.source,
                               pad=ns.pad, threshold=ns.grf_threshold,
                               force=ns.force, apply=ns.apply)
        else:
            _w.set_sides(ns.path, force=ns.force, apply=ns.apply)
        return 0

    if v == "project":
        resolve_path = _project_yaml_path
        if a == "status":
            from bioscout.core.status import table
            out = table(ns.path, ns.subjects, ns.sessions, ns.iteration, ns.verbose)
            for part in (out if isinstance(out, tuple) else (out,)):
                try:
                    print(part.to_string())
                except AttributeError:
                    for row in part:
                        print(row)
            return 0
        if a == "results":
            from bioscout.results.export import run as _results
            return _results(ns)
        ypath = resolve_path(getattr(ns, "path", None))
        if a == "show" or (a == "edit" and getattr(ns, "no_gui", False)):
            if not ypath.is_file():
                print(f"no project.yaml at {ypath} -- `bioscout init` creates one")
                return 1
            print(f"# {ypath}")
            print(ypath.read_text(encoding="utf-8", errors="replace"))
            return 0
        if a == "edit":
            # no desktop editor any more: show the file and where to edit it
            print(f"# {ypath}  (edit it in a text editor, or in BioScout Web: Project settings)")
            print(ypath.read_text(encoding="utf-8", errors="replace")
                  if ypath.is_file() else "(no project.yaml yet)")
            return 0

    if v == "plot" and a == "figures":
        from bioscout.plot.figures import main as _figures
        argv = list(ns.keys)
        if ns.list_figures:
            argv.append("--list")
        for name, val in (("--project", ns.project), ("--session", ns.session),
                          ("--subject", ns.subject)):
            if val:
                argv += [name, val]
        return _figures(argv) or 0

    return None


def _simulate_stage(a, ns) -> int:
    """Run ONE stage `a` of `simulate` on ns.path (ns: the parsed simulate options)."""
    # Direct dispatch straight to Iteration.run() via the Session it
    # belongs to -- no legacy flag translation exists for this (there is
    # no old flat-flag equivalent of a single simulate stage). Session()
    # raises a clear FileNotFoundError when session.yaml is missing rather
    # than silently doing nothing, which is exactly what a run command
    # should do on a bad path.
    from bioscout.session.recording import Session
    try:
        s = Session(ns.path)
    except FileNotFoundError as e:
        print(f"[simulate] {e}", file=sys.stderr)
        return 1
    iterations = ([i.strip() for i in ns.iteration.split(",") if i.strip()]
                  if ns.iteration else None)
    trials = [t.strip() for t in ns.trial.split(",")] if ns.trial else None
    if iterations:
        _known = set(s.iterations) | set((s._cfg.get("iterations") or {}))
        _bad = [i for i in iterations if i not in _known]
        if _bad:
            print(f"[simulate {a}] no iteration(s) {_bad} in {ns.path} -- have "
                  f"{', '.join(sorted(_known))}", file=sys.stderr)
            return 1
    if a == "contrib":
        # JCF contributions alone (2026-12-02), e.g. after `bioscout settings set contributions_engine ...` or a
        # change of the contribution code: every trial that has muscle forces gets its contributions/<solver>.sto
        # again. Existing ones are kept unless --replace, like every other stage. Iterations / trials that were
        # never simulated are skipped without a word (no scaled-model preflight: nothing is solved here).
        import re as _re
        import time
        _is = _re.compile(r"^(so|ceinms|cmc|mew(_[A-Za-z0-9]+)?)\.sto$")
        _it_root = os.path.join(os.path.abspath(ns.path), "3_iterations")
        done, kept, failed = 0, 0, []
        for it in (iterations or s.iterations):
            _dir = os.path.join(_it_root, it)
            if not os.path.isdir(_dir):
                continue
            itr = None
            for tn in (trials or sorted(os.listdir(_dir))):
                _td = os.path.join(_dir, tn)
                _cd = os.path.join(_td, "joint_contact_forces", "contributions")
                have = sorted(x[:-4] for x in os.listdir(_cd) if _is.match(x)) if os.path.isdir(_cd) else []
                # every solver that has muscle forces, whether or not its contributions exist yet (3.3.16: before,
                # a trial with contributions/so.sto counted as done and its missing ceinms.sto was never made)
                if os.path.isfile(os.path.join(_td, "muscle_forces", "so", "StaticOptimization_force.sto")) and "so" not in have:
                    have.append("so")
                if os.path.isfile(os.path.join(_td, "joint_contact_forces", "jra_ceinms.sto")) and "ceinms" not in have:
                    have.append("ceinms")
                if not have:
                    continue
                if have and not ns.replace and all(os.path.isfile(os.path.join(_cd, f"{k}.sto")) for k in have):
                    kept += 1
                    continue
                try:
                    itr = itr or s.iteration(it)
                    t = itr.trial(tn)
                    for k in have:
                        if not ns.replace and os.path.isfile(os.path.join(_cd, f"{k}.sto")):
                            continue                         # 3.3.18: only the missing solver(s); before, SO was redone too
                        _f, _t0 = os.path.join(_cd, f"{k}.sto"), time.time()
                        out = t.run_jra_contributions(forces_type=k, replace=True)
                        if k not in (out or {}) or not os.path.isfile(_f) or os.path.getmtime(_f) < _t0 - 2:
                            raise RuntimeError(f"contributions/{k}.sto was not rewritten (see the [Error] line above)")
                    done += 1
                except Exception as e:                       # noqa: BLE001
                    failed.append(f"{it}/{tn}")
                    print(f"[simulate contrib] {it} {tn}: FAILED -- {type(e).__name__}: {e}", file=sys.stderr)
        print(f"[simulate contrib] {s.name}: {done} trial x iteration redone, {kept} kept (--replace redoes them)"
              + (f", FAILED: {', '.join(failed)}" if failed else ""))
        return 1 if failed else 0
    # -- preflight: every stage after `scale` needs the iteration's scaled model.
    # Say so ONCE and stop, instead of running each stage into "model not found".
    if a not in ("scale", "emg"):
        _missing = []
        for it in (iterations or s.iterations):
            try:
                _ms = s.iteration(it).model_scaled
            except Exception:                                # noqa: BLE001
                _ms = None
            if _ms and not os.path.exists(_ms):
                _missing.append((it, _ms))
        if _missing:
            for it, _ms in _missing:
                print(f"[simulate {a}] {it}: no scaled model ({_ms})\n"
                      f"    -> run first: bioscout simulate {ns.path} scale --iteration {it}",
                      file=sys.stderr)
            return 1
    if a == "scale":
        bad = 0
        for it in (iterations or s.iterations):
            try:
                _itr = s.iteration(it)
                _tgt = getattr(_itr, "model_scaled", None)
                _kept = bool(_tgt) and os.path.exists(_tgt) and not ns.replace
                _out = _itr.scale_model(replace=bool(ns.replace))
                # the skip verdict is logged inside scale_model's step log; say it here too
                print(f"[simulate scale] {it}: " + (f"kept existing {_out or _tgt} (rebuild: scale --replace)"
                                                   if _kept else f"ok -> {_out or _tgt}"))
            except Exception as e:                           # noqa: BLE001
                bad += 1
                print(f"[simulate scale] {it}: FAILED -- {type(e).__name__}: {e}",
                      file=sys.stderr)
        return 1 if bad else 0
    if a == "emg":
        # session-wide: the [0, 1] reference spans every trial of the session,
        # so it is one call whatever --iteration/--trial say
        it = (iterations or s.iterations)[0]
        s.iteration(it).run_emg_normalise(replace=bool(ns.replace))
        print(f"[simulate emg] {s.name}: normalised across all trials")
        return 0
    if a == "febio":
        from bioscout.simulate.febio.stage import run as _febio
        return _febio(s, iterations=iterations, trials=trials, replace=bool(ns.replace),
                      instants=[x.strip() for x in ns.instants.split(",")] if ns.instants else None,
                      bones=bool(getattr(ns, "bones", False)))
    if a == "figures":
        made, failed = 0, []
        for it in (iterations or s.iterations)[:1]:      # inputs are per trial, not per model
            itr = s.iteration(it)
            for name in (trials or [t for t, m in (s._cfg.get("trials") or {}).items()
                                    if str((m or {}).get("type", "")).lower() != "static"]):
                tr = itr.trial(name)
                for what, fn in (("grf_events", tr.plot_grf_events),
                                 ("emg_processing", tr.plot_emg_processing)):
                    try:
                        fn()
                        made += 1
                    except Exception as e:                   # noqa: BLE001
                        failed.append(f"{name}/{what}: {type(e).__name__}: {e}")
        print(f"[simulate figures] {made} written" + (f", {len(failed)} failed" if failed else ""))
        for f in failed[:8]:
            print(f"    {f}")
        return 0
    stage_kwarg = {"exbiomec": "do_exbiomec", "ma": "do_muscle_analysis",
                   "so": "do_so", "rra": "do_rra", "cmc": "do_cmc", "forward": "do_forward", "mew": "do_mew", "ceinms": "do_ceinms"}[a]
    if a == "ceinms":
        pass   # os is module-level (a local import here made os unbound in the scale branch)
        results = {}
        for it in (iterations or s.iterations):
            itr = s.iteration(it)
            cal = bool(ns.calibrate) or not os.path.exists(os.path.join(
                itr.path, "ceinms_calibration", "subjectCalibrated.xml"))
            results.update(s.run(iterations=[it], trials=trials, calibrate=cal,
                                 replace=bool(ns.replace), do_ceinms=True))
    else:
        _extra = ({"cmc_duration": ns.duration}
                  if a == "cmc" and getattr(ns, "duration", None) else {})
        if a == "mew" and getattr(ns, "out_name", None):
            print("[simulate mew] --out-name is gone: one mew per iteration, the results are always in muscle_forces/mew "
                  "(another cost function = another iteration, or mew --sensitivity)", file=sys.stderr)
            return 2
        if a == "mew":
            _mo = {"titin": bool(ns.titin), "jcf_weight": ns.jcf_weight,
                   "out_name": ns.out_name, "tier": getattr(ns, "tier", None),
                   "smoothing": getattr(ns, "smoothing", None)}
            _extra["mew_opts"] = {k: v for k, v in _mo.items() if v not in (None, False)}
            if getattr(ns, "setup", None):                   # setup_mew.xml first, the flags below win over it
                from bioscout.simulate.mew.setup_xml import read_setup as _rs
                _extra["mew_opts"] = {**_rs(ns.setup), **_extra["mew_opts"]}      # weights, effort, passive, max_reserve
            if getattr(ns, "smoothing", None) is not None:      # 0 is a real value (the filter above drops it)
                _extra["mew_opts"]["smoothing"] = float(ns.smoothing)
            if getattr(ns, "emg_weight", None) is not None:
                _extra["mew_opts"]["emg_weight"] = float(ns.emg_weight)
            if getattr(ns, "max_reserve", None):
                _extra["mew_opts"]["max_reserve"] = float(ns.max_reserve)
            if getattr(ns, "no_passive", False):
                _extra["mew_opts"]["passive"] = False
            if getattr(ns, "sensitivity", None):             # the setup's <sensitivity> runs, N at a time
                _extra["mew_opts"]["sensitivity"] = {"jobs": int(ns.sensitivity), "setup": getattr(ns, "setup", None)}
            if getattr(ns, "effort", None):
                _extra["mew_opts"]["effort"] = ns.effort
        results = s.run(iterations=iterations, trials=trials,
                        replace=bool(ns.replace), **{stage_kwarg: True}, **_extra)
        if a == "so" and getattr(ns, "sensitivity", None):
            # the iteration's session.yaml `so: {sensitivity: <xml>}` (or --setup): OpenSim SO + JointReaction per
            # combination into muscle_forces/so/sensitivity/ (simulate/so_sensitivity.py)
            from bioscout.simulate.so_sensitivity import run_so_sensitivity as _sosens
            _scfg = getattr(s, "_cfg", None) or {}
            _cfg_its = _scfg.get("iterations") or {}
            for _itn in (iterations or s.iterations):
                _itr = s.iteration(_itn)
                _proj = os.path.abspath(os.path.join(_itr.path, os.pardir, os.pardir, os.pardir, os.pardir, os.pardir))
                _f = getattr(ns, "setup", None) or ((_cfg_its.get(_itn) or {}).get("so") or {}).get("sensitivity")
                if not _f:
                    print(f"[simulate so] {_itn}: --sensitivity needs `so: {{sensitivity: <file>}}` in session.yaml or --setup", file=sys.stderr)
                    return 2
                if not os.path.isabs(str(_f)):
                    _f = os.path.join(_proj, str(_scfg.get("setup_dir") or "setupFiles"), str(_f))
                for _tn in (trials or [t for t, m in (_scfg.get("trials") or {}).items()
                                       if str((m or {}).get("type", "")).lower() != "static"]):
                    _sosens(_itr.trial(_tn), _f, jobs=int(ns.sensitivity), replace=bool(ns.replace),
                            body_mass=_itr.trial_config(_tn).get("body_mass"))
    # one line per iteration: what ran, what was skipped, ok or not --
    # the raw dict repeated every stage's empty lists and the report twice
    for _it, _r in (results or {}).items():
        if not isinstance(_r, dict):
            print(f"[simulate {a}] {_it}: {_r}")
            continue
        _done = {k: v for k, v in _r.items()
                 if isinstance(v, list) and v and k not in ("skipped",)}
        _bits = [f"{k}: {', '.join(map(str, v))}" for k, v in _done.items()]
        if _r.get("skipped"):
            _bits.append(f"skipped: {', '.join(map(str, _r['skipped']))}")
        _miss = (_r.get("report") or {}).get("missing") or []
        if _miss:
            _bits.append(f"MISSING: {', '.join(map(str, _miss))}")
        from bioscout.utils.shared import log_compact as _lc
        if _r.get("ok") and _lc():
            continue                          # compact log: the step lines already say ok
        print(f"[simulate {a}] {_it}: {'; '.join(_bits) or 'nothing to do'}"
              f"  -> {'ok' if _r.get('ok') else 'NOT OK'}")
    # non-zero when any iteration is not ok, so a chain (`simulate S exbiomec ma so`) stops here
    return 0 if all((not isinstance(_r, dict)) or _r.get("ok", True)
                    for _r in (results or {}).values()) else 1



def _open_file(paths) -> int:
    import glob, re, subprocess
    if not paths:
        print("usage: bioscout open PATH [PATH ...]", file=sys.stderr)
        return 1
    rc = 0
    for p in paths:
        m = re.match(r"^/([a-zA-Z])/(.*)", p)                 # Git-Bash /c/... spelling
        if m and os.name == "nt":
            p = f"{m.group(1).upper()}:/{m.group(2)}"
        p = os.path.abspath(p)
        if not os.path.exists(p):
            print(f"[open] not found: {p}", file=sys.stderr)
            rc = 1
            continue
        exe = None
        if p.lower().endswith((".xplt", ".feb", ".fs2", ".fsm")):
            hits = sorted(glob.glob(r"C:/Program Files/FEBio*/bin/FEBioStudio*.exe")) + \
                sorted(glob.glob("/Applications/FEBioStudio*.app/Contents/MacOS/FEBioStudio*"))
            exe = hits[-1] if hits else None
        print(f"[open] {p}" + (f"  ({os.path.basename(exe)})" if exe else ""))
        if exe:
            subprocess.Popen([exe, p])
        elif os.name == "nt":
            os.startfile(p)                                      # noqa: S606
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p])
    return rc


# --------------------------------------------------------------------------- #
# entry
# --------------------------------------------------------------------------- #
#: stage -> one-line help, in pipeline order
SIM_STAGES = {
    "scale": "build each iteration's scaled model (existing ones kept unless --replace)",
    "emg": "session-wide EMG normalisation (once per session)",
    "exbiomec": "inverse kinematics -> inverse dynamics",
    "ma": "muscle analysis",
    "so": "static optimisation -> muscle moments -> joint reaction",
    "contrib": "muscle contributions to the joint contact force only, for the solvers a trial already has (SO, CEINMS, mew, CMC); nothing upstream is rerun",
    "ceinms": "calibrate + execute CEINMS -> joint reaction",
    "mew": "mew (Python muscle solver) -> joint reaction",
    "moco": "OpenSim Moco muscle redundancy on every picked trial",
    "rra": "residual reduction algorithm",
    "cmc": "computed muscle control -> joint reaction",
    "forward": "CMC tracking -> open-loop forward simulation",
    "febio": "FEBio knee contact at stance instants",
    "figures": "per-trial QC figures (grf_events.png, emg_processing.png)",
}
_SIM_STAGES = tuple(SIM_STAGES)
#: what `simulate SESSION` runs when no stage is named (scale only builds missing models)
SIM_DEFAULT = ("scale", "exbiomec", "ma", "so")
#: option (argparse dest) -> the stage it belongs to; given without that stage = an error
_SIM_ONLY = {"calibrate": "ceinms", "duration": "cmc", "instants": "febio", "bones": "febio",
             "side": "moco", "mesh": "moco", "titin": "mew", "jcf_weight": "mew", "tier": "mew",
             "smoothing": "mew", "no_passive": "mew", "max_reserve": "mew", "emg_weight": "mew", "effort": "mew", "setup": "mew", "sensitivity": "mew",
             "out_name": "mew"}


def _simulate_parser() -> argparse.ArgumentParser:
    """The ONE parser of `bioscout simulate` (every option is declared here and nowhere else)."""
    p = argparse.ArgumentParser(
        prog="bioscout simulate", formatter_class=argparse.RawDescriptionHelpFormatter,
        usage="bioscout simulate SESSION [STAGE ...] [options]",
        description="Run the pipeline on one session (the folder holding session.yaml).\n"
                    "No STAGE: " + " -> ".join(SIM_DEFAULT) + " (scale only where the scaled model is\n"
                    "missing), then the summary pages. Every iteration and every non-static trial\n"
                    "unless --iteration / --trial narrow it. Results already on disk are kept\n"
                    "unless --replace.\n\nstages (run in the order given):\n"
                    + "\n".join(f"  {k:<9} {v}" for k, v in SIM_STAGES.items()),
        epilog="examples:\n"
               "  bioscout simulate $S                                    everything that is missing\n"
               "  bioscout simulate $S so --iteration gpk_v4_020c --replace\n"
               "  bioscout simulate $S ma so --iteration catelli_v4,catelli_v4_pyosim --trial Gehen_01\n"
               "  bioscout simulate $S --iteration 'gpk_v4_02*'           wildcards work\n"
               "  bioscout simulate moco check | run TRIAL                Moco's own commands\n"
               "  bioscout simulate run-tool SETUP.xml [--engine pyosim]  an OpenSim setup file, no session")
    p.add_argument("words", nargs="*", metavar="SESSION [STAGE ...]")
    p.add_argument("--iteration", "--iterations", metavar="A,B",
                   help="iteration(s), comma-separated, * and ? allowed (default: all)")
    p.add_argument("--trial", "--trials", metavar="T1,T2",
                   help="trial(s), comma-separated, * and ? allowed (default: every non-static trial)")
    p.add_argument("--replace", action="store_true", help="recompute results that already exist")
    p.add_argument("--rescale", action="store_true",
                   help="no STAGE given: also rebuild scaled models that exist (default: only missing ones)")
    p.add_argument("--dry-run", action="store_true", help="print what would run and stop")
    p.add_argument("--by", choices=["stage", "iteration"], default=None,
                   help="stage (default): each stage for every iteration, then the next stage; "
                        "iteration: one iteration through all stages, then the next (setting run_order)")
    g = p.add_argument_group("ceinms")
    g.add_argument("--calibrate", action="store_true",
                   help="(re)calibrate first (default: only when there is no calibration yet)")
    g = p.add_argument_group("cmc")
    g.add_argument("--duration", type=float, metavar="S", help="only the first S seconds of the window")
    g = p.add_argument_group("febio")
    g.add_argument("--instants", metavar="A,B",
                   help="only these instants (heel_strike,peak1,midstance,peak2,toe_off)")
    g.add_argument("--bones", action="store_true", help="elastic femur/tibia + implant -> <trial>/febio_bone/")
    g = p.add_argument_group("moco")
    g.add_argument("--side", choices=["r", "l"], help="default: the session's instrumented side, else r")
    g.add_argument("--mesh", metavar="N", help="mesh intervals")
    g = p.add_argument_group("mew")
    g.add_argument("--titin", action="store_true", help="activation-dependent titin (WLC, Tiessen et al. 2026)")
    g.add_argument("--jcf-weight", type=float, default=None, metavar="Z",
                   help="also minimise per-joint crossing muscle force in BW (try 1)")
    g.add_argument("--tier", type=int, default=None, choices=[0, 1, 2, 3],
                   help="1 = static optimisation (no EMG), 2 = EMG-informed, 3 = calibrated")
    g.add_argument("--smoothing", type=float, default=None, metavar="W",
                   help="temporal smoothing weight (0 = every frame on its own, as OpenSim's SO)")
    g.add_argument("--no-passive", action="store_true", help="leave out the passive fibre force")
    g.add_argument("--max-reserve", type=float, default=None, metavar="NM",
                   help="cap the reserve per coordinate at +-NM N m")
    g.add_argument("--emg-weight", type=float, default=None, metavar="G",
                   help="EMG-tracking weight (tier 2 default 30, 0 = ignore EMG)")
    g.add_argument("--sensitivity", nargs="?", const=1, type=int, default=None, metavar="JOBS",
                   help="also run the <sensitivity> section of the mew setup (every listed value / combination) into "
                        "muscle_forces/mew/sensitivity/, JOBS runs at a time (default 1)")
    g.add_argument("--setup", default=None, metavar="XML",
                   help="cost function from a setup_mew.xml (over the iteration's session.yaml mew.setup); flags here win")
    g.add_argument("--effort", default=None, choices=["activation", "force", "moment"],
                   help="what the effort term minimises: activation^2 (default) or (muscle force / BW)^2")
    g.add_argument("--out-name", default=None, metavar="NAME",
                   help="write to <trial>/muscle_forces/mew_NAME/")
    return p


def _pick(spec, known, what):
    """'a,b*' -> the names of `known` it selects, in `known` order for wildcards. None = all."""
    import fnmatch
    if not spec:
        return None
    out = []
    for tok in (x.strip() for x in spec.split(",") if x.strip()):
        hit = ([k for k in known if fnmatch.fnmatchcase(k, tok)] if any(c in tok for c in "*?[")
               else [tok] if tok in known else [])
        if not hit:
            raise ValueError(f"no {what} matches {tok!r} -- have: {', '.join(known) or '-'}")
        out += [h for h in hit if h not in out]
    return out


def _env_hint() -> str:
    """`conda activate NAME` for a conda environment on this computer that HAS opensim installed."""
    import glob, json, subprocess
    try:
        out = subprocess.run("conda env list --json", shell=True, capture_output=True, text=True, timeout=60).stdout
        have = [os.path.basename(e.rstrip("/\\")) for e in json.loads(out or "{}").get("envs", [])
                if glob.glob(os.path.join(e, "Lib", "site-packages", "opensim*"))
                or glob.glob(os.path.join(e, "lib", "python*", "site-packages", "opensim*"))]
        if have:
            return " | ".join(f"conda activate {n}" for n in have)
    except Exception:                                            # noqa: BLE001
        pass
    return "`conda env list` shows the environments; pick the one with opensim"


def _say(msg=""):
    """A line the user must see: stdout (the run log while a run captures it) AND the terminal."""
    print(msg, flush=True)
    try:
        sh = sys.modules.get("bioscout.utils.shared")
        con = getattr(sh, "_CONSOLE_FILE", None) if sh is not None and getattr(sh, "QUIET_CONSOLE", False) else None
        if con is not None:
            print(msg, file=con, flush=True)
    except Exception:                                            # noqa: BLE001
        pass


def _simulate_main(argv) -> int:
    """`bioscout simulate SESSION [STAGE ...] [options]` -- see _simulate_parser()."""
    import time
    p = _simulate_parser()
    argv = list(argv)
    if not argv:
        p.print_help()
        return 0
    ns = p.parse_intermixed_args(argv)
    words = list(ns.words)
    if not words:
        p.error("the session folder is missing")
    # old order `simulate so SESSION`: still read, say what the form is now
    if words[0] in SIM_STAGES and len(words) > 1 and words[1] not in SIM_STAGES:
        words = [words[1], words[0]] + words[2:]
        print(f"[simulate] the session comes first now: bioscout simulate {words[0]} {' '.join(words[1:])} ...")
    session, stages = os.path.abspath(words[0]), words[1:]   # absolute: stages chdir into trial folders
    bad = [s for s in stages if s not in SIM_STAGES]
    if bad:
        import difflib
        near = difflib.get_close_matches(bad[0], SIM_STAGES, n=1)
        print(f"[simulate] unknown stage {bad[0]!r}" + (f" -- did you mean {near[0]!r}?" if near else "")
              + f"\n           stages: {', '.join(SIM_STAGES)}", file=sys.stderr)
        return 2
    if not os.path.isfile(os.path.join(session, "session.yaml")):
        print(f"[simulate] no session.yaml in {session}" + (
            f" ({words[0]!r} is a stage: the session folder is missing)" if words[0] in SIM_STAGES else ""),
            file=sys.stderr)
        return 2
    full = not stages
    if full:
        stages = list(SIM_DEFAULT)
    elif ns.rescale:
        p.error("--rescale is for a run without stages; with stages use: scale --replace")
    for dest, st in _SIM_ONLY.items():
        if dest in ("sensitivity", "setup") and "so" in stages:      # so --sensitivity [--setup <xml>] (so_sensitivity.py)
            continue
        if getattr(ns, dest, None) not in (None, False) and st not in stages:
            print(f"[simulate] --{dest.replace('_', '-')} belongs to the {st!r} stage, which is not in "
                  f"this run ({' '.join(stages)})", file=sys.stderr)
            return 2

    from bioscout.session.recording import Session
    try:
        s = Session(session)
    except FileNotFoundError as e:
        print(f"[simulate] {e}", file=sys.stderr)
        return 1
    cfg = getattr(s, "_cfg", None) or {}
    known_its = list(dict.fromkeys(list(s.iterations) + list(cfg.get("iterations") or {})))
    dyn = [t for t, m in (cfg.get("trials") or {}).items() if str((m or {}).get("type", "")).lower() != "static"]
    try:
        its = _pick(ns.iteration, known_its, "iteration")
        trials = _pick(ns.trial, list(cfg.get("trials") or {}), "trial")
    except ValueError as e:
        _say(f"[simulate] {e}")
        return 1
    ns.path = session
    ns.iteration = ",".join(its) if its else None
    ns.trial = ",".join(trials) if trials else None
    by = (ns.by or os.environ.get("BIOSCOUT_RUN_ORDER") or "stage").strip().lower()
    by = by if by in ("stage", "iteration") else "stage"
    run_its = its or list(s.iterations) or known_its
    plan = ([(it, st) for it in run_its for st in stages] if by == "iteration"
            else [(None, st) for st in stages])

    _say(f"[simulate] {os.path.basename(os.path.dirname(session))}/{os.path.basename(session)}: "
          f"{' -> '.join(stages)}{'  (default pipeline)' if full else ''}\n"
          f"           iterations ({len(run_its)}): {', '.join(run_its)}\n"
          f"           trials ({len(trials or dyn)}): {', '.join(trials or dyn)}\n"
          f"           existing results: {'REPLACED' if ns.replace else 'kept'}; order: by {by}")

    if ns.dry_run:
        for n, (it, st) in enumerate(plan, 1):
            _say(f"    {n}. {st}" + (f" [{it}]" if it else ""))
        return 0
    # OpenSim iterations need the opensim module: say so once, before anything runs
    import importlib.util as _ilu
    _it_cfg = cfg.get("iterations") or {}
    _osim_its = [i for i in run_its if str((_it_cfg.get(i) or {}).get("engine") or "opensim").lower() != "pyosim"]
    if _osim_its and any(st != "figures" for st in stages) and _ilu.find_spec("opensim") is None:
        _py = [i for i in run_its if i not in _osim_its]
        _say(f"[simulate] OpenSim is not installed in this Python ({sys.executable}).\n"
             f"           OpenSim iterations cannot run here: {', '.join(_osim_its)}\n"
             f"           -> activate the environment that has opensim: {_env_hint()}"
             + (f"\n           -> or run only the pyosim iterations: --iteration {','.join(_py)}" if _py else ""))
        return 1
    # the session page is rebuilt once at the end, not after every stage
    os.environ["BIOSCOUT_DEFER_SESSION_SUMMARY"] = "1"
    done, code = [], 0
    try:
        for n, (it, st) in enumerate(plan, 1):
            _say(f"\n[simulate] ===== {n}/{len(plan)}: {st}" + (f"  [{it}]" if it else "") + " =====")
            one = argparse.Namespace(**vars(ns))
            if it:
                one.iteration = it
            if st == "scale" and full:
                one.replace = bool(ns.rescale)          # --replace never rebuilds scaled models by itself
            t0 = time.time()
            try:
                if st == "moco":
                    o = {"--iteration": one.iteration, "--trial": one.trial, "--side": ns.side, "--mesh": ns.mesh}
                    if ns.replace:
                        o["--replace"] = None
                    code = _simulate_moco_trials(session, o)
                else:
                    code = _simulate_stage(st, one) or 0
            except KeyboardInterrupt:
                raise
            except Exception as e:                               # noqa: BLE001
                _say(f"[simulate {st}] FAILED -- {type(e).__name__}: {e}")
                code = 1
            done.append((st, it, time.time() - t0, code))
            if code:
                break
    finally:
        os.environ.pop("BIOSCOUT_DEFER_SESSION_SUMMARY", None)
        if any(st not in ("scale", "figures") for st, *_ in done):
            try:
                from bioscout.plot import session_summary as _ss
                _ss.write(session, log=print)
            except Exception as e:                               # noqa: BLE001
                _say(f"  [session summary] skipped: {type(e).__name__}: {e}")
    _say("\n[simulate] " + ("done" if not code else "STOPPED"))
    for st, it, dt, c in done:
        _say(f"    {st:<9}{(' [' + it + ']') if it else '':<28} {dt:8.1f} s   {'ok' if not c else f'FAILED (exit {c})'}")
    left = [s2 + (f" [{i2}]" if i2 else "") for i2, s2 in plan[len(done):]]
    if left:
        _say(f"    not run: {', '.join(left)}")
    if code:
        _say("    the reason is in the run log (path printed at the start), or rerun with --verbose")
    return code


def _simulate_moco_trials(session, o):
    import os
    from bioscout.simulate.moco.cli import main as _moco
    from bioscout.session.recording import Session
    s = Session(session)
    its = (o.get("--iteration") or "").split(",") if o.get("--iteration") else list(s.iterations)
    cfg = getattr(s, "_cfg", None) or {}
    tr_cfg = cfg.get("trials") or {}
    trials = (o.get("--trial") or "").split(",") if o.get("--trial") else \
        [t for t, m in tr_cfg.items() if str((m or {}).get("type", "")).lower() != "static"]
    side = o.get("--side") or str(cfg.get("implanted_side") or (cfg.get("instrumented_side") or cfg.get("measured_side")) or "r")[:1].lower()
    code = 0
    for it in its:
        for t in trials:
            tp = os.path.join(session, "3_iterations", it.strip(), t.strip())
            args = ["run", tp, "--side", side] + (["--mesh", o["--mesh"]] if o.get("--mesh") else []) \
                + (["--replace"] if "--replace" in o else [])
            print(f"[simulate] moco {it}/{t} (side {side})", flush=True)
            code = (_moco(args) or 0) or code
    return code


#: (verb,) or (verb, action) -> "module:function" for commands that own their parser.
#: route() hands them everything after the command, so their own options (and -h) all work;
#: build_parser() only lists them for `bioscout VERB -h`.
FORWARDS = {
    ("update",): "bioscout.session.update:main",
    ("sensitivity",): "bioscout.sensitivity.cli:main",          # project sensitivity (2026-12-03)
    ("results",): "bioscout.results.cli:main",                  # results compare pipelines (2026-12-07)
    ("simulate", "run-tool"): "bioscout.simulate.run_tool:main",
    ("simulate", "run_tool"): "bioscout.simulate.run_tool:main",
    ("simulate", "moco"): "bioscout.simulate.moco.cli:main",
    ("simulate", "mewtwo"): "bioscout.simulate.mew.mewtwo_batch:main",   # mewtwo for every session x iteration x trial (2026-12-08)
    ("simulate", "ceinms_emg"): "bioscout.emg.ceinms_quality:main",
    ("simulate", "ceinms-emg"): "bioscout.emg.ceinms_quality:main",
    ("model", "check"): "bioscout.cli:_model_check",
    ("model", "validate"): "bioscout.cli:_model_validate",
    ("model", "mri2msk"): "bioscout.model.mri2msk.cli:main",
    ("model", "measure"): "bioscout.model.measure:main",
    ("session", "events"): "bioscout.session.events:main",
    ("session", "nest"): "bioscout.session.steps:main",          # iterations grouped by step (2026-12-03)
    ("plot", "jcf"): "bioscout.plot.jcf_direction:main",
    ("plot", "jcf_coverage"): "bioscout.plot.jcf_coverage:main",
    ("plot", "jcf-coverage"): "bioscout.plot.jcf_coverage:main",
    ("plot", "kinematics"): "bioscout.plot.kinematics:main",
    ("plot", "model_summary"): "bioscout.plot.model_summary:main",
    ("plot", "trial_summary"): "bioscout.plot.trial_summary:main",
    ("plot", "trial-summary"): "bioscout.plot.trial_summary:main",
    ("plot", "session_summary"): "bioscout.plot.session_summary:main",
    ("plot", "session-summary"): "bioscout.plot.session_summary:main",
    ("plot", "project_summary"): "bioscout.plot.project_summary:main",
    ("plot", "project-summary"): "bioscout.plot.project_summary:main",
    ("plot", "session_summary_v2"): "bioscout.plot.session_summary_v2:main",
    ("plot", "session-summary-v2"): "bioscout.plot.session_summary_v2:main",
}


def _call_forward(target: str, tail) -> int:
    import importlib
    mod, fn = target.split(":")
    return getattr(importlib.import_module(mod), fn)(list(tail)) or 0


def _model_check(tail) -> int:
    """`model check [FOLDER_OR_OSIM ...] [opts]` -> model.check_geometry --verify (default: --project .)."""
    from bioscout.model.check_geometry import main as _check
    tail = list(tail)
    if "-h" not in tail and "--help" not in tail and "--project" not in tail:
        pos, i = [], 0
        while i < len(tail):
            if tail[i] in ("--search", "--json"):
                i += 2; continue
            if not tail[i].startswith("-"):
                pos.append(tail[i])
            i += 1
        if not pos:
            tail += ["--project", "."]
    return _check(["--verify"] + tail)


def _model_validate(tail) -> int:
    """`model validate -i X.osim [any option of `python -m bioscout.model.inspect all`]`."""
    from bioscout.model.inspect.__main__ import main as _mi
    return _mi(["all"] + ["--model" if a in ("-i", "--input") else "--out" if a == "-o" else a for a in tail])


def route(argv: Sequence[str]) -> Tuple[str, object]:
    """Decide what a new-style argv means.

    Returns ``("exit", code)`` when the verb is finished, or
    ``("legacy", [flags])`` when ``__main__`` should carry on with the old
    machinery using the translated argv.
    """
    parser = build_parser()
    argv = list(argv)

    # `open PATH` / `-open PATH`: open a result file in its viewer (.xplt/.feb -> FEBio Studio,
    # anything else -> the OS default app).
    if argv[:1] in (["open"], ["-open"], ["--open"]):
        return ("exit", _open_file(argv[1:]))

    # `model febio-geometry` forwards to bioscout.simulate.febio.geometry's own parser.
    if argv[:2] == ["model", "febio-geometry"]:
        from bioscout.simulate.febio.geometry import main as _fg
        sys.argv = ["bioscout model febio-geometry", *argv[2:]]
        return ("exit", _fg() or 0)

    # commands that own their parser get the whole tail (FORWARDS table)
    _fw = FORWARDS.get(tuple(argv[:2])) or FORWARDS.get(tuple(argv[:1]))
    if _fw:
        _n = 2 if tuple(argv[:2]) in FORWARDS else 1
        return ("exit", _call_forward(_fw, argv[_n:]))

    # `simulate SESSION [STAGE ...] [options]` has its own parser (`simulate moco check|run`
    # and `simulate ceinms_emg` were forwarded above)
    if argv[:1] == ["simulate"]:
        try:
            return ("exit", _simulate_main(argv[1:]))
        finally:                                # the live page: this command is no longer running
            try:
                from bioscout.plot import live as _lv
                _lv.end()
            except Exception:                   # noqa: BLE001
                pass
    if argv[:2] == ["help", "simulate"]:
        return ("exit", _simulate_main(["-h"]))

    # `bioscout plot p01 s_all` == `bioscout plot figures p01 s_all`. argparse
    # cannot have both a free positional list and subcommands on one parser, so
    # the default action is inserted here rather than fought for in the grammar.
    if len(argv) >= 1 and argv[0] == "plot":
        rest = argv[1:]
        # `plot --help` must show the VERB's help — the list of actions — not
        # the default action's, or summary and collings become undiscoverable.
        if rest and rest[0] in ("-h", "--help"):
            pass
        elif not rest or rest[0] not in ("figures", "summary", "collings", "jcf",
                                         "jcf_coverage", "jcf-coverage",
                                         "kinematics", "model_summary",
                                         "trial_summary", "trial-summary",
                                         "session_summary", "session-summary",
                                         "session_summary_v2", "session-summary-v2",
                                         "project_summary", "project-summary"):
            argv = ["plot", "figures"] + rest

    # `bioscout help [VERB]` == `bioscout [VERB] --help`
    if argv and argv[0] == "help":
        topic = argv[1] if len(argv) > 1 else None
        if topic and topic in VERBS:
            parser.parse_args([topic, "--help"])        # exits
        parser.print_help()
        return ("exit", 0)

    ns = parser.parse_args(argv)

    if not getattr(ns, "verb", None):
        parser.print_help()
        return ("exit", 0)

    # A verb with subcommands, given none: show that verb's help rather than
    # silently doing nothing.
    if ns.verb in ("session", "model", "utils", "plot",
                   "project") and not getattr(ns, "action", None):
        parser.parse_args([ns.verb, "--help"])          # exits

    code = _direct(ns)
    if code is not None:
        return ("exit", code)

    return ("legacy", _to_legacy(ns))


#: verbs whose output belongs in the log, not on the terminal: they print
#: hundreds of OpenSim lines over minutes, and the one line worth reading
#: scrolls away. --verbose puts the stream back.
_QUIET_VERBS = {("simulate",), ("session", "export"), ("session", "classify"),
                ("session", "scale")}


def _is_quiet_verb(argv) -> bool:
    return any(tuple(argv[:len(k)]) == k for k in _QUIET_VERBS)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Standalone entry: ``python -m bioscout.cli <verb> ...``."""
    argv_in = list(sys.argv[1:] if argv is None else argv)
    # `bioscout -settings`: bioscout's settings (bioscout/settings.yaml)
    from bioscout import user_settings as _us
    if argv_in and argv_in[0] in ("-settings", "--settings", "settings"):
        return _us.command(argv_in[1:])
    _uset = _us.apply()                       # file -> environment (a shell variable wins)
    verbose = "--verbose" in argv_in or "-v" in argv_in or bool(_uset.get("log_terminal"))
    argv_in = [a for a in argv_in if a not in ("--verbose", "-v")]
    if verbose:
        os.environ["BIOSCOUT_VERBOSE"] = "1"     # verbs with a short default report read this
    if _is_quiet_verb(argv_in) and not verbose:
        from bioscout.utils import shared as _sh
        _sh.set_quiet_console(True)
    kind, value = route(argv_in)
    if kind == "exit":
        return int(value)                                # type: ignore[arg-type]
    import runpy
    os.environ["BIOSCOUT_FROM_VERB"] = "1"   # legacy-flag hint is for typed flags only
    sys.argv = [sys.argv[0]] + list(value)               # type: ignore[arg-type]
    runpy.run_module("bioscout", run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
