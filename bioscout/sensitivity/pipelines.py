"""Pipeline times on ONE trial (2026-12-08, was tests/engine_times): OpenSim + SO, OpenSim + CEINMS, pyosim + mew,
pyosim + mewtwo -- each through its own engine (CLAUDE.md), in the project's session itself (like every sensitivity run; its
iteration's SO / CEINMS / JRA results are rewritten), timed step by step. Run from the engines setup's ``pipelines:`` block (see :func:`run`):

    bioscout sensitivity <project> --setup results/engines01/sensitivity.yaml     # engines + pipelines
    python -m bioscout.sensitivity.pipelines <project> --setup <same yaml> [--plot]

Results in <project>/results/<name>/pipelines/<variant>/<no_limit|limit8>/:
    engine_times.png   time per step + total per pipeline, and estimated time for 1..1000 trials (linear)
    engine_jcf.png     hip / knee / ankle JCF of each pipeline (vs in vivo at the implant)
    engine_metrics.png peaks and errors per pipeline
    pipelines_times.csv / pipelines_jcf.csv / pipelines_metrics.csv / engine_times.csv
"""
import csv, os, shutil, subprocess, sys, time

HERE = FIG = SRC = SBX = OUT = None   # set by configure()
IT = TRIAL = None
MEW_SETUP = None            # None = pipelines_compare's SO-like mew; else a setup_mew*.xml in the project's setupFiles/
#: CEINMS block (the charite H2R calibration bounds and execution weights; the setup's pipelines.ceinms replaces it)
CEINMS = {"emg_quality_drop": ["bad"],
          "calibration": {"optimalFiberLength": [0.85, 1.15], "tendonSlackLength": [0.85, 1.15], "strengthCoefficient": [0.5, 2.5]},
          "execution": {"alpha": 1, "beta": 1, "gamma": 30}}


def configure(session_dir, iteration, trial, work_dir, fig_dir, mew_setup=None, ceinms=None):
    """session_dir: the project session run in; work_dir: results/<name>/pipelines/<variant>; fig_dir: figures + tables."""
    global HERE, FIG, SRC, SBX, OUT, IT, TRIAL, MEW_SETUP, CEINMS
    SRC, IT, TRIAL, HERE, FIG, MEW_SETUP = session_dir, iteration, trial, work_dir, fig_dir, mew_setup
    if ceinms:
        CEINMS = ceinms
    SBX = session_dir                    # runs in the project's session, like every sensitivity (2026-12-08: no sandbox)
    OUT = os.path.join(SBX, "4_outputs", f"pipelines_{IT}_{TRIAL}")
    os.makedirs(FIG, exist_ok=True)


NS = [1, 5, 10, 100, 1000]
CSVS = ("pipelines_times.csv", "pipelines_jcf.csv", "pipelines_metrics.csv")


def _csv(name):
    """A results table of this variant: the copy next to its figures (FIG; the session's 4_outputs holds only the last run)."""
    return os.path.join(FIG, name)


def keep_tables():
    """Copy the three tables next to the figures (results/<name>/pipelines/...), so --plot reads them there."""
    for n in CSVS:
        if os.path.isfile(os.path.join(OUT, n)):
            shutil.copy2(os.path.join(OUT, n), os.path.join(FIG, n))


def run_ceinms():
    """OpenSim + CEINMS on the session's iteration (calibration on this trial, execution, JRA, contributions), timed,
    then added to the three pipelines_*.csv as one more pipeline."""
    import yaml, numpy as np
    from bioscout.results import pipelines_compare as pc
    y = os.path.join(SBX, "session.yaml"); txt = open(y, encoding="utf-8").read(); cfg = yaml.safe_load(txt)
    shutil.copy2(y, y + ".bak_pipelines")                       # the session's own file: put back as it was afterwards
    cfg["iterations"][IT]["ceinms"] = CEINMS
    yaml.safe_dump(cfg, open(y, "w", encoding="utf-8"), sort_keys=False)
    t0 = time.perf_counter()
    try:
        subprocess.run([sys.executable, "-m", "bioscout", "simulate", "ceinms", SBX, "--iteration", IT, "--trial", TRIAL,
                        "--calibrate", "--replace"], check=True)
    finally:
        open(y, "w", encoding="utf-8").write(txt)
    sec = round(time.perf_counter() - t0, 1)
    tr = os.path.join(SBX, "3_iterations", IT, TRIAL)
    jra = sorted(__import__("glob").glob(os.path.join(tr, "joint_contact_forces", "jra_ceinms*.sto")))
    if not jra:
        raise FileNotFoundError(f"no CEINMS JRA in {tr}/joint_contact_forces")
    bw = float(cfg["body_mass"]) * 9.80665
    t, j = pc._jcf(jra[0], "r", bw)
    os_row = next(r for r in csv.DictReader(open(os.path.join(OUT, "pipelines_times.csv"))) if r["pipeline"] == "OpenSim + SO")
    pre = {k: float(os_row[k] or 0) for k in ("ik", "id", "ma")}          # the same OpenSim IK / ID / MA as OpenSim + SO
    with open(os.path.join(OUT, "pipelines_times.csv"), "a", newline="") as fh:   # CEINMS: calibration + execution + JRA + contrib
        csv.writer(fh).writerow(["OpenSim + CEINMS", "", pre["ik"], pre["id"], pre["ma"], sec, "", "",
                                 round(sec + sum(pre.values()), 2), ""])
    d = np.genfromtxt(os.path.join(OUT, "pipelines_jcf.csv"), delimiter=",", names=True)
    names = list(d.dtype.names) + [f"ceinms_{k}_r_BW" for k in j]
    cols = [d[n] for n in d.dtype.names] + [np.interp(d["time"], t, j[k]) for k in j]
    np.savetxt(os.path.join(OUT, "pipelines_jcf.csv"), np.column_stack(cols), delimiter=",", header=",".join(names), comments="", fmt="%.5f")
    ref = {k: d[f"opensim_{k}_r_BW"] for k in j}; iv = d["invivo_hip_r_BW"] if "invivo_hip_r_BW" in d.dtype.names else None
    with open(os.path.join(OUT, "pipelines_metrics.csv"), "a", newline="") as fh:
        w = csv.writer(fh)
        for k in j:
            y_ = np.interp(d["time"], t, j[k]); rm = lambda a: float(np.sqrt(np.mean((y_ - a) ** 2)))
            w.writerow(["OpenSim + CEINMS", f"{k}_r", round(float(y_.max()), 3),
                        round(rm(iv), 3) if (iv is not None and k == "hip") else "", round(float(y_.max() - iv.max()), 3) if (iv is not None and k == "hip") else "",
                        round(rm(ref[k]), 3), round(float(y_.max() - ref[k].max()), 3)])
    print(f"[pipelines] CEINMS: {sec} s (calibration + execution + JRA + contributions)")


def plot():
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from bioscout.results.pipelines_compare import STEPS, STEP_LABEL, COLOURS
    rows = list(csv.DictReader(open(_csv("pipelines_times.csv"))))
    key = {"OpenSim + SO": "opensim", "OpenSim + CEINMS": "ceinms", "pyosim + mew": "mew", "pyosim + mewtwo": "mewtwo"}
    f = lambda v: float(v) if v not in ("", None) else 0.0
    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 4.8))
    cmap = plt.get_cmap("tab10")
    for i, r in enumerate(rows):                                 # left: stacked step times, total on top
        bottom = 0.0
        for j, s in enumerate(STEPS):
            v = f(r.get(s))
            a.bar(i, v, bottom=bottom, color=cmap(j), label=STEP_LABEL[s] if i == 0 else None,
                  hatch="//" if s in (r.get("estimated_steps") or "").split() else None, edgecolor="w")
            bottom += v
        a.text(i, bottom, f"{f(r['total']):.0f} s", ha="center", va="bottom", fontsize=10)
    a.set_xticks(range(len(rows)), [r["pipeline"].replace(" + ", "\n+ ") for r in rows]); a.set_ylabel("time for one trial (s)")
    a.set_ylim(0, 1.12 * max(f(r["total"]) for r in rows))          # room for the totals under the title
    a.set_title(f"one trial ({TRIAL}, {IT}); hatched = estimated"); a.legend(fontsize=8, frameon=False)
    for r in rows:                                               # right: N trials x one trial's total
        t = [f(r["total"]) * n / 3600 for n in NS]
        b.plot(NS, t, "o-", color={**COLOURS, **COL}.get(key.get(r["pipeline"]), "k"), label=r["pipeline"])
    b.set_xlim(0, max(NS) * 1.03); b.set_ylim(0)   # linear: the real growth
    from matplotlib.ticker import FuncFormatter
    b.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    b.set_xlabel("number of trials"); b.set_ylabel("estimated time (h), one process"); b.grid(alpha=.3)
    b.set_title("estimated time = trials x one trial"); b.legend(frameon=False)
    fig.tight_layout(); p = os.path.join(FIG, "engine_times.png"); fig.savefig(p, dpi=150)
    shutil.copy2(_csv("pipelines_times.csv"), os.path.join(FIG, "engine_times.csv"))
    print("figure ->", p)


COL = {"opensim": "#e8853d", "ceinms": "#c44e9b", "mew": "#4c9be8", "mewtwo": "#52c98b"}
LAB = {"opensim": "OpenSim + SO", "ceinms": "OpenSim + CEINMS", "mew": "pyosim + mew", "mewtwo": "mewtwo"}
JN = ("hip", "knee", "ankle")


def plot_jcf():
    """Contact force of each engine vs the implant (left) and predicted vs measured peak (right), one row per joint."""
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    d = np.genfromtxt(_csv("pipelines_jcf.csv"), delimiter=",", names=True)
    t = 100 * (d["time"] - d["time"][0]) / (d["time"][-1] - d["time"][0])
    E = [e for e in COL if f"{e}_hip_r_BW" in d.dtype.names]
    fig, ax = plt.subplots(3, 2, figsize=(13, 11), gridspec_kw=dict(width_ratios=[2, 1]))
    for i, j in enumerate(JN):
        a, b = ax[i]
        ivk = f"invivo_{j}_r_BW"; iv = d[ivk] if ivk in d.dtype.names else None
        ref, rname = (iv, "implant") if iv is not None else (d[f"opensim_{j}_r_BW"], "OpenSim")
        if iv is not None:
            a.plot(t, iv, color="#333", lw=3, label="measured (implant)")
        txt = []
        for e in E:
            y = d[f"{e}_{j}_r_BW"]
            a.plot(t, y, color=COL[e], lw=2, label=LAB[e])
            if e == "opensim" and iv is None:
                continue
            rm = 100 * np.sqrt(np.mean((y - ref) ** 2)) / ref.max()
            txt.append(f"{LAB[e]} {rm:.1f}%")
            b.scatter(ref.max(), y.max(), color=COL[e], s=60, alpha=.85, label=LAB[e])
        a.set_title(f"{j} ({TRIAL})", loc="left", fontsize=10); a.set_ylabel(f"{j} JCF (BW)"); a.grid(alpha=.3)
        a.legend(frameon=False, fontsize=9)
        m = 1.15 * max(ref.max(), max(d[f"{e}_{j}_r_BW"].max() for e in E))
        b.plot([0, m], [0, m], color="#aaa", lw=1); b.set_xlim(0, m); b.set_ylim(0, m); b.grid(alpha=.3)
        b.set_xlabel(f"{rname} peak (BW)"); b.set_ylabel("predicted peak (BW)")
        b.set_title("RMSE, % of " + rname + " peak:\n" + "  ".join(txt), fontsize=8.5, loc="left")
    ax[-1, 0].set_xlabel("% of trial window")
    fig.suptitle(f"{TRIAL} ({IT}): joint contact force of each engine; knee/ankle have no implant -> compared with OpenSim")
    fig.tight_layout(); p = os.path.join(FIG, "engine_jcf.png"); fig.savefig(p, dpi=150); print("figure ->", p)


def plot_metrics():
    """Metric summary per engine (one trial, so one bar each): rows = metric, columns = joint."""
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = list(csv.DictReader(open(_csv("pipelines_metrics.csv"))))
    key = {v: k for k, v in LAB.items()}; key["pyosim + mewtwo"] = "mewtwo"
    M = [("peak_BW", "peak JCF (BW)"), ("rmse_invivo_BW", "RMSE vs implant (BW)"), ("rmse_opensim_BW", "RMSE vs OpenSim (BW)"),
         ("peak_error_opensim_BW", "peak - OpenSim peak (BW)")]
    times = {key.get(r["pipeline"], r["pipeline"]): float(r["total"]) for r in csv.DictReader(open(_csv("pipelines_times.csv")))}
    E = [e for e in COL if e in {key.get(r["pipeline"]) for r in rows}]
    fig, ax = plt.subplots(len(M) + 1, 3, figsize=(13, 13), sharex=True)
    for c, j in enumerate(JN):
        ax[0, c].set_title(j)
        for r_, (m, lab) in enumerate(M):
            a = ax[r_, c]
            for k, e in enumerate(E):
                v = next((r.get(m) for r in rows if key.get(r["pipeline"]) == e and r["joint"].startswith(j)), "")
                if v not in ("", None):
                    a.bar(k, float(v), color=COL[e]); a.text(k, float(v), f"{float(v):.2f}", ha="center", va="bottom", fontsize=8)
            if not a.patches: a.text(.5, .5, "no implant", transform=a.transAxes, ha="center", color="#999"); a.set_yticks([])
            a.axhline(0, color="#999", lw=.8); a.grid(axis="y", alpha=.3)
            if c == 0: a.set_ylabel(lab)
        a = ax[-1, c]
        for k, e in enumerate(E):
            a.bar(k, times.get(e, 0), color=COL[e]); a.text(k, times.get(e, 0), f"{times.get(e, 0):.0f}", ha="center", va="bottom", fontsize=8)
        a.set_yscale("log"); a.grid(axis="y", alpha=.3)
        if c == 0: a.set_ylabel("time, one trial (s)")
        a.set_xticks(range(len(E)), [LAB[e] for e in E], rotation=20)
    fig.suptitle(f"Metric summary per engine ({TRIAL}, {IT}; one trial, so one value each; implant only at the hip)")
    fig.tight_layout(); p = os.path.join(FIG, "engine_metrics.png"); fig.savefig(p, dpi=150); print("figure ->", p)


def run_one(memory_guard=False, ceinms=True, plot_only=False, log=print):
    """One pass of the four pipelines (OpenSim + SO, OpenSim + CEINMS, pyosim + mew, pyosim + mewtwo) on the configured
    trial of the project's session (its iteration's SO / CEINMS / JRA results are rewritten); figures + tables in FIG."""
    os.environ["BIOSCOUT_MEM_GUARD"] = "1" if memory_guard else "0"
    if not plot_only:
        from bioscout.results.pipelines_compare import compare
        proj = os.path.dirname(os.path.dirname(os.path.dirname(SRC)))
        ms = os.path.join(proj, "setupFiles", MEW_SETUP) if MEW_SETUP else None
        compare(SBX, IT, TRIAL, mew_setup=ms, replace=True)
        if ceinms:
            run_ceinms()
        keep_tables()
    plot(); plot_jcf(); plot_metrics()


def run(project, cfg, out, log=print, plot_only=False):
    """The setup's pipelines: block (engines setup, results/<name>/pipelines/<variant>/<guard>/):

        pipelines:
          session: H2R_mew/11_08_15
          trial: Gehen_01                  # iteration: the setup's base iteration
          memory_guard: [off]              # off -> no_limit/, on -> limit<GB>/
          ceinms: true                     # or a CEINMS block (calibration / execution) for the iteration
          variants:                        # one folder per mew setting; null = SO-like mew
            so_like: null
            optimal: setup_mew_emg30_jcf3_r1.xml
    """
    p = cfg.get("pipelines") or {}
    sdir = os.path.join(project, "simulations", *str(p["session"]).split("/"))
    cb = p.get("ceinms", True)
    for vname, ms in (p.get("variants") or {"so_like": None}).items():
        for g in [str(x).lower() for x in (p.get("memory_guard") or ["off"])]:
            on = g in ("on", "true", "1", "yes")
            if on:
                gb = os.environ.get("BIOSCOUT_MEM_RESERVE_GB") or str(__import__("bioscout.user_settings", fromlist=["load"]).load().get("memory_reserve_gb", 8))
                sub = f"limit{gb}"
            else:
                sub = "no_limit"
            fig = os.path.join(out, "pipelines", str(vname), sub)
            configure(sdir, p.get("iteration") or cfg["iteration"], p["trial"], os.path.join(out, "pipelines", str(vname)), fig,
                      mew_setup=ms, ceinms=cb if isinstance(cb, dict) else None)
            log(f"[pipelines] {vname} / memory guard {'ON' if on else 'OFF'} -> {fig}")
            run_one(memory_guard=on, ceinms=bool(cb), plot_only=plot_only, log=log)
    return os.path.join(out, "pipelines")


def main(argv=None):
    """python -m bioscout.sensitivity.pipelines <project> --setup <engines yaml> [--plot]"""
    import argparse
    from bioscout.sensitivity.project import _project, _setup_path
    from bioscout.setupfile import load
    ap = argparse.ArgumentParser(prog="python -m bioscout.sensitivity.pipelines")
    ap.add_argument("project"); ap.add_argument("--setup", required=True); ap.add_argument("--plot", action="store_true")
    a = ap.parse_args(argv)
    project = _project(a.project); cfg = load(_setup_path(project, a.setup))
    out = os.path.join(project, "results", cfg.get("name") or "engines")
    print("[pipelines] ->", run(project, cfg, out, plot_only=a.plot))


if __name__ == "__main__":
    main()
