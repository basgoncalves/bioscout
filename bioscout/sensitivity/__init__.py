"""bioscout.sensitivity -- sensitivity analyses over a whole PROJECT (2026-12-03).

One setup file in the project's setupFiles/ says which simulation step is varied, on which iteration and on which
sessions / trials, and which per-trial settings file holds the values (e.g. a setup_mew.xml with a <sensitivity>
section). Every trial gets its own sweep in its usual place (muscle_forces/mew/<folder>/iterations|figures|results);
the pooled analysis -- every trial's runs together, a mixed model with a random intercept per trial -- goes to
``<project>/results/<name>/``.

    bioscout sensitivity <project> --setup setupFiles/setup_sensitivity.xml --name sensitivity01 [--jobs 4]
    bioscout sensitivity <project> --setup ... --name ... --analyse-only        # pool what is already on disk

    from bioscout.sensitivity import run_project
    run_project(project_dir, "setupFiles/setup_sensitivity.xml", "sensitivity01")

Steps implemented: mew (bioscout.simulate.mew.sensitivity) and so (bioscout.simulate.so_sensitivity, OpenSim).
scale / ik / id / jra are accepted in the file but raise NotImplementedError: their sweeps do not exist yet.
"""
from .project import read_setup, write_setup, run_project, analyse

__all__ = ["read_setup", "write_setup", "run_project", "analyse"]
