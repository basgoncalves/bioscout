"""Per-group contribution to hip_flexion_l, hip_adduction_l and knee_angle_l moments (F x moment arm, SO forces),
GPK_v4_016 vs GPK_v4_017, K2L Gehen_01, handsfield pct05 settings. Reserves added directly; ID moment as reference."""
import re, numpy as np, pandas as pd, opensim as osim, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import contrib; G={k:v for k,v in contrib.G.items() if k not in("Reserves + residuals","Right leg")}
osim.Logger.setLevelString("off"); M=90.235
DOF=["hip_flexion_l","hip_adduction_l","knee_angle_l"]
def sto(p):
    L=open(p).read().splitlines(); i=[k for k,l in enumerate(L) if l.strip().lower()=="endheader"][0]
    return pd.read_csv(p,sep=r"\s+",skiprows=i+1)
ik=sto("joint_angles.mot"); idm=sto("inverse_dynamics.sto")
def mom(tag):
    m=osim.Model(f"gpkv4_{'' if tag=='016' else '017_'}handsfield_scaled.osim"); s=m.initSystem(); cs=m.getCoordinateSet()
    F=sto(f"out_{tag}/SO_StaticOptimization_force.sto"); mus=[c for c in F.columns if c.endswith("_l") and m.getMuscles().contains(c)]
    q=ik.set_index("time"); out={d:{g:[] for g in G} for d in DOF}
    for _,r in F.iterrows():
        row=q.iloc[np.argmin(abs(q.index.values-r.time))]
        for c in q.columns:
            if cs.contains(c): k=cs.get(c); k.setValue(s,np.deg2rad(row[c]) if k.getMotionType()==1 else row[c],False)
        m.assemble(s); m.realizePosition(s)
        for d in DOF:
            co=cs.get(d); tot={g:0.0 for g in G}
            for mu in mus:
                g=next((g for g,p in G.items() if re.fullmatch(p,mu)),None)
                if g: tot[g]+=r[mu]*m.getMuscles().get(mu).computeMomentArm(s,co)
            for g in G: out[d][g].append(tot[g]/M)
    res={d:pd.DataFrame(out[d],index=F.time) for d in DOF}
    for d in DOF: res[d]["Reserve"]=F[d+"_reserve"].values/M
    return res
R={t:mom(t) for t in ("016","017")}
names=list(G)+["Reserve"]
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
fig,ax=plt.subplots(3,2,figsize=(14,12),sharex=True,sharey="row"); rows=[]
lab={"hip_flexion_l":"hip flexion (+) moment","hip_adduction_l":"hip adduction (+) moment","knee_angle_l":"knee extension (+) moment"}
for c,tag in enumerate(R):
    for r,d in enumerate(DOF):
        a=ax[r,c]; df=R[tag][d]; t=df.index.values; pos=np.zeros(len(t)); neg=np.zeros(len(t))
        for n in names:
            y=df[n].values; yp=np.clip(y,0,None); yn=np.clip(y,None,0)
            a.fill_between(t,pos,pos+yp,color=col[n],lw=0,label=n if (r==0 and c==0) else None); pos+=yp
            a.fill_between(t,neg,neg+yn,color=col[n],lw=0); neg+=yn
        a.plot(t,df.sum(axis=1),"w",lw=2.2); a.plot(t,df.sum(axis=1),"k",lw=1,label="muscles + reserve" if (r==0 and c==0) else None)
        a.plot(idm.time,idm[d+"_moment"]/M,"m--",lw=1.3,label="inverse dynamics" if (r==0 and c==0) else None)
        a.axvspan(5.833,6.542,color="0.3",alpha=.06,zorder=0); a.axhline(0,c="k",lw=.4)
        a.set_title(f"{'GPK_v4_016' if tag=='016' else 'GPK_v4_017 (RF hip wrap, r 35 mm)'} — {d}")
        st=(t>=5.833)&(t<=6.542)
        for n in names: rows.append((tag,d,n,df[n].values[st].mean(),np.abs(df[n].values[st]).max()))
    for r,d in enumerate(DOF): ax[r,0].set_ylabel(lab[d]+"\n(N·m/kg)")
for a in ax[-1]: a.set_xlabel("time (s) — shaded = left stance")
fig.legend(loc="center right",fontsize=8,frameon=False)
fig.suptitle("K2L Gehen_01 · gpkv4_handsfield_pct05 settings · muscle-group contributions to joint moments (F × moment arm)",fontsize=12)
fig.tight_layout(rect=(0,0,0.85,0.96)); fig.savefig("fig4_moment_contributions_016_vs_017.png",dpi=150)
d=pd.DataFrame(rows,columns=["model","dof","source","stance_mean_Nm_kg","stance_absmax_Nm_kg"]); d.to_csv("moment_contributions_016_vs_017.csv",index=False)
p=d.pivot_table(index=["dof","source"],columns="model",values="stance_mean_Nm_kg"); p["diff"]=p["017"]-p["016"]
print(p[p[["016","017"]].abs().max(axis=1)>0.01].round(3).to_string())
