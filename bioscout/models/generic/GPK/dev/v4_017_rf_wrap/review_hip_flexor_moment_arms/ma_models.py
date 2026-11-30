"""Hip flexion moment arm vs hip flexion (-20..90 deg, all other coords 0) for hip flexors in several OpenSim models (right side)."""
import opensim as osim, numpy as np, pandas as pd, re, sys
osim.Logger.setLevelString("off")
M={"gait2392":"models_ext/gait2392_millard2012muscle.osim","Rajagopal2016":"models_ext/Rajagopal2016.osim",
   "GPK_v4_016":"rfw/GPK_v4_016.osim","GPK_v4_017":"rfw/GPK_v4_017.osim"}
P={"iliacus":r"iliacus_r","psoas":r"psoas_r","rectus femoris":r"(rect_fem|recfem)_r","sartorius":r"(sar|sart)_r","TFL":r"tfl_r",
   "pectineus":r"pect_r","adductor longus":r"(add_long|addlong)_r","adductor brevis":r"(add_brev|addbrev)_r","gracilis":r"grac_r",
   "gluteus minimus (ant.)":r"(glut_min1|glmin1)_r","gluteus medius (ant.)":r"(glut_med1|glmed1)_r"}
ang=np.arange(-20,91,5); rows=[]
for mn,f in M.items():
    m=osim.Model(f); s=m.initSystem(); cs=m.getCoordinateSet(); hip=cs.get("hip_flexion_r"); MS=m.getMuscles()
    names=[MS.get(i).getName() for i in range(MS.getSize())]
    for lab,p in P.items():
        hits=[n for n in names if re.fullmatch(p,n)]
        for n in hits:
            for a in ang:
                hip.setValue(s,np.deg2rad(a)); m.realizePosition(s)
                rows.append((mn,lab,n,a,MS.get(n).computeMomentArm(s,hip)*1000))
d=pd.DataFrame(rows,columns=["model","muscle","name","hip_deg","ma_mm"]); d.to_csv("models_ext/hip_flex_ma_models.csv",index=False)
t=d[d.hip_deg.isin([-20,-10,0,30,60,90])].pivot_table(index=["muscle","model"],columns="hip_deg",values="ma_mm").round(0)
print(t.to_string())
