"""GPK_v4_020c: GPK_v4_020b with the TFL knee moment arm sign fixed.

In 019-020b the TFL via point on the femur (tfl_<s>-P3, x = +0.0107 m) sits anterior to the knee
axis, so TFL is a knee *extensor* (+9..+15 mm) where ChenFranklin2024 gives a flexor of 7-16 mm.
020c moves P3 to x = -0.020 m (both sides). pyosim sweep vs ChenFranklin2024 (right knee):

    x (m)    +0.0107  -0.010  -0.015  -0.0175  -0.020  -0.0225
    RMSE mm    22.8     9.2     5.4     3.8      3.0     3.7

P3 is on the femur, so the TFL hip moment arms are unchanged. Nothing else changes.
In scaled models x is multiplied by X_NEW / X_OLD so the femur scale factor is kept.

    python make_020c.py in.osim out.osim [--name GPK_v4_020c] [--x -0.020]
"""
import argparse, re

X_OLD, X_NEW = 0.0107, -0.020


def apply(text, x_new=X_NEW):
    n = 0
    for s in ("r", "l"):
        pat = re.compile(rf'(<PathPoint name="tfl_{s}-P3">.*?<location>)\s*(\S+)', re.S)
        m = pat.search(text)
        if not m:
            raise SystemExit(f"tfl_{s}-P3 not found")
        x = float(m.group(2)) * x_new / X_OLD
        text = text[:m.start(2)] + repr(x) + text[m.end(2):]
        n += 1
    return text, n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("dst")
    ap.add_argument("--name", default="GPK_v4_020c")
    ap.add_argument("--x", type=float, default=X_NEW, help="new generic x of tfl P3 (m)")
    a = ap.parse_args(argv)
    t = open(a.src, encoding="utf-8", newline="").read()
    t, n = apply(t, a.x)
    t = re.sub(r'(<Model name=")[^"]*', lambda m: m.group(1) + a.name, t, count=1)
    open(a.dst, "w", encoding="utf-8", newline="").write(t)
    print(f"{a.dst}: {n} TFL via points moved (x -> {a.x} generic)")


if __name__ == "__main__":
    main()
