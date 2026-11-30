"""GPK_v4_020b: GPK_v4_020 with the patella kinematics corrected so the quadriceps knee moment
arms match ChenFranklin2024 (see CHANGES.md).

020 smoothed the fem_pat splines but left vasti/RF moment arms ~10 mm too large in flexion.
020b adds a quadratic correction (in knee angle, rad) to fem_pat_<s> rotation1 / translation1 /
translation2, both sides, fitted with fit_020b.py (pyosim moment arms vs the literature CSV,
corrections bounded to 10 deg tilt / 5 mm translation over -145..+10 deg). The knots stay the
same; MultiplierFunction wrappers (scaled models) are kept. Nothing else changes.

    python make_020b.py in.osim out.osim [--name GPK_v4_020b] [--coef coef_020b.json]
"""
import argparse, json, os, re, sys
import numpy as np

AX = ("rotation1", "translation1", "translation2")
HERE = os.path.dirname(os.path.abspath(__file__))


def apply(text, coef, sides=("r", "l")):
    out = text
    for side in sides:
        i = out.find(f'<CustomJoint name="fem_pat_{side}"')
        if i < 0:
            raise SystemExit(f"fem_pat_{side} not found")
        j = out.find("</CustomJoint>", i)
        b = out[i:j]
        for ax in AX:
            a = b.find(f'<TransformAxis name="{ax}">'); e = b.find("</TransformAxis>", a); ta = b[a:e]
            m = re.search(r"<x>([^<]*)</x>\s*<y>([^<]*)</y>", ta)
            x = np.array(m.group(1).split(), float); y = np.array(m.group(2).split(), float)
            y = y + np.polyval(coef[ax], x)
            new = (f"<x> {' '.join(f'{v:.8g}' for v in x)}</x>\n"
                   f"<y> {' '.join(f'{v:.8g}' for v in y)}</y>")
            b = b[:a] + ta[:m.start()] + new + ta[m.end():] + b[e:]
        out = out[:i] + b + out[j:]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("inp"); ap.add_argument("out")
    ap.add_argument("--name", default=None)
    ap.add_argument("--coef", default=os.path.join(HERE, "coef_020b.json"))
    a = ap.parse_args(argv)
    coef = {k: np.array(v) for k, v in json.load(open(a.coef)).items() if k in AX}
    s = apply(open(a.inp, encoding="utf-8").read(), coef)
    if a.name:
        s = re.sub(r'(<Model name=")[^"]*(")', r"\g<1>" + a.name + r"\2", s, count=1)
    open(a.out, "w", encoding="utf-8").write(s)
    print("wrote", a.out)


if __name__ == "__main__":
    sys.exit(main())
