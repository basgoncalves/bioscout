"""SO -> JRA (full) -> JRA (recfem_l force zeroed) for model tag 016 | 017.
Same settings as bioscout's gpkv4_handsfield_pct05 Gehen_01 run; only paths repointed."""
import sys, os, opensim as osim
from lxml import etree as ET
osim.Logger.setLevelString("error")
tag=sys.argv[1]; W=os.path.abspath("."); out=f"{W}/out_{tag}"; os.makedirs(out,exist_ok=True)
pre="" if tag=="016" else ("017_" if tag=="017" else f"{tag}_")
som=f"{W}/gpkv4_{pre}handsfield_scaled.osim"; jram=f"{W}/gpkv4_{pre}handsfield_scaled_condylesfree.osim"
def setup(src,dst,model,name,forces=None):
    t=ET.parse(src); r=t.getroot(); tool=r[0]; tool.set("name",name)
    for k,v in [("model_file",model),("force_set_files",f"{W}/actuators_so.xml"),("results_directory",out),
                ("external_loads_file",f"{W}/GRF_abs.xml"),("coordinates_file",f"{W}/joint_angles.mot")]:
        tool.find(k).text=v
    if forces: r.find(".//forces_file").text=forces
    t.write(dst); return dst
osim.AnalyzeTool(setup(f"{W}/setup_SO.xml",f"{out}/setup_SO.xml",som,"SO")).run()
F=f"{out}/SO_StaticOptimization_force.sto"
L=open(F).read().splitlines(); h=[i for i,l in enumerate(L) if l.strip()=="endheader"][0]
k=L[h+1].split("\t").index("recfem_l")
z=L[:h+2]+["\t".join(("0" if j==k else v) for j,v in enumerate(r.split("\t"))) for r in L[h+2:]]
open(f"{out}/SO_force_norecfem.sto","w").write("\n".join(z)+"\n")
for name,ff in [("full",F),("norf",f"{out}/SO_force_norecfem.sto")]:
    osim.AnalyzeTool(setup(f"{W}/setup_JRA_SO.xml",f"{out}/setup_JRA_{name}.xml",jram,"JRA_"+name,ff)).run()
print("done",tag)
