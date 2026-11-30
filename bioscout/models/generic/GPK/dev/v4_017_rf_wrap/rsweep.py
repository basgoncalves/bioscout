import opensim as osim, numpy as np, pandas as pd, subprocess
osim.Logger.setLevelString("off")
L=open("joint_angles.mot").read().splitlines(); h=[i for i,l in enumerate(L) if l.strip().lower()=="endheader"][0]
ik=pd.read_csv("joint_angles.mot",sep=r"\s+",skiprows=h+1).iloc[::3]
for R in [0.030,0.035,0.040,0.045]:
    subprocess.run(["python3","make_017.py","--radius",str(R),"gpkv4_handsfield_scaled.osim","tmp.osim"],capture_output=True)
    m=osim.Model("tmp.osim"); s=m.initSystem(); cs=m.getCoordinateSet(); fem=m.getBodySet().get("femur_l"); mus=m.getMuscles().get("recfem_l")
    p1=m.getComponent("/forceset/recfem_l/path/recfem_l-P1") if False else None
    rows=[]
    for _,row in ik.iterrows():
        for c in ik.columns[1:]:
            if cs.contains(c): q=cs.get(c); q.setValue(s,np.deg2rad(row[c]) if q.getMotionType()==1 else row[c],False)
        m.assemble(s); m.realizePosition(s)
        cp=mus.getGeometryPath().getCurrentPath(s)
        P=[np.array([ (lambda v:[v.get(0),v.get(1),v.get(2)])(m.getGround().findStationLocationInAnotherFrame(s,cp.get(i).getLocationInGround(s),fem)) ]).ravel() for i in range(cp.getSize())]
        d1=np.hypot(*P[0][:2]); nw=sum(cp.get(i).getConcreteClassName()=="PathWrapPoint" for i in range(cp.getSize()))
        arc=np.degrees(abs(np.arctan2(P[1][1],P[1][0])-np.arctan2(P[2][1],P[2][0]))) if nw==2 else 0
        rows.append((row.time,row.hip_flexion_l,mus.computeMomentArm(s,cs.get("hip_flexion_l"))*1e3,d1*1e3,arc,nw))
    d=pd.DataFrame(rows,columns=["t","hip","ma","p1dist","arc","nw"])
    e=d[d.hip<-10]
    print(f"R={R*1e3:.0f}mm  P1 min dist {d.p1dist.min():.0f}mm | wraps in {(d.nw==2).mean()*100:.0f}% frames | hip<-10deg: MA {e.ma.min():.1f}-{e.ma.max():.1f}mm, arc {e.arc.mean():.0f} deg | MA at hip>20: {d[d.hip>20].ma.mean():.1f}")
