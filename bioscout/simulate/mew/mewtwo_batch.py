"""bioscout simulate mewtwo <project> -- mewtwo (pyosim SO + JRA + contributions, one pass) for EVERY OpenSim iteration x trial of
every session in <project>/simulations/*/*/session.yaml, written next to the OpenSim results:
    <session>/3_iterations/<iteration>/<trial>/mewtwo/   (joint_angles, ID, SO forces, jra_so.sto, jra_so_contrib.sto, seconds.json)
Reserves: the iteration's own so_actuators (file -> as its OpenSim SO; rule -> built on mewtwo's ID). SO model: the iteration's
x mvic model when it has one, else model_scaled. Only the mewtwo/ folder is written; no OpenSim step reads it.
A trial with mewtwo/jra_so.sto is reused (restart-safe; --replace redoes it). Timing and progress: <project>/results/mewtwo/
sims_timing.csv (one row per job, its stages), STATUS_sims.md (progress, total wall time), errors_sims.log.
    bioscout simulate mewtwo <project> [--dry-run] [--only <session path substring>] [--iteration X,Y] [--trial A,B] [--replace]
    --emg <weight>: EMG-assisted SO (activations track the trial's normalised EMG, iteration's emg_map) -> <trial>/mewtwo_emg/   (2026-12-08)"""
import os, sys, glob, json, time, datetime, traceback, yaml, csv
def status(msg):
    new = not os.path.exists(STATUS)
    with open(STATUS, "a", encoding="utf-8") as fh:
        if new: fh.write("# mewtwo in simulations/ -- status\n\n| time | state |\n|---|---|\n")
        fh.write(f"| {datetime.datetime.now():%Y-%m-%d %H:%M} | {msg} |\n")

def jobs():
    for ses in sorted(glob.glob(f"{SIM}/*/*/session.yaml")):
        sd = os.path.dirname(ses)
        if ONLY and ONLY not in sd: continue
        cfg = yaml.safe_load(open(ses, encoding="utf-8")) or {}
        try:
            from bioscout.session.steps import flat_iterations; cfg = flat_iterations(cfg)
        except Exception: pass                                   # noqa: BLE001
        trials = [t for t, v in (cfg.get("trials") or {}).items() if (v or {}).get("type") != "static"
                  and os.path.isfile(f"{sd}/2_experimental/{t}/marker_experimental.trc")]
        for it, v in (cfg.get("iterations") or {}).items():
            if not isinstance(v, dict) or str(v.get("engine", "opensim")) != "opensim" or (ITS and it not in ITS): continue
            for tr in trials:
                if TRIALS is None or tr in TRIALS: yield sd, cfg, it, v, tr

def one(sd, cfg, it, v, tr):
    from bioscout.simulate.mew import mewtwo
    cfg2, itc, project, models, setup = PC._session(sd, it)
    subj, sess = str(cfg2.get("subject")), str(cfg2.get("session"))
    ex = lambda p: str(p).replace("<subject>", subj).replace("<session>", sess).replace("<iteration>", it)
    ms = ex(itc.get("model_scaled"))
    cand = [ms, os.path.join(sd, "3_iterations", it, ms), os.path.join(sd, ms), os.path.join(models, ms), os.path.join(project, ms)]
    model = next((os.path.normpath(p) for p in cand if os.path.isfile(p)), None)
    if not model: raise FileNotFoundError(f"scaled model not found: {ms}")
    f = float(itc.get("mvic_scaling") or 1); mx = model.replace(".osim", f"_mvicx{f:.2f}.osim")
    model = mx if (f != 1 and os.path.isfile(mx)) else model                     # the paper SO model (x mvic)
    exp = f"{sd}/2_experimental/{tr}"; trc = f"{exp}/marker_experimental.trc"
    c3d = next((p for p in (f"{sd}/1_c3dfiles/{tr}.c3d", f"{exp}/{tr}.c3d") if os.path.isfile(p)), None)
    grf_mot = f"{exp}/grf.mot" if os.path.isfile(f"{exp}/grf.mot") else None
    grf_xml = f"{exp}/GRF.xml" if grf_mot and os.path.isfile(f"{exp}/GRF.xml") else None
    os_trial = f"{sd}/3_iterations/{it}/{tr}"; out = f"{os_trial}/{FOLDER}"; os.makedirs(out, exist_ok=True)
    tasks = next((p for p in (f"{os_trial}/external_biomechanics/setup_IK.xml", os.path.join(setup, "IK_task_set.xml")) if os.path.isfile(p)), None)
    mset = os.path.join(setup, str(itc.get("markerset") or ""))
    has_m = "<Marker " in open(model, encoding="utf-8", errors="replace").read()
    mset = mset if (os.path.isfile(mset) and not has_m) else None
    tr_rng = ((cfg2.get("trials") or {}).get(tr) or {}).get("time_range"); t_range = (float(tr_rng[0]), float(tr_rng[1])) if tr_rng else None
    spec, acts, t0 = itc.get("so_actuators"), None, time.time()
    if isinstance(spec, dict):                                   # a rule: built on mewtwo's own inverse dynamics (quick pre-pass)
        from bioscout.pyosim import ik, id as idt
        from bioscout.simulate import so_actuators as SA
        pre = f"{out}/_prep"; os.makedirs(pre, exist_ok=True)
        ik.run(model, trc, tasks, f"{pre}/ik.mot", t_range=t_range, log=lambda *a, **k: None, markerset=mset)
        idt.run(model, f"{pre}/ik.mot", grf_xml, f"{pre}/id.sto", loads_mot=grf_mot, cutoff=6.0, log=lambda *a, **k: None, body_positions=False)
        acts = SA.write_for_run(spec, model, f"{pre}/id.sto", f"{out}/actuators_so.xml", *(t_range or (None, None)))
    elif spec:
        acts = next((p for p in (ex(spec), os.path.join(setup, ex(spec)), os.path.join(sd, "3_iterations", it, os.path.basename(ex(spec))))
                     if os.path.isfile(p)), None)
    prep = time.time() - t0
    kw = dict(tasks=tasks, markerset=mset, actuators=acts, t_range=t_range, log=lambda *a, **k: None)
    if EMGW:                                                     # EMG-assisted: the iteration's emg_map, the trial's normalised envelopes
        maps = cfg2.get("emg_map") or {}; name = itc.get("emg_map") or cfg2.get("default_emg_map")
        em = maps.get(name) if (name and isinstance(maps.get(name), dict)) else (maps if all(isinstance(v, list) for v in maps.values()) else {})
        ef = f"{exp}/emg_filtered_normalised.mot"
        if not em or not os.path.isfile(ef): raise FileNotFoundError(f"EMG-assisted: no emg_map or {ef}")
        from bioscout.pyosim.io import read_sto as _rs
        ec, ed, _ = _rs(ef); te = ed[:, ec.index("time")]
        kw.update(emg={m: (te, ed[:, ec.index(ch)]) for ch, ms in em.items() if ch in ec for m in ms}, emg_weight=EMGW)
    r = mewtwo.run(c3d, model, out, **kw) if c3d else mewtwo.run(trc, model, out, grf_mot=grf_mot, grf_xml=grf_xml, **kw)
    sec = dict(r["seconds"], actuators_prep=round(prep, 2))
    json.dump({"seconds": sec, "model": os.path.relpath(model, ROOT), "actuators": os.path.relpath(acts, ROOT) if acts else None,
               "input": "c3d" if c3d else "trc + grf.mot"}, open(f"{out}/seconds.json", "w"), indent=1)
    return sec

def _run():
    J = list(jobs())
    if "--dry-run" in args:
        for sd, _c, it, _v, tr in J: print(os.path.relpath(sd, SIM), it, tr)
        print(f"{len(J)} jobs"); return 0
    status(f"start: {len(J)} jobs"); T0 = time.time(); rows = []; nok = nfail = nskip = 0
    tf = os.path.join(HERE, "sims_timing_emg.csv" if EMGW else "sims_timing.csv")
    for n, (sd, cfg, it, v, tr) in enumerate(J, 1):
        done = f"{sd}/3_iterations/{it}/{tr}/{FOLDER}/jra_so.sto"; tag = f"{os.path.relpath(sd, SIM)} {it} {tr}"
        if os.path.isfile(done) and "--replace" not in args: nskip += 1; continue
        t0 = time.time()
        try:
            sec = one(sd, cfg, it, v, tr); nok += 1; state = "ok"
        except Exception as e:                                       # noqa: BLE001 -- one failure does not stop the night
            sec, state = {}, f"FAILED {type(e).__name__}: {e}"; nfail += 1
            open(os.path.join(HERE, "errors_sims.log"), "a", encoding="utf-8").write(f"\n=== {tag}\n{traceback.format_exc()}")
        wall = round(time.time() - t0, 1)
        row = dict(session=os.path.relpath(sd, SIM).replace(os.sep, "/"), iteration=it, trial=tr, state=state, wall_s=wall, **sec)
        new = not os.path.exists(tf)
        with open(tf, "a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(row)); new and w.writeheader(); w.writerow(row)
        status(f"{n}/{len(J)} {tag}: {state} ({wall} s)")
    status(f"END: {nok} ok, {nfail} failed, {nskip} reused; total wall time {(time.time() - T0) / 60:.1f} min")
    print(f"done: {nok} ok, {nfail} failed, {nskip} reused, {(time.time() - T0) / 60:.1f} min")

    return 1 if nfail else 0

def main(argv=None):
    global ROOT, SIM, HERE, STATUS, ONLY, args, PC
    from bioscout.results import pipelines_compare as PC
    args = list(sys.argv[1:] if argv is None else argv)
    pos = [a for i, a in enumerate(args) if not a.startswith("-") and (i == 0 or args[i - 1] not in ("--only", "--emg", "--trial", "--iteration"))]
    ROOT = os.path.abspath(pos[0] if pos else "."); SIM = os.path.join(ROOT, "simulations")
    if not os.path.isdir(SIM): print(f"[mewtwo] no simulations/ in {ROOT}", file=sys.stderr); return 1
    HERE = os.path.join(ROOT, "results", "mewtwo"); os.makedirs(HERE, exist_ok=True); STATUS = os.path.join(HERE, "STATUS_sims.md")
    ONLY = args[args.index("--only") + 1] if "--only" in args else ""
    global EMGW, FOLDER, TRIALS
    EMGW = float(args[args.index("--emg") + 1]) if "--emg" in args else 0.0   # EMG-assisted SO, tracking weight -> <trial>/mewtwo_emg/
    FOLDER = "mewtwo_emg" if EMGW else "mewtwo"
    TRIALS = args[args.index("--trial") + 1].split(",") if "--trial" in args else None
    global ITS; ITS = args[args.index("--iteration") + 1].split(",") if "--iteration" in args else None
    if EMGW: STATUS = os.path.join(HERE, "STATUS_sims_emg.md")
    return _run()


if __name__ == "__main__":
    sys.exit(main())
