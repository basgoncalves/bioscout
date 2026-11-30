"""GPK_v4_016 -> GPK_v4_017: rectus femoris wraps over the femoral head + anterior capsule.

Why a NEW cylinder: GPK already carries Flex_at_femhead_<s> (r 24 mm, 5 mm posterior to
the hip centre, used by no muscle). Its anterior surface is ~19 mm in front of the hip
centre, so attaching recfem to it changes nothing in gait (it only engages below ~-25 deg
hip extension; K2L walks to -20 deg).  The new cylinder RF_at_femhead_<s>:
  femur_<s> frame, centred on the hip joint centre, axis mediolateral (z),
  radius R (default 35 mm = ~24 mm head + ~11 mm capsule + iliopsoas tendon; 30 mm wrapped only ~7 deg), length 60 mm,
  quadrant +x (anterior only), PathWrap on recfem_<s> between P1 (AIIS) and P2, hybrid.
Sartorius (sart_<s>) uses the same cylinder, range P1-P2 (added 2026-10-27).
Also: the duplicate 'Flex_at_femhead_r' inside femur_l's wrap set is removed (name clash).
usage: python make_017.py [--radius 0.030] in.osim out.osim [in2 out2 ...]"""
import sys
from lxml import etree as ET
args=sys.argv[1:]; R=0.035; WRAPPED=['recfem','sart']
if args and args[0]=="--radius": R=float(args[1]); args=args[2:]
def make(src,dst):
    t=ET.parse(src); r=t.getroot()
    for side in "rl":
        fem=r.find(f".//Body[@name='femur_{side}']")
        ws=fem.find("./WrapObjectSet/objects")
        for w in ws.findall("WrapCylinder"):
            if w.get("name").startswith("Flex_at_femhead_") and w.get("name")!=f"Flex_at_femhead_{side}":
                ws.remove(w); print("  removed duplicate",w.get("name"),"from femur_"+side)
        c=ET.SubElement(ws,"WrapCylinder",name=f"RF_at_femhead_{side}")
        for k,v in [("active","true"),("xyz_body_rotation","0 0 0"),("translation","0 0 0"),("quadrant","+x"),("radius",repr(R)),("length","0.06")]:
            ET.SubElement(c,k).text=v
        a=ET.SubElement(c,"Appearance"); ET.SubElement(a,"visible").text="true"; ET.SubElement(a,"opacity").text="0.5"; ET.SubElement(a,"color").text="0 1 1"
        for mus in WRAPPED:   # recfem + sart: both cross the anterior hip from AIIS/ASIS (P1) to P2
            m=r.find(f".//*[@name='{mus}_{side}']")
            pws=m.find(".//PathWrapSet/objects")
            pw=ET.Element("PathWrap",name="pathwrap_femhead")
            for k,v in [("wrap_object",f"RF_at_femhead_{side}"),("method","hybrid"),("range","1 2")]:
                ET.SubElement(pw,k).text=v
            pws.insert(0,pw)
    t.write(dst,xml_declaration=True,encoding="UTF-8"); print(dst,"R =",R)
for a,b in zip(args[0::2],args[1::2]): make(a,b)
