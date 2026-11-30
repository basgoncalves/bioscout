"""recfem_l force and its contribution to hip_l / knee_l JCF, GPK_v4_016 vs GPK_v4_017,
K2L Gehen_01, gpkv4_handsfield_pct05 settings (handsfield scaled model, percent_05 reserves).
RF contribution = (JRA with all SO forces - JRA with recfem_l force set to 0), projected on the total JCF."""
import pandas as pd, numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
BW=90.235*9.81
def sto(p):
    L=open(p).read().splitlines(); i=[k for k,l in enumerate(L) if l.strip().lower()=="endheader"][0]
    return pd.read_csv(p,sep=r"\s+",skiprows=i+1)
J={"hip_l":"hip_l_on_femur_l_in_femur_l","knee_l":"tibial_plat_weld_l_on_tibia_l_in_tibia_l"}
def load(tag):
    f=sto(f"out_{tag}/SO_StaticOptimization_force.sto"); a=sto(f"out_{tag}/JRA_full_JRA_ReactionLoads.sto"); b=sto(f"out_{tag}/JRA_norf_JRA_ReactionLoads.sto")
    d={"t":a.time.values,"F":f.recfem_l.values/BW,"hf":(f.iliacus_l+f.psoas_l).values/BW,"t_f":f.time.values}
    for j,c in J.items():
        A=a[[c+"_fx",c+"_fy",c+"_fz"]].values; B=b[[c+"_fx",c+"_fy",c+"_fz"]].values
        tot=np.linalg.norm(A,axis=1); d[j]=tot/BW; d[j+"_rf"]=np.einsum("ij,ij->i",A-B,A/tot[:,None])/BW
    return d
D={t:load(t) for t in ("016","017")}
ma={t:pd.read_csv(f"ma_{t}.csv") for t in ("016","017")}
sty={"016":dict(c="0.45",ls="-",label="GPK_v4_016"),"017":dict(c="#d62728",ls="-",label="GPK_v4_017 (RF hip wrap, r 35 mm)")}
fig,ax=plt.subplots(5,1,figsize=(8.5,15),sharex=True)
for t,d in D.items():
    s=sty[t]
    ax[0].plot(ma[t].time,ma[t].ma_hip*1e3,**s)
    ax[1].plot(d["t_f"],d["F"],**s)
    ax[2].plot(d["t_f"],d["hf"],**s)
    for k,j in [(3,"hip_l"),(4,"knee_l")]:
        ax[k].plot(d["t"],d[j],c=s["c"],lw=1,alpha=.45,label=f"{s['label']} total")
        ax[k].plot(d["t"],d[j+"_rf"],c=s["c"],lw=2.2,label=f"{s['label']} rectus femoris")
ax[0].set_ylabel("recfem_l hip flexion\nmoment arm (mm)"); ax[0].legend(fontsize=8)
ax[1].set_ylabel("recfem_l force (BW)"); ax[2].set_ylabel("iliacus_l + psoas_l\nforce (BW)")
ax[3].set_ylabel("hip_l JCF (BW)"); ax[4].set_ylabel("knee_l JCF (BW)\n(tibial plateau)"); ax[4].set_xlabel("time (s)")
for a in ax[3:]: a.legend(fontsize=7,ncol=2)
for a in ax: a.axvspan(5.833,6.542,color="0.92",zorder=0)
ax[0].set_title("K2L Gehen_01 · gpkv4_handsfield_pct05 settings · left leg — shaded = left stance")
fig.tight_layout(); fig.savefig("fig2_rf_force_jcf_016_vs_017.png",dpi=150)
st=lambda x,tt,a,b:x[(tt>=a)&(tt<=b)]
for t,d in D.items():
    print(t,"RF peak %.2f BW | stance peak hip %.2f knee %.2f | RF contrib peak hip %.2f knee %.2f | RF impulse-mean stance hip %.3f knee %.3f"%(
      d["F"].max(), st(d["hip_l"],d["t"],5.833,6.542).max(), st(d["knee_l"],d["t"],5.833,6.542).max(),
      d["hip_l_rf"].max(), d["knee_l_rf"].max(), st(d["hip_l_rf"],d["t"],5.833,6.542).mean(), st(d["knee_l_rf"],d["t"],5.833,6.542).mean()))
w=lambda d,k:st(d[k],d["t"],6.35,6.55)
print("pre-swing 6.35-6.55 mean: RF force 016 %.3f 017 %.3f BW; hipJCF 016 %.2f 017 %.2f; kneeJCF 016 %.2f 017 %.2f"%(
  st(D['016']['F'],D['016']['t_f'],6.35,6.55).mean(),st(D['017']['F'],D['017']['t_f'],6.35,6.55).mean(),
  w(D['016'],'hip_l').mean(),w(D['017'],'hip_l').mean(),w(D['016'],'knee_l').mean(),w(D['017'],'knee_l').mean()))
oc=pd.read_csv("orig_contributions.csv"); k=oc[(oc.joint=="knee_l")].groupby("time").total_mag.first()/BW; h=oc[(oc.joint=="hip_l")].groupby("time").total_mag.first()/BW
print("check vs bioscout totals: knee max %.2f vs mine %.2f; hip max %.2f vs mine %.2f"%(k.max(),D['016']['knee_l'].max(),h.max(),D['016']['hip_l'].max()))
