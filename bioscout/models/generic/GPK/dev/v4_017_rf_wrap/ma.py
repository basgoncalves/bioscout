import opensim as osim, numpy as np, pandas as pd
osim.Logger.setLevelString("error")
ik=osim.TimeSeriesTable("joint_angles.mot")
out={}
for tag,f in [("016","gpkv4_handsfield_scaled.osim"),("017","gpkv4_017_handsfield_scaled.osim")]:
    m=osim.Model(f); s=m.initSystem(); cs=m.getCoordinateSet()
    mus=m.getMuscles().get("recfem_l"); hip=cs.get("hip_flexion_l"); kn=cs.get("knee_angle_l")
    labels=ik.getColumnLabels(); t=ik.getIndependentColumn()
    rows=[]
    for i in range(ik.getNumRows()):
        row=ik.getRowAtIndex(i)
        for j,l in enumerate(labels):
            if cs.contains(l):
                c=cs.get(l); v=row[j]
                c.setValue(s, np.deg2rad(v) if c.getMotionType()==1 else v, False)
        m.assemble(s); m.realizePosition(s)
        rows.append((t[i],mus.computeMomentArm(s,hip),mus.computeMomentArm(s,kn),mus.getLength(s)))
    out[tag]=pd.DataFrame(rows,columns=["time","ma_hip","ma_knee","mtu_len"])
    # static sweep: everything 0, knee 0
    s=m.initSystem(); sw=[]
    for a in np.arange(-30,61,2):
        hip.setValue(s,np.deg2rad(a)); m.realizePosition(s); sw.append((a,mus.computeMomentArm(s,hip)))
    out[tag+"_sweep"]=pd.DataFrame(sw,columns=["hip_deg","ma_hip"])
for k,v in out.items(): v.to_csv(f"ma_{k}.csv",index=False)
a,b=out["016"],out["017"]
print("traj hip MA mm 016 min/max",round(a.ma_hip.min()*1e3,1),round(a.ma_hip.max()*1e3,1)," 017",round(b.ma_hip.min()*1e3,1),round(b.ma_hip.max()*1e3,1))
print("knee MA diff max mm",round(abs(a.ma_knee-b.ma_knee).max()*1e3,2))
print(pd.merge(out["016_sweep"],out["017_sweep"],on="hip_deg",suffixes=("_016","_017")).iloc[::5].assign(**{"ma_hip_016":lambda d:(d.ma_hip_016*1e3).round(1),"ma_hip_017":lambda d:(d.ma_hip_017*1e3).round(1)}))
