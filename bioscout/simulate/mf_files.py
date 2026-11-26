"""Muscle-force outputs (layout 3.3.0), in ONE place.

Every muscle solver writes into its own folder under ``<trial>/muscle_forces/``;
the folder names the method, so the files inside do not repeat it:

    <trial>/
        muscle_analysis/          OpenSim MuscleAnalysis only (moment arms, lengths, ...)
        muscle_forces/
            muscle_moments_so.png  muscle_moments_ceinms.png  muscle_moments_moco.png ...
                                  summary per method: muscle-group moments + reserve vs ID, R + L
            muscle_moments_compare.png   muscle total vs ID per coordinate, one line per method
            muscle_moments.csv           RMSE / peak reserve per coordinate, one row per method
            muscle_activations_<method>.png, muscle_activations_compare.png   activations (+ EMG), R + L
            so/       setup_SO.xml actuators_so.xml StaticOptimization_*.sto out.log
                      muscle_moments_<side>.png muscle_moments.csv _MuscleMoments_<dof>.sto
            ceinms/   CEINMS execution (Execution*/, Optimised/, ...) + _MuscleMoments_<dof>.sto
            moco/     moco_solution/force/activation/config/summary/log + _MuscleMoments_<dof>.sto
            mew/      mew outputs
            cmc/      CMC (CMCTool) outputs; the forward replay stays in forward_simulation/forward

Before 3.3.0 these were <trial>/static_optimisation, ceinms, moco, mew,
forward_simulation/cmc, and the muscle moments were
muscle_analysis/_MuscleMoments_<dof>_<method>.sto. :func:`migrate_trial` moves
a trial (``bioscout update``, and automatically when a trial is opened);
:func:`pick` falls back to the old location for every read.

Light on purpose: no OpenSim. The figures import matplotlib lazily.
"""
from __future__ import annotations

import glob
import os
import re

DIR = "muscle_forces"
LAYOUT_VERSION = "3.3.0"
METHODS = ("so", "ceinms", "moco", "mew", "cmc")

#: method -> folder before 3.3.0 (relative to the trial)
LEGACY_DIRS = {"so": "static_optimisation", "ceinms": "ceinms", "moco": "moco",
               "mew": "mew", "cmc": os.path.join("forward_simulation", "cmc")}

MOMENTS = "_MuscleMoments_{dof}.sto"                 # in muscle_forces/<method>/
LEGACY_MOMENTS = "_MuscleMoments_{dof}_{method}.sto"  # in muscle_analysis/
SUMMARY_FIG = "muscle_moments_{method}.png"
COMPARE_FIG = "muscle_moments_compare.png"
SUMMARY_CSV = "muscle_moments.csv"
MA_DIR = "muscle_analysis"


def method_dir(method):
    """``muscle_forces/<method>`` (relative to the trial)."""
    return os.path.join(DIR, str(method).lower())


def moments(method, dof):
    """``muscle_forces/<method>/_MuscleMoments_<dof>.sto`` (relative to the trial)."""
    return os.path.join(method_dir(method), MOMENTS.format(dof=dof))


def _legacy_for(rel):
    """Pre-3.3.0 relative path for a current one (or None)."""
    parts = os.path.normpath(rel).split(os.sep)
    if len(parts) >= 2 and parts[0] == DIR and parts[1] in LEGACY_DIRS:
        m = parts[1]
        rest = parts[2:]
        if len(rest) == 1:
            mm = re.match(r"^_MuscleMoments_(.+)\.sto$", rest[0])
            if mm:
                return os.path.join(MA_DIR, LEGACY_MOMENTS.format(dof=mm.group(1), method=m))
        return os.path.join(LEGACY_DIRS[m], *rest)
    return None


def pick(path):
    """``path`` if it exists, else its pre-3.3.0 twin if THAT exists, else ``path``.
    Works on absolute paths (anything containing .../muscle_forces/<method>/...)."""
    path = os.fspath(path)
    if os.path.exists(path):
        return path
    norm = os.path.normpath(path)
    parts = norm.split(os.sep)
    if DIR in parts:
        i = len(parts) - 1 - parts[::-1].index(DIR)
        trial = os.sep.join(parts[:i]) or os.sep
        old = _legacy_for(os.sep.join(parts[i:]))
        if old:
            cand = os.path.join(trial, old)
            if os.path.exists(cand):
                return cand
    return path


def find(trial, method, pattern):
    """glob ``pattern`` in the method's folder, current layout first, then legacy."""
    for d in (method_dir(method), LEGACY_DIRS.get(method)):
        if d:
            hits = sorted(glob.glob(os.path.join(trial, d, pattern)))
            if hits:
                return hits
    return []


# ----------------------------------------------------------------- migration --
def _moves(trial):
    out = []
    for m, old in LEGACY_DIRS.items():
        po, pn = os.path.join(trial, old), os.path.join(trial, method_dir(m))
        if os.path.isdir(po) and os.path.normpath(po) != os.path.normpath(pn):
            out.append((po, pn))
    ma = os.path.join(trial, MA_DIR)
    if os.path.isdir(ma):
        for b in sorted(os.listdir(ma)):
            mm = re.match(r"^_MuscleMoments_(.+)_(" + "|".join(METHODS) + r")\.sto$", b)
            if mm:
                out.append((os.path.join(ma, b),
                            os.path.join(trial, moments(mm.group(2), mm.group(1)))))
    return out


def needs_update(trial):
    return bool(_moves(trial))


def _merge_dir(src, dst, done, dry):
    """Move src's contents into dst (dst may exist). Newer file wins; the older
    copy is left in place (deleting may not be allowed)."""
    for b in os.listdir(src):
        ps, pd_ = os.path.join(src, b), os.path.join(dst, b)
        if os.path.isdir(ps):
            if not os.path.exists(pd_):
                if not dry:
                    os.replace(ps, pd_)
                done.append((ps, pd_))
            else:
                _merge_dir(ps, pd_, done, dry)
            continue
        if os.path.exists(pd_) and os.path.getmtime(pd_) >= os.path.getmtime(ps):
            continue
        if not dry:
            os.replace(ps, pd_)
        done.append((ps, pd_))
    if not dry:
        try:
            os.rmdir(src)
        except OSError:
            pass


_TOKEN = re.compile(r">([^<>]+)<")


def _remap(abs_path, dir_moves):
    """abs_path with any moved folder prefix swapped for its new location."""
    n = os.path.normpath(abs_path)
    for po, pn in dir_moves:
        po = os.path.normpath(po)
        if n == po or n.startswith(po + os.sep):
            return os.path.normpath(pn) + n[len(po):]
    return n


def _xml_rewrites(trial, dir_moves):
    """{new_xml_path: new_text} for every .xml under the trial whose RELATIVE
    paths change when ``dir_moves`` happen (computed on the pre-move tree: a
    token is only rewritten when it resolves to something that exists)."""
    out = {}
    for dp, dn, fn in os.walk(trial):
        dn[:] = [d for d in dn if not d.startswith((".", "_"))]
        for f in fn:
            if not f.lower().endswith(".xml"):
                continue
            old_file = os.path.join(dp, f)
            new_file = _remap(old_file, dir_moves)
            old_dir, new_dir = os.path.dirname(old_file), os.path.dirname(new_file)
            try:
                txt = open(old_file, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            changed = False

            def fix(m):
                nonlocal changed
                parts = m.group(1).split()
                if not parts:
                    return m.group(0)
                res = []
                for tok in parts:
                    t = tok.replace("\\", "/")
                    if os.path.isabs(tok) or re.match(r"^[A-Za-z]:", tok) or not re.search(r"[./]", t) \
                            and not os.path.exists(os.path.join(old_dir, t)):
                        res.append(tok)
                        continue
                    old_abs = os.path.normpath(os.path.join(old_dir, t))
                    if not os.path.exists(old_abs) and not t.startswith(("../", "./")):
                        res.append(tok)
                        continue
                    nt = os.path.relpath(_remap(old_abs, dir_moves), new_dir).replace(os.sep, "/")
                    if nt != t:
                        changed = True
                        res.append(nt)
                    else:
                        res.append(tok)
                lead = " " if m.group(1)[:1].isspace() else ""
                return ">" + lead + " ".join(res) + "<"

            new_txt = _TOKEN.sub(fix, txt)
            if changed:
                out[old_file] = new_txt          # written BEFORE the move, so a failed write
                                                 # leaves the trial unmigrated, not half-migrated
    return out


def migrate_trial(trial, dry=False):
    """Bring ONE trial to layout 3.3.0. Folders move into muscle_forces/<method>/,
    the per-method muscle moments leave muscle_analysis/, and relative paths in
    the trial's setup .xml files (setup_SO.xml, setup_JRA_*.xml, ...) are
    rewritten so OpenSim still finds model, GRF, IK and forces. Returns [(old, new), ...]."""
    done = []
    moves = _moves(trial)
    if not moves:
        return done
    dir_moves = [(po, pn) for po, pn in moves if os.path.isdir(po)]
    rewrites = _xml_rewrites(trial, dir_moves) if dir_moves else {}
    if not dry:                                   # all-or-nothing: every setup must be writable first
        for f in rewrites:
            try:
                open(f, "a").close()
            except OSError as e:
                raise OSError(f"{f}: {e} -- close it (OpenSim GUI / editor?) or clear its read-only "
                              f"flag; nothing in this trial was changed") from e
    for f, txt in rewrites.items():
        if not dry:
            try:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(txt)
            except OSError as e:
                raise OSError(f"{f}: {e} -- close it (OpenSim GUI / editor?) or clear its read-only "
                              f"flag; nothing in this trial was moved") from e
        done.append((f, "(paths updated)"))
    for po, pn in moves:
        if os.path.isdir(po):
            if not dry:
                os.makedirs(os.path.dirname(pn), exist_ok=True)
            if not os.path.exists(pn):
                if not dry:
                    os.replace(po, pn)
                done.append((po, pn))
            else:
                if not dry:
                    os.makedirs(pn, exist_ok=True)
                _merge_dir(po, pn, done, dry)
            continue
        if os.path.exists(pn) and os.path.getmtime(pn) >= os.path.getmtime(po):
            continue
        if not dry:
            os.makedirs(os.path.dirname(pn), exist_ok=True)
            os.replace(po, pn)
        done.append((po, pn))
    if not dry:                                   # forward_simulation/ emptied by the cmc move
        try:
            os.rmdir(os.path.join(trial, "forward_simulation"))
        except OSError:
            pass
    return done


# ------------------------------------------------------------------- summary --
def methods_present(trial):
    """Methods with a muscle_forces/<method>/ folder holding muscle moments."""
    return [m for m in METHODS
            if glob.glob(os.path.join(trial, method_dir(m), MOMENTS.format(dof="*")))]


def summarise(trial, log=print):
    """(Re)write muscle_forces/muscle_moments.csv, muscle_moments_<method>.png
    (R + L) for every method present, and muscle_moments_compare.png when there
    are two or more. Best effort: a failure is logged, not raised."""
    trial = os.path.abspath(trial)
    out = []
    try:
        from bioscout.plot import muscle_moments_task as _mmt
    except Exception as e:                                # noqa: BLE001
        if log:
            log(f"[muscle_forces] summary skipped: {e}")
        return out
    present = methods_present(trial)
    rows = []
    for m in present:
        try:
            out += _mmt.muscle_moments(trial, method=m, combined=True, log=None)
            rows += [dict(method=m, **r) for r in _mmt.moment_rows(trial, m)]
        except Exception as e:                            # noqa: BLE001
            if log:
                log(f"[muscle_forces] {m} summary failed: {type(e).__name__}: {e}")
    if rows:
        import pandas as pd
        p = os.path.join(trial, DIR, SUMMARY_CSV)
        pd.DataFrame(rows).to_csv(p, index=False)
        out.append(p)
    if len(present) >= 2:
        try:
            f = _mmt.compare(trial, present, log=None)
            if f:
                out.append(f)
        except Exception as e:                            # noqa: BLE001
            if log:
                log(f"[muscle_forces] compare figure failed: {type(e).__name__}: {e}")
    try:                                                  # muscle_activations_<method>.png + _compare
        from bioscout.plot import muscle_activations as _ma
        out += _ma.draw(trial, log=None)
    except Exception as e:                                # noqa: BLE001
        if log:
            log(f"[muscle_forces] activation figures failed: {type(e).__name__}: {e}")
    if log and out:
        log(f"[muscle_forces] summary: {', '.join(os.path.basename(x) for x in out)}")
    return out
