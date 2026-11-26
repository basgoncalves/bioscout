"""Redraw every per-trial figure that has the poses + vGRF strip on top, from the
results already on disk (no solver runs) -- e.g. after a plotting fix:

    python -m bioscout.plot.redraw <project | session | iteration | trial folder> [...]

Per trial (3_iterations/<iteration>/<trial>):
    joint_contact_forces/jra_<so|ceinms|moco|cmc>.png   (Analyse.plot_jra_comparison)
    joint_contact_forces/jra_compare.png
    muscle_forces/<method>/muscle_moments_<side>.png
    muscle_forces/muscle_moments_<method>.png, muscle_moments_compare.png, muscle_moments.csv
OpenSim is not needed.
"""
from __future__ import annotations

import os
import sys


def trials_under(root):
    root = os.path.abspath(root)
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if not d.startswith((".", "_"))]
        if os.path.basename(os.path.dirname(dp)) and \
                os.path.basename(os.path.dirname(os.path.dirname(dp))) == "3_iterations" and \
                os.path.isdir(os.path.join(dp, "external_biomechanics")):
            yield dp
            dn[:] = []


def redraw_trial(trial, log=print):
    from bioscout.simulate import jra_files as jf
    from bioscout.simulate import mf_files as mf
    from bioscout.plot import muscle_moments_task as mmt
    from bioscout.plot.jra_compare import jra_compare
    trial = os.path.abspath(trial)
    done, failed = [], []

    def _try(what, fn):
        try:
            r = fn()
            if r:
                done.append(what)
        except Exception as e:                                   # noqa: BLE001
            failed.append(f"{what}: {type(e).__name__}: {e}")

    J = os.path.join(trial, jf.DIR)
    try:
        jf.migrate_dir(J)
    except Exception:                                            # noqa: BLE001
        pass
    a = None
    try:
        from bioscout.simulate.moco.post import _analyse
        from pathlib import Path
        a = _analyse(Path(trial))
    except Exception as e:                                       # noqa: BLE001
        failed.append(f"open trial: {type(e).__name__}: {e}")
    if a is not None:
        for m, lab in (("so", "Static Optimisation"), ("ceinms", "CEINMS"), ("moco", "Moco"), ("cmc", "CMC")):
            f = jf.pick(os.path.join(J, jf.output(m)))
            if os.path.isfile(f):
                _try(jf.figure(m), lambda f=f, m=m, lab=lab: a.plot_jra_comparison(
                    so_only=True, primary=f, labels=(lab if m != "so" else "SO", ""),
                    save_path=os.path.join(J, jf.figure(m)), sides="both",
                    title=f"Joint Reaction (Contact) Forces: {lab}"))
    _try("jra_compare.png", lambda: jra_compare(trial, log=None))
    for m in mf.METHODS:
        if os.path.isdir(os.path.join(trial, mf.method_dir(m))):
            _try(f"{m}/muscle_moments_<side>.png", lambda m=m: mmt.muscle_moments(trial, method=m, log=None))
    _try("muscle_forces summary", lambda: mf.summarise(trial, log=None))
    if log:
        log(f"[redraw] {trial}: {len(done)} ok" + (f", {len(failed)} failed" if failed else ""))
        for f in failed:
            log(f"    {f}")
    return done, failed


def main(argv=None):
    import argparse
    import matplotlib
    matplotlib.use("Agg")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("roots", nargs="+")
    a = ap.parse_args(argv)
    n = 0
    roots = [os.path.abspath(r) for r in a.roots]      # opening a trial chdirs
    for r in roots:
        for t in list(trials_under(r)):
            redraw_trial(t)
            n += 1
    print(f"[redraw] {n} trial(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
