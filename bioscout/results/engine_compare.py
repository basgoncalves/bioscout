"""pyosim vs OpenSim for the same session (2026-12-04): an analysis OUTSIDE the iterations (CLAUDE.md), reading both
iterations' results and writing only <session>/4_outputs/pyosim_vs_opensim/:

    summary.csv      every compared signal: RMSE, max |difference|, r, RMSE in % of the OpenSim range
    compare.html     interactive: pick a step, a trial and a signal; OpenSim solid, pyosim dashed (dark mode)

Steps compared (each where both iterations have it): IK (joint angles), ID (joint moments), muscle analysis
(moment arms per DoF), SO (muscle forces, activations, reserves), JRA (|joint contact force| in BW) and the JRA
contributions per source (projected on |F|, BW).

    python -m bioscout.results.engine_compare <session> --opensim gpk_v4_016 --pyosim gpk_v4_016_pyosim
"""
import argparse
import glob
import json
import os
import re
import sys

import numpy as np

N = 101


def read_sto(path):
    """-> (columns, array, inDegrees). .sto / .mot."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    i = next(k for k, l in enumerate(lines) if l.strip().lower() == "endheader")
    deg = any("indegrees=yes" in l.replace(" ", "").lower() for l in lines[:i])
    cols = lines[i + 1].split("\t") if "\t" in lines[i + 1] else lines[i + 1].split()
    data = np.array([[float(x) for x in l.split()] for l in lines[i + 2:] if l.strip()])
    return [c.strip() for c in cols], data, deg


def _jcf(path, joint, bw):
    """|F| of the joint's reaction in BW (knee: tibiofemoral, whichever name the model uses)."""
    cols, D, _ = read_sto(path)
    names = {"knee_r": ("tibial_plat_weld_r", "walker_knee_r", "knee_r", "Lerner_knee_r"),
             "knee_l": ("tibial_plat_weld_l", "walker_knee_l", "knee_l", "Lerner_knee_l")}.get(joint, (joint,))
    for n in names:
        ks = [next((k for k, c in enumerate(cols) if c.startswith(n + "_on_") and c.endswith("_f" + a)), None) for a in "xyz"]
        if all(k is not None for k in ks):
            return D[:, 0], np.linalg.norm(D[:, ks], axis=1) / bw
    return None


def _signals(trial, bw):
    """{step: {signal: (time, values, unit)}} of one trial folder."""
    out = {}
    eb = os.path.join(trial, "external_biomechanics")
    f = os.path.join(eb, "joint_angles.mot")
    if os.path.isfile(f):
        c, D, deg = read_sto(f)
        out["IK"] = {n: (D[:, 0], D[:, k], "deg" if deg and not n.endswith(("_tx", "_ty", "_tz")) else "m")
                     for k, n in enumerate(c) if k}
    f = os.path.join(eb, "inverse_dynamics.sto")
    if os.path.isfile(f):
        c, D, _ = read_sto(f)
        out["ID"] = {n: (D[:, 0], D[:, k], "N·m" if n.endswith("_moment") else "N") for k, n in enumerate(c) if k}
    ma = {}
    for f in sorted(glob.glob(os.path.join(trial, "muscle_analysis", "_MuscleAnalysis_MomentArm_*.sto"))):
        dof = os.path.basename(f)[len("_MuscleAnalysis_MomentArm_"):-4]
        c, D, _ = read_sto(f)
        for k, n in enumerate(c):
            if k and np.abs(D[:, k]).max() > 1e-4:
                ma[f"{dof} | {n}"] = (D[:, 0], D[:, k] * 100, "cm")
    if ma:
        out["moment arms"] = ma
    so = os.path.join(trial, "muscle_forces", "so")
    for name, fn, unit in (("SO forces", "StaticOptimization_force.sto", "N"), ("SO activations", "StaticOptimization_activation.sto", "")):
        f = os.path.join(so, fn)
        if os.path.isfile(f):
            c, D, _ = read_sto(f)
            mus = {n: (D[:, 0], D[:, k], unit) for k, n in enumerate(c) if k and not n.endswith("_reserve")
                   and not re.fullmatch(r"[FM][XYZ]|.*_residual|lumbar_.*", n)}
            out[name] = mus
            if name == "SO forces":
                out["SO reserves"] = {n: (D[:, 0], D[:, k], "N·m") for k, n in enumerate(c) if k and n.endswith("_reserve")}
    f = os.path.join(trial, "joint_contact_forces", "jra_so.sto")
    if os.path.isfile(f):
        j = {}
        for jn in ("hip_r", "knee_r", "ankle_r", "hip_l", "knee_l", "ankle_l"):
            r = _jcf(f, jn, bw)
            if r:
                j[jn] = (r[0], r[1], "BW")
        out["JRA"] = j
    f = os.path.join(trial, "joint_contact_forces", "contributions", "so.sto")
    if os.path.isfile(f):
        c, D, _ = read_sto(f)
        out["JRA contributions"] = {n[:-len("/along")].replace("/", " | "): (D[:, 0], D[:, k] / bw, "BW")
                                    for k, n in enumerate(c) if n.endswith("/along") and np.abs(D[:, k]).max() > 1e-3 * bw}
    return out


def _mass(session_dir):
    try:
        import yaml
        return float((yaml.safe_load(open(os.path.join(session_dir, "session.yaml"), encoding="utf-8")) or {}).get("body_mass"))
    except Exception:                                            # noqa: BLE001
        return None


def compare(session_dir, opensim_it, pyosim_it, trials=None, log=print, out_dir=None, labels=("OpenSim", "pyosim"),
            prefix="", write_html=True):
    session_dir = os.path.abspath(session_dir)
    its = os.path.join(session_dir, "3_iterations")
    mass = _mass(session_dir)
    bw = mass * 9.80665 if mass else 1.0
    trials = trials or sorted(set(os.listdir(os.path.join(its, opensim_it))) & set(os.listdir(os.path.join(its, pyosim_it))))
    trials = [t for t in trials if os.path.isdir(os.path.join(its, opensim_it, t, "external_biomechanics"))]
    out_dir = out_dir or os.path.join(session_dir, "4_outputs", "pyosim_vs_opensim")
    os.makedirs(out_dir, exist_ok=True)
    rows, data = [], {}
    for tn in trials:
        A = _signals(os.path.join(its, opensim_it, tn), bw)
        B = _signals(os.path.join(its, pyosim_it, tn), bw)
        for step in A:
            if step not in B:
                continue
            for sig in sorted(set(A[step]) & set(B[step])):
                ta, ya, unit = A[step][sig]
                tb, yb, _ = B[step][sig]
                lo, hi = max(ta[0], tb[0]), min(ta[-1], tb[-1])
                if hi - lo <= 0 or len(ta) < 3 or len(tb) < 3:
                    continue
                x = np.linspace(lo, hi, N)
                a, b = np.interp(x, ta, ya), np.interp(x, tb, yb)
                d = b - a
                rng = float(np.ptp(a)) or 1.0
                r = float(np.corrcoef(a, b)[0, 1]) if a.std() > 1e-12 and b.std() > 1e-12 else np.nan
                rows.append(dict(trial=tn, step=step, signal=sig, unit=unit, rmse=float(np.sqrt(np.mean(d ** 2))),
                                 max_abs_diff=float(np.abs(d).max()), r=r, rmse_pct_range=100 * float(np.sqrt(np.mean(d ** 2))) / rng,
                                 opensim_peak=float(a.max()), pyosim_peak=float(b.max())))
                data.setdefault(step, {}).setdefault(sig, {})[tn] = {"o": [round(float(v), 5) for v in a],
                                                                     "p": [round(float(v), 5) for v in b], "u": unit}
        log(f"[compare] {tn}: {sum(len(v) for v in A.values())} OpenSim / {sum(len(v) for v in B.values())} pyosim signals")
    import pandas as pd
    df = pd.DataFrame(rows)
    p_csv = os.path.join(out_dir, prefix + "summary.csv")
    df.to_csv(p_csv, index=False)
    if len(df):
        agg = (df.groupby("step").agg(signals=("signal", "nunique"), median_rmse_pct=("rmse_pct_range", "median"),
                                      p95_rmse_pct=("rmse_pct_range", lambda s: float(np.nanpercentile(s, 95))),
                                      median_r=("r", "median")).reset_index())
        agg.to_csv(os.path.join(out_dir, prefix + "summary_by_step.csv"), index=False)
        for r in agg.itertuples():
            log(f"[compare] {r.step:<18} {r.signals:4d} signals  RMSE median {r.median_rmse_pct:6.2f} % of range "
                f"(95th pct {r.p95_rmse_pct:6.2f} %)  r median {r.median_r:.3f}")
    meta = {"session": session_dir, "opensim": opensim_it, "pyosim": pyosim_it, "trials": trials,
            "rows": df.replace({np.nan: None}).to_dict("records")}
    meta["labels"] = list(labels)
    html = _PAGE.replace("__DATA__", json.dumps({"meta": meta, "data": data}).replace("</", "<\\/"))
    p_html = None
    if write_html:
        p_html = os.path.join(out_dir, prefix + "compare.html")
        with open(p_html, "w", encoding="utf-8") as fh:
            fh.write(html)
        log(f"[compare] -> {p_html}")
    return {"dir": out_dir, "csv": p_csv, "html": p_html, "page": html}


_PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>pyosim vs OpenSim</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>
:root{--bg:#fafafa;--fg:#222;--card:#fff;--line:#ddd;--mute:#666;--btn:#fff;--btnb:#bbb}
html[data-theme=dark]{--bg:#16181d;--fg:#e4e6eb;--card:#1f2228;--line:#353a44;--mute:#9aa0aa;--btn:#2a2e36;--btnb:#4a505c}
body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:0;background:var(--bg);color:var(--fg)}
header{padding:10px 16px;background:var(--card);border-bottom:1px solid var(--line);display:flex;gap:12px;align-items:center;flex-wrap:wrap}
h1{font-size:17px;margin:0 10px 0 0} .note{color:var(--mute);font-size:12px}
button,select,input{background:var(--btn);color:var(--fg);border:1px solid var(--btnb);border-radius:4px;padding:4px 10px;font-size:13px}
button.on{background:#1f4fbf;color:#fff;border-color:#1f4fbf}
main{display:grid;grid-template-columns:minmax(420px,1fr) minmax(480px,1.3fr);gap:10px;padding:10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:8px;min-width:0}
table{border-collapse:collapse;width:100%;font-size:12px}td,th{border-bottom:1px solid var(--line);padding:3px 6px;text-align:right}
td:first-child,th:first-child{text-align:left} tr.sel{background:rgba(31,79,191,.25)} tbody tr{cursor:pointer}
.tbl{max-height:70vh;overflow:auto}
</style></head><body>
<header><button id="back" style="display:none">← back</button><h1 id="ttl">pyosim vs OpenSim</h1><span id="steps"></span> trial <select id="trial"></select>
 sort <select id="srt"><option value="anat">anatomical (top to bottom)</option><option value="worst">worst first</option></select>
 <input id="flt" placeholder="filter signals" size="18"><span class="note" id="meta"></span><button id="theme" style="margin-left:auto">🌙 dark</button></header>
<main><div class="card"><div id="agg"></div><div class="tbl"><table id="tab"></table></div></div>
<div class="card"><div id="plot"></div><div id="diff"></div></div></main>
<script>
(()=>{const b=document.getElementById("back");let inFrame=false;try{inFrame=!!window.frameElement&&typeof parent.showMain==="function";}catch(e){}
 if(inFrame){b.style.display="";b.onclick=()=>parent.showMain();}else if(history.length>1){b.style.display="";b.onclick=()=>history.back();}})();

const D=__DATA__, M=D.meta;
let dark=(()=>{try{const v=localStorage.getItem("bioscout_theme");if(v)return v==="dark";}catch(e){}return matchMedia("(prefers-color-scheme: dark)").matches;})();
const V=(()=>{try{return JSON.parse(localStorage.getItem("bioscout_cmp_view")||"{}")}catch(e){return {}}})();
let step=V.step&&D.data[V.step]?V.step:Object.keys(D.data)[0], trial=V.trial||"all", sig=V.sig||null, flt="", srt=V.srt||"anat";
const save=()=>{try{localStorage.setItem("bioscout_cmp_view",JSON.stringify({step,trial,sig,srt}))}catch(e){}};
// anatomical order, head to toe: coordinates / joints, then muscles from the trunk down; right before left
const JORD=["back","lumbar","torso","ground","pelvis","hip","femur","knee","walker","tibial","lerner","patella","cond","med_cond","lat_cond","ankle","talus","subtalar","calcn","mtp","toes"];
const MORD=["erec","extobl","intobl","rect_abd","psoas","iliacus","glmax","glut_max","glmed","glut_med","glmin","glut_min","piri","gem","obt","quad_fem","tfl",
 "addbrev","add_brev","addlong","add_long","addmag","add_mag","grac","sart","pect","recfem","rect_fem","vasmed","vas_med","vasint","vas_int","vaslat","vas_lat",
 "bflh","bifemlh","bfsh","bifemsh","semimem","semiten","gasmed","med_gas","gaslat","lat_gas","soleus","tibpost","tib_post","fdl","flex_dig","fhl","flex_hal",
 "tibant","tib_ant","edl","ext_dig","ehl","ext_hal","perbrev","per_brev","perlong","per_long","perter","per_tert"];
const rank=(n,L)=>{n=n.toLowerCase();let b=999;L.forEach((p,i)=>{if(b===999&&n.includes(p))b=i;});return b;};
const side=n=>/(_|\b)l(_|$|\b)|_l\d*$|^l_|\bl /i.test(n)&&!/(_|\b)r(_|$)/i.test(n)?1:0;
function akey(n){const parts=n.split(" | ");const a=parts[0], b=parts[1]||"";
 const ja=rank(a,JORD), ma=rank(a,MORD), r1=ja<999?ja:100+ma;
 const r2=b?(rank(b,JORD)<999?rank(b,JORD):100+rank(b,MORD)):0;
 return [side(a)||side(b), r1, r2, a.replace(/_[rl]$/,""), n];}
function cmpA(x,y){const a=akey(x),b=akey(y);for(let i=0;i<a.length;i++){if(a[i]<b[i])return -1;if(a[i]>b[i])return 1;}return 0;}
const T=()=>dark?{fg:"#e4e6eb",grid:"#353a44",o:"#e4e6eb",p:"#ff8c42"}:{fg:"#222",grid:"#e5e5e5",o:"#000",p:"#d0521b"};
const lay=l=>Object.assign(l,{paper_bgcolor:"rgba(0,0,0,0)",plot_bgcolor:"rgba(0,0,0,0)",font:{color:T().fg}});
const fmt=v=>v==null?"–":(Math.abs(v)>=100?v.toFixed(0):Math.abs(v)>=1?v.toFixed(2):v.toPrecision(2));
function theme(){document.documentElement.dataset.theme=dark?"dark":"light";document.getElementById("theme").textContent=dark?"☀️ light":"🌙 dark";}
document.getElementById("theme").onclick=()=>{dark=!dark;try{localStorage.setItem("bioscout_theme",dark?"dark":"light")}catch(e){};theme();draw();};
const LB=M.labels||["OpenSim","pyosim"];document.getElementById("ttl").textContent=`${LB[1]} vs ${LB[0]}`;document.title=`${LB[1]} vs ${LB[0]}`;
document.getElementById("meta").textContent=`${LB[0]}: ${M.opensim} · ${LB[1]}: ${M.pyosim} · ${M.trials.length} trial(s)`;
const ts=document.getElementById("trial");ts.innerHTML=["all"].concat(M.trials).map(t=>`<option ${t===trial?"selected":""}>${t}</option>`).join("");
ts.onchange=e=>{trial=e.target.value;save();draw();};
document.getElementById("srt").value=srt;document.getElementById("srt").onchange=e=>{srt=e.target.value;save();draw();};
document.getElementById("flt").oninput=e=>{flt=e.target.value.toLowerCase();draw();};
function draw(){theme();
 const sb=document.getElementById("steps");sb.innerHTML="";
 Object.keys(D.data).forEach(s=>{const b=document.createElement("button");b.textContent=s;b.className=s===step?"on":"";b.onclick=()=>{step=s;sig=null;save();draw();};sb.appendChild(b);});
 const rows=M.rows.filter(r=>r.step===step&&(trial==="all"||r.trial===trial));
 const by={};rows.forEach(r=>{(by[r.signal]=by[r.signal]||[]).push(r);});
 const list=Object.entries(by).map(([s,rs])=>({s,u:rs[0].unit,rmse:rs.reduce((a,r)=>a+r.rmse,0)/rs.length,pct:rs.reduce((a,r)=>a+r.rmse_pct_range,0)/rs.length,
  mx:Math.max(...rs.map(r=>r.max_abs_diff)),r:rs.reduce((a,r)=>a+(r.r==null?0:r.r),0)/rs.length,po:rs.reduce((a,r)=>a+r.opensim_peak,0)/rs.length,pp:rs.reduce((a,r)=>a+r.pyosim_peak,0)/rs.length}))
  .filter(x=>!flt||x.s.toLowerCase().includes(flt)).sort((a,b)=>srt==="worst"?b.pct-a.pct:cmpA(a.s,b.s));
 const pcts=list.map(x=>x.pct).sort((a,b)=>a-b);
 document.getElementById("agg").innerHTML=`<b>${step}</b>: ${list.length} signals · RMSE median ${fmt(pcts[Math.floor(pcts.length/2)])} % of the OpenSim range · ${srt==="worst"?"worst first":"head to toe, right then left"}`;
 if(!sig||!by[sig])sig=list.length?list.slice().sort((a,b)=>b.pct-a.pct)[0].s:null;
 document.getElementById("tab").innerHTML=`<thead><tr><th>signal</th><th>RMSE</th><th>% range</th><th>max |Δ|</th><th>r</th><th>peak ${LB[0]}</th><th>peak ${LB[1]}</th></tr></thead><tbody>`+
  list.map(x=>`<tr data-s="${x.s}" class="${x.s===sig?"sel":""}"><td>${x.s}</td><td>${fmt(x.rmse)} ${x.u}</td><td>${fmt(x.pct)}</td><td>${fmt(x.mx)}</td><td>${fmt(x.r)}</td><td>${fmt(x.po)}</td><td>${fmt(x.pp)}</td></tr>`).join("")+"</tbody>";
 document.querySelectorAll("#tab tbody tr").forEach(tr=>tr.onclick=()=>{sig=tr.dataset.s;save();draw();});
 plot();
}
function plot(){const t=T(), x=[...Array(101).keys()], S=(D.data[step]||{})[sig]||{}, tr=[], tr2=[];
 const tl=trial==="all"?M.trials:[trial], dash=["solid","dot","dashdot"];
 tl.forEach((tn,i)=>{const s=S[tn];if(!s)return;
  tr.push({x,y:s.o,mode:"lines",line:{color:t.o,width:2,dash:dash[i%3]},name:`${LB[0]} ${tn}`});
  tr.push({x,y:s.p,mode:"lines",line:{color:t.p,width:2,dash:dash[i%3]},name:`${LB[1]} ${tn}`});
  tr2.push({x,y:s.p.map((v,k)=>v-s.o[k]),mode:"lines",line:{color:t.p,width:1.5,dash:dash[i%3]},name:`Δ ${tn}`});});
 const u=(Object.values(S)[0]||{}).u||"";
 Plotly.react("plot",tr,lay({height:420,margin:{l:55,r:10,t:40,b:40},title:{text:`${step}: ${sig||"–"}`,font:{size:13}},
  xaxis:{gridcolor:t.grid,title:{text:"% of the common time window"}},yaxis:{gridcolor:t.grid,title:{text:u}},legend:{orientation:"h",y:-0.18}}),{displaylogo:false,responsive:true});
 Plotly.react("diff",tr2,lay({height:220,margin:{l:55,r:10,t:30,b:40},title:{text:`${LB[1]} − ${LB[0]}`,font:{size:12}},
  xaxis:{gridcolor:t.grid},yaxis:{gridcolor:t.grid,title:{text:u},zeroline:true},showlegend:false}),{displaylogo:false,responsive:true});
}
draw();
</script></body></html>"""


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bioscout.results.engine_compare",
                                 description="pyosim vs OpenSim, same session: IK, ID, moment arms, SO, JRA, contributions "
                                             "-> <session>/4_outputs/pyosim_vs_opensim/")
    ap.add_argument("session")
    ap.add_argument("--opensim", required=True, help="the OpenSim iteration")
    ap.add_argument("--pyosim", required=True, help="the pyosim iteration")
    ap.add_argument("--trial", default=None, help="comma-separated trials (default: those in both)")
    a = ap.parse_args(argv)
    compare(a.session, a.opensim, a.pyosim, [t for t in a.trial.split(",")] if a.trial else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
