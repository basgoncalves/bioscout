"""Hip contact force of the 021 JCF-test iterations vs the OrthoLoad implant (H1, left hip, Walking_01).
Reads only OpenSim SO -> JRA output (jra_so.sto); writes nothing into the iterations.
Peaks: left stance (Left Foot Contact 6.162 s -> Left Foot Off 6.8286 s), first/second half of stance.
Usage: python compare_021.py [SESSION]   -> prints a table and writes compare_021.csv here
"""
import sys, math, csv, bisect
from pathlib import Path
S = Path(sys.argv[1] if len(sys.argv) > 1 else
         Path(__file__).parents[6] / 'example_data/orthoload/simulations/H1_orthoload/11_05_06')
ITS = ['gpk_v4_017'] + [f'gpk_v4_019{x}' for x in ['a','b','c','d','e','f','f_k0p5','f_k1','f_k2','f_k5']] + ['gpk_v4_020', 'gpk_v4_020b', 'gpk_v4_020c', 'gpk_v4_021', 'gpk_v4_021_pm05', 'gpk_v4_021_pm1', 'gpk_v4_021_pm2']
T0, T1 = 6.162, 6.8286
BW = 77.498 * 9.81

def rd(f):
    L = Path(f).read_text().split('\n'); i = next(k for k, l in enumerate(L) if l.strip() == 'endheader')
    return L[i + 1].split('\t'), [list(map(float, l.split('\t'))) for l in L[i + 2:] if l.strip()]

def peaks(s):
    tm = (T0 + T1) / 2
    a = [v for t, v in s if T0 <= t < tm]; b = [v for t, v in s if tm <= t <= T1]
    return max(a), max(b)

h, r = rd(S / '2_experimental/Walking_01/invivo_jcf.mot'); j = h.index('hip_measured_f_BW')
iv = [(x[0], x[j]) for x in r]
p1, p2 = peaks(iv)
rows = [('in vivo', p1, p2, float('nan'))]
for it in ITS:
    f = S / f'3_iterations/{it}/Walking_01/joint_contact_forces/jra_so.sto'
    if not f.exists():
        rows.append((it, float('nan'), float('nan'), float('nan'))); continue
    h, r = rd(f); c = [h.index('hip_l_on_femur_l_in_femur_l_f' + a) for a in 'xyz']
    s = [(x[0], math.sqrt(sum(x[k] ** 2 for k in c)) / BW) for x in r]
    ts = [t for t, _ in s]
    e = [(s[min(bisect.bisect_left(ts, t), len(s) - 1)][1] - v) ** 2 for t, v in iv if T0 <= t <= T1]
    rows.append((it,) + peaks(s) + (math.sqrt(sum(e) / len(e)),))
print(f"{'iteration':<18}{'1st BW':>8}{'2nd BW':>8}{'RMSE':>7}   (left stance)")
for n, a, b, e in rows:
    print(f"{n:<18}{a:8.2f}{b:8.2f}{e:7.2f}")
with open(Path(__file__).with_name('compare_021.csv'), 'w', newline='') as fh:
    csv.writer(fh).writerows([('iteration', 'peak1_bw', 'peak2_bw', 'rmse_bw')] + rows)
