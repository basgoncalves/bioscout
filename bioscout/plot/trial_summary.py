"""<trial>/summary.html -- the live results page, written by bioscout for every trial.

The page code lives HERE, in ``bioscout/plot/summary_web/`` (``summaryhtml.js``,
the single source; ``simfigs.js``; Plotly). The live page serves the same files
and bioscout_web loads ``summaryhtml.js`` from jsDelivr, so all three look the
same with nothing to sync. bioscout writes ONE self-contained file per trial:

  * the trial's result files (gathered by :func:`bioscout.plot.live.collect`,
    the same data the live page shows),
  * the page code and Plotly 2.35.2, inline -- opens offline, no server.

When opened, the page runs ``summaryData`` + ``summaryHtml`` on that data and
replaces itself with the result. A stage that has not run yet simply has no
files, so its parts of the page stay empty (methods greyed out).

Written at the end of every ``Iteration.run`` for each trial it touched, and by

    bioscout plot trial_summary <trial | iteration | session folder>
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

SUMMARY = "summary.html"
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "summary_web")


def _read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def _inert(text):
    """Text safe inside <script type="text/plain">: only '</script' can end it.

    '</body', '</head' and '</html' are hidden too: dev servers (VS Code Live Server,
    browser-sync) inject their reload script before the FIRST '</body>' in the file,
    and the embedded page code contains that string -- the injection then lands
    inside js-summary and the page fails with 'SyntaxError: Unexpected end of input'.
    The boot code turns every '<#!/' back into '</'."""
    # a placeholder, not "<\\/script": that spelling already occurs in the page code
    # itself (its regexes), and un-escaping it there would break them
    return re.sub(r"</(script|body|head|html)", r"<#!/\1", text, flags=re.I)


# The bootstrap: load simfigs.js and summaryhtml.js as real ES modules from blob
# URLs (the page code runs unmodified), build the page, swap it in.
BOOT = r"""
const txt = (id) => document.getElementById(id).textContent.replace(/<#!\//g, "</");
const blob = (s) => URL.createObjectURL(new Blob([s], { type: "text/javascript" }));
const fail = (m) => { document.body.innerHTML = `<p style="font:14px system-ui;padding:40px;color:#b00">${m}</p>`; };
try {
  const simfigs = blob(txt("js-simfigs"));
  const summary = blob(txt("js-summary").replace(/(["'])\.\/simfigs\.js\1/g, JSON.stringify(simfigs)));
  const { summaryData, summaryHtml } = await import(summary);
  const d = JSON.parse(txt("data"));
  const D = summaryData(d.files || {}, { mass: d.mass, emgMap: d.emgMap, measuredSide: d.side });
  if (!D) {
    document.title = d.title;
    document.body.innerHTML = `<div style="font:14px system-ui;padding:40px;color:#888"><h2 style="color:#333">${d.title}</h2>` +
      `No inverse kinematics yet -- this page fills in as the stages run (rebuild: <code>bioscout plot trial_summary &lt;trial&gt;</code>).</div>`;
  } else {
    const html = summaryHtml(D, { title: d.title, side: d.side, plotly: txt("js-plotly") });
    document.open(); document.write(html); document.close();
  }
} catch (e) { fail("summary page could not be built: " + e); }
"""


def build(trial):
    """HTML text of ``<trial>/summary.html``."""
    from bioscout.plot.live import collect
    d = collect(os.path.abspath(str(trial)))
    data = json.dumps({k: d[k] for k in ("files", "mass", "emgMap", "title", "side")})
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            f"<title>{d['title'].replace('<', '')}</title></head><body>"
            "<p style='font:14px system-ui;padding:40px;color:#888'>loading the summary ...</p>\n"
            f"<script type=text/plain id=data>{_inert(data)}</script>\n"
            f"<script type=text/plain id=js-simfigs>{_inert(_read('simfigs.js'))}</script>\n"
            f"<script type=text/plain id=js-summary>{_inert(_read('summaryhtml.js'))}</script>\n"
            f"<script type=text/plain id=js-plotly>{_inert(_read('plotly-2.35.2.min.js'))}</script>\n"
            f"<script type=module>{BOOT}</script></body></html>")


def write(trial, log=None):
    """Write ``<trial>/summary.html``. Never raises; returns the path or None."""
    try:
        p = os.path.join(os.path.abspath(str(trial)), SUMMARY)
        txt = build(trial)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(txt)
        os.replace(tmp, p)
        if log:
            log(f"  [summary] {p}")
        return p
    except Exception as e:                                       # noqa: BLE001
        if log:
            log(f"  [summary] {os.path.basename(str(trial))}: not written ({type(e).__name__}: {e})")
        return None



def _trials_under(path):
    """A trial folder itself, or every trial folder below an iteration/session folder."""
    path = os.path.abspath(path)
    if os.path.isdir(os.path.join(path, "external_biomechanics")):
        return [path]
    hits = (glob.glob(os.path.join(path, "*", "external_biomechanics"))
            + glob.glob(os.path.join(path, "*", "*", "external_biomechanics"))
            + glob.glob(os.path.join(path, "3_iterations", "*", "*", "external_biomechanics")))
    return sorted({os.path.dirname(h) for h in hits})


def main(argv=None):
    """bioscout plot trial_summary PATH [PATH ...]   (a trial, iteration or session folder)"""
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(main.__doc__)
        return 0 if argv else 2
    bad = 0
    for a in argv:
        trials = _trials_under(a)
        if not trials:
            print(f"[summary] no trial folder (with external_biomechanics/) at or under {a}")
            bad += 1
        for t in trials:
            bad += write(t, log=print) is None
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
