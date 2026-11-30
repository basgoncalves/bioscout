"""Per-group JCF contributions by JRA linearity: contrib_g = JRA(only group g forces) - JRA(no actuator forces).
JRA(no actuator forces) = gravity + GRF + inertia ('Non-muscle'). Sum over groups + Non-muscle = full JRA.
Projected on the full JCF direction, so the stack sums to the total magnitude. Usage: python contrib.py 016|017"""
import sys, os, re, opensim as osim, numpy as np
from lxml import etree as ET
from concurrent.futures import ProcessPoolExecutor
osim.Logger.setLevelString("off")
G={"Vasti":r"vas(int|lat|med)_l","Rectus femoris":r"recfem_l","Hamstrings":r"(bflh|bfsh|semimem|semiten)_l",
   "Gastrocnemius":r"gas(lat|med)_l","Soleus":r"soleus_l","Dorsiflexors":r"(tibant|edl|ehl)_l",
   "Hip flexors":r"(iliacus|psoas|sart)_l","Glut max":r"glmax\d_l","Hip abductors":r"(glmed\d|glmin\d|tfl)_l",
   "Hip adductors":r"(add\w+|grac|pect)_l","Hip rotators":r"(piri|quad_fem|obt_\w+|gemelli_\w+)_l",
   "Other L muscles":r"(fdl|fhl|perbrev|perlong|tibpost)_l","Right leg":r".*_r$",
   "Reserves + residuals":r"(.*_reserve|lumbar_\w+|F[XYZ]|M[XYZ])"}
tag=sys.argv[1] if __name__=="__main__" else "016"; W=os.path.abspath("."); out=f"{W}/out_{tag}/contrib"; os.makedirs(out,exist_ok=True)
jram=f"{W}/gpkv4_{'' if tag=='016' else ('017_' if tag=='017' else tag+'_')}handsfield_scaled_condylesfree.osim"
L=open(f"{W}/out_{tag}/SO_StaticOptimization_force.sto").read().splitlines(); h=[i for i,l in enumerate(L) if l.strip()=="endheader"][0]
cols=L[h+1].split("\t"); rows=[r.split("\t") for r in L[h+2:]]
def write(name,keep):
    with open(f"{out}/F_{name}.sto","w") as f:
        f.write("\n".join(L[:h+2])+"\n")
        for r in rows: f.write("\t".join(v if (j==0 or keep(c)) else "0" for j,(c,v) in enumerate(zip(cols,r)))+"\n")
    return f"{out}/F_{name}.sto"
def run(name):
    ff=write(name,(lambda c:False) if name=="none" else (lambda c,p=G[name]:re.fullmatch(p,c) is not None))
    t=ET.parse(f"{W}/setup_JRA_SO.xml"); r=t.getroot(); tool=r[0]; nm=re.sub(r"\W","",name); tool.set("name","J_"+nm)
    for k,v in [("model_file",jram),("force_set_files",f"{W}/actuators_so.xml"),("results_directory",out),
                ("external_loads_file",f"{W}/GRF_abs.xml"),("coordinates_file",f"{W}/joint_angles.mot")]: tool.find(k).text=v
    r.find(".//forces_file").text=ff; t.write(f"{out}/setup_{nm}.xml")
    osim.Logger.setLevelString("off"); osim.AnalyzeTool(f"{out}/setup_{nm}.xml").run(); return name
if __name__=="__main__":
    with ProcessPoolExecutor(2) as ex: print(list(ex.map(run,["none"]+list(G))))
