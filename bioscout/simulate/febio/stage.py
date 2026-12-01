"""``bioscout simulate febio`` -- FEBio knee contact for every trial of an iteration.

session.yaml (all keys optional; defaults shown)::

    febio:
      exe: febio4                     # or full path; FEBio Studio installs are auto-found
      model: null                     # .osim whose geometry_febio/ to use;
                                      #   default = the iteration's model_generic
      geometry: null                  # default = <model dir>/geometry_febio (built if missing)
      load_file: 2_experimental/{trial}/invivo_jcf.mot   # relative to the session
      load_frame: orthoload           # orthoload | tibia
      load_columns: {}                # override fx/fy/fz/mf/bw column names
      instants: null                  # subset of heel_strike peak1 midstance peak2 toe_off
      free_varus: false
      model_type: implant             # implant (rigid femoral comp, fixed insert) | bone
      bone: {}                        # BoneOptions overrides, e.g. {len_femur: 120, E_trabecular: 500}
      use_ik_adduction: false         # true: tilt the femur by IK knee adduction (one-condyle risk)
      E_MPa: 685
      nu: 0.46

Per trial it writes <session>/3_iterations/<iteration>/<trial>/febio/:
    <instant>/model.feb|log|xplt, contact_pressure.png, insert_result.vtu, summary.json
    summary.csv, febio.log (this stage's log; FEBio's own progress is <instant>/model.log)
"""
from __future__ import annotations

import csv
import glob
import os
import re
import shutil
import sys
import time
from pathlib import Path

import numpy as np

STAGE = "simulate febio"


def find_febio(exe="febio4"):
    """Full path of febio4: as given, Git-Bash /c/... spelling, PATH, or a FEBio Studio install."""
    p = str(exe or "febio4")
    m = re.match(r"^/([a-zA-Z])/(.*)", p)
    if m and os.name == "nt":
        p = f"{m.group(1).upper()}:/{m.group(2)}"
    if Path(p).is_file():
        return str(Path(p))
    w = shutil.which(p)
    if w:
        return w
    pats = [r"C:/Program Files/FEBio*/bin/febio4.exe",
            os.path.expanduser(r"~/AppData/Local/Programs/FEBio*/bin/febio4.exe"),
            "/Applications/FEBioStudio*.app/Contents/MacOS/febio4",
            os.path.expanduser("~/FEBioStudio*/bin/febio4")]
    for pat in pats:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[-1]
    raise FileNotFoundError(
        f"febio4 not found ({exe!r}). Install FEBio Studio (febio.org/downloads) or set "
        "febio: exe: <full path to febio4.exe> in session.yaml")


def _resolve_model(session_dir, cfg, iteration):
    fc = cfg.get("febio") or {}
    cand = fc.get("model")
    if not cand:
        it = ((cfg.get("iterations") or {}).get(iteration) or {})
        cand = it.get("model_generic")
    if not cand:
        raise ValueError("no febio.model and no model_generic for this iteration in session.yaml")
    if os.path.isabs(cand) and os.path.exists(cand):
        return Path(cand)
    md = cfg.get("models_dir") or ""
    # models_dir is project-relative; walk up from the session to find it
    d = Path(session_dir)
    for _ in range(8):
        for base in (d / md, d):
            p = (base / cand).resolve()
            if p.exists():
                return p
        d = d.parent
    raise FileNotFoundError(f"model {cand!r} (models_dir {md!r}) not found above {session_dir}")


def _side(cfg, session_dir):
    s = str((cfg.get("instrumented_side") or cfg.get("measured_side")) or "").lower()
    if s in ("l", "r"):
        return s
    tail = Path(session_dir).parent.name[-1:].lower()
    if tail in ("l", "r"):
        return tail
    raise ValueError("set instrumented_side: l | r in session.yaml for the FEBio stage")


class _Log:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, msg):
        line = f"[{STAGE}] {time.strftime('%H:%M:%S')}  {msg}"
        print(line, flush=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def run_trial(session_dir, cfg, iteration, trial, replace=False, log=print, instants=None, bones=False):
    from . import knee_contact as kc
    fc = cfg.get("febio") or {}
    session_dir = Path(session_dir)
    trial_dir = session_dir / "3_iterations" / iteration / trial
    _bone = str(fc.get("model_type", "implant")).lower() == "bone" or bones
    out = trial_dir / ("febio_bone" if _bone else "febio")
    if (out / "summary.csv").exists() and not replace and not instants:
        log(f"{iteration}/{trial}: febio/summary.csv exists -- skipped (--replace to redo)")
        return "skipped"
    side = _side(cfg, session_dir)
    exe = find_febio(fc.get("exe", "febio4"))
    osim = _resolve_model(session_dir, cfg, iteration)
    geom = Path(fc["geometry"]) if fc.get("geometry") else osim.parent / "geometry_febio"
    if not (geom / f"femoral_cond_{side}_tet.vtu").exists():
        log(f"building FEBio geometry for {osim.name} -> {geom} (once)")
        from .geometry import run as build_geometry
        build_geometry(osim, geom, bodies=[f"femoral_cond_{side}", f"tibial_plat_{side}"], do_tet=True)
    ik_path = trial_dir / "external_biomechanics" / "joint_angles.mot"
    load_path = session_dir / str(fc.get("load_file", "2_experimental/{trial}/invivo_jcf.mot")).format(trial=trial)
    for p in (ik_path, load_path):
        if not p.exists():
            raise FileNotFoundError(p)

    lm = kc.LoadMap(frame=fc.get("load_frame", "orthoload"),
                    columns={**kc.DEFAULT_COLUMNS, **(fc.get("load_columns") or {})})
    L = kc.load_to_tibial(load_path, side, lm)
    inst = kc.pick_instants(L["time"], np.linalg.norm(L["F"], axis=1))
    want = instants or fc.get("instants")
    if want:
        inst = {k: v for k, v in inst.items() if k in want}
    ik = kc.read_mot(ik_path)
    ang = lambda c, t: np.radians(np.interp(t, ik["time"], ik[c]))
    bone = str(fc.get("model_type", "implant")).lower() == "bone" or bones
    if bone:
        from . import bone_model as bm
        bo = (fc.get("bone") or {})
        bopt = bm.BoneOptions(free_varus=bool(fc.get("free_varus", False)),
                              **{k: v for k, v in bo.items() if k in bm.BoneOptions.__dataclass_fields__})
        # the bone model uses its own, coarser geometry (2.5 mm on the implant parts instead
        # of 1.2 mm): ~4x fewer elements. Bone loading is insensitive to it; insert pressure
        # maps should come from the implant-only model (fine mesh).
        edge = float(bo.get("implant_edge_mm", 2.5))
        geom = Path(fc["bone_geometry"]) if fc.get("bone_geometry") else \
            osim.parent / f"geometry_febio_bone_{edge:g}mm"
        if not all((geom / n).exists() for n in (f"{side}_femur_tet.vtu", f"tibia_{side}_tet.vtu",
                                                  f"femoral_cond_{side}_tet.vtu", f"tibial_plat_{side}_tet.vtu")):
            log(f"building bone-model geometry -> {geom} (once, ~1 min)")
            from .geometry import run as build_geometry
            build_geometry(osim, geom, bodies=[f"femur_{side}", f"tibia_{side}",
                                               f"femoral_cond_{side}", f"tibial_plat_{side}"],
                           edge=0.004, edge_map={"fem_cond.vtp": edge / 1000, "tib_plat.vtp": edge / 1000},
                           do_tet=True)
    opt = kc.FEOptions(free_varus=bool(fc.get("free_varus", False)),
                       E_uhmwpe=float(fc.get("E_MPa", 685.0)), nu_uhmwpe=float(fc.get("nu", 0.46)))

    log(f"{iteration}/{trial}: side={side}  model={osim.name}  febio={exe}")
    log(f"{iteration}/{trial}: instants {', '.join('%s@%.3fs' % (k, v['time']) for k, v in inst.items())}")
    rows = []
    for name, v in inst.items():
        t, i = v["time"], v["index"]
        qa, qd_ik = ang(f"knee_angle_{side}", t), ang(f"knee_adduction_{side}", t)
        # IK adduction tilts the rigid femur onto ONE condyle (varus/valgus is fixed in
        # the FE model, and GPK's knee splines are not fitted to these implant surfaces),
        # so by default the component is placed at 0 adduction and seats on both condyles.
        qd = qd_ik if fc.get("use_ik_adduction", False) else 0.0
        log(f"  {name}: knee {np.degrees(qa):.1f} deg (IK adduction {np.degrees(qd_ik):.1f} deg, "
            f"{'used' if fc.get('use_ik_adduction', False) else 'not used'}), |F| {np.linalg.norm(L['F'][i]):.0f} N "
            f"-- solving (progress: {out / name / 'model.log'})")
        t0 = time.time()
        if bone:
            info = bm.run_instant(out / name, geom, osim, side, qa, qd, L["F"][i], L["M_frontal"][i],
                                  opt=bopt, exe=exe, label=f"{session_dir.parent.name} {trial} {name}", log=log)
        else:
            info = kc.run_instant(out / name, geom, osim, side, qa, qd, L["F"][i], L["M_frontal"][i],
                                  opt=opt, exe=exe, label=f"{session_dir.parent.name} {trial} {name}")
        ok = bool(info.get("febio", {}).get("ok"))
        log(f"  {name}: {'OK' if ok else 'FAILED'} ({(time.time() - t0) / 60:.1f} min)"
            + (f"  peak {info['peak_pressure_MPa']:.1f} MPa, area {info['contact_area_mm2']:.0f} mm2, "
               f"medial {100 * info['medial_fraction']:.0f} %" if ok else ""))
        if ok and not 0.05 < info["medial_fraction"] < 0.95:
            log(f"  {name}: WARNING single-condyle contact (medial {100 * info['medial_fraction']:.0f} %)"
                " -- check adduction / load frame (febio: load_frame, use_ik_adduction)")
        if bone and ok:
            for pn, pv_ in (info.get("parts") or {}).items():
                for kk, vv in pv_.items():
                    info[f"{pn}_{kk}"] = vv
        rows.append(dict(instant=name, time=t, ok=ok, **{k: info.get(k) for k in (
            "knee_angle_deg", "peak_pressure_MPa", "mean_pressure_MPa", "contact_area_mm2",
            "medial_fraction", "force_medial_N", "force_lateral_N", "contact_force_total_N",
            "peak_vonmises_MPa", "p99_vonmises_MPa", "peak_max_principal_strain",
            "peak_min_principal_strain")},
                         **({k: v for k, v in info.items() if k.startswith(("femur_", "tibia_", "tray_", "insert_", "femoral_"))
                             and isinstance(v, float)} if bone else {})))
        with open(out / "summary.csv", "w", newline="") as f:
            keys = list(dict.fromkeys(k for r in rows for k in r))
            w = csv.DictWriter(f, keys); w.writeheader(); w.writerows(rows)
    return "ok" if all(r["ok"] for r in rows) else "failed"


def run(session, iterations=None, trials=None, replace=False, instants=None, bones=False):
    """Entry for the CLI: ``session`` is a bioscout Session."""
    cfg = session._cfg
    its = iterations or session.iterations
    bad = 0
    for it in its:
        names = trials or [t for t, m in (cfg.get("trials") or {}).items()
                           if str((m or {}).get("type", "")).lower() != "static"]
        for tr in names:
            log = _Log(Path(session.path) / "3_iterations" / it / tr / "febio" / "febio.log")
            try:
                r = run_trial(session.path, cfg, it, tr, replace=replace, log=log, instants=instants, bones=bones)
                bad += r == "failed"
            except Exception as e:                                  # noqa: BLE001
                bad += 1
                log(f"{it}/{tr}: FAILED -- {type(e).__name__}: {e}")
    return 1 if bad else 0
