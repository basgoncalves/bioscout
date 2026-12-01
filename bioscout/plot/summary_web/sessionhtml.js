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
import { summaryData, METHODS, draw3d, draw3dMulti } from "./summaryhtml.js";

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
const MA_SHORT = { hip_flexion: "hip flex", hip_adduction: "hip add", hip_rotation: "hip rot", knee_angle: "knee flex/ext", knee_adduction: "knee add", ankle_angle: "ankle", subtalar_angle: "subtalar" };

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
/** RMSE and r² of two 101-point curves (null with fewer than 6 shared points) */
function fit(a, b) {
  if (!a || !b) return null;
  const k = PCT.filter((i) => Number.isFinite(a[i]) && Number.isFinite(b[i])); if (k.length < 6) return null;
  const x = k.map((i) => a[i]), y = k.map((i) => b[i]), mx = x.reduce((p, q) => p + q, 0) / x.length, my = y.reduce((p, q) => p + q, 0) / y.length;
  const c = x.reduce((p, v, n) => p + (v - mx) * (y[n] - my), 0), vx = x.reduce((p, v) => p + (v - mx) ** 2, 0), vy = y.reduce((p, v) => p + (v - my) ** 2, 0);
  return { rmse: Math.sqrt(x.reduce((p, v, n) => p + (v - y[n]) ** 2, 0) / x.length), r2: vx && vy ? (c * c) / (vx * vy) : NaN };
}
/** How well one run fits (2026-12-01): per joint the JCF vs in vivo (BW) and the MUSCLES' moment vs inverse dynamics
 *  (N m/kg, the solver's groups without the reserve actuators, ligaments included: what the reserves had to make up);
 *  over the muscles with EMG the activation vs the EMG envelope (0-1). R = a reduced run, side = r | l. */
export function runFit(R, method, side) {
  const S = (R.sides || {})[side] || {}, out = { jcf: {}, mom: {}, emg: null };
  const ivOk = R.invivo && (!R.invivo.side || R.invivo.side === side);
  for (const j of JOINTS) {
    const J = (S.joints || {})[j], m = J && J.m && J.m[method]; if (!m) continue;
    const pk = m.jcf ? Math.max(...m.jcf.filter(Number.isFinite)) : NaN;
    out.jcf[j] = { peak: pk, ...(fit(m.jcf, ivOk && R.invivo[j]) || {}) };
    const gs = Object.entries(m.mgroups || {}).filter(([g]) => g !== "Reserve_actuators").map(([, y]) => y);
    const mus = gs.length ? PCT.map((i) => gs.reduce((p, y) => p + (Number.isFinite(y[i]) ? y[i] : 0), 0)) : null;
    const f = fit(mus, J.id); if (f) out.mom[j] = f;
  }
  const fe = Object.values(S.muscles || {}).map((mu) => fit(mu.act && mu.act[method], mu.emg)).filter(Boolean);
  if (fe.length) out.emg = { rmse: fe.reduce((p, f) => p + f.rmse, 0) / fe.length, r2: fe.reduce((p, f) => p + (Number.isFinite(f.r2) ? f.r2 : 0), 0) / fe.length, n: fe.length };
  return out;
}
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
header{position:sticky;top:0;z-index:9;background:var(--panel);border-bottom:1px solid var(--line);padding:10px 18px}
select,button{background:var(--panel);color:var(--fg);border:1px solid var(--line);border-radius:4px}
code{color:var(--fg)} #theme{float:right}
.leg{display:flex;flex-wrap:wrap;gap:4px 16px;justify-content:center;margin:6px 18px 0;font-size:12px}
.leg span{white-space:nowrap} .leg i{display:inline-block;width:14px;height:10px;margin-right:5px;vertical-align:middle;border-radius:2px}
.leg b{display:inline-block;width:22px;margin-right:5px;vertical-align:middle;border-top:2px solid var(--fg)} .leg b.d{border-top-style:dashed}
h1{font-size:21px;margin:0 0 4px} h2{font-size:19px;margin:26px 18px 6px}
.row{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;margin:4px 0}
.row b{min-width:70px} label{white-space:nowrap;cursor:pointer}
.rundot{display:inline-block;width:14px;height:14px;border-radius:50%;background:#e02424;vertical-align:-2px;margin-right:6px;animation:runpulse 1.4s infinite}
@keyframes runpulse{0%{box-shadow:0 0 0 0 rgba(224,36,36,.7)}70%{box-shadow:0 0 0 9px rgba(224,36,36,0)}100%{box-shadow:0 0 0 0 rgba(224,36,36,0)}}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:3px;vertical-align:middle}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;padding:0 12px}
.grid4{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;padding:0 12px}
.grid5{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:6px;padding:0 12px} .grid5 .p{height:230px}
.p{height:300px;background:var(--panel);border:1px solid var(--soft);border-radius:6px;position:relative}
.curs{position:absolute;width:0;border-left:1px dashed var(--mute,#888);pointer-events:none;display:none;z-index:5}
.emgq{position:absolute;top:4px;right:6px;z-index:6;font-size:11px;font-weight:600;color:#111;padding:1px 7px 1px 5px;border-radius:3px;white-space:nowrap}
.emgq i{display:inline-block;width:11px;height:11px;border-radius:50%;background:#111;opacity:.55;margin-right:5px;vertical-align:-1px}
.masel{position:absolute;top:4px;left:6px;z-index:6;font-size:11px;background:var(--panel);color:inherit;border:1px solid var(--soft);border-radius:4px}
table{border-collapse:collapse;margin:6px 18px;background:var(--panel);font-size:12px}
td,th{border:1px solid var(--line);padding:3px 8px;text-align:right} th{background:var(--th)} td:first-child,th:first-child{text-align:left}
td.act{text-align:left;font-size:11px;color:var(--mute);max-width:170px} .topbox{display:grid;grid-template-columns:minmax(0,max-content) minmax(280px,0.75fr) minmax(300px,1fr);gap:6px 4px;align-items:start;padding-right:12px}
@media (max-width:1300px){.topbox{grid-template-columns:1fr 1fr}} @media (max-width:800px){.topbox{grid-template-columns:1fr}}
.tabscroll{max-height:min(62vh,600px);overflow:auto;margin:6px 18px;border:1px solid var(--line)} .tabscroll table{margin:0} .tabscroll tr:first-child th{position:sticky;top:0;z-index:2} .tabscroll tr:nth-child(2) th{position:sticky;top:21px;z-index:2}
.actsets{margin:4px 18px;font-size:11px;color:var(--mute);max-width:760px} .actsets p{margin:1px 0} #tab td.act{text-align:center;font-size:12px;color:inherit}
#tab td,#tab th{padding:2px 5px} #tab .gsep{border-left:2px solid var(--mute)} #tabcol{max-width:48vw;min-width:0} #tab td.lnk{text-align:left;white-space:nowrap} #tab td.lnk a{color:inherit;margin-right:5px}
.ctrl{margin:4px 0 0;font-size:12px} .ctrl .row{margin:1px 0;gap:3px 14px}
.ctrl .row b{min-width:62px} tr.off td{opacity:.45} td label{font-weight:400}
.notes{max-width:1100px;margin:4px 18px 0;font-size:12.5px;line-height:1.45} .notes p{margin:6px 0} .notes ul{margin:4px 0;padding-left:20px}
.note{color:var(--mute);margin:2px 18px} button.tiny{font-size:11px;padding:0 6px;margin-left:4px}
.sec > h2{cursor:pointer;user-select:none} .sec.folded > :not(h2){display:none !important} .fold{display:inline-block;width:1.1em;color:var(--mute)}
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
      // built by the Python bioscout: the curves are already reduced (plot/session_reduce.py) -- just draw.
      // tr.z (the trial's files, reduced here) is what bioscout_web's session view still sends.
      if (tr.obj) { const d = tr.obj; E.push({ it: tr.it, trial: tr.trial, task: tr.task, R: d.R, B: d.B, Q: d.Q, G: d.G, dur: d.dur, mass: d.mass }); continue; }   // the project page: already read
      if (tr.r) { const d = await inflate(tr.r); E.push({ it: tr.it, trial: tr.trial, task: tr.task, R: d.R, B: d.B, Q: d.Q, G: d.G, dur: d.dur, mass: d.mass }); continue; }
      const d = await inflate(tr.z);
      const D = summaryData(d.files || {}, { mass: d.mass, emgMap: d.emgMap, measuredSide: data.side });
      if (D) E.push({ it: tr.it, trial: tr.trial, task: tr.task, R: reduce(D),
                      B: D.bodies ? Object.fromEntries(Object.entries(D.bodies).map(([b, xyz]) => [b, xyz.map((v) => norm(D.t, v))])) : null,
                      Q: D.bodyQ ? Object.fromEntries(Object.entries(D.bodyQ).map(([b, q]) => [b, q.map((v) => norm(D.t, v))])) : null,
                      G: (D.grf3 || []).map((pl) => ({ F: pl.F.map((v) => norm(D.t, v)), P: pl.P.map((v) => norm(D.t, v)) })), dur: D.t[D.t.length - 1] - D.t[0], mass: D.mass });
    } catch (e) { console.warn(tr.it, tr.trial, e); }
  }
  // each iteration's bone meshes (once per model): the 3D view draws them where the run has orientations
  const MESH = {};
  for (const it of data.iterations) if (it.meshz) { try { MESH[it.name] = await inflate(it.meshz); } catch (e) { console.warn("meshes", it.name, e); } }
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
  // data.single (the live page's one-run view): no summary table, the 3D view and JCF take the top row
  if (data.single) root.classList.add("single");
  root.innerHTML = `<style>${CSS}
/* every plot panel and the 3D view can go full screen (button bottom-right, on hover); the summary table folds to the side */
.fsbtn{position:absolute;right:4px;bottom:4px;z-index:7;font-size:13px;line-height:1;padding:3px 6px;border:1px solid var(--line);border-radius:4px;background:var(--panel);color:var(--fg);cursor:pointer;opacity:0;transition:opacity .15s}
.p:hover > .fsbtn,.m3l:hover > .fsbtn,.fsbtn:focus{opacity:.9} :fullscreen .fsbtn{opacity:.9}
.p:fullscreen,.m3l:fullscreen{background:var(--panel);width:100vw;height:100vh;padding:10px;box-sizing:border-box}
.m3l{position:relative} .topbox{position:relative}
.tabtog{position:absolute;left:0;top:0;z-index:8;writing-mode:vertical-rl;font-size:11px;padding:8px 2px;border:1px solid var(--line);border-left:0;border-radius:0 5px 5px 0;background:var(--panel);color:var(--fg);cursor:pointer}
.topbox.tabhidden{grid-template-columns:0 minmax(300px,0.85fr) minmax(320px,1.15fr) !important} .topbox.tabhidden > #tabcol{display:none}
.single #tabcol{display:none} .single .topbox{grid-template-columns:minmax(300px,1fr) minmax(300px,1fr)} .single .m3l,.single .m3r{height:min(78vh,780px)}</style><header>
  <button id=theme class=tiny title="light / dark">◐ dark</button><h1>${data.title} — ${data.heading || "session summary"} <span style="font-weight:400;color:#888">(${E.length} ${data.runsLabel || "iteration × trial runs"})</span></h1>
  <div class=ctrl>
  <div class=row><b>Trials</b>${TRIALS.map((t) => chk("tr", t, t, true)).join("")}
    ${TASKS.map((k) => `<button class=tiny data-task="${k}">${k} only</button>`).join("")}<button class=tiny data-all=tr>all</button></div>
  <div class=row><b>Method</b>${MALL.map((m) => rad("me", m.key, m.label, m.key === st.method, !METH.includes(m))).join("")}
    <b style="margin-left:20px">Side</b>${["r", "l"].map((s) => rad("sd", s, (data.sideLabels || { r: "right", l: "left" })[s], s === st.side)).join("")}</div>
  <div class=row><b>Arrange</b>${rad("md", "overlay", "overlay (each trial)", false)}${rad("md", "mean", "mean ± SD over trials", true)}${rad("md", "diff", "difference to", false)}
    <select id=ref>${ITS.map((i) => `<option value="${i.name}">${i.label}</option>`).join("")}</select></div>
  </div>
  </header>
  ${(data.intro || []).length ? `<h2>Intro</h2><div class=intro>${data.intro.map((x) => `<p class=src>${x.path.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</p>${mdHtml(x.md)}`).join("<hr>")}</div>` : ""}
  <h2>${data.single ? "Model" : "Summary per iteration"}</h2><div class=topbox>${data.single ? "" : `<button class=tabtog title="show / hide the summary table">◀ table</button>`}<div id=tabcol><div id=tab></div><div id=notes class=notes>${notesHtml(data.notes)}</div></div>
  <div class=m3l><div class=m3bar><b>3D</b> <select id=m3run title="trial shown in the 3D view" style="max-width:130px"></select> <details id=m3seg class=m3seg><summary>segments</summary><div id=m3segbox></div></details>
      <label style="font-size:12px"><input type=checkbox id=m3grf checked> GRF</label>
      <label style="font-size:12px" title="draw the highlighted models on top of each other instead of side by side"><input type=checkbox id=m3over> overlay</label></div>
    <canvas id=m3c></canvas><div class=m3bar><button id=m3play>▶</button><input type=range id=m3fr min=0 max=100 value=0 style="flex:1"><span id=m3t class=note style="margin:0;width:44px">0 %</span>
      <select id=m3speed title="playback speed (1x = real time)" style="font-size:11px"><option value=1>1x</option><option value=0.5>0.5x</option><option value=0.25>0.25x</option><option value=0.1>0.1x</option></select></div>
    <p class=note style="margin:0 10px 6px">models = the iterations ticked in the table's 3D column (3 at most), in their line colour, thick in the JCF and kinematics plots · drag to rotate · scroll to zoom · hover a plot to move the models</p>
    <div style="position:relative;min-width:0;overflow:hidden"><select id=m3grfmode class=masel style="left:auto;right:6px"><option value=v>vertical GRF</option><option value=b>butterfly</option></select><div class=p id=m3grfplot style="height:175px;border:0;border-top:1px solid var(--soft);border-radius:0"></div></div></div>
  <div class=m3r id=jcfcol>${JOINTS.map((j) => `<div class=p id=jcf_${j}></div>`).join("")}</div></div>
  <style>.m3l{min-width:0;display:flex;flex-direction:column;background:var(--panel);border:1px solid var(--soft);border-radius:6px;min-height:0;height:min(74vh,720px)}
  .m3r{display:flex;flex-direction:column;gap:6px;min-height:0;height:min(74vh,720px)}.m3r .p{flex:1 1 0;min-height:120px;height:auto}
  .m3seg{position:relative;font-size:12px}.m3seg summary{cursor:pointer;border:1px solid var(--line);border-radius:4px;padding:1px 8px;white-space:nowrap;user-select:none}
  .m3seg > div{position:absolute;z-index:8;top:24px;left:0;background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:8px 10px;max-height:340px;overflow:auto;min-width:170px;box-shadow:0 4px 14px rgba(0,0,0,.35)}
  .m3seg label{display:block;font-weight:400}.m3seg .pre{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px}
  .m3bar{display:flex;gap:8px;align-items:center;padding:6px 10px}#m3c{flex:1;width:100%;min-height:0;cursor:grab;touch-action:none}</style>

  <h2>Joint kinematics (inverse kinematics) <span style="font-weight:400;font-size:13px">${KQ.map((q) => `<label><input type=checkbox data-g=kq value=${q} ${KQ_ON.includes(q) ? "checked" : ""}>${q.replace(/_/g, " ")}</label>`).join(" ")}</span></h2>
  <p class=note>deg (pelvis translations in m) · the side's own coordinate (_r / _l) where there is one · marker RMSE = inverse-kinematics error of the markers around the hip / knee / ankle</p>
  <div class=grid id=kin></div>
  <h2>Muscle contributions: joint contact force and joint moments <span style="font-weight:400;font-size:13px">${JOINTS.map((j) => `<label><input type=checkbox data-g=sj value=${j} ${j === "hip" ? "checked" : ""}>${j}</label>`).join(" ")}
    · panels <select id=mcn>${[1, 2, 3, 4, 5].map((n) => `<option>${n}</option>`).join("")}</select></span></h2>
  <p class=note>one panel per iteration (pick it in the panel's dropdown) · left: contributions to the joint contact force (BW; solid = |JCF|, dashed = in vivo) · right: the joint's moments by group (N m/kg; solid = inverse dynamics) · mean over the picked trials · same y range across panels</p>
  <div id=mcbox style="display:grid;gap:6px;padding:0 12px"></div><div class=leg id=jleg></div>
  <style>.mcp{background:var(--panel);border:1px solid var(--soft);border-radius:6px;min-width:0;padding:4px}.mcp > select{width:100%;font-weight:600;margin-bottom:2px}
  .mcrow{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:4px;height:340px;margin-top:4px}.mcrow .p{height:auto;border:0;min-height:0}.mcm{display:flex;flex-direction:column;gap:2px;min-height:0}.mcm .p{flex:1 1 0}</style>
  <h2>Muscle-group contributions at the JCF peak (BW)</h2><p class=note>mean over the picked trials, at the time of each trial's peak JCF</p><div class=grid>${JOINTS.map((j) => `<div class=p id=con_${j}></div>`).join("")}</div>
  <h2>Joint moments (N m/kg): muscles + reserves of the method vs inverse dynamics (solid reference line)</h2><div class=grid>${JOINTS.map((j) => `<div class=p id=mom_${j}></div>`).join("")}</div>
  <h2>Muscle dynamics <span style="font-weight:400;font-size:12px;color:var(--mute)">(per muscle: activation, dotted = EMG envelope · normalised fibre length · fibre velocity · force, thin dotted = the solver's passive force (none for SO) · moment arms about the DoFs it crosses)</span></h2><div class=grid5 id=acts></div>
  <h2>Ligament dynamics <span style="font-weight:400;font-size:12px;color:var(--mute)">(the model's passive Ligaments: total moment about each hip DoF, then per ligament strain = length / resting length − 1 and force; they only pull once strain &gt; 0)</span></h2>
  <div class=grid id=ligmom></div><div id=ligs style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;padding:0 12px;margin-top:6px"></div><div class=grid id=ligdir style="margin-top:6px"></div><style>#ligs .p{height:380px}</style>
  <p class=note style="margin:20px 18px 40px">built by bioscout (plot/session_summary.py + summary_web/sessionhtml.js) · rebuild: <code>bioscout plot session_summary &lt;session&gt;</code></p>`;

  foldable(root);

  root.addEventListener("change", (ev) => {
    const el = ev.target; if (!el || el.tagName !== "INPUT") return;
    if (el.closest(".m3l")) return;                              // the 3D view's own controls redraw only the view
    if (el.dataset.hl) {                                         // table column "3D": up to 3 highlighted iterations (a 4th replaces the oldest)
      M3.hl = M3.hl.filter((n) => n !== el.dataset.hl); if (el.checked) { M3.hl.push(el.dataset.hl); while (M3.hl.length > 3) M3.hl.shift(); }
      try { localStorage.setItem("bioscout.session.m3hl", JSON.stringify(M3.hl)); } catch (e) { /* no storage */ }
      M3.segIt = null; draw(); m3draw(); return; }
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
  const AX = () => (dark ? { font: { color: "#d0d4da", size: 14 }, grid: "#3a3f48", zero: "#6a707a" } : { font: { color: "#222", size: 14 }, grid: "#e5e5e5", zero: "#999" });

  // ---- 3D view: one picked run, follows the shared time cursor ---------------------------------
  const M3 = { run: null, fr: 0, yaw: -0.9, pitch: 0.25, zoom: 1, play: false, speed: 1, hide: new Set(), segIt: null, hl: [], trial: null, runs: [] };
  try { M3.hide = new Set(JSON.parse(localStorage.getItem("bioscout.session.m3hide") || "[]")); } catch (e) { /* no storage */ }
  try { M3.hl = JSON.parse(localStorage.getItem("bioscout.session.m3hl") || "[]").filter((n) => typeof n === "string").slice(0, 3); } catch (e) { /* no storage */ }
  /** any CSS colour -> [r, g, b] (the iterations' colours are names like "navy" or hex) */
  const RGB = {}, rgbOf = (col) => { if (!RGB[col]) { const x = document.createElement("canvas").getContext("2d"); x.fillStyle = "#888"; x.fillStyle = col || "#888"; const h = x.fillStyle;
    RGB[col] = /^#[0-9a-f]{6}$/i.test(h) ? [1, 3, 5].map((k) => parseInt(h.slice(k, k + 2), 16)) : [136, 136, 136]; } return RGB[col]; };
  /** lighten a colour towards bone white so the shading still reads on dark colours (navy, purple) */
  /** a colour with transparency, for any CSS colour (session.yaml colours are often names: "firebrick" + "33" was no colour at all) */
  const alphaCol = (col, a) => `rgba(${rgbOf(col).join(",")},${a})`;
  const boneTint = (col) => rgbOf(col).map((v) => Math.round(v * 0.72 + 255 * 0.28));
  // "segments": tick boxes per body group (legs, pelvis, torso, head, arms) and per bone of the picked run's model;
  // what is hidden is kept across runs and visits. The head is the skull / jaw meshes of the torso body (key "<body>|head").
  const HEAD = /skull|jaw|cranium|head|mandible/i;
  const GROUPS3 = [["right leg", /^(femur|patella|tibia|fibula|talus|calcn|toes)_r/], ["left leg", /^(femur|patella|tibia|fibula|talus|calcn|toes)_l/],
    ["pelvis", /^(pelvis|sacrum)/], ["head", /\|head$/], ["right arm", /^(humerus|ulna|radius|hand|scapula|clavicle|clavphant|humphant).*_r$/],
    ["left arm", /^(humerus|ulna|radius|hand|scapula|clavicle|clavphant|humphant).*_l$/], ["torso", /./]];
  const groupOf3 = (k) => GROUPS3.find(([, re]) => re.test(k))[0];
  /** the model's hideable items: each body, with the head split off the body that carries the skull */
  function m3items(M) {
    const out = [];
    for (const b of Object.keys(M)) { const m = M[b]; if (!m || !m.v || !m.v.length) continue;
      const hp = (m.p || []).filter(([n]) => HEAD.test(n));
      if (hp.length && hp.length < (m.p || []).length) { out.push(b, b + "|head"); } else out.push(hp.length ? b + "|head" : b); }
    return out;
  }
  const saveHide = () => { try { localStorage.setItem("bioscout.session.m3hide", JSON.stringify([...M3.hide])); } catch (e) { /* no storage */ } };
  function m3segs() {
    const box = root.querySelector("#m3segbox"), r = M3.run && E[M3.run.i], M = r && MESH[r.it]; if (!box) return;
    root.querySelector("#m3seg").style.display = M ? "" : "none";
    if (!M || M3.segIt === r.it) return;
    M3.segIt = r.it;
    const items = m3items(M), groups = GROUPS3.map(([g]) => g).filter((g) => items.some((k) => groupOf3(k) === g));
    const paint = () => { box.innerHTML = `<div class=pre><button class=tiny data-pre=all>all</button><button class=tiny data-pre=none>none</button></div>`
      + groups.map((g) => { const ks = items.filter((k) => groupOf3(k) === g), n = ks.filter((k) => !M3.hide.has(k)).length;
          return `<label><input type=checkbox data-grp="${g}" ${n === ks.length ? "checked" : ""}> <b>${g}</b>${n && n < ks.length ? " (part)" : ""}</label>`; }).join("")
      + "<hr style='border:0;border-top:1px solid var(--line);margin:5px 0'>"
      + items.map((k) => `<label><input type=checkbox data-b="${k}" ${M3.hide.has(k) ? "" : "checked"}> ${k.endsWith("|head") ? "head (" + k.slice(0, -5) + ")" : k}</label>`).join(""); };
    const done = () => { saveHide(); paint(); m3draw(); };
    box.onchange = (ev) => { const d = ev.target.dataset, set = (k, on) => { if (on) M3.hide.delete(k); else M3.hide.add(k); };
      if (d.b) set(d.b, ev.target.checked); else if (d.grp) items.filter((k) => groupOf3(k) === d.grp).forEach((k) => set(k, ev.target.checked)); else return; done(); };
    box.onclick = (ev) => { const k = ev.target.dataset.pre; if (!k) return; for (const x of items) { if (k === "all") M3.hide.delete(x); else M3.hide.add(x); } done(); };
    paint();
  }
  /** the picked model's meshes without the hidden items (a body's head / rest are cut out of its triangle list) */
  const MCUT = new Map();
  function m3mesh(it) {
    const M = MESH[it]; if (!M || !M3.hide.size) return M;
    const out = {};
    for (const [b, m] of Object.entries(M)) {
      const hb = M3.hide.has(b), hh = M3.hide.has(b + "|head"), P = m.p || [], isHead = P.map(([n]) => HEAD.test(n)), any = isHead.some(Boolean), all = any && isHead.every(Boolean);
      if (!any) { if (!hb) out[b] = m; continue; }
      if (all) { if (!hh) out[b] = m; continue; }
      if (!hb && !hh) { out[b] = m; continue; }
      if (hb && hh) continue;
      const key = `${it}|${b}|${hb ? 1 : 0}`;
      if (!MCUT.has(key)) { const f = [];
        P.forEach(([, f0], k) => { const f1 = k + 1 < P.length ? P[k + 1][1] : m.f.length / 3; if (isHead[k] ? !hh : !hb) for (let j = 3 * f0; j < 3 * f1; j++) f.push(m.f[j]); });
        MCUT.set(key, { v: m.v, f }); }
      out[b] = MCUT.get(key);
    }
    return out;
  }
  const RUNS = E.map((e, i) => ({ i, e })).filter((x) => x.e.B);
  function m3draw() {
    const c = root.querySelector("#m3c"); if (!c) return;
    const rs = M3.runs.map((x) => E[x.i]), r = rs[0];
    if (!r) { const g = c.getContext("2d"); g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, c.width, c.height); g.fillStyle = AX().font.color || "#999"; g.font = "13px system-ui";
      const k = devicePixelRatio || 1; g.scale(k, k);
      g.fillText(RUNS.length ? "tick up to 3 iterations in the table's 3D column" : "no body positions in these runs (written by IK: rerun exbiomec)", 14, 24); return; }
    m3segs();
    const over = (root.querySelector("#m3over") || {}).checked, showG = (root.querySelector("#m3grf") || {}).checked;
    const sec = Number.isFinite(r.dur) ? ` · ${(M3.fr / 100 * r.dur).toFixed(2)} s` : "";
    draw3dMulti(c, rs.map((e, k) => { const mesh = m3mesh(e.it); return { B: e.B, Q: e.Q, meshes: mesh, bonesOnly: !!(mesh && M3.hide.size),   // all hidden = empty, not a stick figure
        color: COL[e.it], tint: boneTint(COL[e.it]), grf: showG ? e.G : null, mass: e.mass, dz: over ? 0 : (k - (rs.length - 1) / 2) * 0.75,
        label: `${LAB[e.it]} · ${e.trial}` + (k === rs.length - 1 ? ` · ${M3.fr} %${sec}` : "") }; }),
      M3.fr, { yaw: M3.yaw, pitch: M3.pitch, zoom: M3.zoom, fg: AX().font.color, grid: AX().grid });
    if (((root.querySelector("#m3grfmode") || {}).value || "v") === "b" && M3._bfr !== M3.fr) { M3._bfr = M3.fr; grfPlot(true); }   // butterfly: the current-frame arrow
    const s = root.querySelector("#m3fr"), tt = root.querySelector("#m3t"); if (s) s.value = M3.fr; if (tt) tt.textContent = Number.isFinite(r.dur) ? (M3.fr / 100 * r.dur).toFixed(2) + " s" : M3.fr + " %";
  }
  /** the dropdown lists the TICKED iterations x trials only (those with body positions); keeps the pick while it stays ticked */
  /** under the 3D view: the picked run's ground reaction force -- vertical force per plate, or the butterfly
   *  (sagittal force vectors drawn from the centre of pressure, every 2 % of the window) */
  function grfPlot(frameOnly) {
    const el = root.querySelector("#m3grfplot"); if (!el) return;
    const mode = (root.querySelector("#m3grfmode") || {}).value || "v", small = { margin: { l: 48, r: 8, t: 26, b: 36 } }, DASH = ["solid", "dot", "dash", "dashdot"];
    // one set of curves per highlighted run, in the iteration's colour (plates = line styles); same trial = same GRF, so later ones hide earlier ones
    const sets = M3.runs.map((x) => E[x.i]).filter((e) => e.G && e.G.length).map((e) => ({ e, col: COL[e.it], bwN: (e.mass || 75) * 9.81 }));
    if (mode === "b") {
      const K = 0.3, tr = sets.flatMap(({ e, col, bwN }) => e.G.map((pl, k) => { const x = [], y = [];
        for (let i = 0; i <= 100; i += 2) { const fy = pl.F[1][i]; if (!(fy > 20)) continue; x.push(pl.P[0][i], pl.P[0][i] + pl.F[0][i] / bwN * K, null); y.push(0, fy / bwN, null); }
        return { x, y, mode: "lines", line: { color: col, width: 1.2, dash: DASH[k % 4] }, opacity: 0.55, name: `${LAB[e.it]} plate ${k + 1}`, hoverinfo: "skip" }; }));
      // the current frame (3D view / time cursor): thick arrow per loaded plate
      const i = Math.max(0, Math.min(100, M3.fr | 0));
      for (const { e, col, bwN } of sets) for (const pl of e.G) { const fy = pl.F[1][i]; if (!(fy > 20)) continue;
        const x0 = pl.P[0][i], x1 = x0 + pl.F[0][i] / bwN * K, y1 = fy / bwN;
        tr.push({ x: [x0, x1], y: [0, y1], mode: "lines+markers", line: { color: col, width: 5 }, marker: { size: [0, 9], color: col, symbol: "circle" },
                  name: `${LAB[e.it]} · ${i} %`, hoverinfo: "skip" }); }
      P("m3grfplot", tr, { ...lay("GRF butterfly (sagittal)", "BW"), ...small, hovermode: false,
        xaxis: { title: { text: "centre of pressure, anterior (m) + horizontal force (0.3 m per BW)", font: { size: 10 } }, gridcolor: AX().grid, zerolinecolor: AX().zero } });
    } else {
      P("m3grfplot", sets.flatMap(({ e, col, bwN }) => e.G.map((pl, k) => ({ x: PCT, y: pl.F[1].map((v) => (v == null ? null : v / bwN)), mode: "lines", line: { color: col, width: 2, dash: DASH[k % 4] }, name: `${LAB[e.it]} · ${e.trial} · plate ${k + 1}` }))),
        { ...lay(sets.length ? "vertical GRF" : "no GRF for the highlighted runs", "BW"), ...small });
    }
    if (!frameOnly) setTimeout(() => { if (el.classList.contains("js-plotly-plot")) { try { (el.offsetParent && Promise.resolve(Plotly.Plots.resize(el)).catch(() => {})); } catch (e) { /* gone */ } } }, 80);   // fit the column once it is laid out
  }
  /** the highlighted iterations (table column "3D", 3 at most) -> the runs shown: each one's run of the picked trial */
  function m3runs() {
    const sel = root.querySelector("#m3run"); if (!sel) return;
    const ok = RUNS.filter((x) => st.its.has(x.e.it) && st.trials.has(x.e.trial));
    const trials = [...new Set(ok.map((x) => x.e.trial))].sort();
    if (!trials.includes(M3.trial)) M3.trial = trials[0] || null;
    sel.innerHTML = trials.map((t) => `<option ${t === M3.trial ? "selected" : ""}>${t}</option>`).join(""); sel.style.display = trials.length > 1 ? "" : "none";
    M3.hl = M3.hl.filter((n) => ok.some((x) => x.e.it === n));
    if (!M3.hl.length && ok.length) M3.hl = [(ok.find((x) => x.e.trial === M3.trial) || ok[0]).e.it];      // nothing picked yet: the first ticked iteration
    M3.runs = M3.hl.map((n) => ok.find((x) => x.e.it === n && x.e.trial === M3.trial) || ok.find((x) => x.e.it === n)).filter(Boolean);
    M3.run = M3.runs[0] || null;
  }
  function m3init() {
    const sel = root.querySelector("#m3run"), c = root.querySelector("#m3c"), fr = root.querySelector("#m3fr"); if (!sel) return;
    m3runs();
    sel.onchange = () => { M3.trial = sel.value; m3runs(); m3draw(); draw(); };
    const ov = root.querySelector("#m3over"); if (ov) ov.onchange = m3draw;
    const gm = root.querySelector("#m3grfmode"); if (gm) gm.onchange = grfPlot;
    // the GRF plot and the JCF column are drawn before the three-column layout has its final widths: refit them whenever their box changes
    if (window.ResizeObserver) { const ro = new ResizeObserver((es) => es.forEach((e) => { if (e.target.classList.contains("js-plotly-plot")) { try { (e.target.offsetParent && Promise.resolve(Plotly.Plots.resize(e.target)).catch(() => {})); } catch (err) { /* not drawn yet */ } } }));
      root.querySelectorAll("#m3grfplot, #jcfcol .p").forEach((el) => ro.observe(el)); }
    fr.oninput = () => { M3.fr = +fr.value; m3draw(); cursorAt(M3.fr, null); };
    root.querySelector("#m3play").onclick = (ev) => { M3.play = !M3.play; ev.target.textContent = M3.play ? "⏸" : "▶";
      // real time: one pass over the window takes the picked run's own duration (x the speed in the box)
      let t0 = performance.now() - M3.fr / 100 * ((M3.run && E[M3.run.i].dur) || 4) * 1000 / M3.speed;
      const step = (now) => { if (!M3.play) return; const dur = ((M3.run && E[M3.run.i].dur) || 4) * 1000 / M3.speed;
        let u = (now - t0) / dur; if (u >= 1) { t0 = now; u = 0; }
        const fr = Math.round(u * 100); if (fr !== M3.fr) { M3.fr = fr; m3draw(); cursorAt(M3.fr, null); }
        requestAnimationFrame(step); };
      requestAnimationFrame(step); };
    const sp = root.querySelector("#m3speed"); if (sp) sp.onchange = () => { M3.speed = +sp.value || 1; M3.play = false; root.querySelector("#m3play").textContent = "▶"; };
    const gv = root.querySelector("#m3grf"); if (gv) gv.onchange = m3draw;
    let drag = null;
    c.addEventListener("pointerdown", (e) => { if (e.button !== 0) return; drag = [e.clientX, e.clientY]; c.setPointerCapture(e.pointerId); });   // left button only: right-click stays the browser's menu
    c.addEventListener("pointermove", (e) => { if (!drag) return; M3.yaw += (e.clientX - drag[0]) * 0.01; M3.pitch = Math.max(-1.5, Math.min(1.5, M3.pitch + (e.clientY - drag[1]) * 0.01)); drag = [e.clientX, e.clientY]; m3draw(); });
    c.addEventListener("pointerup", () => { drag = null; });
    c.addEventListener("wheel", (e) => { e.preventDefault(); M3.zoom = Math.max(0.3, Math.min(6, M3.zoom * (e.deltaY < 0 ? 1.1 : 1 / 1.1))); m3draw(); }, { passive: false });
    addEventListener("resize", m3draw);
  }

  // ---- drawing ----------------------------------------------------------------------------------
  const picked = (it) => E.filter((e) => e.it === it && st.trials.has(e.trial));
  // hover box: full trace names (no 15-character cut), readable in light and dark mode (2026-11-26)
  const HL = { namelength: -1, bgcolor: "rgba(20,20,24,0.97)", bordercolor: "#888", align: "left", font: { color: "#fff", size: 13, family: "system-ui, Segoe UI, sans-serif" } };
  const lay = (title, ytitle, extra = {}) => ({ title: { text: title, font: { size: 16 } }, margin: { l: 56, r: 8, t: 34, b: 40 }, font: AX().font,
    xaxis: { title: { text: "% of trial window", font: { size: 13 } }, range: [0, 100], gridcolor: AX().grid, zerolinecolor: AX().zero },
    yaxis: { title: { text: ytitle, font: { size: 13 } }, zeroline: true, gridcolor: AX().grid, zerolinecolor: AX().zero },
    showlegend: false, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", hovermode: "x unified", hoverlabel: HL, ...extra });
  // Only plots near the screen are drawn at once; the rest wait until they scroll into view (2026-11-26: a
  // tick redrew ~60 plots). A later draw replaces a still-pending one.
  const PEND = new Map(), CFG = { responsive: true, displaylogo: false };
  const IO = new IntersectionObserver((es) => es.forEach((e) => {
    if (!e.isIntersecting) return; const id = e.target.id, a = PEND.get(id);
    if (a) { PEND.delete(id); IO.unobserve(e.target); Plotly.react(id, a[0], a[1], CFG).then(() => hookCursor(e.target)); } }), { rootMargin: "400px 0px" });
  const P = (id, tr, l) => {
    const el = document.getElementById(id); if (!el) return;
    const r = el.getBoundingClientRect(), near = r.bottom > -400 && r.top < innerHeight + 400 && r.width > 0;
    if (near) { PEND.delete(id); Plotly.react(id, tr, l, CFG).then(() => hookCursor(el)); } else { PEND.set(id, [tr, l]); IO.observe(el); } };
  // shared time cursor: hovering one "% of trial window" plot draws a dashed line at that x on every other one
  function hookCursor(gd) {
    if (!gd || gd._bsCur || !gd.on) return; gd._bsCur = true;
    gd.on("plotly_hover", (ev) => { const x = ev && ev.points && ev.points[0] && ev.points[0].x; if (Number.isFinite(x)) { cursorAt(x, gd); M3.fr = Math.max(0, Math.min(100, Math.round(x))); m3draw(); } });
    gd.on("plotly_unhover", () => cursorAt(null));
  }
  function cursorAt(x, src) {
    root.querySelectorAll(".js-plotly-plot").forEach((gd) => {
      let c = gd.querySelector(":scope > .curs");
      const fl = gd._fullLayout, xa = fl && fl.xaxis;
      const ok = x !== null && gd !== src && xa && xa.range && /% of trial/.test((xa.title && xa.title.text) || "") && x >= xa.range[0] && x <= xa.range[1];
      if (!ok) { if (c) c.style.display = "none"; return; }
      if (!c) { c = document.createElement("div"); c.className = "curs"; gd.appendChild(c); }
      const s = fl._size;
      Object.assign(c.style, { display: "block", left: (s.l + xa.l2p(x)) + "px", top: s.t + "px", height: s.h + "px" });
    });
  }
  /** traces for one quantity: get(entry) -> 101-array or null */
  function curves(get) {
    // highlighted iterations (the 3D column) are drawn thick -- their OWN lines, no extra "(3D)" trace
    const W = (it, w) => (!data.noThick && M3.hl.includes(it) ? w * 2.5 : w);
    const tr = [], its = ITS.filter((i) => st.its.has(i.name)).map((i) => i.name);
    const sets = Object.fromEntries(its.map((it) => [it, picked(it).map((e) => ({ e, y: get(e) })).filter((x) => x.y)]));
    if (st.mode === "overlay") {
      for (const it of its) sets[it].forEach(({ e, y }) => tr.push({ x: PCT, y, mode: "lines", line: { color: COL[it], width: W(it, 1.6), dash: DASH[TRIALS.indexOf(e.trial) % DASH.length] }, name: `${LAB[it]} · ${e.trial}` }));
      return tr;
    }
    const M = Object.fromEntries(its.filter((it) => sets[it].length).map((it) => { const ys = sets[it].map((x) => x.y), m = mean(ys); return [it, { m, s: sd(ys, m), n: ys.length }]; }));
    if (st.mode === "diff") {
      const ref = st.ref in M ? M[st.ref].m : (() => { const s = picked(st.ref).map(get).filter(Boolean); return s.length ? mean(s) : null; })();
      if (!ref) return tr;
      for (const [it, v] of Object.entries(M)) if (it !== st.ref) tr.push({ x: PCT, y: v.m.map((y, i) => (y == null || ref[i] == null ? null : y - ref[i])), mode: "lines", line: { color: COL[it], width: W(it, 2) }, name: `${LAB[it]} − ${LAB[st.ref]}` });
      return tr;
    }
    for (const [it, v] of Object.entries(M)) {
      if (v.n > 1) tr.push({ x: [...PCT, ...PCT.slice().reverse()], y: [...v.m.map((y, i) => y + v.s[i]), ...v.m.map((y, i) => y - v.s[i]).reverse()],
        fill: "toself", fillcolor: alphaCol(COL[it], 0.20), line: { width: 0 }, hoverinfo: "skip", showlegend: false });
      tr.push({ x: PCT, y: v.m, mode: "lines", line: { color: COL[it], width: W(it, 2) }, name: `${LAB[it]} (n=${v.n})` });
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
    // SO actuator sets: each distinct set gets a letter (a, b, c ...), spelled out under the table
    const SETS = [...new Set(ITS.map((it) => it.actuators || "–"))], letter = (k) => (k < 26 ? String.fromCharCode(97 + k) : "a" + String.fromCharCode(97 + k - 26));
    const score = {};                                   // iteration -> mean RMSE vs in vivo per joint (for the row colours)
    const rows = ITS.map((it) => {
      const on = st.its.has(it.name);
      const _r = [].concat(data.running || []).find((r) => r && r.it === it.name);   // live page: the iterations bioscout is running now
      const live = _r ? `<span class=rundot title="running now: ${String(_r.trial || "")} ${String(_r.step || "").replace(/"/g, "&quot;")}"></span>` : "";   // the live page: the iteration bioscout is running
      const tick = `${live}<label><input type=checkbox data-g=it value="${it.name}" ${on ? "checked" : ""}><span class=sw style="background:${it.color}"></span>${it.label}</label>`;
      const act = `<td class=act title="${String(it.actuators || "").replace(/"/g, "&quot;")}">${letter(SETS.indexOf(it.actuators || "–"))}</td>`;
      // the iteration's trial pages (3_iterations/<iteration>/<trial>/summary.html, next to this file)
      const lnk = data.noLinks ? "<td></td>" : `<td class=lnk>${TRIALS.filter((t) => E.some((e) => e.it === it.name && e.trial === t)).map((t) => `<a href="3_iterations/${encodeURIComponent(it.name)}/${encodeURIComponent(t)}/summary.html" target=_blank title="${t}: trial summary">${t.replace(/^.*?_?(\d+)$/, "$1")}↗</a>`).join("")}</td>`;
      const can3 = on && RUNS.some((x) => x.e.it === it.name && st.trials.has(x.e.trial));
      const hl = `<td style="text-align:center" title="${can3 ? "show this iteration's model in the 3D view (3 at most) and draw its lines thick" : on ? "no body positions for this iteration (rerun exbiomec)" : ""}"><input type=checkbox data-hl="${it.name}" ${M3.hl.includes(it.name) ? "checked" : ""} ${can3 ? "" : "disabled"}></td>`;
      if (!on) return `<tr class=off><td>${tick}</td>${hl}${lnk}${act}<td></td>${JOINTS.map(() => "<td></td><td></td><td></td>").join("")}${"<td></td>".repeat(2 * JOINTS.length + 2)}</tr>`;
      const es = picked(it.name), cells = [], fits = es.map((e) => runFit(e.R, st.method, st.side));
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
        const f = rm.filter(Number.isFinite); if (f.length) (score[it.name] = score[it.name] || {})[j] = f.reduce((a, b) => a + b, 0) / f.length;
      }
      // muscles (no reserves) vs inverse dynamics per joint, activation vs EMG: mean over the picked trials
      for (const j of JOINTS) cells.push(msd(fits.map((f) => f.mom[j] && f.mom[j].rmse)), msd(fits.map((f) => f.mom[j] && f.mom[j].r2)));
      cells.push(msd(fits.map((f) => f.emg && f.emg.rmse)), msd(fits.map((f) => f.emg && f.emg.r2)));
      return `<tr data-it="${it.name}"><td>${tick}</td>${hl}${lnk}${act}<td>${es.length}</td>${cells.map((c, k) => `<td${k === 3 * JOINTS.length ? ' class=gsep' : ""}${k === 5 * JOINTS.length ? ' class=gsep' : ""}>${c}</td>`).join("")}</tr>`;
    });
    // row colours: RMSE vs in vivo at the instrumented joint (else the first joint that has one) -- strongest green =
    // best, strongest red = worst, fading to no colour half-way between them
    const jc = [String(data.joint || "").toLowerCase(), ...JOINTS].find((j) => Object.values(score).some((v) => Number.isFinite(v[j])));
    const vals = jc ? Object.values(score).map((v) => v[jc]).filter(Number.isFinite) : [], lo = Math.min(...vals), hi = Math.max(...vals);
    const tint = (name) => { const v = jc && score[name] && score[name][jc]; if (!Number.isFinite(v) || !(hi > lo)) return "";
      const x = (v - lo) / (hi - lo), a = (Math.abs(x - 0.5) * 2 * 0.5).toFixed(3); return x < 0.5 ? `rgba(44,160,44,${a})` : `rgba(214,39,40,${a})`; };
    const ivRow = JOINTS.map((j) => { const v = []; const seen = new Set();
      for (const e of E) if (st.trials.has(e.trial) && !seen.has(e.trial) && ivOK(e) && e.R.invivo[j]) { seen.add(e.trial); v.push(peak(e.R.invivo[j])); }
      return `<td>${msd(v)}</td><td></td><td></td>`; }).join("");
    root.querySelector("#tab").innerHTML = `<div class=tabscroll><table><tr><th rowspan=2>iteration (${st.method.toUpperCase()}, ${st.side}) <button class=tiny data-all=it>all</button><button class=tiny data-none=it>none</button></th><th rowspan=2 title="highlight: up to 3 iterations shown in the 3D view, thick in the plots">3D</th><th rowspan=2>trial pages</th><th rowspan=2 title="SO actuator set: the letters are spelled out under the table">act.</th><th rowspan=2>n</th>${JOINTS.map((j) => `<th colspan=3>${j}</th>`).join("")}${JOINTS.map((j, k) => `<th colspan=2 ${k ? "" : "class=gsep "}title="the muscles' moment (the method's groups without the reserve actuators, ligaments included) vs inverse dynamics, N m/kg: what the reserves had to make up">${j} moment</th>`).join("")}<th colspan=2 class=gsep title="activation vs the EMG envelope (0-1), mean over the muscles with an EMG channel">EMG</th></tr>
      <tr>${JOINTS.map(() => "<th title='peak joint contact force (BW)'>peak</th><th title='RMSE vs in vivo (BW)'>RMSE</th><th title='r² vs in vivo'>r²</th>").join("")}${JOINTS.map((j, k) => `<th ${k ? "" : "class=gsep "}title='RMSE muscles vs ID (N m/kg)'>RMSE</th><th title='r² muscles vs ID'>r²</th>`).join("")}<th class=gsep title='RMSE activation vs EMG'>RMSE</th><th title='r² activation vs EMG'>r²</th></tr>${rows.map((r) => r.replace(/^<tr data-it="([^"]*)">/, (m, n) => { const c = tint(n); return c ? `<tr style="background:${c}">` : "<tr>"; })).join("")}
      <tr><td><i>in vivo</i></td><td></td><td></td><td></td><td></td>${ivRow}${"<td></td>".repeat(2 * JOINTS.length + 2)}</tr></table></div>
      <div class=actsets>${jc && hi > lo ? `<p><b>row colour</b> = ${jc} RMSE vs in vivo over the ticked iterations: <span style="background:rgba(44,160,44,.5)">&nbsp;best&nbsp;</span> → no colour → <span style="background:rgba(214,39,40,.5)">&nbsp;worst&nbsp;</span></p>` : ""}
      <p><b>SO actuator sets</b></p>${SETS.map((x, k) => `<p><b>${letter(k)}</b> = ${x} <span style="opacity:.6">(${ITS.filter((it) => (it.actuators || "–") === x).length})</span></p>`).join("")}</div>`;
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
  /** "Muscle contributions": up to 5 panels, one iteration each (dropdown); per ticked joint the stacked contributions
   *  to the joint contact force (left) and, in the same height, the stacked moments of that joint's DoFs (right) */
  const JDOF = { hip: ["hip_flexion", "hip_adduction", "hip_rotation"], knee: ["knee_angle"], ankle: ["ankle_angle", "subtalar_angle"] };
  function contribPanels() {
    const box = root.querySelector("#mcbox"), nsel = root.querySelector("#mcn"); if (!box) return;
    const ticked = ITS.filter((i) => st.its.has(i.name)), js = JOINTS.filter((j) => st.sj.has(j));
    if (!st.mcN) st.mcN = Math.min(5, Math.max(1, ticked.length));
    nsel.value = st.mcN; nsel.onchange = () => { st.mcN = +nsel.value; contribPanels(); };
    // each panel keeps its iteration; an empty panel takes the next ticked iteration not shown yet
    st.mcIts = (st.mcIts || []).slice(0, st.mcN).map((n) => (ITS.some((i) => i.name === n) ? n : null));
    for (let k = 0; k < st.mcN; k++) if (!st.mcIts[k]) st.mcIts[k] = (ticked.find((i) => !st.mcIts.includes(i.name)) || ticked[k % Math.max(1, ticked.length)] || ITS[0] || {}).name;
    const its = st.mcIts.map((n) => ITS.find((i) => i.name === n)).filter(Boolean);
    box.style.gridTemplateColumns = `repeat(${Math.max(1, its.length)},minmax(0,1fr))`;
    box.innerHTML = its.map((it, k) => `<div class=mcp><select data-mc=${k} style="color:${it.color}">${ITS.map((i) => `<option value="${i.name}" ${i.name === it.name ? "selected" : ""}>${i.label}${st.its.has(i.name) ? "" : " (not ticked)"}</option>`).join("")}</select>`
      + (js.map((j) => `<div class=mcrow><div class=p id="mcj_${k}_${j}"></div><div class=mcm>${JDOF[j].map((d) => `<div class=p id="mcm_${k}_${d}"></div>`).join("")}</div></div>`).join("") || "<p class=note>tick a joint</p>") + "</div>").join("");
    box.querySelectorAll("select[data-mc]").forEach((sel) => { sel.onchange = () => { st.mcIts[+sel.dataset.mc] = sel.value; contribPanels(); }; });
    const used = new Set(); let hasIv = false;
    const runs = (it) => E.filter((e) => e.it === it.name && st.trials.has(e.trial));          // the panel's iteration, ticked or not
    const Mo = (e, d) => { const v = (e.R.sides[st.side] || {}).moms; return v && v[d]; };
    const small = (t, y, last) => ({ ...lay(t, y), margin: { l: 40, r: 4, t: 24, b: last ? 34 : 14 }, font: { ...AX().font, size: 12 }, title: { text: t, font: { size: 13 } }, hovermode: "x unified", hoverlabel: HL, showlegend: false,
      xaxis: { title: { text: last ? "% of trial window" : "", font: { size: 11 } }, range: [0, 100], gridcolor: AX().grid, zerolinecolor: AX().zero, showticklabels: !!last } });
    for (const j of js) {
      let ymax = 0;
      const per = its.map((it) => {
        const es = runs(it).filter((e) => J(e, j) && J(e, j).m[st.method]);
        const G = meanGroups(es, (e) => { const g = { ...J(e, j).m[st.method].groups }; delete g.total; delete g.baseline; return g; });
        const tot = es.map((e) => J(e, j).m[st.method].jcf).filter(Boolean), iv = es.filter(ivOK).map((e) => e.R.invivo[j]).filter(Boolean);
        const tr = stackTraces(G, {}, used);
        if (tot.length) { const m = mean(tot); ymax = Math.max(ymax, ...m.filter(Number.isFinite)); tr.push(hoverLine(m, "|JCF|", "BW", G)); }
        if (iv.length) { hasIv = true; const m = mean(iv); ymax = Math.max(ymax, ...m.filter(Number.isFinite));
          tr.push({ x: PCT, y: m, mode: "lines", line: { color: INK(), width: 2, dash: "dash" }, name: "in vivo", hovertemplate: "in vivo %{y:.2f} BW<extra></extra>" }); }
        return [tr, es.length];
      });
      per.forEach(([tr, n], k) => P(`mcj_${k}_${j}`, tr, { ...small(`${j} JCF (BW) · n=${n}`, "", true), yaxis: { range: [-0.5, ymax * 1.08 || 1], gridcolor: AX().grid, zerolinecolor: AX().zero } }));
      JDOF[j].forEach((d, di) => {
        let lo = 0, hi = 0;
        const perM = its.map((it) => {
          const es = runs(it).filter((e) => Mo(e, d) && Mo(e, d).m[st.method]);
          const G = meanGroups(es, (e) => Mo(e, d).m[st.method]), tr = stackTraces(G, {}, used);
          for (const x of tr) for (const v of x.y) if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
          const id = es.map((e) => Mo(e, d).id).filter(Boolean);
          if (id.length) { const m = mean(id); m.forEach((v) => { if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); } });
            tr.push({ ...hoverLine(m, "inverse dynamics", "N m/kg", G), line: { color: INK(), width: 1.8 } }); }
          return tr;
        });
        const pad = 0.05 * (hi - lo || 1), last = di === JDOF[j].length - 1;
        perM.forEach((tr, k) => P(`mcm_${k}_${d}`, tr, { ...small(`${d.replace("_angle", "").replace("_", " ")} moment (N m/kg)`, "", last), yaxis: { range: [lo - pad, hi + pad], gridcolor: AX().grid, zerolinecolor: AX().zero } }));
      });
    }
    legend("jleg", used, [["|JCF| / inverse dynamics", ""], ...(hasIv ? [["in vivo (implant)", "d"]] : [])]);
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
          tr.push({ x: PCT, y, mode: "lines", line: { color: it.color || COL[it.name] || LC[d % LC.length], width: 2, dash: LIG_DASH[k % LIG_DASH.length] }, name: `${n} · ${it.label}`, legendgroup: it.name, showlegend: false });
        });
      });
      return tr;
    };
    // the legend: ligament names as line styles, iterations as colours -- two groups, no repeated names
    const legendKey = () => [
      ...names.map((n, k) => ({ x: [null], y: [null], mode: "lines", line: { color: "#999", width: 2, dash: LIG_DASH[k % LIG_DASH.length] },
                                name: n.replace(/_[rl]$/, ""), legendgroup: "lig", legendgrouptitle: { text: "ligament" }, showlegend: true })),
      ...its.map((it, d) => ({ x: [null], y: [null], mode: "lines", line: { color: it.color || COL[it.name] || LC[d % LC.length], width: 3 },
                               name: it.label, legendgroup: "it", legendgrouptitle: { text: "iteration" }, showlegend: true }))];
    // colour = iteration (as every plot above), line style = ligament
    const LIG_DASH = ["solid", "dash", "dot", "dashdot", "longdash", "longdashdot"], LIG_GLYPH = ["───", "– – –", "·····", "–·–·", "—— ——", "——·"];
    const lk = names.length ? ` <span style="font-size:10px">(colour = iteration · line style = ligament: ${names.map((n, k) => `${n.replace(/_[rl]$/, "")} ${LIG_GLYPH[k % LIG_GLYPH.length]}`).join(", ")})</span>` : "";
    if (names.length) {
      P("ligF", [...lines("force"), ...legendKey()], { ...lay("ligament force", "N"), hovermode: "closest", hoverlabel: HL,
        legend: { font: { size: 10 }, orientation: "h", y: -0.25, groupclick: "toggleitem" }, showlegend: true, margin: { l: 50, r: 8, t: 40, b: 90 } });
      P("ligS", lines("strain"), { ...lay("ligament strain", "% of resting length"), hovermode: "closest", hoverlabel: HL, showlegend: false, margin: { l: 50, r: 8, t: 40, b: 70 },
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
      const _tr = curves((e) => (e.R.kin || {})[key(e)]);
      P(`kin_${q}`, _tr, lay(`${nm}${dt}` + (rm.length ? `<br><span style="font-size:11px">marker RMSE (mm): ${rm.join(" · ")}</span>` : ""),
        /^pelvis_t[xyz]$/.test(q) ? "m" : "deg", { margin: { l: 50, r: 8, t: rm.length ? 48 : 30, b: 34 } }));
    }
  }

  let _drawQ = 0;
  function draw() { if (!_drawQ) _drawQ = requestAnimationFrame(() => { _drawQ = 0; drawNow(); }); }
  function drawNow() {
    saveState();
    m3runs();
    m3draw();
    grfPlot();
    table();
    contribPanels();
    const dt = st.mode === "diff" ? ` (− ${LAB[st.ref]})` : "";
    for (const j of JOINTS) {
      P(`jcf_${j}`, [...curves((e) => J(e, j) && J(e, j).m[st.method] && J(e, j).m[st.method].jcf),
...black((e) => (ivOK(e) ? e.R.invivo[j] : null), "dash", "in vivo")], lay(`${j}${dt}`, "BW"));
      contrib(j);
      P(`mom_${j}`, [...curves((e) => J(e, j) && J(e, j).m[st.method] && J(e, j).m[st.method].mom), ...black((e) => J(e, j) && J(e, j).id, "solid", "ID")], lay(`${COORD[j]}_${st.side}${dt}`, "N m/kg"));
    }
    kinSection(dt);
    setTimeout(() => root.querySelectorAll("#jcfcol .js-plotly-plot, #m3grfplot.js-plotly-plot").forEach((gd) => { try { (gd.offsetParent && Promise.resolve(Plotly.Plots.resize(gd)).catch(() => {})); } catch (e) {} }), 0);
    m3draw();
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
      return `<span class=emgq style="background:${QC[worst]}" title="EMG quality (2_experimental/emg_quality.csv), worst of the picked trials"><i></i>EMG ${txt}</span>`;
    };
    for (const m of list) {
      P(`dyn_act_${m}`, [...curves((e) => MU(e, m) && MU(e, m).act[st.method]), ...black((e) => MU(e, m) && MU(e, m).emg, "dot", "EMG")],
        { ...lay(`${m} · activation`, "0–1"), yaxis: { gridcolor: AX().grid, zerolinecolor: AX().zero, ...(st.mode === "diff" ? {} : { range: [0, 1.05] }) } });
      { const cellA = document.getElementById(`dyn_act_${m}`), qh = quality(m);       // EMG quality: a coloured box in the panel's corner
        if (cellA && qh) cellA.insertAdjacentHTML("beforeend", qh); }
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
      // one DoF at a time, picked in the dropdown (every DoF the muscle crosses; the pick is kept per muscle)
      st.maDof = st.maDof || {};
      if (!order.includes(st.maDof[m])) st.maDof[m] = order[0];
      const drawMa = () => {
        const q = st.maDof[m];
        P(`dyn_ma_${m}`, q ? curves((e) => MU(e, m) && MU(e, m).ma[q]) : [],
          lay(`${m} · moment arm${q ? " · " + (MA_SHORT[q] || q) : ""}`, "mm"));
      };
      drawMa();
      const cell = document.getElementById(`dyn_ma_${m}`);
      if (cell && order.length) {
        const sel = document.createElement("select"); sel.className = "masel";
        sel.innerHTML = order.map((q) => `<option value="${q}" ${q === st.maDof[m] ? "selected" : ""}>${MA_SHORT[q] || q}</option>`).join("");
        sel.onchange = () => { st.maDof[m] = sel.value; drawMa(); };
        cell.appendChild(sel);
      }
    }
    ligSection();
    // no legend inside the JCF plots (it covered the hip curves): the hover box names every line, the table gives the colours
  }
  m3init();
  draw();
  // the summary table folds away to the side (kept per browser)
  { const box = root.querySelector(".topbox"), tog = root.querySelector(".tabtog");
    const apply = (h) => { if (!box || !tog) return; box.classList.toggle("tabhidden", h); tog.textContent = h ? "▶ table" : "◀ table";
      tog.style.position = h ? "relative" : "absolute"; setTimeout(() => window.dispatchEvent(new Event("resize")), 50); };
    let hid = false; try { hid = localStorage.getItem("bioscout.session.tabhidden") === "1"; } catch (e) { /* no storage */ }
    apply(hid);
    if (tog) tog.onclick = () => { hid = !hid; try { localStorage.setItem("bioscout.session.tabhidden", hid ? "1" : "0"); } catch (e) { /* no storage */ } apply(hid); }; }
  // full screen: a button on every plot panel and the 3D view, also on panels drawn later (sections rebuild their plots)
  const addFs = (el) => { if (!el || el.querySelector(":scope > .fsbtn") || !el.requestFullscreen) return;
    const b = document.createElement("button"); b.className = "fsbtn"; b.type = "button"; b.title = "full screen (Esc to leave)"; b.textContent = "⛶";
    b.onclick = (ev) => { ev.stopPropagation(); if (document.fullscreenElement) document.exitFullscreen(); else el.requestFullscreen().catch(() => {}); };
    el.appendChild(b); };
  root.querySelectorAll(".p, .m3l").forEach(addFs);
  let fsQ = 0;                                                    // once per frame, however many plots were redrawn
  new MutationObserver(() => { if (!fsQ) fsQ = requestAnimationFrame(() => { fsQ = 0; root.querySelectorAll(".p, .m3l").forEach(addFs); }); }).observe(root, { childList: true, subtree: true });
  document.addEventListener("fullscreenchange", () => setTimeout(() => {
    root.querySelectorAll(".js-plotly-plot").forEach((gd) => { try { gd.offsetParent && Promise.resolve(Plotly.Plots.resize(gd)).catch(() => {}); } catch (e) { /* gone */ } });
    window.dispatchEvent(new Event("resize")); }, 60));
  // the live page marks the iteration bioscout is running now (a red dot in the table) without rebuilding the page
  return { setRunning(r) { const k = (v) => [].concat(v || []).map((x) => `${x.it}|${x.trial}|${x.step}`).join(";"); if (k(r) === k(data.running)) return; data.running = r || null; table(); } };
}

/** <project>/summary_project.html and the live page's project view (2026-12-01): every session of a project.
 *  Top: how well each iteration fits per trial -- the best iteration of each trial and the mean per participant.
 *  Below: the session page's sections over PARTICIPANTS (the "Trials" ticks are participants): mean ± SD over the
 *  ticked participants' trials of one task, or every task side by side ("compare tasks": one line per iteration ×
 *  task). Sides are the INSTRUMENTED side and the other one: left-instrumented participants are mirrored.
 *  P = {title, sessions: [{label, href, side, joint, iterations: [{name, label, color}], trials: [{it, trial, task, r | z}]}]} */
export async function projectPage(P, root) {
  root.innerHTML = `<p style="padding:40px;color:#888">reading ${P.sessions.length} session(s) ...</p>`;
  // left-instrumented runs -> "r" = instrumented, "l" = the other side (keys ending _l / _r swapped)
  const sw = (k) => k.replace(/_(l|r)$/, (m, x) => (x === "l" ? "_r" : "_l"));
  const ren = (o) => (o ? Object.fromEntries(Object.entries(o).map(([k, v]) => [sw(k), v])) : o);
  const toInstr = (R, side) => {
    if (side !== "l") return R;
    const one = (S) => (S ? { ...S, muscles: ren(S.muscles), ligaments: ren(S.ligaments) } : S);
    return { ...R, sides: { r: one(R.sides.l), l: one(R.sides.r) }, kin: ren(R.kin), invivo: { ...(R.invivo || {}), side: "r" } };
  };
  const RUN = [];                                        // {ses, it, trial, task, R (side as recorded), obj (instrumented side = r)}
  for (const S of P.sessions) for (const tr of S.trials) {
    try { let d;
      if (tr.r) d = await inflate(tr.r);
      else { const x = await inflate(tr.z); const D = summaryData(x.files || {}, { mass: x.mass, emgMap: x.emgMap, measuredSide: S.side }); d = D && { R: reduce(D) }; }
      if (d && d.R) RUN.push({ ses: S, it: tr.it, trial: tr.trial, task: tr.task, R: d.R, obj: { ...d, R: toInstr(d.R, S.side) } });
    } catch (e) { console.warn(S.label, tr.it, tr.trial, e); }
  }
  const ITS = []; for (const S of P.sessions) for (const i of S.iterations) if (!ITS.some((x) => x.name === i.name)) ITS.push({ ...i });
  ITS.forEach((it, k) => { if (!it.color) it.color = PALETTE[k % PALETTE.length]; });
  const METH = [...new Set(RUN.flatMap((r) => Object.entries(r.R.methods || {}).filter(([, ok]) => ok).map(([k]) => k)))];
  // tasks: every task of the project's session.yaml files (trial names, e.g. Gehen, Sitdown, Stairsup), run or not
  const NTR = {}; for (const S of P.sessions) for (const [t, n] of Object.entries(S.tasks || {})) NTR[t] = (NTR[t] || 0) + n;
  const TASKS = [...new Set([...Object.keys(NTR), ...RUN.map((r) => r.task)])].filter(Boolean).sort();
  const NRUN = {}; for (const r of RUN) NRUN[r.task] = (NRUN[r.task] || 0) + 1;
  const first = ["Gehen", "walking"].find((t) => NRUN[t]) || TASKS.find((t) => NRUN[t]) || TASKS[0] || "";
  const st = { method: METH.includes("so") ? "so" : METH[0] || "so", metric: "jcf_rmse", task: first, compare: false,
               its: new Set(ITS.map((i) => i.name)) };
  const MET = {
    jcf_rmse: ["JCF RMSE vs in vivo (BW)", (f, j) => f.jcf[j] && f.jcf[j].rmse, true],
    jcf_r2: ["JCF r² vs in vivo", (f, j) => f.jcf[j] && f.jcf[j].r2, false],
    jcf_peak: ["JCF peak (BW)", (f, j) => f.jcf[j] && f.jcf[j].peak, null],
    mom_rmse: ["muscle moment vs ID, RMSE (N m/kg)", (f, j) => f.mom[j] && f.mom[j].rmse, true],
    mom_r2: ["muscle moment vs ID, r²", (f, j) => f.mom[j] && f.mom[j].r2, false],
    emg_rmse: ["activation vs EMG, RMSE", (f) => f.emg && f.emg.rmse, true],
    emg_r2: ["activation vs EMG, r²", (f) => f.emg && f.emg.r2, false] };
  const jointOf = (S) => (/knee/i.test(S.joint) ? "knee" : /ankle/i.test(S.joint) ? "ankle" : "hip");
  const esc = (x) => String(x).replace(/&/g, "&amp;").replace(/</g, "&lt;");
  /** the session page's data: participants as its "trials"; one task, or iteration × task when comparing tasks */
  function pageData() {
    const subj = (S) => S.label.split("/")[0];
    const its = [], trials = [];
    if (st.compare) {
      let k = 0;
      for (const it of ITS) for (const t of TASKS) if (RUN.some((r) => r.it === it.name && r.task === t))
        its.push({ name: `${it.name}|${t}`, label: `${it.label} · ${t}`, color: PALETTE[k++ % PALETTE.length], actuators: it.actuators || "", meshz: (P.meshz || {})[it.name] });
      for (const r of RUN) trials.push({ it: `${r.it}|${r.task}`, trial: subj(r.ses), task: r.task, obj: r.obj });
    } else {
      for (const it of ITS) if (RUN.some((r) => r.it === it.name && r.task === st.task)) its.push({ ...it, meshz: (P.meshz || {})[it.name] });
      for (const r of RUN) if (r.task === st.task) trials.push({ it: r.it, trial: subj(r.ses), task: r.task, obj: r.obj });
    }
    return { title: P.title, heading: `project summary · ${st.compare ? "tasks compared" : st.task}`, runsLabel: "runs: iteration × participant × trial",
             side: "r", joint: "", iterations: its, trials, noLinks: true, noThick: true, sideLabels: { r: "instrumented", l: "other side" }, intro: [], notes: "" };
  }
  function tables(sec) {
    const [mlab, get, lowGood] = MET[st.metric];
    const runs = RUN.filter((r) => st.its.has(r.it) && (st.compare || r.task === st.task));
    const val = new Map(runs.map((r) => [r, get(runFit(r.R, st.method, r.ses.side), jointOf(r.ses))]));
    const its = ITS.filter((i) => st.its.has(i.name) && runs.some((r) => r.it === i.name));
    const better = (a, b) => (lowGood ? a < b : a > b);
    const tint = (v, vs) => { const f = vs.filter(Number.isFinite); if (!Number.isFinite(v) || lowGood === null || f.length < 2) return "";
      const lo = Math.min(...f), hi = Math.max(...f); if (!(hi > lo)) return ""; let x = (v - lo) / (hi - lo); if (!lowGood) x = 1 - x;
      const a = (Math.abs(x - 0.5) * 2 * 0.55).toFixed(3); return `background:${x < 0.5 ? `rgba(44,160,44,${a})` : `rgba(214,39,40,${a})`}`; };
    // colours across each ROW: the iterations compared on the same participant / trial
    const wins = Object.fromEntries(its.map((i) => [i.name, 0])), R1 = [], R2 = [];
    for (const S of P.sessions) {
      const keys = [...new Set(runs.filter((r) => r.ses === S).map((r) => `${r.task}|${r.trial}`))].sort(); if (!keys.length) continue;
      for (const key of keys) {
        const [task, t] = key.split("|");
        const v = its.map((i) => { const r = runs.find((x) => x.ses === S && x.it === i.name && x.trial === t && x.task === task); return r ? val.get(r) : NaN; });
        let b = -1; v.forEach((x, k) => { if (Number.isFinite(x) && lowGood !== null && (b < 0 || better(x, v[b]))) b = k; });
        if (b >= 0) wins[its[b].name]++;
        R1.push({ S, task, t, v, b });
      }
      R2.push({ S, v: its.map((i) => { const xs = runs.filter((r) => r.ses === S && r.it === i.name).map((r) => val.get(r)).filter(Number.isFinite); return xs.length ? xs.reduce((a, c) => a + c, 0) / xs.length : NaN; }) });
    }
    const col = (R, k) => R.map((x) => x.v[k]);
    const rows = R1.map(({ S, task, t, v, b }) => `<tr><td><a href="${esc(S.href)}" target=_blank>${esc(S.label)}</a> <span class=mut>${jointOf(S)} ${S.side}</span></td><td>${esc(t)}${st.compare ? ` <span class=mut>${esc(task)}</span>` : ""}</td>
          <td>${b >= 0 ? `<span class=sw style="background:${its[b].color}"></span>${esc(its[b].label)}` : "–"}</td>${v.map((x, k) => `<td style="${tint(x, v)}${k === b ? ";font-weight:700" : ""}">${fmt(x)}</td>`).join("")}</tr>`);
    const per = R2.map(({ S, v }) => `<tr><td><a href="${esc(S.href)}" target=_blank>${esc(S.label)}</a> <span class=mut>${jointOf(S)} ${S.side}</span></td>${v.map((x) => `<td style="${tint(x, v)}">${fmt(x)}</td>`).join("")}</tr>`);
    const all = its.map((i) => { const xs = runs.filter((r) => r.it === i.name).map((r) => val.get(r)).filter(Number.isFinite); return xs.length ? xs.reduce((a, c) => a + c, 0) / xs.length : NaN; });
    let ba = -1; all.forEach((x, k) => { if (Number.isFinite(x) && lowGood !== null && (ba < 0 || better(x, all[ba]))) ba = k; });
    const H = (first) => `<tr>${first}${its.map((i) => `<th title="${esc(i.label)}"><span class=sw style="background:${i.color}"></span>${esc(i.label)}</th>`).join("")}</tr>`;
    sec.querySelector("#pbody").innerHTML = `<div class=pgrid>
      <div><h3>Best iteration per trial <span class=mut>(${esc(mlab)}, at each participant's instrumented joint; bold = best of the row; colour = across the row, best green .. worst red)</span></h3>
      <div class=tabscroll>${"<table>" + H("<th>participant</th><th>trial</th><th>best</th>")}${rows.join("") || `<tr><td colspan=9>no runs for this choice</td></tr>`}
        <tr class=sum><td colspan=3><b>trials won</b></td>${its.map((i) => `<td><b>${wins[i.name]}</b></td>`).join("")}</tr></table></div></div>
      <div><h3>Mean per participant</h3>
      <div class=tabscroll>${"<table>" + H("<th>participant</th>")}${per.join("")}
        <tr class=sum><td><b>all participants</b></td>${all.map((x, k) => `<td style="${tint(x, all)}${k === ba ? ";font-weight:800" : ""}">${fmt(x)}</td>`).join("")}</tr></table></div></div></div>`;
  }
  async function render() {
    const y = scrollY, inner = document.createElement("div"); root.replaceChildren(inner);   // a fresh root: no doubled handlers
    const pd = pageData();
    if (pd.trials.length) await sessionPage(pd, inner);
    else inner.innerHTML = `<style>${CSS}</style><header><h1>${esc(P.title)} — project summary · ${esc(st.task)}</h1></header><p class=note style="margin:12px 18px">no results for ${esc(st.task)} yet: ${NTR[st.task] || 0} trial(s) in the session.yaml files, none simulated. Pick another task.</p>`;
    const sec = document.createElement("section"); sec.className = "projsec";
    sec.innerHTML = `<style>.projsec .tabscroll{max-height:42vh;overflow:auto;margin:4px 0;border:1px solid var(--line)} .projsec .tabscroll table{margin:0}
      .projsec .tabscroll tr:first-child th{position:sticky;top:0;z-index:2} .projsec .mut{color:var(--mute);font-weight:400;font-size:12px} .projsec tr.sum td{border-top:2px solid var(--mute)}
      .projsec .tabscroll a{color:var(--fg);text-decoration:underline dotted} .projsec h3{font-size:15px;margin:8px 0 2px}
      .pgrid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:14px;padding:0 18px} @media (max-width:1200px){.pgrid{grid-template-columns:1fr}}
      .pctl{margin:4px 18px;display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center}</style>
      <h2>Participants: fit per trial</h2>
      <div class=pctl><b>Task</b><select id=pt>${TASKS.map((t) => `<option value="${esc(t)}" ${t === st.task && !st.compare ? "selected" : ""}>${esc(t)} (${NTR[t] || 0} trials, ${NRUN[t] || 0} runs)</option>`).join("")}<option value="__cmp" ${st.compare ? "selected" : ""}>compare tasks</option></select>
        <b>Metric</b><select id=pm>${Object.entries(MET).map(([k, [l]]) => `<option value=${k} ${k === st.metric ? "selected" : ""}>${l}</option>`).join("")}</select>
        <b>Method</b><select id=pme>${METH.map((m) => `<option ${m === st.method ? "selected" : ""}>${m}</option>`).join("")}</select>
        <span class=mut>the sections below: mean ± SD over the participants ticked under Trials (left-instrumented ones mirrored: "instrumented" / "other side")</span></div>
      <div id=pbody></div>`;
    const hdr = inner.querySelector("header"); if (hdr) hdr.after(sec); else inner.prepend(sec);
    // the Task pick lives in the frozen header (it changes everything below); the table section keeps metric + method
    const tsel = sec.querySelector("#pt"), tlab = tsel && tsel.previousElementSibling;
    if (hdr && tsel) { const box = document.createElement("span"); box.className = "ptask"; box.style.cssText = "display:inline-flex;gap:6px;align-items:center;margin-right:18px";
      if (tlab) box.appendChild(tlab); box.appendChild(tsel);
      const row = hdr.querySelector(".row") || hdr.querySelector("div") || hdr; row.prepend(box); }
    if (tsel) tsel.onchange = (e) => { st.compare = e.target.value === "__cmp"; if (!st.compare) st.task = e.target.value; render(); };
    sec.querySelector("#pm").onchange = (e) => { st.metric = e.target.value; tables(sec); };
    sec.querySelector("#pme").onchange = (e) => { st.method = e.target.value; tables(sec); };
    tables(sec);
    scrollTo(0, y);
  }
  await render();
}
