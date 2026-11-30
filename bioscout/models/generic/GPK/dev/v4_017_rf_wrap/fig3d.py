"""Pre (GPK_v4_016) vs post (GPK_v4_017) rectus femoris path, K2L scaled handsfield model,
left leg at Gehen_01 peak hip extension. Sagittal (lab X-Y) projection of the OpenSim scene."""
import opensim as osim, numpy as np, re, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, pandas as pd
R_WRAP=0.035
from matplotlib.collections import PolyCollection
osim.Logger.setLevelString("off")
def vtp(f):
    t=open(f).read(); arr=re.findall(r'<DataArray[^>]*>(.*?)</DataArray>',t,re.S)
    P=np.array(arr[1].split(),float).reshape(-1,3); con=np.array(arr[2].split(),int); off=np.array(arr[3].split(),int)
    polys=np.split(con,off[:-1]); return P,polys
ik=pd.read_csv("joint_angles.mot",sep=r"\s+",skiprows=[i for i,l in enumerate(open("joint_angles.mot")) if True][:0] or None, comment=None, engine="python") if False else None
L=open("joint_angles.mot").read().splitlines(); h=[i for i,l in enumerate(L) if l.strip().lower()=="endheader"][0]
ik=pd.read_csv("joint_angles.mot",sep=r"\s+",skiprows=h+1)
row=ik.iloc[ik[ik.time>6.0].hip_flexion_l.idxmin()]; T=row.time
def scene(f):
    m=osim.Model(f); m.finalizeConnections(); s=m.initSystem(); cs=m.getCoordinateSet()
    for c in ik.columns[1:]:
        if cs.contains(c):
            q=cs.get(c); q.setValue(s,np.deg2rad(row[c]) if q.getMotionType()==1 else row[c],False)
    m.assemble(s); m.realizePosition(s)
    meshes=[]
    for g in m.getComponentsList():
        if g.getConcreteClassName()=="Mesh":
            g=osim.Mesh.safeDownCast(g); fn=g.getGeometryFilename()
            if fn not in ("l_pelvis.vtp","r_pelvis.vtp","sacrum.vtp","l_femur.vtp","l_patella.vtp","tibia_l.vtp"): continue
            X=g.getFrame().getTransformInGround(s); R=np.array([[X.R().get(i,j) for j in range(3)] for i in range(3)]); p=np.array([X.p().get(i) for i in range(3)])
            sf=np.array([g.get_scale_factors().get(i) for i in range(3)])
            P,polys=vtp("geom/"+fn); meshes.append(((P*sf)@R.T+p,polys))
    paths={}
    for name in ["recfem_l","sart_l","iliacus_l","psoas_l"]:
        gp=m.getMuscles().get(name).getGeometryPath(); cp=gp.getCurrentPath(s); pts=[]
        for i in range(cp.getSize()):
            pp=cp.get(i); pts.append([pp.getLocationInGround(s).get(k) for k in range(3)])
            w=osim.PathWrapPoint.safeDownCast(pp)
            if w is not None and i+1<cp.getSize() and osim.PathWrapPoint.safeDownCast(cp.get(i+1)) is not None:
                X=w.getParentFrame().getTransformInGround(s); R=np.array([[X.R().get(a,b) for b in range(3)] for a in range(3)]); p=np.array([X.p().get(a) for a in range(3)])
                wp=w.getWrapPath(s); pts+= [ (R@np.array([wp.get(j).get(k) for k in range(3)])+p).tolist() for j in range(wp.getSize())]
        paths[name]=np.array(pts)
    fem=m.getBodySet().get("femur_l"); X=fem.getTransformInGround(s)
    Rf=np.array([[X.R().get(i,j) for j in range(3)] for i in range(3)]); pf=np.array([X.p().get(i) for i in range(3)])
    tf=lambda P:(np.asarray(P)-pf)@Rf          # ground -> femur_l frame (x anterior, y up, z lateral-ish)
    meshes=[(tf(P),pl) for P,pl in meshes]; paths={k:tf(v) for k,v in paths.items()}; hjc=np.zeros(3)
    ma=(m.getMuscles().get("recfem_l").computeMomentArm(s,cs.get("hip_flexion_l")),m.getMuscles().get("sart_l").computeMomentArm(s,cs.get("hip_flexion_l")))
    return meshes,paths,hjc,ma
fig,ax=plt.subplots(1,2,figsize=(12,7.5))
for a,(f,ttl) in zip(ax,[("gpkv4_handsfield_scaled.osim","GPK_v4_016 (no hip wrap)"),("gpkv4_017_handsfield_scaled.osim","GPK_v4_017 (RF_at_femhead_l, r = 35 mm; recfem + sart)")]):
    meshes,paths,hjc,ma=scene(f)
    for P,polys in meshes:
        a.add_collection(PolyCollection([P[pl][:,:2] for pl in polys if len(pl)>=3],facecolor="#e8dcc0",edgecolor="#b8a888",lw=.2,alpha=.55,zorder=1))
    for n,c in [("iliacus_l","#7f7fbf"),("psoas_l","#5f5f9f")]: a.plot(*paths[n][:,:2].T,c=c,lw=3,alpha=.7,zorder=2,label=n)
    a.plot(*paths["sart_l"][:,:2].T,c="#bcbd22",lw=3.5,zorder=3,label="sart_l")
    a.plot(*paths["recfem_l"][:,:2].T,c="#d62728",lw=4,zorder=3,label="recfem_l")
    a.add_patch(plt.Circle(hjc[:2],R_WRAP,fill=False,ls="--" if "016" in ttl else "-",ec="c",lw=2,zorder=4,label="RF_at_femhead_l (r 35 mm)" if "017" in ttl else "where 017 wraps"))
    a.plot(*hjc[:2],"k+",ms=12,mew=2,zorder=5)
    a.set_title(f"{ttl}\nhip MA: recfem {ma[0]*1000:.1f} mm, sart {ma[1]*1000:.1f} mm",fontsize=11)
    a.set_xlim(hjc[0]-0.13,hjc[0]+0.13); a.set_ylim(hjc[1]-0.22,hjc[1]+0.12); a.set_aspect("equal"); a.set_xlabel("femur_l x (m, anterior)"); a.legend(fontsize=8,loc="lower left")
ax[0].set_ylabel("femur_l y (m, proximal)")
fig.suptitle(f"K2L Gehen_01, left hip at peak extension (t = {T:.3f} s, hip flexion {row.hip_flexion_l:.1f}°) — femur_l sagittal plane (wrap cylinder seen end-on)",fontsize=12)
fig.tight_layout(); fig.savefig("fig1_model_pre_post.png",dpi=150); print("ok",T)
