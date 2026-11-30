"""Stacked JCF contributions (hip_l, knee_l), GPK_v4_016 vs GPK_v4_017, K2L Gehen_01, handsfield pct05 settings."""
import re, numpy as np, pandas as pd, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from contrib import G
BW=90.235*9.81
J={"hip_l":"hip_l_on_femur_l_in_femur_l","knee_l":"tibial_plat_weld_l_on_tibia_l_in_tibia_l"}
def sto(p):
    L=open(p).read().splitlines(); i=[k for k,l in enumerate(L) if l.strip().lower()=="endheader"][0]
    return pd.read_csv(p,sep=r"\s+",skiprows=i+1)
nm=lambda g:re.sub(r"\W","",g)
V=lambda d,c:d[[c+"_fx",c+"_fy",c+"_fz"]].values
names=["Non-muscle (gravity+GRF+inertia)"]+list(G)
# muscle colours as fig9_jcf_stack (actuators_so STACK_COLORS), 2026-11-11
FIG9 = {"Non-muscle (gravity+GRF+inertia)": "#b8a27a",   # Intersegmental
        "Hip adductors": "#2bb5c0", "Glut max": "#a266b1", "Hip abductors": "#5d8cb3",
        "Hamstrings": "#6b2f73", "Hip flexors": "#dd7036", "Rectus femoris": "#2f6b43",
        "Gastrocnemius": "#a41e23", "Soleus": "#e8787b", "Vasti": "#6cc070",
        "Dorsiflexors": "#e6ab02",                        # tibialis anterior colour of fig4
        "Hip rotators": "0.62", "Other L muscles": "0.8",  # fig9 "Other muscles" greys
        "Right leg": "#c9d6c3",                            # fig9 "Other leg (lumped)"
        "Reserves + residuals": "0.35", "Reserve": "0.35"} # fig9 "Reserve actuators"
col={n:FIG9.get(n,"0.5") for n in names}
fig,ax=plt.subplots(2,2,figsize=(14,9),sharex=True,sharey="row"); rows=[]
for c,tag in enumerate(["016","017"]):
    full=sto(f"out_{tag}/JRA_full_JRA_ReactionLoads.sto"); t=full.time.values
    J0=sto(f"out_{tag}/contrib/J_none_JRA_ReactionLoads.sto")
    for r,(j,cn) in enumerate(J.items()):
        F=V(full,cn); u=F/np.linalg.norm(F,axis=1)[:,None]; parts={}
        parts[names[0]]=np.einsum("ij,ij->i",V(J0,cn),u)/BW
        for g in G: parts[g]=np.einsum("ij,ij->i",V(sto(f"out_{tag}/contrib/J_{nm(g)}_JRA_ReactionLoads.sto"),cn)-V(J0,cn),u)/BW
        pos=np.zeros_like(t); neg=np.zeros_like(t); a=ax[r,c]
        for n in names:
            y=parts[n]; yp=np.clip(y,0,None); yn=np.clip(y,None,0)
            a.fill_between(t,pos,pos+yp,color=col[n],lw=0,label=n if (r==0 and c==0) else None); pos+=yp
            a.fill_between(t,neg,neg+yn,color=col[n],lw=0); neg+=yn
        tot=np.linalg.norm(F,axis=1)/BW; a.plot(t,tot,"k",lw=1,label="total JCF" if (r==0 and c==0) else None)
        a.axvspan(5.833,6.542,color="0.3",alpha=.06,zorder=0); a.axhline(0,c="k",lw=.4)
        a.set_title(f"{'GPK_v4_016' if tag=='016' else 'GPK_v4_017 (RF hip wrap, r 35 mm)'} — {j}")
        print(tag,j,"closure max err %.3f BW"%np.abs(sum(parts.values())-tot).max())
        st=(t>=5.833)&(t<=6.542)
        for n in names: rows.append((tag,j,n,parts[n][st].mean(),parts[n][st][np.argmax(tot[st])]))
ax[0,0].set_ylabel("hip_l JCF (BW)"); ax[1,0].set_ylabel("knee_l JCF (BW, tibial plateau)")
for a in ax[1]: a.set_xlabel("time (s)  — shaded = left stance")
fig.legend(loc="center right",fontsize=8,frameon=False); fig.suptitle("K2L Gehen_01 · gpkv4_handsfield_pct05 settings · JCF contributions (component along total JCF)",fontsize=12)
fig.tight_layout(rect=(0,0,0.84,0.96)); fig.savefig("fig3_jcf_contributions_016_vs_017.png",dpi=150)
d=pd.DataFrame(rows,columns=["model","joint","source","stance_mean_BW","at_stance_peak_BW"]); d.to_csv("jcf_contributions_016_vs_017.csv",index=False)
p=d.pivot_table(index=["joint","source"],columns="model",values="stance_mean_BW"); p["diff"]=p["017"]-p["016"]; print(p.round(3).to_string())
