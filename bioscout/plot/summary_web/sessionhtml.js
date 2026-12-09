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
// participant / trial colours: no red and no green -- those two mean poor / good on these pages (2026-12-03)
// 20 colours so a project's participants never run out and need a line style (dashed = in vivo only)
const PALETTE = ["#1f77b4", "#ff7f0e", "#9467bd", "#17becf", "#e377c2", "#8c564b", "#bcbd22", "#7f7f7f", "#4b0082", "#f2c14e",
  "#00429d", "#c51b8a", "#6baed6", "#fdae6b", "#bcbddc", "#a6761d", "#dadaeb", "#525252", "#e7298a", "#00bcd4"];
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
// the bands' spread (Arrange, 2026-12-03): sd | ci (95 %, 1.96 SE) | se
let SPREAD = "sd";
const SPREAD_LAB = { sd: "SD", ci: "95% CI", se: "SE" };
const sd = (ys, m) => PCT.map((i) => { const v = ys.map((y) => y[i]).filter(Number.isFinite); if (v.length < 2) return 0;
  const s = Math.sqrt(v.reduce((a, b) => a + (b - m[i]) ** 2, 0) / (v.length - 1));
  return SPREAD === "se" ? s / Math.sqrt(v.length) : SPREAD === "ci" ? 1.96 * s / Math.sqrt(v.length) : s; });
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
/** Literature curves (data.literature, from bioscout/plot/literature.py) on this page's "% of trial window" axis
 *  (2026-12-02). A study's x is the gait cycle (0 = heel strike), or the stance phase when stance_only.
 *  map "stance": the trial window is the stance phase -> gait-cycle studies show their 0..toe_off % part;
 *  map "cycle":  the trial window is the whole gait cycle -> stance-only studies fill its first toe_off %.
 *  Returns [{label, source, mean, lower, upper}], each a 101-array (null outside the study's range). */
export function litCurves(LIT, joint, map) {
  const TO = (LIT && LIT.toe_off) || 62, out = [];
  for (const c of ((LIT && LIT.jcf) || {})[joint] || []) {
    const k = map === "stance" ? (c.stance_only ? 1 : TO / 100) : (c.stance_only ? 100 / TO : 1);     // window % -> study %
    const on = (y) => (y ? PCT.map((p) => { const x = p * k; if (x > 100 + 1e-9) return null; const i = Math.min(99, Math.floor(x)), a = y[i], b = y[i + 1];
      return a == null || b == null ? (x === i ? a : null) : a + (b - a) * (x - i); }) : null);
    out.push({ label: c.label, source: c.source, mean: on(c.mean), lower: on(c.lower), upper: on(c.upper) });
  }
  return out;
}
/** Column widths by hand (2026-12-02): drag the right edge of a header cell (one with no colspan) to set that column's
 *  width, double-click the edge for automatic widths again. Kept per browser under `key` while the table keeps its
 *  number of columns. Call it again after the table is rebuilt. */
function colResize(table, key) {
  if (!table || !table.rows.length || table.querySelector(":scope > colgroup.colw")) return;
  const n = Math.max(...[...table.rows].map((r) => [...r.cells].reduce((a, c) => a + c.colSpan, 0)));
  const occ = [], leaf = [];                                  // header cells with colspan 1 -> their column (rowspan / colspan aware)
  [...table.rows].forEach((row, r) => { if (!row.querySelector("th")) return; let c = 0; occ[r] = occ[r] || [];
    for (const cell of row.cells) { while (occ[r][c]) c++;
      for (let i = 0; i < cell.rowSpan; i++) { occ[r + i] = occ[r + i] || []; for (let k = 0; k < cell.colSpan; k++) occ[r + i][c + k] = 1; }
      if (cell.tagName === "TH" && cell.colSpan === 1) leaf.push([cell, c]);
      c += cell.colSpan; } });
  let W = null; try { W = JSON.parse(localStorage.getItem(key) || "null"); } catch (e) { /* no storage */ }
  if (!Array.isArray(W) || W.length !== n || !W.every((v) => v > 0)) W = null;
  const cg = document.createElement("colgroup"); cg.className = "colw"; for (let i = 0; i < n; i++) cg.appendChild(document.createElement("col")); table.prepend(cg);
  const apply = () => { table.classList.toggle("colsized", !!W); table.style.tableLayout = W ? "fixed" : ""; table.style.width = W ? W.reduce((a, b) => a + b, 0) + "px" : "";
    [...cg.children].forEach((c, i) => { c.style.width = W ? W[i] + "px" : ""; }); };
  apply();
  for (const [cell, c] of leaf) {
    if (getComputedStyle(cell).position === "static") cell.style.position = "relative";
    const g = document.createElement("span"); g.className = "colgrip"; g.title = "drag: column width · double-click: automatic widths"; cell.appendChild(g);
    g.onclick = (ev) => ev.stopPropagation();
    g.onpointerdown = (ev) => { ev.preventDefault(); ev.stopPropagation(); g.setPointerCapture(ev.pointerId);
      if (!W) { W = new Array(n).fill(60); for (const [cl, k] of leaf) W[k] = Math.round(cl.getBoundingClientRect().width); }
      const x0 = ev.clientX, start = W[c];
      g.onpointermove = (m) => { W[c] = Math.max(22, Math.round(start + m.clientX - x0)); apply(); };
      g.onpointerup = () => { g.onpointermove = g.onpointerup = null; try { localStorage.setItem(key, JSON.stringify(W)); } catch (e) { /* no storage */ } }; };
    g.ondblclick = (ev) => { ev.stopPropagation(); W = null; try { localStorage.removeItem(key); } catch (e) { /* no storage */ } apply(); };
  }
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
// ---- SPM{t}: two-sample t-test over a whole curve, random-field-theory threshold (as spm1d's ttest2, equal variance) ----
function lgam(x) { const c = [76.18009172947146, -86.50532032941677, 24.01409824083091, -1.231739572450155, 0.1208650973866179e-2, -0.5395239384953e-5];
  let y = x, t = x + 5.5; t -= (x + 0.5) * Math.log(t); let s = 1.000000000190015; for (let j = 0; j < 6; j++) s += c[j] / ++y; return -t + Math.log(2.5066282746310005 * s / x); }
function betai(a, b, x) {                       // regularised incomplete beta I_x(a, b) (continued fraction)
  if (x <= 0) return 0; if (x >= 1) return 1;
  const bt = Math.exp(lgam(a + b) - lgam(a) - lgam(b) + a * Math.log(x) + b * Math.log(1 - x));
  const cf = (a, b, x) => { const FP = 1e-300; let qab = a + b, qap = a + 1, qam = a - 1, c = 1, d = 1 - qab * x / qap; if (Math.abs(d) < FP) d = FP; d = 1 / d; let h = d;
    for (let m = 1; m <= 300; m++) { const m2 = 2 * m; let aa = m * (b - m) * x / ((qam + m2) * (a + m2));
      d = 1 + aa * d; if (Math.abs(d) < FP) d = FP; c = 1 + aa / c; if (Math.abs(c) < FP) c = FP; d = 1 / d; h *= d * c;
      aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2));
      d = 1 + aa * d; if (Math.abs(d) < FP) d = FP; c = 1 + aa / c; if (Math.abs(c) < FP) c = FP; d = 1 / d; const del = d * c; h *= del; if (Math.abs(del - 1) < 3e-14) break; }
    return h; };
  return x < (a + 1) / (a + b + 2) ? bt * cf(a, b, x) / a : 1 - bt * cf(b, a, 1 - x) / b; }
const tSf = (t, v) => { const p = 0.5 * betai(v / 2, 0.5, v / (v + t * t)); return t >= 0 ? p : 1 - p; };       // P(T > t)
/** A, B: arrays of curves (each an array of Q numbers, no gaps). -> { t, tstar, fwhm, df, sig: [[i0, i1], ...] } or null */
function spmTtest2(A, B, alpha) {
  const nA = A.length, nB = B.length; if (nA < 2 || nB < 2) return null;
  const Q = A[0].length, df = nA + nB - 2, mA = new Array(Q), mB = new Array(Q), t = new Array(Q), ssq = new Array(Q).fill(0);
  const R = [];
  for (let q = 0; q < Q; q++) { let a = 0, b = 0; for (const y of A) a += y[q]; for (const y of B) b += y[q]; mA[q] = a / nA; mB[q] = b / nB; }
  for (const [G, m] of [[A, mA], [B, mB]]) for (const y of G) R.push(y.map((v, q) => v - m[q]));
  for (let q = 0; q < Q; q++) { let s = 0; for (const r of R) s += r[q] * r[q]; ssq[q] = s; const sp = Math.sqrt(s / df); t[q] = sp > 0 ? (mA[q] - mB[q]) / (sp * Math.sqrt(1 / nA + 1 / nB)) : 0; }
  // smoothness: Lipschitz-Killing curvature of the unit-normalised residuals (Taylor & Worsley 2007 eqn. 6), spm1d's default
  let lkc = 0;
  for (let q = 0; q < Q - 1; q++) { const n0 = Math.sqrt(ssq[q]), n1 = Math.sqrt(ssq[q + 1]); if (!(n0 > 0) || !(n1 > 0)) continue;
    let v = 0; for (const r of R) { const d = r[q + 1] / n1 - r[q] / n0; v += d * d; } lkc += Math.sqrt(v); }
  const resels = lkc / Math.sqrt(4 * Math.LN2), fwhm = resels > 0 ? (Q - 1) / resels : Q;
  // critical threshold, two-tailed: P(max t > t*) = alpha / 2 with P = 1 - exp(-(rho0 + rho1 * resels))
  const pmax = (z) => 1 - Math.exp(-(tSf(z, df) + (Math.sqrt(4 * Math.LN2) / (2 * Math.PI)) * Math.pow(1 + z * z / df, -(df - 1) / 2) * resels));
  let lo = 0, hi = 200; for (let k = 0; k < 80; k++) { const mid = 0.5 * (lo + hi); if (pmax(mid) > alpha / 2) lo = mid; else hi = mid; }
  const tstar = 0.5 * (lo + hi), sig = [];
  for (let q = 0, s = -1; q <= Q; q++) { const on = q < Q && Math.abs(t[q]) > tstar; if (on && s < 0) s = q; if (!on && s >= 0) { sig.push([s, q - 1]); s = -1; } }
  return { t, tstar, fwhm, df, sig };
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
/* the hover box may spill over the neighbouring plots (2026-12-03): the plot's svg layers and every box around it
   let it out, and the hovered plot is lifted above its neighbours */
.p,.p .plot-container,.p .svg-container,.p .main-svg{overflow:visible !important}
.p:hover{z-index:30}.p .hoverlayer{pointer-events:none}
.m3r,.mcrow,.mcm,.grid,.grid4,.grid5{overflow:visible}
.curs{position:absolute;width:0;border-left:1px dashed var(--mute,#888);pointer-events:none;display:none;z-index:5}
.emgq{position:absolute;top:4px;right:6px;z-index:6;font-size:11px;font-weight:600;color:#111;padding:1px 7px 1px 5px;border-radius:3px;white-space:nowrap}
.emgq i{display:inline-block;width:11px;height:11px;border-radius:50%;background:#111;opacity:.55;margin-right:5px;vertical-align:-1px}
.masel{position:absolute;top:4px;left:6px;z-index:6;font-size:11px;background:var(--panel);color:inherit;border:1px solid var(--soft);border-radius:4px}
table{border-collapse:collapse;margin:6px 18px;background:var(--panel);font-size:12px}
td,th{border:1px solid var(--line);padding:3px 8px;text-align:right} th{background:var(--th)} td:first-child,th:first-child{text-align:left}
td.act{text-align:left;font-size:11px;color:var(--mute);max-width:170px} .topbox{display:grid;grid-template-columns:minmax(0,max-content) minmax(280px,0.75fr) minmax(300px,1fr);gap:6px 4px;align-items:start;padding-right:12px}
@media (max-width:1300px){.topbox{grid-template-columns:1fr 1fr}} @media (max-width:800px){.topbox{grid-template-columns:1fr}}
.tabscroll{max-height:min(62vh,600px);overflow:auto;resize:vertical;margin:6px 18px;border:1px solid var(--line)} .tabscroll table{margin:0} .tabscroll tr:first-child th{position:sticky;top:0;z-index:2} .tabscroll tr:nth-child(2) th{position:sticky;top:21px;z-index:2}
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
  { const dk = document.body.classList.contains("dark");
    root.innerHTML = `<div style="min-height:100vh;background:${dk ? "#15171c" : "#fafafa"}"><p style="margin:0;padding:40px;color:#888">drawing ${data.trials.length} trial run(s) ...</p></div>`; }
  // ---- data -----------------------------------------------------------------------------------
  const E = [];
  for (const tr of data.trials) {
    try {
      // built by the Python bioscout: the curves are already reduced (plot/session_reduce.py) -- just draw.
      // tr.z (the trial's files, reduced here) is what bioscout_web's session view still sends.
      if (tr.obj) { const d = tr.obj; E.push({ it: tr.it, trial: tr.trial, uid: tr.uid || tr.trial, task: tr.task, R: d.R, B: d.B, Q: d.Q, G: d.G, dur: d.dur, mass: d.mass }); continue; }   // the project page: already read
      if (tr.r) { const d = await inflate(tr.r); E.push({ it: tr.it, trial: tr.trial, uid: tr.uid || tr.trial, task: tr.task, R: d.R, B: d.B, Q: d.Q, G: d.G, dur: d.dur, mass: d.mass }); continue; }
      const d = await inflate(tr.z);
      const D = summaryData(d.files || {}, { mass: d.mass, emgMap: d.emgMap, measuredSide: data.side });
      if (D) E.push({ it: tr.it, trial: tr.trial, uid: tr.uid || tr.trial, task: tr.task, R: reduce(D),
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
  const UNIT = String(data.trialsLabel || "Trials").toLowerCase().replace(/s$/, "");     // "participant" on the project page, "trial" on a session page
  root.innerHTML = `<style>${CSS}
/* every plot panel and the 3D view can go full screen (button bottom-right, on hover); the summary table folds to the side */
.fsbtn{position:absolute;right:4px;bottom:4px;z-index:7;font-size:13px;line-height:1;padding:3px 6px;border:1px solid var(--line);border-radius:4px;background:var(--panel);color:var(--fg);cursor:pointer;opacity:0;transition:opacity .15s}
.p:hover > .fsbtn,.m3l:hover > .fsbtn,.fsbtn:focus{opacity:.9} :fullscreen .fsbtn{opacity:.9}
.splitbtn{display:none;right:40px} :fullscreen > .splitbtn{display:block}
.splitbox{position:absolute;inset:0;z-index:6;background:var(--panel);display:grid;gap:6px;padding:10px 10px 34px;box-sizing:border-box}
.splitbox > div{min-width:0;min-height:0}
.p:fullscreen,.m3l:fullscreen{background:var(--panel);width:100vw!important;height:100vh!important;max-width:none!important;max-height:none!important;padding:10px;box-sizing:border-box}
.m3l{position:relative} .topbox{position:relative}
.ctrl .row.rtr{flex:1 1 100%}
.colgrip{position:absolute;right:-1px;top:0;bottom:0;width:7px;cursor:col-resize;z-index:4;touch-action:none} .colgrip:hover{background:var(--mute);opacity:.45}
table.colsized td,table.colsized th{overflow:hidden;text-overflow:ellipsis}
.jcfleg{flex:0 0 auto;display:flex;flex-wrap:wrap;gap:2px 14px;align-items:center;font-size:12px;padding:3px 8px;background:var(--panel);border:1px solid var(--soft);border-radius:6px;max-height:84px;overflow:auto}
.jcfleg span{display:inline-flex;align-items:center;gap:5px;white-space:nowrap} .jcfleg svg{flex:none} .jcfleg:empty{display:none}
#tabcol{position:relative} .tabgrip{position:absolute;top:0;right:-7px;width:9px;height:100%;cursor:col-resize;z-index:9;touch-action:none}
.tabgrip::after{content:"";position:absolute;left:3px;top:0;bottom:0;width:3px;border-radius:2px;background:var(--line);opacity:.55} .tabgrip:hover::after,.tabgrip.on::after{background:var(--mute);opacity:1}
.topbox.tabsized > #tabcol{max-width:none} .topbox.tabsized #tab .tabscroll{overflow-x:auto} .topbox.tabhidden .tabgrip{display:none}
.tabtog{position:absolute;left:0;top:0;z-index:8;writing-mode:vertical-rl;font-size:11px;padding:8px 2px;border:1px solid var(--line);border-left:0;border-radius:0 5px 5px 0;background:var(--panel);color:var(--fg);cursor:pointer}
.topbox.tabhidden{grid-template-columns:0 minmax(300px,0.85fr) minmax(320px,1.15fr) !important} .topbox.tabhidden > #tabcol{display:none}
.single #tabcol{display:none} .single .topbox{grid-template-columns:minmax(300px,1fr) minmax(300px,1fr)} .single .m3l,.single .m3r{height:min(78vh,780px)}</style><header>
  <button id=theme class=tiny title="light / dark">◐ dark</button><h1>${data.title} — ${data.heading || "session summary"} <span style="font-weight:400;color:#888">(${E.length} ${data.runsLabel || "iteration × trial runs"})</span></h1>
  <div class=ctrl>
  <div class="row rtr"><b>${data.trialsLabel || "Trials"}</b>${TRIALS.map((t) => chk("tr", t, t, true)).join("")}
    ${data.noTrialButtons ? "" : `${TASKS.map((k) => `<button class=tiny data-task="${k}">${k} only</button>`).join("")}<button class=tiny data-all=tr>all</button>`}</div>
  <div class=row><b>Method</b>${MALL.map((m) => rad("me", m.key, m.label, m.key === st.method, !METH.includes(m))).join("")}
    <b style="margin-left:20px">Side</b>${["r", "l"].map((s) => rad("sd", s, (data.sideLabels || { r: "right", l: "left" })[s], s === st.side)).join("")}</div>
  <div class=row><b>Arrange</b>${rad("md", "overlay", "overlay (each trial)", false)}${rad("md", "mean", "mean ±", true)}<select id=spread title="the band around each mean" style="font:inherit;font-size:12px;margin-left:-8px">${Object.entries(SPREAD_LAB).map(([k, l]) => `<option value=${k}>${l}</option>`).join("")}</select>
    <select id=ref style="display:none">${ITS.map((i) => `<option value="${i.name}">${i.label}</option>`).join("")}</select>
    ${data.literature ? `<label style="margin-left:20px" title="walking curves of bioscout's literature database (model/inspect/validation/literature_curves.csv) on the joint contact force plots; the trial window is taken as the stance phase (a study's heel strike to toe-off, ${data.literature.toe_off || 62} % of its gait cycle); walking trials only, not in the difference view"><input type=checkbox id=lit>literature</label>` : ""}
</div>
  <div class=row style="flex:1 1 100%;flex-wrap:wrap;row-gap:4px"><b title="what one line of the curve plots stands for">Lines</b>${rad("by", "it", "per iteration", true)}${rad("by", "part", "per " + UNIT, false)}<span title="one line per method (SO, CEINMS, MEW, ...) for the iteration picked here: mean ± SD over the ticked ${UNIT}s">${rad("by", "meth", "per method", false)}</span><span title="up to 3 groups of ${UNIT}s: mean ± SD per group (grouped by participant, iteration, method or task), shaded where an SPM two-sample t-test (random field theory, as spm1d) finds a difference">${rad("by", "grp", "groups (SPM)", false)}</span>
    <select id=methit style="display:none;margin-left:6px" title="the iteration these lines are drawn for (per participant, groups, per method)">${ITS.map((i) => `<option value="${i.name}">${i.label}</option>`).join("")}</select>
    <span id=byhint class=note style="margin:0 0 0 10px"></span></div>
  <div id=grprow style="display:none;flex:1 1 100%;flex-direction:column;gap:3px">
   <div class=row style="flex-wrap:wrap;row-gap:4px"><b>Groups</b>
    <label style="display:inline-flex;gap:4px;align-items:center" title="what is put into the groups: the curves of a group are still one per ${UNIT} (mean of its runs)">by <select id=gby style="font:inherit;font-size:12px"></select></label>
    ${[1, 2, 3].map((g) => `<label style="display:inline-flex;gap:3px;align-items:center;margin-right:6px" title="name of group ${g}"><span data-gsw=${g}>■</span><select data-git=${g} style="display:none;width:220px;font:inherit;font-size:13px"></select><input data-gname=${g} type=text maxlength=40 style="width:220px;font:inherit;font-size:13px;padding:2px 6px;position:static;opacity:1;appearance:auto"></label>`).join("")}
    <b style="margin-left:14px" title="significance level of each SPM test before the correction">α</b><input id=spma type=number step=0.005 min=0.0001 max=0.5 style="width:66px">
    <b style="margin-left:10px" title="Bonferroni: α is divided by this number of tests. Empty = the number of group pairs compared (1 or 3)">Bonferroni ÷</b><input id=spmb type=number min=1 step=1 placeholder=auto style="width:60px">
    <span id=spmnote class=note style="margin:0 0 0 12px"></span></div>
   <div class=row id=grpsel style="flex-wrap:wrap;row-gap:4px"></div></div>
  </div>
  </header>
  ${(data.intro || []).length ? `<h2>Intro</h2><div class=intro>${data.intro.map((x) => `<p class=src>${x.path.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</p>${mdHtml(x.md)}`).join("<hr>")}</div>` : ""}
  <h2 id=sumhead>${data.single ? "Model" : "Summary per iteration"}</h2><div class=topbox>${data.single ? "" : `<button class=tabtog title="show / hide the summary table">◀ table</button>`}<div id=tabcol><div id=tab></div><div id=notes class=notes>${notesHtml(data.notes)}</div></div>
  <div class=m3l><div class=m3bar><b>3D</b> <select id=m3run title="trial shown in the 3D view" style="max-width:130px"></select> <details id=m3seg class=m3seg><summary>segments</summary><div id=m3segbox></div></details>
      <label style="font-size:12px"><input type=checkbox id=m3grf checked> GRF</label>
      <label style="font-size:12px" title="draw the highlighted models on top of each other instead of side by side"><input type=checkbox id=m3over> overlay</label></div>
    <canvas id=m3c></canvas><div class=m3bar><button id=m3play>▶</button><input type=range id=m3fr min=0 max=100 value=0 style="flex:1"><span id=m3t class=note style="margin:0;width:44px">0 %</span>
      <select id=m3speed title="playback speed (1x = real time)" style="font-size:11px"><option value=1>1x</option><option value=0.5>0.5x</option><option value=0.25>0.25x</option><option value=0.1>0.1x</option></select></div>
    <p class=note style="margin:0 10px 6px">models = the iterations ticked in the table's 3D column (3 at most), in their line colour, thick in the JCF and kinematics plots · drag to rotate · scroll to zoom · hover a plot to move the models</p>
    <div style="position:relative;min-width:0;overflow:hidden"><select id=m3grfmode class=masel style="left:auto;right:6px"><option value=v>vertical GRF</option><option value=b>butterfly</option></select><div class=p id=m3grfplot style="height:175px;border:0;border-top:1px solid var(--soft);border-radius:0"></div></div></div>
  <div class=m3r id=jcfcol><div id=jcfleg class=jcfleg></div>${JOINTS.map((j) => `<div class=p id=jcf_${j}></div>`).join("")}</div></div>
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
  <p class=note><span id=mcwhat>one panel per iteration (pick it in the panel's dropdown)</span> · left: contributions to the joint contact force (BW; solid = |JCF|, dashed = in vivo) · right: the joint's moments by group (N m/kg; solid = inverse dynamics) · mean over the picked trials · same y range across panels</p>
  <div id=mcbox style="display:grid;gap:6px;padding:0 12px"></div><div class=leg id=jleg></div>
  <style>.mcp{background:var(--panel);border:1px solid var(--soft);border-radius:6px;min-width:0;padding:4px}label.msq::before{content:"☐";margin-right:4px}label.msq:has(input:checked)::before{content:"☑"}.mcp > select{width:100%;font-weight:600;margin-bottom:2px}.mch{font-weight:600;font-size:13px;padding:3px 2px;margin-bottom:2px;border-bottom:1px solid var(--soft)}
  .mcrow{display:block;margin-top:4px}.mcrow > .p{height:340px;border:0}.mcm{display:flex;flex-direction:column;gap:2px;margin-top:2px}.mcm .p{height:200px;border:0}
  /* the hover box of these small panels is taller than the panel: let it draw outside, above its neighbours */
  .mcm .p .svg-container,.mcm .p .main-svg{overflow:visible!important}.mcm .p:hover{z-index:30}</style>
  <h2>Muscle-group contributions at the JCF peak (BW)</h2><p class=note>mean over the picked trials, at the time of each trial's peak JCF</p><div class=grid>${JOINTS.map((j) => `<div class=p id=con_${j}></div>`).join("")}</div>
  <h2>Joint moments (N m/kg): muscles + reserves of the method vs inverse dynamics (solid reference line)</h2><div class=grid>${JOINTS.map((j) => `<div class=p id=mom_${j}></div>`).join("")}</div>
  <h2>Muscle dynamics <span style="font-weight:400;font-size:12px;color:var(--mute)">(per muscle: activation, dotted = EMG envelope · normalised fibre length · fibre velocity · force, thin dotted = the solver's passive force (none for SO) · moment arms about the DoFs it crosses)</span></h2><div id=muspick class=note style="margin:4px 0 10px"></div><div class=grid5 id=acts></div>
  <h2>Ligament dynamics <span style="font-weight:400;font-size:12px;color:var(--mute)">(the model's passive Ligaments: total moment about each hip DoF, then per ligament strain = length / resting length − 1 and force; they only pull once strain &gt; 0)</span></h2>
  <div class=grid id=ligmom></div><div id=ligs style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;padding:0 12px;margin-top:6px"></div><div class=grid id=ligdir style="margin-top:6px"></div><style>#ligs .p{height:380px}</style>
  <p class=note style="margin:20px 18px 40px">built by bioscout (plot/session_summary.py + summary_web/sessionhtml.js) · rebuild: <code>bioscout plot session_summary &lt;session&gt;</code></p>`;

  foldable(root);

  root.addEventListener("change", (ev) => {
    const el = ev.target; if (!el || el.tagName !== "INPUT") return;
    if (el.closest(".m3l")) return;                              // the 3D view's own controls redraw only the view
    if (el.dataset.gname) {                                      // a group's name (the Groups row)
      st.gname[el.dataset.gname] = el.value.trim() || `group ${el.dataset.gname}`; el.value = st.gname[el.dataset.gname]; saveGroups(); draw(); return; }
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
    else if (el.name === "me" && el.type === "checkbox") { st.methSel = new Set([...root.querySelectorAll("header input[name=me]:checked")].map((x) => x.value)); }
    else if (el.name === "me") st.method = el.value; else if (el.name === "sd") st.side = el.value; else if (el.name === "md") st.mode = el.value; else if (el.name === "by") { st.by = el.value; saveGroups(); }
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
  // groups (SPM): who is in group 1 / 2 / 3, alpha and the Bonferroni divisor; kept per page in this browser (2026-12-02)
  const GKEY = "bioscout.groups:" + data.title;
  st.grp = {}; st.gby = "part"; st.grpBy = { part: st.grp, it: {}, meth: {}, task: {} }; st.alpha = 0.05; st.bonf = 0; st.byTrial = false; st.by = "it"; st.gname = { 1: "group 1", 2: "group 2", 3: "group 3" };
  try { const g = JSON.parse(localStorage.getItem(GKEY) || "null");
    if (g) { for (const [k, v] of Object.entries(g.grp || {})) if (TRIALS.includes(k) && [1, 2, 3].includes(v)) st.grp[k] = v;
      if (g.alpha > 0 && g.alpha < 1) st.alpha = g.alpha; if (g.bonf >= 1) st.bonf = g.bonf; st.byTrial = !!g.byTrial;
      if (["it", "part", "grp", "meth"].includes(g.by)) st.by = g.by; if (typeof g.methIt === "string") st.methIt = g.methIt;
      if (["part", "it", "meth", "task"].includes(g.gby)) st.gby = g.gby;
      { const seen = new Set(); for (const [k, v] of Object.entries((g.grpBy || {}).it || {})) if (seen.has(v)) delete g.grpBy.it[k]; else seen.add(v); }
      for (const d of ["it", "meth", "task"]) for (const [k, v] of Object.entries((g.grpBy || {})[d] || {})) if ([1, 2, 3].includes(v)) st.grpBy[d][k] = v;
      for (const k of [1, 2, 3]) if (g.gname && typeof g.gname[k] === "string" && g.gname[k].trim()) st.gname[k] = g.gname[k].trim().slice(0, 40); } } catch (e) { /* no storage */ }
  root.querySelectorAll("input[name=by]").forEach((r) => { r.checked = r.value === st.by; });
  root.querySelectorAll("input[data-gname]").forEach((i) => { i.value = st.gname[i.dataset.gname]; });
  { const ms = root.querySelector("#methit"); if (ms) { if (!ITS.some((i) => i.name === st.methIt)) st.methIt = "";      // empty: the highlighted iteration (set in drawNow)
      ms.onchange = (ev) => { ev.stopPropagation(); st.methIt = ms.value; saveGroups(); draw(); }; } }
  const saveGroups = () => { try { localStorage.setItem(GKEY, JSON.stringify({ grp: st.grp, alpha: st.alpha, bonf: st.bonf, byTrial: st.byTrial, by: st.by, methIt: st.methIt, gname: st.gname, gby: st.gby, grpBy: { it: st.grpBy.it, meth: st.grpBy.meth, task: st.grpBy.task } })); } catch (e) { /* no storage */ } };
  // what can be grouped (2026-12-03): the units (participants / trials), iterations, methods or tasks -> [[key, label]]
  const GDIM = { part: () => TRIALS.map((t) => [t, t]), it: () => ITS.map((i) => [i.name, i.label]), meth: () => METH.map((m) => [m.key, m.label]), task: () => TASKS.map((t) => [t, t]) };
  const GLAB = { part: UNIT, it: "iteration", meth: "method", task: "task" };
  { const gb = root.querySelector("#gby"); if (gb) { gb.innerHTML = Object.keys(GDIM).map((d) => `<option value="${d}">${GLAB[d]}</option>`).join(""); gb.value = st.gby;
      gb.onchange = (ev) => { ev.stopPropagation(); st.gby = gb.value; saveGroups(); draw(); }; } }
  /** the pickers under the Groups row: one per item of the grouped dimension (rebuilt when the dimension changes) */
  function groupPickers() {
    const box = root.querySelector("#grpsel"); if (!box) return;
    // by iteration: ONE iteration per group, picked in the group's own box (no name to type, no item row) (2026-12-03)
    const byIt = st.gby === "it";
    box.style.display = byIt ? "none" : "";
    root.querySelectorAll("input[data-gname]").forEach((i) => { i.style.display = byIt ? "none" : ""; });
    root.querySelectorAll("select[data-git]").forEach((s) => { s.style.display = byIt ? "" : "none";
      if (!byIt) return; const g = +s.dataset.git, cur = Object.keys(st.grpBy.it).find((k) => st.grpBy.it[k] === g) || "";
      if (s.dataset.n !== String(ITS.length)) { s.dataset.n = ITS.length; s.innerHTML = `<option value="">– none –</option>` + ITS.map((i) => `<option value="${i.name}">${i.label}</option>`).join("");
        s.onchange = (ev) => { ev.stopPropagation(); const m = st.grpBy.it;
          for (const k of Object.keys(m)) if (m[k] === g || k === s.value) delete m[k];          // one iteration per group, one group per iteration
          if (s.value) m[s.value] = g; saveGroups(); draw(); }; }
      s.value = cur; });
    if (byIt) return;
    const items = GDIM[st.gby](), key = st.gby + "|" + items.map((x) => x[0]).join("|"), m = st.grpBy[st.gby];
    if (box.dataset.key !== key) { box.dataset.key = key;
      box.innerHTML = `<b style="font-weight:400;opacity:.75">${GLAB[st.gby]}s</b>` + items.map(([k, lab]) => `<label style="display:inline-flex;gap:3px;align-items:center;margin-right:8px">${String(lab).replace(/&/g, "&amp;").replace(/</g, "&lt;")}<select data-grp="${String(k).replace(/"/g, "&quot;")}" style="font:inherit;font-size:12px;padding:0 2px;max-width:150px"><option value="">–</option><option value=1>1</option><option value=2>2</option><option value=3>3</option></select></label>`).join("")
        + (items.length < 2 ? `<span class=note style="margin:0 0 0 8px">only one ${GLAB[st.gby]} on this page${st.gby === "task" ? " (project page: pick Task → compare tasks)" : ""}</span>` : "");
      box.querySelectorAll("select[data-grp]").forEach((s) => { s.onchange = (ev) => { ev.stopPropagation(); const v = +s.value, mm = st.grpBy[st.gby];
        if (v) mm[s.dataset.grp] = v; else delete mm[s.dataset.grp]; saveGroups(); draw(); }; }); }
    box.querySelectorAll("select[data-grp]").forEach((s) => { s.value = m[s.dataset.grp] || "";
      [1, 2, 3].forEach((g) => { const o = s.querySelector(`option[value="${g}"]`); if (o) o.textContent = st.gname[g]; }); });
  }
  { const a = root.querySelector("#spma"), b = root.querySelector("#spmb");
    if (a) { a.value = st.alpha; a.onchange = (ev) => { ev.stopPropagation(); const v = parseFloat(a.value); if (v > 0 && v < 1) st.alpha = v; a.value = st.alpha; saveGroups(); draw(); }; }
    if (b) { b.value = st.bonf || ""; b.onchange = (ev) => { ev.stopPropagation(); const v = parseInt(b.value, 10); st.bonf = v >= 1 ? v : 0; b.value = st.bonf || ""; saveGroups(); draw(); }; } }
  root.addEventListener("click", (ev) => { const b = ev.target.closest && ev.target.closest("[data-bytrial]"); if (!b) return; st.byTrial = !st.byTrial; saveGroups(); draw(); });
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
      if (Array.isArray(sv.allTrials)) for (const tr of TRIALS) if (!sv.allTrials.includes(tr)) st.trials.add(tr);   // same for trials / participants (project page: the joint filter changes the list)
      if (sv.method && METH.some((m) => m.key === sv.method)) st.method = sv.method;
      if (sv.side === "r" || sv.side === "l") st.side = sv.side;
      if (["overlay", "mean"].includes(sv.mode)) st.mode = sv.mode;          // "difference to" retired 2026-12-03
      if (SPREAD_LAB[sv.spread]) SPREAD = sv.spread;
      if (Array.isArray(sv.methSel)) st.methSel = new Set(sv.methSel.filter((k) => METH.some((m) => m.key === k)));
      if (sv.ref && ITS.some((i) => i.name === sv.ref)) st.ref = sv.ref;
      st.lit = !!sv.lit;
    }
  } catch (e) {}
  const saveState = () => { try {
    localStorage.setItem(SKEY, JSON.stringify({ ...Object.fromEntries(SETS.map((k) => [k, [...st[k]]])),
      allIts: ITS.map((i) => i.name), allTrials: TRIALS, method: st.method, side: st.side, mode: st.mode, ref: st.ref, spread: SPREAD, methSel: [...(st.methSel || [])], lit: !!st.lit, litmap: st.litmap || "stance" })); } catch (e) {} };
  // put the restored picks on the controls built above
  root.querySelectorAll("input[data-g]").forEach((el) => {
    const S = { it: st.its, tr: st.trials, sj: st.sj, sd: st.sd, kq: st.kq }[el.dataset.g]; if (S) el.checked = S.has(el.value); });
  root.querySelectorAll("input[type=radio]").forEach((el) => {
    const v = { me: st.method, sd: st.side, md: st.mode }[el.name]; if (v !== undefined) el.checked = el.value === v; });
  { const r = root.querySelector("#ref"); if (r) r.value = st.ref; }
  // literature overlay (header: "literature" + how the gait cycle maps onto the trial window)
  const LIT = data.literature || null; st.litmap = "stance"; st.lit = !!st.lit && !!LIT;
  { const c = root.querySelector("#lit"), m = root.querySelector("#litmap");
    if (c) { c.checked = st.lit; c.onchange = () => { st.lit = c.checked; draw(); }; }
    if (m) { m.value = st.litmap; m.onchange = () => { st.litmap = m.value; draw(); }; } }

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
  /** "groups (SPM)": the units (participants on the project page, trials on a session page) of groups 1-3, for the
   *  highlighted iteration: mean ± SD per group and, per pair of groups, a two-sample SPM{t} test over the curve --
   *  the plot is shaded where |t| passes the random-field-theory threshold at alpha / Bonferroni. A unit's curve is
   *  the mean of its runs; a pair is tested when both groups have 2+ units and 5+ together. */
  const GRPC = { 1: "#4c9be8", 2: "#f2a03d", 3: "#b07cf0" }, PAIRC = { "1|2": "255,214,0", "1|3": "0,200,220", "2|3": "230,90,200" };
  // the iteration the per participant / groups / per method lines are drawn for: the dropdown next to the Lines buttons
  // (2026-12-03), else the first highlighted one
  const groupIt = () => (st.by !== "it" && st.methIt && ITS.some((i) => i.name === st.methIt) ? st.methIt : null)
    || M3.hl.find((n) => st.its.has(n)) || (ITS.find((i) => st.its.has(i.name)) || {}).name;
  /** "per participant" (project page) / "per trial" (session page): one line per unit for the highlighted iteration,
   *  mean ± SD over the unit's runs (2026-12-02) */
  const itWith = (get) => { const h = groupIt(), has = (n) => E.some((e) => e.it === n && st.trials.has(e.trial) && get(e));
    return h && has(h) ? h : ((ITS.find((i) => st.its.has(i.name) && has(i.name)) || {}).name || h); };
  const itTag = (it) => (it && it !== groupIt() ? ` · ${LAB[it]}` : "");      // named in the legend / hover when it is not the highlighted one
  function unitCurves(get) {
    const it = itWith(get), tr = []; if (!it) return tr;
    TRIALS.forEach((tn, k) => { if (!st.trials.has(tn)) return;
      if (st.mode === "overlay") {                   // every run in the unit's colour, paired with its own in vivo (2026-12-03)
        E.filter((e) => e.it === it && e.trial === tn).forEach((e) => { const y = get(e); if (!y) return;
          tr.push({ x: PCT, y, mode: "lines", line: { color: PALETTE[k % PALETTE.length], width: 1.4 }, name: `${String(e.uid || tn).replace(/ /g, " · ")}${itTag(it)}`,
            meta: { unit: e.uid }, legendgroup: tn, showlegend: false }); });
        return; }
      const ys = E.filter((e) => e.it === it && e.trial === tn).map(get).filter(Boolean); if (!ys.length) return;
      const m = mean(ys), s = sd(ys, m), c = PALETTE[k % PALETTE.length];
      if (ys.length > 1) tr.push({ x: [...PCT, ...PCT.slice().reverse()], y: [...m.map((y, i) => (y == null ? null : y + s[i])), ...m.map((y, i) => (y == null ? null : y - s[i])).reverse()],
        fill: "toself", fillcolor: alphaCol(c, 0.14), line: { width: 0 }, hoverinfo: "skip", showlegend: false });
      tr.push({ x: PCT, y: m, mode: "lines", line: { color: c, width: 2, dash: "solid" }, name: `${tn}${itTag(it)} (n=${ys.length})`, meta: { unit: tn } }); });
    return tr;
  }
  /** one line per method (2026-12-03): the getters read st.method, so each method is read by switching it briefly */
  const METHC = { so: "#1f77b4", ceinms: "#d62728", mew: "#2ca02c", moco: "#9467bd", cmc: "#ff7f0e" }, METHX = ["#8c564b", "#e377c2", "#17becf", "#bcbd22"];
  function methCurves(get) {
    const it = ITS.some((i) => i.name === st.methIt) ? st.methIt : groupIt(), tr = []; if (!it) return tr;
    const es = E.filter((e) => e.it === it && st.trials.has(e.trial)), keep = st.method;
    METH.forEach((m, k) => { if (st.methSel && !st.methSel.has(m.key)) return;
      st.method = m.key; let ys, ey; try { ey = es.map((e) => [e, get(e)]).filter((x) => x[1]); ys = ey.map((x) => x[1]); } finally { st.method = keep; }
      if (!ys.length) return;
      const mm = mean(ys), s = sd(ys, mm), c = METHC[m.key] || METHX[k % METHX.length];
      if (ys.length > 1 && st.mode !== "overlay") tr.push({ x: [...PCT, ...PCT.slice().reverse()], y: [...mm.map((y, i) => (y == null ? null : y + s[i])), ...mm.map((y, i) => (y == null ? null : y - s[i])).reverse()],
        fill: "toself", fillcolor: alphaCol(c, 0.16), line: { width: 0 }, hoverinfo: "skip", showlegend: false });
      if (st.mode === "overlay") ey.forEach(([e, y], q) => tr.push({ x: PCT, y, mode: "lines", line: { color: c, width: 1.3 }, name: `${m.label} · ${String(e.uid || e.trial).replace(/ /g, " · ")}`, meta: { unit: e.uid }, legendgroup: m.key, showlegend: q === 0 }));
      else tr.push({ x: PCT, y: mm, mode: "lines", line: { color: c, width: 2.2 }, name: `${m.label}${it !== groupIt() ? " · " + LAB[it] : ""} (n=${ys.length})` });
    });
    return tr;
  }
  const gName = (g) => { if (st.gby !== "it") return st.gname[g];
    const k = Object.keys(st.grpBy.it).find((n) => st.grpBy.it[n] === g); return k ? LAB[k] || k : st.gname[g]; };
  function groupCurves(get) {
    const it = itWith(get), tr = []; if (!it) return tr;
    // a group's curves are always one per unit (participant / trial): the mean of that unit's runs that belong to the
    // group -- its own runs (by unit), the runs of the group's iterations, methods or tasks (2026-12-03)
    const G = { 1: [], 2: [], 3: [] }, gm = st.grpBy[st.gby], base = (n) => String(n).split("|")[0], keepM = st.method;
    const members = (g) => Object.keys(gm).filter((k) => gm[k] === g);
    for (const tn of TRIALS) { if (!st.trials.has(tn)) continue;
      if (st.gby === "part") { const g = gm[tn]; if (!g) continue;
        const ys = E.filter((e) => e.it === it && e.trial === tn).map(get).filter(Boolean); if (ys.length) G[g].push(mean(ys)); continue; }
      for (const g of [1, 2, 3]) { const mem = members(g); if (!mem.length) continue; let ys = [];
        if (st.gby === "it") ys = E.filter((e) => mem.includes(e.it) && e.trial === tn).map(get).filter(Boolean);
        else if (st.gby === "task") ys = E.filter((e) => base(e.it) === base(it) && mem.includes(e.task) && e.trial === tn).map(get).filter(Boolean);
        else { const es = E.filter((e) => e.it === it && e.trial === tn);          // methods: the getters read st.method
          try { for (const mk of mem) { st.method = mk; ys.push(...es.map(get).filter(Boolean)); } } finally { st.method = keepM; } }
        if (ys.length) G[g].push(mean(ys)); } }
    const used = [1, 2, 3].filter((g) => G[g].length); if (!used.length) return tr;
    const S = Object.fromEntries(used.map((g) => { const m = mean(G[g]); return [g, { m, s: sd(G[g], m), n: G[g].length }]; }));
    let lo = Infinity, hi = -Infinity;
    for (const g of used) for (const i of PCT) { const m = S[g].m[i]; if (m == null) continue; const s = S[g].n > 1 ? S[g].s[i] : 0; lo = Math.min(lo, m - s); hi = Math.max(hi, m + s); }
    if (!(hi > lo)) { hi = lo + 1; }
    const pairs = []; for (let a = 0; a < used.length; a++) for (let b = a + 1; b < used.length; b++) pairs.push([used[a], used[b]]);
    const testable = pairs.filter(([a, b]) => G[a].length >= 2 && G[b].length >= 2 && G[a].length + G[b].length >= 5);
    const aEff = st.alpha / (st.bonf >= 1 ? st.bonf : Math.max(1, testable.length)), info = [];
    testable.forEach(([a, b], k) => {
      const ok = PCT.filter((i) => G[a].every((y) => Number.isFinite(y[i])) && G[b].every((y) => Number.isFinite(y[i])));   // the nodes every curve has
      if (ok.length < 20) return;
      const r = spmTtest2(G[a].map((y) => ok.map((i) => y[i])), G[b].map((y) => ok.map((i) => y[i])), aEff); if (!r) return;
      const y0 = lo + (hi - lo) * (k / testable.length), y1 = lo + (hi - lo) * ((k + 1) / testable.length), c = PAIRC[`${a}|${b}`];
      for (const [i0, i1] of r.sig) { const x0 = Math.max(0, ok[i0] - 0.5), x1 = Math.min(100, ok[i1] + 0.5);
        tr.push({ x: [x0, x1, x1, x0, x0], y: [y0, y0, y1, y1, y0], fill: "toself", fillcolor: `rgba(${c},0.24)`, line: { width: 0 }, mode: "lines", hoverinfo: "skip", showlegend: false }); }
      const tt = PCT.map(() => null); ok.forEach((i, q) => { tt[i] = r.t[q]; });
      info.push({ x: PCT, y: PCT.map(() => lo), customdata: tt, mode: "markers", marker: { size: 1, opacity: 0, color: `rgb(${c})` }, showlegend: false,
        name: `SPM{t} ${gName(a)} vs ${gName(b)}`, hovertemplate: `SPM{t} ${gName(a)} vs ${gName(b)}: %{customdata:.2f} (threshold ±${r.tstar.toFixed(2)}, α ${+aEff.toPrecision(2)})<extra></extra>` });
    });
    for (const g of used) { const v = S[g];
      if (v.n > 1) tr.push({ x: [...PCT, ...PCT.slice().reverse()], y: [...v.m.map((y, i) => y + v.s[i]), ...v.m.map((y, i) => y - v.s[i]).reverse()],
        fill: "toself", fillcolor: alphaCol(GRPC[g], 0.20), line: { width: 0 }, hoverinfo: "skip", showlegend: false });
      tr.push({ x: PCT, y: v.m, mode: "lines", line: { color: GRPC[g], width: 2.4 }, name: `${gName(g)}${st.gby === "it" ? "" : itTag(it)} (n=${v.n})` }); }
    return [...tr, ...info];
  }
  function curves(get) {
    if (st.by === "grp") return groupCurves(get);
    if (st.by === "part") return unitCurves(get);
    if (st.by === "meth") return methCurves(get);
    // highlighted iterations (the 3D column) are drawn thick -- their OWN lines, no extra "(3D)" trace
    const W = (it, w) => (!data.noThick && M3.hl.includes(it) ? w * 2.5 : w);
    const tr = [], its = ITS.filter((i) => st.its.has(i.name)).map((i) => i.name);
    const sets = Object.fromEntries(its.map((it) => [it, picked(it).map((e) => ({ e, y: get(e) })).filter((x) => x.y)]));
    if (st.mode === "overlay") {
      for (const it of its) sets[it].forEach(({ e, y }) => tr.push({ x: PCT, y, mode: "lines", line: { color: COL[it], width: W(it, 1.6) }, name: `${LAB[it]} · ${String(e.uid || e.trial).replace(/ /g, " · ")}`, meta: { unit: e.uid } }));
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
  /** literature traces of one joint's JCF plot: grey reference lines (+ band), only while a walking trial is picked */
  const LIT_DASH = ["dashdot", "longdash", "dot", "longdashdot"];
  function litTraces(j) {
    if (!LIT || !st.lit || st.mode === "diff") return [];
    const re = new RegExp(LIT.task || "walk", "i");
    if (!E.some((e) => st.its.has(e.it) && st.trials.has(e.trial) && (re.test(e.task || "") || re.test(e.trial || "")))) return [];
    const col = dark ? "#b9bec6" : "#555", tr = [];
    litCurves(LIT, j, st.litmap).forEach((c, k) => {
      if (c.lower && c.upper) { const ix = PCT.filter((i) => c.lower[i] != null && c.upper[i] != null);
        tr.push({ x: [...ix, ...ix.slice().reverse()], y: [...ix.map((i) => c.upper[i]), ...ix.slice().reverse().map((i) => c.lower[i])],
          fill: "toself", fillcolor: alphaCol(col, 0.13), line: { width: 0 }, hoverinfo: "skip", showlegend: false }); }
      tr.push({ x: PCT, y: c.mean, mode: "lines", line: { color: col, width: 1.6, dash: LIT_DASH[k % LIT_DASH.length] }, name: `lit · ${c.label}` });
    });
    return tr;
  }
  /** one legend for the three JCF plots (above the hip plot): the lines actually drawn, by colour and line style */
  const SVG_DASH = { solid: "", dash: "6 4", dot: "2 3", dashdot: "7 3 2 3", longdash: "11 4", longdashdot: "11 3 2 3" };
  function jcfLegend(byJoint) {
    const el = root.querySelector("#jcfleg"); if (!el) return;
    const items = new Map(), escH = (x) => String(x).replace(/&/g, "&amp;").replace(/</g, "&lt;");
    for (const j of JOINTS) for (const x of byJoint[j] || []) {
      if (!x.name || !x.line || x.mode !== "lines") continue;
      const lit = /^lit · /.test(x.name);
      // mean view: "label (n=3)" -> "label"; overlay: "label · trial" keeps the trial (its line style); literature: + its joint
      const name = lit ? `${x.name.replace(/^lit · /, "")} (${j})` : /^in vivo/.test(x.name) ? "in vivo" : x.name.replace(/ \(n=\d+\)$/, "");
      if (!items.has(name)) items.set(name, x.line);
    }
    el.innerHTML = [...items.entries()].slice(0, 40).map(([name, l]) => `<span><svg width=30 height=8><line x1=0 y1=4 x2=30 y2=4 stroke="${l.color}" stroke-width="${Math.min(4, l.width || 2)}" stroke-dasharray="${SVG_DASH[l.dash] || ""}"/></svg>${escH(name)}</span>`).join("")
      + (items.size > 40 ? `<span style="color:var(--mute)">+ ${items.size - 40} more (hover a plot)</span>` : "");
  }
  const J = (e, j) => e.R.sides[st.side] && e.R.sides[st.side].joints[j];
  const ivOK = (e) => !e.R.invivo.side || e.R.invivo.side === st.side;
  /** the implant's in vivo JCF of every plotted trial (each real trial once, whatever the iteration; on the project page
   *  every trial of every ticked participant): mean ± SD band, or one thin line per trial in the overlay view (2026-12-02) */
  function ivRuns(j) {
    const seen = new Set(), out = [];
    for (const e of E) if (st.its.has(e.it) && st.trials.has(e.trial) && !seen.has(e.uid) && ivOK(e) && e.R.invivo[j]) { seen.add(e.uid); out.push(e); }
    return out;
  }
  function ivTraces(j) {
    if (st.mode === "diff") return [];
    const es = ivRuns(j); if (!es.length) return [];
    if (st.mode === "overlay") return es.map((e) => ({ x: PCT, y: e.R.invivo[j], mode: "lines", line: { color: INK(), width: 1.3, dash: "dash" }, name: `in vivo · ${e.uid}`, meta: { iv: e.uid } }));
    // per participant (2026-12-02): each participant's mean in vivo as a dashed line in that participant's colour
    if (st.by === "part") return TRIALS.flatMap((tn, k) => { if (!st.trials.has(tn)) return [];
      const ys = es.filter((e) => e.trial === tn).map((e) => e.R.invivo[j]); if (!ys.length) return [];
      return [{ x: PCT, y: mean(ys), mode: "lines", line: { color: PALETTE[k % PALETTE.length], width: 1.6, dash: "dash" }, name: `in vivo · ${tn} (n=${ys.length})`, meta: { iv: tn } }]; });
    const ys = es.map((e) => e.R.invivo[j]), m = mean(ys), s = sd(ys, m), tr = [];
    if (ys.length > 1) { const ix = PCT.filter((i) => m[i] != null);
      tr.push({ x: [...ix, ...ix.slice().reverse()], y: [...ix.map((i) => m[i] + s[i]), ...ix.slice().reverse().map((i) => m[i] - s[i])],
        fill: "toself", fillcolor: alphaCol(INK(), 0.16), line: { width: 0 }, hoverinfo: "skip", showlegend: false }); }
    tr.push({ x: PCT, y: m, mode: "lines", line: { color: INK(), width: 2, dash: "dash" }, name: `in vivo (n=${ys.length})` });
    return tr;
  }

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
      const es = picked(it.name), cells = fitCells(es, it.name);
      return `<tr data-it="${it.name}"><td>${tick}</td>${hl}${lnk}${act}<td>${es.length}</td>${cells.map((c, k) => `<td${k === 3 * JOINTS.length ? ' class=gsep' : ""}${k === 5 * JOINTS.length ? ' class=gsep' : ""}>${c}</td>`).join("")}</tr>`;
    });
    // the table's cells for a set of runs: peak / RMSE / r² vs in vivo per joint, muscles vs ID per joint, activation vs EMG
    function fitCells(es, name) {
      const cells = [], fits = es.map((e) => runFit(e.R, st.method, st.side));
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
        const f = rm.filter(Number.isFinite); if (f.length && name) (score[name] = score[name] || {})[j] = f.reduce((a, b) => a + b, 0) / f.length;
      }
      // muscles (no reserves) vs inverse dynamics per joint, activation vs EMG: mean over the picked trials
      for (const j of JOINTS) cells.push(msd(fits.map((f) => f.mom[j] && f.mom[j].rmse)), msd(fits.map((f) => f.mom[j] && f.mom[j].r2)));
      cells.push(msd(fits.map((f) => f.emg && f.emg.rmse)), msd(fits.map((f) => f.emg && f.emg.r2)));
      return cells;
    }
    // Lines other than "per iteration" (2026-12-03): the table follows them -- one row per method / per unit / per group,
    // for the iteration picked next to Lines (by iteration: each group is its own iteration)
    const altIt = groupIt(), altRows = (() => {
      if (st.by === "it" || !altIt) return null;
      const keep = st.method, out = [];
      const row = (lab, col, es, meth) => { if (!es.length) return;
        st.method = meth || keep; let cells; try { cells = fitCells(es, null); } finally { st.method = keep; }
        out.push(`<tr><td><span class=sw style="background:${col}"></span>${lab}</td><td></td><td></td><td></td><td>${es.length}</td>${cells.map((c, k) => `<td${k === 3 * JOINTS.length || k === 5 * JOINTS.length ? " class=gsep" : ""}>${c}</td>`).join("")}</tr>`); };
      const base = (n) => String(n).split("|")[0];
      if (st.by === "meth") METH.forEach((m, k) => (st.methSel && !st.methSel.has(m.key)) || row(m.label, METHC[m.key] || METHX[k % METHX.length], picked(altIt), m.key));
      else if (st.by === "part") TRIALS.forEach((tn, k) => { if (st.trials.has(tn)) row(tn, PALETTE[k % PALETTE.length], E.filter((e) => e.it === altIt && e.trial === tn)); });
      else [1, 2, 3].forEach((g) => { const gm = st.grpBy[st.gby], mem = Object.keys(gm).filter((x) => gm[x] === g); if (!mem.length) return;
        const es = st.gby === "part" ? E.filter((e) => e.it === altIt && mem.includes(e.trial) && st.trials.has(e.trial))
          : st.gby === "it" ? picked(mem[0])
          : st.gby === "task" ? E.filter((e) => base(e.it) === base(altIt) && mem.includes(e.task) && st.trials.has(e.trial))
          : picked(altIt);
        if (st.gby === "meth") row(gName(g), GRPC[g], es, mem[0]);          // a method group: its first method
        else row(gName(g), GRPC[g], es); });
      return out;
    })();
    const altHead = !altRows ? null : st.by === "meth" ? "method" : st.by === "part" ? UNIT : `group (by ${GLAB[st.gby]})`;
    { const h = root.querySelector("#sumhead"); if (h && !data.single) h.textContent = altRows ? `Summary per ${altHead}${st.by === "grp" && st.gby === "it" ? "" : " · " + LAB[altIt]}` : "Summary per iteration"; }
    // "per participant" (project page) / "per trial" (session page): one row per unit for the highlighted iteration
    const unit = String(data.trialsLabel || "Trials").toLowerCase().replace(/s$/, ""), hlIt = groupIt(), NCOL = 5 + 5 * JOINTS.length + 2;
    const unitRows = !st.byTrial || !hlIt ? "" : `<tr class=sum><td colspan=${NCOL} style="text-align:left;padding-top:8px"><span class=sw style="background:${COL[hlIt]}"></span><b>${LAB[hlIt]}</b> per ${unit} · mean ± SD over each ${unit}'s runs (the highlighted iteration)</td></tr>`
      + TRIALS.filter((tn) => st.trials.has(tn)).map((tn) => { const es = E.filter((e) => e.it === hlIt && e.trial === tn); if (!es.length) return "";
        const g = st.grp[tn], cells = fitCells(es, null);
        return `<tr><td style="padding-left:22px">${g ? `<span style="color:${GRPC[g]}" title="${st.gname[g]}">■</span> ` : ""}${tn}</td><td></td><td></td><td></td><td>${es.length}</td>${cells.map((c, k) => `<td${k === 3 * JOINTS.length ? ' class=gsep' : ""}${k === 5 * JOINTS.length ? ' class=gsep' : ""}>${c}</td>`).join("")}</tr>`; }).join("");
    // row colours: RMSE vs in vivo at the instrumented joint (else the first joint that has one) -- strongest green =
    // best, strongest red = worst, fading to no colour half-way between them
    const jc = [String(data.joint || "").toLowerCase(), ...JOINTS].find((j) => Object.values(score).some((v) => Number.isFinite(v[j])));
    const vals = jc ? Object.values(score).map((v) => v[jc]).filter(Number.isFinite) : [], lo = Math.min(...vals), hi = Math.max(...vals);
    const tint = (name) => { const v = jc && score[name] && score[name][jc]; if (!Number.isFinite(v) || !(hi > lo)) return "";
      const x = (v - lo) / (hi - lo), a = (Math.abs(x - 0.5) * 2 * 0.5).toFixed(3); return x < 0.5 ? `rgba(44,160,44,${a})` : `rgba(214,39,40,${a})`; };
    const ivRow = JOINTS.map((j) => { const v = []; const seen = new Set();
      for (const e of E) if (st.trials.has(e.trial) && !seen.has(e.uid) && ivOK(e) && e.R.invivo[j]) { seen.add(e.uid); v.push(peak(e.R.invivo[j])); }
      return `<td>${msd(v)}</td><td></td><td></td>`; }).join("");
    root.querySelector("#tab").innerHTML = `<div class=tabscroll><table><tr><th rowspan=2>${altRows ? `${altHead} (${st.by === "meth" ? "" : st.method.toUpperCase() + ", "}${st.side})` : `iteration (${st.method.toUpperCase()}, ${st.side}) <button class=tiny data-all=it>all</button><button class=tiny data-none=it>none</button><button class=tiny data-bytrial=1 title="add one row per ${unit} for the highlighted iteration under the iteration rows">${st.byTrial ? "− per " + unit : "+ per " + unit}</button>`}</th><th rowspan=2 title="highlight: up to 3 iterations shown in the 3D view, thick in the plots">3D</th><th rowspan=2>trial pages</th><th rowspan=2 title="SO actuator set of each iteration (hover a letter for its set):&#10;${SETS.map((x, k) => `${letter(k)} = ${String(x).replace(/"/g, "&quot;")} (${ITS.filter((it) => (it.actuators || "–") === x).length})`).join("&#10;")}">actuators <span style="cursor:help;opacity:.75">ⓘ</span></th><th rowspan=2>n</th>${JOINTS.map((j) => `<th colspan=3>${j}</th>`).join("")}${JOINTS.map((j, k) => `<th colspan=2 ${k ? "" : "class=gsep "}title="the muscles' moment (the method's groups without the reserve actuators, ligaments included) vs inverse dynamics, N m/kg: what the reserves had to make up">${j} moment</th>`).join("")}<th colspan=2 class=gsep title="activation vs the EMG envelope (0-1), mean over the muscles with an EMG channel">EMG</th></tr>
      <tr>${JOINTS.map(() => "<th title='peak joint contact force (BW)'>peak</th><th title='RMSE vs in vivo (BW)'>RMSE</th><th title='r² vs in vivo'>r²</th>").join("")}${JOINTS.map((j, k) => `<th ${k ? "" : "class=gsep "}title='RMSE muscles vs ID (N m/kg)'>RMSE</th><th title='r² muscles vs ID'>r²</th>`).join("")}<th class=gsep title='RMSE activation vs EMG'>RMSE</th><th title='r² activation vs EMG'>r²</th></tr>${altRows ? altRows.join("") : rows.map((r) => r.replace(/^<tr data-it="([^"]*)">/, (m, n) => { const c = tint(n); return c ? `<tr style="background:${c}">` : "<tr>"; })).join("")}
      <tr><td><i>in vivo</i></td><td></td><td></td><td></td><td></td>${ivRow}${"<td></td>".repeat(2 * JOINTS.length + 2)}</tr>${altRows ? "" : unitRows}</table></div>
      <div class=actsets>${jc && hi > lo ? `<p><b>row colour</b> = ${jc} RMSE vs in vivo over the ticked iterations: <span style="background:rgba(44,160,44,.5)">&nbsp;best&nbsp;</span> → no colour → <span style="background:rgba(214,39,40,.5)">&nbsp;worst&nbsp;</span></p>` : ""}
</div>`;
    colResize(root.querySelector("#tab table"), "bioscout.colw:" + data.title + ":summary");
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
  /** one hover box per plot with its lines ranked at the hovered point, largest first (2026-12-02): the named lines stop
   *  answering the hover themselves; an invisible line along their maximum carries the sorted list (30 rows at most) */
  function sortedHover(tr, unit) {
    const named = tr.filter((x) => x.name && x.mode === "lines" && x.y && x.y.length === N);
    if (named.length < 2) return tr;
    const escH = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;"), top = new Array(N).fill(null), text = new Array(N).fill("");
    for (const i of PCT) {
      // per participant (2026-12-03): one row per participant, its in vivo on the same row
      const ivOf = {}; named.forEach((x) => { if (x.meta && x.meta.iv && Number.isFinite(x.y[i])) ivOf[x.meta.iv] = x.y[i]; });
      const paired = Object.keys(ivOf).length > 0;
      const rows = named.filter((x) => !(paired && x.meta && x.meta.iv))
        .map((x) => { const u = x.meta && x.meta.unit, iv = paired && u != null ? ivOf[u] : undefined;
          return [x.name, x.y[i], (x.line || {}).color || "#888", Number.isFinite(iv) ? iv : null]; })
        .filter(([, v]) => Number.isFinite(v)).sort((a, b) => b[1] - a[1]);
      if (!rows.length) continue;
      top[i] = rows[0][1];
      text[i] = rows.slice(0, 30).map(([n, v, c, iv]) => `<span style="color:${c}">■</span> ${escH(n)}: <b>${v.toFixed(2)}</b>${iv != null ? ` (simulation) / <b>${iv.toFixed(2)}</b> (in vivo)` : ""}`).join("<br>") + (rows.length > 30 ? `<br>+ ${rows.length - 30} more` : "");
    }
    return [...tr.map((x) => (named.includes(x) ? { ...x, hoverinfo: "skip" } : x)),
      { x: PCT, y: top, mode: "lines", line: { width: 0, color: "rgba(0,0,0,0)" }, showlegend: false, text, hovertemplate: `<b>%{x:.0f} % · ${unit}</b><br>%{text}<extra></extra>` }];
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
  /** One run: the summed MUSCLE moment (no reserves, ligaments or intersegmental terms) against the inverse-dynamics
   *  moment of the same coordinate -> { rmse (N m/kg), r2 (squared correlation) }, or null (2026-12-02). */
  const NOT_MUSCLE = new Set(["Reserve_actuators", "Ligaments", "Intersegmental", "total", "baseline"]);
  function muscleVsId(groups, id) {
    if (!groups || !id) return null;
    const ys = Object.entries(groups).filter(([g, y]) => !NOT_MUSCLE.has(g) && y).map(([, y]) => y);
    if (!ys.length) return null;
    const a = [], b = [];
    for (let i = 0; i < PCT.length; i++) { if (!Number.isFinite(id[i])) continue; let s = 0, ok = false;
      for (const y of ys) if (Number.isFinite(y[i])) { s += y[i]; ok = true; }
      if (ok) { a.push(s); b.push(id[i]); } }
    if (a.length < 5) return null;
    const n = a.length, ma = a.reduce((s, x) => s + x, 0) / n, mb = b.reduce((s, x) => s + x, 0) / n;
    let se = 0, sab = 0, saa = 0, sbb = 0;
    for (let i = 0; i < n; i++) { se += (a[i] - b[i]) ** 2; sab += (a[i] - ma) * (b[i] - mb); saa += (a[i] - ma) ** 2; sbb += (b[i] - mb) ** 2; }
    return { rmse: Math.sqrt(se / n), r2: saa > 0 && sbb > 0 ? (sab * sab) / (saa * sbb) : NaN };
  }
  /** A muscle group keeps its own colour only if, at some instant, it makes up more than 2 % of the joint contact
   *  force; the groups that never do are added into "Other muscles" (2026-12-02). Intersegmental, ligaments and
   *  reserves are not muscles and always stay. `tot`: the |JCF| curve (the groups' sum where it is missing). */
  const KEEP_GROUPS = new Set(["Intersegmental", "Ligaments", "Reserve_actuators", "Other_muscles"]), MIN_SHARE = 0.02;
  function foldSmallGroups(G, tot) {
    const n = PCT.length, sum = PCT.map((_, i) => Object.values(G).reduce((s, y) => s + (Number.isFinite(y[i]) ? y[i] : 0), 0));
    const ref = PCT.map((_, i) => Math.abs(tot && Number.isFinite(tot[i]) ? tot[i] : sum[i]));
    const out = {}, other = G.Other_muscles ? G.Other_muscles.slice() : null; let folded = null;
    for (const [g, y] of Object.entries(G)) {
      if (g === "Other_muscles") continue;
      let big = KEEP_GROUPS.has(g);
      for (let i = 0; i < n && !big; i++) if (Number.isFinite(y[i]) && ref[i] > 1e-6 && Math.abs(y[i]) > MIN_SHARE * ref[i]) big = true;
      if (big) out[g] = y;
      else { folded = folded || new Array(n).fill(0); for (let i = 0; i < n; i++) if (Number.isFinite(y[i])) folded[i] += y[i]; }
    }
    if (other || folded) out.Other_muscles = PCT.map((_, i) => (other && Number.isFinite(other[i]) ? other[i] : 0) + (folded ? folded[i] : 0));
    return out;
  }
  /** "Muscle contributions": up to 5 panels, one iteration each (dropdown); per ticked joint the stacked contributions
   *  to the joint contact force (left) and, in the same height, the stacked moments of that joint's DoFs (right) */
  // knee_adduction only where a model has it (2026-12-03): a DOF without any run's moments gets no panel
  const JDOF0 = { hip: ["hip_flexion", "hip_adduction", "hip_rotation"], knee: ["knee_angle", "knee_adduction"], ankle: ["ankle_angle", "subtalar_angle"] };
  const JDOF = Object.fromEntries(Object.entries(JDOF0).map(([j, ds]) => [j, ds.filter((d, k) => k === 0 || E.some((e) => Object.values(e.R.sides || {}).some((sd) => sd && sd.moms && sd.moms[d])))]));
  function contribPanels() {
    const box = root.querySelector("#mcbox"), nsel = root.querySelector("#mcn"); if (!box) return;
    const ticked = ITS.filter((i) => st.its.has(i.name)), js = JOINTS.filter((j) => st.sj.has(j));
    if (!st.mcN) st.mcN = Math.min(5, Math.max(1, ticked.length));
    nsel.value = st.mcN; nsel.onchange = () => { st.mcN = +nsel.value; contribPanels(); };
    // each panel keeps its iteration; an empty panel takes the next ticked iteration not shown yet
    st.mcIts = (st.mcIts || []).slice(0, st.mcN).map((n) => (ITS.some((i) => i.name === n) ? n : null));
    for (let k = 0; k < st.mcN; k++) if (!st.mcIts[k]) st.mcIts[k] = (ticked.find((i) => !st.mcIts.includes(i.name)) || ticked[k % Math.max(1, ticked.length)] || ITS[0] || {}).name;
    let its = st.mcIts.map((n) => ITS.find((i) => i.name === n)).filter(Boolean);
    // Lines "per method": one panel per method of the iteration picked next to the Lines buttons; "per participant"
    // and "groups": one panel, that iteration (2026-12-03). mth[k] = the method panel k shows (else the Method buttons' one)
    const one = st.by !== "it" ? ITS.find((i) => i.name === groupIt()) : null;
    let mth = its.map(() => st.method), heads = null;
    if (one && st.by === "meth") {
      const ms = METH.filter((m) => (!st.methSel || st.methSel.has(m.key)) && E.some((e) => e.it === one.name && st.trials.has(e.trial) && js.some((j) => J(e, j) && J(e, j).m[m.key])));
      its = ms.map(() => one); mth = ms.map((m) => m.key);
      heads = ms.map((m) => `<div class=mch style="color:${METHC[m.key] || "inherit"}">${m.label} <span style="font-weight:400;opacity:.7">· ${one.label}</span></div>`);
    } else if (one) { its = [one]; mth = [st.method]; heads = [`<div class=mch style="color:${one.color}">${one.label}</div>`]; }
    nsel.style.display = one ? "none" : "";
    { const w = root.querySelector("#mcwhat"); if (w) { w.dataset.base = w.dataset.base || w.textContent;
        w.textContent = !one ? w.dataset.base : st.by === "meth" ? `one panel per method · ${one.label} (the iteration picked next to Lines)` : `${one.label} (the iteration picked next to Lines)`; } }
    box.style.gridTemplateColumns = `repeat(${Math.max(1, its.length)},minmax(0,1fr))`;
    box.innerHTML = its.map((it, k) => `<div class=mcp>` + (heads ? heads[k] : `<select data-mc=${k} style="color:${it.color}">${ITS.map((i) => `<option value="${i.name}" ${i.name === it.name ? "selected" : ""}>${i.label}${st.its.has(i.name) ? "" : " (not ticked)"}</option>`).join("")}</select>`)
      + (js.map((j) => `<div class=mcrow><div class=p id="mcj_${k}_${j}"></div><div class=mcm>${JDOF[j].map((d) => `<div class=p id="mcm_${k}_${d}"></div>`).join("")}</div></div>`).join("") || "<p class=note>tick a joint</p>") + "</div>").join("");
    box.querySelectorAll("select[data-mc]").forEach((sel) => { sel.onchange = () => { st.mcIts[+sel.dataset.mc] = sel.value; contribPanels(); }; });
    const used = new Set(); let hasIv = false;
    const runs = (it) => E.filter((e) => e.it === it.name && st.trials.has(e.trial));          // the panel's iteration, ticked or not
    const Mo = (e, d) => { const v = (e.R.sides[st.side] || {}).moms; return v && v[d]; };
    const small = (t, y, last) => ({ ...lay(t, y), margin: { l: 40, r: 4, t: 24, b: last ? 34 : 14 }, font: { ...AX().font, size: 12 }, title: { text: t, font: { size: 13 } }, hovermode: "x unified", hoverlabel: HL, showlegend: false,
      xaxis: { title: { text: last ? "% of trial window" : "", font: { size: 11 } }, range: [0, 100], gridcolor: AX().grid, zerolinecolor: AX().zero, showticklabels: !!last } });
    for (const j of js) {
      let ymax = 0;
      const jcfTr = (es, me) => {                                     // the stack of runs es: mean over them
        const G0 = meanGroups(es, (e) => { const g = { ...J(e, j).m[me].groups }; delete g.total; delete g.baseline; return g; });
        const tot = es.map((e) => J(e, j).m[me].jcf).filter(Boolean), iv = es.filter(ivOK).map((e) => e.R.invivo[j]).filter(Boolean);
        const G = foldSmallGroups(G0, tot.length ? mean(tot) : null);     // own colour only above 2 % of the JCF at some instant
        const tr = stackTraces(G, {}, used);
        if (tot.length) { const m = mean(tot); ymax = Math.max(ymax, ...m.filter(Number.isFinite)); tr.push(hoverLine(m, "|JCF|", "BW", G)); }
        if (iv.length) { hasIv = true; const m = mean(iv); ymax = Math.max(ymax, ...m.filter(Number.isFinite));
          tr.push({ x: PCT, y: m, mode: "lines", line: { color: INK(), width: 2, dash: "dash" }, name: "in vivo", hovertemplate: "in vivo %{y:.2f} BW<extra></extra>" }); }
        return tr;
      };
      const per = its.map((it, pk) => {
        const me = mth[pk], es = runs(it).filter((e) => J(e, j) && J(e, j).m[me]);
        // split view (full screen): one stack per participant, each the mean of that participant's runs (2026-12-04)
        const parts = [...new Set(es.map((e) => e.trial))].map((tn) => { const ps = es.filter((e) => e.trial === tn); return { name: `${tn} (n=${ps.length})`, tr: jcfTr(ps, me) }; });
        return [jcfTr(es, me), es.length, parts];
      });
      per.forEach(([tr, n, parts], k) => { const id = `mcj_${k}_${j}`, lyt = { ...small(`${j} JCF (BW) · n=${n}`, "", true), yaxis: { range: [-0.5, ymax * 1.08 || 1], gridcolor: AX().grid, zerolinecolor: AX().zero } };
        P(id, tr, lyt); const el = root.querySelector("#" + id); if (el) el._split = parts.length > 1 ? { sets: parts, layout: lyt } : null; });
      JDOF[j].forEach((d, di) => {
        let lo = 0, hi = 0; const splitM = [];
        const perM = its.map((it, pk) => {
          const me = mth[pk], es = runs(it).filter((e) => Mo(e, d) && Mo(e, d).m[me]);
          const momTr = (ps) => { const Gp = meanGroups(ps, (e) => Mo(e, d).m[me]), tp = stackTraces(Gp, {}, used);
            const idp = ps.map((e) => Mo(e, d).id).filter(Boolean); if (idp.length) tp.push({ ...hoverLine(mean(idp), "inverse dynamics", "N m/kg", Gp), line: { color: INK(), width: 1.8 } });
            return tp; };
          splitM.push([...new Set(es.map((e) => e.trial))].map((tn) => { const ps = es.filter((e) => e.trial === tn); return { name: `${tn} (n=${ps.length})`, tr: momTr(ps) }; }));
          const G = meanGroups(es, (e) => Mo(e, d).m[me]), tr = stackTraces(G, {}, used);
          for (const x of tr) for (const v of x.y) if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
          const id = es.map((e) => Mo(e, d).id).filter(Boolean);
          if (id.length) { const m = mean(id); m.forEach((v) => { if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); } });
            // how well the muscles alone make the inverse-dynamics moment: RMSE and r² per run, then mean (range) over the runs
            const fits = es.map((e) => muscleVsId(Mo(e, d).m[me], Mo(e, d).id)).filter(Boolean);
            const mr = (k, dg) => { const v = fits.map((f) => f[k]).filter(Number.isFinite); if (!v.length) return "–";
              const a = v.reduce((s, x) => s + x, 0) / v.length; return v.length > 1 ? `${a.toFixed(dg)} (${Math.min(...v).toFixed(dg)}–${Math.max(...v).toFixed(dg)})` : a.toFixed(dg); };
            const fitTxt = fits.length ? `muscles vs inverse dynamics · RMSE <b>${mr("rmse", 3)}</b> N m/kg · r² <b>${mr("r2", 2)}</b> · n=${fits.length}<br>` : "";
            tr.push({ ...hoverLine(m, "inverse dynamics", "N m/kg", G), line: { color: INK(), width: 1.8 },
              hovertemplate: `<b>%{x:.0f}% · inverse dynamics %{y:.2f} N m/kg</b><br>${fitTxt}%{text}<extra></extra>` }); }
          return tr;
        });
        const pad = 0.05 * (hi - lo || 1), last = di === JDOF[j].length - 1;
        perM.forEach((tr, k) => { const id = `mcm_${k}_${d}`, lyt = { ...small(`${d.replace("_angle", "").replace("_", " ")} moment (N m/kg)`, "", true), yaxis: { range: [lo - pad, hi + pad], gridcolor: AX().grid, zerolinecolor: AX().zero } };
          P(id, tr, { ...lyt, ...small(`${d.replace("_angle", "").replace("_", " ")} moment (N m/kg)`, "", last), yaxis: lyt.yaxis });
          const el = root.querySelector("#" + id); if (el) el._split = splitM[k] && splitM[k].length > 1 ? { sets: splitM[k], layout: lyt } : null; });
      });
    }
    legend("jleg", used, [["|JCF| / inverse dynamics", ""], ...(hasIv ? [["in vivo (implant)", "d"]] : [])]);
  }

  function ligSection() {
    st.ligOff = st.ligOff || new Set(); st.ligItOff = st.ligItOff || new Set();       // hidden by a click on the ligament legend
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
    { const all = st.its; st.its = new Set([...all].filter((n) => !st.ligItOff.has(n)));       // the iterations hidden in the ligament legend
      try { for (const q of qs) P(`lm_${q}`, curves((e) => (SD(e).ligMoments || {})[q]), lay(`${q}_${st.side} · ligament moment`, "N m")); } finally { st.its = all; } }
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
        if (st.ligOff.has(n)) return;
        const get = (e) => { const L = (SD(e).ligaments || {})[n]; return L && L[key]; };
        const ref = st.mode === "diff" ? (() => { const ys = picked(st.ref).map(get).filter(Boolean); return ys.length ? mean(ys) : null; })() : null;
        its.forEach((it, d) => {
          if (st.mode === "diff" && it.name === st.ref) return;
          if (st.ligItOff.has(it.name)) return;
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
                                name: n.replace(/_[rl]$/, ""), legendgroup: "lig", legendgrouptitle: { text: "ligament" }, showlegend: true, meta: { kind: "lig", key: n }, visible: st.ligOff.has(n) ? "legendonly" : true })),
      ...its.map((it, d) => ({ x: [null], y: [null], mode: "lines", line: { color: it.color || COL[it.name] || LC[d % LC.length], width: 3 },
                               name: it.label, legendgroup: "it", legendgrouptitle: { text: "iteration" }, showlegend: true, meta: { kind: "it", key: it.name }, visible: st.ligItOff.has(it.name) ? "legendonly" : true }))];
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
      // a click on a legend entry (a ligament or an iteration) hides / shows it in EVERY ligament plot, not only this one
      let tries = 0;
      const hookLeg = () => { const el = document.getElementById("ligF"); if (!el || el._ligLeg) return;
        if (!el.on) { if (++tries < 60) setTimeout(hookLeg, 400); return; }
        el._ligLeg = true;
        el.on("plotly_legendclick", (ev) => { const m = ev && ev.data && ev.data[ev.curveNumber] && ev.data[ev.curveNumber].meta;
          if (m && m.key) { const S = m.kind === "lig" ? st.ligOff : st.ligItOff; if (S.has(m.key)) S.delete(m.key); else S.add(m.key); setTimeout(ligSection, 0); }
          return false; });
        el.on("plotly_legenddoubleclick", () => false); };
      hookLeg();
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
    // Lines "per method": the Method buttons become tick boxes, the ticked methods are compared (2026-12-03)
    { if (!st.methSel || !st.methSel.size) st.methSel = new Set(METH.map((m) => m.key));
      const multi = st.by === "meth";
      root.querySelectorAll("header input[name=me]").forEach((x) => { const t = multi ? "checkbox" : "radio";
        if (x.type !== t) x.type = t; x.checked = multi ? st.methSel.has(x.value) : x.value === st.method;
        const l = x.closest("label"); if (l) l.classList.toggle("msq", multi); }); }
    { const sp = root.querySelector("#spread"); if (sp) { sp.value = SPREAD; sp.style.opacity = st.mode === "overlay" ? 0.45 : 1;
        sp.onchange = (ev) => { ev.stopPropagation(); SPREAD = sp.value; draw(); }; } }
    if (st.mode === "diff") st.mode = "mean";
    saveState();
    { const gr = root.querySelector("#grprow"), on = st.by === "grp", hint = root.querySelector("#byhint"), it = groupIt();
      { const ms = root.querySelector("#methit"); if (ms) { ms.style.display = st.by === "it" || (st.by === "grp" && st.gby === "it") ? "none" : ""; if (!st.methIt && it) st.methIt = it; if (st.methIt) ms.value = st.methIt; } }
      if (hint) hint.innerHTML = st.by === "it" ? "" : st.by === "meth" ? `mean ± ${SPREAD_LAB[SPREAD]} over the ticked runs (overlay: every run)`
        : st.by === "part" ? `mean ± ${SPREAD_LAB[SPREAD]} over each one's runs` : "";
      if (gr) { gr.style.display = on ? "flex" : "none";
        if (on) { groupPickers();
          const nU = TRIALS.filter((tn) => st.trials.has(tn)).length, gm = st.grpBy[st.gby];        // by unit: units per group; else every ticked unit can be in each group
          const n = [1, 2, 3].map((g) => (st.gby === "part" ? TRIALS.filter((tn) => gm[tn] === g && st.trials.has(tn)).length : (Object.values(gm).includes(g) ? nU : 0)));
          const np = [[0, 1], [0, 2], [1, 2]].filter(([a, b]) => n[a] >= 2 && n[b] >= 2 && n[a] + n[b] >= 5).length, escG = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
          gr.querySelectorAll("[data-gsw]").forEach((s) => { s.style.color = GRPC[s.dataset.gsw]; });
          gr.querySelector("#spmnote").innerHTML = `shaded where SPM{t} passes its threshold: ${Object.entries(PAIRC).map(([k, c]) => `<span style="background:rgba(${c},.45)">&nbsp;${escG(gName(+k[0]))} vs ${escG(gName(+k[2]))}&nbsp;</span>`).join(" ")}`
            + (np ? "" : ` · <b>no pair can be tested yet</b> (each group needs 2+, a pair 5+ together)`); } } }
    m3runs();
    m3draw();
    grfPlot();
    table();
    contribPanels();
    const dt = st.mode === "diff" ? ` (− ${LAB[st.ref]})` : "";
    const jcfTr = {};
    for (const j of JOINTS) {
      jcfTr[j] = [...curves((e) => J(e, j) && J(e, j).m[st.method] && J(e, j).m[st.method].jcf),
                  ...ivTraces(j), ...litTraces(j)];
      P(`jcf_${j}`, sortedHover(jcfTr[j], "BW"), lay(`${j}${dt}`, "BW"));
      contrib(j);
      P(`mom_${j}`, [...curves((e) => J(e, j) && J(e, j).m[st.method] && J(e, j).m[st.method].mom), ...black((e) => J(e, j) && J(e, j).id, "solid", "ID")], lay(`${COORD[j]}_${st.side}${dt}`, "N m/kg"));
    }
    jcfLegend(jcfTr);
    kinSection(dt);
    setTimeout(() => root.querySelectorAll("#jcfcol .js-plotly-plot, #m3grfplot.js-plotly-plot").forEach((gd) => { try { (gd.offsetParent && Promise.resolve(Plotly.Plots.resize(gd)).catch(() => {})); } catch (e) {} }), 0);
    m3draw();
    // muscles present in any picked run, EMG-mapped first; one row each: act | l/l0 | v | force | moment arm
    const mus = new Map();
    for (const e of E) if (st.its.has(e.it) && st.trials.has(e.trial)) for (const [m, v] of Object.entries((e.R.sides[st.side] || {}).muscles || {})) if (v.act[st.method] || v.nfl) mus.set(m, (mus.get(m) || 0) + (v.emg ? 100 : 1));
    // every muscle can be ticked; the list sorts by EMG (mapped first), or by the peak of the mean activation / fibre
    // length / fibre velocity / force over the picked runs (2026-12-03). Ticks + sort kept per browser
    const MUK = "bioscout.dyn:" + (data.title || "");
    if (!st.musSort) { try { const sv = JSON.parse(localStorage.getItem(MUK) || "null"); if (sv) { st.musSort = sv.sort; st.musOn = new Set(sv.on || []); } } catch (e) { /* no storage */ } }
    st.musSort = st.musSort || "emg";
    const MUq = (e, m) => { const v = (e.R.sides[st.side] || {}).muscles; return v && v[m]; };
    const GET = { act: (v) => v.act && v.act[st.method], nfl: (v) => v.nfl, vel: (v) => v.vel, frc: (v) => v.force && v.force[st.method] };
    const score = (m) => { if (st.musSort === "emg") return mus.get(m) || 0;
      const g = GET[st.musSort], ys = E.filter((e) => st.its.has(e.it) && st.trials.has(e.trial) && MUq(e, m)).map((e) => g(MUq(e, m))).filter(Boolean);
      if (!ys.length) return -Infinity; const mm = mean(ys); return Math.max(...mm.filter(Number.isFinite).map((x) => (st.musSort === "vel" ? Math.abs(x) : x))); };
    const allM = [...mus.keys()], sc = new Map(allM.map((m) => [m, score(m)]));
    const sorted = allM.sort((a, b) => sc.get(b) - sc.get(a) || a.localeCompare(b));
    if (!st.musOn) st.musOn = new Set(sorted.slice(0, 12));
    const saveMus = () => { try { localStorage.setItem(MUK, JSON.stringify({ sort: st.musSort, on: [...st.musOn] })); } catch (e) { /* no storage */ } };
    const list = sorted.filter((m) => st.musOn.has(m));
    { const pk = root.querySelector("#muspick"), fv = (v) => (Number.isFinite(v) ? (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2)) : "–");
      const SL = { emg: "EMG first", act: "activation", nfl: "fibre length", vel: "fibre velocity", frc: "force" };
      pk.innerHTML = `<b>muscles</b> (${list.length}/${sorted.length}) · sort by <select id=mussort>${Object.entries(SL).map(([k, l]) => `<option value=${k} ${k === st.musSort ? "selected" : ""}>${l}${k === "emg" ? "" : " (peak)"}</option>`).join("")}</select>
        <button type=button class=tiny data-mus=top>top 12</button><button type=button class=tiny data-mus=all>all</button><button type=button class=tiny data-mus=none>none</button>
        <div style="display:flex;flex-wrap:wrap;gap:2px 12px;max-height:120px;overflow:auto;margin-top:6px">${sorted.map((m) => `<label style="white-space:nowrap" title="${st.musSort === "emg" ? (mus.get(m) >= 100 ? "has EMG" : "no EMG") : SL[st.musSort] + " peak " + fv(sc.get(m))}"><input type=checkbox data-musc="${m}" ${st.musOn.has(m) ? "checked" : ""}> ${m}${st.musSort === "emg" ? (mus.get(m) >= 100 ? " ·EMG" : "") : ` <span style="opacity:.6">${fv(sc.get(m))}</span>`}</label>`).join("")}</div>`;
      pk.querySelector("#mussort").onchange = (ev) => { ev.stopPropagation(); st.musSort = ev.target.value; saveMus(); draw(); };
      pk.querySelectorAll("[data-mus]").forEach((b) => { b.onclick = (ev) => { ev.stopPropagation(); const k = b.dataset.mus;
        st.musOn = new Set(k === "all" ? sorted : k === "none" ? [] : sorted.slice(0, 12)); saveMus(); draw(); }; });
      pk.querySelectorAll("[data-musc]").forEach((c) => { c.onchange = (ev) => { ev.stopPropagation(); const m = c.dataset.musc;
        if (c.checked) st.musOn.add(m); else st.musOn.delete(m); saveMus(); draw(); }; }); }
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
    if (tog) tog.onclick = () => { hid = !hid; try { localStorage.setItem("bioscout.session.tabhidden", hid ? "1" : "0"); } catch (e) { /* no storage */ } apply(hid); };
    // ... and its right edge drags to any width (double-click: back to automatic); kept per browser (2026-12-02)
    const col = root.querySelector("#tabcol");
    if (box && col && !data.single) {
      const KEY = "bioscout.session.tabwidth", grip = document.createElement("div"); grip.className = "tabgrip"; grip.title = "drag: table width · double-click: automatic";
      col.appendChild(grip);
      const refit = () => { window.dispatchEvent(new Event("resize")); try { m3draw(); } catch (e) { /* no 3D view */ } };
      const setW = (w) => { if (w && innerWidth > 1300) { box.classList.add("tabsized"); box.style.gridTemplateColumns = `${Math.round(w)}px minmax(260px,1fr) minmax(280px,1.15fr)`; }
                            else { box.classList.remove("tabsized"); box.style.gridTemplateColumns = ""; } };
      let w0 = 0; try { w0 = +localStorage.getItem(KEY) || 0; } catch (e) { /* no storage */ }
      setW(w0);
      grip.onpointerdown = (ev) => { ev.preventDefault(); grip.setPointerCapture(ev.pointerId); grip.classList.add("on");
        const x0 = ev.clientX, start = col.getBoundingClientRect().width, max = box.getBoundingClientRect().width - 580;
        grip.onpointermove = (m) => { w0 = Math.max(160, Math.min(max, start + m.clientX - x0)); setW(w0); };
        grip.onpointerup = () => { grip.onpointermove = grip.onpointerup = null; grip.classList.remove("on"); try { localStorage.setItem(KEY, String(Math.round(w0))); } catch (e) { /* no storage */ } refit(); }; };
      grip.ondblclick = () => { w0 = 0; try { localStorage.removeItem(KEY); } catch (e) { /* no storage */ } setW(0); refit(); };
    } }
  // full screen: a button on every plot panel and the 3D view, also on panels drawn later (sections rebuild their plots)
  const addFs = (el) => { if (!el || el.querySelector(":scope > .fsbtn") || !el.requestFullscreen) return;
    const b = document.createElement("button"); b.className = "fsbtn"; b.type = "button"; b.title = "full screen (Esc to leave)"; b.textContent = "⛶";
    b.onclick = (ev) => { ev.stopPropagation(); if (document.fullscreenElement) document.exitFullscreen(); else el.requestFullscreen().catch(() => {}); };
    el.appendChild(b);
    if (el.classList.contains("p")) {                    // on full screen: one subplot per line set (2026-12-03)
      const sb = document.createElement("button"); sb.className = "fsbtn splitbtn"; sb.type = "button"; sb.textContent = "▦ split";
      sb.title = "one subplot per participant / iteration / method / group (whatever the lines are); again to join";
      sb.onclick = (ev) => { ev.stopPropagation(); splitView(el, sb); };
      el.appendChild(sb); } };
  /** the plot of a full-screen panel split into one small plot per line set: traces of one colour are one set
   *  (a band goes with the line drawn after it), each with its own in vivo (meta.iv = its runs' meta.unit) or, when
   *  the in vivo is not per run, every in vivo line; same axes in every subplot */
  function splitView(el, btn) {
    const old = el.querySelector(":scope > .splitbox");
    if (old) { old.querySelectorAll(".js-plotly-plot").forEach((g) => { try { Plotly.purge(g); } catch (e) { /* gone */ } }); old.remove(); btn.textContent = "▦ split"; return; }
    const gd = el.classList.contains("js-plotly-plot") ? el : el.querySelector(".js-plotly-plot"); if (!gd || !gd.data) return;
    if (el._split && el._split.sets.length > 1) {          // stacked contributions: one stack per participant (own mean), same axes
      const Z = el._split, n = Z.sets.length, nc = Math.ceil(Math.sqrt(n * 1.6)), box = document.createElement("div"); box.className = "splitbox";
      box.style.gridTemplateColumns = `repeat(${nc},minmax(0,1fr))`; box.style.gridTemplateRows = `repeat(${Math.ceil(n / nc)},minmax(0,1fr))`;
      el.insertBefore(box, btn); btn.textContent = "▦ join";
      const ttl = ((Z.layout.title || {}).text || "").split(" · n=")[0];
      Z.sets.forEach((S) => { const cell = document.createElement("div"); box.appendChild(cell);
        Plotly.newPlot(cell, S.tr, { ...Z.layout, height: undefined, width: undefined, autosize: true, showlegend: false,
          title: { text: `${ttl} · ${S.name}`, font: { size: 12 } }, margin: { l: 44, r: 8, t: 28, b: 30 },
          xaxis: { ...(Z.layout.xaxis || {}), title: { text: "" }, showticklabels: true } }, { displayModeBar: false, responsive: true }); });
      return; }
    const isIv = (t) => /^in vivo/.test(String(t.name || "")) || (t.meta && t.meta.iv != null);
    const sets = new Map(), ivs = [], loose = []; let pend = [];
    for (const t of gd.data) {
      const col = (t.line || {}).color, w = (t.line || {}).width;
      if (t.fill === "toself") { pend.push(t); continue; }
      if (!t.y || w === 0 || /rgba\(0,\s*0,\s*0,\s*0\)/.test(String(col))) { pend = []; continue; }     // hover helpers
      if (isIv(t)) { ivs.push(t); pend = []; continue; }
      if (!col) { loose.push(t); pend = []; continue; }
      if (!sets.has(col)) sets.set(col, { name: String(t.name || "").replace(/\s*\(n=\d+\)$/, ""), tr: [] });
      const S = sets.get(col); S.tr.push(...pend, t); pend = [];
      if (S.tr.filter((x) => x.fill !== "toself").length > 1) S.name = S.name.split(" · ").slice(0, -1).join(" · ") || S.name; }
    if (sets.size < 2) { btn.textContent = "▦ split (one line set only)"; setTimeout(() => { btn.textContent = "▦ split"; }, 1800); return; }
    let lo = Infinity, hi = -Infinity;
    for (const t of gd.data) for (const v of t.y || []) if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    const n = sets.size, nc = Math.ceil(Math.sqrt(n * 1.6)), box = document.createElement("div"); box.className = "splitbox";
    box.style.gridTemplateColumns = `repeat(${nc},minmax(0,1fr))`; box.style.gridTemplateRows = `repeat(${Math.ceil(n / nc)},minmax(0,1fr))`;
    el.insertBefore(box, btn); btn.textContent = "▦ join";
    const L = gd.layout || {}, ttl = ((L.title || {}).text || "").split("<br>")[0];
    [...sets.values()].forEach((S, k) => {
      const units = new Set(S.tr.map((t) => t.meta && t.meta.unit).filter((u) => u != null));
      let iv = ivs.filter((t) => t.meta && t.meta.iv != null && units.has(t.meta.iv));
      if (!iv.length) iv = ivs.filter((t) => !(t.meta && t.meta.iv != null) || !units.size);
      const cell = document.createElement("div"); box.appendChild(cell);
      Plotly.newPlot(cell, [...S.tr, ...iv, ...loose].map((t) => ({ ...t, showlegend: false, hoverinfo: undefined })), {
        ...L, height: undefined, width: undefined, autosize: true, showlegend: false, shapes: [], annotations: [],
        title: { text: `${ttl} · ${S.name}`, font: { size: 12 } }, margin: { l: 44, r: 8, t: 28, b: 30 },
        xaxis: { ...(L.xaxis || {}), title: { text: "" } }, yaxis: { ...(L.yaxis || {}), range: [Math.min(0, lo), hi * 1.05], autorange: false },
        hovermode: "x unified" }, { displayModeBar: false, responsive: true }); });
  }
  root.querySelectorAll(".p, .m3l").forEach(addFs);
  let fsQ = 0;                                                    // once per frame, however many plots were redrawn
  new MutationObserver(() => { if (!fsQ) fsQ = requestAnimationFrame(() => { fsQ = 0; root.querySelectorAll(".p, .m3l").forEach(addFs); }); }).observe(root, { childList: true, subtree: true });
  document.addEventListener("fullscreenchange", () => setTimeout(() => {
    if (!document.fullscreenElement) root.querySelectorAll(".splitbox").forEach((b) => { const btn = b.parentElement && b.parentElement.querySelector(":scope > .splitbtn");
      b.querySelectorAll(".js-plotly-plot").forEach((g) => { try { Plotly.purge(g); } catch (e) { /* gone */ } }); b.remove(); if (btn) btn.textContent = "▦ split"; });
    // a plot drawn with a fixed height / width (the small moment and GRF panels) does not follow its panel:
    // give the one on full screen the screen's size, and put its own size back when it leaves (2026-12-02)
    const fe = document.fullscreenElement;
    root.querySelectorAll(".js-plotly-plot").forEach((gd) => { try {
      if (gd === fe) { if (!gd._fs0) gd._fs0 = { height: (gd.layout || {}).height ?? null, width: (gd.layout || {}).width ?? null };
        Promise.resolve(Plotly.relayout(gd, { height: Math.max(200, window.innerHeight - 20), width: Math.max(200, window.innerWidth - 20) })).catch(() => {}); }
      else if (gd._fs0) { const o = gd._fs0; delete gd._fs0; Promise.resolve(Plotly.relayout(gd, { height: o.height, width: o.width })).catch(() => {}); }
      else if (gd.offsetParent) Promise.resolve(Plotly.Plots.resize(gd)).catch(() => {});
    } catch (e) { /* gone */ } });
    window.dispatchEvent(new Event("resize")); }, 60));
  // the live page marks the iteration bioscout is running now (a red dot in the table) without rebuilding the page
  // live page (2026-12-07): a red dot on the step running now -- the Method button of the method it computes (SO, CEINMS,
  // MOCO, MEW, CMC, mew variants), else a "running: <step>" tag in the Method row (IK, ID, scaling ...)
  function markSteps() {
    root.querySelectorAll(".stepdot,.steptag").forEach((x) => x.remove());
    const run = [].concat(data.running || []).filter((r) => r && r.step && (!data.single || ITS.some((i) => i.name === r.it)));
    if (!run.length) return;
    const inp = [...root.querySelectorAll("input[name=me]")], esc = (x) => String(x).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const hit = (m, step) => [m.key, m.label].some((w) => w && new RegExp(`(^|[^a-z0-9])${esc(w)}([^a-z0-9]|$)`, "i").test(step.replace(/^[^:]*:\s*/, "")));
    const rest = [];
    for (const r of run) {
      const ms = MALL.filter((m) => hit(m, String(r.step)));
      const tip = `running now: ${r.it} · ${r.trial || ""} · ${r.step}`.replace(/"/g, "&quot;");
      if (!ms.length) { rest.push(tip.slice(13)); continue; }
      for (const m of ms) { const i = inp.find((x) => x.value === m.key); if (i && !i.parentNode.querySelector(".stepdot")) i.insertAdjacentHTML("afterend", `<span class="rundot stepdot" title="${tip}"></span>`); }
    }
    const row = inp.length && inp[0].closest(".row");
    if (row && rest.length) row.insertAdjacentHTML("beforeend", `<span class=steptag style="margin-left:14px;color:#e02424;font-size:12px"><span class=rundot style="width:10px;height:10px"></span>running: ${rest.map((t) => String(t).replace(/^.*·\s*/, "")).join(", ")}</span>`);
  }
  markSteps();
  return { setRunning(r) { const k = (v) => [].concat(v || []).map((x) => `${x.it}|${x.trial}|${x.step}`).join(";"); if (k(r) === k(data.running)) return; data.running = r || null; table(); markSteps(); } };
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
      if (d && d.R) RUN.push({ ses: S, it: tr.it, trial: tr.trial, task: tr.task, engine: tr.engine, R: d.R, obj: { ...d, R: toInstr(d.R, S.side) } });
    } catch (e) { console.warn(S.label, tr.it, tr.trial, e); }
  }
  const ITS = []; for (const S of P.sessions) for (const i of S.iterations) if (!ITS.some((x) => x.name === i.name)) ITS.push({ ...i });
  // OpenSim iterations first, then the pyosim ones, each group by name in natural order (as every session page, 2026-12-02)
  { const py = (i) => ((i.engine || (/_pyosim$/.test(i.name) ? "pyosim" : "opensim")) === "pyosim" ? 1 : 0);
    ITS.sort((a, b) => py(a) - py(b) || a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" })); }
  ITS.forEach((it, k) => { if (!it.color) it.color = PALETTE[k % PALETTE.length]; });
  const METH = [...new Set(RUN.flatMap((r) => Object.entries(r.R.methods || {}).filter(([, ok]) => ok).map(([k]) => k)))];
  // tasks: every task of the project's session.yaml files (trial names, e.g. Gehen, Sitdown, Stairsup), run or not
  const NTR = {}; for (const S of P.sessions) for (const [t, n] of Object.entries(S.tasks || {})) NTR[t] = (NTR[t] || 0) + n;
  const TASKS = [...new Set([...Object.keys(NTR), ...RUN.map((r) => r.task)])].filter(Boolean).sort();
  const NRUN = {}; for (const r of RUN) NRUN[r.task] = (NRUN[r.task] || 0) + 1;
  const first = ["Gehen", "walking"].find((t) => NRUN[t]) || TASKS.find((t) => NRUN[t]) || TASKS[0] || "";
  const st = { method: METH.includes("so") ? "so" : METH[0] || "so", metric: "jcf_rmse", task: first, compare: false,
               its: new Set(ITS.map((i) => i.name)), jf: "all" };
  // instrumented joint (session.yaml instrumented_joint): every value the project's sessions have; "all" = no filter
  const JF = [...new Set(P.sessions.map((S) => String(S.joint || "").trim().toLowerCase()).filter(Boolean))].sort();
  const jfOK = (S) => st.jf === "all" || String(S.joint || "").trim().toLowerCase() === st.jf;
  try { const v = localStorage.getItem("bioscout.project.joint:" + P.title); if (v && JF.includes(v)) st.jf = v; } catch (e) { /* no storage */ }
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
  // "good" limit of each metric, for the dot in front of a trial (its best iteration reaches the limit: green, else
  // red); editable next to Metric and kept per browser. The peak has no good / bad.
  const GOOD0 = { jcf_rmse: 0.5, jcf_r2: 0.75, mom_rmse: 0.1, mom_r2: 0.9, emg_rmse: 0.2, emg_r2: 0.5 };
  st.good = { ...GOOD0 };
  // trials unticked in "Best iteration per trial": left out of every mean on the page (tables, plots, summary); kept per browser
  const rid = (r) => `${r.ses.label}|${r.task}|${r.trial}`;
  st.off = new Set();
  try { const o = JSON.parse(localStorage.getItem("bioscout.project.off:" + P.title) || "[]"); if (Array.isArray(o)) st.off = new Set(o); } catch (e) { /* no storage */ }
  try { const g = JSON.parse(localStorage.getItem("bioscout.project.good:" + P.title) || "null");
    if (g) for (const k of Object.keys(GOOD0)) if (Number.isFinite(+g[k])) st.good[k] = +g[k]; } catch (e) { /* no storage */ }
  /** the session page's data: participants as its "trials"; one task, or iteration × task when comparing tasks */
  function pageData() {
    const subj = (S) => S.label.split("/")[0];
    const its = [], trials = [];
    if (st.compare) {
      let k = 0;
      for (const it of ITS) for (const t of TASKS) if (RUN.some((r) => r.it === it.name && r.task === t && jfOK(r.ses)))
        its.push({ name: `${it.name}|${t}`, label: `${it.label} · ${t}`, color: PALETTE[k++ % PALETTE.length], actuators: it.actuators || "", meshz: (P.meshz || {})[it.name] });
      for (const r of RUN) if (jfOK(r.ses) && !st.off.has(rid(r))) trials.push({ it: `${r.it}|${r.task}`, trial: subj(r.ses), uid: `${subj(r.ses)} ${r.trial}`, task: r.task, obj: r.obj });
    } else {
      for (const it of ITS) if (RUN.some((r) => r.it === it.name && r.task === st.task && jfOK(r.ses))) its.push({ ...it, meshz: (P.meshz || {})[it.name] });
      for (const r of RUN) if (r.task === st.task && jfOK(r.ses) && !st.off.has(rid(r))) trials.push({ it: r.it, trial: subj(r.ses), uid: `${subj(r.ses)} ${r.trial}`, task: r.task, obj: r.obj });
    }
    return { title: P.title, heading: `project summary · ${st.compare ? "tasks compared" : st.task}`, runsLabel: "runs: iteration × participant × trial",
             side: "r", joint: st.jf === "all" ? "" : st.jf, iterations: its, trials, noLinks: true, noThick: true, trialsLabel: "Participants", noTrialButtons: true, sideLabels: { r: "instrumented", l: "other side" }, intro: [], notes: "", literature: P.literature || null };
  }
  function tables(sec) {
    const [mlab, get, lowGood] = MET[st.metric];
    // only the participants ticked in the frozen header; unticked trials stay listed (to tick them back) but count nowhere
    const pin = [...root.querySelectorAll("header input[data-g=tr]")], onP = new Set(pin.filter((x) => x.checked).map((x) => x.value));
    // a participant is hidden only when its header button is UNticked: one whose trials are all unticked here has no
    // button (the page leaves it out), and must stay listed so its trials can be ticked back (2026-12-03)
    const offP = new Set(pin.filter((x) => !x.checked).map((x) => x.value));
    const shown = RUN.filter((r) => st.its.has(r.it) && (st.compare || r.task === st.task) && jfOK(r.ses) && !offP.has(r.ses.label.split("/")[0]));
    const runs = shown.filter((r) => !st.off.has(rid(r)));
    const val = new Map(shown.map((r) => [r, get(runFit(r.R, st.method, r.ses.side), jointOf(r.ses))]));
    const its = ITS.filter((i) => st.its.has(i.name) && shown.some((r) => r.it === i.name));
    const better = (a, b) => (lowGood ? a < b : a > b);
    // cell colour = the metric's "good" limit, the same rule for every method and row (2026-12-02; it used to rank the
    // iterations within a row, so one value could be green in one row and red in another): green within the limit,
    // red outside, stronger the further from it
    const tint = (v) => { const L = st.good[st.metric]; if (!Number.isFinite(v) || lowGood === null || !Number.isFinite(L)) return "";
      const ok = lowGood ? v <= L : v >= L, d = Math.min(1, Math.abs(v - L) / (Math.abs(L) || 1)), a = (0.16 + 0.4 * d).toFixed(3);
      return `background:${ok ? `rgba(44,160,44,${a})` : `rgba(214,39,40,${a})`}`; };
    // colours across each ROW: the iterations compared on the same participant / trial
    const wins = Object.fromEntries(its.map((i) => [i.name, 0])), R1 = [], R2 = [];
    for (const S of P.sessions) {
      const keys = [...new Set(shown.filter((r) => r.ses === S).map((r) => `${r.task}|${r.trial}`))].sort(); if (!keys.length) continue;
      for (const key of keys) {
        const [task, t] = key.split("|"), off = st.off.has(`${S.label}|${task}|${t}`);
        const v = its.map((i) => { const r = shown.find((x) => x.ses === S && x.it === i.name && x.trial === t && x.task === task); return r ? val.get(r) : NaN; });
        let b = -1; v.forEach((x, k) => { if (Number.isFinite(x) && lowGood !== null && (b < 0 || better(x, v[b]))) b = k; });
        if (b >= 0 && !off) wins[its[b].name]++;
        R1.push({ S, task, t, v, b, off });
      }
      if (!runs.some((r) => r.ses === S)) continue;                 // every trial of this participant unticked: no mean row
      R2.push({ S, v: its.map((i) => { const xs = runs.filter((r) => r.ses === S && r.it === i.name).map((r) => val.get(r)).filter(Number.isFinite); return xs.length ? xs.reduce((a, c) => a + c, 0) / xs.length : NaN; }) });
    }
    const col = (R, k) => R.map((x) => x.v[k]);
    // one participant cell per session (merged over its trials); a dot in front of each trial: its best iteration is
    // within the metric's "good" limit (green) or not (red); the trial name opens that iteration's trial page
    const lim = st.good[st.metric], nOf = new Map(); R1.forEach((x) => nOf.set(x.S, (nOf.get(x.S) || 0) + 1));
    const dot = (x) => { if (lowGood === null || !Number.isFinite(lim) || !Number.isFinite(x)) return `<span class=gdot style="background:transparent;border:1px solid var(--line)" title="no value to judge"></span>`;
      const ok = lowGood ? x <= lim : x >= lim;
      return `<span class=gdot style="background:${ok ? "#2ca02c" : "#d62728"}" title="best iteration ${fmt(x)}: ${ok ? "within" : "outside"} the good limit (${lowGood ? "≤" : "≥"} ${lim})"></span>`; };
    // g = green dot, r = red dot, n = nothing to judge: what the "use: green / red" buttons go by
    const qOf = (x) => (lowGood === null || !Number.isFinite(lim) || !Number.isFinite(x)) ? "n" : ((lowGood ? x <= lim : x >= lim) ? "g" : "r");
    const base = (S) => String(S.href || "").replace(/[^/]*$/, "");
    let lastS = null;
    // engine that produced the best run of this trial (2026-12-02): the run's own timing.json, else its iteration's engine
    const engOf = (r) => { if (!r) return "–"; const i = (r.ses.iterations || []).find((x) => x.name === r.it) || {};
      return r.engine || r.R?.engine || i.engine || (/_pyosim$/.test(r.it) ? "pyosim" : "opensim"); };
    const rows = R1.map(({ S, task, t, v, b, off }) => {
      const first = S !== lastS; lastS = S;
      const k0 = b >= 0 ? b : v.findIndex(Number.isFinite), itn = (its[k0 >= 0 ? k0 : 0] || {}).name;
      const run = shown.find((x) => x.ses === S && x.trial === t && x.task === task && (k0 < 0 || x.it === itn));
      const href = run ? `${base(S)}3_iterations/${encodeURIComponent(run.it)}/${encodeURIComponent(t)}/summary.html` : "";
      const use = `<input type=checkbox data-use="${esc(`${S.label}|${task}|${t}`)}" data-q="${qOf(b >= 0 ? v[b] : NaN)}" ${off ? "" : "checked"} title="use this trial in the means (tables, plots and summary below)" style="margin:0 6px 0 0;vertical-align:middle">`;
      return `<tr class="${first ? "pfirst" : ""}${off ? " trialoff" : ""}">${first ? `<td rowspan=${nOf.get(S)} class=pcell><a href="${esc(S.href)}" target=_blank>${esc(S.label)}</a><br><span class=mut>${jointOf(S)} ${S.side}</span></td>` : ""}
          <td style="text-align:left;white-space:nowrap">${use}${dot(b >= 0 ? v[b] : NaN)}${href ? `<a href="${esc(href)}" target=_blank title="trial summary (${esc(run.it)})">${esc(t)}</a>` : esc(t)}${st.compare ? ` <span class=mut>${esc(task)}</span>` : ""}</td>
          <td style="text-align:left;white-space:nowrap">${b >= 0 ? `<span class=sw style="background:${its[b].color}"></span>${esc(its[b].label)}` : "–"}</td><td class=mut style="text-align:left">${esc(engOf(run))}</td>${v.map((x, k) => `<td style="${tint(x, v)}${k === b ? ";font-weight:700" : ""}">${fmt(x)}</td>`).join("")}</tr>`; });
    const per = R2.map(({ S, v }) => `<tr><td><a href="${esc(S.href)}" target=_blank>${esc(S.label)}</a> <span class=mut>${jointOf(S)} ${S.side}</span></td>${v.map((x) => `<td style="${tint(x, v)}">${fmt(x)}</td>`).join("")}</tr>`);
    const all = its.map((i) => { const xs = runs.filter((r) => r.it === i.name).map((r) => val.get(r)).filter(Number.isFinite); return xs.length ? xs.reduce((a, c) => a + c, 0) / xs.length : NaN; });
    let ba = -1; all.forEach((x, k) => { if (Number.isFinite(x) && lowGood !== null && (ba < 0 || better(x, all[ba]))) ba = k; });
    const H = (first) => `<tr>${first}${its.map((i) => `<th title="${esc(i.label)}"><span class=sw style="background:${i.color}"></span>${esc(i.label)}</th>`).join("")}</tr>`;
    // keep where each table was scrolled (and the page) across the re-render: a tick used to jump to the first row (2026-12-03)
    const _pb = sec.querySelector("#pbody"), _sc = [..._pb.querySelectorAll(".tabscroll")].map((x) => [x.scrollTop, x.scrollLeft]), _wy = window.scrollY;
    requestAnimationFrame(() => { _pb.querySelectorAll(".tabscroll").forEach((x, k) => { if (_sc[k]) { x.scrollTop = _sc[k][0]; x.scrollLeft = _sc[k][1]; } }); window.scrollTo(window.scrollX, _wy); });
    sec.querySelector("#pbody").innerHTML = `<div class=pgrid>
      <div><h3>Best iteration per trial <span class=usepick style="font-weight:400;font-size:12px;margin-left:14px">use
        ${[["all", "all", "tick every trial"], ["g", "green", "tick only the trials with a green dot (best iteration within the good limit)"], ["r", "red", "tick only the trials with a red dot (best iteration outside the good limit)"], ["none", "none", "untick every trial"]]
          .map(([k, lab, tip]) => `<button type=button data-usepick="${k}" title="${tip}" style="font:inherit;padding:1px 9px;margin-left:4px;border-radius:999px;cursor:pointer;border:1px solid var(--line);background:transparent;color:inherit">${k === "g" ? '<span class=gdot style="background:#2ca02c"></span>' : k === "r" ? '<span class=gdot style="background:#d62728"></span>' : ""}${lab}</button>`).join("")}
        ${plotsStale ? `<button type=button data-replot=1 title="the tables already follow your ticks; this redraws the summary and every plot below with them" style="font:inherit;font-weight:700;padding:2px 12px;margin-left:14px;border-radius:999px;cursor:pointer;border:1px solid #e0a020;background:#e0a020;color:#111">update plots</button> <span class=mut>plots below still show the earlier selection</span>` : ""}</span></h3>
      <div class=tabscroll>${"<table>" + H("<th>participant</th><th style=\"text-align:left\">trial</th><th style=\"text-align:left\">best</th><th style=\"text-align:left\" title=\"engine that ran the best iteration of this trial\">engine</th>")}${rows.join("") || `<tr><td colspan=9>no runs for this choice</td></tr>`}
        <tr class=sum><td colspan=4><b>trials won</b></td>${its.map((i) => `<td><b>${wins[i.name]}</b></td>`).join("")}</tr></table></div></div>
      <div><h3>Mean per participant</h3>
      <div class=tabscroll>${"<table>" + H("<th>participant</th>")}${per.join("")}
        <tr class=sum><td><b>all participants</b></td>${all.map((x, k) => `<td style="${tint(x, all)}${k === ba ? ";font-weight:800" : ""}">${fmt(x)}</td>`).join("")}</tr></table></div></div></div>`;
    sec.querySelectorAll("#pbody table").forEach((tb, k) => colResize(tb, `bioscout.colw:${P.title}:fit${k}`));
  }
  // ticking trials: the two tables answer at once; the sections below (every plot of the page: the slow part) are
  // redrawn when "update plots" is pressed, so any number of ticks costs one redraw (2026-12-02)
  let plotsStale = false;
  async function render() {
    plotsStale = false;
    const y = scrollY, inner = document.createElement("div"); root.replaceChildren(inner);   // a fresh root: no doubled handlers
    const pd = pageData();
    if (pd.trials.length) await sessionPage(pd, inner);
    else inner.innerHTML = `<style>${CSS}</style><header><h1>${esc(P.title)} — project summary · ${esc(st.task)}</h1></header><p class=note style="margin:12px 18px">no results for ${esc(st.task)}${st.jf === "all" ? "" : " · instrumented joint " + esc(st.jf)} yet: ${NTR[st.task] || 0} trial(s) in the session.yaml files, none simulated. Pick another task.</p>`;
    const sec = document.createElement("section"); sec.className = "projsec";
    sec.innerHTML = `<style>.projsec .tabscroll{max-height:42vh;overflow:auto;margin:4px 0;border:1px solid var(--line)} .projsec .tabscroll table{margin:0}
      .projsec .tabscroll tr:first-child th{position:sticky;top:0;z-index:2} .projsec .mut{color:var(--mute);font-weight:400;font-size:12px} .projsec tr.sum td{border-top:2px solid var(--mute)}
      .projsec .tabscroll a{color:var(--fg);text-decoration:underline dotted} .projsec h3{font-size:15px;margin:8px 0 2px}
      .pgrid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:14px;padding:0 18px} @media (max-width:1200px){.pgrid{grid-template-columns:1fr}}
      .pctl{margin:4px 18px;display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center}
      .gdot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:middle;box-sizing:border-box}
      .projsec td.pcell{vertical-align:top;white-space:nowrap} .projsec tr.trialoff > td:not(.pcell){opacity:.4} .projsec tr.pfirst > td{border-top:2px solid var(--line)}</style>
      <h2>Participants: fit per trial</h2>
      <div class=pctl><b>Task</b><select id=pt>${TASKS.map((t) => `<option value="${esc(t)}" ${t === st.task && !st.compare ? "selected" : ""}>${esc(t)} (${NTR[t] || 0} trials, ${NRUN[t] || 0} runs)</option>`).join("")}<option value="__cmp" ${st.compare ? "selected" : ""}>compare tasks</option></select>
        <b>Metric</b><select id=pm>${Object.entries(MET).map(([k, [l]]) => `<option value=${k} ${k === st.metric ? "selected" : ""}>${l}</option>`).join("")}</select>
        <span id=pgbox><b title="limit for the green / red dot in front of each trial: the trial's best iteration reaches it or not">good</b> <span id=pgop></span> <input id=pg type=number step=0.05 style="width:64px"></span></div>
      <div id=pbody></div>`;
    const hdr = inner.querySelector("header"); if (hdr) hdr.after(sec); else inner.prepend(sec);
    // the Task pick lives in the frozen header (it changes everything below); the table section keeps metric + method
    const tsel = sec.querySelector("#pt"), tlab = tsel && tsel.previousElementSibling;
    if (hdr && tsel) { const box = document.createElement("span"); box.className = "ptask"; box.style.cssText = "display:inline-flex;gap:6px;align-items:center;margin-right:18px";
      if (tlab) box.appendChild(tlab); box.appendChild(tsel);
      // instrumented joint: all / each value of the sessions' instrumented_joint (buttons, in the frozen header next to Task)
      if (JF.length > 1) { const jb = document.createElement("span"); jb.className = "pjoint"; jb.style.cssText = "display:inline-flex;gap:4px;align-items:center;margin-left:8px";
        jb.innerHTML = `<b title="session.yaml instrumented_joint: show only the participants with that implant">Instrumented joint</b>` + ["all", ...JF].map((v) => { const n = P.sessions.filter((S) => v === "all" || String(S.joint || "").trim().toLowerCase() === v).length;
          return `<button type=button data-pj="${esc(v)}" title="${n} session(s)" style="font:inherit;font-size:12px;padding:2px 10px;border-radius:999px;cursor:pointer;border:1px solid var(--line);${v === st.jf ? "background:var(--accent,#1d3b53);color:var(--on,#fff);border-color:var(--accent,#1d3b53)" : "background:var(--panel);color:var(--fg)"}">${esc(v)}</button>`; }).join("");
        jb.querySelectorAll("button").forEach((b) => { b.onclick = () => { st.jf = b.dataset.pj; try { localStorage.setItem("bioscout.project.joint:" + P.title, st.jf); } catch (e) { /* no storage */ } render(); }; });
        box.appendChild(jb); }
      const row = hdr.querySelector(".row") || hdr.querySelector("div") || hdr; row.prepend(box); }
    if (tsel) tsel.onchange = (e) => { st.compare = e.target.value === "__cmp"; if (!st.compare) st.task = e.target.value; render(); };
    // a trial ticked / unticked: every mean changes -> rebuild the page (stopped here: the old page below must not redraw)
    sec.addEventListener("change", (ev) => { const el = ev.target; if (!el || !el.dataset || el.dataset.use === undefined) return;
      ev.stopPropagation(); if (el.checked) st.off.delete(el.dataset.use); else st.off.add(el.dataset.use);
      try { localStorage.setItem("bioscout.project.off:" + P.title, JSON.stringify([...st.off])); } catch (e) { /* no storage */ }
      plotsStale = true; tables(sec); });
    // "use all / green / red / none": tick the listed trials by their dot in one go (the trials of hidden participants keep their state)
    sec.addEventListener("click", (ev) => { const rb = ev.target && ev.target.closest ? ev.target.closest("button[data-replot]") : null;
      if (rb) { rb.textContent = "updating ..."; rb.disabled = true; setTimeout(render, 30); return; }
      const b = ev.target && ev.target.closest ? ev.target.closest("button[data-usepick]") : null; if (!b) return;
      const k = b.dataset.usepick;
      sec.querySelectorAll("input[data-use]").forEach((c) => { const on = k === "all" ? true : k === "none" ? false : c.dataset.q === k;
        if (on) st.off.delete(c.dataset.use); else st.off.add(c.dataset.use); });
      try { localStorage.setItem("bioscout.project.off:" + P.title, JSON.stringify([...st.off])); } catch (e) { /* no storage */ }
      plotsStale = true; tables(sec); });
    // the tables follow the Participants ticked in the frozen header
    inner.addEventListener("change", (ev) => { const el = ev.target; if (el && el.dataset && el.dataset.g === "tr" && el.closest("header")) tables(sec); });
    const syncGood = () => { const lg = MET[st.metric][2], box = sec.querySelector("#pgbox"), inp = sec.querySelector("#pg");
      box.style.display = lg === null ? "none" : ""; sec.querySelector("#pgop").textContent = lg ? "≤" : "≥"; inp.value = st.good[st.metric] ?? ""; };
    syncGood();
    sec.querySelector("#pg").onchange = (e) => { const v = parseFloat(e.target.value); if (!Number.isFinite(v)) return; st.good[st.metric] = v;
      try { localStorage.setItem("bioscout.project.good:" + P.title, JSON.stringify(st.good)); } catch (err) { /* no storage */ } tables(sec); };
    sec.querySelector("#pm").onchange = (e) => { st.metric = e.target.value; syncGood(); tables(sec); };
    // Method: the frozen header's buttons drive the tables too (no second pick above the table, 2026-12-02)
    { const mr = inner.querySelector("header input[name=me]:checked"); if (mr) st.method = mr.value; }
    inner.addEventListener("change", (ev) => { const el = ev.target; if (el && el.name === "me" && el.closest("header")) { st.method = el.value; tables(sec); } });
    tables(sec);
    scrollTo(0, y);
  }
  await render();
}
