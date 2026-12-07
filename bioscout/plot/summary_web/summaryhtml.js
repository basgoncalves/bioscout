/**
 * summaryhtml.js -- THE SINGLE SOURCE, in the Python bioscout package (bioscout/plot/summary_web/).
 * Used by bioscout's summary.html + live page, and by bioscout_web (src/summarysrc.js loads it from
 * jsDelivr at a pinned bioscout commit). Edit it here, never in bioscout_web.
 *
 * 3_iterations/<it>/<trial>/summary.html: one interactive page with every output of a
 * trial (Plotly, loaded from cdnjs when the page opens):
 *
 *   1. vertical GRF + hip / knee / ankle angles (with the IK marker RMSE of the markers around each joint)
 *   2. pelvis residual forces and moments + total joint contact force of hip / knee / ankle
 *   3. joint moments: inverse dynamics vs the muscles' moment (force x moment arm), split by muscle group
 *   4. muscle-group contributions to each joint contact force
 *
 * Buttons on top pick SO, CEINMS or MOCO (a method whose files are missing is greyed out), or Compare,
 * which turns them into ticks to overlay. Right / left side switch.
 *
 * files: {name: text} -- the trial's .sto/.mot by file name, plus "grf.mot", and per method the force,
 * jra and jra_contrib files under the names listed in METHODS.
 */
import { readSto, emgEnvelope, emgColumn } from "./simfigs.js";

export const METHODS = [
  { key: "so", label: "SO", act: "SO_StaticOptimization_activation.sto", force: "SO_StaticOptimization_force.sto", jra: "jra_so.sto", contrib: "jra_so_contrib.sto", mom: "SO_StaticOptimization_moments_contrib.sto" },
  { key: "ceinms", label: "CEINMS", act: "CEINMS_activations.sto", force: "CEINMS_forces.sto", passive: "CEINMS_forces_passive.sto", jra: "jra_ceinms.sto", contrib: "jra_ceinms_contrib.sto" },
  { key: "moco", label: "MOCO", act: "MOCO_activations.sto", force: "MOCO_forces.sto", passive: "MOCO_forces_passive.sto", jra: "jra_moco.sto", contrib: "jra_moco_contrib.sto" },
  // the Python bioscout's other solvers (its live results page, bioscout.plot.live); greyed out when absent
  { key: "mew", label: "MEW", act: "MEW_activations.sto", force: "MEW_forces.sto", passive: "MEW_forces_passive.sto", jra: "jra_mew.sto", contrib: "jra_mew_contrib.sto" },
  { key: "cmc", label: "CMC", act: "CMC_activations.sto", force: "CMC_forces.sto", jra: "jra_cmc.sto", contrib: "jra_cmc_contrib.sto" },
];
// muscle groups, named as the jra_*_contrib.sto columns
const GROUPS = [
  ["Gluteus_maximus", /^glmax/], ["Gluteus_med+min", /^gl(med|min)/], ["Iliopsoas", /^(iliacus|psoas)/], ["Adductors", /^add|^grac/],
  ["Hamstrings", /^(bflh|bfsh|semimem|semiten)/], ["Rectus_femoris", /^recfem/], ["Vasti", /^vas/], ["Gastrocnemius", /^gas/], ["Soleus", /^soleus/],
  ["Tibialis_anterior", /^tibant/], ["Other_muscles", /./],
];
const groupOf = (m) => GROUPS.find(([, re]) => re.test(m.replace(/_[rl]$/, "")))[0];
const JOINTS = [
  { key: "hip", coord: "hip_flexion", jra: (s) => new RegExp(`^hip_${s}_on_femur_${s}_in_femur_${s}_f[xyz]$`), mk: ["ASI", "PSI", "SACR", "PELV", "GTR", "THI"] },
  { key: "knee", coord: "knee_angle", jra: (s) => new RegExp(`^(tibial_plat_weld|walker_knee|knee)_${s}_on_.*_f[xyz]$|^Lerner_knee_${s}_on_.*_f[xyz]$`), mk: ["THI", "FC", "KNE", "MCO", "LCO", "TIB", "TUTI", "SHANK"] },
  { key: "ankle", coord: "ankle_angle", jra: (s) => new RegExp(`^ankle_${s}_on_talus_${s}_in_talus_${s}_f[xyz]$`), mk: ["TIB", "SHANK", "CAFI", "MAL", "MMA", "LMA", "HEE", "MT", "MET", "TOE"] },
];
const interp = (tx, ty, t) => { const out = new Array(t.length); let k = 0;
  for (let i = 0; i < t.length; i++) { while (k < tx.length - 2 && tx[k + 1] < t[i]) k++; const a = tx[k], b = tx[k + 1] ?? a, f = b > a ? Math.min(1, Math.max(0, (t[i] - a) / (b - a))) : 0; out[i] = ty[k] + f * ((ty[k + 1] ?? ty[k]) - ty[k]); }
  return out; };
const r3 = (a) => a.map((v) => (Number.isFinite(v) ? +v.toFixed(3) : null));

/** -> the data the page draws (both sides), or null without IK. */
const MOMENT_DOFS = ["hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "knee_adduction", "ankle_angle", "subtalar_angle"];   // knee_adduction: models that have it (2026-12-03)
const MA_COORDS = ["hip_flexion", "hip_adduction", "hip_rotation", "knee_angle", "knee_adduction", "ankle_angle", "subtalar_angle"];
export const MA_COLORS = { hip_flexion: "#1f77b4", hip_adduction: "#2ca02c", hip_rotation: "#9467bd", knee_angle: "#d62728", knee_adduction: "#e377c2", ankle_angle: "#ff7f0e", subtalar_angle: "#8c564b" };
const KEY_MUSCLES = ["glmax1", "glmed1", "iliacus", "addlong", "recfem", "vaslat", "vasmed", "bflh", "semiten", "gasmed", "soleus", "tibant"];
/** The model's bones as shaded triangles (painter's algorithm on the 2D canvas). Shared by the trial
 *  page, the live page and the session page; written without template literals because the trial page
 *  inlines this function's source. g = 2D context, pr = the caller's projection ([x, y, z] in ground ->
 *  [sx, sy, depth], larger depth = nearer), B = {body: [x[], y[], z[]]}, Q = {body: [qw[], qx[], qy[], qz[]]},
 *  M = {body: {v: [0.1 mm ...], f: [...]}} (plot/meshpack.py), i = frame. Returns false when nothing was drawn.
 *  tint = [r, g, b] colours every bone (else right / left / centre shades); collect = an array that takes the
 *  triangles instead of painting them (draw3dMulti: several models sorted together). */
export function drawBones(g, pr, B, Q, M, i, tint, collect) {
  if (!M || !Q || !B) return false;
  var tris = [], Lx = 0.38, Ly = 0.82, Lz = 0.43;
  for (var b in M) {
    var m = M[b], Bp = B[b], q = Q[b]; if (!m || !Bp || !q || !m.v || !m.v.length) continue;
    if (!m._v) { m._v = Float32Array.from(m.v, function (x) { return x * 1e-4; }); m._f = Uint32Array.from(m.f);
      m._s = new Float32Array(m._v.length); m._w = new Float32Array(m._v.length); }
    var w = q[0][i], x = q[1][i], y = q[2][i], z = q[3][i], n = Math.hypot(w, x, y, z) || 1; w /= n; x /= n; y /= n; z /= n;
    var r00 = 1 - 2 * (y * y + z * z), r01 = 2 * (x * y - w * z), r02 = 2 * (x * z + w * y),
        r10 = 2 * (x * y + w * z), r11 = 1 - 2 * (x * x + z * z), r12 = 2 * (y * z - w * x),
        r20 = 2 * (x * z - w * y), r21 = 2 * (y * z + w * x), r22 = 1 - 2 * (x * x + y * y);
    var px = Bp[0][i], py = Bp[1][i], pz = Bp[2][i], V = m._v, S = m._s, W = m._w, k, nv = V.length / 3;
    if (!isFinite(px + py + pz + w)) continue;
    for (k = 0; k < nv; k++) {
      var vx = V[3 * k], vy = V[3 * k + 1], vz = V[3 * k + 2];
      var X = r00 * vx + r01 * vy + r02 * vz + px, Y = r10 * vx + r11 * vy + r12 * vz + py, Z = r20 * vx + r21 * vy + r22 * vz + pz;
      W[3 * k] = X; W[3 * k + 1] = Y; W[3 * k + 2] = Z;
      var s = pr([X, Y, Z]); S[3 * k] = s[0]; S[3 * k + 1] = s[1]; S[3 * k + 2] = s[2];
    }
    var end = b.slice(-2), col = tint || (end === "_r" ? [238, 212, 198] : end === "_l" ? [200, 214, 238] : [232, 226, 208]), F = m._f;
    for (k = 0; k < F.length; k += 3) {
      var a = 3 * F[k], c = 3 * F[k + 1], d = 3 * F[k + 2];
      var ux = W[c] - W[a], uy = W[c + 1] - W[a + 1], uz = W[c + 2] - W[a + 2], tx = W[d] - W[a], ty = W[d + 1] - W[a + 1], tz = W[d + 2] - W[a + 2];
      var nx = uy * tz - uz * ty, ny = uz * tx - ux * tz, nz = ux * ty - uy * tx, nl = Math.hypot(nx, ny, nz) || 1;
      var sh = 0.32 + 0.68 * Math.abs(nx * Lx + ny * Ly + nz * Lz) / nl;
      tris.push([(S[a + 2] + S[c + 2] + S[d + 2]) / 3, S[a], S[a + 1], S[c], S[c + 1], S[d], S[d + 1],
                 "rgb(" + Math.round(col[0] * sh) + "," + Math.round(col[1] * sh) + "," + Math.round(col[2] * sh) + ")"]);
    }
  }
  if (!tris.length) return false;
  if (collect) { for (var c2 = 0; c2 < tris.length; c2++) collect.push(tris[c2]); return true; }   // the caller sorts and paints (several models)
  tris.sort(function (p, q) { return p[0] - q[0]; });
  g.lineWidth = 0.6; g.lineJoin = "round";
  for (var j = 0; j < tris.length; j++) { var T = tris[j]; g.fillStyle = T[7]; g.strokeStyle = T[7];
    g.beginPath(); g.moveTo(T[1], T[2]); g.lineTo(T[3], T[4]); g.lineTo(T[5], T[6]); g.closePath(); g.fill(); g.stroke(); }
  return true;
}

/** Draw the model (body origins in ground) into a canvas: the session page's 3D view.
 *  B = {body: [x[], y[], z[]]}, i = frame, o = {yaw, pitch, zoom, side, fg, grid, label}. */
export function draw3d(c, B, i, o = {}) {
  const dpr = devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight; if (!W || !H || !B) return;
  if (c.width !== W * dpr || c.height !== H * dpr) { c.width = W * dpr; c.height = H * dpr; }
  const g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const at = (b) => (B[b] ? [B[b][0][i], B[b][1][i], B[b][2][i]] : null), fg = o.fg || "#ddd", gr = o.grid || "#444";
  const pel = at("pelvis") || [0, 1, 0], cx = pel[0], cz = pel[2], sc = Math.min(W, H) / 2.3 * (o.zoom || 1);
  const yaw = o.yaw ?? -0.9, pit = o.pitch ?? 0.25, cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pit), sp = Math.sin(pit);
  const pr = (p) => { const x = p[0] - cx, y = p[1] - 0.85, z = p[2] - cz, X = cy * x + sy * z, Z = -sy * x + cy * z; return [W / 2 + X * sc, H / 2 - (cp * y - sp * Z) * sc, sp * y + cp * Z]; };
  const line = (a, b, col, w) => { if (!a || !b) return; const p = pr(a), q = pr(b); g.strokeStyle = col; g.lineWidth = w; g.lineCap = "round"; g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke(); };
  g.globalAlpha = 0.35; const gx = Math.round(cx), gz = Math.round(cz);
  for (let u = -3; u <= 3; u += 0.5) { line([gx + u, 0, gz - 3], [gx + u, 0, gz + 3], gr, 1); line([gx - 3, 0, gz + u], [gx + 3, 0, gz + u], gr, 1); }
  g.globalAlpha = 1;
  // ground reaction force: an arrow from its point of application, 0.45 m per body weight (as on the trial page)
  const grf = () => { for (const pl of o.grf || []) { const F = [pl.F[0][i], pl.F[1][i], pl.F[2][i]], P0 = [pl.P[0][i], pl.P[1][i] || 0, pl.P[2][i]]; if (!(F[1] > 20)) continue;
    const bwN = (o.mass || 75) * 9.81, k = 0.45 / bwN, P1 = [P0[0] + F[0] * k, P0[1] + F[1] * k, P0[2] + F[2] * k]; line(P0, P1, "#2ca02c", 4);
    const q = pr(P1); g.fillStyle = "#2ca02c"; g.beginPath(); g.arc(q[0], q[1], 5, 0, 7); g.fill(); g.font = "11px system-ui"; g.fillText((Math.hypot(F[0], F[1], F[2]) / bwN).toFixed(2) + " BW", q[0] + 8, q[1]); } };
  if (o.meshes && o.Q && (drawBones(g, pr, B, o.Q, o.meshes, i) || o.bonesOnly)) { grf(); if (o.label) { g.fillStyle = fg; g.font = "12px system-ui"; g.fillText(o.label, 10, 18); } return; }
  const tor = at("torso");
  if (tor) { line(pel, tor, "#b9b4a8", 9); const top = [tor[0] + (tor[0] - pel[0]) * 3.2, tor[1] + 0.42, tor[2] + (tor[2] - pel[2]) * 3.2]; line(tor, top, "#b9b4a8", 9);
    const h = pr([top[0], top[1] + 0.13, top[2]]); g.fillStyle = "#b9b4a8"; g.beginPath(); g.arc(h[0], h[1], 0.1 * sc, 0, 7); g.fill(); }
  const chain = (sd) => ["pelvis", "femur_" + sd, "tibia_" + sd, "talus_" + sd, "calcn_" + sd, "toes_" + sd].filter((b) => B[b]);
  const legs = ["r", "l"].sort((a, b) => (at("femur_" + a) ? pr(at("femur_" + a))[2] : 0) - (at("femur_" + b) ? pr(at("femur_" + b))[2] : 0));
  for (const sd of legs) { const ch = chain(sd), col = sd === "r" ? "#c0392b" : "#2f7bd6";
    for (let k = 1; k < ch.length; k++) line(at(ch[k - 1]), at(ch[k]), col, k < 3 ? 8 : 6);
    for (const b of ch.slice(1)) { const p = pr(at(b)); g.fillStyle = fg; g.beginPath(); g.arc(p[0], p[1], 3.2, 0, 7); g.fill(); } }
  grf();
  if (o.label) { g.fillStyle = fg; g.font = "12px system-ui"; g.fillText(o.label, 10, 18); }
}

/** Several models in one view (the session page's highlighted runs): models = [{B, Q, meshes, color: "#rrggbb",
 *  tint: [r, g, b], grf, mass, dz (lateral offset, m), bonesOnly, label}], i = frame, o as draw3d. */
export function draw3dMulti(c, models, i, o = {}) {
  const dpr = devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight; if (!W || !H || !models.length) return;
  if (c.width !== W * dpr || c.height !== H * dpr) { c.width = W * dpr; c.height = H * dpr; }
  const g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const fg = o.fg || "#ddd", gr = o.grid || "#444", B0 = models[0].B, pel0 = B0.pelvis ? [B0.pelvis[0][i], B0.pelvis[1][i], B0.pelvis[2][i]] : [0, 1, 0];
  const mid = models.reduce((a, m) => a + (m.dz || 0), 0) / models.length, cx = pel0[0], cz = pel0[2] + mid, sc = Math.min(W, H) / 2.3 * (o.zoom || 1);
  const yaw = o.yaw ?? -0.9, pit = o.pitch ?? 0.25, cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pit), sp = Math.sin(pit);
  const prAt = (dz) => (p) => { const x = p[0] - cx, y = p[1] - 0.85, z = p[2] + dz - cz, X = cy * x + sy * z, Z = -sy * x + cy * z; return [W / 2 + X * sc, H / 2 - (cp * y - sp * Z) * sc, sp * y + cp * Z]; };
  const line = (pr, a, b, col, w) => { if (!a || !b) return; const p = pr(a), q = pr(b); g.strokeStyle = col; g.lineWidth = w; g.lineCap = "round"; g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke(); };
  const pr0 = prAt(0); g.globalAlpha = 0.35; const gx = Math.round(cx), gz = Math.round(cz);
  for (let u = -3; u <= 3; u += 0.5) { line(pr0, [gx + u, 0, gz - 3], [gx + u, 0, gz + 3], gr, 1); line(pr0, [gx - 3, 0, gz + u], [gx + 3, 0, gz + u], gr, 1); }
  g.globalAlpha = 1;
  const tris = [], sticks = [];
  for (const m of models) { const pr = prAt(m.dz || 0);
    if (!(m.meshes && m.Q && (drawBones(g, pr, m.B, m.Q, m.meshes, i, m.tint, tris) || m.bonesOnly))) sticks.push([m, pr]); }
  tris.sort((p, q) => p[0] - q[0]); g.lineWidth = 0.6; g.lineJoin = "round";
  for (const T of tris) { g.fillStyle = T[7]; g.strokeStyle = T[7]; g.beginPath(); g.moveTo(T[1], T[2]); g.lineTo(T[3], T[4]); g.lineTo(T[5], T[6]); g.closePath(); g.fill(); g.stroke(); }
  for (const [m, pr] of sticks) { const at = (b) => (m.B[b] ? [m.B[b][0][i], m.B[b][1][i], m.B[b][2][i]] : null);     // no meshes: a stick figure in the model's colour
    for (const sd of ["r", "l"]) { const ch = ["pelvis", "femur_" + sd, "tibia_" + sd, "talus_" + sd, "calcn_" + sd, "toes_" + sd].filter((b) => m.B[b]);
      for (let k = 1; k < ch.length; k++) line(pr, at(ch[k - 1]), at(ch[k]), m.color || fg, k < 3 ? 7 : 5); }
    if (at("torso")) line(pr, at("pelvis"), at("torso"), m.color || fg, 7); }
  models.forEach((m, k) => { const pr = prAt(m.dz || 0), col = m.color || "#2ca02c";
    for (const pl of m.grf || []) { const F = [pl.F[0][i], pl.F[1][i], pl.F[2][i]], P0 = [pl.P[0][i], pl.P[1][i] || 0, pl.P[2][i]]; if (!(F[1] > 20)) continue;
      const bwN = (m.mass || 75) * 9.81, kk = 0.45 / bwN, P1 = [P0[0] + F[0] * kk, P0[1] + F[1] * kk, P0[2] + F[2] * kk]; line(pr, P0, P1, col, 4);
      const q = pr(P1); g.fillStyle = col; g.beginPath(); g.arc(q[0], q[1], 5, 0, 7); g.fill(); g.font = "11px system-ui"; g.fillText((Math.hypot(F[0], F[1], F[2]) / bwN).toFixed(2) + " BW", q[0] + 8, q[1]); }
    if (m.label) { g.fillStyle = col; g.fillRect(10, 9 + 17 * k, 11, 11); g.fillStyle = fg; g.font = "12px system-ui"; g.fillText(m.label, 27, 19 + 17 * k); } });
}

let D_FLIP = null;
export function summaryData(files, { mass = 0, emgMap = {}, measuredSide = "", emgQuality = {} } = {}) {
  const S0 = (n) => (files[n] ? readSto(files[n]) : null);
  // ONE knee sign convention on every page (2026-12-01): extension positive -- knee angle (flexion < 0),
  // knee moment (extensor > 0) and knee moment arms (vasti / rectus femoris > 0), as in GPK / Lernagopal.
  // Models with flexion-positive knees (Rajagopal, Catelli, Hagen, ...) have every knee_angle quantity
  // negated here, per side: detected from the quadriceps' knee moment arm, else from the IK angle (a
  // walking trial is mostly flexion).
  const KNEE = /(^|\|)knee_angle_([rl])(_moment|_force|_reserve)?(\||$)/, flip = { r: false, l: false };
  for (const s of ["r", "l"]) {
    const A = S0(`_MuscleAnalysis_MomentArm_knee_angle_${s}.sto`), q = ["vaslat", "vasint", "vasmed", "recfem", "vas_lat", "vas_int", "vas_med", "rect_fem"]
      .map((m) => A && (A.col(`${m}_${s}`) || A.col(m))).filter(Boolean);
    if (q.length) { const v = q.flat().filter(Number.isFinite); flip[s] = v.reduce((a, b) => a + b, 0) / (v.length || 1) < 0; continue; }
    const I = S0("joint_angles.mot") || S0("ik.mot"), k = I && I.col(`knee_angle_${s}`);
    if (k) flip[s] = k.reduce((a, b) => a + b, 0) / k.length > 0;
  }
  const neg = (d, test) => {                // negate the columns `test` picks, in place of the reader's col()
    if (!d) return d; const c0 = d.col, memo = new Map();
    d.col = (n) => { if (!test(n)) return c0(n); if (!memo.has(n)) { const v = c0(n); memo.set(n, v && v.map((x) => -x)); } return memo.get(n); };
    return d;
  };
  const S = (n) => {
    const d = S0(n); if (!d || (!flip.r && !flip.l)) return d;
    const ma = n.match(/^_MuscleAnalysis_(MomentArm|Moment)_knee_angle_([rl])\.sto$/);
    if (ma) return flip[ma[2]] ? neg(d, (c) => c !== "time") : d;      // every muscle's knee moment arm / moment
    return neg(d, (c) => { const m = c.match(KNEE); return !!(m && flip[m[2]]); });   // IK angle, ID moment, solver moments
  };
  D_FLIP = flip;
  const ik = S("joint_angles.mot") || S("ik.mot"); if (!ik) return null;
  const id = S("inverse_dynamics.sto"), grf = S("grf.mot"), err = S("ik_marker_errors_all.sto");
  // the analysed window: inverse kinematics may carry a margin either side of what inverse dynamics kept
  const tk = ik.t, inWin = id && id.t.length > 2 ? (x) => x >= id.t[0] - 1e-9 && x <= id.t[id.t.length - 1] + 1e-9 : () => true;
  const t = tk.filter(inWin).length > 2 ? tk.filter(inWin) : tk, t0 = t[0], t1 = t[t.length - 1], bw = mass ? mass * 9.81 : 0;
  const D = { t: r3(t), mass, sides: {}, methods: {}, kneeFlipped: D_FLIP };
  // every IK coordinate (deg, or m for translations), for the session page's joint kinematics tick boxes
  D.kin = Object.fromEntries(ik.cols.filter((c) => c !== "time").map((c) => [c, r3(interp(tk, ik.col(c), t))]));
  if (grf) {
    const keep = grf.t.map((x, i) => (x >= t0 && x <= t1 ? i : -1)).filter((i) => i >= 0), step = Math.max(1, Math.ceil(keep.length / 600)), idx = keep.filter((_, j) => j % step === 0);
    D.grf = { t: r3(idx.map((i) => grf.t[i])), plates: grf.cols.filter((c) => /_vy$/.test(c) && !/moment/.test(c))
      .map((c) => ({ name: c.replace(/^ground_force_/, "plate ").replace(/_vy$/, ""), y: r3(idx.map((i) => grf.col(c)[i] / (bw || 1))) })).filter((p) => p.y.some((v) => Math.abs(v) > (bw ? 0.05 : 20))) };
  }
  if (id) {
    const f = ["pelvis_tx_force", "pelvis_ty_force", "pelvis_tz_force"].filter((c) => id.col(c)), m = ["pelvis_tilt_moment", "pelvis_list_moment", "pelvis_rotation_moment"].filter((c) => id.col(c));
    D.res = { t: r3(id.t), F: f.map((c) => ({ name: c.replace(/^pelvis_|_force$/g, ""), y: r3(id.col(c).map((v) => (bw ? 100 * v / bw : v))) })), M: m.map((c) => ({ name: c.replace(/^pelvis_|_moment$/g, ""), y: r3(id.col(c)) })) };
  }
  const LIG = S("_LigamentMoments.sto");
  // mew variants (muscle_forces/mew_<name>, files "<key>__forces.sto" ...) are methods of their own
  const VAR = [...new Set(Object.keys(files).map((n) => (n.match(/^(mew_[^.]+?)__forces\.sto$/) || [])[1]).filter(Boolean))].sort()
    .map((k) => ({ key: k, label: "MEW " + k.slice(4), act: k + "__activations.sto", force: k + "__forces.sto", passive: k + "__forces_passive.sto",
                   jra: "jra_" + k + ".sto", contrib: "jra_" + k + "_contrib.sto" }));
  const methods = [...METHODS, ...VAR].map((me) => ({ ...me, F: S(me.force), J: S(me.jra), C: S(me.contrib), Mc: me.mom ? S(me.mom) : null }));
  for (const me of methods) D.methods[me.key] = { label: me.label, ok: !!(me.F || me.J) };
  const bp = S("body_positions.sto");
  if (bp) {                                                      // body origins in ground, for the 3D view
    const names = [...new Set(bp.cols.filter((c) => /_x$/.test(c)).map((c) => c.slice(0, -2)))].filter((b) => bp.col(b + "_y") && bp.col(b + "_z"));
    D.bodies = Object.fromEntries(names.map((b) => [b, ["x", "y", "z"].map((a) => r3(interp(bp.t, bp.col(`${b}_${a}`), t)))]));
    // body orientations (quaternions, written at IK) + the model's bone meshes: the 3D view draws the bones
    const bq = S0("body_orientations.sto");
    if (bq) { const Q = Object.fromEntries(names.filter((b) => bq.col(b + "_qw")).map((b) => [b, ["qw", "qx", "qy", "qz"].map((a) => interp(bq.t, bq.col(`${b}_${a}`), t).map((v) => +v.toFixed(4)))]));
      if (Object.keys(Q).length) D.bodyQ = Q; }
    if (D.bodyQ && files["model_meshes.json"]) { try { D.meshes = JSON.parse(files["model_meshes.json"]); } catch (e) { /* stick figure */ } }
  }
  if (grf) {
    D.grf3 = grf.cols.filter((c) => /_vy$/.test(c) && !/moment/.test(c)).map((c) => { const k = c.slice(0, -3), pk = k.replace(/_v?$/, "").replace(/force/, "force") ;
      const f = ["x", "y", "z"].map((a) => grf.col(`${k}_v${a}`)), pp = ["x", "y", "z"].map((a) => grf.col(`${k}_p${a}`));
      return f.every(Boolean) && pp.every(Boolean) ? { F: f.map((v) => r3(interp(grf.t, v, t))), P: pp.map((v) => r3(interp(grf.t, v, t))) } : null; })
      .filter((x) => x && x.F[1].some((v) => v > 20));
  }
  for (const s of ["r", "l"]) {
    const side = { joints: {} };
    for (const J of JOINTS) {
      const q = `${J.coord}_${s}`, o = {};
      if (ik.col(q)) o.angle = r3(interp(tk, ik.col(q), t));
      if (err) {                                                  // RMSE of the markers around this joint (mm)
        const L = s.toUpperCase(), mk = err.cols.filter((c) => c !== "time" && J.mk.some((p) => c.toUpperCase().includes(p)) && (c.toUpperCase().startsWith(L) || (J.key === "hip" && /SACR/i.test(c))));
        const v = mk.flatMap((c) => err.col(c).filter((_, i) => inWin(err.t[i]))).filter(Number.isFinite);
        if (v.length) { o.rmse = +(1000 * Math.sqrt(v.reduce((a, b) => a + b * b, 0) / v.length)).toFixed(1); o.markers = mk;
          o.markerErr = Object.fromEntries(mk.map((c) => [c, r3(interp(err.t, err.col(c), t).map((e) => 1000 * e))])); }
      }
      if (id && id.col(`${q}_moment`)) o.idMoment = r3(interp(id.t, id.col(`${q}_moment`), t).map((v) => (mass ? v / mass : v)));
      const ma = S(`_MuscleAnalysis_MomentArm_${q}.sto`);
      o.m = {};
      for (const me of methods) {
        const r = {};
        if (me.Mc && me.Mc.cols.some((c) => c.startsWith(q + "|"))) {   // the solver's own moments: they add up to ID
          const grp = {};
          for (const c of me.Mc.cols.filter((x) => x.startsWith(q + "|") && !x.endsWith("|ID"))) {
            const mu = c.slice(q.length + 1), g = mu === "reserve" ? "Reserve_actuators" : groupOf(mu), y = interp(me.Mc.t, me.Mc.col(c), t);
            grp[g] = grp[g] || t.map(() => 0); y.forEach((v, i) => { grp[g][i] += v / (mass || 1); });
          }
          r.momGroups = Object.fromEntries(Object.entries(grp).map(([g, y]) => [g, r3(y)]));
          r.momTotal = r3(t.map((_, i) => Object.values(grp).reduce((a, y) => a + y[i], 0)));
          const idc = me.Mc.col(q + "|ID"); if (idc) r.idMoment = r3(interp(me.Mc.t, idc, t).map((v) => v / (mass || 1)));
        } else if (me.F && ma) {                                 // older runs: force x moment arm from the muscle analysis
          const grp = {};
          for (const mu of me.F.cols.filter((c) => c !== "time" && ma.col(c))) {
            const F = interp(me.F.t, me.F.col(mu), t), A = interp(ma.t, ma.col(mu), t);
            if (!A.some((a) => Math.abs(a) > 1e-4)) continue;
            const g = groupOf(mu); grp[g] = grp[g] || t.map(() => 0);
            F.forEach((f, i) => { grp[g][i] += (f * A[i]) / (mass || 1); });
          }
          const rs = me.F.col(`${q}_reserve`); if (rs) grp.Reserve_actuators = interp(me.F.t, rs, t).map((v) => v / (mass || 1));
          r.momGroups = Object.fromEntries(Object.entries(grp).map(([g, y]) => [g, r3(y)]));
          r.momTotal = r3(t.map((_, i) => Object.values(grp).reduce((a, y) => a + y[i], 0)));
        }
        // the model's passive Ligaments (muscle_analysis/_LigamentMoments.sto): part of what balances ID
        if (r.momGroups && LIG && LIG.col(q)) {
          r.momGroups.Ligaments = r3(interp(LIG.t, LIG.col(q), t).map((v) => v / (mass || 1)));
          r.momTotal = r3(t.map((_, i) => Object.values(r.momGroups).reduce((a, y) => a + (y[i] || 0), 0)));
        }
        if (me.J) {
          const cs = me.J.cols.filter((c) => J.jra(s).test(c)).slice(0, 3);
          if (cs.length === 3) r.jcf = r3(interp(me.J.t, me.J.t.map((_, i) => Math.hypot(...cs.map((c) => me.J.col(c)[i]))), t).map((v) => (bw ? v / bw : v)));
        }
        if (me.C) {
          const pre = `${J.key}_${s}|`, cs = me.C.cols.filter((c) => c.startsWith(pre));
          if (cs.length) r.jcfGroups = Object.fromEntries(cs.map((c) => [c.slice(pre.length), r3(interp(me.C.t, me.C.col(c), t).map((v) => (bw ? v / bw : v)))]));
        }
        o.m[me.key] = r;
      }
      side.joints[J.key] = o;
    }
    // muscles: the EMG-mapped ones first, then the key muscles of each group (12 at most)
    const nfl = S("_MuscleAnalysis_NormalizedFiberLength.sto"), emg = S("emg.mot");
    const acts = Object.fromEntries(methods.map((me) => [me.key, me.act ? S(me.act) : null]));
    const chOf = {}; for (const [ch, mus] of Object.entries(emgMap || {})) for (const m of mus || []) if (m.endsWith("_" + s)) chOf[m] = chOf[m] || ch;
    const have = (m) => Object.values(acts).some((a) => a && a.col(m)) || (nfl && nfl.col(m));
    const list = [...new Set([...Object.keys(chOf), ...KEY_MUSCLES.map((k) => k + "_" + s)])].filter(have).slice(0, 12);
    const envCache = {};
    side.muscles = list.map((m) => {
      const o = { name: m, act: {} };
      for (const [k, a] of Object.entries(acts)) if (a && a.col(m)) o.act[k] = r3(interp(a.t, a.col(m), t));
      if (nfl && nfl.col(m)) {
        const L = interp(nfl.t, nfl.col(m), t); o.nfl = r3(L);
        // fibre velocity (optimal lengths / s, + = lengthening) from the normalised length; light 5-point smoothing
        const v = L.map((_, i) => { const a = Math.max(0, i - 1), b = Math.min(L.length - 1, i + 1); return (L[b] - L[a]) / ((t[b] - t[a]) || 1); });
        o.vel = r3(v.map((_, i) => { let s2 = 0, n = 0; for (let k = i - 2; k <= i + 2; k++) if (k >= 0 && k < v.length) { s2 += v[k]; n++; } return s2 / n; }));
      }
      // moment arms (mm) about every DoF this muscle actually crosses (|r| > 1 mm somewhere in the trial)
      o.ma = {};
      for (const q of MA_COORDS) {
        const A = S(`_MuscleAnalysis_MomentArm_${q}_${s}.sto`);
        if (A && A.col(m)) { const y = interp(A.t, A.col(m), t).map((v) => 1000 * v); if (y.some((v) => Math.abs(v) > 1)) o.ma[q] = r3(y); }
      }
      o.force = {}; o.passive = {};
      for (const me of methods) {
        if (!(me.F && me.F.col(m))) continue;
        o.force[me.key] = r3(interp(me.F.t, me.F.col(m), t));
        // passive fibre force (N) as the SOLVER computed it (CEINMS MuscleForcesPassive, Moco
        // passive_fiber_force: 0 unless run with --passive, MEW). SO has no passive force at all, so
        // nothing is drawn for it -- an estimate from the curves gave misleading 70-80 % shares of
        // near-zero forces when a muscle was off and slightly stretched (2026-11-25).
        const Pf = me.passive ? S(me.passive) : null;
        if (Pf && Pf.col(m)) o.passive[me.key] = r3(interp(Pf.t, Pf.col(m), t));
      }
      const ch = chOf[m], col = emg && ch ? emgColumn(emg.cols, ch) : null;
      if (col) {
        if (!envCache[col]) { const e = emgEnvelope(emg.col(col), emg.t); const srt = Array.from(e).sort((x, y) => x - y), top = srt[Math.floor(0.995 * (srt.length - 1))] || 1; envCache[col] = Array.from(e, (v) => Math.min(1, v / top)); }
        o.emg = r3(interp(emg.t, envCache[col], t)); o.channel = ch;
        const q = (emgQuality || {})[ch]; if (q && q.label) o.quality = q.label;
      }
      return o;
    });
    // the model's passive Ligaments (muscle_analysis/_LigamentForces.sto + _LigamentMoments.sto), this side
    const LF = S("_LigamentForces.sto");
    side.ligaments = LF ? [...new Set(LF.cols.filter((c) => c.endsWith("|force")).map((c) => c.slice(0, -6)))]
      .filter((n) => n.endsWith("_" + s)).map((n) => ({ name: n, force: r3(interp(LF.t, LF.col(n + "|force"), t)),
        strain: LF.col(n + "|strain") ? r3(interp(LF.t, LF.col(n + "|strain"), t)) : null,
        // force on the femur, pelvis frame: +anterior / +lateral / +up (runs from 2026-11-26 on)
        AP: LF.col(n + "|AP") ? r3(interp(LF.t, LF.col(n + "|AP"), t)) : null,
        ML: LF.col(n + "|ML") ? r3(interp(LF.t, LF.col(n + "|ML"), t)) : null,
        V: LF.col(n + "|V") ? r3(interp(LF.t, LF.col(n + "|V"), t)) : null })) : [];
    side.ligMoments = LIG ? Object.fromEntries(LIG.cols.filter((c) => c !== "time" && c.endsWith("_" + s) && c.startsWith("hip_"))
      .sort((a, b) => ["flexion", "adduction", "rotation"].findIndex((k) => a.includes(k)) - ["flexion", "adduction", "rotation"].findIndex((k) => b.includes(k)))
      .map((c) => [c.slice(0, -2), r3(interp(LIG.t, LIG.col(c), t))])) : {};
    // moments by group for every muscle-driven DoF (the session page's moment stacks): {coord: {method: {momGroups, momTotal, idMoment}}}
    side.moms = {};
    for (const d of MOMENT_DOFS) {
      const q = `${d}_${s}`, ma = S(`_MuscleAnalysis_MomentArm_${q}.sto`), idc = id && id.col(`${q}_moment`);
      const per = {};
      for (const me of methods) {
        const grp = {};
        if (me.Mc && me.Mc.cols.some((c) => c.startsWith(q + "|"))) {
          for (const c of me.Mc.cols.filter((x) => x.startsWith(q + "|") && !x.endsWith("|ID"))) {
            const mu = c.slice(q.length + 1), g = mu === "reserve" ? "Reserve_actuators" : groupOf(mu), y = interp(me.Mc.t, me.Mc.col(c), t);
            grp[g] = grp[g] || t.map(() => 0); y.forEach((v, i) => { grp[g][i] += v / (mass || 1); });
          }
        } else if (me.F && ma) {
          for (const mu of me.F.cols.filter((c) => c !== "time" && ma.col(c))) {
            const F = interp(me.F.t, me.F.col(mu), t), A = interp(ma.t, ma.col(mu), t);
            if (!A.some((a) => Math.abs(a) > 1e-4)) continue;
            const g = groupOf(mu); grp[g] = grp[g] || t.map(() => 0);
            F.forEach((f, i) => { grp[g][i] += (f * A[i]) / (mass || 1); });
          }
          const rs = me.F.col(`${q}_reserve`); if (rs) grp.Reserve_actuators = interp(me.F.t, rs, t).map((v) => v / (mass || 1));
        }
        if (!Object.keys(grp).length) continue;
        if (LIG && LIG.col(q)) grp.Ligaments = interp(LIG.t, LIG.col(q), t).map((v) => v / (mass || 1));
        per[me.key] = { momGroups: Object.fromEntries(Object.entries(grp).map(([g, y]) => [g, r3(y)])),
                        momTotal: r3(t.map((_, i) => Object.values(grp).reduce((a, y) => a + (y[i] || 0), 0))) };
      }
      if (Object.keys(per).length) side.moms[d] = { id: idc ? r3(interp(id.t, idc, t).map((v) => (mass ? v / mass : v))) : null, m: per };
    }
    D.sides[s] = side;
  }
  // in vivo contact force (instrumented implant, 2_experimental/<trial>/invivo_jcf.mot): <joint>_measured_f_BW,
  // else <joint>_measured_f in N; drawn on the measured side only (any side when that is unknown)
  const iv = S("invivo_jcf.mot");
  if (iv) {
    D.invivo = { side: String(measuredSide || "").toLowerCase().slice(0, 1), joints: {} };
    for (const j of ["hip", "knee", "ankle"]) {
      const cBW = iv.col(`${j}_measured_f_BW`), cN = iv.col(`${j}_measured_f`);
      // the page plots forces in BW when the mass is known, else in N
      const y = cBW && bw ? Array.from(cBW) : cN ? Array.from(cN, (v) => (bw ? v / bw : v)) : null;
      if (y) D.invivo.joints[j] = { t: r3(Array.from(iv.t)), y: r3(y) };
    }
    if (!Object.keys(D.invivo.joints).length) delete D.invivo;
  }
  return D;
}

/** plotly-2.35.2.min.js (next to this file) as text (cached), to put inside the page so it works offline. */
let plotlyText = null;
export async function plotlyInline() {
  if (plotlyText == null) { try { const r = await fetch(new URL("./plotly-2.35.2.min.js", import.meta.url)); plotlyText = r.ok ? await r.text() : ""; } catch { plotlyText = ""; } }
  return plotlyText;
}
/** The page: the data inline; Plotly inline when `plotly` (its source) is given, else from cdnjs. */
export function summaryHtml(D, { title = "BioScout summary", side = "r", plotly = "" } = {}) {
  const json = JSON.stringify(D).replace(/</g, "\\u003c");
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title.replace(/[<&]/g, "")}</title>
${plotly ? `<script>${plotly.replace(/<\/script/gi, "<\\/script")}</script>` : `<script src="https://cdnjs.cloudflare.com/ajax/libs/plotly.js/2.35.2/plotly.min.js"></script>`}
<style>
:root{--bg:#fff;--fg:#1d1d1f;--sub:#6b6b70;--line:#d8d8dc;--card:#f6f6f8;--acc:#0b63ce}
@media (prefers-color-scheme:dark){:root{--bg:#141518;--fg:#e8e8ea;--sub:#9a9aa2;--line:#33343a;--card:#1c1d21;--acc:#5aa2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.4 system-ui,-apple-system,Segoe UI,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center}
h1{font-size:17px;margin:0 12px 0 0}.grp{display:flex;gap:4px;align-items:center;flex-wrap:wrap}
button{font:inherit;padding:5px 12px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:6px;cursor:pointer}
button.on{background:var(--acc);border-color:var(--acc);color:#fff}button:disabled{opacity:.4;cursor:not-allowed}
label.tick{display:inline-flex;gap:4px;align-items:center;padding:0 6px}.sub{color:var(--sub);font-size:12px}
main{padding:8px 16px 40px;max-width:1700px;margin:auto}h2{font-size:15px;margin:22px 0 4px}
.row{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}.p{height:300px;border:1px solid var(--line);border-radius:8px;background:var(--card)}
.tall .p{height:380px}.p{position:relative}
details.sec>summary{list-style:none;cursor:pointer;user-select:none}details.sec>summary::-webkit-details-marker{display:none}
details.sec>summary h2{display:inline}details.sec>summary:before{content:"▾ ";color:var(--sub)}details.sec:not([open])>summary:before{content:"▸ "}
details.sec>summary{margin:22px 0 4px}details.sec h2{margin:0}
.small .p{height:220px}
#v3d{position:fixed;left:0;right:0;bottom:0;top:0;z-index:9;background:var(--bg);display:none;flex-direction:column}
#v3d.inline{position:relative;z-index:auto;height:min(92vh,1100px);margin:0 12px 10px;border:1px solid var(--line);border-radius:8px}#v3d.inline .bar #v3close{display:none}#v3d:not(.inline) #v3full{display:none}#v3d .scene{flex:1!important}#v3d .side{flex:1!important}.v3leg{display:flex;flex-wrap:wrap;gap:4px 12px;padding:6px 10px;border-top:1px solid var(--line);font-size:11px;color:var(--fg)}
.v3leg span{display:inline-flex;align-items:center;gap:5px}.v3leg i{display:inline-block;width:14px;height:3px}
#v3d .scene #grf{height:190px!important;flex:none;border-top:1px solid var(--line)}
#v3d .bar{display:flex;gap:8px;align-items:center;padding:8px 12px;border-bottom:1px solid var(--line);flex-wrap:wrap}
#v3d .main{flex:1;display:flex;min-height:0}#v3d .scene{flex:1.25;min-width:0;display:flex;flex-direction:column;border-right:1px solid var(--line)}
#v3d canvas{flex:1;width:100%;min-height:0;cursor:grab;touch-action:none}#v3d .ctl{display:flex;gap:8px;align-items:center;padding:6px 10px;border-top:1px solid var(--line)}
#v3d .ctl input[type=range]{flex:1}#v3d .side{flex:1;min-width:320px;display:flex;flex-direction:column}
#v3d .tabs{display:flex;gap:4px;padding:6px 8px;border-bottom:1px solid var(--line);flex-wrap:wrap}#v3d .tabc{flex:1;overflow:auto;padding:8px;display:grid;gap:8px;align-content:start}
#v3d .tabc .p{height:230px}@media (max-width:800px){#v3d .main{flex-direction:column}#v3d .scene{border-right:0;min-height:45vh}}@media (min-width:900px){.dyn{grid-template-columns:repeat(5,minmax(0,1fr))}}.vcur{position:absolute;top:0;bottom:0;width:0;border-left:1px dashed var(--sub);pointer-events:none;z-index:2;display:none}
.badge{position:absolute;top:6px;left:8px;z-index:3;font-size:11px;padding:2px 8px;border-radius:10px;border:1px solid var(--line);background:var(--bg);color:var(--fg);cursor:pointer}
.badge.hi{border-color:#d9534f;color:#ff8a80}.badge:hover{border-color:var(--acc)}
#pop{position:fixed;z-index:20;width:min(560px,92vw);height:340px;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:0 10px 30px rgba(0,0,0,.5);display:none;padding:6px}
#pop:before{content:"";position:absolute;top:-8px;left:30px;border:8px solid transparent;border-top:0;border-bottom-color:var(--line)}
#pop .x{position:absolute;right:6px;top:4px;z-index:4;padding:0 8px}#popPlot{width:100%;height:100%}@media (min-width:1200px){.r4{grid-template-columns:repeat(4,minmax(0,1fr))}.r5{grid-template-columns:repeat(5,minmax(0,1fr))}.r3{grid-template-columns:repeat(3,minmax(0,1fr))}}@media (min-width:800px){.r2{grid-template-columns:repeat(2,minmax(0,1fr))}}#err{color:#c33;padding:20px;display:none}
</style></head><body>
<header><h1>${title.replace(/[<&]/g, "")}</h1>
<div class="grp" id="meth"></div><div class="grp" id="ticks"></div>
<div class="grp"><button id="v3open" title="the model in 3D with the plots beside it">3D view</button></div>
<div class="grp"><span class="sub">side</span><button data-side="r">Right</button><button data-side="l">Left</button></div>
<span class="sub" id="info"></span></header>
<div id="v3d"><div class="bar"><b id="v3title">3D view</b><span class="sub">drag to rotate · scroll to zoom · the plots on the right follow the frame</span><span style="flex:1"></span><button id="v3close">✕ back to the page</button></div>
  <div class="main"><div class="scene"><canvas id="v3c"></canvas>
    <div class="ctl"><button id="v3play">▶</button><input type="range" id="v3fr" min="0" value="0"><span class="sub" id="v3t" style="width:70px;text-align:right"></span>
      <select id="v3speed"><option value="0.1">0.1x</option><option value="0.25" selected>0.25x</option><option value="0.5">0.5x</option><option value="1">1x</option></select>
      <label class="tick sub"><input type="checkbox" id="v3grf" checked>GRF</label><label class="tick sub"><input type="checkbox" id="v3trail">trail</label></div></div>
    <div class="side"><div class="tabs" id="v3tabs"></div><div class="tabs" id="v3kq" style="display:none"></div><div class="tabc" id="v3tabc"></div><div class="v3leg" id="v3leg"></div></div></div></div>
<div id="pop"><button class="x" onclick="document.getElementById('pop').style.display='none'">✕</button><div id="popPlot"></div></div>
<div id="err">Plotly could not be loaded (it comes from cdnjs.cloudflare.com): open this page with an internet connection.</div>
<main>
<details class="sec" open id="v3sec"><summary><h2>0 · Model <span class="sub">(3D, left: drag to rotate, scroll to zoom · right: angle | contact force per joint, hip -> knee -> ankle; hover a plot to move the model)</span></h2></summary><div id="v3home"></div></details>
<details class="sec" open><summary><h2>1 · Ground reaction force</h2></summary>
<div class="row"><div class="p" id="grf" style="height:240px"></div></div></details>
<details class="sec" open><summary><h2>2 · Joint kinematics <span class="sub">(marker RMSE = inverse-kinematics error of the markers around each joint)</span></h2></summary>
<div class="row r3"><div class="p" id="ang_hip"></div><div class="p" id="ang_knee"></div><div class="p" id="ang_ankle"></div></div></details>
<details class="sec" open><summary><h2>3 · Pelvis residuals <span class="sub">(what the model could not explain; forces ideally within ±5 % BW)</span></h2></summary>
<div class="row r2"><div class="p" id="resF"></div><div class="p" id="resM"></div></div></details>
<details class="sec" open><summary><h2>4 · Total joint contact force</h2></summary>
<div class="row r3"><div class="p" id="jcf_hip"></div><div class="p" id="jcf_knee"></div><div class="p" id="jcf_ankle"></div></div></details>
<details class="sec" open><summary><h2>5 · Muscle contributions <span class="sub" id="contribNote"></span></h2></summary>
<div class="row r2 tall"><div class="p" id="mom_hip"></div><div class="p" id="con_hip"></div><div class="p" id="mom_knee"></div><div class="p" id="con_knee"></div><div class="p" id="mom_ankle"></div><div class="p" id="con_ankle"></div></div></details>
<details class="sec" open><summary><h2>6 · Muscle dynamics <span class="sub">(per muscle: activation vs measured EMG (grey) · normalised fibre length · fibre velocity · force, with the solver's passive fibre force dotted, in N -- SO has no passive force · moment arms about the DoFs the muscle crosses)</span></h2></summary>
<div class="row dyn small" id="dynGrid"></div></details>
<details class="sec" open id="ligSec"><summary><h2>7 · Ligament dynamics <span class="sub">(the model's passive Ligaments: moment about each hip DoF · per ligament strain = length / resting length − 1 and force; they only pull once strain &gt; 0)</span></h2></summary>
<div class="row" id="ligMomGrid"></div><div class="row small" id="ligGrid" style="grid-template-columns:repeat(2,minmax(0,1fr))"></div><div class="row small" id="ligDir" style="grid-template-columns:repeat(3,minmax(0,1fr))"></div></details>
</main>
<script>
let D = ${json};
const MA_COLORS = {"hip_flexion":"#1f77b4","hip_adduction":"#2ca02c","hip_rotation":"#9467bd","knee_angle":"#d62728","knee_adduction":"#e377c2","ankle_angle":"#ff7f0e","subtalar_angle":"#8c564b"};
const LIGC = ["#1f77b4","#ff7f0e","#2ca02c","#d62728","#9467bd","#8c564b","#e377c2","#17becf","#bcbd22","#7f7f7f"];
const GC = {"Intersegmental":"#b5a07a","Adductors":"#2bb5c4","Gluteus_maximus":"#a464b0","Gluteus_med+min":"#5b8db8","Hamstrings":"#6b2f6e","Iliopsoas":"#e0703a","Rectus_femoris":"#2e6b44","Gastrocnemius":"#a51f24","Soleus":"#e8899a","Triceps_surae":"#7a1418","Vasti":"#6abf6a","Tibialis_anterior":"#e8c547","Other_muscles":"#c8c8c8","Reserve_actuators":"#4a4a4a","Ligaments":"#00897b"};
const ORDER = Object.keys(GC);
const MC = {so:"#1f77b4", ceinms:"#ff7f0e", moco:"#2ca02c", mew:"#9467bd", cmc:"#8c564b"}, DASH = {so:"solid", ceinms:"dash", moco:"dot", mew:"dashdot", cmc:"longdash"};
let keys = Object.keys(D.methods).filter((k) => D.methods[k].ok);
const st = { side: ${JSON.stringify(side)}, mode: keys[0] || "so", pick: new Set(keys) };
// live: BioScout Web posts new data after every step of a run (the page is then shown inside it)
window.addEventListener("message", (e) => {
  if (!e.data || e.data.type !== "bioscout-summary" || !window.Plotly) return;
  const had = new Set(keys); D = e.data.D; keys = Object.keys(D.methods).filter((k) => D.methods[k].ok);
  for (const k of keys) if (!had.has(k) && !st.touched) st.pick.add(k);   // new results join the comparison until you tick by hand
  if (st.mode !== "compare" && !keys.includes(st.mode)) st.mode = keys[0] || st.mode;
  if (e.data.title) document.querySelector("h1").textContent = e.data.title;
  ui(); draw();
});
const dark = matchMedia("(prefers-color-scheme: dark)").matches, FG = dark ? "#e8e8ea" : "#1d1d1f", GR = dark ? "#33343a" : "#e3e3e6";
const U = { get f() { return D.mass ? "BW" : "N"; }, get m() { return D.mass ? "N·m/kg" : "N·m"; } };
function lay(title, y, extra = {}) { return { title: { text: title, font: { size: 13 } }, margin: { l: 52, r: 10, t: 34, b: 36 }, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: FG, size: 11 }, xaxis: { title: { text: "time (s)" }, gridcolor: GR, zerolinecolor: GR }, yaxis: { title: { text: y }, gridcolor: GR, zerolinecolor: GR },
  legend: { orientation: "h", y: -0.22, font: { size: 10 } }, hovermode: "x unified",
  hoverlabel: { namelength: -1, bgcolor: "#000", bordercolor: "#555", font: { color: "#fff", size: 11 } }, ...extra }; }
// a stacked-area pair per group: positive parts stacked up from 0, negative parts stacked down (they pull against)
function stack(t, groups, key) {
  const tr = [], names = Object.keys(groups).sort((a, b) => (ORDER.indexOf(a) + 99 * (ORDER.indexOf(a) < 0)) - (ORDER.indexOf(b) + 99 * (ORDER.indexOf(b) < 0)));
  for (const g of names) { const y = groups[g], col = GC[g] || "#999", nm = g.replace(/_/g, " ");
    tr.push({ x: t, y: y.map((v) => Math.max(0, v || 0)), name: nm, legendgroup: key + g, stackgroup: key + "pos", mode: "none", fillcolor: col, line: { width: 0 }, hoverinfo: "skip" });
    tr.push({ x: t, y: y.map((v) => Math.min(0, v || 0)), name: nm, legendgroup: key + g, showlegend: false, stackgroup: key + "neg", mode: "none", fillcolor: col, line: { width: 0 }, hoverinfo: "skip" }); }
  return tr; }
// hover text per time point: every group ranked by |contribution|, value and % of the sum of the positive
// contributions (what the stack adds up to), as on the session page; carried by the total line
function rankHover(groups, n, unit) {
  const gs = Object.entries(groups).filter(([, y]) => y && y.some((v) => Math.abs(v || 0) > 1e-4));
  return Array.from({ length: n }, (_, i) => {
    const rows = gs.map(([g, y]) => [g, y[i] || 0]).filter(([, v]) => Math.abs(v) > 1e-3).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
    const pos = rows.reduce((a, [, v]) => a + Math.max(0, v), 0) || 1;
    return rows.map(([g, v]) => \`<span style="color:\${GC[g] || "#999"}">■</span> \${g.replace(/_/g, " ")}: \${v.toFixed(2)} \${unit} (\${(100 * v / pos).toFixed(0)}%)\`).join("<br>"); }); }
const rankLine = (tr, groups, unit) => Object.assign(tr, { text: rankHover(groups, tr.y.length, unit), hovertemplate: "<b>%{fullData.name} %{y:.2f} " + unit + "</b><br>%{text}<extra></extra>" });
const P = (id, tr, l) => { Plotly.react(id, tr, l, { responsive: true, displaylogo: false }); hookCursor(id); };
const methods = () => (st.mode === "compare" ? keys.filter((k) => st.pick.has(k)) : [st.mode]);
function ui() { if (V.open) setTimeout(v3tabs, 0);
  const m = document.getElementById("meth");
  m.innerHTML = Object.entries(D.methods).map(([k, v]) => \`<button data-m="\${k}" \${v.ok ? "" : "disabled title='not run for this trial'"}>\${v.label}</button>\`).join("") + '<button data-m="compare">Compare</button>';
  m.querySelectorAll("button").forEach((b) => { b.classList.toggle("on", b.dataset.m === st.mode); b.onclick = () => {
    // Compare is a toggle: clicking it again goes back to one method (the first ticked one that has results)
    if (b.dataset.m === "compare" && st.mode === "compare") st.mode = keys.find((k) => st.pick.has(k)) || keys[0] || "so";
    else st.mode = b.dataset.m;
    ui(); draw(); }; });
  const tk = document.getElementById("ticks");
  tk.innerHTML = st.mode === "compare" ? Object.entries(D.methods).map(([k, v]) => \`<label class="tick"><input type="checkbox" data-k="\${k}" \${v.ok ? "" : "disabled"} \${st.pick.has(k) && v.ok ? "checked" : ""}>\${v.label}</label>\`).join("") : "";
  tk.querySelectorAll("input").forEach((c) => { c.onchange = () => { c.checked ? st.pick.add(c.dataset.k) : st.pick.delete(c.dataset.k); st.touched = true; draw(); }; });
  document.querySelectorAll("[data-side]").forEach((b) => { b.classList.toggle("on", b.dataset.side === st.side); b.onclick = () => { st.side = b.dataset.side; ui(); draw(); }; });
}
// the marker-RMSE badge on each angle plot; a click shows every marker's error over time in a balloon
function badge(id, o, j) {
  const host = document.getElementById(id); let b = host.querySelector(".badge");
  if (o.rmse == null) { if (b) b.remove(); return; }
  if (!b) { b = document.createElement("button"); b.className = "badge"; host.appendChild(b); }
  b.textContent = \`marker RMSE \${o.rmse} mm ▾\`; b.classList.toggle("hi", o.rmse > 20); b.title = "show each marker's error";
  b.onclick = (e) => {
    e.stopPropagation(); const pop = document.getElementById("pop"), r = b.getBoundingClientRect();
    pop.style.display = "block"; pop.style.left = Math.max(8, Math.min(innerWidth - pop.offsetWidth - 8, r.left - 20)) + "px"; pop.style.top = Math.min(innerHeight - 350, r.bottom + 10) + "px";
    const tr = Object.entries(o.markerErr || {}).map(([m, y]) => ({ x: D.t, y, name: m, mode: "lines" }));
    Plotly.react("popPlot", tr, lay(\`\${j}: marker errors (RMSE \${o.rmse} mm)\`, "mm", { shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 20, y1: 20, line: { dash: "dot", color: "#c33", width: 1 } }], legend: { font: { size: 10 } } }), { displaylogo: false, responsive: true });
  };
}
// one time cursor on every plot: the hovered time drawn as a dashed line on all the others too
function cursor(x) {
  document.querySelectorAll(".p").forEach((gd) => {
    let v = gd.querySelector(":scope > .vcur"); if (!v) { v = document.createElement("div"); v.className = "vcur"; gd.appendChild(v); }
    const xa = gd._fullLayout && gd._fullLayout.xaxis;
    if (x == null || !xa || !gd.offsetWidth || x < xa.range[0] || x > xa.range[1]) { v.style.display = "none"; return; }
    v.style.left = (xa._offset + xa.l2p(x)) + "px"; const ya = gd._fullLayout.yaxis; v.style.top = ya._offset + "px"; v.style.bottom = "auto"; v.style.height = ya._length + "px"; v.style.display = "block";
  });
}
function hookCursor(id) { const gd = document.getElementById(id); if (!gd || gd._cur) return; gd._cur = 1;
  gd.on("plotly_hover", (e) => cursor(e.points && e.points[0] ? e.points[0].x : null)); gd.on("plotly_unhover", () => cursor(null)); }
// folded sections: plots inside get their size back when opened
document.querySelectorAll("details.sec").forEach((d) => d.addEventListener("toggle", () => { if (d.open) d.querySelectorAll(".p").forEach((gd) => { try { Plotly.Plots.resize(gd); } catch {} }); }));
document.addEventListener("click", (e) => { const pop = document.getElementById("pop"); if (pop.style.display === "block" && !pop.contains(e.target)) pop.style.display = "none"; });
// agreement of a curve (x, y) with a reference (xr, yr): the reference is interpolated onto x over the shared time;
// RMSE in the plot's units, r² = squared Pearson correlation (shape agreement)
function fit(xr, yr, x, y) { if (!xr || !yr || !x || !y) return null; const a = [], b = []; let j = 0;
  for (let i = 0; i < x.length; i++) { const xi = x[i]; if (y[i] == null || xi < xr[0] || xi > xr[xr.length - 1]) continue;
    while (j < xr.length - 2 && xr[j + 1] < xi) j++; const d = xr[j + 1] - xr[j], w = d ? (xi - xr[j]) / d : 0, v = yr[j] + w * (yr[j + 1] - yr[j]);
    if (v == null || isNaN(v)) continue; a.push(y[i]); b.push(v); }
  const n = a.length; if (n < 3) return null; const ma = a.reduce((p, q) => p + q, 0) / n, mb = b.reduce((p, q) => p + q, 0) / n;
  let se = 0, sab = 0, saa = 0, sbb = 0; for (let i = 0; i < n; i++) { const da = a[i] - ma, db = b[i] - mb; se += (a[i] - b[i]) ** 2; sab += da * db; saa += da * da; sbb += db * db; }
  return { rmse: Math.sqrt(se / n), r2: saa && sbb ? sab * sab / (saa * sbb) : 0 }; }
const fitTxt = (f) => (f ? " (RMSE " + (Math.abs(f.rmse) < 10 ? f.rmse.toFixed(2) : f.rmse.toFixed(0)) + ", r² " + f.r2.toFixed(2) + ")" : "");
function draw() {
  const t = D.t, S = D.sides[st.side], ms = methods();
  document.getElementById("info").textContent = \`\${D.mass ? D.mass + " kg · " : ""}\${t[0]}–\${t[t.length - 1]} s\`;
  // 1
  P("grf", D.grf ? D.grf.plates.map((p) => ({ x: D.grf.t, y: p.y, name: p.name, mode: "lines" })) : [], lay("Vertical GRF", U.f));
  for (const j of ["hip", "knee", "ankle"]) { const o = S.joints[j];
    P("ang_" + j, o.angle ? [{ x: t, y: o.angle, name: j, mode: "lines", line: { color: FG } }] : [], lay(\`\${j} flexion\`, "deg", { showlegend: false }));
    badge("ang_" + j, o, j); }
  // 2
  if (D.res) { P("resF", D.res.F.map((s) => ({ x: D.res.t, y: s.y, name: s.name, mode: "lines" })), lay("Pelvis residual forces", D.mass ? "% BW" : "N", { shapes: D.mass ? [-5, 5].map((v) => ({ type: "line", xref: "paper", x0: 0, x1: 1, y0: v, y1: v, line: { dash: "dot", color: "#c33", width: 1 } })) : [] }));
    P("resM", D.res.M.map((s) => ({ x: D.res.t, y: s.y, name: s.name, mode: "lines" })), lay("Pelvis residual moments", "N·m")); }
  for (const j of ["hip", "knee", "ankle"]) { const o = S.joints[j];
    const iv = D.invivo && (!D.invivo.side || D.invivo.side === st.side) ? D.invivo.joints[j] : null;
    P("jcf_" + j, ms.filter((k) => o.m[k] && o.m[k].jcf).map((k) => ({ x: t, y: o.m[k].jcf, name: D.methods[k].label + (iv ? fitTxt(fit(iv.t, iv.y, t, o.m[k].jcf)) : ""), mode: "lines", line: { color: MC[k], width: 2 } }))
      .concat(iv ? [{ x: iv.t, y: iv.y, name: "in vivo", mode: "lines", line: { color: FG, width: 2.5, dash: "dash" } }] : []), lay(\`\${j} contact force (resultant)\`, U.f)); }
  // 5: per joint, moment (left) and contact force (right); one method = stacked groups + total, compare = totals
  document.getElementById("contribNote").textContent = ms.length > 1 ? "(compare: the totals of each method; pick one method for the muscle groups stacked)" : "(stacked by muscle group; below 0 = acts against; black = inverse dynamics / |JCF|)";
  for (const j of ["hip", "knee", "ankle"]) { const o = S.joints[j]; let tr = [];
    const iv = D.invivo && (!D.invivo.side || D.invivo.side === st.side) ? D.invivo.joints[j] : null, jf = (y) => (iv && y ? fitTxt(fit(iv.t, iv.y, t, y)) : "");
    const mf = (k) => { const r = o.m[k] || {}; return o.idMoment && r.momTotal ? fitTxt(fit(t, o.idMoment, t, r.momTotal)) : ""; };
    if (ms.length === 1) { const r = o.m[ms[0]] || {}; tr = stack(t, r.momGroups || {}, "m"); if (r.momTotal) tr.push(rankLine({ x: t, y: r.momTotal, name: "muscles total" + mf(ms[0]), mode: "lines", line: { color: FG, width: 1.5, dash: "dot" } }, r.momGroups || {}, U.m)); }
    else for (const k of ms) { const r = o.m[k] || {}; if (r.momTotal) tr.push({ x: t, y: r.momTotal, name: D.methods[k].label + " muscles" + mf(k), mode: "lines", line: { color: MC[k], width: 2.5, dash: DASH[k] } }); }
    if (o.idMoment) tr.push({ x: t, y: o.idMoment, name: "inverse dynamics", mode: "lines", line: { color: FG, width: 2.5 } });
    P("mom_" + j, tr, lay(\`\${j} flexion moment by muscle group\${ms.length === 1 ? " · " + (D.methods[ms[0]] || {}).label : ""}\`, U.m));
    tr = [];
    if (ms.length === 1) { const r = o.m[ms[0]] || {}; tr = stack(t, r.jcfGroups || {}, "c"); if (r.jcf) tr.push(rankLine({ x: t, y: r.jcf, name: "|JCF|" + jf(r.jcf), mode: "lines", line: { color: FG, width: 2.5 } }, r.jcfGroups || {}, U.f)); }
    else for (const k of ms) { const r = o.m[k] || {}; if (r.jcf) tr.push({ x: t, y: r.jcf, name: "|JCF| " + D.methods[k].label + jf(r.jcf), mode: "lines", line: { color: MC[k], width: 2.5, dash: DASH[k] } }); }
    P("con_" + j, tr, lay(\`\${j} contact force by muscle group\${ms.length === 1 ? " · " + (D.methods[ms[0]] || {}).label : ""}\`, U.f)); }
  // 6: muscle dynamics, one row per muscle
  const mus = S.muscles || [], c = document.getElementById("dynGrid"), K = ["act", "nfl", "vel", "frc", "ma"];
  const want = mus.flatMap((m) => K.map((k) => \`dyn_\${k}_\${m.name}\`));
  [...c.children].forEach((d) => { if (!want.includes(d.id)) { try { Plotly.purge(d); } catch {} d.remove(); } });
  want.forEach((id, i) => { let d = document.getElementById(id); if (!d) { d = document.createElement("div"); d.className = "p"; d.id = id; } if (c.children[i] !== d) c.insertBefore(d, c.children[i] || null); });
  const sm = (extra) => ({ showlegend: false, margin: { l: 44, r: 10, t: 30, b: 30 }, xaxis: { gridcolor: GR }, ...extra });
  for (const m of mus) {
    let tr = [];
    const QC = { good: "#2ca02c", usable: "#e6b800", bad: "#d62728" }, qc = QC[m.quality];
    if (m.emg) tr.push({ x: t, y: m.emg, name: "EMG " + m.channel + (m.quality ? " (" + m.quality + ")" : ""), mode: "lines", fill: "tozeroy", line: { color: qc || "#9a9a9a", width: 1 }, fillcolor: qc ? qc + "40" : "rgba(150,150,150,.25)" });
    for (const k of ms) if (m.act[k]) tr.push({ x: t, y: m.act[k], name: D.methods[k].label, mode: "lines", line: { color: MC[k], width: 2, dash: ms.length > 1 ? DASH[k] : "solid" } });
    P("dyn_act_" + m.name, tr, lay(m.name + " · activation" + (m.emg ? (qc ? ' <span style="color:' + qc + '">●</span> <span style="font-size:10px">EMG ' + m.quality + "</span>" : "") : " (no EMG)"), "0–1", sm({ yaxis: { range: [0, 1.05], gridcolor: GR, zerolinecolor: GR } })));
    P("dyn_nfl_" + m.name, m.nfl ? [{ x: t, y: m.nfl, name: "l/l₀", mode: "lines", line: { color: FG, width: 2 } }] : [],
      lay(\`\${m.name} · fibre length\`, "l / l₀", sm({ shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 1, y1: 1, line: { dash: "dot", color: "#888", width: 1 } }] })));
    P("dyn_vel_" + m.name, m.vel ? [{ x: t, y: m.vel, name: "v", mode: "lines", line: { color: FG, width: 2 } }] : [],
      lay(\`\${m.name} · fibre velocity\`, "l₀/s (+ lengthening)", sm({})));
    tr = [];
    for (const k of ms) if (m.force[k]) tr.push({ x: t, y: m.force[k], name: D.methods[k].label + " force", mode: "lines", line: { color: MC[k], width: 2, dash: ms.length > 1 ? DASH[k] : "solid" } });
    for (const k of ms) if (m.passive[k]) tr.push({ x: t, y: m.passive[k], name: D.methods[k].label + " passive", mode: "lines", line: { color: MC[k], width: 1.2, dash: "dot" } });
    P("dyn_frc_" + m.name, tr, lay(\`\${m.name} · force (dotted: passive)\`, "N", sm({})));
    try { P("dyn_ma_" + m.name, Object.entries(m.ma || {}).map(([q, y]) => ({ x: t, y, name: q, mode: "lines", line: { color: MA_COLORS[q], width: 2 } })),
      lay(\`\${m.name} · moment arm\`, "mm", sm({ showlegend: true, legend: { font: { size: 9 }, orientation: "h", y: -0.18 }, margin: { l: 44, r: 10, t: 30, b: 44 } }))); } catch (e) { console.warn(e); }
  }
  // 7: ligament dynamics (one row of moments, then per ligament strain + force)
  const ligs = S.ligaments || [], lm = S.ligMoments || {}, lsec = document.getElementById("ligSec");
  if (lsec) lsec.style.display = ligs.length || Object.keys(lm).length ? "" : "none";
  const g1 = document.getElementById("ligMomGrid"), g2 = document.getElementById("ligGrid");
  if (g1 && g2) {
    g1.innerHTML = Object.keys(lm).length ? '<div class="p" id="ligmom"></div>' : "";
    if (Object.keys(lm).length) P("ligmom", Object.entries(lm).map(([q, y]) => ({ x: t, y, name: q + "_" + st.side, mode: "lines", line: { color: MA_COLORS[q] || FG, width: 2 } })),
      lay("ligament moment about the hip DoFs (+ = in the coordinate's positive direction)", "N m", { legend: { orientation: "h", y: -0.2 } }));
    // two plots, every ligament a line: force | strain
    g2.innerHTML = ligs.length ? '<div class="p" id="ligF"></div><div class="p" id="ligS"></div>' : "";
    if (ligs.length) {
      const L = (key) => ligs.filter((l) => l[key]).map((l, k) => ({ x: t, y: l[key], name: l.name, mode: "lines", line: { color: LIGC[k % LIGC.length], width: 2 } }));
      P("ligF", L("force"), lay("ligament force (same for every method: set by the pose only)", "N", { legend: { orientation: "h", y: -0.2 } }));
      P("ligS", L("strain"), lay("ligament strain (pulls above 0)", "% of resting length", { legend: { orientation: "h", y: -0.2 },
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { dash: "dot", color: "#888", width: 1 } }] }));
    }
    // force on the femur split into the pelvis frame's directions
    const g3 = document.getElementById("ligDir"), DIRS = [["AP", "anterior-posterior (+ anterior)"], ["ML", "medial-lateral (+ lateral)"], ["V", "vertical (+ up)"]];
    if (g3) {
      const has = ligs.some((l) => l.AP);
      g3.innerHTML = has ? DIRS.map(([k]) => '<div class="p" id="ligD_' + k + '"></div>').join("") : (ligs.length ? '<p class="sub">AP / ML / vertical ligament forces: re-run SO (runs from before 2026-11-26 have only the total force)</p>' : "");
      if (has) for (const [k, title] of DIRS) P("ligD_" + k, ligs.filter((l) => l[k]).map((l, i) => ({ x: t, y: l[k], name: l.name, mode: "lines", line: { color: LIGC[i % LIGC.length], width: 2 } })),
        lay("ligament force on the femur · " + title, "N", { legend: { orientation: "h", y: -0.2 },
          shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { dash: "dot", color: "#888", width: 1 } }] }));
    }
  }
}
// ---------------- 3D view: the skeleton (body origins) + ground reaction vectors, the plots in tabs beside it
${drawBones.toString().replace(/^export /, "")}
const V = { open: false, fr: 0, yaw: -0.9, pitch: 0.25, zoom: 1, play: false, tab: "Kinematics", last: 0, kq: null };
const CHAIN = (sd) => ["pelvis", "femur_" + sd, "tibia_" + sd, "talus_" + sd, "calcn_" + sd, "toes_" + sd];
function v3draw() {
  const c = document.getElementById("v3c"); if (!V.open || !D.bodies) return;
  const dpr = devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight; if (!W || !H) return;
  if (c.width !== W * dpr || c.height !== H * dpr) { c.width = W * dpr; c.height = H * dpr; }
  const g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const B = D.bodies, i = Math.min(V.fr, D.t.length - 1), at = (b, k = i) => (B[b] ? [B[b][0][k], B[b][1][k], B[b][2][k]] : null);
  const pel = at("pelvis") || [0, 1, 0], cx = pel[0], cz = pel[2], sc = Math.min(W, H) / 2.3 * V.zoom;
  const cy = Math.cos(V.yaw), sy = Math.sin(V.yaw), cp = Math.cos(V.pitch), sp = Math.sin(V.pitch);
  const pr = (p) => { const x = p[0] - cx, y = p[1] - 0.85, z = p[2] - cz, X = cy * x + sy * z, Z = -sy * x + cy * z; return [W / 2 + X * sc, H / 2 - (cp * y - sp * Z) * sc, sp * y + cp * Z]; };
  const line = (a, b, col, w) => { if (!a || !b) return; const p = pr(a), q = pr(b); g.strokeStyle = col; g.lineWidth = w; g.lineCap = "round"; g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(q[0], q[1]); g.stroke(); };
  // floor grid, fixed in the lab
  g.globalAlpha = 0.35; const gx = Math.round(cx), gz = Math.round(cz);
  for (let u = -3; u <= 3; u += 0.5) { line([gx + u, 0, gz - 3], [gx + u, 0, gz + 3], GR, 1); line([gx - 3, 0, gz + u], [gx + 3, 0, gz + u], GR, 1); }
  g.globalAlpha = 1;
  if (document.getElementById("v3trail").checked) for (const [b, col] of [["calcn_r", "#c0392b"], ["calcn_l", "#2f7bd6"], ["pelvis", FG]]) {
    if (!B[b]) continue; g.globalAlpha = 0.5; g.strokeStyle = col; g.lineWidth = 1.2; g.beginPath();
    for (let k = 0; k < D.t.length; k++) { const p = pr(at(b, k)); k ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]); } g.stroke(); g.globalAlpha = 1; }
  if (!(D.meshes && D.bodyQ && drawBones(g, pr, B, D.bodyQ, D.meshes, i))) {      // the bones, else the stick figure
  const tor = at("torso");
  if (tor) { line(pel, tor, "#b9b4a8", 9); const top = [tor[0] + (tor[0] - pel[0]) * 3.2, tor[1] + 0.42, tor[2] + (tor[2] - pel[2]) * 3.2]; line(tor, top, "#b9b4a8", 9);
    const h = pr([top[0], top[1] + 0.13, top[2]]); g.fillStyle = "#b9b4a8"; g.beginPath(); g.arc(h[0], h[1], 0.1 * sc, 0, 7); g.fill(); }
  // far leg first
  const legs = ["r", "l"].sort((a, b) => (at("femur_" + a) ? pr(at("femur_" + a))[2] : 0) - (at("femur_" + b) ? pr(at("femur_" + b))[2] : 0));
  for (const sd of legs) { const ch = CHAIN(sd).filter((b) => B[b]), col = sd === "r" ? "#c0392b" : "#2f7bd6";
    for (let k = 1; k < ch.length; k++) line(at(ch[k - 1]), at(ch[k]), col, k < 3 ? 8 : 6);
    for (const b of ch.slice(1)) { const p = pr(at(b)); g.fillStyle = FG; g.beginPath(); g.arc(p[0], p[1], 3.2, 0, 7); g.fill(); }
    if (sd === st.side) { const p = pr(at(ch[1])); g.fillStyle = col; g.font = "11px system-ui"; g.fillText(sd === "r" ? "right" : "left", p[0] + 10, p[1]); } }
  }
  if (document.getElementById("v3grf").checked) for (const pl of D.grf3 || []) {
    const F = [pl.F[0][i], pl.F[1][i], pl.F[2][i]], P0 = [pl.P[0][i], pl.P[1][i] || 0, pl.P[2][i]]; if (!(F[1] > 20)) continue;
    const k = 0.45 / ((D.mass || 75) * 9.81), P1 = [P0[0] + F[0] * k, P0[1] + F[1] * k, P0[2] + F[2] * k]; line(P0, P1, "#2ca02c", 4);
    const q = pr(P1); g.fillStyle = "#2ca02c"; g.beginPath(); g.arc(q[0], q[1], 5, 0, 7); g.fill(); g.font = "11px system-ui"; g.fillText((Math.hypot(...F) / ((D.mass || 75) * 9.81)).toFixed(2) + " BW", q[0] + 8, q[1]); }
  document.getElementById("v3t").textContent = D.t[i].toFixed(3) + " s"; document.getElementById("v3fr").value = i;
  cursor(D.t[i]);
}
const TABS = {
  Kinematics: () => kinCoords().filter((q) => V.kq.has(q)).map((q) => [q.replace(/_/g, " "), [{ x: D.t, y: D.kin[q], name: q, mode: "lines", line: { color: FG, width: 2 } }],
    /^pelvis_t[xyz]$/.test(q) ? "m" : "deg"]),
  Moments: () => [["Inverse-dynamics moments", ["hip", "knee", "ankle"].map((j) => ({ x: D.t, y: D.sides[st.side].joints[j].idMoment || [], name: j, mode: "lines" })), U.m],
    ...(D.res ? [["Pelvis residual forces", D.res.F.map((r) => ({ x: D.res.t, y: r.y, name: r.name, mode: "lines" })), D.mass ? "% BW" : "N"]] : [])],
  Muscles: () => { const ms = methods(), mus = D.sides[st.side].muscles || []; return ms.flatMap((k) => [
    [D.methods[k].label + ": activation", mus.filter((m) => m.act[k]).map((m) => ({ x: D.t, y: m.act[k], name: m.name, mode: "lines" })), "0–1"],
    [D.methods[k].label + ": muscle force", mus.filter((m) => m.force && m.force[k]).map((m) => ({ x: D.t, y: m.force[k], name: m.name, mode: "lines" })), "N"]]); },
  "Contact forces": () => ["hip", "knee", "ankle"].map((j) => [j + " contact force", methods().filter((k) => (D.sides[st.side].joints[j].m[k] || {}).jcf).map((k) => ({ x: D.t, y: D.sides[st.side].joints[j].m[k].jcf, name: D.methods[k].label, mode: "lines", line: { color: MC[k] } })), U.f]),
};
// every IK coordinate of the picked side (and the unsided ones), proximal -> distal
const KORDER = ["pelvis", "lumbar", "hip", "knee", "ankle", "subtalar", "mtp", "arm", "elbow", "pro", "wrist"];
function kinCoords() {
  const o = st.side === "r" ? "_l" : "_r", rank = (q) => { const i = KORDER.findIndex((p) => q.startsWith(p)); return i < 0 ? 99 : i; };
  return Object.keys(D.kin || {}).filter((q) => !q.endsWith(o)).sort((a, b) => rank(a) - rank(b));
}
const PAL = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
             "#aec7e8", "#ffbb78", "#98df8a", "#ff9896", "#c5b0d5", "#c49c94", "#f7b6d2", "#dbdb8d", "#9edae5"];
function v3tabs() {
  if (!V.open) return;
  document.getElementById("v3fr").max = D.t.length - 1; V.fr = Math.min(V.fr, D.t.length - 1);
  const tb = document.getElementById("v3tabs"); tb.innerHTML = Object.keys(TABS).map((k) => \`<button data-tab="\${k}" class="\${k === V.tab ? "on" : ""}">\${k}</button>\`).join("");
  tb.querySelectorAll("button").forEach((b) => { b.onclick = () => { V.tab = b.dataset.tab; v3tabs(); }; });
  const c = document.getElementById("v3tabc"); [...c.children].forEach((d) => { try { Plotly.purge(d); } catch {} }); c.innerHTML = "";
  // Kinematics: tick boxes for every coordinate, one subplot each
  const kb = document.getElementById("v3kq");
  if (!V.kq) V.kq = new Set(["hip_flexion", "knee_angle", "ankle_angle"].map((q) => q + "_" + st.side).filter((q) => D.kin && D.kin[q]));
  if (V.tab === "Kinematics") {
    kb.style.display = "flex";
    kb.innerHTML = kinCoords().map((q) => \`<label class="tick sub"><input type="checkbox" value="\${q}" \${V.kq.has(q) ? "checked" : ""}>\${q.replace(/_[rl]$/, "").replace(/_/g, " ")}</label>\`).join("");
    kb.querySelectorAll("input").forEach((x) => { x.onchange = () => { x.checked ? V.kq.add(x.value) : V.kq.delete(x.value); v3tabs(); }; });
  } else kb.style.display = "none";
  // ONE legend for the whole panel, under the plots: every trace name once, one colour per name
  const plots = TABS[V.tab](), col = {}, single = plots.every(([, tr]) => tr.length <= 1);
  for (const [, tr] of plots) for (const x of tr) if (!(x.name in col)) col[x.name] = (x.line && x.line.color) || PAL[Object.keys(col).length % PAL.length];
  plots.forEach(([title, tr, unit], k) => { const d = document.createElement("div"); d.className = "p"; d.id = "v3p" + k; c.appendChild(d);
    tr = tr.map((x) => ({ ...x, line: { ...(x.line || {}), color: col[x.name] }, showlegend: false }));
    Plotly.react(d, tr, lay(title, unit, { margin: { l: 48, r: 8, t: 30, b: 30 }, showlegend: false }), { responsive: true, displaylogo: false });
    d.on("plotly_click", (e) => { const x = e.points[0].x; let j = 0; while (j < D.t.length - 1 && D.t[j] < x) j++; V.fr = j; v3draw(); }); });
  const lg = document.getElementById("v3leg");
  lg.innerHTML = single ? "" : Object.entries(col).map(([n, cc]) => \`<span><i style="background:\${cc}"></i>\${n}</span>\`).join("");
  v3draw();
}
function v3loop(now) {
  if (!V.open || !V.play) return;
  const dt = (D.t[1] - D.t[0]) || 0.005, sp = +document.getElementById("v3speed").value;
  if (now - V.last >= 1000 * dt / sp) { V.last = now; V.fr = (V.fr + 1) % D.t.length; v3draw(); }
  requestAnimationFrame(v3loop);
}
function v3init() {
  const el = document.getElementById("v3d"), c = document.getElementById("v3c"), fr = document.getElementById("v3fr");
  // embedded in section 0 (2026-12-01); the 3D view button / ⤢ go full screen, ✕ comes back
  const home = document.getElementById("v3home"), sec = document.getElementById("v3sec");
  const inline = () => { el.classList.add("inline"); home.appendChild(el); el.style.display = "flex"; V.open = true;
    fr.max = D.t.length - 1; document.getElementById("v3title").textContent = "3D · " + document.querySelector("h1").textContent; v3tabs(); };
  const full = () => { el.classList.remove("inline"); document.body.appendChild(el); el.style.display = "flex"; V.open = true; v3tabs(); };
  if (D.bodies) inline(); else { sec.style.display = "none"; }
  document.getElementById("v3open").onclick = () => { if (!D.bodies) { alert("No body positions in this trial yet (external_biomechanics/body_positions.sto, written by inverse kinematics: rerun exbiomec)."); return; }
    sec.open = true; sec.scrollIntoView({ behavior: "smooth" }); };
  // the GRF plot sits under the model (its section 1 goes away)
  const g = document.getElementById("grf"), s1 = g && g.closest("details");
  if (D.bodies && g) { el.querySelector(".scene").appendChild(g); if (s1) s1.style.display = "none"; }
  sec.addEventListener("toggle", () => { if (sec.open && D.bodies) setTimeout(v3tabs, 0); });
  document.getElementById("v3close").onclick = () => { V.play = false; inline(); cursor(null); };
  fr.oninput = () => { V.fr = +fr.value; v3draw(); };
  document.getElementById("v3play").onclick = (e) => { V.play = !V.play; e.target.textContent = V.play ? "⏸" : "▶"; if (V.play) requestAnimationFrame(v3loop); };
  for (const id of ["v3grf", "v3trail"]) document.getElementById(id).onchange = v3draw;
  let drag = null;
  c.addEventListener("pointerdown", (e) => { if (e.button !== 0) return; drag = [e.clientX, e.clientY]; c.setPointerCapture(e.pointerId); });   // left button only: right-click stays the browser's menu
  c.addEventListener("pointermove", (e) => { if (!drag) return; V.yaw += (e.clientX - drag[0]) * 0.01; V.pitch = Math.max(-1.5, Math.min(1.5, V.pitch + (e.clientY - drag[1]) * 0.01)); drag = [e.clientX, e.clientY]; v3draw(); });
  c.addEventListener("pointerup", () => { drag = null; });
  c.addEventListener("wheel", (e) => { e.preventDefault(); V.zoom = Math.max(0.3, Math.min(6, V.zoom * (e.deltaY < 0 ? 1.1 : 1 / 1.1))); v3draw(); }, { passive: false });
  addEventListener("resize", v3draw);
}
window.addEventListener("load", () => { if (!window.Plotly) { document.getElementById("err").style.display = "block"; return; } ui(); draw(); v3init(); });
</script></body></html>`;
}
