/**
 * sessionhtml.js -- <session>/summary.html: every iteration x trial of a session on one page.
 * Single source, next to summaryhtml.js in the Python bioscout package (bioscout/plot/summary_web/);
 * bioscout_web can load it from jsDelivr the same way.
 *
 * Each trial goes through summaryData() (summaryhtml.js, the trial page's own parser), is time-normalised
 * to 0-100 % of the analysed window (101 points) and drawn per iteration as
 *   overlay   one curve per iteration x trial
 *   mean      mean +/- SD over the picked trials, one band per iteration
 *   diff      mean of each iteration minus the mean of a reference iteration
 *
 * data: {title, side, joint, iterations:[{name,label,color}], trials:[{it, trial, task, z}]}
 *       z = base64 zlib of {files, mass, emgMap} (bioscout.plot.session_summary).
 */
import { summaryData, METHODS } from "./summaryhtml.js";

const N = 101, PCT = Array.from({ length: N }, (_, i) => i);
const JOINTS = ["hip", "knee", "ankle"];
const COORD = { hip: "hip_flexion", knee: "knee_angle", ankle: "ankle_angle" };
const PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#e377c2", "#17becf", "#bcbd22", "#7f7f7f"];
const DASH = ["solid", "dash", "dot", "dashdot", "longdash", "longdashdot"];
// muscle-group colours and stack order -- the same as the trial page (summaryhtml.js GC)
const GC = {"Intersegmental":"#b5a07a","Adductors":"#2bb5c4","Gluteus_maximus":"#a464b0","Gluteus_med+min":"#5b8db8","Hamstrings":"#6b2f6e","Iliopsoas":"#e0703a","Rectus_femoris":"#2e6b44","Gastrocnemius":"#a51f24","Soleus":"#e8899a","Triceps_surae":"#7a1418","Vasti":"#6abf6a","Tibialis_anterior":"#e8c547","Other_muscles":"#c8c8c8","Ligaments":"#00897b","Reserve_actuators":"#4a4a4a"};
const ORDER = Object.keys(GC);
const gorder = (gs) => [...gs].sort((a, b) => (ORDER.indexOf(a) < 0 ? 99 : ORDER.indexOf(a)) - (ORDER.indexOf(b) < 0 ? 99 : ORDER.indexOf(b)));
// moment-arm column: line style per DoF (largest first), short names for the title key
const MA_DASH = ["solid", "dash", "dot", "dashdot", "longdash", "longdashdot"], MA_GLYPH = ["───", "– – –", "·····", "–·–·", "—— ——", "——·"];
const MA_SHORT = { hip_flexion: "hip flex", hip_adduction: "hip add", hip_rotation: "hip rot", knee_angle: "knee", ankle_angle: "ankle", subtalar_angle: "subtalar" };

async function inflate(b64) {
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  const ds = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"));
  return JSON.parse(await new Response(ds).text());
}
/** y on the trial's time t -> 101 points over 0-100 % of [t0, t1] */
function norm(t, y, t0 = t[0], t1 = t[t.length - 1]) {
  if (!y || !t || t.length < 2) return null;
  const out = new Array(N); let k = 0;
  for (let i = 0; i < N; i++) {
    const x = t0 + (t1 - t0) * i / (N - 1);
    while (k < t.length - 2 && t[k + 1] < x) k++;
    const a = t[k], b = t[k + 1], ya = y[k], yb = y[k + 1];
    out[i] = ya == null || yb == null ? null : b > a ? ya + (yb - ya) * Math.min(1, Math.max(0, (x - a) / (b - a))) : ya;
  }
  return out;
}
const mean = (ys) => PCT.map((i) => { const v = ys.map((y) => y[i]).filter(Number.isFinite); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; });
const sd = (ys, m) => PCT.map((i) => { const v = ys.map((y) => y[i]).filter(Number.isFinite); return v.length > 1 ? Math.sqrt(v.reduce((a, b) => a + (b - m[i]) ** 2, 0) / (v.length - 1)) : 0; });
const peak = (y) => Math.max(...y.filter(Number.isFinite));
const fmt = (v, d = 2) => (Number.isFinite(v) ? v.toFixed(d) : "–");
const msd = (v, d = 2) => { const f = v.filter(Number.isFinite); if (!f.length) return "–"; const m = f.reduce((a, b) => a + b, 0) / f.length;
  return f.length > 1 ? `${m.toFixed(d)} ± ${Math.sqrt(f.reduce((a, b) => a + (b - m) ** 2, 0) / (f.length - 1)).toFixed(d)}` : m.toFixed(d); };

/** one trial -> the normalised curves this page uses */
function reduce(D) {
  const t = D.t, R = { sides: {}, methods: Object.fromEntries(Object.entries(D.methods).map(([k, v]) => [k, v.ok])), invivo: {},
                       mlabels: Object.fromEntries(Object.entries(D.methods).map(([k, v]) => [k, v.label])),
                       kin: Object.fromEntries(Object.entries(D.kin || {}).map(([c, y]) => [c, norm(t, y)])) };
  for (const [s, side] of Object.entries(D.sides)) {
    const o = { joints: {}, muscles: {} };
    for (const j of JOINTS) {
      const J = side.joints[j]; if (!J) continue;
      const r = { angle: norm(t, J.angle), id: norm(t, J.idMoment), m: {}, rmse: Number.isFinite(J.rmse) ? J.rmse : null };
      for (const [k, m] of Object.entries(J.m || {})) {
        r.m[k] = { jcf: norm(t, m.jcf), mom: norm(t, m.momTotal), groups: {}, mgroups: {} };
        for (const [g, y] of Object.entries(m.momGroups || {})) r.m[k].mgroups[g] = norm(t, y);
        for (const [g, y] of Object.entries(m.jcfGroups || {})) r.m[k].groups[g] = norm(t, y);
      }
      o.joints[j] = r;
    }
    for (const mu of side.muscles || []) {
      const nm = (obj) => Object.fromEntries(Object.entries(obj || {}).map(([k, y]) => [k, norm(t, y)]));
      o.muscles[mu.name] = { emg: norm(t, mu.emg), channel: mu.channel || null, act: nm(mu.act), force: nm(mu.force), passive: nm(mu.passive),
                             nfl: norm(t, mu.nfl), vel: norm(t, mu.vel), ma: nm(mu.ma) };
    }
    o.moms = Object.fromEntries(Object.entries(side.moms || {}).map(([d, v]) => [d, { id: norm(t, v.id),
      m: Object.fromEntries(Object.entries(v.m).map(([k, r]) => [k, Object.fromEntries(Object.entries(r.momGroups).map(([g, y]) => [g, norm(t, y)]))])) }]));
    o.ligaments = Object.fromEntries((side.ligaments || []).map((l) => [l.name, { force: norm(t, l.force), strain: norm(t, l.strain),
      AP: l.AP ? norm(t, l.AP) : null, ML: l.ML ? norm(t, l.ML) : null, V: l.V ? norm(t, l.V) : null }]));
    o.ligMoments = Object.fromEntries(Object.entries(side.ligMoments || {}).map(([q, y]) => [q, norm(t, y)]));
    R.sides[s] = o;
  }
  if (D.invivo) {
    R.invivo.side = D.invivo.side;
    for (const [j, v] of Object.entries(D.invivo.joints)) R.invivo[j] = norm(v.t, v.y, t[0], t[t.length - 1]);
  }
  return R;
}

const CSS = `:root{--bg:#fafafa;--fg:#222;--panel:#fff;--line:#ddd;--soft:#eee;--th:#f3f3f3;--mute:#777}
body.dark{--bg:#15171c;--fg:#e6e6e6;--panel:#1e2128;--line:#383c45;--soft:#2c3038;--th:#262a32;--mute:#9aa0aa}
body{font:13px system-ui,sans-serif;margin:0;color:var(--fg);background:var(--bg)}
header{position:sticky;top:0;z-index:5;background:var(--panel);border-bottom:1px solid var(--line);padding:10px 18px}
select,button{background:var(--panel);color:var(--fg);border:1px solid var(--line);border-radius:4px}
code{color:var(--fg)} #theme{float:right}
.leg{display:flex;flex-wrap:wrap;gap:4px 16px;justify-content:center;margin:6px 18px 0;font-size:12px}
.leg span{white-space:nowrap} .leg i{display:inline-block;width:14px;height:10px;margin-right:5px;vertical-align:middle;border-radius:2px}
.leg b{display:inline-block;width:22px;margin-right:5px;vertical-align:middle;border-top:2px solid var(--fg)} .leg b.d{border-top-style:dashed}
h1{font-size:17px;margin:0 0 8px} h2{font-size:15px;margin:22px 18px 4px}
.row{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;margin:4px 0}
.row b{min-width:70px} label{white-space:nowrap;cursor:pointer}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:3px;vertical-align:middle}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;padding:0 12px}
.grid4{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;padding:0 12px}
.grid5{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:6px;padding:0 12px} .grid5 .p{height:230px}
.p{height:300px;background:var(--panel);border:1px solid var(--soft);border-radius:6px}
table{border-collapse:collapse;margin:6px 18px;background:var(--panel);font-size:12px}
td,th{border:1px solid var(--line);padding:3px 8px;text-align:right} th{background:var(--th)} td:first-child,th:first-child{text-align:left}
td.act{text-align:left;font-size:11px;color:var(--mute);max-width:260px} .topbox{display:flex;flex-wrap:wrap;gap:6px 24px;align-items:flex-start}
.ctrl{margin:6px 0;padding:8px 12px;background:var(--panel);border:1px solid var(--line);border-radius:6px;position:sticky;top:60px}
.ctrl .row b{min-width:62px} tr.off td{opacity:.45} td label{font-weight:400}
.notes{max-width:1100px;margin:4px 18px 0;font-size:12.5px;line-height:1.45} .notes p{margin:6px 0} .notes ul{margin:4px 0;padding-left:20px}
.note{color:var(--mute);margin:2px 18px} button.tiny{font-size:11px;padding:0 6px;margin-left:4px}
.sec > h2{cursor:pointer;user-select:none} .sec.folded > :not(h2){display:none} .fold{display:inline-block;width:1.1em;color:var(--mute)}
.intro{max-width:1200px;margin:4px 18px 0;font-size:13px;line-height:1.5} .intro h3,.intro h4{margin:14px 0 4px} .intro p{margin:6px 0} .intro ul{margin:4px 0;padding-left:20px}
.intro table.md{border-collapse:collapse;margin:6px 0;font-size:12.5px} .intro table.md td,.intro table.md th{border:1px solid var(--line);padding:3px 8px;text-align:left;vertical-align:top}
.intro .src{color:var(--mute);font-size:11px}`;

/** session.yaml summary_notes -> HTML: blank line = paragraph, "- " = bullet, **bold**, `code`. */
function notesHtml(txt) {
  if (!txt || !String(txt).trim()) return "";
  const esc = (x) => x.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const inl = (x) => esc(x).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>");
  return String(txt).trim().split(/\n\s*\n/).map((blk) => {
    const L = blk.split("\n");
    if (L.every((l) => /^\s*- /.test(l) || /^\s{2,}\S/.test(l))) {
      const items = []; for (const l of L) { if (/^\s*- /.test(l)) items.push(l.replace(/^\s*- /, "")); else items[items.length - 1] += " " + l.trim(); }
      return "<ul>" + items.map((i) => "<li>" + inl(i) + "</li>").join("") + "</ul>";
    }
    return "<p>" + inl(L.join(" ")) + "</p>";
  }).join("");
}

/** small markdown -> HTML for the Intro section: # headings, pipe tables, - bullets (with indented
 *  continuation lines), --- rules, paragraphs; inline **bold**, *italic*, `code`. */
function mdHtml(txt) {
  const esc = (x) => x.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const inl = (x) => esc(x).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<i>$2</i>");
  const L = String(txt || "").replace(/\r/g, "").split("\n"), out = [];
  let i = 0;
  const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  while (i < L.length) {
    const l = L[i];
    if (!l.trim()) { i++; continue; }
    let m;
    if ((m = l.match(/^(#{1,4})\s+(.*)/))) { const n = Math.min(6, m[1].length + 2); out.push(`<h${n}>${inl(m[2])}</h${n}>`); i++; continue; }
    if (/^\s*-{3,}\s*$/.test(l)) { out.push("<hr>"); i++; continue; }
    if (/^\s*\|/.test(l) && i + 1 < L.length && /^\s*\|?\s*:?-{2,}/.test(L[i + 1])) {
      const head = cells(l); i += 2; const rows = [];
      while (i < L.length && /^\s*\|/.test(L[i])) rows.push(cells(L[i++]));
      out.push(`<table class=md><tr>${head.map((c) => `<th>${inl(c)}</th>`).join("")}</tr>${rows.map((r) => `<tr>${r.map((c) => `<td>${inl(c)}</td>`).join("")}</tr>`).join("")}</table>`);
      continue;
    }
    if (/^\s*[-*] /.test(l)) {
      const items = [];
      while (i < L.length && (/^\s*[-*] /.test(L[i]) || (/^\s{2,}\S/.test(L[i]) && items.length))) {
        if (/^\s*[-*] /.test(L[i])) items.push([L[i].match(/^\s*/)[0].length, L[i].replace(/^\s*[-*] /, "")]);
        else items[items.length - 1][1] += " " + L[i].trim();
        i++;
      }
      out.push("<ul>" + items.map(([ind, t]) => `<li${ind >= 2 ? ' style="margin-left:18px"' : ""}>${inl(t)}</li>`).join("") + "</ul>");
      continue;
    }
    const para = [];
    while (i < L.length && L[i].trim() && !/^(#{1,4}\s|\s*[-*] |\s*\||\s*-{3,}\s*$)/.test(L[i])) para.push(L[i++]);
    out.push(`<p>${inl(para.join(" "))}</p>`);
  }
  return out.join("\n");
}

/** every <h2> and what follows it up to the next <h2> -> a foldable <section>; a click on the ▾ (or on the
 *  heading text, not on its tick boxes) folds it; plots redraw at their width when unfolded */
function foldable(root) {
  const kids = [...root.children]; let sec = null;
  for (const el of kids) {
    if (el.tagName === "H2") {
      sec = document.createElement("section"); sec.className = "sec"; root.insertBefore(sec, el);
      const b = document.createElement("span"); b.className = "fold"; b.textContent = "▾"; el.prepend(b);
    }
    if (sec) sec.appendChild(el);
  }
  root.addEventListener("click", (ev) => {
    const h = ev.target.closest && ev.target.closest(".sec > h2"); if (!h) return;
    if (ev.target.closest("label,input,select,button")) return;
    const s = h.parentElement; s.classList.toggle("folded");
    h.querySelector(".fold").textContent = s.classList.contains("folded") ? "▸" : "▾";
    if (!s.classList.contains("folded")) window.dispatchEvent(new Event("resize"));
  });
}

export async function sessionPage(data, root) {
  root.innerHTML = `<p style="padding:40px;color:#888">reading ${data.trials.length} trial(s) ...</p>`;
  // ---- data -----------------------------------------------------------------------------------
  const E = [];
  for (const tr of data.trials) {
    try {
      const d = await inflate(tr.z);
      const D = summaryData(d.files || {}, { mass: d.mass, emgMap: d.emgMap, measuredSide: data.side });
      if (D) E.push({ it: tr.it, trial: tr.trial, task: tr.task, R: reduce(D) });
    } catch (e) { console.warn(tr.it, tr.trial, e); }
  }
  const ITS = data.iterations.filter((i) => E.some((e) => e.it === i.name));
  ITS.forEach((it, k) => { if (!it.color) it.color = PALETTE[k % PALETTE.length]; });
  const COL = Object.fromEntries(ITS.map((i) => [i.name, i.color])), LAB = Object.fromEntries(ITS.map((i) => [i.name, i.label]));
  const TRIALS = [...new Set(E.map((e) => e.trial))].sort(), TASKS = [...new Set(E.map((e) => e.task))].sort();
  // the fixed methods plus every mew variant any run has (muscle_forces/mew_<name>, 2026-11-27)
  const MALL = [...METHODS, ...[...new Set(E.flatMap((e) => Object.keys(e.R.methods)))].filter((k) => !METHODS.some((m) => m.key === k)).sort()
    .map((k) => ({ key: k, label: (E.find((e) => e.R.mlabels && e.R.mlabels[k]) || { R: { mlabels: {} } }).R.mlabels[k] || k }))];
  const METH = MALL.filter((m) => E.some((e) => e.R.methods[m.key]));
  // joint kinematics tick boxes: every IK coordinate (side suffix dropped), dependent knee / patella ones left out
  const KQ_ORDER = ["pelvis_tilt", "pelvis_list", "pelvis_rotation", "pelvis_tx", "pelvis_ty", "pelvis_tz", "hip_flexion", "hip_adduction", "hip_rotation",
                    "knee_angle", "knee_adduction", "ankle_angle", "subtalar_angle", "mtp_angle", "lumbar_extension", "lumbar_bending", "lumbar_rotation"];
  const KQ = [...new Set(E.flatMap((e) => Object.keys(e.R.kin || {})).map((c) => c.replace(/_[rl]$/, "")))]
    .filter((q) => !/cond|patella|beta|_constrained/.test(q))
    .sort((a, b) => ((KQ_ORDER.indexOf(a) + 1 || 99) - (KQ_ORDER.indexOf(b) + 1 || 99)) || a.localeCompare(b));
  const KQ_ON = ["hip_flexion", "knee_angle", "ankle_angle"].filter((q) => KQ.includes(q));
  const st = { its: new Set(ITS.map((i) => i.name)), trials: new Set(TRIALS), method: (METH[0] || { key: "so" }).key,
               side: data.side || "r", mode: "mean", ref: ITS[0] ? ITS[0].name : "" };

  // ---- layout ---------------------------------------------------------------------------------
  const chk = (grp, v, lab, on, sw = "") => `<label><input type=checkbox data-g=${grp} value="${v}" ${on ? "checked" : ""}>${sw}${lab}</label>`;
  const rad = (grp, v, lab, on, dis = false) => `<label style="${dis ? "color:#bbb" : ""}"><input type=radio name=${grp} value="${v}" ${on ? "checked" : ""} ${dis ? "disabled" : ""}>${lab}</label>`;
  root.innerHTML = `<style>${CSS}</style><header>
  <button id=theme class=tiny title="light / dark">◐ dark</button><h1>${data.title} — session summary <span style="font-weight:400;color:#888">(${E.length} iteration × trial runs)</span></h1>
  </header>
  ${(data.intro || []).length ? `<h2>Intro</h2><div class=intro>${data.intro.map((x) => `<p class=src>${x.path.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</p>${mdHtml(x.md)}`).join("<hr>")}</div>` : ""}
  <h2>Summary per iteration</h2><div class=topbox><div><div id=tab></div><div id=notes class=notes>${notesHtml(data.notes)}</div></div><div class=ctrl>
  <div class=row><b>Trials</b>${TRIALS.map((t) => chk("tr", t, t, true)).join("")}
    ${TASKS.map((k) => `<button class=tiny data-task="${k}">${k} only</button>`).join("")}<button class=tiny data-all=tr>all</button></div>
  <div class=row><b>Method</b>${MALL.map((m) => rad("me", m.key, m.label, m.key === st.method, !METH.includes(m))).join("")}
    <b style="margin-left:20px">Side</b>${["r", "l"].map((s) => rad("sd", s, s === "r" ? "right" : "left", s === st.side)).join("")}</div>
  <div class=row><b>Arrange</b>${rad("md", "overlay", "overlay (each trial)", false)}${rad("md", "mean", "mean ± SD over trials", true)}${rad("md", "diff", "difference to", false)}
    <select id=ref>${ITS.map((i) => `<option value="${i.name}">${i.label}</option>`).join("")}</select></div>
  </div></div>
  <h2>Joint contact force (BW)</h2><p class=note>dashed = in vivo (instrumented implant, mean of the picked trials, measured side only)</p><div class=grid>${JOINTS.map((j) => `<div class=p id=jcf_${j}></div>`).join("")}</div>
  <h2>Contributions to the joint contact force (BW) <span style="font-weight:400;font-size:13px">${JOINTS.map((j) => `<label><input type=checkbox data-g=sj value=${j} ${j === "hip" ? "checked" : ""}>${j}</label>`).join(" ")}</span></h2>
  <p class=note>rows = ticked joints, columns = ticked iterations: muscle groups, ligaments, reserves and intersegmental force stacked (mean over the picked trials), solid = |JCF|, dashed = in vivo</p>
  <div id=jstack style="display:grid;gap:6px;padding:0 12px"></div><div class=leg id=jleg></div>
  <h2>Muscle-group contributions at the JCF peak (BW)</h2><p class=note>mean over the picked trials, at the time of each trial's peak JCF</p><div class=grid>${JOINTS.map((j) => `<div class=p id=con_${j}></div>`).join("")}</div>
  <h2>Joint moments (N m/kg): muscles + reserves of the method vs inverse dynamics (solid reference line)</h2><div class=grid>${JOINTS.map((j) => `<div class=p id=mom_${j}></div>`).join("")}</div>
  <h2>Joint moments by group (N m/kg) <span style="font-weight:400;font-size:13px">${["hip_flexion","hip_adduction","hip_rotation","knee_angle","ankle_angle","subtalar_angle"].map((d) => `<label><input type=checkbox data-g=sd value=${d} ${["hip_flexion", "knee_angle", "ankle_angle"].includes(d) ? "checked" : ""}>${d.replace("_angle", "").replace("_", " ")}</label>`).join(" ")}</span></h2>
  <p class=note>rows = ticked DoFs, columns = ticked iterations: muscle groups, ligaments and reserves of the method stacked (mean over the picked trials), solid line = inverse dynamics</p>
  <div id=mstack style="display:grid;gap:6px;padding:0 12px"></div><div class=leg id=mleg></div>
  <h2>Joint kinematics <span style="font-weight:400;font-size:13px">${KQ.map((q) => `<label><input type=checkbox data-g=kq value=${q} ${KQ_ON.includes(q) ? "checked" : ""}>${q.replace(/_/g, " ")}</label>`).join(" ")}</span></h2>
  <p class=note>deg (pelvis translations in m) · the side's own coordinate (_r / _l) where there is one · marker RMSE = inverse-kinematics error of the markers around the hip / knee / ankle</p>
  <div class=grid id=kin></div>
  <h2>Muscle dynamics <span style="font-weight:400;font-size:12px;color:var(--mute)">(per muscle: activation, dotted = EMG envelope · normalised fibre length · fibre velocity · force, thin dotted = the solver's passive force (none for SO) · moment arms about the DoFs it crosses)</span></h2><div class=grid5 id=acts></div>
  <h2>Ligament dynamics <span style="font-weight:400;font-size:12px;color:var(--mute)">(the model's passive Ligaments: total moment about each hip DoF, then per ligament strain = length / resting length − 1 and force; they only pull once strain &gt; 0)</span></h2>
  <div class=grid id=ligmom></div><div id=ligs style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;padding:0 12px;margin-top:6px"></div><div class=grid id=ligdir style="margin-top:6px"></div><style>#ligs .p{height:380px}</style>
  <p class=note style="margin:20px 18px 40px">built by bioscout (plot/session_summary.py + summary_web/sessionhtml.js) · rebuild: <code>bioscout plot session_summary &lt;session&gt;</code></p>`;

  foldable(root);

  root.addEventListener("change", (ev) => {
    const el = ev.target; if (!el || el.tagName !== "INPUT") return;
    const g = el.dataset.g;
    if (g === "it") el.checked ? st.its.add(el.value) : st.its.delete(el.value);
    else if (g === "tr") el.checked ? st.trials.add(el.value) : st.trials.delete(el.value);
    else if (g === "sj") el.checked ? st.sj.add(el.value) : st.sj.delete(el.value);
    else if (g === "kq") el.checked ? st.kq.add(el.value) : st.kq.delete(el.value);
    else if (g === "sd") el.checked ? st.sd.add(el.value) : st.sd.delete(el.value);
    else if (el.name === "me") st.method = el.value; else if (el.name === "sd") st.side = el.value; else if (el.name === "md") st.mode = el.value;
    draw();
  });
  const setAll = (g, on, f = () => true) => {
    const S = g === "it" ? st.its : st.trials, all = g === "it" ? ITS.map((i) => i.name) : TRIALS;
    all.forEach((v) => (on && f(v) ? S.add(v) : S.delete(v)));
    root.querySelectorAll(`input[data-g=${g}]`).forEach((el) => { el.checked = S.has(el.value); }); };
  root.addEventListener("click", (ev) => {
    const b = ev.target.closest && ev.target.closest("[data-all],[data-none]"); if (!b) return;
    if (b.dataset.all) setAll(b.dataset.all, true); else setAll(b.dataset.none, false);
    draw();
  });
  root.querySelectorAll("[data-task]").forEach((b) => b.onclick = () => {
    const ok = new Set(E.filter((e) => e.task === b.dataset.task).map((e) => e.trial)); setAll("tr", true, (v) => ok.has(v)); draw(); });
  root.querySelector("#ref").onchange = (ev) => { st.ref = ev.target.value; draw(); };
  st.kq = new Set(KQ_ON);
  st.sj = new Set(["hip"]); st.sd = new Set(["hip_flexion", "knee_angle", "ankle_angle"]);

  // ---- the picks survive a reload / rebuild (per session page, in this browser; 2026-11-27) ------
  const SKEY = "bioscout.session.state:" + data.title;
  const SETS = ["its", "trials", "sj", "sd", "kq"];
  try {
    const sv = JSON.parse(localStorage.getItem(SKEY) || "null");
    if (sv) {
      const known = { its: new Set(ITS.map((i) => i.name)), trials: new Set(TRIALS), sj: new Set(JOINTS), sd: null, kq: new Set(KQ) };
      for (const k of SETS) if (Array.isArray(sv[k])) {
        const v = sv[k].filter((x) => !known[k] || known[k].has(x));
        if (v.length || k === "its") st[k] = new Set(v);
      }
      // iterations new since the last visit start ticked
      if (Array.isArray(sv.allIts)) for (const i of ITS) if (!sv.allIts.includes(i.name)) st.its.add(i.name);
      if (sv.method && METH.some((m) => m.key === sv.method)) st.method = sv.method;
      if (sv.side === "r" || sv.side === "l") st.side = sv.side;
      if (["overlay", "mean", "diff"].includes(sv.mode)) st.mode = sv.mode;
      if (sv.ref && ITS.some((i) => i.name === sv.ref)) st.ref = sv.ref;
    }
  } catch (e) {}
  const saveState = () => { try {
    localStorage.setItem(SKEY, JSON.stringify({ ...Object.fromEntries(SETS.map((k) => [k, [...st[k]]])),
      allIts: ITS.map((i) => i.name), method: st.method, side: st.side, mode: st.mode, ref: st.ref })); } catch (e) {} };
  // put the restored picks on the controls built above
  root.querySelectorAll("input[data-g]").forEach((el) => {
    const S = { it: st.its, tr: st.trials, sj: st.sj, sd: st.sd, kq: st.kq }[el.dataset.g]; if (S) el.checked = S.has(el.value); });
  root.querySelectorAll("input[type=radio]").forEach((el) => {
    const v = { me: st.method, sd: st.side, md: st.mode }[el.name]; if (v !== undefined) el.checked = el.value === v; });
  { const r = root.querySelector("#ref"); if (r) r.value = st.ref; }

  // ---- light / dark (remembered per browser; first visit follows the system setting) ------------
  let dark;
  try { dark = localStorage.getItem("bioscout.session.theme"); } catch (e) { dark = null; }
  dark = dark ? dark === "dark" : !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  const themeBtn = root.querySelector("#theme");
  const applyTheme = () => { document.body.classList.toggle("dark", dark); if (themeBtn) themeBtn.textContent = dark ? "◑ light" : "◐ dark"; };
  if (themeBtn) themeBtn.onclick = () => { dark = !dark; try { localStorage.setItem("bioscout.session.theme", dark ? "dark" : "light"); } catch (e) {} applyTheme(); draw(); };
  applyTheme();
  const INK = () => (dark ? "#e6e6e6" : "#000");          // reference curves (ID, in vivo, EMG)
  const AX = () => (dark ? { font: { color: "#d0d4da" }, grid: "#3a3f48", zero: "#6a707a" } : { font: { color: "#222" }, grid: "#e5e5e5", zero: "#999" });

  // ---- drawing ----------------------------------------------------------------------------------
  const picked = (it) => E.filter((e) => e.it === it && st.trials.has(e.trial));
  // hover box: full trace names (no 15-character cut), readable in light and dark mode (2026-11-26)
  const HL = { namelength: -1, bgcolor: "rgba(20,20,24,0.97)", bordercolor: "#888", align: "left", font: { color: "#fff", size: 13, family: "system-ui, Segoe UI, sans-serif" } };
  const lay = (title, ytitle, extra = {}) => ({ title: { text: title, font: { size: 13 } }, margin: { l: 50, r: 8, t: 30, b: 34 }, font: AX().font,
    xaxis: { title: { text: "% of trial window", font: { size: 11 } }, range: [0, 100], gridcolor: AX().grid, zerolinecolor: AX().zero },
    yaxis: { title: { text: ytitle, font: { size: 11 } }, zeroline: true, gridcolor: AX().grid, zerolinecolor: AX().zero },
    showlegend: false, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", hovermode: "x unified", hoverlabel: HL, ...extra });
  // Only plots near the screen are drawn at once; the rest wait until they scroll into view (2026-11-26: a
  // tick redrew ~60 plots). A later draw replaces a still-pending one.
  const PEND = new Map(), CFG = { responsive: true, displaylogo: false };
  const IO = new IntersectionObserver((es) => es.forEach((e) => {
    if (!e.isIntersecting) return; const id = e.target.id, a = PEND.get(id);
    if (a) { PEND.delete(id); IO.unobserve(e.target); Plotly.react(id, a[0], a[1], CFG); } }), { rootMargin: "400px 0px" });
  const P = (id, tr, l) => {
    const el = document.getElementById(id); if (!el) return;
    const r = el.getBoundingClientRect(), near = r.bottom > -400 && r.top < innerHeight + 400 && r.width > 0;
    if (near) { PEND.delete(id); Plotly.react(id, tr, l, CFG); } else { PEND.set(id, [tr, l]); IO.observe(el); } };
  /** traces for one quantity: get(entry) -> 101-array or null */
  function curves(get) {
    const tr = [], its = ITS.filter((i) => st.its.has(i.name)).map((i) => i.name);
    const sets = Object.fromEntries(its.map((it) => [it, picked(it).map((e) => ({ e, y: get(e) })).filter((x) => x.y)]));
    if (st.mode === "overlay") {
      for (const it of its) sets[it].forEach(({ e, y }) => tr.push({ x: PCT, y, mode: "lines", line: { color: COL[it], width: 1.6, dash: DASH[TRIALS.indexOf(e.trial) % DASH.length] }, name: `${LAB[it]} · ${e.trial}` }));
      return tr;
    }
    const M = Object.fromEntries(its.filter((it) => sets[it].length).map((it) => { const ys = sets[it].map((x) => x.y), m = mean(ys); return [it, { m, s: sd(ys, m), n: ys.length }]; }));
    if (st.mode === "diff") {
      const ref = st.ref in M ? M[st.ref].m : (() => { const s = picked(st.ref).map(get).filter(Boolean); return s.length ? mean(s) : null; })();
      if (!ref) return tr;
      for (const [it, v] of Object.entries(M)) if (it !== st.ref) tr.push({ x: PCT, y: v.m.map((y, i) => (y == null || ref[i] == null ? null : y - ref[i])), mode: "lines", line: { color: COL[it], width: 2 }, name: `${LAB[it]} − ${LAB[st.ref]}` });
      return tr;
    }
    for (const [it, v] of Object.entries(M)) {
      if (v.n > 1) tr.push({ x: [...PCT, ...PCT.slice().reverse()], y: [...v.m.map((y, i) => y + v.s[i]), ...v.m.map((y, i) => y - v.s[i]).reverse()],
        fill: "toself", fillcolor: COL[it] + "33", line: { width: 0 }, hoverinfo: "skip", showlegend: false });
      tr.push({ x: PCT, y: v.m, mode: "lines", line: { color: COL[it], width: 2 }, name: `${LAB[it]} (n=${v.n})` });
    }
    return tr;
  }
  const black = (get, dash = "dash", name = "") => {         // a reference curve shared by iterations (ID, EMG, in vivo): mean of the picked trials
    const seen = new Set(), ys = [];
    for (const e of E) if (st.its.has(e.it) && st.trials.has(e.trial) && !seen.has(e.trial)) { const y = get(e); if (y) { seen.add(e.trial); ys.push(y); } }
    return ys.length && st.mode !== "diff" ? [{ x: PCT, y: mean(ys), mode: "lines", line: { color: INK(), width: 2, dash }, name }] : [];
  };
  const J = (e, j) => e.R.sides[st.side] && e.R.sides[st.side].joints[j];
  const ivOK = (e) => !e.R.invivo.side || e.R.invivo.side === st.side;

  function table() {
    const rows = ITS.map((it) => {
      const on = st.its.has(it.name);
      const tick = `<label><input type=checkbox data-g=it value="${it.name}" ${on ? "checked" : ""}><span class=sw style="background:${it.color}"></span>${it.label}</label>`;
      const act = `<td class=act title="${String(it.actuatorsFull || "").replace(/"/g, "&quot;")}">${it.actuators || "–"}</td>`;
      if (!on) return `<tr class=off><td>${tick}</td>${act}<td></td>${JOINTS.map(() => "<td></td><td></td><td></td>").join("")}</tr>`;
      const es = picked(it.name), cells = [];
      for (const j of JOINTS) {
        const pk = [], rm = [], r2 = [];
        for (const e of es) {
          const y = J(e, j) && J(e, j).m[st.method] && J(e, j).m[st.method].jcf; if (!y) continue;
          pk.push(peak(y));
          const iv = ivOK(e) && e.R.invivo[j];
          if (iv) {
            const pr = PCT.filter((i) => Number.isFinite(y[i]) && Number.isFinite(iv[i]));
            if (pr.length > 5) {
              rm.push(Math.sqrt(pr.reduce((a, i) => a + (y[i] - iv[i]) ** 2, 0) / pr.length));
              const a = pr.map((i) => y[i]), b = pr.map((i) => iv[i]), ma = a.reduce((x, z) => x + z, 0) / a.length, mb = b.reduce((x, z) => x + z, 0) / b.length;
              const c = a.reduce((x, z, k) => x + (z - ma) * (b[k] - mb), 0), va = a.reduce((x, z) => x + (z - ma) ** 2, 0), vb = b.reduce((x, z) => x + (z - mb) ** 2, 0);
              r2.push(va && vb ? (c * c) / (va * vb) : NaN);
            }
          }
        }
        cells.push(msd(pk), msd(rm), msd(r2));
      }
      return `<tr><td>${tick}</td>${act}<td>${es.length}</td>${cells.map((c) => `<td>${c}</td>`).join("")}</tr>`;
    });
    const ivRow = JOINTS.map((j) => { const v = []; const seen = new Set();
      for (const e of E) if (st.trials.has(e.trial) && !seen.has(e.trial) && ivOK(e) && e.R.invivo[j]) { seen.add(e.trial); v.push(peak(e.R.invivo[j])); }
      return `<td>${msd(v)}</td><td></td><td></td>`; }).join("");
    root.querySelector("#tab").innerHTML = `<table><tr><th rowspan=2>iteration (${st.method.toUpperCase()}, ${st.side}) <button class=tiny data-all=it>all</button><button class=tiny data-none=it>none</button></th><th rowspan=2>SO actuators</th><th rowspan=2>trials</th>${JOINTS.map((j) => `<th colspan=3>${j}</th>`).join("")}</tr>
      <tr>${JOINTS.map(() => "<th>peak JCF (BW)</th><th>RMSE vs in vivo</th><th>r²</th>").join("")}</tr>${rows.join("")}
      <tr><td><i>in vivo</i></td><td></td><td></td>${ivRow}</tr></table>`;
  }

  function contrib(j) {
    const its = ITS.filter((i) => st.its.has(i.name)), groups = new Set(), val = {};
    for (const it of its) {
      const acc = {};
      for (const e of picked(it.name)) {
        const m = J(e, j) && J(e, j).m[st.method]; if (!m || !m.jcf) continue;
        const k = m.jcf.indexOf(peak(m.jcf));
        for (const [g, y] of Object.entries(m.groups)) { if (!y || /^(total|baseline)$/i.test(g)) continue; groups.add(g); (acc[g] = acc[g] || []).push(y[k]); }
      }
      val[it.name] = Object.fromEntries(Object.entries(acc).map(([g, v]) => [g, v.reduce((a, b) => a + b, 0) / v.length]));
    }
    const G = [...groups];
    let tr = its.map((it) => ({ type: "bar", x: G.map((g) => g.replace(/_/g, " ")), y: G.map((g) => val[it.name][g] ?? null), marker: { color: it.color }, name: it.label }));
    if (st.mode === "diff" && val[st.ref]) tr = its.filter((it) => it.name !== st.ref).map((it) => ({ type: "bar", x: G.map((g) => g.replace(/_/g, " ")),
      y: G.map((g) => (val[it.name][g] ?? 0) - (val[st.ref][g] ?? 0)), marker: { color: it.color }, name: `${it.label} − ${LAB[st.ref]}` }));
    P(`con_${j}`, tr, { ...lay(`${j}`, "BW"), xaxis: { tickangle: -35, tickfont: { size: 10 }, gridcolor: AX().grid }, barmode: "group", showlegend: false });
  }

  /** stacked areas: groups {g: [mean curve]} split into positive and negative stacks (as fig9) */
  function stackTraces(groups, axis = {}, used = null) {
    const tr = [], pos = PCT.map(() => 0), neg = PCT.map(() => 0);
    for (const g of gorder(Object.keys(groups))) {
      const y = groups[g]; if (!y || !y.some((v) => Math.abs(v || 0) > 1e-4)) continue;
      if (used) used.add(g);
      for (const [acc, sel] of [[pos, (v) => Math.max(0, v || 0)], [neg, (v) => Math.min(0, v || 0)]]) {
        const top = PCT.map((i) => acc[i] + sel(y[i]));
        if (top.some((v, i) => Math.abs(v - acc[i]) > 1e-6))
          tr.push({ x: [...PCT, ...PCT.slice().reverse()], y: [...top, ...acc.slice().reverse()], fill: "toself", mode: "lines",
            line: { width: 0 }, fillcolor: GC[g] || "#888", name: g.replace(/_/g, " "), showlegend: false, hoverinfo: "skip", ...axis });
        PCT.forEach((i) => { acc[i] = top[i]; });
      }
    }
    return tr;
  }
  /** hover text per point: every group ranked by |contribution|, value and % of the sum of the positive
   *  contributions (what the stack adds up to); acting-against groups (below 0) are marked with a minus */
  function rankHover(groups, unit) {
    const gs = Object.entries(groups).filter(([, y]) => y && y.some((v) => Math.abs(v || 0) > 1e-4));
    return PCT.map((i) => {
      const rows = gs.map(([g, y]) => [g, y[i] || 0]).filter(([, v]) => Math.abs(v) > 1e-3).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
      const posSum = rows.reduce((a, [, v]) => a + Math.max(0, v), 0) || 1;
      return rows.map(([g, v]) => `<span style="color:${GC[g] || "#888"}">■</span> ${g.replace(/_/g, " ")}: ${v.toFixed(2)} ${unit} (${(100 * v / posSum).toFixed(0)}%)`).join("<br>");
    });
  }
  /** a hover-only line on the total, carrying the ranked breakdown */
  const hoverLine = (y, label, unit, groups) => ({ x: PCT, y, mode: "lines", line: { color: INK(), width: 2.2 }, name: label,
    text: rankHover(groups, unit), hovertemplate: `<b>%{x:.0f}% · ${label} %{y:.2f} ${unit}</b><br>%{text}<extra></extra>` });
  /** HTML legend under a row of stack plots: the groups that appear, in stack order, + the line glyphs */
  function legend(id, groups, lines) {
    const el = root.querySelector("#" + id); if (!el) return;
    el.innerHTML = gorder(groups).map((g) => `<span><i style="background:${GC[g] || "#888"}"></i>${g.replace(/_/g, " ")}</span>`).join("")
      + lines.map(([lab, cls]) => `<span><b class="${cls}"></b>${lab}</span>`).join("");
  }
  const meanGroups = (es, get) => {
    const acc = {};
    for (const e of es) { const gr = get(e); if (!gr) continue; for (const [g, y] of Object.entries(gr)) if (y) (acc[g] = acc[g] || []).push(y); }
    return Object.fromEntries(Object.entries(acc).map(([g, ys]) => [g, mean(ys)]));
  };
  function jcfStack() {
    const its = ITS.filter((i) => st.its.has(i.name)), js = JOINTS.filter((j) => st.sj.has(j)), box = root.querySelector("#jstack");
    box.style.gridTemplateColumns = `repeat(${Math.max(1, its.length)},minmax(0,1fr))`;
    box.innerHTML = js.flatMap((j) => its.map((i) => `<div class=p style="height:300px" id="js_${j}_${i.name}"></div>`)).join("") || `<p class=note>tick a joint and an iteration</p>`;
    const used = new Set(); let hasIv = false;
    for (const j of js) {
      let ymax = 0;
      const per = its.map((it) => {
        const es = picked(it.name).filter((e) => J(e, j) && J(e, j).m[st.method]);
        const G = meanGroups(es, (e) => { const g = { ...J(e, j).m[st.method].groups }; delete g.total; delete g.baseline; return g; });
        const tot = es.map((e) => J(e, j).m[st.method].jcf).filter(Boolean);
        const iv = es.filter(ivOK).map((e) => e.R.invivo[j]).filter(Boolean);
        const tr = stackTraces(G, {}, used);
        if (tot.length) { const m = mean(tot); ymax = Math.max(ymax, ...m.filter(Number.isFinite)); tr.push(hoverLine(m, "|JCF|", "BW", G)); }
        if (iv.length) { hasIv = true; const m = mean(iv); ymax = Math.max(ymax, ...m.filter(Number.isFinite)); tr.push({ x: PCT, y: m, mode: "lines", line: { color: INK(), width: 2, dash: "dash" }, name: "in vivo",
          hovertemplate: "in vivo %{y:.2f} BW<extra></extra>" }); }
        return [it, tr, es.length];
      });
      per.forEach(([it, tr, n], k) => P(`js_${j}_${it.name}`, tr, { ...lay(`<span style="color:${it.color}">${it.label}</span> · ${j} (n=${n})`, k ? "" : `${j} JCF (BW)`),
        yaxis: { range: [-0.5, ymax * 1.08 || 1], gridcolor: AX().grid, zerolinecolor: AX().zero }, hovermode: "x unified", hoverlabel: HL, showlegend: false }));
    }
    legend("jleg", used, [["|JCF|", ""], ...(hasIv ? [["in vivo (implant)", "d"]] : [])]);
  }
  function momStack() {
    const its = ITS.filter((i) => st.its.has(i.name)), ds = ["hip_flexion","hip_adduction","hip_rotation","knee_angle","ankle_angle","subtalar_angle"].filter((d) => st.sd.has(d)), box = root.querySelector("#mstack");
    box.style.gridTemplateColumns = `repeat(${Math.max(1, its.length)},minmax(0,1fr))`;
    box.innerHTML = ds.flatMap((d) => its.map((i) => `<div class=p style="height:280px" id="ms_${d}_${i.name}"></div>`)).join("") || `<p class=note>tick a DoF and an iteration</p>`;
    const used = new Set();
    const Mo = (e, d) => { const v = (e.R.sides[st.side] || {}).moms; return v && v[d]; };
    for (const d of ds) {
      let lo = 0, hi = 0;
      const per = its.map((it) => {
        const es = picked(it.name).filter((e) => Mo(e, d) && Mo(e, d).m[st.method]);
        const G = meanGroups(es, (e) => Mo(e, d).m[st.method]);
        const tr = stackTraces(G, {}, used);
        for (const x of tr) for (const v of x.y) if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
        const id = es.map((e) => Mo(e, d).id).filter(Boolean);
        if (id.length) { const m = mean(id); m.forEach((v) => { if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); } });
          tr.push({ ...hoverLine(m, "inverse dynamics", "N m/kg", G), line: { color: INK(), width: 2 } }); }
        return [it, tr, es.length];
      });
      const pad = 0.05 * (hi - lo || 1);
      per.forEach(([it, tr, n], k) => P(`ms_${d}_${it.name}`, tr, { ...lay(`<span style="color:${it.color}">${it.label}</span> · ${d}_${st.side} (n=${n})`, k ? "" : "N m/kg"),
        yaxis: { range: [lo - pad, hi + pad], gridcolor: AX().grid, zerolinecolor: AX().zero }, hovermode: "x unified", hoverlabel: HL, showlegend: false }));
    }
    legend("mleg", used, [["inverse dynamics", ""]]);
  }

  function ligSection() {
    const run = E.filter((e) => st.its.has(e.it) && st.trials.has(e.trial) && e.R.sides[st.side]);
    const SD = (e) => e.R.sides[st.side];
    const _dofRank = (q) => { const i = ["flexion", "adduction", "rotation"].findIndex((k) => q.includes(k)); return i < 0 ? 9 : i; };
    const qs = [...new Set(run.flatMap((e) => Object.keys(SD(e).ligMoments || {})))].sort((a, b) => _dofRank(a) - _dofRank(b) || a.localeCompare(b));
    const names = [...new Set(run.flatMap((e) => Object.keys(SD(e).ligaments || {})))];
    const mb = root.querySelector("#ligmom"), lb = root.querySelector("#ligs");
    if (!qs.length && !names.length) {
      mb.innerHTML = `<p class=note>no ligaments in the picked runs (models without OpenSim Ligament forces, or runs from before 2026-11-25: re-run SO to get muscle_analysis/_LigamentForces.sto)</p>`; lb.innerHTML = ""; return;
    }
    mb.innerHTML = qs.map((q) => `<div class=p id="lm_${q}"></div>`).join("");
    for (const q of qs) P(`lm_${q}`, curves((e) => (SD(e).ligMoments || {})[q]), lay(`${q}_${st.side} · ligament moment`, "N m"));
    // two plots, colour = ligament, line style = iteration (mean over the picked trials; difference mode: minus the reference)
    lb.innerHTML = names.length ? `<div class=p id="ligF"></div><div class=p id="ligS"></div>` : "";
    const DIRS = [["AP", "anterior-posterior (+ anterior)"], ["ML", "medial-lateral (+ lateral)"], ["V", "vertical (+ up)"]];
    const hasDir = run.some((e) => Object.values(SD(e).ligaments || {}).some((L) => L.AP));
    const db = root.querySelector("#ligdir");
    if (db) db.innerHTML = hasDir ? DIRS.map(([k]) => `<div class=p id="ligD_${k}"></div>`).join("") : (names.length ? `<p class=note>AP / ML / vertical ligament forces: re-run SO (runs from before 2026-11-26 have only the total force)</p>` : "");
    const LC = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#e377c2", "#17becf", "#bcbd22", "#7f7f7f"];
    const its = ITS.filter((i) => st.its.has(i.name));
    const lines = (key) => {
      const tr = [];
      names.forEach((n, k) => {
        const get = (e) => { const L = (SD(e).ligaments || {})[n]; return L && L[key]; };
        const ref = st.mode === "diff" ? (() => { const ys = picked(st.ref).map(get).filter(Boolean); return ys.length ? mean(ys) : null; })() : null;
        its.forEach((it, d) => {
          if (st.mode === "diff" && it.name === st.ref) return;
          const ys = picked(it.name).map(get).filter(Boolean); if (!ys.length) return;
          let y = mean(ys); if (st.mode === "diff") { if (!ref) return; y = y.map((v, i) => (v == null || ref[i] == null ? null : v - ref[i])); }
          tr.push({ x: PCT, y, mode: "lines", line: { color: LC[k % LC.length], width: 2, dash: DASH[d % DASH.length] }, name: `${n} · ${it.label}`, legendgroup: n });
        });
      });
      return tr;
    };
    const lk = its.length > 1 ? ` <span style="font-size:10px">(line style = iteration: ${its.map((it, d) => `${it.label} ${["───", "– – –", "·····", "–·–·", "—— ——", "——·"][d % 6]}`).join(", ")})</span>` : "";
    if (names.length) {
      P("ligF", lines("force"), { ...lay(`ligament force${lk}`, "N"), hovermode: "closest", hoverlabel: HL, legend: { font: { size: 9 }, orientation: "h", y: -0.25 }, showlegend: true, margin: { l: 50, r: 8, t: 40, b: 70 } });
      P("ligS", lines("strain"), { ...lay(`ligament strain${lk}`, "% of resting length"), hovermode: "closest", hoverlabel: HL, showlegend: false, margin: { l: 50, r: 8, t: 40, b: 70 },
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { dash: "dot", color: "#888", width: 1 } }] });
      if (hasDir) for (const [k, title] of DIRS) P(`ligD_${k}`, lines(k), { ...lay(`ligament force on the femur · ${title}`, "N"), hovermode: "closest", hoverlabel: HL, showlegend: false,
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { dash: "dot", color: "#888", width: 1 } }] });
    }
  }

  function kinSection(dt) {
    const box = root.querySelector("#kin"), qs = KQ.filter((q) => st.kq.has(q));
    box.innerHTML = qs.map((q) => `<div class=p id="kin_${q}"></div>`).join("");
    const RJ = { hip_flexion: "hip", knee_angle: "knee", ankle_angle: "ankle" };
    for (const q of qs) {
      const key = (e) => (e.R.kin[`${q}_${st.side}`] ? `${q}_${st.side}` : q);
      const j = RJ[q];
      // marker RMSE of the markers around this joint (inverse kinematics), mean over the picked trials, per iteration
      const rm = j ? ITS.filter((i) => st.its.has(i.name)).map((i) => { const v = picked(i.name).map((e) => J(e, j) && J(e, j).rmse).filter(Number.isFinite);
        return v.length ? `<span style="color:${i.color}">${(v.reduce((a, b) => a + b, 0) / v.length).toFixed(1)}</span>` : ""; }).filter(Boolean) : [];
      const nm = E.find((e) => e.R.kin[`${q}_${st.side}`]) ? `${q}_${st.side}` : q;
      P(`kin_${q}`, curves((e) => (e.R.kin || {})[key(e)]), lay(`${nm}${dt}` + (rm.length ? `<br><span style="font-size:11px">marker RMSE (mm): ${rm.join(" · ")}</span>` : ""),
        /^pelvis_t[xyz]$/.test(q) ? "m" : "deg", { margin: { l: 50, r: 8, t: rm.length ? 48 : 30, b: 34 } }));
    }
  }

  let _drawQ = 0;
  function draw() { if (!_drawQ) _drawQ = requestAnimationFrame(() => { _drawQ = 0; drawNow(); }); }
  function drawNow() {
    saveState();
    table();
    jcfStack();
    momStack();
    const dt = st.mode === "diff" ? ` (− ${LAB[st.ref]})` : "";
    for (const j of JOINTS) {
      P(`jcf_${j}`, [...curves((e) => J(e, j) && J(e, j).m[st.method] && J(e, j).m[st.method].jcf), ...black((e) => (ivOK(e) ? e.R.invivo[j] : null), "dash", "in vivo")], lay(`${j}${dt}`, "BW"));
      contrib(j);
      P(`mom_${j}`, [...curves((e) => J(e, j) && J(e, j).m[st.method] && J(e, j).m[st.method].mom), ...black((e) => J(e, j) && J(e, j).id, "solid", "ID")], lay(`${COORD[j]}_${st.side}${dt}`, "N m/kg"));
    }
    kinSection(dt);
    // muscles present in any picked run, EMG-mapped first; one row each: act | l/l0 | v | force | moment arm
    const mus = new Map();
    for (const e of E) if (st.its.has(e.it) && st.trials.has(e.trial)) for (const [m, v] of Object.entries((e.R.sides[st.side] || {}).muscles || {})) if (v.act[st.method] || v.nfl) mus.set(m, (mus.get(m) || 0) + (v.emg ? 100 : 1));
    const list = [...mus.entries()].sort((a, b) => b[1] - a[1]).map(([m]) => m).slice(0, 12);
    const COLS = ["act", "nfl", "vel", "frc", "ma"];
    const box = root.querySelector("#acts");
    box.innerHTML = list.flatMap((m) => COLS.map((c) => `<div class=p id="dyn_${c}_${m}"></div>`)).join("") || `<p class=note>no muscles in the picked runs</p>`;
    const MU = (e, m) => { const v = (e.R.sides[st.side] || {}).muscles; return v && v[m]; };
    const thin = (trs) => trs.map((x) => ({ ...x, line: { ...(x.line || {}), width: 1, dash: "dot" }, fillcolor: x.fill ? "rgba(0,0,0,0)" : x.fillcolor, name: (x.name || "") + " passive" }));
    // EMG quality (2_experimental/emg_quality.csv): coloured dot by the WORST label over the picked trials
    const Q = data.emgQuality || {}, RANK = { good: 0, usable: 1, bad: 2 }, QC = ["#2ca02c", "#e6b800", "#d62728"];
    const quality = (m) => {
      const per = [];
      for (const tr of [...st.trials].sort()) {
        const e = E.find((x) => x.trial === tr && MU(x, m) && MU(x, m).channel); if (!e) continue;
        const q = (Q[tr] || {})[MU(e, m).channel]; if (q && q.label in RANK) per.push([tr, q.label]);
      }
      if (!per.length) return "";
      const worst = Math.max(...per.map(([, l]) => RANK[l]));
      const txt = [...new Set(per.map(([, l]) => l))].length === 1 ? per[0][1] : per.map(([tr, l]) => `${tr.replace(/^[A-Za-z]+_/, "")}: ${l}`).join(", ");
      return ` <span style="color:${QC[worst]}">●</span> <span style="font-size:10px">EMG ${txt}</span>`;
    };
    for (const m of list) {
      P(`dyn_act_${m}`, [...curves((e) => MU(e, m) && MU(e, m).act[st.method]), ...black((e) => MU(e, m) && MU(e, m).emg, "dot", "EMG")],
        { ...lay(`${m} · activation${quality(m)}`, "0–1"), yaxis: { gridcolor: AX().grid, zerolinecolor: AX().zero, ...(st.mode === "diff" ? {} : { range: [0, 1.05] }) } });
      P(`dyn_nfl_${m}`, curves((e) => MU(e, m) && MU(e, m).nfl), { ...lay(`${m} · fibre length`, "l / l₀"),
        shapes: st.mode === "diff" ? [] : [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 1, y1: 1, line: { dash: "dot", color: "#888", width: 1 } }] });
      P(`dyn_vel_${m}`, curves((e) => MU(e, m) && MU(e, m).vel), lay(`${m} · fibre velocity`, "l₀/s (+ lengthening)"));
      P(`dyn_frc_${m}`, [...curves((e) => MU(e, m) && MU(e, m).force[st.method]),
                         ...thin(curves((e) => MU(e, m) && MU(e, m).passive[st.method]))], lay(`${m} · force (dotted: passive)`, "N"));
      // moment arms: colour = iteration (as every other plot), line style = DoF, arranged like the other
      // columns (overlay / mean ± SD / difference); DoFs ordered by size, the key is in the title
      const qs = new Map();
      for (const e of E) if (st.its.has(e.it) && st.trials.has(e.trial) && MU(e, m)) for (const [q, y] of Object.entries(MU(e, m).ma || {}))
        qs.set(q, Math.max(qs.get(q) || 0, ...y.filter(Number.isFinite).map(Math.abs)));
      const order = [...qs.entries()].sort((a, b) => b[1] - a[1]).map(([q]) => q);
      const tr = [];
      order.forEach((q, k) => {
        for (const x of curves((e) => MU(e, m) && MU(e, m).ma[q])) {
          if (x.fill) { tr.push(x); continue; }
          tr.push({ ...x, line: { ...x.line, dash: MA_DASH[k % MA_DASH.length], width: k ? 1.6 : 2.2 }, name: `${MA_SHORT[q] || q} · ${x.name}` });
        }
      });
      const key = order.map((q, k) => `${MA_SHORT[q] || q} ${MA_GLYPH[k % MA_GLYPH.length]}`).join("  ");
      P(`dyn_ma_${m}`, tr, { ...lay(`${m} · moment arm<br><span style="font-size:10px">${key}</span>`, "mm"),
        margin: { l: 50, r: 8, t: 44, b: 34 }, hovermode: "closest", hoverlabel: HL });
    }
    ligSection();
    // legend once, in the first JCF panel
    const gd = document.getElementById("jcf_hip"); if (gd) Plotly.relayout(gd, { showlegend: true, legend: { font: { size: 10 }, x: 0, y: 1, bgcolor: dark ? "rgba(30,33,40,0.8)" : "rgba(255,255,255,0.7)" } });
  }
  draw();
}
