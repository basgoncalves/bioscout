"""``bioscout update`` -- bring trial folders to the current bioscout layout.

Walks a project / session / iteration / trial folder and, for every trial whose
files are in an older layout, moves/renames them in place:

    muscle solvers         static_optimisation/ ceinms/ moco/ mew/ forward_simulation/cmc/
                           -> muscle_forces/<method>/, muscle_analysis/_MuscleMoments_<dof>_<m>.sto
                           -> muscle_forces/<m>/_MuscleMoments_<dof>.sto, setup .xml paths fixed (3.3.0,
                           bioscout.simulate.mf_files)
    muscle_forces/so/      SO_* names -> current names            (bioscout.simulate.so_files)
    joint_contact_forces/  legacy names -> output_<origin>.sto,   (bioscout.simulate.jra_files)
                           jra_*.png in the folder, contributions/<t>.*, coverage/ (3.3.0)

Each updated trial gets a ``.bioscout_layout`` file with the layout version, so a
second run skips it unless its folders changed again. ``--dry-run`` only reports.
"""
from __future__ import annotations

import argparse
import os
import sys

from bioscout import __version__
from bioscout.simulate import jra_files, so_files, mf_files

MARK = ".bioscout_layout"
TRIAL_MARKERS = ("joint_contact_forces", "muscle_forces", "static_optimisation", "external_biomechanics")


def trial_dirs(root):
    """Every trial folder under root (a folder holding one of TRIAL_MARKERS)."""
    root = os.path.abspath(root)
    for dirpath, dirnames, _ in os.walk(root):
        if any(d in dirnames for d in TRIAL_MARKERS):
            yield dirpath
            dirnames[:] = []                      # a trial's subfolders are not trials
        else:
            dirnames[:] = [d for d in dirnames if not d.startswith((".", "_to_delete", "__pycache__"))]


def is_old(trial):
    """True when the trial's files are not in the current layout."""
    jd = os.path.join(trial, jra_files.DIR)
    sd = mf_files.pick(os.path.join(trial, mf_files.method_dir("so")))
    so_old = os.path.isdir(sd) and any(os.path.exists(os.path.join(sd, o)) for o in so_files.LEGACY)
    return mf_files.needs_update(trial) or jra_files.needs_update(jd) or so_old


def update_trial(trial, dry=False):
    """Migrate ONE trial folder. Returns [(old, new), ...] (new None = stale copy removed)."""
    done = []
    done += mf_files.migrate_trial(trial, dry=dry)
    sd = os.path.join(trial, mf_files.method_dir("so"))
    done += so_files.migrate_dir(sd if os.path.isdir(sd) else os.path.join(trial, "static_optimisation"), dry=dry)
    done += jra_files.migrate_dir(os.path.join(trial, jra_files.DIR), dry=dry)
    if not dry:
        try:
            with open(os.path.join(trial, MARK), "w") as fh:
                fh.write(f"{mf_files.LAYOUT_VERSION}\n")
        except OSError:
            pass
    return done


def update(root, dry=False, verbose=False, log=print):
    """update_trial() on every old trial under root. Returns {trial: [(old, new), ...]}."""
    out = {}
    n_trials = 0
    for t in trial_dirs(root):
        n_trials += 1
        if not is_old(t):
            continue
        out[t] = update_trial(t, dry)
        if log:
            log(f"{'[dry-run] ' if dry else ''}{os.path.relpath(t, root)}: {len(out[t])} file(s)")
            if verbose:
                for o, n in out[t]:
                    log(f"    {os.path.relpath(o, t)} -> {os.path.relpath(n, t) if n else '(stale, removed)'}")
    if log:
        log(f"bioscout {__version__} layout {mf_files.LAYOUT_VERSION}: {len(out)} of {n_trials} "
            f"trial(s) {'would be ' if dry else ''}updated under {root}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bioscout update",
                                 description="Move/rename trial files to the current bioscout layout "
                                             "(joint_contact_forces/figures|contributions|coverage, ...).")
    ap.add_argument("roots", nargs="*", default=["."],
                    help="project / session / iteration / trial folder(s) (default: .)")
    ap.add_argument("--dry-run", action="store_true", help="only report what would move")
    ap.add_argument("-v", "--verbose", action="store_true", help="list every file")
    ns = ap.parse_args(argv)
    for r in ns.roots:
        update(r, dry=ns.dry_run, verbose=ns.verbose)
    return 0


if __name__ == "__main__":
    sys.exit(main())
