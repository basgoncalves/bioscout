"""Wrap-radius sweep (recfem + sart over RF_at_femhead): 016 (none), 35 (017), 40, 45, 50 mm.
K2L Gehen_01, handsfield pct05 settings. Moment arms, forces, hip/knee JCF vs in vivo knee JCF."""
import numpy as np, pandas as pd, opensim as osim, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
osim.Logger.setLevelString("off"); BW=90.235*9.81
T=[("016","no wrap","0.45","gpkv4_handsfield_scaled.osim"),("017","35 mm","#fdae61","gpkv4_017_handsfield_scaled.osim"),
   ("r40","40 mm","#f46d43","gpkv4_r40_handsfield_scaled.osim"),("r45","45 mm","#d73027","gpkv4_r45_handsfield_scaled.osim"),("r50","50 mm","#7f0000","gpkv4_r50_handsfield_scaled.osim")]
def sto(p):
    L=open(p).read().splitlines(); i=[k for k,l in enumerate(L) if l.strip().lower()=="endheader"][0]
    return pd.read_csv(p,sep=r"\s+",skiprows=i+1)
ik=sto("joint_angles.mot"); iv=sto("invivo_jcf.mot")
J={"hip":"hip_l_on_femur_l_in_femur_l","knee":"tibial_plat_weld_l_on_tibia_l_in_tibia_l"}
def ma(f,tag):
    m=osim.Model(f); s=m.initSystem(); cs=m.getCoordinateSet(); out=[]; nfl=[]
    act=sto(f"out_{tag}/SO_StaticOptimization_activation.sto")
    for _,r in ik.iterrows():
        for c in ik.columns[1:]:
            if cs.contains(c): q=cs.get(c); q.setValue(s,np.deg2rad(r[c]) if q.getMotionType()==1 else r[c],False)
        m.assemble(s); h=cs.get("hip_flexion_l"); a=act.iloc[np.argmin(abs(act.time.values-r.time))]
        for n in ("recfem_l","sart_l"): m.getMuscles().get(n).setActivation(s,max(float(a[n]),0.01))
        m.equilibrateMuscles(s); m.realizeDynamics(s)
        out.append([m.getMuscles().get(n).computeMomentArm(s,h)*1e3 for n in ("recfem_l","sart_l")])
        nfl.append([m.getMuscles().get(n).getNormalizedFiberLength(s) for n in ("recfem_l","sart_l")])
    return np.array(out),np.array(nfl)
fig,ax=plt.subplots(7,1,figsize=(9,22),sharex=True); rows=[]
st=lambda t:(t>=5.833)&(t<=6.542)
for tag,lab,c,f in T:
    A,N=ma(f,tag); F=sto(f"out_{tag}/SO_StaticOptimization_force.sto"); R=sto(f"out_{tag}/JRA_full_JRA_ReactionLoads.sto")
    ax[0].plot(ik.time,A[:,0],c=c,lw=2,label=lab); ax[1].plot(ik.time,A[:,1],c=c,lw=2)
    ax[2].plot(ik.time,N[:,0],c=c,lw=2); ax[2].plot(ik.time,N[:,1],c=c,lw=1.3,ls='--')
    ax[3].plot(F.time,F.recfem_l/BW,c=c,lw=1.6); ax[4].plot(F.time,(F.iliacus_l+F.psoas_l)/BW,c=c,lw=1.6)
    jc={k:np.linalg.norm(R[[v+"_fx",v+"_fy",v+"_fz"]].values,axis=1)/BW for k,v in J.items()}
    ax[5].plot(R.time,jc["hip"],c=c,lw=1.6); ax[6].plot(R.time,jc["knee"],c=c,lw=1.6)
    t=R.time.values; s=st(t); meas=np.interp(t,iv.time,iv.knee_measured_f_BW)
    e=jc["knee"][s]-meas[s]; pk=lambda x:x[s].max()
    rows.append(dict(wrap=lab,RF_MA_min_mm=A[:,0].min().round(1),sart_MA_min_mm=A[:,1].min().round(1),
        RF_nfl_min=N[:,0].min().round(2),RF_nfl_max=N[:,0].max().round(2),sart_nfl_min=N[:,1].min().round(2),sart_nfl_max=N[:,1].max().round(2),RF_force_stance_mean_BW=round((F.recfem_l/BW)[st(F.time.values)].mean(),3),iliopsoas_stance_mean_BW=round(((F.iliacus_l+F.psoas_l)/BW)[st(F.time.values)].mean(),3),
        hip_peak_BW=round(pk(jc["hip"]),2),knee_peak_BW=round(pk(jc["knee"]),2),knee_meas_peak_BW=round(meas[s].max(),2),
        knee_RMSE_BW=round(np.sqrt(np.mean(e**2)),3),knee_r=round(np.corrcoef(jc["knee"][s],meas[s])[0,1],3)))
ax[6].plot(iv.time,iv.knee_measured_f_BW,"k--",lw=1.5,label="in vivo (implant)")
for a,y in zip(ax,["recfem_l hip flexion\nmoment arm (mm)","sart_l hip flexion\nmoment arm (mm)","norm. fibre length (l/l0)\nrecfem solid, sart dashed","recfem_l force (BW)","iliacus + psoas\nforce (BW)","hip_l JCF (BW)","knee_l JCF (BW)"]):
    a.set_ylabel(y); a.axvspan(5.833,6.542,color="0.3",alpha=.06)
ax[0].legend(title="RF_at_femhead radius",fontsize=8); ax[6].legend(fontsize=8); ax[6].set_xlabel("time (s) — shaded = left stance")
ax[0].set_title("K2L Gehen_01 · gpkv4_handsfield_pct05 · wrap-radius sweep (recfem + sartorius)")
ax[2].axhline(1,c='k',lw=.5,ls=':')
fig.tight_layout(); fig.savefig("fig6_wrap_radius_sweep.png",dpi=130)
d=pd.DataFrame(rows); d.to_csv("wrap_radius_sweep.csv",index=False); print(d.to_string(index=False))
