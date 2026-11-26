"""Build demo team/player reports with fictional players, example values and inline SVG plots."""
import random, statistics as st, pathlib, re
random.seed(7)
HERE = pathlib.Path(__file__).resolve().parents[1]
css = re.search(r"<style>.*?</style>", (HERE/"team_report_placeholders.html").read_text(encoding="utf-8"), re.S).group(0)
css = css.replace("</style>", """:root{--bg:#0f141b;--card:#171e27;--ink:#e6ebf1;--mut:#93a0b0;--acc:#1f8fc4;--g:#3cc17a;--a:#f2b63c;--r:#ef5f58;--line:#2a3340}
header{background:#101b27;border-bottom:2px solid var(--acc)}a{color:#6cc4ef}.bar i{background:var(--ink)}
@media print{body{background:#0f141b;-webkit-print-color-adjust:exact;print-color-adjust:exact}}</style>""")
names = ["Derek Whitfield","Marcus Hale","Jaylen Brooks","Tyrese Holloway","Andre Mitchell","Caleb Owens","Darius King","Isaiah Ford","Malik Grant","Jordan Pierce","Xavier Cole","Trevor Banks","Luca Berger"]
names = names[:15] + ["Noah Huber","Elias Gruber"]
_x = ["Luca Berger","Jonas Hofer","Marko Novak","David Steiner","Tiago Silva","Felix Wagner","Ali Demir","Noah Huber",
 "Elias Gruber","Paul Moser","Leon Bauer","Simon Leitner","Matteo Rossi","Jakob Fuchs","Samuel Eder","Ivan Petrov",
 "Lukas Mayr","Rafael Costa","Tobias Pichler","Adam Kovac","Max Winkler","Kevin Brandl"]
pos = ["PG","SG","SF","PF","C","PG","SG","SF","PF","C","SG","SF"]
P = []
for i,n in enumerate(names):
    p = dict(id=f"P{i+1:02d}", name=n, number=i+1, position=pos[i%len(pos)], mass=round(random.gauss(98,9),1),
        height=round(random.gauss(200,7)), cmj=round(random.gauss(66,6),1), rsi=round(random.gauss(1.9,0.3),2),
        sprint=round(random.gauss(1.75,0.06),2), cod=round(random.gauss(11.2,0.4),2), squeeze=round(random.gauss(4.6,0.6),2),
        slL=round(random.gauss(34,3.5),1), addL=round(random.gauss(2.4,0.3),2), abdL=round(random.gauss(2.7,0.3),2),
        kfL=round(random.gauss(2.1,0.3),2), fppaL=round(random.gauss(8,4),1), landL=round(random.gauss(70,6)),
        pain=random.choice([0,0,0,0,0,1,2,3]), hcf=round(random.gauss(5.4,0.6),1))
    for k,s in [("sl",.12),("add",.12),("abd",.1),("kf",.15),("land",.08)]:
        p[k+"R"] = round(p[k+"L"]*(1+random.uniform(-s,s)), 2 if k in("add","abd","kf") else 1)
    p["fppaR"] = round(p["fppaL"]+random.uniform(-5,5),1)
    p["bf_pre"]=round(random.gauss(10.5,1.2),1); p["bf_post"]=round(p["bf_pre"]*random.uniform(1.0,1.18),1)
    p["vmax_pre"]=round(random.gauss(8.6,0.35),2); p["vmax_post"]=round(p["vmax_pre"]*random.uniform(0.9,0.98),2)
    P.append(p)
asym = lambda a,b: round(abs(a-b)/max(a,b)*100,1)
for p in P:
    p["dbf"]=round((p["bf_post"]-p["bf_pre"])/p["bf_pre"]*100,1); p["dv"]=round((p["vmax_post"]-p["vmax_pre"])/p["vmax_pre"]*100,1)
    p["slasym"]=asym(p["slL"],p["slR"]); p["addabd"]=round((p["addL"]+p["addR"])/(p["abdL"]+p["abdR"]),2)
M = lambda k: st.mean(q[k] for q in P); S = lambda k: st.pstdev(q[k] for q in P)
def flag(k,v,low_bad=True):
    z=(v-M(k))/S(k); z = z if low_bad else -z
    return "r" if z<-1.5 else "a" if z<-1 else "g"
fa = lambda a: "r" if a>15 else "a" if a>10 else "g"
fp = lambda x: "r" if x>=3 else "a" if x>=1 else "g"
pct = lambda k,v,low_bad=True: round(100*sum((q[k]<=v) if low_bad else (q[k]>=v) for q in P)/len(P))

def strip(k,label,unit,low_bad=True,hi=None):
    vs=[q[k] for q in P]; lo,hi_=min(vs),max(vs); W,H=300,70; x=lambda v:15+(v-lo)/(hi_-lo or 1)*(W-30)
    dots="".join(f'<circle cx="{x(q[k]):.1f}" cy="{35+random.uniform(-9,9):.1f}" r="{6 if q is hi else 4}" fill="{"#d0443e" if q is hi else "#4fb3e8"}" opacity=".75"><title>{q["name"]}: {q[k]}</title></circle>' for q in P)
    return (f'<div><b style="font-size:12px">{label} ({unit})</b><svg viewBox="0 0 {W} {H}" width="100%"><line x1="15" x2="{W-15}" y1="35" y2="35" stroke="#2a3340"/>'
            f'<line x1="{x(M(k)):.1f}" x2="{x(M(k)):.1f}" y1="15" y2="55" stroke="#e6ebf1" stroke-dasharray="3 2"/>{dots}'
            f'<text x="15" y="66" font-size="10" fill="#93a0b0">{lo}</text><text x="{W-15}" y="66" font-size="10" text-anchor="end" fill="#93a0b0">{hi_}</text></svg></div>')
def trend(series,labels,title):
    W,H=640,180; allv=[v for _,s,_ in series for v in s]; lo,hi=min(allv)*.95,max(allv)*1.05
    x=lambda i:50+i*(W-80)/(len(labels)-1); y=lambda v:H-30-(v-lo)/(hi-lo)*(H-50)
    g="".join(f'<text x="{x(i)}" y="{H-10}" font-size="11" text-anchor="middle" fill="#93a0b0">{l}</text>' for i,l in enumerate(labels))
    for name,s,c in series:
        g+=f'<polyline fill="none" stroke="{c}" stroke-width="2.5" points="{" ".join(f"{x(i):.0f},{y(v):.0f}" for i,v in enumerate(s))}"/>'
        g+="".join(f'<circle cx="{x(i):.0f}" cy="{y(v):.0f}" r="4" fill="{c}"/>' for i,v in enumerate(s))
        g+=f'<text x="{x(len(s)-1)+8:.0f}" y="{y(s[-1])+4:.0f}" font-size="11" fill="{c}">{name}</text>'
    return f'<b style="font-size:12px">{title}</b><svg viewBox="0 0 {W+60} {H}" width="100%">{g}</svg>'
MUS=[("Gluteus maximus",.17),("Biceps femoris LH",.15),("Semimembranosus",.11),("Gastrocnemius",.14),("Soleus",.13),("Vastii",.12),("Rectus femoris",.08),("Iliopsoas",.10)]
def contrib(title,scale=1.0,seed=1):
    r=random.Random(seed); rows=[(m,v*r.uniform(.85,1.15)*scale) for m,v in MUS]; tot=sum(v for _,v in rows)
    W,H=360,22*len(rows)+20; g=""
    for i,(m,v) in enumerate(rows):
        w=v/tot*100; y=10+i*22; c="#ef5f58" if "Biceps" in m or "Semim" in m else "#4fb3e8"
        g+=f'<text x="0" y="{y+12}" font-size="11" fill="#93a0b0">{m}</text><rect x="125" y="{y}" width="{w*7:.0f}" height="14" rx="3" fill="{c}"/><text x="{130+w*7:.0f}" y="{y+12}" font-size="11" fill="#e6ebf1">{w:.0f}%</text>'
    return f'<div><b style="font-size:12px">{title}</b><svg viewBox="0 0 {W} {H}" width="100%">{g}</svg></div>'
def prepost(rows,title,unit):
    W,H=640,24*len(rows)+30; vals=[v for _,a,b in rows for v in (a,b)]; lo,hi=min(vals)*.95,max(vals)*1.05
    x=lambda v:150+(v-lo)/(hi-lo)*(W-190); g=""
    for i,(n,a,b) in enumerate(rows):
        y=20+i*24; c="#ef5f58" if (b-a)/a>.12 else "#f2b63c" if (b-a)/a>.06 else "#3cc17a"
        g+=f'<text x="0" y="{y+4}" font-size="11" fill="#93a0b0">{n}</text><line x1="{x(a):.0f}" x2="{x(b):.0f}" y1="{y}" y2="{y}" stroke="{c}" stroke-width="3"/><circle cx="{x(a):.0f}" cy="{y}" r="5" fill="#93a0b0"/><circle cx="{x(b):.0f}" cy="{y}" r="5" fill="{c}"/><text x="{x(b)+9:.0f}" y="{y+4}" font-size="10" fill="#e6ebf1">{b}</text>'
    g+=f'<text x="150" y="{H-4}" font-size="10" fill="#93a0b0">grey = pre, coloured = post ({unit})</text>'
    return f'<b style="font-size:12px">{title}</b><svg viewBox="0 0 {W} {H}" width="100%">{g}</svg>'
def stick(title,valgus=0):
    v=valgus
    return (f'<div style="text-align:center"><svg viewBox="0 0 120 180" width="120"><g stroke="#4fb3e8" stroke-width="4" stroke-linecap="round" fill="none">'
            f'<circle cx="60" cy="20" r="10"/><line x1="60" y1="30" x2="60" y2="85"/><line x1="60" y1="45" x2="35" y2="75"/><line x1="60" y1="45" x2="85" y2="75"/>'
            f'<line x1="60" y1="85" x2="{45+v}" y2="125"/><line x1="{45+v}" y1="125" x2="42" y2="170"/><line x1="60" y1="85" x2="78" y2="125"/><line x1="78" y1="125" x2="80" y2="170"/></g>'
            f'<line x1="42" y1="170" x2="{45+v}" y2="125" stroke="{"#d0443e" if v>6 else "#2e9e5b"}" stroke-width="2" stroke-dasharray="3 2"/></svg><div style="font-size:12px">{title}</div></div>')
dot=lambda f:f'<span class="dot {f}"></span>'
rounds=["Jul","Oct","Jan","Apr"]

# ---------- team ----------
rows=""
for p in P:
    p["flags"]=[flag("cmj",p["cmj"]),fa(p["slasym"]),flag("rsi",p["rsi"]),"a" if p["addabd"]<.8 else "g",flag("squeeze",p["squeeze"]),
                "a" if max(p["fppaL"],p["fppaR"])>12 else "g",flag("sprint",p["sprint"],False),flag("cod",p["cod"],False),fp(p["pain"])]
    f=p["flags"]
    rows+=(f'<tr><td><a href="player_report_template.html">{p["name"]}</a></td><td>{p["position"]}</td><td>{dot(f[0])} {p["cmj"]}</td><td>{dot(f[1])} {p["slasym"]}%</td>'
           f'<td>{dot(f[2])} {p["rsi"]}</td><td>{dot(f[3])} {p["addabd"]}</td><td>{dot(f[4])} {p["squeeze"]}</td><td>{dot(f[5])} {max(p["fppaL"],p["fppaR"])}°</td>'
           f'<td>{dot(f[6])} {p["sprint"]}</td><td>{dot(f[7])} {p["cod"]}</td><td>{dot(f[8])} {p["pain"]}</td></tr>')
hfl=lambda q:"r" if q["dbf"]>12 or q["dv"]<-8 else "a" if q["dbf"]>6 or q["dv"]<-5 else "g"
hrows="".join(f'<tr><td>{q["name"]}</td><td>{q["bf_pre"]}%</td><td>{q["bf_post"]}%</td><td>+{q["dbf"]}%</td><td>{q["vmax_pre"]}</td><td>{q["vmax_post"]}</td><td>{q["dv"]}%</td><td>{dot(hfl(q))}</td></tr>' for q in sorted(P,key=lambda q:-q["dbf"]))
nred=sum("r" in p["flags"] for p in P); namb=sum("a" in p["flags"] and "r" not in p["flags"] for p in P)
posrows=""
for ps in sorted({p["position"] for p in P}):
    g=[p for p in P if p["position"]==ps]; m=lambda k:round(st.mean(q[k] for q in g),2)
    posrows+=f'<tr><td>{ps}</td><td>{len(g)}</td><td>{m("cmj")}</td><td>{m("rsi")}</td><td>{m("sprint")}</td><td>{m("cod")}</td><td>{m("squeeze")}</td><td>{m("hcf")}</td></tr>'
team=f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>BioScout Team Report – Boston (demo)</title>{css}</head><body>
<header><h1>BioScout Team Assessment – Boston – Celtics-style demo squad <span class="tag" style="color:#fff">DEMO · fictional data</span></h1>
<p>Basketball · 14 Oct 2026 · test 2 of 4, season 2026/27 · {len(P)} players tested · 72 h after last game</p></header><main>
<section class="card"><h2>Squad at a glance</h2><div class="grid">
<div class="kpi"><b>{M("cmj"):.1f} cm</b><span>CMJ height (± {S("cmj"):.1f})</span></div>
<div class="kpi"><b>{M("rsi"):.2f}</b><span>Drop jump RSI (± {S("rsi"):.2f})</span></div>
<div class="kpi"><b>{M("sprint"):.2f} s</b><span>10 m sprint (± {S("sprint"):.2f})</span></div>
<div class="kpi"><b>{M("squeeze"):.2f} N/kg</b><span>Adductor squeeze 45°</span></div>
<div class="kpi"><b>{nred} / {namb}</b><span>Players with red / amber flags</span></div>
<div class="kpi"><b>+3.1 %</b><span>CMJ change vs July</span></div></div></section>
<section class="card"><h2>Flags overview</h2><p style="color:var(--mut)">Green = within team ±1 SD and own baseline · Amber = asymmetry 10–15 % or &gt;1 SD below mean · Red = asymmetry &gt;15 %, pain ≥3/10 or &gt;1.5 SD below mean. Red flags are passed to medical staff.</p>
<table><thead><tr><th>Player</th><th>Pos.</th><th>CMJ (cm)</th><th>SL-CMJ asym</th><th>RSI</th><th>Hip ADD:ABD</th><th>Squeeze (N/kg)</th><th>SL squat knee</th><th>10 m (s)</th><th>Lane agility (s)</th><th>Pain</th></tr></thead><tbody>{rows}</tbody></table></section>
<section class="card"><h2>Distributions</h2><p style="color:var(--mut)">Each dot = one player (hover for name), dashed line = team mean.</p><div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">
{strip("cmj","CMJ height","cm")}{strip("rsi","Drop jump RSI","–")}{strip("sprint","10 m sprint","s")}{strip("squeeze","Adductor squeeze","N/kg")}{strip("slasym","SL-CMJ asymmetry","%")}{strip("cod","Lane agility","s")}</div></section>
<section class="card"><h2>Sprinting – muscle contributions <span class="tag">E</span></h2>
<p style="color:var(--mut)">Share of each muscle group in the summed muscle force during the late swing + stance phase of the fastest 30 m sprint (BioScout static optimisation on video, team mean). Hamstrings in red.</p>
<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(320px,1fr))">{contrib("Late swing (team mean)",1,3)}{contrib("Stance (team mean)",1,4)}</div></section>
<section class="card"><h2>Hamstring strain – pre vs post fatigue <span class="tag">E</span></h2>
<p style="color:var(--mut)">Peak biceps femoris long head fibre strain (% of optimal length beyond rest) in late swing. Fatigue = repeated-sprint test (6 × 30 m, 20 s rest) or, alternatively, before vs after a normal training session. Red = strain rise &gt;12 % or max speed drop &gt;8 %.</p>
<table><thead><tr><th>Player</th><th>BFlh strain pre</th><th>post</th><th>Δ strain</th><th>v<sub>max</sub> pre (m/s)</th><th>post</th><th>Δ speed</th><th></th></tr></thead><tbody>{hrows}</tbody></table>
<div style="margin-top:12px">{prepost([(q["name"],q["bf_pre"],q["bf_post"]) for q in sorted(P,key=lambda q:-q["dbf"])[:10]],"10 largest strain increases","% strain")}</div></section>
<section class="card"><h2>By position</h2><table><thead><tr><th>Position</th><th>n</th><th>CMJ (cm)</th><th>RSI</th><th>10 m (s)</th><th>Lane agility (s)</th><th>Squeeze (N/kg)</th><th>Est. peak hip contact force, run (BW) <span class="tag">E</span></th></tr></thead><tbody>{posrows}</tbody></table></section>
<section class="card"><h2>Trend across the season</h2>{trend([("CMJ cm",[38.9,M("cmj"),40.6,41.0],"#4fb3e8"),("Squeeze N/kg ×8",[4.3*8,M("squeeze")*8,4.7*8,4.8*8],"#2e9e5b")],rounds,"Team means per test round (Jan/Apr = planned, shown as example)")}</section>
<section class="card"><h2>Recommendations for staff</h2><ul>
<li>{sum(hfl(q)=='r' for q in P)} players with a large hamstring strain rise under fatigue → reduce high-speed exposure, add Nordic/eccentric work.</li>
<li>{nred} players with red flags → physio screen this week (list above).</li>
<li>Single-leg CMJ asymmetry &gt;10 % in {sum(p["slasym"]>10 for p in P)} players → add unilateral plyometrics 2×/week.</li>
<li>Hip ADD:ABD below 0.8 in {sum(p["addabd"]<.8 for p in P)} players → Copenhagen adduction work in warm-up.</li></ul></section>
</main><footer>BioScout · markerless video + field tests. Values marked <span class="tag">E</span> are model estimates and are not for diagnosis. Protocol v0.1, University of Vienna. Demo data – all names are fictional.</footer></body></html>'''
(HERE/"team_report_template.html").write_text(team,encoding="utf-8")

# ---------- player ----------
p=P[0]; p["slR"]=round(p["slL"]*0.87,1); p["slasym"]=asym(p["slL"],p["slR"])  # show a player with something to talk about
mets=[("CMJ height","cm","cmj",True),("Drop jump RSI","","rsi",True),("10 m sprint","s","sprint",False),("Lane agility","s","cod",False),("Adductor squeeze","N/kg","squeeze",True),("Body mass","kg","mass",True)]
mrows=""
for lab,u,k,lb in mets:
    vs=[q[k] for q in P]; pc=(p[k]-min(vs))/(max(vs)-min(vs))*100
    f="g" if k=="mass" else flag(k,p[k],lb)
    mrows+=f'<tr><td style="width:30%">{lab}</td><td style="width:15%">{p[k]} {u}</td><td><div class="bar"><i style="left:{pc:.0f}%"></i></div></td><td>{dot(f)}</td></tr>'
lr=[("Single-leg CMJ (cm)","sl"),("Hip adduction (N·m/kg)","add"),("Hip abduction (N·m/kg)","abd"),("Knee flexors (N·m/kg)","kf"),("Landing knee flexion (°)","land")]
lrows="".join(f'<tr><td>{l}</td><td>{p[k+"L"]}</td><td>{p[k+"R"]}</td><td>{asym(p[k+"L"],p[k+"R"])}%</td><td>{dot(fa(asym(p[k+"L"],p[k+"R"])))}</td></tr>' for l,k in lr)
lrows+=f'<tr><td>Single-leg squat knee angle (°)</td><td>{p["fppaL"]}</td><td>{p["fppaR"]}</td><td>{abs(p["fppaL"]-p["fppaR"]):.1f}°</td><td>{dot("a" if max(p["fppaL"],p["fppaR"])>12 else "g")}</td></tr>'
worst="r" in p["flags"] and "r" or "a" in p["flags"] and "a" or "g"
player=f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>BioScout Player Report – {p["name"]} (demo)</title>{css}</head><body>
<header><h1>{p["name"]} <span style="font-weight:400">#{p["number"]} · {p["position"]}</span> <span class="tag" style="color:#fff">DEMO</span></h1>
<p>Boston – Celtics-style demo squad · 14 Oct 2026 · take-off leg L · {p["height"]} cm · {p["mass"]} kg</p></header><main>
<section class="card"><h2>Your summary</h2><div class="grid">
<div class="kpi"><b>{p["cmj"]} cm</b><span>CMJ · team percentile P{pct("cmj",p["cmj"])} · +1.2 cm vs July</span></div>
<div class="kpi"><b>{p["rsi"]}</b><span>Reactive strength (RSI) · P{pct("rsi",p["rsi"])}</span></div>
<div class="kpi"><b>{p["sprint"]} s</b><span>10 m sprint · P{pct("sprint",p["sprint"],False)}</span></div>
<div class="kpi"><b>{p["cod"]} s</b><span>Lane agility · P{pct("cod",p["cod"],False)}</span></div>
<div class="kpi"><b>{p["squeeze"]} N/kg</b><span>Adductor squeeze · −4 % vs baseline</span></div>
<div class="kpi"><b>{dot(worst)} {dict(g="All good",a="Watch",r="See physio")[worst]}</b><span>Overall status</span></div></div></section>
<section class="card"><h2>Where you sit in the team</h2><p style="color:var(--mut)">Bar = team range (left = lowest, right = highest), mark = you.</p><table><tbody>{mrows}</tbody></table></section>
<section class="card"><h2>Left vs right</h2><table><thead><tr><th>Test</th><th>Left</th><th>Right</th><th>Asymmetry</th><th></th></tr></thead><tbody>{lrows}</tbody></table></section>
<section class="card"><h2>Movement snapshots</h2><div class="grid">{stick("Bilateral squat – bottom")}{stick("Single-leg squat L",9)}{stick("Drop-jump landing",3)}{stick("Lane agility plant step",5)}</div>
<p style="color:var(--mut)">Stick figures at the key frame of each task. Red dashed line = knee moves inside the hip–ankle line.</p></section>
<section class="card"><h2>Sprint – your muscle contributions <span class="tag">E</span></h2>
<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(320px,1fr))">{contrib("You – late swing",1,11)}{contrib("Team mean – late swing",1,3)}</div></section>
<section class="card"><h2>Hamstring strain under fatigue <span class="tag">E</span></h2>
<div class="grid"><div class="kpi"><b>{p["bf_pre"]}% → {p["bf_post"]}%</b><span>Peak BFlh fibre strain, pre → post repeated sprints (+{p["dbf"]}%; team +{M("dbf"):.1f}%)</span></div>
<div class="kpi"><b>{p["vmax_pre"]} → {p["vmax_post"]} m/s</b><span>Max sprint speed ({p["dv"]}%; team {M("dv"):.1f}%)</span></div>
<div class="kpi"><b>{dot(hfl(p))} {dict(g="Stable",a="Watch",r="High rise")[hfl(p)]}</b><span>Fatigue response</span></div></div>
<div style="margin-top:10px">{prepost([("BFlh strain (%)",p["bf_pre"],p["bf_post"])],"Pre vs post","%")}</div>
<p style="color:var(--mut)">Higher hamstring stretch when tired may mean more strain risk at top speed. Model estimate; trend use only.</p></section>
<section class="card"><h2>Load estimates <span class="tag">E</span></h2><table><tbody>
<tr><td>Peak hip contact force, running</td><td>{p["hcf"]} BW</td><td>team {M("hcf"):.1f} BW</td></tr>
<tr><td>Peak knee extensor moment, drop jump</td><td>2.9 N·m/kg</td><td>team 2.7 N·m/kg</td></tr>
<tr><td>Peak vertical GRF, landing</td><td>4.1 BW</td><td>team 3.8 BW</td></tr></tbody></table>
<p style="color:var(--mut)">Model estimates from video; use for trends, not diagnosis.</p></section>
<section class="card"><h2>Your progress</h2>{trend([("CMJ cm",[round(p["cmj"]-1.2,1),p["cmj"]],"#4fb3e8"),("SL-CMJ asym %",[8.0,p["slasym"]],"#d0443e")],["Jul","Oct"],"Test rounds so far")}</section>
<section class="card"><h2>Focus for the next block</h2><ol>
<li>Single-leg strength on the weaker side: split squats and single-leg hops, 2×/week.</li>
<li>Single-leg squat control: knee over 2nd toe, mirror or video feedback in warm-up.</li>
<li>Landing after jump shots: soft, two-footed landing; check again in January.</li></ol>
<p style="color:var(--mut)">Next test: January 2027</p></section>
</main><footer>BioScout · University of Vienna. Demo report – fictional player. Your data are pseudonymised and only shared with your staff.</footer></body></html>'''
(HERE/"player_report_template.html").write_text(player,encoding="utf-8")
print("ok", p["name"], nred, namb)
