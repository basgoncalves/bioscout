"""plot/session_reduce.py (Python) must give the curves of summaryData + reduce (JavaScript).

Runs the JavaScript with node on the same files; skipped without node or without the example session
(example_data/ is not in the repository)."""
import json
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
WEB = os.path.join(os.path.dirname(HERE), "plot", "summary_web")
TRIALS = [os.path.join(ROOT, "example_data", "orthoload", "simulations", "H1_orthoload", "11_05_06"),
          os.path.join(ROOT, "example_data", "charite", "simulations", "H2R", "11_08_15")]

NODE = r"""
import fs from "fs";
const [web, inp, out] = process.argv.slice(2);
const { summaryData } = await import("file:///" + web.replace(/\\/g, "/") + "/summaryhtml.js");
const src = fs.readFileSync(web + "/sessionhtml.js", "utf8"), cut = (a, b) => src.slice(src.indexOf(a), src.indexOf(b));
const JOINTS = ["hip", "knee", "ankle"], N = 101;
const norm = eval("(" + cut("function norm(", "const mean =") + ")");
const reduce = eval("(" + cut("function reduce(D)", "const CSS =") + ")");
const d = JSON.parse(fs.readFileSync(inp)), D = summaryData(d.files, { mass: d.mass, emgMap: d.emgMap, measuredSide: "r" });
const nb = (o) => (o ? Object.fromEntries(Object.entries(o).map(([b, v]) => [b, v.map((y) => norm(D.t, y))])) : null);
fs.writeFileSync(out, JSON.stringify({ R: reduce(D), B: nb(D.bodies), Q: nb(D.bodyQ) }));
"""


def _trial_dirs():
    import glob
    out = []
    for s in TRIALS:
        out += sorted(os.path.dirname(p) for p in glob.glob(os.path.join(s, "3_iterations", "*", "*", "external_biomechanics")))[:2]
    return out


def _diff(a, b, path, bad):
    if a is None and (b is None or b == {}):
        return
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        if abs(a - b) > 2e-3 + 1e-4 * abs(a):
            bad.append(f"{path}: js {a} py {b}")
    elif isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            bad.append(f"{path}: keys {sorted(set(a) ^ set(b))}")
        for k in set(a) & set(b):
            _diff(a[k], b[k], f"{path}/{k}", bad)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            _diff(x, y, f"{path}[{i}]", bad)
    elif a != b:
        bad.append(f"{path}: js {str(a)[:40]} py {str(b)[:40]}")


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
@pytest.mark.parametrize("trial", _trial_dirs() or [None])
def test_python_matches_javascript(trial, tmp_path):
    if trial is None:
        pytest.skip("no example session on this computer")
    from bioscout.plot.live import collect
    from bioscout.plot.session_reduce import reduce_trial
    from bioscout.plot.session_summary import KEEP_WHOLE, _thin
    d = collect(trial)
    d["files"].pop("model_meshes.json", None)
    files = {k: (v if k in KEEP_WHOLE else _thin(v)) for k, v in d["files"].items()}
    inp, out, js = tmp_path / "in.json", tmp_path / "out.json", tmp_path / "run.mjs"
    inp.write_text(json.dumps({"files": files, "mass": d.get("mass"), "emgMap": d.get("emgMap")}), encoding="utf-8")
    js.write_text(NODE, encoding="utf-8")
    subprocess.run(["node", str(js), WEB, str(inp), str(out)], check=True)
    py = json.loads(json.dumps(reduce_trial(files, d.get("mass"), d.get("emgMap"), "r")))
    py = {k: py[k] for k in ("R", "B", "Q")}             # G / dur / mass: the 3D view's extras, not in reduce()
    bad = []
    _diff(json.loads(out.read_text(encoding="utf-8")), py, "", bad)
    assert not bad, f"{len(bad)} difference(s), first: {bad[:5]}"
