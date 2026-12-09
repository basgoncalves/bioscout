"""bioscout.assets -- every image bioscout uses (logos of bioscout and of the engines / solvers), 2026-12-08.

    from bioscout.assets import logo, logo_uri
    logo("mew")        # path to assets/mew.png
    logo_uri("ceinms") # data: URI, for self-contained HTML pages (engines.html, sensitivity viewers)

Files: bioscout.png (app logo), opensim.png, ceinms.png, mew.png (pyosim + mew), mewtwo.png (pyosim + mewtwo).
OpenSim and CEINMS logos belong to their projects; used here only to label results produced with those tools.
"""
import base64
import os

HERE = os.path.dirname(os.path.abspath(__file__))
#: engine / solver / pipeline name (lower case, any "+" part) -> logo file
LOGOS = {"bioscout": "bioscout.png", "opensim": "opensim.png", "ceinms": "ceinms.png", "mew": "mew.png", "mewtwo": "mewtwo.png"}


def logo(name):
    """Path of the logo for an engine / method name ("OpenSim + CEINMS" -> ceinms, "pyosim + mewtwo" -> mewtwo), or None."""
    parts = [p.strip().lower() for p in str(name).replace("+", " ").split()]
    for p in reversed(parts):                # the method wins over the engine ("OpenSim + CEINMS" -> CEINMS)
        f = LOGOS.get(p)
        if f and os.path.isfile(os.path.join(HERE, f)):
            return os.path.join(HERE, f)
    return None


def logo_uri(name):
    """data:image/png;base64,... of logo(name), or "" when there is none."""
    p = logo(name)
    if not p:
        return ""
    with open(p, "rb") as fh:
        return "data:image/png;base64," + base64.b64encode(fh.read()).decode()
