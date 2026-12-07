"""bioscout.simulate.moco.post -- after a Moco solve: muscle moments, JRA and figures, like after SO.

For a trial folder <trial> (3_iterations/<it>/<trial>) and its Moco results in <trial>/muscle_forces/moco:
    muscle_forces/moco/_MuscleMoments_<dof>.sto  force x moment arm per muscle
    muscle_forces/moco/muscle_moments_<side>.png muscle-group moment stacks + reserves vs ID (same figure as after SO)
    muscle_forces/moco/moco_force_jra.sto        moco_force + zero columns for muscles not solved (JRA input)
    muscle_forces/moco/muscle_moments.csv        RMSE / peak reserve per coordinate, % of the ID range
    muscle_forces/muscle_moments_moco.png (+ _compare.png, muscle_moments.csv)   summary (bioscout.simulate.mf_files)
    joint_contact_forces/setup_JRA_moco.xml OpenSim JointReaction setup (Moco forces)
    joint_contact_forces/jra_moco.sto       joint reaction loads
    joint_contact_forces/contributions/moco.sto/.png   muscle-group contributions (as for SO)
    joint_contact_forces/jra_moco.png       |JCF| per joint (BW), right + left, in vivo when available
    joint_contact_forces/jra_compare.png    every solver's JCF (bioscout.plot.jra_compare)
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from .io import read_sto, write_sto

MOCO_FORCE = "moco_force.sto"
JRA_JOINTS = (("hip", ("hip_{s}_on_femur_{s}",)),
              ("knee", ("tibial_plat_weld_{s}_on_tibia_{s}", "walker_knee_{s}_on_tibia_{s}", "knee_{s}_on_tibia_{s}")),
              ("ankle", ("ankle_{s}_on_talus_{s}",)))


def muscle_moments(trial: str, moco_dir: Optional[str] = None, log=print, side: str = "r") -> List[str]:
    """muscle_forces/moco/_MuscleMoments_<dof>.sto (force x moment arm) +
    muscle_moments_<side>.png and muscle_moments.csv in moco_dir; then the
    muscle_forces/ summary (muscle_moments_moco.png, compare, csv)."""
    from bioscout.simulate import mf_files as _mf
    trial = Path(trial).resolve()
    md = Path(moco_dir or trial / _mf.method_dir("moco"))
    labs, t, F = read_sto(str(md / MOCO_FORCE))
    ma = trial / "muscle_analysis"
    for f in sorted(ma.glob("_MuscleAnalysis_MomentArm_*.sto")):
        dof = f.stem.replace("_MuscleAnalysis_MomentArm_", "")
        mlab, mt, MA = read_sto(str(f))
        cols = [m for m in labs if m in mlab]
        if not cols:
            continue
        mom = np.column_stack([F[:, labs.index(m)] * np.interp(t, mt, MA[:, mlab.index(m)]) for m in cols])
        if not np.any(np.abs(mom) > 1e-6):
            continue
        write_sto(str(md / _mf.MOMENTS.format(dof=dof)), t, cols, mom, "muscle_moments_moco")
    figs = []
    try:
        from bioscout.plot import muscle_moments_task as _mmt
        figs = _mmt.muscle_moments(trial, sides=[side], out_dir=md, log=None, method="moco")
        rows = _mmt.moment_rows(trial, "moco")
        if rows:
            import pandas as pd
            pd.DataFrame(rows).to_csv(md / _mf.SUMMARY_CSV, index=False)
        if md == trial / _mf.method_dir("moco"):
            figs += _mf.summarise(str(trial), log=None)
    except Exception as e:                                   # noqa: BLE001
        if log:
            log(f"[Moco] [Warning] muscle-moment figure failed: {type(e).__name__}: {e}")
    return [str(p) for p in figs]


def _reserve_set(labels, path):
    """ForceSet .xml with a CoordinateActuator per <coord>_reserve column (forces come from the file)."""
    acts = "".join(
        f"""      <CoordinateActuator name="{n}">
         <coordinate>{n[:-len('_reserve')]}</coordinate>
         <optimal_force>1</optimal_force>
         <min_control>-inf</min_control>
         <max_control>inf</max_control>
      </CoordinateActuator>
""" for n in labels if n.endswith("_reserve"))
    Path(path).write_text(f'<?xml version="1.0" encoding="UTF-8" ?>\n<OpenSimDocument Version="40000">\n'
                          f'   <ForceSet name="moco_reserves">\n      <objects>\n{acts}      </objects>\n'
                          f'   </ForceSet>\n</OpenSimDocument>\n')
    return path


def jra(trial: str, model: str, grf_file: str, moco_dir: Optional[str] = None, log=print,
        out_dir: Optional[str] = None) -> Optional[str]:
    """OpenSim JointReaction with the Moco forces -> joint_contact_forces/jra_moco.sto
    (``out_dir``: a sensitivity run's own folder -> <out_dir>/JRA_ReactionLoads.sto, 2026-12-04)."""
    from bioscout.simulate import opensim as _os
    trial = Path(trial).resolve()
    md = Path(moco_dir or trial / "muscle_forces" / "moco")
    jd0 = trial / "joint_contact_forces"
    jd = Path(out_dir) if out_dir else jd0
    jd.mkdir(parents=True, exist_ok=True)
    labs, t, F = read_sto(str(md / MOCO_FORCE))
    # muscles missing from the forces file (the other leg, removed for the solve) would otherwise get
    # the model's default force in the JRA (hip ~270 BW) -> write them as zero
    import opensim as osim
    # every actuator of the model (muscles, and any reserves/residuals it already carries) that Moco did
    # not solve -> zero; reserves the model already has are not added again (duplicate names)
    _m = osim.Model(model)
    fs = _m.getForceSet()
    names = [fs.get(i).getName() for i in range(fs.getSize())
             if osim.Actuator.safeDownCast(fs.get(i)) is not None]
    del _m, fs
    miss = [n for n in names if n not in labs]
    ff = write_sto(str(md / "moco_force_jra.sto"), t, list(labs) + miss,
                   np.hstack([F, np.zeros((len(t), len(miss)))]), "moco_force_jra")
    act = _reserve_set([n for n in labs if n not in names], str(md / "moco_reserves.xml"))
    # coordinates over the Moco window only (the JRA runs over the coordinates file's time range)
    clabs, ct, C = read_sto(str(trial / "external_biomechanics" / "joint_angles.mot"))
    keep = (ct >= t[0] - 1e-9) & (ct <= t[-1] + 1e-9)
    with open(trial / "external_biomechanics" / "joint_angles.mot") as fh:
        deg = "inDegrees=yes" in fh.read(600).replace(" ", "")
    ik = write_sto(str(md / "moco_coordinates.mot"), ct[keep], clabs, C[keep], "coordinates", in_degrees=deg)
    setup = jd / "setup_JRA_moco.xml"
    tmpl = next(iter(sorted(jd0.glob("setup_JRA_SO*.xml"))), None) or next(iter(sorted(jd0.glob("setup_JRA*.xml"))), None)
    if tmpl and tmpl != setup:
        shutil.copy2(tmpl, setup)            # run_jra edits an existing setup
    from bioscout.simulate import jra_files as _jrf
    out = jd / ("JRA_ReactionLoads.sto" if out_dir else _jrf.output("moco"))
    _os.run_jra(osim_modelPath=model, ik_output=ik, grf_xml=grf_file,
                setup_xml=str(jd / "setup_JRA_moco.xml"), actuators=[os.path.abspath(act)],
                muscle_force_path=ff, saveFileName=str(out))
    return str(out) if out.exists() else None


def _mag(path, side, bw):
    labs, t, a = read_sto(path)
    out = {}
    for name, pres in JRA_JOINTS:
        for pre in pres:
            pre = pre.format(s=side)
            cols = [labs.index(pre + f"_in_{pre.split('_on_')[1]}_f{c}") for c in "xyz"
                    if pre + f"_in_{pre.split('_on_')[1]}_f{c}" in labs]
            if len(cols) == 3:
                out[name] = np.linalg.norm(a[:, cols], axis=1) / bw
                break
    return t, out


def _analyse(trial: Path):
    """The trial as bioscout's Analyse, bound the way the session binds it (shared
    experimental inputs, side, body mass); a bare Analyse(trial) if no session."""
    it = trial.parent
    ses = it.parent.parent if it.parent.name == "3_iterations" else None
    if ses is not None and (ses / "session.yaml").is_file():
        from bioscout.session.recording import Session
        return Session(str(ses)).iteration(it.name).trial(trial.name)
    from bioscout.core.analysis import Analyse
    return Analyse(str(trial))


def plot_jra(trial: str, side: str = None, mass: float = None, log=print) -> List[str]:
    """joint_contact_forces/jra_moco.png (right + left, in vivo when the trial has it)
    (+ jra_compare.png, every solver) -- the same figure code as
    jra_so.png (Analyse.plot_jra_comparison).

    Moco solves ONE leg's muscles (cfg.side); the other leg's muscles are zero in
    moco_force_jra.sto, so its contact forces carry GRF/inertia only."""
    from bioscout.simulate import jra_files as _jrf
    trial = Path(trial).resolve()
    jd = trial / _jrf.DIR
    f = jd / _jrf.output("moco")
    if not f.exists():
        return []
    a = _analyse(trial)
    out = []
    p = a.plot_jra_comparison(
        so_only=True, primary=str(f), labels=("Moco", ""), sides="both",
        save_path=str(jd / _jrf.figure("moco")),
        title="Joint Reaction (Contact) Forces: Moco")
    if p:
        out.append(p[0])
    for x in out:
        log(f"[Moco] figure -> {x}")
    return out


def contributions(cfg, trial: str, mass: float, log=print, n_jobs=None) -> Optional[str]:
    """Muscle-group contributions to the Moco JCF (same superposition as for SO):
    joint_contact_forces/contributions/moco.sto + .png. Needs jra() first."""
    from bioscout.core import jcf_contributions as _jc
    from bioscout.simulate import jra_files as _jrf
    from bioscout import settings as _st
    trial = Path(trial).resolve()
    md, jd = Path(cfg.out_path), trial / "joint_contact_forces"
    forces, ik, setup = md / "moco_force_jra.sto", md / "moco_coordinates.mot", jd / "setup_JRA_moco.xml"
    for f in (forces, ik, setup):
        if not f.exists():
            raise FileNotFoundError(f"{f} (run the JRA first)")
    model = cfg.jra_model or cfg.model_path
    jcols = {f"{j}_{cfg.side}": c for j, c in
             _st.BatchSettings.JRA_COLUMNS(Path(model).stem, cfg.side).items()}
    sto = _jrf.ensure_parent(str(jd / _jrf.contributions("moco", "sto")))
    # scratch for the one-JRA-per-muscle-group runs: in the system temp folder, not
    # the trial (a leftover after a crash or a locked handle cluttered joint_contact_forces/)
    work = Path(tempfile.mkdtemp(prefix="bioscout_contrib_moco_"))
    fs = [str(md / "moco_reserves.xml")]
    df = _jc.decompose(model_path=model, ik_file=str(ik), grf_xml=cfg.grf_file, forces_file=str(forces),
                       out_dir=str(work), jra_columns=jcols, replace=True, setup_template=str(setup),
                       log=log, n_jobs=n_jobs, force_set=fs)
    closure = df.attrs.get("closure")
    try:
        _df = _jc.split_reserves(model_path=model, ik_file=str(ik), grf_xml=cfg.grf_file,
                                 forces_file=str(forces), out_dir=str(work), jra_columns=jcols,
                                 setup_template=str(setup), replace=True, log=log, force_set=fs)
        if _df is not None:
            df = _df
    except Exception as e:                                   # noqa: BLE001
        log(f"[Moco] [Warning] reserve split of the contributions failed: {e}")
    try:
        _df = _jc.split_ligaments(model_path=model, ik_file=str(ik), grf_xml=cfg.grf_file,
                                  forces_file=str(forces), out_dir=str(work), jra_columns=jcols,
                                  setup_template=str(setup), log=log, force_set=fs)
        if _df is not None:
            df = _df
            _jc.ligament_moments(model, str(ik), str(Path(trial) / "muscle_analysis" / "_LigamentMoments.sto"), log=log)
    except Exception as e:                                   # noqa: BLE001
        log(f"[Moco] [Warning] ligament split of the contributions failed: {e}")
    bw = 9.81 * mass
    _jc.write_contributions_sto(df, sto, body_weight=bw, closure=closure)
    shutil.rmtree(work, ignore_errors=True)
    try:
        _jc.plot_contribution_stack(df, save=str(jd / _jrf.contributions("moco", "png")), body_weight=bw,
                                    title=f"{trial.name} - MOCO contributions to the joint contact force",
                                    measured=_jc._measured_for(sto))
    except Exception as e:                                   # noqa: BLE001
        log(f"[Moco] [Warning] contributions figure failed: {e}")
    return sto


def _mass(cfg, trial):
    """session.yaml body_mass (what SO's figures use), else the model's mass."""
    try:
        import yaml
        y = Path(trial).resolve().parents[2] / "session.yaml"
        m = (yaml.safe_load(y.read_text(encoding="utf-8")) or {}).get("body_mass") if y.exists() else None
        if m:
            return float(m)
    except Exception:                                        # noqa: BLE001
        pass
    import opensim as osim
    m = osim.Model(cfg.model_path)
    return m.getTotalMass(m.initSystem())


def post(cfg, trial: str, log=print) -> Dict[str, object]:
    """Everything after the solve. Each step is independent: a failure is logged, not raised."""
    out: Dict[str, object] = {}
    md = cfg.out_path
    try:
        out["muscle_moments"] = muscle_moments(trial, md, log, cfg.side)
    except Exception as e:                                   # noqa: BLE001
        log(f"[Moco] [Warning] muscle moments failed: {type(e).__name__}: {e}")
    try:
        out["jra"] = jra(trial, cfg.jra_model or cfg.model_path, cfg.grf_file, md, log)
    except Exception as e:                                   # noqa: BLE001
        log(f"[Moco] [Warning] JRA failed: {type(e).__name__}: {e}")
    mass = None
    try:
        mass = _mass(cfg, trial)
        out["jra_png"] = plot_jra(trial, cfg.side, mass, log)
    except Exception as e:                                   # noqa: BLE001
        log(f"[Moco] [Warning] JRA figure failed: {type(e).__name__}: {e}")
    try:
        out["contributions"] = contributions(cfg, trial, mass or _mass(cfg, trial), log)
    except Exception as e:                                   # noqa: BLE001
        log(f"[Moco] [Warning] contributions failed: {type(e).__name__}: {e}")
    return out
