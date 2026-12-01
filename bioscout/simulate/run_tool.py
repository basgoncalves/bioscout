"""``bioscout simulate run-tool SETUP.xml [SETUP.xml ...] [--engine opensim|pyosim]``

Run a standard OpenSim tool setup file, as ``opensim-cmd run-tool`` does: the root element
of the setup names the tool, and every path in it is relative to the setup file's folder.
No session, no session.yaml, no summary pages -- only the tool.

    engine opensim (default)   every tool OpenSim has (IK, ID, Analyze, Scale, RRA, CMC,
                               Forward, IMU placer / IMU IK): the setup is loaded into the
                               OpenSim tool and run
    engine pyosim              bioscout's own engine, no OpenSim: InverseKinematicsTool and
                               InverseDynamicsTool; any other tool stops before writing anything

The two engines are never mixed (CLAUDE.md): each branch imports only its own.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import xml.etree.ElementTree as ET

OPENSIM_TOOLS = ("InverseKinematicsTool", "InverseDynamicsTool", "AnalyzeTool", "ScaleTool", "RRATool",
                 "CMCTool", "ForwardTool", "IMUPlacer", "IMUInverseKinematicsTool")
PYOSIM_TOOLS = ("InverseKinematicsTool", "InverseDynamicsTool")


def tool_of(setup):
    """(tool element name, element) of an OpenSim setup file."""
    root = ET.parse(setup).getroot()
    el = root[0] if root.tag == "OpenSimDocument" and len(root) else root
    return el.tag, el


def _resolve(txt, base):
    txt = (txt or "").strip()
    if not txt or txt.lower() == "unassigned":
        return None
    return txt if os.path.isabs(txt) else os.path.normpath(os.path.join(base, txt))


def _time_range(txt):
    try:
        a, b = (float(x) for x in (txt or "").split()[:2])
        return (a, b)
    except Exception:                                            # noqa: BLE001
        return None


# ------------------------------------------------------------------ OpenSim --
def _run_opensim(setup, tool):
    try:
        import opensim as osim
    except ImportError as e:
        raise RuntimeError(f"OpenSim is not installed in this Python ({sys.executable}): {e}. "
                           f"Activate the environment that has it, or use --engine pyosim (IK / ID).") from None
    if tool not in OPENSIM_TOOLS or not hasattr(osim, tool):
        raise NotImplementedError(f"{tool}: not a tool run-tool knows ({', '.join(OPENSIM_TOOLS)})")
    cwd = os.getcwd()
    os.chdir(os.path.dirname(setup))          # relative paths in the setup are relative to its folder
    try:
        obj = getattr(osim, tool)(os.path.basename(setup))
        ok = obj.run()
    finally:
        os.chdir(cwd)
    if ok is False:
        raise RuntimeError(f"{tool}.run() returned false (see OpenSim's messages above / opensim.log)")


# ------------------------------------------------------------------- pyosim --
def _pyosim_model(path):
    from bioscout.pyosim.model import Model
    return Model(path)        # an OpenSim 3.x model is upgraded to <name>_v4.osim on load


def _run_pyosim(setup, tool, el):
    if tool not in PYOSIM_TOOLS:
        raise NotImplementedError(f"{tool}: pyosim runs {' and '.join(PYOSIM_TOOLS)} from a setup file; "
                                  f"use --engine opensim for this one")
    base = os.path.dirname(setup)
    model_path = _resolve(el.findtext("model_file"), base)
    if not model_path or not os.path.isfile(model_path):
        raise FileNotFoundError(f"<model_file> not found: {model_path or '(empty)'} (pyosim needs it in the setup)")
    model = _pyosim_model(model_path)
    # same file names as OpenSim, but in <results_directory>/pyosim/: the two engines never overwrite
    # each other's results (CLAUDE.md: OpenSim output stays exactly as OpenSim produced it)
    out_dir = os.path.join(_resolve(el.findtext("results_directory"), base) or base, "pyosim")
    if tool == "InverseKinematicsTool":
        from bioscout.pyosim import ik as _ik
        trc = _resolve(el.findtext("marker_file"), base)
        if not trc or not os.path.isfile(trc):
            raise FileNotFoundError(f"<marker_file> not found: {trc or '(empty)'}")
        out = os.path.join(out_dir, os.path.basename((el.findtext("output_motion_file") or "").strip() or "ik.mot"))
        os.makedirs(out_dir, exist_ok=True)
        name = el.get("name") or "InverseKinematicsTool"          # OpenSim: <tool name>_ik_marker_errors.sto
        _ik.run(model, trc, setup, out, _time_range(el.findtext("time_range")), log=_log,
                errors_path=os.path.join(out_dir, f"{name}_ik_marker_errors.sto"))
        return out
    from bioscout.pyosim import id as _id
    coords = _resolve(el.findtext("coordinates_file"), base)
    if not coords or not os.path.isfile(coords):
        raise FileNotFoundError(f"<coordinates_file> not found: {coords or '(empty)'}")
    loads = _resolve(el.findtext("external_loads_file"), base)
    if loads and not os.path.isfile(loads):
        raise FileNotFoundError(f"<external_loads_file> not found: {loads}")
    try:
        cutoff = float(el.findtext("lowpass_cutoff_frequency_for_coordinates") or -1)
    except ValueError:
        cutoff = -1.0
    out = os.path.join(out_dir, (el.findtext("output_gen_force_file") or "inverse_dynamics.sto").strip())
    os.makedirs(os.path.dirname(out), exist_ok=True)
    _id.run(model, coords, loads, out, t_range=_time_range(el.findtext("time_range")),
            cutoff=cutoff if cutoff > 0 else 6.0, log=_log)
    if cutoff <= 0:
        print("[run-tool] the setup has no coordinate low-pass; pyosim's ID filtered at 6 Hz (it always filters)")
    return out


def _log(msg):
    if "frame " not in str(msg):
        print(msg, flush=True)


# --------------------------------------------------------------------- main --
def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="bioscout simulate run-tool", formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__.split("\n\n", 1)[1],
        epilog='example:\n  cd "C:/OpenSim 4.4/Resources/Models/Leg39"\n'
               "  bioscout simulate run-tool leg39_swing_IK_Setup.xml\n"
               "  bioscout simulate run-tool leg39_swing_IK_Setup.xml --engine pyosim")
    p.add_argument("setup", nargs="+", metavar="SETUP.xml", help="OpenSim tool setup file(s), run in the order given")
    p.add_argument("--engine", choices=["opensim", "pyosim"], default="opensim")
    a = p.parse_args(list(sys.argv[1:] if argv is None else argv))
    code = 0
    for s in a.setup:
        setup = os.path.abspath(s)
        if not os.path.isfile(setup):
            print(f"[run-tool] not found: {setup}", file=sys.stderr)
            return 2
        try:
            tool, el = tool_of(setup)
        except ET.ParseError as e:
            print(f"[run-tool] {s}: not a readable XML setup file ({e})", file=sys.stderr)
            return 2
        print(f"[run-tool] {tool} ({a.engine}): {setup}", flush=True)
        t0 = time.time()
        try:
            out = _run_pyosim(setup, tool, el) if a.engine == "pyosim" else _run_opensim(setup, tool)
        except KeyboardInterrupt:
            raise
        except Exception as e:                                   # noqa: BLE001
            print(f"[run-tool] {tool} FAILED -- {type(e).__name__}: {e}", file=sys.stderr)
            code = 1
            break
        print(f"[run-tool] {tool} done in {time.time() - t0:.1f} s" + (f" -> {out}" if out else ""), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
