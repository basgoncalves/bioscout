"""bioscout.simulate.moco.cli -- `bioscout simulate moco check` and `bioscout simulate moco run <trial>`."""
from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Optional, Sequence

from .config import MocoConfig
from . import runner
from .io import read_sto


def _moco_dir(trial_dir: str) -> str:
    """muscle_forces/moco, or a pre-3.3.0 <trial>/moco that is still there."""
    from bioscout.simulate.mf_files import pick as _mfp
    return _mfp(os.path.join(trial_dir, "muscle_forces", "moco"))


def _from_setup(trial_dir: str, tag: str, key: str) -> Optional[str]:
    """A path from the trial's OpenSim SO setup (model, external loads), resolved."""
    from bioscout.simulate.mf_files import pick as _mfp
    f = _mfp(os.path.join(trial_dir, "muscle_forces", "so", "setup_SO.xml"))
    if not os.path.isfile(f):
        return None
    m = re.search(rf"<{tag}>(.*?)</{tag}>", open(f, errors="replace").read())
    if not m or not m.group(1).strip():
        return None
    return os.path.abspath(os.path.join(os.path.dirname(f), m.group(1).strip().replace("\\", os.sep)))


def _emg_map_from_session(trial_dir: str):
    """session.yaml emg_map of the session the trial belongs to (3_iterations/<arm>/<trial> -> session)."""
    import yaml
    p = os.path.abspath(trial_dir)
    for _ in range(4):
        p = os.path.dirname(p)
        f = os.path.join(p, "session.yaml")
        if os.path.isfile(f):
            return (yaml.safe_load(open(f)) or {}).get("emg_map") or {}
    return {}


def config_for_trial(trial_dir: str, out_dir: Optional[str] = None, model: Optional[str] = None,
                     time: Optional[Sequence[float]] = None, emg: Optional[str] = None, **kw) -> MocoConfig:
    """MocoConfig from a BioScout trial folder (inputs from its IK and SO setup)."""
    trial_dir = os.path.abspath(trial_dir)
    ik = os.path.join(trial_dir, "external_biomechanics", "joint_angles.mot")
    if not os.path.isfile(ik):
        raise FileNotFoundError(f"missing {ik} (run IK first)")
    model = model or _from_setup(trial_dir, "model_file", "model")
    grf = _from_setup(trial_dir, "external_loads_file", "grf")
    if not model or not os.path.isfile(model):
        raise FileNotFoundError("no model -- pass --model (the scaled .osim, not *_condylesfree)")
    if not grf or not os.path.isfile(grf):
        raise FileNotFoundError("no external loads file found from muscle_forces/so/setup_SO.xml")
    if not time:
        _, t, _ = read_sto(ik)
        dt = float(t[1] - t[0]) if len(t) > 1 else 0.0
        time = (float(t[0]) + dt, float(t[-1]) - dt)   # Moco's filtered kinematics end slightly early
    cfg = MocoConfig(model_path=os.path.abspath(model), ik_file=ik, grf_file=grf, time=list(time),
                     out_path=out_dir or os.path.join(trial_dir, "muscle_forces", "moco"), trial_dir=trial_dir, **kw)
    if emg:
        cfg.emg_file = os.path.abspath(emg)
        cfg.emg_map = _emg_map_from_session(trial_dir)
    return cfg


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="bioscout simulate moco",
                                description="Muscle redundancy with OpenSim Moco (MocoInverse): effort + EMG + JCF.")
    sub = p.add_subparsers(dest="action")
    sub.add_parser("check", help="are OpenSim Moco and its CasADi solver available?")
    q = sub.add_parser("post", help="JRA + figures for an existing solve (<trial>/moco)")
    q.add_argument("trial")
    q.add_argument("--out", help="Moco folder (default: <trial>/moco)")
    r = sub.add_parser("run", help="solve one trial")
    r.add_argument("trial", help="trial folder (3_iterations/<arm>/<trial>)")
    r.add_argument("--model", help="scaled .osim (default: from muscle_forces/so/setup_SO.xml)")
    r.add_argument("--time", nargs=2, type=float, metavar=("T0", "T1"))
    r.add_argument("--side", default="r", choices=("r", "l"), help="leg whose muscles are solved")
    r.add_argument("--out", help="output folder (default: <trial>/moco)")
    r.add_argument("--mesh", type=float, default=0.02, help="mesh interval (s)")
    r.add_argument("--w-effort", type=float, default=1.0)
    r.add_argument("--emg", help="normalised EMG .mot -> EMG tracking (emg_map from session.yaml)")
    r.add_argument("--w-emg", type=float, default=1.0, help="EMG tracking weight (with --emg)")
    r.add_argument("--w-jcf", type=float, default=0.0, help="joint reaction weight (0 = off; ~1e-3 for the hip)")
    r.add_argument("--jcf-joint", default="hip", help="joint name without side (hip, knee, ...)")
    r.add_argument("--passive", action="store_true", help="keep passive fibre force")
    r.add_argument("--no-post", action="store_true", help="skip the JRA + figures after the solve")
    r.add_argument("--replace", action="store_true")
    ns = p.parse_args(list(argv) if argv is not None else sys.argv[1:])
    if not ns.action:
        p.print_help()
        return 0
    if ns.action == "check":
        st = runner.check()
        for k, v in st.items():
            print(f"{k:14s}: {v or 'NOT FOUND'}")
        return 0 if st.get("moco") else 1
    if ns.action == "post":
        from .post import post as _post
        md = os.path.abspath(ns.out or _moco_dir(ns.trial))
        cfg = MocoConfig.from_json(os.path.join(md, "moco_config.json"))
        cfg.out_path, cfg.trial_dir = md, os.path.abspath(ns.trial)
        try:                                     # live results page (bioscout.plot.live)
            from bioscout.utils.shared import trial_header as _th
            from bioscout.plot import live as _live
            _th(cfg.trial_dir)
            _live.step(cfg.trial_dir, "Moco post")
        except Exception:                        # noqa: BLE001
            pass
        for k, v in sorted(_post(cfg, cfg.trial_dir).items()):
            print(f"  {k:14s} {v}")
        return 0
    cfg = config_for_trial(ns.trial, out_dir=ns.out, model=ns.model, time=ns.time, emg=ns.emg,
                           side=ns.side, mesh_interval=ns.mesh, w_effort=ns.w_effort,
                           w_emg=ns.w_emg if ns.emg else 0.0, w_jcf=ns.w_jcf, jcf_joint=ns.jcf_joint,
                           passive=ns.passive)
    if ns.no_post:
        cfg.trial_dir = ""
    try:                                         # live results page (bioscout.plot.live)
        from bioscout.utils.shared import trial_header as _th
        from bioscout.plot import live as _live
        _th(cfg.trial_dir or ns.trial)
        _live.step(cfg.trial_dir or ns.trial, "Moco")
    except Exception:                            # noqa: BLE001
        pass
    files = runner.run(cfg, replace=ns.replace)
    for k, v in sorted(files.items()):
        print(f"  {k:12s} {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
