"""bioscout.simulate.moco -- muscle redundancy with OpenSim Moco (replaces the MATLAB MRS wrapper, 2026-11-23).

    from bioscout.simulate.moco import MocoConfig, run
    cfg = MocoConfig(model_path=..., ik_file=..., grf_file=..., time=[t0, t1], side="r",
                     out_path=".../muscle_forces/moco", w_emg=1.0, w_jcf=1e-3,
                     emg_file=".../emg_filtered_normalised.mot", emg_map={channel: [muscles]})
    run(cfg)

MocoInverse (direct collocation, CasADi, inside the `opensim` package -- no MATLAB):
    min  w_effort * sum e^2  +  w_emg * sum_EMG (e - s*EMG)^2  +  w_jcf * |JCF of jcf_joint|^2
    s.t. muscles + reserves reproduce the IK kinematics with the measured GRF
Command line: `bioscout simulate moco check` / `bioscout simulate moco run TRIAL ...`.
"""
from .config import MocoConfig            # noqa: F401
from .runner import run, check, build_model   # noqa: F401
from .io import write_sto                 # noqa: F401

__all__ = ["MocoConfig", "run", "check", "build_model", "write_sto"]
