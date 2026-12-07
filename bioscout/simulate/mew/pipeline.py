"""One call, one folder: muscle forces + joint contact forces + comparisons.

    from bioscout.simulate.mew import analyse_trial
    out = analyse_trial(trial_dir, model="022_Rajagopal2015_FAI.osim", jcf=True)

Everything lands in ``<trial>/mew/`` so nothing a CEINMS or SO run
produced is ever overwritten. Pass ``ceinms_compat=True`` to ALSO write
``ceinms/Optimised/MuscleForces.sto``, which is what the existing bioscout
plotting and ``summarize_results.py`` read.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

import numpy as np

from . import compare as _compare, jcf as _jcf
from .bioscout_adapter import (analyser_from_trial_dir, discover_trial,
                               forces_output_path, output_dir, read_session_yaml)
from .types import Tier


def analyse_trial(trial_dir, model, *, height=None, mass=None, tier=None,
                  smoothing=None, filter_hz=None,
                  jcf=False, jcf_joints=("hip_r", "hip_l", "knee_r", "knee_l"),
                  compare=True, plot=True, ceinms_compat=False,
                  theta_file=None, titin=False, jcf_weight=None,
                  out_name=None, passive=True, max_reserve=None, emg_weight=None, effort="activation", weights=None, out_subdir=None, verbose=True, jra_engine="pyosim", tendon="rigid", tendon_stiffness=1.0) -> Dict[str, object]:
    """Solve a trial and write every output into ``<trial>/mew/``.

    Returns a dict with the result, the paths written, the comparison tables and
    the JCF report. Joint contact forces come from ``bioscout.pyosim.jra`` (pure
    Python, no OpenSim) unless ``jra_engine="opensim"`` asks for OpenSim's
    JointReaction. If that step fails the muscle forces are still written and
    ``jcf_error`` says why.
    """
    trial_dir = os.path.abspath(str(trial_dir))
    out_dir = output_dir(trial_dir)
    if out_name:        # side-by-side variants: muscle_forces/mew_<out_name>/
        out_dir = os.path.join(os.path.dirname(out_dir), f"mew_{out_name}")
        os.makedirs(out_dir, exist_ok=True)
    if out_subdir:      # a run inside the output folder: muscle_forces/mew/sensitivity/<tag>/ (sensitivity.py)
        out_dir = os.path.join(out_dir, out_subdir)
        os.makedirs(out_dir, exist_ok=True)
    found = discover_trial(trial_dir)
    sess = read_session_yaml(trial_dir)
    body_mass = mass if mass is not None else sess.get("body_mass")
    written: List[str] = []

    def say(*a):
        if verbose:
            print(*a)

    # ---- 1. muscle forces -------------------------------------------------
    say(f"\n[1/4] solving {os.path.basename(trial_dir)}")
    ma = analyser_from_trial_dir(trial_dir, model, height=height, mass=body_mass,
                                 theta_file=theta_file)
    ma.tendon = tendon                       # setup_mew.xml <tendon>: rigid | compliant (2026-12-03)
    ma.tendon_stiffness = float(tendon_stiffness or 1.0)        # <tendon_stiffness>: x Thelen (compliant only)
    if weights is not None and not hasattr(weights, "as_dict"):      # {alpha, beta, gamma, delta, zeta} of a setup_mew.xml
        from .solver import SolverWeights
        weights = SolverWeights(**{k: float(v) for k, v in dict(weights).items()})
    result = ma.run(tier=Tier(tier) if tier is not None else None, weights=weights,
                    smoothing=smoothing, filter_hz=filter_hz,
                    titin=titin, jcf_weight=jcf_weight, passive=passive,
                    max_reserve=max_reserve, emg_weight=emg_weight, effort=effort)
    say(f"      {result.summary()}")
    for w in result.provenance.warnings:
        say(f"      ! {w}")

    # One quantity per file: forces (total / active / passive), activations,
    # fibre and tendon lengths (raw and normalised), fibre velocities,
    # pennation, and the reserves -- which get their own file because they are
    # indexed by COORDINATE, not by muscle.
    _prune_legacy(out_dir)
    written += result.write_outputs(out_dir)
    forces_path = os.path.join(out_dir, "MuscleForces.sto")
    try:                                    # out.log: the solve frame by frame, as OpenSim's SO and IK logs
        written.append(_write_out_log(os.path.join(out_dir, "out.log"), result, trial_dir, model, effort, passive, max_reserve, tendon, tendon_stiffness))
    except Exception as e:                                   # noqa: BLE001 -- a record, never stops the run
        say(f"      ! out.log not written ({type(e).__name__}: {e})")
    try:                                    # the cost function this run used, next to its results (as setup_SO.xml)
        from .setup_xml import write_setup, WEIGHTS as _WK
        _pw = getattr(result.provenance, "weights", None) or {}
        written.append(write_setup(os.path.join(out_dir, "setup_mew.xml"),
                                   {**{k: float(_pw[k]) for k in _WK if k in _pw},
                                    "effort": effort, "passive": bool(passive), "max_reserve": max_reserve,
                                    "tendon": "compliant" if str(tendon).lower() in ("compliant", "elastic") else "rigid",
                                    "tendon_stiffness": float(tendon_stiffness or 1.0)},
                                   name=os.path.basename(trial_dir)))
    except Exception as e:                                   # noqa: BLE001 -- a record, never stops the run
        say(f"      ! setup_mew.xml not written ({type(e).__name__}: {e})")
    say(f"      wrote {len(written)} output files "
        f"(forces, activations, fibre/tendon lengths, reserves)")

    if ceinms_compat:
        p = result.write_sto(forces_output_path(trial_dir))
        written.append(p)
        say(f"      also wrote {os.path.relpath(p, trial_dir)} (CEINMS-compatible)")

    # ---- 2. comparison against SO / CEINMS --------------------------------
    tables = {}
    if compare:
        say("\n[2/4] comparing against existing results")
        for label, path in (("static_optimisation", found.get("so_forces")),
                            ("ceinms", found.get("ceinms_forces"))):
            if not path:
                say(f"      {label}: not present in this trial, skipped")
                continue
            df = _compare.compare_forces(result, path, label=label)
            tables[label] = df
            csv = os.path.join(out_dir, f"comparison_vs_{label}.csv")
            df.to_csv(csv, index=False)
            written.append(csv)
            say(f"      vs {label}:")
            say(_compare.summarise(df))

        # How far apart are the EXISTING references? Without this, "we disagree
        # with SO by X" has nothing to be measured against -- and on this trial
        # SO and CEINMS disagree with each other more than either does with us.
        so_p, ce_p = found.get("so_forces"), found.get("ceinms_forces")
        if so_p and ce_p:
            try:
                base = _compare.compare_files(so_p, ce_p, result.times,
                                              label="SO_vs_CEINMS")
                tables["so_vs_ceinms"] = base
                base.to_csv(os.path.join(out_dir, "baseline_so_vs_ceinms.csv"),
                            index=False)
                written.append(os.path.join(out_dir, "baseline_so_vs_ceinms.csv"))
                say("      BASELINE -- your existing SO vs your existing CEINMS:")
                say(_compare.aggregate_line(base))
            except Exception as exc:
                say(f"      baseline SO-vs-CEINMS failed: {exc}")

    if plot:
        png = _compare.plot_comparison(
            result,
            {"static optimisation": found.get("so_forces"),
             "CEINMS": found.get("ceinms_forces")},
            os.path.join(out_dir, "muscle_forces.png"))
        if png:
            written.append(png)
            say(f"      figure: {os.path.relpath(png, trial_dir)}")

    # ---- 3. JointReaction forces file ------------------------------------
    jcf_report, jra_path, jcf_error = None, None, None
    if jcf:
        say("\n[3/4] building the JointReaction forces file")
        try:
            jra_forces = os.path.join(out_dir, "JRA_forces.sto")
            jra_forces, jcf_report = _jcf.build_forces_file(
                result, found.get("so_forces"), jra_forces)
            written.append(jra_forces)
            say(f"      merged {jcf_report['n_added']} residual/reserve/GRF columns "
                f"from Static Optimisation")
            say(f"      {len(jcf_report['reserves_from_own_solve'])} reserve column(s) "
                f"replaced with this solve's own moment residual")
            if not jcf_report["balanced"]:
                say("      ! forces file may still be unbalanced -- see warnings")
        except Exception as exc:
            jcf_error = f"{type(exc).__name__}: {exc}"
            say(f"      FAILED: {jcf_error}")

        # ---- 4. run the analysis -----------------------------------------
        if jcf_error is None:
            say(f"\n[4/4] joint reaction loads ({jra_engine})")
            try:
                jra_path = _jcf.run_joint_reaction(
                    model=ma.subject.model, kinematics=found["kinematics"],
                    grf_xml=found.get("grf_xml"), forces_file=jra_forces,
                    out_dir=out_dir, verbose=verbose, engine=jra_engine)
                written.append(jra_path)
                say(f"      wrote {os.path.relpath(jra_path, trial_dir)}")
                for joint in jcf_joints:
                    try:
                        chk = _jcf.sanity_check(jra_path, body_mass, joint=joint)
                        say(f"      {joint:8s} peak {chk['peak_BW']:5.1f} BW  "
                            f"-> {chk['verdict']}")
                    except KeyError:
                        pass
            except Exception as exc:
                jcf_error = f"{type(exc).__name__}: {exc}"
                say(f"      SKIPPED: {jcf_error}")
                say("      (the muscle forces above are written and unaffected)")

    manifest = {
        "trial": os.path.basename(trial_dir),
        "tier": result.tier.label,
        "confidence": round(result.confidence, 3),
        "model": str(ma.subject.model),
        "body_mass": body_mass,
        "n_muscles": len(result.muscles),
        "n_frames": len(result.times),
        "mean_abs_reserve": float(np.mean(np.abs(result.reserves))),
        "peak_abs_reserve": float(np.max(np.abs(result.reserves))),
        "smoothing": result.provenance.weights.get("delta"),
        "filter_hz": result.provenance.weights.get("filter_hz"),
        "files": [os.path.relpath(p, trial_dir) for p in written],
        "jcf": jcf_report,
        "jra_engine": jra_engine if jcf else None,
        "jcf_error": jcf_error,
        "warnings": result.provenance.warnings,
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, default=str)

    say(f"\n  -> {out_dir}")
    return {"result": result, "out_dir": out_dir, "written": written,
            "comparisons": tables, "jcf": jcf_report, "jra": jra_path,
            "jcf_error": jcf_error, "manifest": manifest}


_LSQ_STATUS = {-9: "FAILED (kept the previous frame)", -1: "infeasible", 0: "iteration limit", 1: "converged (optimality)",
               2: "converged (cost)", 3: "converged (unconstrained optimum)"}


def _write_out_log(path, result, trial_dir, model, effort, passive, max_reserve, tendon="rigid", tendon_stiffness=1.0):
    """out.log of a mew run: its settings, then one line per frame (2026-12-02)."""
    w = dict(getattr(result.provenance, "weights", None) or {})
    t = np.asarray(result.times, float)
    a = np.asarray(result.activations, float)
    f = np.asarray(result.forces, float)
    r = np.asarray(result.reserves, float) if result.reserves is not None else np.zeros((len(t), 0))
    dofs = list(result.reserve_names) if r.shape[1] else []
    sv = (result.series or {}).get("_solver")
    L = [f"mew: {os.path.basename(trial_dir)}",
         f"model: {model}",
         f"tier: {result.tier.label}   muscles: {len(result.muscles)}   frames: {len(t)}   time: {t[0]:.4f} to {t[-1]:.4f} s",
         "cost function: " + "  ".join(f"{k}={w[k]:g}" for k in ("alpha", "beta", "gamma", "delta", "zeta") if k in w)
         + f"  effort={effort}  passive={'true' if passive else 'false'}  max_reserve={max_reserve if max_reserve else 'none'}"
         + f"  tendon={tendon}" + (f" x{float(tendon_stiffness):g} stiffness" if float(tendon_stiffness or 1) != 1 else ""),
         "columns: frame, time (s), solver status, iterations, cost, largest unmatched moment (N m) and its coordinate,",
         "         sum of squared activations, highest activation and its muscle, muscles at activation >= 0.99, total muscle force (N)",
         ""]
    L.append(f"{'frame':>5} {'time':>9} {'status':<34} {'iter':>4} {'cost':>11} {'max|res|':>9} {'coordinate':<22} "
             f"{'sum a2':>8} {'max a':>6} {'muscle':<18} {'a>=.99':>6} {'sum F':>9}")
    bad = 0
    for i in range(len(t)):
        st, nit, cost = (sv[i, 0], sv[i, 1], sv[i, 2]) if sv is not None and i < len(sv) else (np.nan, np.nan, np.nan)
        stxt = _LSQ_STATUS.get(int(st), str(st)) if np.isfinite(st) else "-"
        bad += int(np.isfinite(st) and int(st) <= 0)
        if r.shape[1]:
            k = int(np.argmax(np.abs(r[i]))); rm, rn = abs(r[i, k]), dofs[k] if k < len(dofs) else ""
        else:
            rm, rn = 0.0, ""
        m = int(np.argmax(a[i]))
        L.append(f"{i:>5d} {t[i]:>9.4f} {stxt:<34} {(int(nit) if np.isfinite(nit) else 0):>4d} {cost:>11.4g} {rm:>9.3f} {rn:<22} "
                 f"{float(np.sum(a[i] ** 2)):>8.3f} {a[i, m]:>6.3f} {result.muscles[m]:<18} {int(np.sum(a[i] >= 0.99)):>6d} {float(np.sum(f[i])):>9.0f}")
    L += ["", f"frames not converged: {bad}/{len(t)}",
          f"mean |unmatched moment|: {float(np.mean(np.abs(r))) if r.size else 0:.3f} N m   peak: {float(np.max(np.abs(r))) if r.size else 0:.3f} N m",
          f"confidence: {result.confidence:.2f}"]
    for wmsg in result.provenance.warnings:
        L.append(f"! {wmsg}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    return path


#: Output names this package used BEFORE the one-quantity-per-file layout.
#: Left on disk they look like current results and would be read as such.
_LEGACY_OUTPUTS = ("MomentResidual.sto", "MuscleForces_activations.sto",
                   "MuscleForces_provenance.json")


def _prune_legacy(out_dir) -> None:
    """Remove superseded output names from a previous version of this package.

    Best effort: a filesystem that refuses the delete is not a reason to fail a
    run, and the files are this package's own output, never the user's inputs.
    """
    for name in _LEGACY_OUTPUTS:
        p = os.path.join(str(out_dir), name)
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass
