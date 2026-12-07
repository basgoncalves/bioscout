/**
 * sessionskin_v2.js -- the look of <session>/summary_v2.html.
 *
 * A skin ON TOP of sessionhtml.js, not a copy of it: sessionPage() still builds every table, plot and
 * control, so whatever is added to the session page shows up here too. This file only
 *   - puts its own style sheet over the page's (colours, type, spacing, tick boxes drawn as chips),
 *   - restyles every Plotly figure as it is drawn (type, grid, left-aligned titles),
 *   - adds what the long page lacked: a section bar in the sticky header that follows the scroll.
 * Nothing a curve or a number IS is touched. If sessionhtml.js changes its markup, the worst that
 * happens is a part that looks like the plain page again.
 */
import { sessionPage, projectPage } from "./sessionhtml.js";

// DIN is the lettering of engineering drawings; Bahnschrift is the DIN that ships with Windows.
const DISP = 'Bahnschrift, "DIN Alternate", "DIN Next", "Roboto Condensed", "Segoe UI", system-ui, sans-serif';
const BODY = '"Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, "Helvetica Neue", sans-serif';
const THEME = {
  light: { fg: "#17201e", mute: "#5d6b68", grid: "#e4e9e7", zero: "#9aa7a3", line: "#d3dad7" },
  dark: { fg: "#e2e8e6", mute: "#93a19d", grid: "#273136", zero: "#5d6b68", line: "#2b3539" },
};

const CSS = `
body.v2{--bg:#f1f3f2;--panel:#fff;--fg:#17201e;--mute:#5d6b68;--line:#d3dad7;--soft:#e3e8e6;--th:#e9eeec;
  --accent:#1d3b53;--on:#fff;--focus:#c2571a;--hh:150px;font:13px/1.45 ${BODY};-webkit-font-smoothing:antialiased}
body.v2.dark{--bg:#0f1416;--panel:#161d20;--fg:#e2e8e6;--mute:#93a19d;--line:#2b3539;--soft:#222b2f;--th:#1b2428;
  --accent:#b9d3e6;--on:#0f1416;--focus:#f0a36b}
body.v2 ::selection{background:var(--accent);color:var(--on)}

/* ---- header: title line, controls, section bar ---- */
body.v2 header{padding:12px 24px 0;border-bottom:1px solid var(--line);box-shadow:0 6px 14px -12px rgba(0,0,0,.35)}
body.v2 h1{font:600 22px/1.2 ${DISP};letter-spacing:.01em;margin:0 0 10px;display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 14px}
body.v2 h1 .v2s{font:400 15px/1.2 ${BODY};color:var(--mute)}
body.v2 h1 .v2c{font:400 13px/1.2 ${BODY};color:var(--mute);font-variant-numeric:tabular-nums;margin-left:auto;padding-right:84px}
body.v2 #theme{position:absolute;top:12px;right:24px;float:none;padding:3px 10px;font-size:12px;border-radius:4px;cursor:pointer}
body.v2 .ctrl{display:flex;flex-wrap:wrap;gap:8px 28px;margin:0;font-size:12px}
body.v2 .ctrl .row{margin:0;gap:4px 5px}
body.v2 .ctrl .row b{min-width:0;margin:0 5px 0 0 !important;font:500 12px/1 ${BODY};color:var(--mute)}
body.v2 .ctrl .row b + label ~ b{margin-left:20px !important}
body.v2 select{font:inherit;font-size:12px;padding:2px 4px;border-radius:4px}
body.v2 button.tiny{border:0;background:none;color:var(--mute);text-decoration:underline;text-underline-offset:2px;cursor:pointer;font-size:11.5px;padding:0 3px}
body.v2 button.tiny:hover{color:var(--fg)}
body.v2 #theme.tiny{border:1px solid var(--line);text-decoration:none;background:var(--panel)}

/* tick boxes and radio buttons of the header and the section headings, drawn as chips:
   square corners = any number can be on, round = one of the row */
body.v2 header label,body.v2 .sec > h2 label{position:relative;display:inline-flex;align-items:center;gap:5px;padding:2px 9px;
  border:1px solid var(--line);border-radius:4px;background:var(--panel);font:400 12px/1.5 ${BODY};color:var(--fg);user-select:none}
body.v2 header label:has(input[type=radio]),body.v2 .sec > h2 label:has(input[type=radio]){border-radius:999px}
body.v2 header label input:not([type=text]),body.v2 .sec > h2 label input:not([type=text]){appearance:none;-webkit-appearance:none;position:absolute;inset:0;margin:0;opacity:0;cursor:pointer}
body.v2 header label:hover,body.v2 .sec > h2 label:hover{border-color:var(--mute)}
body.v2 header label:has(input:checked),body.v2 .sec > h2 label:has(input:checked){background:var(--accent);border-color:var(--accent);color:var(--on) !important}
body.v2 header label:has(input:disabled),body.v2 .sec > h2 label:has(input:disabled){opacity:.4;border-style:dashed}
body.v2 label:has(input:focus-visible),body.v2 button:focus-visible,body.v2 select:focus-visible,body.v2 a:focus-visible{outline:2px solid var(--focus);outline-offset:2px}

body.v2 .v2nav{display:flex;gap:2px 22px;flex-wrap:wrap;margin:10px 0 0;font:500 13px/1 ${DISP};letter-spacing:.02em}
body.v2 .v2nav a{color:var(--mute);text-decoration:none;padding:7px 0 8px;border-bottom:3px solid transparent}
body.v2 .v2nav a:hover{color:var(--fg)}
body.v2 .v2nav a[hidden]{display:none}
body.v2 .v2nav a.on{color:var(--fg);border-bottom-color:var(--accent)}

/* ---- sections ---- */
body.v2 .sec{scroll-margin-top:calc(var(--hh) + 6px);padding:20px 0 6px;border-top:1px solid var(--line);margin-top:22px}
body.v2 header + .sec{border-top:0;margin-top:0}
body.v2 .sec > h2{font:600 19px/1.25 ${DISP};letter-spacing:.01em;margin:0 24px 8px}
body.v2 .sec > h2 > span:not(.fold){display:flex;flex-wrap:wrap;align-items:center;gap:4px 5px;margin:7px 0 0 1.1em;max-width:150ch;
  font:400 12.5px/1.45 ${BODY} !important;letter-spacing:0;color:var(--mute)}
body.v2 .fold{color:var(--mute);font-size:14px}
body.v2 .note{margin:0 24px 8px calc(24px + 1.1em * 1.46);max-width:130ch;font-size:12px;line-height:1.5}
body.v2 .grid,body.v2 .grid4,body.v2 .grid5,body.v2 #mcbox,body.v2 #ligs{padding:0 24px !important;gap:10px !important}
body.v2 .p,body.v2 .mcp,body.v2 .m3l{border:1px solid var(--line);border-radius:3px}
body.v2 .mcrow .p,body.v2 #m3grfplot{border:0}
body.v2 .mcp{padding:6px}
body.v2 .mcp > select{font:600 13px/1.3 ${DISP};border:0;border-bottom:1px solid var(--soft);border-radius:0;padding:3px 2px}
body.v2 .masel{left:auto;right:6px}
/* the contribution panels follow the highlighted iterations: their own pickers are titles here */
body.v2 #mcn{display:none}
body.v2 .mcp > select{pointer-events:none;appearance:none;-webkit-appearance:none;background:none}
body.v2 .v2hl{flex-basis:100%}
body.v2 .v2slot{display:inline-flex;align-items:center;gap:5px;padding:1px 4px 1px 8px;border:1px solid var(--line);border-radius:4px;background:var(--panel)}
body.v2 .v2slot select{border:0;background:transparent;color:var(--fg);max-width:230px;padding:2px 0;font-weight:500}
body.v2 .v2slot select option{background:var(--panel);color:var(--fg)}
body.v2 .v2slot.empty{border-style:dashed} body.v2 .v2slot.empty select{color:var(--mute);font-weight:400}
body.v2 .v2hl .v2hint{color:var(--mute);font-size:11.5px;margin-left:6px}
body.v2 .v2hl .v2hint.warn{color:var(--focus);font-weight:600}
body.v2 .m3l > p.note{display:none}
body.v2 .sec > h3{font:600 15.5px/1.3 ${DISP};letter-spacing:.01em;margin:22px 24px 8px calc(24px + 1.1em * 1.46)}
body.v2 .v2cmp[hidden]{display:none}
/* ---- project page: the participants' tables ---- */
body.v2 .projsec{scroll-margin-top:calc(var(--hh) + 6px);padding:20px 0 6px}
body.v2 .projsec > h2{font:600 19px/1.25 ${DISP};letter-spacing:.01em;margin:0 24px 8px}
body.v2 .projsec h3{font:600 15px/1.3 ${DISP};margin:10px 0 4px} body.v2 .projsec .mut{font-family:${BODY}}
body.v2 .projsec .pctl{margin:4px 24px 8px;font-size:12px} body.v2 .projsec .pctl b{font-weight:500;color:var(--mute)}
body.v2 .projsec .pgrid{padding:0 24px;gap:14px}
body.v2 .projsec .tabscroll{border:1px solid var(--line);border-radius:3px;background:var(--panel);margin:4px 0}
body.v2 .projsec table{font-size:12px;width:100%}
body.v2 .projsec td,body.v2 .projsec th{border:0;border-bottom:1px solid var(--soft);padding:3px 7px;white-space:nowrap}
body.v2 .projsec th{font:500 12px/1.4 ${DISP};letter-spacing:.02em;color:var(--mute);background:var(--th);border-bottom:1px solid var(--line)}
body.v2 .projsec tr.sum td{border-top:1px solid var(--mute)}
body.v2 .leg{margin:10px 24px 0;gap:5px 18px;justify-content:flex-start;color:var(--mute)}

/* ---- summary table ---- */
body.v2 .topbox{padding:0 24px;gap:10px;grid-template-columns:minmax(0,max-content) minmax(300px,1fr) minmax(320px,1.15fr)}
@media (max-width:1300px){body.v2 .topbox{grid-template-columns:1fr 1fr}} body.v2 .single .topbox{grid-template-columns:minmax(420px,1.2fr) minmax(360px,1fr)} body.v2 .single .m3l,body.v2 .single .m3r{height:min(80vh,820px)} @media (max-width:900px){body.v2 .single .topbox{grid-template-columns:1fr}} @media (max-width:800px){body.v2 .topbox{grid-template-columns:1fr}}
/* the first column is as wide as the table and no wider: the notes under it wrap to that width */
body.v2 .topbox > div:first-child{min-width:0} body.v2 .actsets,body.v2 .notes{width:0;min-width:100%}
body.v2 .tabscroll{margin:0;border:1px solid var(--line);border-radius:3px;background:var(--panel)}
body.v2 table{font-variant-numeric:tabular-nums}
body.v2 #tab table{font-size:12px}
body.v2 #tab td,body.v2 #tab th{border:0;border-bottom:1px solid var(--soft);padding:3px 6px;white-space:nowrap}
body.v2 #tab th{font:500 12px/1.4 ${DISP};letter-spacing:.02em;color:var(--mute);background:var(--th);border-bottom:1px solid var(--line)}
body.v2 #tab tr:first-child th[colspan]{text-align:center;color:var(--fg);border-left:1px solid var(--line)}
body.v2 #tab tr[style]{background:none !important}
body.v2 #tab tr:hover td:first-child{box-shadow:inset 3px 0 0 var(--accent)}
body.v2 #tab .gsep{border-left:1px solid var(--line)}
body.v2 .actsets .v2key span{padding:0 5px;border-radius:2px}
body.v2 #tab td:first-child label{display:inline-flex;align-items:center;gap:5px;font-weight:500}
body.v2 #tab input[type=checkbox]{accent-color:var(--accent);margin:0}
body.v2 #tab td.lnk a{text-decoration:none;color:var(--mute);border-bottom:1px solid var(--line)}
body.v2 #tab td.lnk a:hover{color:var(--fg);border-bottom-color:var(--fg)}
body.v2 .sw{width:11px;height:11px;border-radius:50%;margin:0}
body.v2 .actsets{margin:10px 0 0;max-width:none;font-size:11.5px;line-height:1.5;overflow-wrap:anywhere}
body.v2 .notes{margin:10px 0 0}
body.v2 .m3bar{font-size:12px;flex-wrap:wrap;row-gap:4px} body.v2 .m3bar select{max-width:100%} body.v2 .m3bar b{font:600 14px ${DISP}}
body.v2 .m3l .note{margin:0 10px 6px !important}
body.v2 input[type=range]{accent-color:var(--accent)}

/* ---- intro text: a column that can be read ---- */
body.v2 .intro{margin:0 24px 0 calc(24px + 1.1em * 1.46);max-width:86ch;font-size:13.5px;line-height:1.6}
body.v2 .intro h3,body.v2 .intro h4,body.v2 .intro h5{font-family:${DISP};letter-spacing:.01em;margin:18px 0 4px}
body.v2 .intro table.md{font-size:12.5px;max-width:none} body.v2 .intro table.md th{font-family:${DISP};font-weight:500}
body.v2 .intro table.md td,body.v2 .intro table.md th{border:0;border-bottom:1px solid var(--soft);padding:4px 10px 4px 0}
body.v2 .intro hr{border:0;border-top:1px solid var(--line);margin:16px 0}
body.v2 code{font-size:.92em;background:var(--soft);padding:0 4px;border-radius:3px}
@media (max-width:900px){body.v2 .grid,body.v2 .grid4{grid-template-columns:1fr}body.v2 .grid5{grid-template-columns:repeat(2,minmax(0,1fr))}
  body.v2 h1 .v2c{margin-left:0}}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
`;

/** a Plotly layout as sessionhtml.js built it -> the same layout in this skin's type and colours */
function skinLayout(layout) {
  if (!layout || typeof layout !== "object") return layout;
  const T = THEME[document.body.classList.contains("dark") ? "dark" : "light"], L = { ...layout };
  const size = (L.font && L.font.size) || 13;
  L.font = { ...(L.font || {}), family: BODY, color: T.fg, size: Math.min(size, 12.5) };
  if (L.title) {
    const t = typeof L.title === "string" ? { text: L.title } : { ...L.title };
    const ts = (t.font && t.font.size) || 15;
    t.font = { ...(t.font || {}), family: DISP, color: T.fg, size: ts <= 13 ? 12 : 14.5 };
    Object.assign(t, { x: 0, xref: "paper", xanchor: "left" });
    L.title = t;
  }
  for (const k of Object.keys(L)) {
    if (!/^[xy]axis\d*$/.test(k) || !L[k]) continue;
    const a = { ...L[k], gridcolor: T.grid, zerolinecolor: T.zero, linecolor: T.line };
    a.tickfont = { ...(a.tickfont || {}), color: T.mute };
    if (a.title) { const at = typeof a.title === "string" ? { text: a.title } : { ...a.title };
      at.font = { ...(at.font || {}), color: T.mute, size: Math.min((at.font && at.font.size) || 12, 11.5) }; at.standoff = 6; a.title = at; }
    L[k] = a;
  }
  if (L.legend) L.legend = { ...L.legend, font: { ...(L.legend.font || {}), family: BODY, color: T.fg } };
  return L;
}

/** an iteration's label -> the model's name, for the plots' legends and hover boxes (the table keeps the
 *  full label): "GPK_v4_017 res 1Nm" -> "GPK_v4_017", "GPK_v4_020b patella fit pyosim" -> "GPK_v4_020b pyosim",
 *  "Rajagopal 2015 res 1Nm" -> "Rajagopal 2015". The engine tag "pyosim" stays: it is not a setting of the model. */
function modelName(label) {
  const l = String(label || "").trim(), py = /\spyosim$/i.test(l) ? " pyosim" : "", first = l.split(/\s+/)[0];
  if (first.includes("_")) return first + py;
  return l.replace(/\s+res\s+\S+/i, "").trim() || l;
}
let NAMES = [];                                                  // [[label, model name]], longest label first
const shortText = (t) => { if (typeof t !== "string") return t; for (const [a, b] of NAMES) if (t.includes(a)) t = t.split(a).join(b); return t; };
function skinTraces(data) {
  if (!Array.isArray(data) || !NAMES.length) return data;
  return data.map((tr) => { if (!tr || typeof tr !== "object") return tr; const o = { ...tr };
    for (const k of ["name", "hovertemplate", "text"]) if (typeof o[k] === "string") o[k] = shortText(o[k]);
    return o; });
}

function skinPlotly() {
  const P = window.Plotly;
  if (!P || P.__v2) return;
  for (const fn of ["react", "newPlot"]) {
    const f = P[fn];
    P[fn] = function (gd, data, layout, ...rest) { let l = layout, d = data; try { l = skinLayout(layout); d = skinTraces(data); } catch (e) { /* the plain figure */ } return f.call(this, gd, d, l, ...rest); };
  }
  P.__v2 = true;
}

/** the words of a section heading before its tick boxes / its explanation */
function sectionName(h2) {
  let s = "";
  for (const n of h2.childNodes) { if (n.nodeType === 3 && n.textContent.trim()) { s = n.textContent.trim(); break; } }
  s = (s || h2.textContent).replace(/\s*[(:].*$/s, "").trim();
  return s.replace(/^Muscle-group contributions at the JCF peak$/, "Contributions at the JCF peak").replace(/^Summary per iteration$/, "Summary");
}

/** The highlighted iterations (the table's "3D" column, 3 at most) as pickers in the sticky header, and the
 *  muscle-contribution panels slaved to them: one panel per highlighted iteration, in the table's order.
 *  sessionhtml.js keeps the highlight list to itself, so everything goes through its own controls: a picker
 *  ticks / unticks the table's 3D boxes, the panels are set through their (hidden) count and iteration pickers. */
function highlights(root) {
  const tab = root.querySelector("#tab"), ctrl = root.querySelector("header .ctrl");
  if (!tab || !ctrl) return () => {};
  const row = document.createElement("div"); row.className = "row v2hl"; ctrl.appendChild(row);
  const boxes = () => [...tab.querySelectorAll("input[data-hl]")];
  const info = (cb) => { const tr = cb.closest("tr"), sw = tr && tr.querySelector(".sw"), lab = tr && tr.querySelector("td label");
    return { name: cb.dataset.hl, label: lab ? lab.textContent.trim() : cb.dataset.hl, color: sw ? sw.style.background : "" }; };
  const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
  const paint = () => {
    // Lines "per method" / "per participant" / "groups": the iteration is the one picked next to the Lines buttons, no highlights (2026-12-03)
    const by = (root.querySelector("input[name=by]:checked") || {}).value;
    row.style.display = by && by !== "it" ? "none" : "";
    const all = boxes(), on = all.filter((c) => c.checked).slice(0, 3), free = all.filter((c) => !c.disabled || c.checked);
    const b = el("b", "", "Highlight"); b.title = "up to 3 iterations: their models in the 3D view, their lines thick in the plots, their panels under Muscle contributions";
    row.replaceChildren(b);
    for (let k = 0; k < Math.min(3, on.length + 1); k++) {
      const cur = on[k] ? info(on[k]) : null, slot = el("span", "v2slot" + (cur ? "" : " empty")), dot = el("i", "sw"), sel = el("select");
      dot.style.background = cur ? cur.color : "transparent"; sel.dataset.slot = k;
      sel.setAttribute("aria-label", cur ? `highlighted iteration ${k + 1}` : "highlight another iteration");
      const none = el("option", "", cur ? "remove" : "add an iteration"); none.value = ""; sel.appendChild(none);
      for (const c of free) { const f = info(c), o = el("option", "", f.label); o.value = f.name;
        o.selected = !!cur && cur.name === f.name; o.disabled = c.checked && !(cur && cur.name === f.name); sel.appendChild(o); }
      slot.append(dot, sel); row.appendChild(slot);
    }
    row.appendChild(el("span", "v2hint", "3D view, thick lines, contribution panels"));
  };
  // "overlay models" is the 3D view's own tick ("overlay", in its bar): no copy in the sticky header (2026-12-02)
  row.addEventListener("change", (ev) => {
    const sel = ev.target.closest && ev.target.closest("select[data-slot]"); if (!sel) return;
    const all = boxes(), on = all.filter((c) => c.checked), old = on[+sel.dataset.slot], nw = all.find((c) => c.dataset.hl === sel.value);
    if (old && old !== nw) old.click();                          // untick first: the page keeps 3 at most
    if (nw && !nw.checked) nw.click();
  });
  // a 4th tick is refused (the page itself would drop the oldest highlight to make room)
  let warnT = 0;
  document.addEventListener("click", (ev) => {
    const t = ev.target; if (!t || !t.matches || !t.matches("#tab input[data-hl]") || !t.checked) return;
    if (boxes().filter((c) => c.checked).length <= 3) return;
    ev.preventDefault(); ev.stopPropagation();
    const h = row.querySelector(".v2hint"); if (!h) return;
    h.textContent = "3 highlights at most: remove one first"; h.classList.add("warn");
    clearTimeout(warnT); warnT = setTimeout(() => paint(), 2500);
  }, { capture: true, ...SIG() });
  const sync = () => {
    const by = (root.querySelector("input[name=by]:checked") || {}).value;
    if (by && by !== "it") return;                               // the page lays those panels out itself
    const on = boxes().filter((c) => c.checked).map((c) => c.dataset.hl).slice(0, 3), nsel = root.querySelector("#mcn");
    if (!on.length || !nsel) return;
    if (+nsel.value !== on.length) { nsel.value = on.length; nsel.dispatchEvent(new Event("change")); }
    for (let k = 0; k < on.length; k++) {
      const s = root.querySelector(`#mcbox select[data-mc="${k}"]`);
      if (s && s.value !== on[k]) { s.value = on[k]; s.dispatchEvent(new Event("change")); }
    }
  };
  // the panels' own count picker is hidden here: take its "· panels" caption away too, and say where the pick is made
  const nsel = root.querySelector("#mcn");
  if (nsel && nsel.previousSibling && nsel.previousSibling.nodeType === 3) nsel.previousSibling.textContent = "";
  { const w = root.querySelector("#mcwhat");
    if (w) { w.dataset.base = "one panel per highlighted iteration (Highlight, in the bar above, or the table's 3D column)"; w.textContent = w.dataset.base; } }
  return () => { try { paint(); sync(); } catch (e) { console.warn("summary_v2 highlights", e); } };
}

/** "Joint moments" becomes the second half of "Joint kinematics": one section, one link in the bar */
function mergeKinematicsAndMoments(root) {
  const secs = [...root.querySelectorAll(".sec")], head = (s) => (s.querySelector(":scope > h2") || {}).textContent || "";
  const kin = secs.find((s) => /^\W*Joint kinematics/.test(head(s))), mom = secs.find((s) => /^\W*Joint moments/.test(head(s)));
  if (!kin || !mom || kin === mom) return;
  const h2 = mom.querySelector(":scope > h2"), h3 = document.createElement("h3");
  h3.textContent = h2.textContent.replace(/^[▾▸\s]+/, "");
  h2.remove();
  kin.append(h3, ...mom.childNodes); mom.remove();
  for (const n of kin.querySelector(":scope > h2").childNodes) if (n.nodeType === 3 && /Joint kinematics/.test(n.textContent)) { n.textContent = "Joint kinematics and moments "; break; }
}

async function inflate(b64) {
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  return JSON.parse(await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"))).text());
}

/** "compare methods" (a chip next to Arrange): a section under the summary with the joint contact force of
 *  EVERY method the highlighted iterations have, on one plot per joint -- colour = iteration, line style =
 *  method, dashed black = in vivo; mean over the ticked trials, the side picked above. Drawn by this skin
 *  from the same reduced curves the page uses (sessionhtml.js shows one method at a time). */
function compareMethods(data, root) {
  const JOINTS = ["hip", "knee", "ankle"], DASH = ["solid", "dash", "dot", "dashdot", "longdash", "longdashdot"], PCT = Array.from({ length: 101 }, (_, i) => i);
  const arrange = (root.querySelector("header input[name=md]") || {}).closest ? root.querySelector("header input[name=md]").closest(".row") : null;
  const first = [...root.querySelectorAll(".sec")].find((s) => s.querySelector("#tab"));
  if (!arrange || !first) return () => {};
  const lab = document.createElement("label"), cb = document.createElement("input"); cb.type = "checkbox";
  lab.append(cb, "compare methods"); lab.title = "joint contact force of every method of the highlighted iterations, on one plot per joint";
  lab.style.marginLeft = "14px"; arrange.appendChild(lab);
  const sec = document.createElement("section"); sec.className = "sec v2cmp"; sec.hidden = true;
  sec.innerHTML = `<h2><span class=fold>▾</span>Methods compared: joint contact force</h2>
    <p class=note>every method the highlighted iterations have. Colour = iteration, line style = method, dashed black = in vivo. Mean over the ticked trials, BW.</p>
    <div class=grid>${JOINTS.map((j) => `<div class=p id=v2cmp_${j}></div>`).join("")}</div>`;
  first.after(sec);
  const KEY = "bioscout.session.v2.compare";
  try { cb.checked = localStorage.getItem(KEY) === "1"; } catch (e) { /* no storage */ }
  let runs = null;                                               // [{it, trial, R}], inflated the first time it is asked for
  const load = async () => { if (!runs) { runs = [];
    for (const t of data.trials || []) { try { if (t.r) runs.push({ it: t.it, trial: t.trial, R: (await inflate(t.r)).R }); } catch (e) { /* skipped */ } } } return runs; };
  const mean = (ys) => PCT.map((i) => { const v = ys.map((y) => y[i]).filter(Number.isFinite); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; });
  let busy = false, again = false;
  const draw = async () => {
    sec.hidden = !cb.checked;
    if (!cb.checked || !window.Plotly) return;
    if (busy) { again = true; return; }
    busy = true;
    try {
      const E = await load(), dark = document.body.classList.contains("dark");
      const trials = new Set([...root.querySelectorAll("header input[data-g=tr]:checked")].map((x) => x.value));
      const side = (root.querySelector("header input[name=sd]:checked") || {}).value || data.side || "r";
      const hl = [...root.querySelectorAll("#tab input[data-hl]:checked")].slice(0, 3).map((c) => { const tr = c.closest("tr"), sw = tr && tr.querySelector(".sw");
        const it = (data.iterations || []).find((i) => i.name === c.dataset.hl) || {}; return { name: c.dataset.hl, label: modelName(it.label || c.dataset.hl), color: sw ? sw.style.background : "#888" }; });
      const meths = [...root.querySelectorAll("header input[name=me]")].filter((x) => !x.disabled).map((x) => ({ key: x.value, label: x.closest("label").textContent.trim() }));
      for (const j of JOINTS) {
        const tr = [];
        hl.forEach((it, n) => { const es = E.filter((e) => e.it === it.name && trials.has(e.trial));
          meths.forEach((m, k) => { const ys = es.map((e) => { const J = ((e.R.sides[side] || {}).joints || {})[j]; return J && J.m[m.key] && J.m[m.key].jcf; }).filter(Boolean);
            if (ys.length) tr.push({ x: PCT, y: mean(ys), mode: "lines", line: { color: it.color, width: 2, dash: DASH[k % DASH.length] },
              name: n === 0 || hl.length === 1 ? m.label : `${it.label} · ${m.label}`, legendgroup: m.key, showlegend: n === 0 && j === "hip",
              hovertemplate: `${it.label} · ${m.label}: %{y:.2f} BW<extra></extra>` }); }); });
        const seen = new Set(), iv = [];
        for (const e of E) if (trials.has(e.trial) && !seen.has(e.trial) && e.R.invivo && e.R.invivo[j] && (!e.R.invivo.side || e.R.invivo.side === side)) { seen.add(e.trial); iv.push(e.R.invivo[j]); }
        if (iv.length) tr.push({ x: PCT, y: mean(iv), mode: "lines", line: { color: dark ? "#e6e6e6" : "#000", width: 2, dash: "dash" }, name: "in vivo", showlegend: j === "hip", hovertemplate: "in vivo: %{y:.2f} BW<extra></extra>" });
        await window.Plotly.react(`v2cmp_${j}`, tr, { title: { text: `${j} JCF, all methods`, font: { size: 16 } }, margin: { l: 56, r: 8, t: 34, b: 40 },
          xaxis: { title: { text: "% of trial window" }, range: [0, 100] }, yaxis: { title: { text: "BW" }, zeroline: true, rangemode: "tozero" },
          showlegend: j === "hip", legend: { font: { size: 10 }, x: 0, y: 1, bgcolor: dark ? "rgba(22,29,32,0.8)" : "rgba(255,255,255,0.75)" },
          paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", hovermode: "x unified",
          annotations: tr.length ? [] : [{ text: "no joint contact force for the highlighted iterations", showarrow: false, xref: "paper", yref: "paper", x: 0.5, y: 0.5 }] },
          { displayModeBar: false, responsive: true });
      }
    } catch (e) { console.warn("summary_v2 compare methods", e); }
    busy = false; if (again) { again = false; draw(); }
  };
  lab.addEventListener("change", (ev) => { ev.stopPropagation(); try { localStorage.setItem(KEY, cb.checked ? "1" : "0"); } catch (e) { /* no storage */ } draw(); });
  return draw;
}

/** Summary table: every RMSE and r² cell gets its own colour (the page tints whole rows by one RMSE instead).
 *  r² on its own scale: 1 = green, 0 = red, 0.5 = none. RMSE has no natural scale (BW, N m/kg, 0-1), so each
 *  RMSE column is graded over the ticked iterations: lowest = green, highest = red; a lone value stays plain. */
function colourTable(tab) {
  const table = tab.querySelector("table"); if (!table) return;
  const rows = [...table.rows], h1 = rows[0], h2 = rows[1]; if (!h1 || !h2) return;
  const lead = [...h1.cells].filter((c) => c.rowSpan > 1).length, sub = [...h2.cells].map((c) => c.textContent.trim());
  const body = rows.slice(2).filter((r) => !r.classList.contains("off") && r.querySelector("input[data-g=it]"));
  const num = (td) => { const m = td && /^\s*(-?\d+(?:\.\d+)?)/.exec(td.textContent); return m ? +m[1] : NaN; };
  const paint = (td, x) => { const a = (Math.abs(x - 0.5) * 2 * 0.55).toFixed(3); td.style.background = x < 0.5 ? `rgba(44,160,44,${a})` : `rgba(214,39,40,${a})`; };
  sub.forEach((name, k) => {
    const cells = body.map((r) => r.cells[lead + k]).filter(Boolean), vals = cells.map(num);
    if (/^r\s*[²2]/i.test(name)) cells.forEach((td, i) => { if (Number.isFinite(vals[i])) paint(td, 1 - Math.min(1, Math.max(0, vals[i]))); });
    else if (/RMSE/i.test(name)) { const f = vals.filter(Number.isFinite), lo = Math.min(...f), hi = Math.max(...f);
      if (f.length > 1 && hi > lo) cells.forEach((td, i) => { if (Number.isFinite(vals[i])) paint(td, (vals[i] - lo) / (hi - lo)); }); }
  });
  const sets = tab.querySelector(".actsets");
  if (sets) {
    for (const p of sets.querySelectorAll("p")) if (/row colour/.test(p.textContent)) p.remove();
    const key = document.createElement("p"); key.className = "v2key";
    key.innerHTML = '<b>cell colour</b> <span style="background:rgba(44,160,44,.5)">good</span> r² near 1, lowest RMSE of its column &nbsp; <span style="background:rgba(214,39,40,.5)">poor</span> r² near 0, highest RMSE of its column';
    sets.prepend(key);
  }
}

function afterDraw(data, root, project = false) {
  const hdr = root.querySelector("header"); if (!hdr) return;
  // title line: session, what the page is, how much is on it (the project page keeps its own heading)
  const h1 = hdr.querySelector("h1");
  if (h1 && !project) {
    const mk = (cls, txt) => { const s = document.createElement("span"); s.className = cls; s.textContent = txt; return s; };
    const nIt = new Set((data.trials || []).map((t) => t.it)).size, nRun = (data.trials || []).length;
    h1.replaceChildren(mk("v2t", data.title), mk("v2s", "session summary"),
      mk("v2c", `${nIt} iteration${nIt === 1 ? "" : "s"}, ${nRun} trial run${nRun === 1 ? "" : "s"}`));
  }
  try { mergeKinematicsAndMoments(root); } catch (e) { console.warn("summary_v2 merge", e); }
  let cmp = () => {};
  if (!project) { try { cmp = compareMethods(data, root); } catch (e) { console.warn("summary_v2 compare methods", e); } }   // the project's runs come already unpacked
  // section bar: one link per foldable section, the one being read is underlined
  const secs = [...root.querySelectorAll(".sec, .projsec")].filter((s) => s.querySelector(":scope > h2"));
  if (secs.length > 1) {
    const nav = document.createElement("nav"); nav.className = "v2nav"; nav.setAttribute("aria-label", "sections");
    const links = secs.map((s) => {
      const h = s.querySelector(":scope > h2"), a = document.createElement("a");
      a.href = "#"; a.textContent = sectionName(h);
      a.onclick = (ev) => { ev.preventDefault();
        if (s.classList.contains("folded")) { const f = h.querySelector(".fold"); (f || h).click(); }
        s.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" }); };
      if (s.classList.contains("v2cmp")) { a.hidden = s.hidden; new MutationObserver(() => { a.hidden = s.hidden; }).observe(s, { attributes: true, attributeFilter: ["hidden"] }); }
      nav.appendChild(a); return a;
    });
    hdr.appendChild(nav);
    const spy = () => { const y = hdr.offsetHeight + 40; let k = 0;
      secs.forEach((s, i) => { if (!s.hidden && s.getBoundingClientRect().top <= y) k = i; });
      links.forEach((a, i) => a.classList.toggle("on", i === k)); };
    let q = 0; window.addEventListener("scroll", () => { if (!q) q = requestAnimationFrame(() => { q = 0; spy(); }); }, { passive: true, ...SIG() });
    spy();
  }
  // the sticky header's height: sections scroll to just below it
  const setH = () => document.body.style.setProperty("--hh", hdr.offsetHeight + "px");
  setH(); if (window.ResizeObserver) new ResizeObserver(setH).observe(hdr);
  // the table's second header row sticks under the first, whatever height this skin gives it
  const tab = root.querySelector("#tab");
  if (tab) {
    const fix = () => { const r = tab.querySelector("tr"); if (!r) return; const h = r.getBoundingClientRect().height;
      tab.querySelectorAll(".tabscroll tr:nth-child(2) th").forEach((th) => { th.style.top = h + "px"; }); };
    const hl = highlights(root);
    // the page rebuilds the table on every tick, which put its scroll back at the top: keep the place
    let sy = 0, sx = 0;
    tab.addEventListener("scroll", (ev) => { const t = ev.target; if (t.classList && t.classList.contains("tabscroll")) { sy = t.scrollTop; sx = t.scrollLeft; } }, true);
    const keep = () => { const sc = tab.querySelector(".tabscroll"); if (sc && (sy || sx)) { sc.scrollTop = sy; sc.scrollLeft = sx; } };
    const upd = () => { fix(); keep(); try { colourTable(tab); } catch (e) { console.warn("summary_v2 table colours", e); } hl(); cmp(); };
    upd(); new MutationObserver(upd).observe(tab, { childList: true });   // the table is rebuilt on every redraw
  }
  // the footer names the command that builds THIS page
  for (const p of root.querySelectorAll("p.note")) if (/built by bioscout/.test(p.textContent)) {
    p.innerHTML = project ? "built by bioscout (plot/project_summary.py, summary_web/sessionhtml.js + sessionskin_v2.js). Rebuild: <code>bioscout plot project_summary &lt;project&gt;</code>"
      : "built by bioscout (plot/session_summary_v2.py, summary_web/sessionhtml.js + sessionskin_v2.js). Rebuild: <code>bioscout plot session_summary &lt;session&gt;</code>"; }
}

let LIVE = null;                                                 // the listeners of the page drawn last (the live view redraws)
const SIG = () => (LIVE ? { signal: LIVE.signal } : {});

/** sessionPage(data, root) in this skin. Returns what sessionPage returns (the live page's setRunning);
 *  may be called again on a fresh root: the previous call's window / document listeners are dropped. */
export async function sessionPageV2(data, root) {
  if (LIVE) LIVE.abort();
  LIVE = typeof AbortController === "function" ? new AbortController() : null;
  document.body.classList.add("v2");
  if (!document.getElementById("v2css")) { const st = document.createElement("style"); st.id = "v2css"; st.textContent = CSS; document.head.appendChild(st); }
  NAMES = (data.iterations || []).map((i) => [String(i.label || i.name || ""), modelName(i.label || i.name)])
    .filter(([a, b]) => a && a !== b).sort((x, y) => y[0].length - x[0].length);
  skinPlotly();
  const api = await sessionPage(data, root);
  try { afterDraw(data, root); } catch (e) { console.warn("summary_v2 skin", e); }
  window.dispatchEvent(new Event("resize"));                    // the plots fit the panels the skin resized
  return api;
}

/** projectPage(P, root) (<project>/summary_project.html, the live project view) in this skin. The project page
 *  draws a session page inside itself and draws it again when the task changes, so the skin is put on every
 *  time a finished page appears under root. */
export async function projectPageV2(P, root) {
  if (LIVE) LIVE.abort();
  LIVE = typeof AbortController === "function" ? new AbortController() : null;
  document.body.classList.add("v2");
  if (!document.getElementById("v2css")) { const st = document.createElement("style"); st.id = "v2css"; st.textContent = CSS; document.head.appendChild(st); }
  const seen = new Set();
  for (const S of P.sessions || []) for (const i of S.iterations || []) seen.add(String(i.label || i.name || ""));
  NAMES = [...seen].map((l) => [l, modelName(l)]).filter(([a, b]) => a && a !== b).sort((x, y) => y[0].length - x[0].length);
  skinPlotly();
  const done = new WeakSet();
  const dress = () => {
    const inner = root.firstElementChild;
    if (!inner || done.has(inner) || !inner.querySelector(".projsec #pbody table") || !inner.querySelector("header")) return;
    done.add(inner);
    try { afterDraw({ title: P.title, iterations: [], trials: [] }, inner, true); } catch (e) { console.warn("summary_v2 skin (project)", e); }
    window.dispatchEvent(new Event("resize"));
  };
  const mo = new MutationObserver(dress); mo.observe(root, { childList: true, subtree: true });
  if (LIVE) LIVE.signal.addEventListener("abort", () => mo.disconnect());
  const api = await projectPage(P, root);
  dress();
  return api;
}
