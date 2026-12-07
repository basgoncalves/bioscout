"""GPK_v4_021 family -- JCF tests on OrthoLoad H1 (plain XML, no OpenSim needed).

  GPK_v4_021        = GPK_v4_020c with the hip ligaments removed (they compress the hip: 019 tests on H2R)
  GPK_v4_021_pm<s>  = GPK_v4_021 + passive hip-flexion moment on hip_flexion_r/l
                      (ExpressionBasedCoordinateForce, hip term of Riener & Edrich 1999 with knee = 0,
                       shifted to 0 N*m at neutral, scaled by s). It is a generalised force:
                       it unloads the muscles without adding joint compression.

    M(q) = s * ( exp(1.4655 - 0.0750*d) - exp(1.3403 + 0.0305*d) - 0.50892 ),  d = q in degrees
    (+ = flexion). s=1: ~5.8 N*m at -10 deg, ~10.4 N*m at -15 deg, ~-9.6 N*m at +30 deg.

Usage: python make_021.py ../v4_020/GPK_v4_020c.osim
"""
import re, sys, math
from pathlib import Path

D = 57.29578
def expr(s):
    return (f"{s}*(exp(1.4655-0.0750*q*{D})-exp(1.3403+0.0305*q*{D})-0.50892)")

def strip_ligaments(t):
    return re.sub(r'\s*<Ligament name="[^"]*">.*?</Ligament>', '', t, flags=re.S)

def add_pm(t, s):
    block = ''.join(f'''
				<ExpressionBasedCoordinateForce name="hip_passive_{side}">
					<coordinate>hip_flexion_{side}</coordinate>
					<expression>{expr(s)}</expression>
				</ExpressionBasedCoordinateForce>''' for side in 'rl')
    i = t.index('<ForceSet name="forceset">'); j = t.index('<objects>', i) + len('<objects>')
    return t[:j] + block + t[j:]

def rename(t, name):
    return re.sub(r'<Model name="[^"]*"', f'<Model name="{name}"', t, count=1)

src = Path(sys.argv[1]).read_text(encoding='utf8')
base = strip_ligaments(src)
assert '<Ligament' not in base
Path('GPK_v4_021.osim').write_text(rename(base, 'GPK_v4_021'), encoding='utf8')
for tag, s in [('05', 0.5), ('1', 1.0), ('2', 2.0)]:
    n = f'GPK_v4_021_pm{tag}'
    Path(n + '.osim').write_text(rename(add_pm(base, s), n), encoding='utf8')
for d in (-15, -10, 0, 30):
    print(d, round(math.exp(1.4655-0.075*d)-math.exp(1.3403+0.0305*d)-0.50892, 2), 'N*m (s=1)')
