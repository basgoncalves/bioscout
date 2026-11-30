"""GPK_v4_020: smooth patella kinematics (see CHANGES.md).

The fem_pat_<s> rotation1 / translation1 / translation2 SimmSplines (functions of knee angle) are
piecewise linear, which kinks the quadriceps moment arms. Each is refit with a 5th-order polynomial
and written back as a SimmSpline with 61 evenly spaced knots over the original x range. A
MultiplierFunction wrapper (scaled models) is kept as is. Nothing else changes.

    python make_020.py in.osim out.osim [--name GPK_v4_020] [--deg 5] [--knots 61]
"""
import argparse, re, sys
import numpy as np

AXES = ("rotation1", "translation1", "translation2")


def _nums(s):
    return np.array([float(v) for v in s.split()])


def refit(text, deg=5, knots=61, report=None):
    out = text
    for side in ("r", "l"):
        i = out.find(f'<CustomJoint name="fem_pat_{side}"')
        if i < 0:
            raise SystemExit(f"fem_pat_{side} not found")
        j = out.find("</CustomJoint>", i)
        block = out[i:j]
        for ax in AXES:
            a = block.find(f'<TransformAxis name="{ax}">')
            b = block.find("</TransformAxis>", a)
            ta = block[a:b]
            m = re.search(r"<x>([^<]*)</x>\s*<y>([^<]*)</y>", ta)
            x, y = _nums(m.group(1)), _nums(m.group(2))
            c = np.polyfit(x, y, deg)
            err = np.abs(np.polyval(c, x) - y).max()
            xs = np.linspace(x.min(), x.max(), knots)
            ys = np.polyval(c, xs)
            if report is not None:
                report.append((side, ax, err))
            new = (f"<x> {' '.join(f'{v:.8g}' for v in xs)}</x>\n" + " " * 0 +
                   f"<y> {' '.join(f'{v:.8g}' for v in ys)}</y>")
            ta2 = ta[:m.start()] + new + ta[m.end():]
            block = block[:a] + ta2 + block[b:]
        out = out[:i] + block + out[j:]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("inp"); ap.add_argument("out")
    ap.add_argument("--name", default=None, help="new model name (generic: GPK_v4_020)")
    ap.add_argument("--deg", type=int, default=5); ap.add_argument("--knots", type=int, default=61)
    a = ap.parse_args(argv)
    s = open(a.inp, encoding="utf-8").read()
    rep = []
    s = refit(s, a.deg, a.knots, rep)
    if a.name:
        s = re.sub(r'(<Model name=")[^"]*(")', r"\g<1>" + a.name + r"\2", s, count=1)
    open(a.out, "w", encoding="utf-8").write(s)
    for side, ax, e in rep:
        unit = "deg" if ax.startswith("rot") else "mm"
        print(f"fem_pat_{side} {ax}: max fit error {np.degrees(e) if unit == 'deg' else 1000 * e:.2f} {unit}")
    print("wrote", a.out)


if __name__ == "__main__":
    sys.exit(main())
