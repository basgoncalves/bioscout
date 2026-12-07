"""Reads bioscout's own settings: ``bioscout/settings.yaml`` (edit it there; ``BIOSCOUT_SETTINGS``
points elsewhere). That file is the only place the settings, their values and their comments live.

A setting's comment may end with ``[ENV_NAME]``: the environment variable bioscout reads for it. A
variable already set in the shell wins over the file.

    bioscout -settings            open the file in your editor
    bioscout settings show        print the values in effect and where each comes from
    bioscout settings set NAME VALUE
    bioscout settings get NAME
"""
import os
import re
import sys


def path():
    return os.environ.get("BIOSCOUT_SETTINGS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.yaml")


def _entries(p=None):
    """-> {name: (value, env or None)} in file order."""
    p = p or path()
    out, env = {}, None
    if not os.path.isfile(p):
        return out
    import yaml
    for ln in open(p, encoding="utf-8").read().splitlines():
        s = ln.strip()
        if s.startswith("#"):
            m = re.search(r"\[([A-Z][A-Z0-9_]*)\]\s*$", s)
            env = m.group(1) if m else env
            continue
        if ":" in s and not s.startswith("-"):
            k, v = s.split(":", 1)
            try:
                out[k.strip()] = (yaml.safe_load(v), env)
            except Exception:                                    # noqa: BLE001
                out[k.strip()] = (v.strip(), env)
        env = None
    return out


def load():
    """-> {name: value} from settings.yaml."""
    try:
        return {k: v for k, (v, _) in _entries().items()}
    except Exception as e:                                       # noqa: BLE001
        print(f"[bioscout] could not read {path()}: {e}", file=sys.stderr)
        return {}


def apply():
    """Put the file's values into the environment (a variable already set wins). -> values."""
    for k, (v, env) in _entries().items():
        if env and v not in ("", None):
            os.environ.setdefault(env, ("1" if v else "0") if isinstance(v, bool) else str(v))
    return load()


def _fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return f'"{v}"'
    return str(v)


def _parse(old, text):
    """The typed VALUE in the type of the setting's current value."""
    t = str(text).strip()
    if isinstance(old, bool):
        if t.lower() in ("1", "true", "yes", "on"):
            return True
        if t.lower() in ("0", "false", "no", "off"):
            return False
        raise ValueError(f"true/false expected, got {text!r}")
    if isinstance(old, int):
        return int(t)
    if isinstance(old, float):
        return float(t)
    return t.strip('"').strip("'")


def set_value(name, value, p=None):
    """Change one line of settings.yaml in place (comments kept). -> the value."""
    p = p or path()
    e = _entries(p)
    if name not in e:
        raise KeyError(f"unknown setting {name!r}; known: {', '.join(e)}")
    v = value if isinstance(value, (bool, int, float)) else _parse(e[name][0], value)
    lines = open(p, encoding="utf-8").read().splitlines()
    for i, ln in enumerate(lines):
        if not ln.lstrip().startswith("#") and ln.split(":", 1)[0].strip() == name:
            lines[i] = f"{name}: {_fmt(v)}"
            break
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return v


def _show(p):
    print(f"bioscout settings ({p}):")
    for k, (v, env) in _entries(p).items():
        src = "environment" if env and env in os.environ else "file"
        shown = os.environ[env] if src == "environment" else _fmt(v)
        print(f"  {k:<22} {shown:<12} ({src}{', ' + env if env else ''})")
    return 0


def command(args):
    """``bioscout -settings [--show]`` and ``bioscout settings show|set|get``."""
    p = path()
    args = list(args)
    verb = args[0] if args and not args[0].startswith("-") else None
    if not os.path.isfile(p):
        print(f"[bioscout] no settings file: {p} (git checkout bioscout/settings.yaml)")
        return 2
    if verb == "show" or "--show" in args:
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
        e = _entries(p)
        if len(args) != 2 or args[1] not in e:
            print(f"usage: bioscout settings get NAME   (one of: {', '.join(e)})")
            return 2
        print(_fmt(e[args[1]][0]))
        return 0
    if verb == "reset" or "--reset" in args:
        print("[bioscout] the defaults are the committed file: git checkout bioscout/settings.yaml")
        return 0
    if verb is not None:
        print("usage: bioscout settings [show | set NAME VALUE | get NAME]")
        return 2
    print(f"[bioscout] settings: {p}")
    try:
        from bioscout.utils.shared import _open_in_editor
        _open_in_editor(p)
    except Exception:                                            # noqa: BLE001
        pass
    return 0
