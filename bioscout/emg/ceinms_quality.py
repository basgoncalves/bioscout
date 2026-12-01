"""Apply the EMG classifier's verdict to a CEINMS excitation generator.

``bioscout.emg.classifyer`` writes ``<session>/2_experimental/emg_quality.csv`` (one row per trial x
channel, label good / usable / bad). This module removes the channels you do not trust from
``<iteration>/ceinms_calibration/excitationGenerator.xml``: every ``<input>`` that maps such a channel
to a muscle is dropped, so that muscle becomes an excitation CEINMS predicts (no EMG tracking) instead
of one it is forced to follow. The channel stays in ``<inputSignals>`` (the EMG file still has the
column; CEINMS only ignores it), which keeps the file valid against the EMG .mot.

A channel is dropped when its label is in ``drop`` in ANY of the considered trials (the worst label
counts: a channel that is bad in one walking trial is not trusted for the calibration).

The original is kept once as ``excitationGenerator.orig.xml`` (``restore`` puts it back), and what was
done is written to ``ceinms_calibration/emg_quality_applied.txt``.

Note: ``bioscout simulate SESSION ceinms --replace`` regenerates excitationGenerator.xml from the model and the
emg_map -- run this again afterwards (or keep ``ceinms: {emg_quality_drop: [bad]}`` in the iteration's
session.yaml, which applies it automatically every time the generator is (re)built).

CLI:
    bioscout simulate ceinms_emg SESSION --iteration IT [--drop bad|usable ...] [--trials T1,T2]
                                 [--dry-run] [--restore]
"""
from __future__ import annotations

import csv
import datetime
import os
import shutil
import sys
import xml.etree.ElementTree as ET

RANK = {"good": 0, "usable": 1, "bad": 2}
ORIG = "excitationGenerator.orig.xml"
REPORT = "emg_quality_applied.txt"


def read_quality(csv_path, trials=None):
    """{channel: (worst label, {trial: label})} from emg_quality.csv (only ``trials`` when given)."""
    out = {}
    with open(csv_path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            t, ch, lab = r.get("trial", ""), r.get("channel", ""), (r.get("label") or "").strip().lower()
            if not ch or lab not in RANK or (trials and t not in trials):
                continue
            worst, per = out.get(ch, ("good", {}))
            per[t] = lab
            out[ch] = (lab if RANK[lab] > RANK[worst] else worst, per)
    return out


def apply_emg_quality(excitation_xml, quality_csv, drop=("bad",), trials=None, dry_run=False, log=print):
    """Remove the EMG inputs of untrusted channels from a CEINMS excitation generator.

    Returns {"dropped": {channel: worst}, "kept": {channel: worst}, "muscles_freed": [...],
             "muscles_partial": [...]} -- freed = no EMG input left, partial = some inputs left."""
    drop = {d.strip().lower() for d in drop}
    bad = sorted(drop - set(RANK))
    if bad:
        raise ValueError(f"unknown label(s) {bad}; use good / usable / bad")
    q = read_quality(quality_csv, trials)
    if not q:
        raise ValueError(f"no channels in {quality_csv}" + (f" for trials {trials}" if trials else ""))
    src = excitation_xml
    orig = os.path.join(os.path.dirname(excitation_xml), ORIG)
    if os.path.isfile(orig):                     # always start from the generator as bioscout built it
        src = orig
    tree = ET.parse(src)
    root = tree.getroot()
    dropped = {ch: w for ch, (w, _) in q.items() if w in drop}
    freed, partial = [], []
    for ex in root.iter("excitation"):
        ins = ex.findall("input")
        gone = [i for i in ins if (i.text or "").strip() in dropped]
        for i in gone:
            ex.remove(i)
        if gone:
            (freed if len(gone) == len(ins) else partial).append(ex.get("id"))
    mapped = {(i.text or "").strip() for i in root.iter("input")}
    res = {"dropped": dropped, "kept": {ch: w for ch, (w, _) in q.items() if ch not in dropped},
           "muscles_freed": freed, "muscles_partial": partial, "per_trial": {ch: p for ch, (_, p) in q.items()}}
    for ch, w in sorted(q.items()):
        tag = "DROP" if ch in dropped else "keep"
        log(f"  [emg quality] {tag} {ch:40s} {w[0]:7s} ({', '.join(f'{t}: {l}' for t, l in sorted(w[1].items()))})")
    log(f"  [emg quality] muscles now without EMG input: {', '.join(freed) or 'none'}"
        + (f"; still partly EMG-driven: {', '.join(partial)}" if partial else ""))
    if dry_run:
        log("  [emg quality] dry run: nothing written")
        return res
    if not os.path.isfile(orig):
        shutil.copyfile(excitation_xml, orig)
    ET.indent(tree, space="   ") if hasattr(ET, "indent") else None
    tree.write(excitation_xml, encoding="utf-8", xml_declaration=True)
    with open(os.path.join(os.path.dirname(excitation_xml), REPORT), "w", encoding="utf-8") as fh:
        fh.write(f"EMG quality applied {datetime.datetime.now():%Y-%m-%d %H:%M} from {quality_csv}\n"
                 f"drop labels: {sorted(drop)}; trials: {sorted(trials) if trials else 'all in the csv'}\n"
                 f"original kept as {ORIG}\n\n")
        for ch, (w, per) in sorted(q.items()):
            fh.write(f"{'DROP' if ch in dropped else 'keep'}\t{ch}\t{w}\t"
                     + ", ".join(f"{t}: {l}" for t, l in sorted(per.items())) + "\n")
        fh.write(f"\nmuscles without EMG input now: {', '.join(freed) or 'none'}\n")
        if partial:
            fh.write(f"muscles still partly EMG-driven: {', '.join(partial)}\n")
    log(f"  [emg quality] {excitation_xml} updated ({len(dropped)} channel(s) dropped); original: {ORIG}")
    return res


def restore(excitation_xml, log=print):
    orig = os.path.join(os.path.dirname(excitation_xml), ORIG)
    if not os.path.isfile(orig):
        log(f"  [emg quality] no {ORIG} next to {excitation_xml}: nothing to restore")
        return False
    shutil.copyfile(orig, excitation_xml)
    log(f"  [emg quality] restored {excitation_xml} from {ORIG}")
    return True


def main(argv=None):
    """bioscout simulate ceinms_emg SESSION --iteration IT [--drop bad|usable ...] [--trials T1,T2] [--dry-run] [--restore]

    Drop EMG channels the classifier marked bad (default) -- or also usable (--drop bad usable) -- from
    <session>/3_iterations/<IT>/ceinms_calibration/excitationGenerator.xml, using
    <session>/2_experimental/emg_quality.csv. Then re-run: bioscout simulate SESSION ceinms --iteration IT --calibrate"""
    import argparse
    p = argparse.ArgumentParser(prog="bioscout simulate ceinms_emg", description=main.__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("session")
    p.add_argument("--iteration", required=True, help="iteration(s), comma-separated")
    p.add_argument("--drop", nargs="+", default=["bad"], help="labels to drop (default: bad)")
    p.add_argument("--trials", default=None, help="only judge on these trials (comma-separated; default: all)")
    p.add_argument("--quality", default=None, help="emg_quality.csv (default: <session>/2_experimental/emg_quality.csv)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--restore", action="store_true", help="put excitationGenerator.orig.xml back")
    a = p.parse_args(argv)
    qc = a.quality or os.path.join(a.session, "2_experimental", "emg_quality.csv")
    if not a.restore and not os.path.isfile(qc):
        print(f"[emg quality] no {qc} -- run the EMG classifier first (bioscout.emg.classifyer)")
        return 1
    rc = 0
    for it in [x for x in a.iteration.split(",") if x]:
        xml = os.path.join(a.session, "3_iterations", it, "ceinms_calibration", "excitationGenerator.xml")
        print(f"[emg quality] {it}")
        if not os.path.isfile(xml):
            print(f"  no {xml} -- run `bioscout simulate {a.session} ceinms --iteration {it}` once to create it")
            rc = 1
            continue
        if a.restore:
            restore(xml)
            continue
        try:
            apply_emg_quality(xml, qc, drop=a.drop, trials=set(a.trials.split(",")) if a.trials else None,
                              dry_run=a.dry_run)
        except ValueError as e:
            print(f"  {e}")
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
