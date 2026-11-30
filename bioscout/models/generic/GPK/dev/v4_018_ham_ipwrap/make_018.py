"""GPK_v4_017 -> GPK_v4_018: hamstring origins back to Rajagopal 2015 + iliopsoas brim pulley +20 mm anterior.

1. Hamstrings (bflh, semimem, semiten; both sides): origin P1 on the pelvis raised to the Rajagopal2015
   height. GPK moved these ~11-13 mm lower than Rajagopal (y: bflh -0.1191->-0.1321, semimem -0.1140->-0.1250,
   semiten -0.1253->-0.1388 in the generic). x and z are already identical. The shift is the generic
   difference times the pelvis y scale factor (--pelvis-sy, 1 for the generic).
   addmagIsch (also moved ~11 mm lower by GPK) is left as is.
2. Iliopsoas (iliacus, psoas; both sides): wrap cylinders IL_at_brim/PS_at_brim AND via point P2 moved
   +20 mm anterior (+x, pelvis frame) together = arm gpkv4_ipwrapT_a20 from
   Charite_Data/code/muscle_sensitivity/moment_arms (hip RMSE H2R Gehen_01 1.06 -> 0.65 BW at 20 % reserves).
   Absolute 20 mm, NOT scaled (same as the tested arm).
3. Model name -> GPK_v4_018.
usage: python make_018.py [--pelvis-sy 0.9954] in.osim out.osim [in2 out2 ...]"""
import sys
from lxml import etree as ET
DY = {"bflh": 0.0130, "semimem": 0.0110, "semiten": 0.0135}   # Rajagopal2015 - GPK_v4_016 (generic, m)
IP = {"iliacus": "IL_at_brim", "psoas": "PS_at_brim"}; SHIFT = 0.020
args = sys.argv[1:]; sy = 1.0
if args and args[0] == "--pelvis-sy": sy = float(args[1]); args = args[2:]
def xyz(e): return [float(v) for v in e.text.split()]
def put(e, v): e.text = " ".join(f"{x:.12g}" for x in v)
def make(src, dst):
    t = ET.parse(src); r = t.getroot(); log = []
    for s in "rl":
        for m, dy in DY.items():
            mus = r.find(f".//*[@name='{m}_{s}']")
            p1 = next(p for p in mus.iter("PathPoint") if p.get("name").endswith("-P1"))
            assert p1.findtext("socket_parent_frame").endswith("pelvis"), (m, s)
            loc = p1.find("location"); v = xyz(loc); old = v[1]; v[1] += dy * sy; put(loc, v)
            log.append(f"{m}_{s} P1 y {old:.5f} -> {v[1]:.5f}")
        for m, w in IP.items():
            wc = r.find(f".//Body[@name='pelvis']//*[@name='{w}_{s}']")
            tn = wc.find("translation"); v = xyz(tn); old = v[0]; v[0] += SHIFT; put(tn, v)
            log.append(f"{w}_{s} x {old:.5f} -> {v[0]:.5f}")
            mus = r.find(f".//*[@name='{m}_{s}']")
            p2 = next(p for p in mus.iter("PathPoint") if p.get("name").endswith("-P2"))
            loc = p2.find("location"); v = xyz(loc); old = v[0]; v[0] += SHIFT; put(loc, v)
            log.append(f"{m}_{s} P2 x {old:.5f} -> {v[0]:.5f}")
    mdl = r.find("Model"); mdl.set("name", mdl.get("name").replace("GPK_v4_017", "GPK_v4_018"))
    t.write(dst, xml_declaration=True, encoding="UTF-8")
    print(dst, f"(pelvis sy {sy})"); print("  " + "\n  ".join(log))
for a, b in zip(args[0::2], args[1::2]): make(a, b)
