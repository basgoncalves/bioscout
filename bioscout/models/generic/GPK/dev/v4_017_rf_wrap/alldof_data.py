"""Per-frame moment arms (7 left DOFs), and normalised fibre length (Millard, tendon equilibrium at SO activation)
for every left-leg muscle; model gpkv4_handsfield_scaled (GPK_v4_016), K2L Gehen_01, handsfield pct05 SO."""
import sys, numpy as np, pandas as pd, opensim as osim
TAG=sys.argv[1] if len(sys.argv)>1 else '016'; SUF='' if TAG=='016' else '_017'
osim.Logger.setLevelString("off")
DOF=["hip_flexion_l","hip_adduction_l","hip_rotation_l","knee_angle_l","knee_adduction_l","ankle_angle_l","subtalar_angle_l"]
def sto(p):
    L=open(p).read().splitlines(); i=[k for k,l in enumerate(L) if l.strip().lower()=="endheader"][0]
    return pd.read_csv(p,sep=r"\s+",skiprows=i+1)
ik=sto("joint_angles.mot").set_index("time"); A=sto(f"out_{TAG}/SO_StaticOptimization_activation.sto")
m=osim.Model(f"gpkv4_{'' if TAG=='016' else '017_'}handsfield_scaled.osim"); s=m.initSystem(); cs=m.getCoordinateSet(); MS=m.getMuscles()
mus=[MS.get(i).getName() for i in range(MS.getSize()) if MS.get(i).getName().endswith("_l")]
ma={d:[] for d in DOF}; nfl=[]; nfl_rigid=[]
for _,r in A.iterrows():
    row=ik.iloc[np.argmin(abs(ik.index.values-r.time))]
    for c in ik.columns:
        if cs.contains(c): k=cs.get(c); k.setValue(s,np.deg2rad(row[c]) if k.getMotionType()==1 else row[c],False)
    m.assemble(s)
    for n in mus:
        mu=MS.get(n); mu.setActivation(s,max(float(r[n]),0.01))
    m.equilibrateMuscles(s); m.realizeDynamics(s)
    for d in DOF: ma[d].append([MS.get(n).computeMomentArm(s,cs.get(d)) for n in mus])
    nfl.append([MS.get(n).getNormalizedFiberLength(s) for n in mus])
    rr=[]
    for n in mus:
        mu=MS.get(n); l0=mu.getOptimalFiberLength(); h=l0*np.sin(mu.getPennationAngleAtOptimalFiberLength())
        rr.append(np.sqrt(max(mu.getLength(s)-mu.getTendonSlackLength(),0)**2+h**2)/l0)
    nfl_rigid.append(rr)
t=A.time.values
for d in DOF: pd.DataFrame(ma[d],index=t,columns=mus).to_csv(f"all_ma_{d}{SUF}.csv")
pd.DataFrame(nfl,index=t,columns=mus).to_csv(f"all_nfl_equil{SUF}.csv"); pd.DataFrame(nfl_rigid,index=t,columns=mus).to_csv(f"all_nfl_rigid{SUF}.csv")
print(len(mus),"muscles",len(t),"frames")
