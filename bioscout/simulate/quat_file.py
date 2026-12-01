"""body_orientations.sto writer -- plain numpy, used by both engines' IK (no OpenSim, no pyosim)."""
import numpy as np


def write_quaternions(path, t, R_by_body):
    """body_orientations.sto: time, <body>_qw, _qx, _qy, _qz per body (body -> ground), from rotation
    matrices (n, 3, 3). Signs are kept continuous in time so the pages can interpolate the columns."""
    cols, data = ["time"], [np.asarray(t, float)]
    for b, R in R_by_body.items():
        R = np.asarray(R, float)
        w = np.sqrt(np.maximum(0.0, 1 + R[:, 0, 0] + R[:, 1, 1] + R[:, 2, 2])) / 2
        x = np.sqrt(np.maximum(0.0, 1 + R[:, 0, 0] - R[:, 1, 1] - R[:, 2, 2])) / 2
        y = np.sqrt(np.maximum(0.0, 1 - R[:, 0, 0] + R[:, 1, 1] - R[:, 2, 2])) / 2
        z = np.sqrt(np.maximum(0.0, 1 - R[:, 0, 0] - R[:, 1, 1] + R[:, 2, 2])) / 2
        x = np.copysign(x, R[:, 2, 1] - R[:, 1, 2]); y = np.copysign(y, R[:, 0, 2] - R[:, 2, 0]); z = np.copysign(z, R[:, 1, 0] - R[:, 0, 1])
        q = np.column_stack([w, x, y, z])
        q /= np.linalg.norm(q, axis=1)[:, None]
        for i in range(1, len(q)):                           # q and -q are the same rotation: no sign jumps
            if np.dot(q[i], q[i - 1]) < 0:
                q[i] = -q[i]
        for k, a in enumerate(("qw", "qx", "qy", "qz")):
            cols.append(f"{b}_{a}"); data.append(q[:, k])
    D = np.column_stack(data)
    with open(path, "w", newline="\n") as fh:
        fh.write(f"Body orientations in ground (quaternions)\nversion=1\nnRows={len(D)}\nnColumns={len(cols)}\ninDegrees=no\nendheader\n")
        fh.write("\t".join(cols) + "\n")
        for r in D:
            fh.write("\t".join(f"{v:.6f}" for v in r) + "\n")
    return path
