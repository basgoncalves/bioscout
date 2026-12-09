"""Engine sensitivity (2026-12-04): the same sessions and trials through several engines, compared with a baseline
engine and with in vivo. Each engine runs in its OWN iteration (CLAUDE.md: never mix engines):

    bioscout: 3.3.3
    name: engines01
    iteration: gpk_v4_016                  # base iteration: model, scaling, actuators, EMG map ...
    trials:
      H2R_sensitivity/11_08_15: [Gehen_01, Gehen_02]
    engine:
      steps: [exbiomec, ma, so, jra]       # what every engine runs
      baseline: opensim                    # the reference
      values: [opensim, pyosim]            # the engines
      report_time: true                    # compare the seconds each step took (timing.json of every trial)
      rerun: false                         # true: run every step again (--replace), so the times are fresh
      plots: false                         # false: skip the per-trial SO figures (their ~75 s would swamp the engine times)

Iterations are REUSED: for each engine, an iteration of the session with that engine and the base iteration's
scaled model is taken if one exists (the base iteration itself for its own engine); otherwise
<base>__<engine> is created as a copy of the base block with only `engine:` changed (session.yaml, backup first).

Results in <project>/results/<name>/:
    engines.csv / engines_times.csv        per engine and trial: JCF peaks, error vs in vivo, seconds per step
    compare_<engine>_summary*.csv           every signal against the baseline engine (shown inside engines.html)
    engines.html                           overview page (dark mode)
    sensitivity.yaml                       a copy of the setup
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import time

import numpy as np

ENGINES = {          # engine name -> what session.yaml's `engine:` is set to (and the steps it can run)
    "opensim": {"engine": "opensim", "steps": None},
    "pyosim": {"engine": "pyosim", "steps": None},
}
JOINTS = ("hip", "knee", "ankle")


def _logo(name):
    """data: URI of the engine's / method's logo (bioscout/assets), "" when there is none."""
    try:
        from bioscout.assets import logo_uri
        return logo_uri(name)
    except Exception:                                            # noqa: BLE001
        return ""


def _pipe_section(out):
    """The pipelines figures (results/<name>/pipelines/<variant>/<guard>/*.png) as a section of engines.html."""
    import glob
    figs = sorted(glob.glob(os.path.join(out, "pipelines", "*", "*", "engine_*.png"))) + \
        sorted(glob.glob(os.path.join(out, "pipelines", "sensitivity", "*.png")))
    if not figs:
        return ""
    lg = "".join(f'<img src="{_logo(n)}" alt="{n}" title="{n}" style="height:34px;margin-right:10px;vertical-align:middle;border-radius:6px">'
                 for n in ("opensim", "ceinms", "mew", "mewtwo") if _logo(n))
    rows = "".join(f'<figure style="margin:14px 0"><figcaption class="note">{os.path.relpath(f, out).replace(os.sep, "/")}</figcaption>'
                   f'<a href="{os.path.relpath(f, out).replace(os.sep, "/")}" target=_blank><img src="{os.path.relpath(f, out).replace(os.sep, "/")}" '
                   f'style="max-width:100%;background:#fff;border-radius:6px"></a></figure>' for f in figs)
    return (f'<section style="padding:10px 18px"><h2>Pipelines on one trial {lg}</h2><p class="note">OpenSim + SO, OpenSim + CEINMS, '
            f'pyosim + mew, pyosim + mewtwo (bioscout.sensitivity.pipelines)</p>{rows}</section>')


def read_setup(path):
    from bioscout.setupfile import load
    d = load(path)
    e = d.get("engine")
    if not isinstance(e, dict):
        raise ValueError(f"{path}: no engine: block")
    vals = [str(v) for v in (e.get("values") or [])]
    bad = [v for v in vals if v not in ENGINES]
    if bad:
        raise ValueError(f"{path}: unknown engine(s) {bad}; known: {', '.join(ENGINES)}")
    base = str(e.get("baseline") or (vals[0] if vals else ""))
    if base not in vals:
        raise ValueError(f"{path}: engine baseline {base!r} is not in values {vals}")
    tr = d.get("trials") or {}
    return {"name": d.get("name"), "iteration": str(d.get("iteration")), "steps": [str(s) for s in (e.get("steps") or ["exbiomec", "ma", "so", "jra"])],
            "baseline": base, "values": vals, "report_time": bool(e.get("report_time", True)), "rerun": bool(e.get("rerun", False)), "plots": bool(e.get("plots", False)), "pipelines": d.get("pipelines"), "sensitivity": d.get("sensitivity"),
            "trials": [(str(k).replace("\\", "/").strip("/"), [str(x) for x in (v if isinstance(v, (list, tuple)) else str(v or "*").split())])
                       for k, v in tr.items()]}


def flatten(b):
    """engine / model_scaled of an iteration block, flat or grouped by step (without importing bioscout.session)."""
    out = {}
    for k, v in (b or {}).items():
        if isinstance(v, dict) and k in ("info", "scale", "scaling", "ik", "id", "ma", "jra"):
            out.update(v)
        else:
            out.setdefault(k, v)
    return out


CREATED = set()                                                  # (session dir, iteration) made here: need scaling


def _iterations(sdir, base, engines, log):
    """{engine: iteration name} for one session: reuse, else create <base>__<engine>."""
    import yaml
    p = os.path.join(sdir, "session.yaml")
    cfg = yaml.safe_load(open(p, encoding="utf-8")) or {}
    its = cfg.get("iterations") or {}
    tmpl = base
    if base not in its:                                          # e.g. only gpk_v4_016_pyosim: use it as the template
        alt = [n for n in its if isinstance(its[n], dict) and n.startswith(base)]
        if not alt:
            raise ValueError(f"{p}: no iteration {base!r}")
        tmpl = alt[0]
        log(f"[engines] {os.path.basename(sdir)}: no {base!r}, {tmpl!r} is the template")
    fb = flatten(its[tmpl])
    gen_of = lambda b: os.path.basename(str(flatten(b).get("model_generic") or "")).lower()     # noqa: E731
    gen = gen_of(its[tmpl])
    eng_of = lambda b: str(flatten(b).get("engine") or "opensim").lower()                  # noqa: E731
    out, new = {}, {}
    for e in engines:
        want = ENGINES[e]["engine"]
        if eng_of(its[tmpl]) == want:
            out[e] = tmpl; continue
        # same generic model, this engine: each engine scales its own model (CLAUDE.md), so the scaled files differ
        hit = next((n for n, b in its.items() if isinstance(b, dict) and eng_of(b) == want
                    and gen_of(b) == gen), None)
        if hit:
            out[e] = hit; continue
        name = f"{base}__{e}"
        blk = copy.deepcopy(its[tmpl])
        blk["engine"] = want
        # its own scaled model (scaled by this engine: "scale" is added to its steps), never the base engine's
        fbm = str(fb.get("model_scaled") or "")
        newm = (os.path.dirname(fbm) + "/" if fbm else "./personalised/<subject>/<session>/") + f"{name}_scaled.osim"
        tgt = blk.get("scale") if isinstance(blk.get("scale"), dict) and "model_scaled" in blk["scale"] else blk
        tgt["model_scaled"] = newm
        CREATED.add((sdir, name))
        new[name] = blk; out[e] = name
    if new:
        try:                                                     # keep comments: ruamel when there
            from ruamel.yaml import YAML
            ry = YAML(); ry.preserve_quotes = True
            doc = ry.load(open(p, encoding="utf-8"))
            for n, b in new.items():
                doc["iterations"][n] = b
            shutil.copy2(p, p + f".bak_before_engines_{time.strftime('%Y-%m-%d')}")
            with open(p, "w", encoding="utf-8") as fh:
                ry.dump(doc, fh)
        except ImportError:
            shutil.copy2(p, p + f".bak_before_engines_{time.strftime('%Y-%m-%d')}")
            cfg["iterations"].update(new)
            with open(p, "w", encoding="utf-8") as fh:
                yaml.safe_dump(cfg, fh, sort_keys=False)
        log(f"[engines] {os.path.basename(sdir)}: created iteration(s) {', '.join(new)} in session.yaml")
    return out


def _jcf_metrics(tdir, mass, side, ij):
    """{joint: {peak, rmse, perr}} from the trial's jra_so.sto (in vivo for the instrumented joint)."""
    from bioscout.results.engine_compare import _jcf
    from bioscout.simulate.mew.sensitivity import _invivo
    f = os.path.join(tdir, "joint_contact_forces", "jra_so.sto")
    out, curves = {}, {}
    if not os.path.isfile(f):
        return out, curves
    bw = mass * 9.80665 if mass else 1.0
    iv = _invivo(tdir, ij)
    for j in JOINTS:
        r = _jcf(f, f"{j}_{side}", bw)
        if not r:
            continue
        t, y = r
        e = {"peak": round(float(y.max()), 4)}
        x = np.linspace(t[0], t[-1], 101)
        curves[j] = [round(float(v), 4) for v in np.interp(x, t, y)]
        if j == ij and iv is not None:
            ok = (t >= iv[0][0]) & (t <= iv[0][-1])
            if ok.sum() > 3:
                ref = np.interp(t[ok], iv[0], iv[1])
                e["rmse"] = round(float(np.sqrt(np.mean((y[ok] - ref) ** 2))), 4)
                e["perr"] = round(float(y[ok].max() - ref.max()), 4)
                curves[j + "_invivo"] = [round(float(v), 4) for v in np.interp(x, iv[0], iv[1])]
        out[j] = e
    return out, curves


def _stages(steps, log=print):
    """the YAML steps as `bioscout simulate` stages: jra / jra_contributions are part of so."""
    out = []
    for st in steps:
        st = {"jra": "so", "jra_contributions": "so", "contributions": "contrib"}.get(st, st)
        if st not in out:
            out.append(st)
    if out != list(steps):
        log(f"[engines] stages {' '.join(steps)} -> {' '.join(out)} (joint reaction runs inside so)")
    return out


def run(project, setup, log=print, analyse_only=False):
    import pandas as pd
    from bioscout.sensitivity.project import _project, _setup_path, _trial_dirs
    from bioscout.sensitivity.viewer import _session_mass
    project = _project(project)
    sfile = _setup_path(project, setup)
    cfg = read_setup(sfile)
    name = cfg["name"] or "engines"
    out = os.path.join(project, "results", name)
    os.makedirs(out, exist_ok=True)
    shutil.copy2(sfile, os.path.join(out, "sensitivity.yaml"))
    sessions = {}
    for ses, pats in cfg["trials"]:
        sdir = os.path.join(project, "simulations", *ses.split("/"))
        sessions[ses] = (sdir, _iterations(sdir, cfg["iteration"], cfg["values"], log), pats)
    wall = {}
    if not analyse_only:
        for ses, (sdir, itmap, pats) in sessions.items():
            tns = ",".join(p for p in pats if p != "*") or None
            for e in cfg["values"]:
                cmd = [sys.executable, "-m", "bioscout", "simulate", sdir, *((["scale"] if (sdir, itmap[e]) in CREATED and "scale" not in cfg["steps"] else []) + _stages(cfg["steps"], log)), "--iteration", itmap[e]]
                if tns:
                    cmd += ["--trial", tns]
                if cfg["rerun"]:
                    cmd += ["--replace"]
                log(f"[engines] {ses}: {e} ({itmap[e]}): {' '.join(cfg['steps'])}")
                t0 = time.perf_counter()
                env = dict(os.environ)
                if not cfg.get("plots", False):          # timing compares the engines, not matplotlib
                    env["BIOSCOUT_STEP_PLOTS"] = "0"
                rc = subprocess.run(cmd, cwd=project, env=env).returncode
                wall[(ses, e)] = time.perf_counter() - t0
                if rc:
                    log(f"[engines] {ses}: {e} ended with exit code {rc}")
    pages, plabels = {}, {}
    rows, trows, curves = [], [], {}
    for ses, (sdir, itmap, pats) in sessions.items():
        import yaml
        scfg = yaml.safe_load(open(os.path.join(sdir, "session.yaml"), encoding="utf-8")) or {}
        side = str(scfg.get("instrumented_side") or "r")[:1].lower()
        ij = str(scfg.get("instrumented_joint") or "hip").lower()
        for e in cfg["values"]:
            itd = os.path.join(sdir, "3_iterations", itmap[e])
            tn_all = sorted(d for d in os.listdir(itd) if os.path.isdir(os.path.join(itd, d))) if os.path.isdir(itd) else []
            tns = [t for t in tn_all if "*" in pats or t in pats]
            for tn in tns:
                tdir = os.path.join(itd, tn)
                mass = _session_mass(tdir)
                m, cv = _jcf_metrics(tdir, mass, side, ij)
                unit = f"{ses}/{tn}"
                curves.setdefault(unit, {})[e] = cv
                rows.append({"engine": e, "iteration": itmap[e], "unit": unit,
                             **{f"{j}_{k}": v for j, d in m.items() for k, v in d.items()}})
                tf = os.path.join(tdir, "timing.json")
                if cfg["report_time"] and os.path.isfile(tf):
                    sec = (json.load(open(tf, encoding="utf-8")) or {}).get("seconds") or {}
                    trows.append({"engine": e, "unit": unit, **{k: float(v) for k, v in sec.items()},
                                  "total": float(sum(float(v) for v in sec.values()))})
        # every signal against the baseline engine
        from bioscout.results.engine_compare import compare
        for e in cfg["values"]:
            if e == cfg["baseline"]:
                continue
            try:
                tag = f"compare_{e}" + ("" if len(sessions) == 1 else "_" + ses.replace("/", "_"))
                res = compare(sdir, itmap[cfg["baseline"]], itmap[e], [t for t in pats if t != "*"] or None, log=log,
                              out_dir=out, prefix=tag + "_", write_html=False, labels=(cfg["baseline"], e))
                pages[tag] = res["page"]
                nb = sum(1 for x in cfg["values"] if x != cfg["baseline"])
                plabels[tag] = (ses.split("/")[0] if len(sessions) > 1 else f"{e} vs {cfg['baseline']}") + (f" ({e})" if nb > 1 and len(sessions) > 1 else "")
            except Exception as ex:                              # noqa: BLE001
                log(f"[engines] compare {e} vs {cfg['baseline']} skipped: {type(ex).__name__}: {ex}")
    df = pd.DataFrame(rows); df.to_csv(os.path.join(out, "engines.csv"), index=False)
    tdf = pd.DataFrame(trows)
    if len(tdf):
        tdf.to_csv(os.path.join(out, "engines_times.csv"), index=False)
    if wall:
        pd.DataFrame([{"session": s, "engine": e, "wall_seconds": round(v, 1)} for (s, e), v in wall.items()]).to_csv(
            os.path.join(out, "engines_wall.csv"), index=False)
    page = _PAGE.replace("__DATA__", json.dumps({"cfg": {k: v for k, v in cfg.items() if k != "trials"}, "rows": df.replace({np.nan: None}).to_dict("records"),
                                                 "times": tdf.replace({np.nan: None}).to_dict("records") if len(tdf) else [],
                                                 "curves": curves, "compares": list(pages), "pages": pages, "plabels": plabels,
                                                 "logos": {e: _logo(e) for e in cfg.get("values") or []}}).replace("</", "<\\/"))
    if cfg.get("pipelines") and not analyse_only:            # OpenSim + SO / + CEINMS, pyosim + mew / + mewtwo on one trial
        from bioscout.sensitivity import pipelines as _pl
        _pl.run(project, cfg, out, log=log)
    sb = cfg.get("sensitivity")                             # the per-engine sensitivities drawn together (engine_figures)
    if isinstance(sb, dict):
        from bioscout.sensitivity import engine_figures as _ef
        sens = {e: os.path.join(project, "results", str(n)) for e, n in sb.items() if e != "steps"}
        _ef.figures(sens, os.path.join(out, "pipelines", "sensitivity"), steps=sb.get("steps"), log=log)
    page = page.replace("</body>", _pipe_section(out) + "</body>")
    p = os.path.join(out, "engines.html")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(page)
    log(f"[engines] -> {p}")
    return {"dir": out}


_PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>engines</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>:root{--bg:#fafafa;--fg:#222;--card:#fff;--line:#ddd;--mute:#666;--btn:#fff;--btnb:#bbb}
html[data-theme=dark]{--bg:#16181d;--fg:#e4e6eb;--card:#1f2228;--line:#353a44;--mute:#9aa0aa;--btn:#2a2e36;--btnb:#4a505c}
body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:0;background:var(--bg);color:var(--fg)}
header{padding:10px 16px;background:var(--card);border-bottom:1px solid var(--line);display:flex;gap:12px;align-items:center;flex-wrap:wrap}
h1{font-size:17px;margin:0} h3{margin:4px 0 8px;font-size:14px} a{color:#6b9bff}
button{background:var(--btn);color:var(--fg);border:1px solid var(--btnb);border-radius:4px;padding:4px 10px} button.on{background:#1f4fbf;color:#fff}
main{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;padding:10px}.card{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:10px;min-width:0}
table{border-collapse:collapse;width:100%;font-size:12px}td,th{border-bottom:1px solid var(--line);padding:3px 6px;text-align:right}td:first-child,th:first-child{text-align:left}
.note{color:var(--mute);font-size:12px}</style></head><body>
<header><h1>Engines</h1><span id="sub" class="note"></span><span id="jb"></span><span id="links"></span><button id="theme" style="margin-left:auto">🌙 dark</button></header>
<iframe id="sig" style="display:none;border:0;width:100%;height:calc(100vh - 4px)"></iframe>
<main id="main"><div class="card"><h3>JCF per engine (mean of the trials)</h3><table id="tab"></table><div class="note" id="tn"></div></div>
<div class="card"><h3>Seconds per step (mean of the trials)</h3><div id="tp"></div><table id="ttab"></table></div>
<div class="card"><h3>Time for N trials (sequential, one job)</h3><div id="np"></div><table id="ntab"></table></div>
<div class="card" style="grid-column:1/4"><div id="cp"></div></div></main>
<script>
const D=__DATA__, C=D.cfg;
let dark=(()=>{try{const v=localStorage.getItem("bioscout_theme");if(v)return v==="dark";}catch(e){}return matchMedia("(prefers-color-scheme: dark)").matches;})(), J="hip";
const PAL=["#e4e6eb","#ff8c42","#4e9bff","#46c37b","#c77dff","#e6c229"], col=(e,i)=>i===0&&!dark?"#000":PAL[i%PAL.length];
const T=()=>dark?{fg:"#e4e6eb",grid:"#353a44"}:{fg:"#222",grid:"#e5e5e5"};
const lay=l=>Object.assign(l,{paper_bgcolor:"rgba(0,0,0,0)",plot_bgcolor:"rgba(0,0,0,0)",font:{color:T().fg}});
const fmt=v=>v==null?"–":(Math.abs(v)>=100?v.toFixed(0):Math.abs(v)>=1?v.toFixed(2):v.toPrecision(2));
const mean=a=>{a=a.filter(x=>x!=null);return a.length?a.reduce((s,x)=>s+x,0)/a.length:null;};
document.getElementById("theme").onclick=()=>{dark=!dark;try{localStorage.setItem("bioscout_theme",dark?"dark":"light")}catch(e){};draw();};
document.getElementById("sub").textContent=`${C.name}: ${C.values.join(" · ")} (baseline ${C.baseline}); steps ${C.steps.join(", ")}`;
document.getElementById("links").innerHTML=(D.compares.length>1?`<span class="note">every signal, per participant:</span> `:"")+D.compares.map(c=>`<button data-c="${c}">${(D.plabels||{})[c]||c.replace("compare_","")}</button>`).join(" ");
const HDR=document.querySelector("header"), MAIN=document.getElementById("main"), SIG=document.getElementById("sig");
function showSig(c){SIG.srcdoc=D.pages[c];HDR.style.display="none";MAIN.style.display="none";SIG.style.display="";try{sessionStorage.setItem("engines_view",c)}catch(e){}}
window.showMain=()=>{SIG.style.display="none";SIG.removeAttribute("srcdoc");HDR.style.display="";MAIN.style.display="";try{sessionStorage.removeItem("engines_view")}catch(e){};draw();};
document.querySelectorAll("#links button").forEach(a=>a.onclick=()=>showSig(a.dataset.c));
try{const v=sessionStorage.getItem("engines_view");if(v&&D.pages[v])setTimeout(()=>showSig(v),0);}catch(e){}
const LOGO=e=>(D.logos||{})[e]?`<img src="${D.logos[e]}" alt="" style="height:22px;width:22px;object-fit:contain;vertical-align:-6px;margin-right:6px;border-radius:4px">`:"";   // engine / method logo (bioscout/assets)
function draw(){document.documentElement.dataset.theme=dark?"dark":"light";document.getElementById("theme").textContent=dark?"☀️ light":"🌙 dark";
 const jb=document.getElementById("jb");jb.innerHTML="";["hip","knee","ankle"].forEach(j=>{const b=document.createElement("button");b.textContent=j;b.className=j===J?"on":"";b.onclick=()=>{J=j;draw();};jb.appendChild(b);});
 const E=C.values;
 const sd=a=>{a=a.filter(x=>x!=null);if(a.length<2)return null;const m=a.reduce((s,x)=>s+x,0)/a.length;return Math.sqrt(a.reduce((s,x)=>s+(x-m)**2,0)/(a.length-1));};
 const msd=a=>{const m=mean(a),q=sd(a),n=a.filter(x=>x!=null).length;return m==null?"–":`${fmt(m)}${q!=null?" ± "+fmt(q):""} <span class="note">(n=${n})</span>`;};
 document.getElementById("tab").innerHTML=`<tr><th>engine</th><th>peak JCF (BW)</th><th>RMSE vs in vivo (BW)</th><th>peak error (BW)</th><th>trials</th></tr>`+
  E.map((e,i)=>{const R=D.rows.filter(r=>r.engine===e);return `<tr><td><span style="color:${col(e,i)}">●</span> ${LOGO(e)}${e}${e===C.baseline?" (baseline)":""} <span class="note">${(R[0]||{}).iteration||""}</span></td>
   <td>${msd(R.map(r=>r[J+"_peak"]))}</td><td>${msd(R.map(r=>r[J+"_rmse"]))}</td><td>${msd(R.map(r=>r[J+"_perr"]))}</td><td>${R.length}</td></tr>`;}).join("");
 document.getElementById("tn").textContent="mean ± SD over the trials (n = trials with a value); in vivo only at the instrumented joint";
 // times
 if(D.times.length){const steps=[...new Set(D.times.flatMap(r=>Object.keys(r).filter(k=>!["engine","unit","total"].includes(k))))];
  Plotly.react("tp",steps.map(s=>({type:"bar",name:s,x:E,y:E.map(e=>mean(D.times.filter(r=>r.engine===e).map(r=>r[s])))})),
   lay({barmode:"stack",height:300,margin:{l:50,r:10,t:10,b:40},yaxis:{title:{text:"s"},gridcolor:T().grid},legend:{orientation:"h"}}),{displaylogo:false,responsive:true});
  document.getElementById("ttab").innerHTML=`<tr><th>engine</th>${steps.map(s=>`<th>${s}</th>`).join("")}<th>total</th><th>× baseline</th></tr>`+
   E.map(e=>{const R=D.times.filter(r=>r.engine===e), tot=mean(R.map(r=>r.total)), tb=mean(D.times.filter(r=>r.engine===C.baseline).map(r=>r.total));
    return `<tr><td>${LOGO(e)}${e}</td>${steps.map(s=>`<td>${fmt(mean(R.map(r=>r[s])))}</td>`).join("")}<td><b>${fmt(tot)}</b></td><td>${tb&&tot?fmt(tot/tb):"–"}</td></tr>`;}).join("");
  // projection: mean seconds per trial x N (one after another, no parallel jobs), per engine
  const NS=[1,5,10,100,1000], hr=v=>v<120?`${v.toFixed(0)} s`:v<7200?`${(v/60).toFixed(1)} min`:v<172800?`${(v/3600).toFixed(1)} h`:`${(v/86400).toFixed(1)} d`;
  const per=E.map(e=>mean(D.times.filter(r=>r.engine===e).map(r=>r.total)));
  Plotly.react("np",E.map((e,i)=>({x:NS,y:NS.map(n=>per[i]!=null?per[i]*n/60:null),mode:"lines+markers",name:e,line:{color:col(e,i),width:2.5},
    text:NS.map(n=>per[i]!=null?hr(per[i]*n):"–"),hovertemplate:`${e} · %{x} trials: %{text}<extra></extra>`})),
   lay({height:300,margin:{l:55,r:10,t:10,b:40},xaxis:{type:"log",title:{text:"trials"},tickvals:NS,gridcolor:T().grid},
        yaxis:{type:"log",title:{text:"min"},gridcolor:T().grid},legend:{orientation:"h"}}),{displaylogo:false,responsive:true});
  document.getElementById("ntab").innerHTML=`<tr><th>engine</th>${NS.map(n=>`<th>${n}</th>`).join("")}</tr>`+
   E.map((e,i)=>`<tr><td>${e}</td>${NS.map(n=>`<td>${per[i]!=null?hr(per[i]*n):"–"}</td>`).join("")}</tr>`).join("");}
 else document.getElementById("tp").innerHTML=`<div class="note">no timing.json (report_time off, or the steps did not write one)</div>`;
 // curves: mean ± SD over the trials per engine (one trial: its curve); each participant is behind its button
 const units=Object.keys(D.curves), x=[...Array(101).keys()], tr=[];
 const band=(cs,c,name,dash,w)=>{cs=cs.filter(Boolean);if(!cs.length)return;const n=cs.length, m=x.map(i=>cs.reduce((s,q)=>s+q[i],0)/n);
  if(n>1){const q=x.map(i=>Math.sqrt(cs.reduce((s,z)=>s+(z[i]-m[i])**2,0)/(n-1)));
   tr.push({x:[...x,...x.slice().reverse()],y:[...m.map((v,i)=>v+q[i]),...m.map((v,i)=>v-q[i]).reverse()],fill:"toself",mode:"lines",line:{width:0},fillcolor:c,opacity:0.18,hoverinfo:"skip",showlegend:false});}
  tr.push({x,y:m,mode:"lines",line:{color:c,width:w,dash},name:`${name} (n=${n})`});};
 band(units.map(u=>Object.values(D.curves[u]||{}).map(c=>c[J+"_invivo"]).find(Boolean)),"#888","in vivo","dash",1.8);
 E.forEach((e,i)=>band(units.map(u=>((D.curves[u]||{})[e]||{})[J]),col(e,i),e,"solid",2.6));
 Plotly.react("cp",tr,lay({height:420,margin:{l:55,r:10,t:30,b:40},title:{text:`${J} contact force: mean ± SD over the trials`,font:{size:13}},xaxis:{title:{text:"% of trial window"},gridcolor:T().grid},
  yaxis:{title:{text:"BW"},gridcolor:T().grid,rangemode:"tozero"},hovermode:"x unified",legend:{orientation:"h",y:-0.2}}),{displaylogo:false,responsive:true});
}
draw();
</script></body></html>"""
