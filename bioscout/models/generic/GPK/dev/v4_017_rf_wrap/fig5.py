"""K2L Gehen_01, GPK_v4_016 + handsfield pct05: per DOF (rows) - moment contributions | moment arms | norm. fibre length."""
import sys, re, numpy as np, pandas as pd, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import contrib; TAG=sys.argv[1] if len(sys.argv)>1 else '016'; SUF='' if TAG=='016' else '_017'; MODEL='GPK_v4_016' if TAG=='016' else 'GPK_v4_017 (RF + sartorius hip wrap, r 35 mm)'; G={"Vasti":r"vas(int|lat|med)_l","Rectus femoris":r"recfem_l","Iliopsoas":r"(iliacus|psoas)_l","TFL":r"tfl_l",
   "Hamstrings":r"(bflh|bfsh|semimem|semiten)_l","Gastrocnemius":r"gas(lat|med)_l","Soleus":r"soleus_l",
   "Dorsiflexors":r"(tibant|edl|ehl)_l","Glut max":r"glmax\d_l","Glut med + min":r"(glmed\d|glmin\d)_l",
   "Hip adductors":r"(add\w+|grac|pect)_l","Hip rotators":r"(piri|quad_fem|obt_\w+|gemelli_\w+)_l",
   "Other L muscles (incl. sartorius)":r"(sart|fdl|fhl|perbrev|perlong|tibpost)_l"}
M=90.235; DOF=["hip_flexion_l","hip_adduction_l","hip_rotation_l","knee_angle_l","knee_adduction_l","ankle_angle_l","subtalar_angle_l"]
LAB={"hip_flexion_l":"hip flexion","hip_adduction_l":"hip adduction","hip_rotation_l":"hip int. rotation","knee_angle_l":"knee extension",
     "knee_adduction_l":"knee adduction","ankle_angle_l":"ankle dorsiflexion","subtalar_angle_l":"subtalar inversion"}
def sto(p):
    L=open(p).read().splitlines(); i=[k for k,l in enumerate(L) if l.strip().lower()=="endheader"][0]
    return pd.read_csv(p,sep=r"\s+",skiprows=i+1)
F=sto(f"out_{TAG}/SO_StaticOptimization_force.sto").set_index("time"); idm=sto("inverse_dynamics.sto")
nfl=pd.read_csv(f"all_nfl_equil{SUF}.csv",index_col=0); t=nfl.index.values
grp=lambda mu:next((g for g,p in G.items() if re.fullmatch(p,mu)),None)
names=list(G)+["Reserve"]
col={"Vasti":"#9ecae1","Rectus femoris":"#d62728","Iliopsoas":"#ff7f0e","TFL":"#e6ab02","Hamstrings":"#2ca02c",
     "Gastrocnemius":"#1f4e9c","Soleus":"#6baed6","Dorsiflexors":"#17becf","Glut max":"#6a3d9a","Glut med + min":"#c5b0d5",
     "Hip adductors":"#8c564b","Hip rotators":"#e377c2","Other L muscles (incl. sartorius)":"#bcbd22","Reserve":"0.45"}
fig,ax=plt.subplots(7,3,figsize=(19,27),sharex=True)
for r,d in enumerate(DOF):
    ma=pd.read_csv(f"all_ma_{d}{SUF}.csv",index_col=0); mus=[m for m in ma if ma[m].abs().max()>0.002 and grp(m)]
    mom=ma[mus].values*F[mus].values/M
    parts={g:mom[:,[grp(m)==g for m in mus]].sum(axis=1) for g in G}; parts["Reserve"]=F[d+"_reserve"].values/M if d+"_reserve" in F else np.zeros(len(t))
    a=ax[r,0]; pos=np.zeros(len(t)); neg=np.zeros(len(t))
    for n in names:
        y=parts[n]; yp=np.clip(y,0,None); yn=np.clip(y,None,0)
        a.fill_between(t,pos,pos+yp,color=col[n],lw=0,label=n if r==0 else None); pos+=yp
        a.fill_between(t,neg,neg+yn,color=col[n],lw=0); neg+=yn
    a.plot(t,sum(parts.values()),"k",lw=1,label="muscles + reserve" if r==0 else None)
    a.plot(idm.time,idm[d+"_moment"]/M,"m--",lw=1.2,label="inverse dynamics" if r==0 else None)
    a.axhline(0,c="k",lw=.4); a.set_ylabel(f"{LAB[d]} (+)\nmoment (N·m/kg)"); a.set_title(f"{d} — contributions",fontsize=10)
    imp=np.abs(mom).sum(axis=0); top=[mus[i] for i in np.argsort(imp)[::-1][:5]]+[x for x in ("recfem_l","sart_l") if x in mus]
    for j,mu in enumerate(sorted(mus,key=lambda x:x in ("recfem_l","sart_l"))):
        lw=3 if mu in ("recfem_l","sart_l") else (2 if mu in top else .8); al=1 if mu in top else .45
        ax[r,1].plot(t,ma[mu]*1000,c=col[grp(mu)],lw=lw,alpha=al)
        ax[r,2].plot(t,nfl[mu],c=col[grp(mu)],lw=lw,alpha=al)
        if mu in top:
            for k,y in [(1,ma[mu].values[-1]*1000),(2,nfl[mu].values[-1])]: ax[r,k].annotate(mu.replace("_l",""),(t[-1],y),xytext=(3,0),textcoords="offset points",fontsize=7,color=col[grp(mu)],va="center")
    ax[r,1].axhline(0,c="k",lw=.4); ax[r,1].set_ylabel("moment arm (mm)"); ax[r,1].set_title(f"{d} — moment arms ({len(mus)} muscles; bold = top 5 by |F×r| impulse + rectus femoris (red) & sartorius (olive), thick)",fontsize=10)
    for y in (0.5,1,1.5): ax[r,2].axhline(y,c="k",lw=.4,ls=":" if y!=1 else "--")
    ax[r,2].set_ylabel("norm. fibre length (l/l0)"); ax[r,2].set_title(f"{d} — fibre length of the same muscles",fontsize=10)
for a in ax.flat: a.axvspan(5.833,6.542,color="0.3",alpha=.06,zorder=0)
for a in ax[-1]: a.set_xlabel("time (s) — shaded = left stance")
for a in ax[:,1:].flat: a.set_xlim(t[0],t[-1]+0.17)
fig.legend(loc="upper center",ncol=8,fontsize=9,frameon=False,bbox_to_anchor=(0.5,0.975))
fig.suptitle(f"K2L Gehen_01 · {MODEL} · gpkv4_handsfield_pct05 (SO) · left leg — moments | moment arms | normalised fibre length (Millard, tendon equilibrium at SO activation)",fontsize=13)
fig.tight_layout(rect=(0,0,1,0.96)); fig.savefig(f"fig5_alldof_moments_ma_nfl_{TAG}.png",dpi=110); print("ok")
