"""Redo the JCF muscle contributions of every trial already analysed in a project -- nothing else.

For every <session>/3_iterations/<iteration>/<trial> that has muscle forces, the contributions that are
already there (joint_contact_forces/contributions/so.sto, ceinms.sto, mew*.sto, cmc.sto) are computed again
with the current code; SO, the trial's JRA and everything upstream are left as they are.

    python -m bioscout.devtools.redo_contributions <project or simulations folder> [--engine pyosim|opensim]
                                                   [--only K3R,H2R] [--iteration 'gpk_v4_0*'] [--dry-run]

--engine: the contributions engine for OpenSim iterations (pyosim iterations always use pyosim):
  pyosim  (default) one pass per trial, seconds; since 2026-12-02 the same split as OpenSim's per-group runs
  opensim one JointReaction run per muscle group, minutes per trial
A line per session goes to <project>/logs/run_status.txt. Afterwards: bioscout plot project_summary <project>.
"""
from __future__ import annotations

import argparse
import fnmatch
import glob
import os
import re
import sys
import time

os.environ.setdefault("BIOSCOUT_OPEN_LOG", "0")
os.environ.setdefault("BIOSCOUT_LIVE", "0")
TYPES = re.compile(r"^(so|ceinms|cmc|mew(_[A-Za-z0-9]+)?)\.sto$")


def _types(trial):
    d = os.path.join(trial, "joint_contact_forces", "contributions")
    have = sorted(f[:-4] for f in os.listdir(d) if TYPES.match(f)) if os.path.isdir(d) else []
    if not have and os.path.isfile(os.path.join(trial, "muscle_forces", "so", "StaticOptimization_force.sto")):
        have = ["so"]                                         # SO ran, contributions never did
    return have


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bioscout.devtools.redo_contributions", description=__doc__.split("\n\n")[0])
    ap.add_argument("project", help="project folder (has simulations/) or the simulations folder itself")
    ap.add_argument("--engine", choices=["pyosim", "opensim"], default="pyosim")
    ap.add_argument("--only", default="", help="subjects, comma-separated (default: all)")
    ap.add_argument("--iteration", default="*", help="iteration name pattern(s), comma-separated, * and ? allowed")
    ap.add_argument("--jobs", type=int, default=None, help="--engine opensim: parallel JointReaction runs")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    root = os.path.abspath(a.project)
    sims = os.path.join(root, "simulations") if os.path.isdir(os.path.join(root, "simulations")) else root
    project = os.path.dirname(sims) if os.path.basename(sims) == "simulations" else root
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    pats = [p.strip() for p in a.iteration.split(",") if p.strip()]
    os.environ["BIOSCOUT_CONTRIB_ENGINE"] = a.engine
    status = os.path.join(project, "logs", "run_status.txt")

    def note(msg):
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
        print(line, flush=True)
        if not a.dry_run:
            try:
                os.makedirs(os.path.dirname(status), exist_ok=True)
                with open(status, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass

    sessions = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(sims, "*", "*", "session.yaml")))
    sessions = [s for s in sessions if not only or os.path.basename(os.path.dirname(s)) in only]
    plan = []
    for ses in sessions:
        for it_dir in sorted(glob.glob(os.path.join(ses, "3_iterations", "*"))):
            it = os.path.basename(it_dir)
            if not os.path.isdir(it_dir) or it.startswith(("_", ".")) or not any(fnmatch.fnmatch(it, p) for p in pats):
                continue
            for tr in sorted(os.listdir(it_dir)):
                tp = os.path.join(it_dir, tr)
                ty = _types(tp) if os.path.isdir(tp) else []
                if ty:
                    plan.append((ses, it, tr, ty))
    n = sum(len(p[3]) for p in plan)
    print(f"[redo contributions] {len(plan)} trial x iteration, {n} contribution file(s), engine for OpenSim iterations: {a.engine}")
    if a.dry_run:
        for ses, it, tr, ty in plan:
            print(f"  {os.path.relpath(ses, sims)}  {it}  {tr}  {','.join(ty)}")
        return 0
    import bioscout as bs
    from bioscout.devtools.bench import _clean_path
    note(f"=== start: redo JCF contributions ({a.engine}) / {len(plan)} trial x iteration")
    done = failed = 0
    by_ses = {}
    for ses, it, tr, ty in plan:
        by_ses.setdefault(ses, []).append((it, tr, ty))
    for ses, items in by_ses.items():
        lab, t0, bad = os.path.relpath(ses, sims).replace(os.sep, "/"), time.time(), []
        try:
            S = bs.Session(ses)
        except Exception as e:                                # noqa: BLE001
            note(f"{lab}: FAILED to open ({type(e).__name__}: {e})")
            failed += len(items)
            continue
        its = {}
        for it, tr, ty in items:
            try:
                its[it] = its.get(it) or S.iteration(it)
                t = its[it].trial(tr)
                for k in ty:
                    f = os.path.join(ses, "3_iterations", it, tr, "joint_contact_forces", "contributions", f"{k}.sto")
                    t1 = time.time()
                    with _clean_path():
                        out = t.run_jra_contributions(forces_type=k, replace=True, n_jobs=a.jobs)
                    if k not in (out or {}) or not os.path.isfile(f) or os.path.getmtime(f) < t1 - 2:
                        raise RuntimeError(f"{k}.sto was not rewritten (see the [Error] line above)")
                done += 1
            except Exception as e:                            # noqa: BLE001
                failed += 1
                bad.append(f"{it}/{tr}")
                print(f"[redo contributions] FAILED {lab} {it} {tr}: {type(e).__name__}: {e}", flush=True)
        note(f"{lab}: contributions {'ok' if not bad else 'FAILED for ' + ', '.join(bad)} ({len(items) - len(bad)}/{len(items)}, {(time.time() - t0) / 60:.0f} min)")
    note(f"=== done: {done} ok, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
