"""bioscout sensitivity <project> --setup <yaml> [--name <folder>] [--jobs N] [--analyse-only]"""
import argparse
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bioscout sensitivity",
                                 description="sensitivity over a project: per-trial sweeps + pooled mixed-model analysis "
                                             "in <project>/results/<name>/")
    ap.add_argument("project", help="project folder (the one with simulations/ and setupFiles/)")
    ap.add_argument("--setup", required=True, help="project sensitivity setup (setupFiles/<name>.yaml; older .xml still read)")
    ap.add_argument("--name", default=None, help="results folder: <project>/results/<name> (default: the setup's name:)")
    ap.add_argument("--jobs", type=int, default=None, help="runs at a time per trial (default: the setup's <jobs>)")
    ap.add_argument("--analyse-only", action="store_true", help="only pool the sweeps already on disk")
    ap.add_argument("--steps", default=None, help="run only these steps' sweeps, e.g. cmc or so,mew (the analysis still pools every step)")
    ap.add_argument("--replace", action="store_true", help="re-solve runs that already have results (e.g. after a solver change)")
    a = ap.parse_args(argv)
    if a.replace:
        import os
        os.environ["BIOSCOUT_SENS_REPLACE"] = "1"                # read by every step's runner (subprocesses inherit it)
    from .project import run_project
    r = run_project(a.project, a.setup, a.name, jobs=a.jobs, analyse_only=a.analyse_only,
                    steps=[x.strip() for x in a.steps.split(",")] if a.steps else None)
    print(f"[sensitivity] done -> {r['dir']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
