"""bioscout's own settings for this computer (not a project's): ``bioscout -settings``.

One YAML file, ``~/.bioscout/settings.yaml`` (``BIOSCOUT_SETTINGS`` points elsewhere),
read at the start of every ``bioscout`` command. Each setting maps to the environment
variable bioscout already reads; a variable you set yourself in the shell wins over the
file, the file wins over bioscout's default.

    bioscout -settings            open the file in your editor (written with defaults first)
    bioscout -settings --show     print the values in effect and where each comes from
    bioscout -settings --reset    rewrite the file with the defaults
    bioscout settings show                  same as --show
    bioscout settings set NAME VALUE        change one setting, e.g. `set log_terminal true`
    bioscout settings get NAME              print one value
    bioscout settings reset [NAME]          everything (or one setting) back to the default
"""
import os
import sys

#: name -> (default, environment variable, comment)
SETTINGS = {
    "log_terminal":       (False, None,
                           "print every step's full output live in the terminal, not only to the log (one run: --verbose / -v)"),
    "open_log":           (True, "BIOSCOUT_OPEN_LOG",
                           "open the run log (and the running step's log) in your editor"),
    "detailed_log":       (True, "BIOSCOUT_STEP_LOGS",
                           "each step's details in its own log beside its results; the run log keeps one line per step"),
    "log_viewer":         ("", "BIOSCOUT_LOG_VIEWER",
                           'command that opens a log, e.g. "code -r" or "notepad++"; empty: VS Code, else the system app'),
    "log_dir":            ("", "BIOSCOUT_LOG_DIR",
                           "folder for every run log; empty: <project>/logs"),
    "log_style":          ("compact", "BIOSCOUT_LOG_STYLE",
                           "run log: compact = one line per trial step (time, iteration, engine, trial, step, ok/FAILED, seconds) | detailed = the stage boxes, paths and per-trial lines of before; each step's out.log keeps the details either way"),
    "log_run_gap":        (60, "BIOSCOUT_LOG_RUN_GAP",
                           "minutes: a command started within this time of the newest run log's last line appends to it (one log for a chain of commands); 0 = every command its own log; e.g. 600 = one log per working day"),
    "contributions_jobs": (8, "BIOSCOUT_JCF_JOBS",
                           "parallel OpenSim JRA runs for the JRA contributions (at most CPUs - 1)"),
    "contributions_engine": ("opensim", "BIOSCOUT_CONTRIB_ENGINE",
                           "JRA contributions: opensim = one OpenSim JointReaction per muscle group (~4-5 min a trial) | pyosim = every group from one pure-Python pass (~2 s; wraps + Ligaments; total JCF within ~0.05 BW of OpenSim, group split differs for muscles that do not cross the joint)"),
    "ma_equilibrium":     (True, "BIOSCOUT_MA_EQUILIBRIUM",
                           "OpenSim muscle analysis solves fibre/tendon equilibrium (real fibre lengths/velocities; slower). false: moment arms + MTU lengths only are right"),
    "run_order":          ("stage", "BIOSCOUT_RUN_ORDER",
                           "`simulate SESSION ... ex ma so`: stage = each stage for every iteration first (compare IK across models early); iteration = one iteration through all stages, then the next (--by overrides)"),
    "live_results":       (True, "BIOSCOUT_LIVE",
                           "live results page (BioScout Web's summary) while a command runs, updated after every step; the terminal prints its link (Ctrl+click; in VS Code it opens in a VS Code tab)"),
    "web_dir":            ("", "BIOSCOUT_WEB_DIR",
                           "bioscout_web folder the live page takes its figures from; empty: ../bioscout_web next to the bioscout repo"),
    "hide_opensim_output": (True, "BIOSCOUT_QUIET_FD",
                           "send OpenSim's own C++ output (the MODEL: / coordinates: ... block per model) to the log, not the terminal; false if Git Bash ever loses its prompt after a run (then press Enter or run `reset`)"),
}


def path():
    return os.environ.get("BIOSCOUT_SETTINGS") or os.path.join(os.path.expanduser("~"), ".bioscout", "settings.yaml")


def _fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return f'"{v}"'
    return str(v)


def write_default(p=None):
    p = p or path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    lines = ["# bioscout settings for this computer -- `bioscout -settings` opens this file.",
             "# A shell environment variable of the same meaning wins over this file.", ""]
    for k, (d, env, c) in SETTINGS.items():
        lines += [f"# {c}" + (f"   [{env}]" if env else ""), f"{k}: {_fmt(d)}", ""]
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return p


def load():
    """-> {name: value} from the file (missing names: default)."""
    vals = {k: d for k, (d, _, _) in SETTINGS.items()}
    p = path()
    if os.path.isfile(p):
        try:
            import yaml
            got = yaml.safe_load(open(p, encoding="utf-8")) or {}
            if "step_logs" in got and "detailed_log" not in got:          # renamed 2026-11-24
                got["detailed_log"] = got["step_logs"]
            vals.update({k: v for k, v in got.items() if k in SETTINGS and v is not None})
        except Exception as e:                                   # noqa: BLE001
            print(f"[bioscout] could not read {p}: {e} -- defaults used", file=sys.stderr)
    return vals


def apply():
    """Put the file's values into the environment (a variable already set wins). -> values."""
    vals = load()
    for k, (d, env, _) in SETTINGS.items():
        if not env:
            continue
        v = vals[k]
        if v in ("", None) or v == d:           # at the default: leave bioscout's own default alone
            continue
        if isinstance(v, bool):
            v = "1" if v else "0"
        os.environ.setdefault(env, str(v))
    return vals


def _parse(name, text):
    """Turn the typed VALUE into the setting's type (bool / int / float / str)."""
    d = SETTINGS[name][0]
    t = str(text).strip()
    if isinstance(d, bool):
        low = t.lower()
        if low in ("1", "true", "yes", "on"):
            return True
        if low in ("0", "false", "no", "off"):
            return False
        raise ValueError(f"{name} is true/false, got {text!r}")
    if isinstance(d, int):
        return int(t)
    if isinstance(d, float):
        return float(t)
    return t.strip('"').strip("'")


def set_value(name, value, p=None):
    """Change one line of the file in place (comments kept). -> parsed value."""
    if name not in SETTINGS:
        raise KeyError(f"unknown setting {name!r}; known: {', '.join(SETTINGS)}")
    v = _parse(name, value) if not isinstance(value, (bool, int, float)) else value
    p = p or path()
    if not os.path.isfile(p):
        write_default(p)
    lines = open(p, encoding="utf-8").read().splitlines()
    new = f"{name}: {_fmt(v)}"
    for i, ln in enumerate(lines):
        if ln.split(":", 1)[0].strip() == name and not ln.lstrip().startswith("#"):
            lines[i] = new
            break
    else:
        lines += [f"# {SETTINGS[name][2]}", new, ""]
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return v


def _show(p):
    vals = load()
    print(f"bioscout settings ({p}):")
    for k, (d, env, _) in SETTINGS.items():
        src = "environment" if env and env in os.environ else ("file" if vals[k] != d else "default")
        shown = os.environ[env] if src == "environment" else _fmt(vals[k])
        print(f"  {k:<20} {shown:<12} ({src}{', ' + env if env else ''})")
    return 0


def command(args):
    """``bioscout -settings [--show | --reset]`` and ``bioscout settings show|set|get|reset``."""
    p = path()
    args = list(args)
    verb = args[0] if args and not args[0].startswith("-") else None
    if verb == "show":
        if not os.path.isfile(p):
            write_default(p)
        return _show(p)
    if verb == "set":
        if len(args) != 3:
            print("usage: bioscout settings set NAME VALUE   (see `bioscout settings show`)")
            return 2
        try:
            v = set_value(args[1], args[2], p)
        except (KeyError, ValueError) as e:
            print(f"[bioscout] {e.args[0]}")
            return 2
        print(f"[bioscout] {args[1]} = {_fmt(v)}   ({p})")
        return 0
    if verb == "get":
        if len(args) != 2 or args[1] not in SETTINGS:
            print(f"usage: bioscout settings get NAME   (one of: {', '.join(SETTINGS)})")
            return 2
        print(_fmt(load()[args[1]]))
        return 0
    if verb == "reset":
        if len(args) == 2 and args[1] in SETTINGS:
            set_value(args[1], SETTINGS[args[1]][0], p)
            print(f"[bioscout] {args[1]} reset to {_fmt(SETTINGS[args[1]][0])}")
            return 0
        write_default(p)
        print(f"[bioscout] settings written with the defaults: {p}")
        return 0
    if verb is not None:
        print("usage: bioscout settings [show | set NAME VALUE | get NAME | reset [NAME]]")
        return 2
    if "--reset" in args or not os.path.isfile(p):
        write_default(p)
        print(f"[bioscout] settings written with the defaults: {p}")
    if "--show" in args:
        return _show(p)
    print(f"[bioscout] settings: {p}")
    try:
        from bioscout.utils.shared import _open_in_editor
        _open_in_editor(p)
    except Exception:                                            # noqa: BLE001
        pass
    return 0
