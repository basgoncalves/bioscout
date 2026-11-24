"""bioscout.simulate.moco.config -- everything one Moco run needs, saved next to its results."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence


@dataclass
class MocoConfig:
    model_path: str                       # scaled .osim (NOT the condylesfree JRA model)
    ik_file: str                          # joint_angles.mot
    grf_file: str                         # ExternalLoads .xml (GRF.xml)
    time: Sequence[float]                 # [t0, t1]
    out_path: str                         # results folder (default <trial>/muscle_forces/moco)
    trial_dir: str = ""                   # the trial folder: enables JRA + figures after the solve (post.py)
    jra_model: str = ""                   # model for the JRA (default model_path; bioscout frees the condyle hinges)
    side: str = "r"                       # leg whose muscles are solved; the other leg -> strong reserves
    # objective weights
    w_effort: float = 1.0                 # sum of squared excitations (MocoInverse default goal)
    w_emg: float = 0.0                    # EMG tracking (0 = off)
    w_jcf: float = 0.0                    # joint reaction load of jcf_joint (0 = off)
    jcf_joint: str = "hip"                # joint path /jointset/<jcf_joint>_<side>
    jcf_frame: str = ""                   # expressed in (default: the child body, e.g. /bodyset/femur_<side>)
    # EMG
    emg_file: Optional[str] = None        # normalised EMG .mot (0..1)
    emg_map: Dict[str, List[str]] = field(default_factory=dict)   # channel -> muscles
    emg_scale: Optional[Sequence[float]] = None   # free scale per muscle, e.g. (0.5, 2.0). OFF by default:
                                                  # MocoControlTrackingGoal scale factors crash OpenSim 4.6 (segfault, 2026-11-23)
    # model
    reserve_leg: float = 1.0              # N*m, optimal force of the solved leg's reserves
    reserve_strong: float = 1000.0        # other leg / pelvis / lumbar
    passive: bool = False                 # keep passive fibre force
    lowpass: float = 6.0                  # Hz, IK low-pass (as OpenSim SO)
    # solver
    mesh_interval: float = 0.02           # s
    max_iterations: int = 3000
    tolerance: float = 1e-3

    def to_json(self, path: Optional[str] = None) -> str:
        path = path or os.path.join(self.out_path, "moco_config.json")
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(asdict(self), fh, indent=2, default=list)
        return path

    @classmethod
    def from_json(cls, path: str) -> "MocoConfig":
        with open(path) as fh:
            d = json.load(fh)
        from dataclasses import fields
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})

    def as_dict(self) -> dict:
        return asdict(self)
