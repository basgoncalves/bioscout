"""Joint-reaction (contact-force) output names, in ONE place.

The folder (``<trial>/joint_contact_forces/``) already says what its files are,
so they are named by the ORIGIN of the muscle forces only (changed 2026-10-01):

    jra_so.sto                          was output_so.sto (<3.3.0), Analyse_JRA_ReactionLoads_SO.sto
    jra_ceinms.sto                      was output_ceinms.sto, Analyse_JRA_ReactionLoads_CEINMS.sto
    jra_ml.sto                          was output_ml.sto, Analyse_JRA_ReactionLoads_ML.sto
    jrf_so.png                          was JRA_SO.png (now the vertical task layout)
    jrf_so_vs_ceinms.png                was JRA_SO_vs_CEINMS.png
    jrf_<origin>_coverage_<plane>.png   was JRA_<ORIGIN>_coverage_<plane>.png

Layout 3.3.0 (2026-11-23): the main JRA figures sit next to the outputs, named
jra_*; the subfolders name their contents, so the files inside do not repeat it:

    joint_contact_forces/
        jra_so.sto  jra_ceinms.sto  jra_moco.sto  jra_cmc.sto  setup_JRA_*.xml  out.log   (data and figure share the name)
        jra_so.png  jra_ceinms.png  jra_moco.png  jra_cmc.png  jra_compare.png (every solver)
        contributions/  <t>.sto / .png (+ legacy contributions_<t>/ detail folders)
        coverage/       jrf_<origin>_coverage_<plane>.png

(3.2.1 had figures/jrf_*.png and contributions/contributions_<t>.*; both migrate.)

Every reader goes through :func:`pick`, which falls back to the legacy name AND the
flat (pre-3.2.1) location, so old sessions keep working; :func:`migrate_dir` /
:func:`migrate` bring a folder to the current layout (``bioscout update``).
Light on purpose: no OpenSim, no matplotlib.
"""
from __future__ import annotations

import os
import re

DIR = "joint_contact_forces"
FIGURES, CONTRIBUTIONS, COVERAGE = "figures", "contributions", "coverage"
LAYOUT_VERSION = "3.3.0"


def output(origin):
    """``jra_<origin>.sto`` (origin: SO, CEINMS, MOCO, ...; was output_<origin>.sto before 3.3.0)."""
    return f"jra_{str(origin).lower()}.sto"


def figure(*origins):
    """``jra_so.png``, ``jra_compare.png``, ... (in the folder itself)."""
    return "jra_" + "_vs_".join(str(o).lower() for o in origins) + ".png"


def coverage(origin, plane):
    """``coverage/jrf_<origin>_coverage_<plane>.png`` (relative to the folder)."""
    return os.path.join(COVERAGE, f"jrf_{str(origin).lower()}_coverage_{plane}.png")


def contributions(origin, ext="sto"):
    """``contributions/<origin>.<ext>`` (relative to the folder)."""
    return os.path.join(CONTRIBUTIONS, f"{str(origin).lower()}.{ext}")


def ensure_parent(path):
    """mkdir the folder a figure / contributions file goes into; returns path."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    return path


def subfolder_for(name):
    """Subfolder a flat file/folder name belongs in (3.2.1 layout), or None."""
    if re.match(r"^jrf_[a-z0-9]+_coverage_[a-z]+\.png$", name):
        return COVERAGE
    if re.match(r"^contributions_[A-Za-z0-9_]+$", name):      # legacy detail folder
        return CONTRIBUTIONS
    return None


_LEGACY_RE = (
    (re.compile(r"^output_([a-z0-9]+)\.sto$"),                    # 3.0-3.3.0 output_<origin>.sto
     lambda m: output(m.group(1))),
    (re.compile(r"^jrf_([a-z0-9]+_coverage_[a-z]+)\.png$"),        # already current (coverage/)
     lambda m: coverage(*m.group(1).split("_coverage_"))),
    (re.compile(r"^jrf_([a-z0-9_]+)\.png$"),                      # 3.2.1 figures/jrf_*.png
     lambda m: figure(*m.group(1).split("_vs_"))),
    (re.compile(r"^contributions_([A-Za-z0-9]+)\.(sto|png|csv)$"),  # 3.2.1 contributions/contributions_*
     lambda m: contributions(m.group(1), m.group(2))),
    (re.compile(r"^Analyse_JRA_ReactionLoads_([A-Za-z0-9]+)\.sto$"),
     lambda m: output(m.group(1))),
    (re.compile(r"^JRA_([A-Za-z0-9]+)_coverage_([a-z]+)\.png$"),
     lambda m: coverage(m.group(1), m.group(2))),
    (re.compile(r"^JRA_([A-Za-z0-9]+)_vs_([A-Za-z0-9]+)\.png$"),
     lambda m: figure(m.group(1), m.group(2))),
    (re.compile(r"^JRA_([A-Za-z0-9]+)\.png$"),
     lambda m: figure(m.group(1))),
)


def current_name(legacy):
    """Current name for a legacy file name, or None."""
    for rx, fn in _LEGACY_RE:
        m = rx.match(legacy)
        if m:
            return fn(m)
    return None


def legacy_names(current):
    """Older names of a current JRA output (``jra_so.sto`` -> ``output_so.sto``,
    ``Analyse_JRA_ReactionLoads_SO.sto``); [] for anything else."""
    m = re.match(r"^(?:jra|output)_([a-z0-9]+)\.sto$", current)
    return ([f"output_{m.group(1)}.sto", f"Analyse_JRA_ReactionLoads_{m.group(1).upper()}.sto"]
            if m else [])


def legacy_name(current):
    """First older name of a current JRA output (back-compat), or None."""
    n = [x for x in legacy_names(current) if x != current]
    return n[0] if n else None


def _old_for(path):
    """Older locations of a CURRENT figure / contributions path (3.2.1, flat 3.2.0)."""
    d, b = os.path.split(path)
    m = re.match(r"^jra_([a-z0-9_]+)\.png$", b)
    if m:
        return [os.path.join(d, FIGURES, f"jrf_{m.group(1)}.png"), os.path.join(d, f"jrf_{m.group(1)}.png")]
    m = re.match(r"^([A-Za-z0-9]+)\.(sto|png|csv)$", b)
    if m and os.path.basename(d) == CONTRIBUTIONS:
        old = f"contributions_{m.group(1)}.{m.group(2)}"
        return [os.path.join(d, old), os.path.join(os.path.dirname(d), old)]
    return []


def pick(path):
    """``path`` if it exists, else an older twin that does (legacy name, the 3.2.1
    figures/ + contributions_<t> names, the flat pre-3.2.1 location), else
    ``path``. Use for every READ."""
    path = os.fspath(path)
    if os.path.exists(path):
        return path
    d, b = os.path.split(path)
    cands = list(_old_for(path))
    cands += [os.path.join(d, alt) for alt in legacy_names(b) if alt != b]
    if os.path.basename(d) == COVERAGE:                   # coverage/ asked, flat file on disk
        cands.append(os.path.join(os.path.dirname(d), b))
    for c in cands:
        if os.path.exists(c):
            return c
    return path


def _moves(jcf_dir):
    """[(old_abs, new_abs), ...] needed to bring a folder to the current layout."""
    out = []
    for sub in ("", FIGURES, CONTRIBUTIONS):
        d = os.path.join(jcf_dir, sub)
        if not os.path.isdir(d):
            continue
        for b in sorted(os.listdir(d)):
            po = os.path.join(d, b)
            if os.path.isdir(po):
                if sub == "" and subfolder_for(b):            # legacy contributions_<t>/ detail folder
                    out.append((po, os.path.join(jcf_dir, CONTRIBUTIONS, b)))
                continue
            new = current_name(b)
            if not new and sub == "" and subfolder_for(b):
                new = os.path.join(subfolder_for(b), b)
            if new and os.path.normpath(os.path.join(jcf_dir, new)) != os.path.normpath(po):
                out.append((po, os.path.join(jcf_dir, new)))
    return out


_PAIRWISE = re.compile(r"^(jra|jrf)_[a-z0-9]+_vs_[a-z0-9]+\.png$")   # replaced by jra_compare.png (3.3.0)


def _obsolete(jcf_dir):
    out = []
    for sub in ("", FIGURES):
        d = os.path.join(jcf_dir, sub)
        if os.path.isdir(d):
            out += [os.path.join(d, b) for b in os.listdir(d) if _PAIRWISE.match(b)]
    return out


def needs_update(jcf_dir):
    """True when a joint_contact_forces folder is not in the current layout."""
    return bool(os.path.isdir(jcf_dir) and (_moves(jcf_dir) or _obsolete(jcf_dir)))


def migrate_dir(jcf_dir, dry=False):
    """Bring ONE joint_contact_forces folder to the current layout: legacy names
    renamed, 3.2.1 figures/jrf_* -> jra_* in the folder, contributions/
    contributions_<t>.* -> contributions/<t>.*. An old file replaces a current one
    only if it is newer; an older copy is stale and removed. An emptied figures/
    is removed when deleting is allowed. Returns [(old, new|None), ...]."""
    done = []
    if not os.path.isdir(jcf_dir):
        return done
    for po in _obsolete(jcf_dir):                 # jra_so_vs_*.png -> jra_compare.png
        if not dry:
            try:
                os.remove(po)
            except OSError:
                continue
        done.append((po, None))
    for po, pn in _moves(jcf_dir):
        if os.path.isdir(po):
            if not dry and not os.path.exists(pn):
                os.makedirs(os.path.dirname(pn), exist_ok=True)
                os.replace(po, pn)
            done.append((po, pn))
            continue
        if os.path.exists(pn) and os.path.getmtime(pn) > os.path.getmtime(po):
            if not dry:
                try:
                    os.remove(po)
                except OSError:
                    pass
            done.append((po, None))
            continue
        if not dry:
            os.makedirs(os.path.dirname(pn), exist_ok=True)
            os.replace(po, pn)
        done.append((po, pn))
    if not dry:
        try:
            os.rmdir(os.path.join(jcf_dir, FIGURES))
        except OSError:
            pass
    return done


def migrate(root, dry=False, log=print):
    """migrate_dir() on every ``joint_contact_forces`` folder under ``root``."""
    n = 0
    for dirpath, dirnames, _ in os.walk(root):
        if os.path.basename(dirpath) == DIR:
            n += len(migrate_dir(dirpath, dry))
            dirnames[:] = []
    if log:
        log(f"[jra_files] {'would move' if dry else 'moved'} {n} file(s) under {root}")
    return n


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Rename JRA outputs to output_<origin>.sto / "
                                 "jra_*.png / contributions/<t>.* under the given folders")
    ap.add_argument("roots", nargs="+")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    for r in a.roots:
        migrate(r, dry=a.dry_run)
