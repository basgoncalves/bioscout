# bioscout v4.0.0 -- implementations

Plan and progress for bioscout 4.0.0 (Python), developed alongside bioscout_web 3.0.0.
Started 2026-12-08 from bioscout 3.3.12. Ticked = in the code now (committed or in the working tree).

## 0. The three ways to see and process data

| | what it is | where |
|---|---|---|
| Terminal / scripts | `bioscout simulate`, `run-tool`, sensitivity CLIs, notebooks | `bioscout/cli.py`, `bioscout/*/cli.py` |
| BioScout Live | local server (port 8790) showing the session that is running now | `bioscout/plot/live.py` |
| BioScout Web | browser app, pyosim in the browser, Analysis > BioScout, Process > Terminal | `C:/Git/bioscout_web` |

Goal: one set of page code and one data contract, so all three show the same thing for the same session.

## 1. Improved visuals
- [x] Session summary v2 skin (`summary_web/sessionskin_v2.js`), dark mode
- [x] Live: red dot on the running session / iteration / trial in the menus
- [x] Live: red dot on the running step (Method button, or "running: <step>" tag)
- [x] Live: results tags per iteration in the menu (ID · SO · CEINMS · mew · CMC · Moco · JRA · sens), in small capitals
- [x] Live: dead runs dropped (process-alive check), command line and start time stored per run
- [ ] Iteration menu as a custom dropdown (tags truly small and greyed, not just small capitals)
- [ ] One colour / typography token set shared by Live, the summary.html files and Web
- [ ] Progress per run (steps done / steps planned, elapsed time) in the live bar
- [ ] Figure export from any panel (SVG/PNG, paper style)

## 2. Live and Web show the same things
- [x] Same session page code in both (`sessionhtml.js` + `sessionskin_v2.js`)
- [ ] One data contract (JSON schema) for session / project / trial data, versioned, used by `live.py`, `summary.html` and Web
- [ ] `summary_web/` mirrored in bioscout_web by a sync tool (like `tools/sync_pyosim.py`) and a check that both copies match
- [ ] Every Live view exists in Web and back (session, project, single run); a feature list kept in this file
- [ ] Web can open a Live server's session (read `/session`, `/project` from localhost)

## 3. Easy statistics
- [x] Mixed models in `bioscout/stats/models.py`
- [x] Web: paper figures from a recipe (effects with CR2 clustered SE, within-model effects, curve grids)
- [ ] One `bioscout stats` CLI with recipes (the same recipe file in Web and Python)
- [ ] SPM (1D) and summary-metric tests from the session page ("groups (SPM)" lines) with a stats table
- [ ] Stats results saved next to the session (`4_outputs/stats/`) and shown in Live / Web
- [ ] Python and Web give the same numbers on a test session (tolerance test)

## 4. Validation and sensitivity inside bioscout
- [x] Sensitivity package: ID, SO, CEINMS, mew, CMC, Moco, engine comparisons (`bioscout/sensitivity/`)
- [ ] Sensitivity compare / EMG inputs / pipelines compare finished and committed (`sensitivity/compare.py`, `sensitivity/emg_inputs.py`, `results/pipelines_compare.py`)
- [ ] Validation as a pipeline step (vs in vivo: OrthoLoad, Charité), defined in session.yaml, results in the summaries
- [ ] Sensitivity as a pipeline step (`sens` tag already shown in Live), with a viewer tab in the session page
- [ ] Reference test session `example_data/orthoload/simulations/H1_orthoload/11_05_06` runs every validation and sensitivity on each release
- [x] Pipeline timings (OpenSim + SO / + CEINMS, pyosim + mew / + mewtwo) moved into `sensitivity/pipelines.py`, run from the `pipelines:` block of `setupFiles/engines01.yaml` (was `tests/engine_times`, `_optimal`)
- [x] Logos in `bioscout/assets/` (bioscout, OpenSim, CEINMS, mew, mewtwo), shown in `engines.html`
- [ ] Pipelines on more than one trial / the method axis inside `engines.py` itself
- [ ] Engine rule checks (no OpenSim/pyosim mixing inside an iteration) as an automatic test

## 5. Smoother move between bioscout and bioscout_web
- [x] pyosim mirrored in Web `py/pyosim/` (`tools/sync_pyosim.py`)
- [x] Web Process > Terminal: project tree, bioscout command line, session.yaml edits, simulate on a session
- [ ] Same folder layout read and written by both (session package), checked by one validator
- [ ] Same settings file (`bioscout/settings.yaml`) understood by Web
- [ ] Open in Web from Live / summary.html, and "run in Python" from Web (copy the exact CLI command)
- [ ] Matching version numbers and a compatibility table (bioscout 4.x <-> bioscout_web 3.x)

## Release
- [ ] Version 4.0.0 in `bioscout/__init__.py`, README.md, setup files, CHANGELOG.md

## Open questions (to discuss)
- Should Live become a mode of Web (Web pointed at a local server), instead of its own page?
- Which data contract owns the truth: Python writes JSON, Web only reads? Or both write?
- Which stats come first: SPM, mixed models, or simple t-tests / ICC for validation?
