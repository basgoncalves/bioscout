"""Linear and linear mixed models of an outcome on categorical settings (2026-12-03).

effects_model: ordinary least squares with sum-to-zero (effect) coding; each term's sum of squares is the rise in
residual SS when that term's columns are dropped from the full model (type III with effect coding). F, p and
partial eta^2 = SS_term / (SS_term + SS_residual). Main effects always; two-way interactions when the design has
enough runs for them (a full grid; a one-at-a-time design has none to estimate).

mixed_model: statsmodels MixedLM, random intercept per ``groups`` (participant, trial, ...), fixed effects as above.
A single trial has no grouping level: use effects_model there (a random effect would have zero variance).
"""
from __future__ import annotations

import itertools
import os

import numpy as np


def _codes(col):
    """Categorical column -> (levels, effect-coded matrix n x (k-1)). The last level is the reference row of -1."""
    vals = [("none" if v is None or (isinstance(v, float) and np.isnan(v)) else v) for v in col]
    levels = sorted(set(map(str, vals)), key=lambda s: (_num(s) is None, _num(s) if _num(s) is not None else s))
    idx = np.array([levels.index(str(v)) for v in vals])
    k = len(levels)
    X = np.zeros((len(vals), max(k - 1, 0)))
    for j in range(k - 1):
        X[idx == j, j] = 1.0
        X[idx == k - 1, j] = -1.0
    return levels, X


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _rss(X, y):
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    r = y - X @ beta
    return float(r @ r), np.linalg.matrix_rank(X)


def effects_model(df, outcome, factors, interactions=True, groups=None):
    """-> pandas DataFrame, one row per term: term, df, SS, F, p, partial_eta2 (+ a 'residual' row).
    ``df``: one row per run; ``factors``: column names (treated as categorical); rows with a missing outcome are
    dropped. Interactions are kept only if the design can estimate them (runs > parameters)."""
    import pandas as pd
    from scipy import stats as _st
    d = df[df[outcome].notna()].copy()
    y = d[outcome].to_numpy(float)
    n = len(y)
    fac = [f for f in factors if f in d and d[f].astype(str).nunique() > 1]
    blocks = {f: _codes(d[f].tolist())[1] for f in fac}
    terms = dict(blocks)
    if groups and groups in d and d[groups].nunique() > 1:          # trial / participant: a block, not reported
        terms["__groups__"] = _codes(d[groups].tolist())[1]
    if interactions:
        for a, b in itertools.combinations(fac, 2):
            Xa, Xb = blocks[a], blocks[b]
            X = np.column_stack([Xa[:, i] * Xb[:, j] for i in range(Xa.shape[1]) for j in range(Xb.shape[1])])
            Xf = np.column_stack([np.ones(n)] + [blocks[f] for f in fac] + [X])
            if np.linalg.matrix_rank(Xf) == Xf.shape[1] and n > Xf.shape[1] + 1:  # estimable on its own
                terms[f"{a} x {b}"] = X
    def design(skip=None):
        return np.column_stack([np.ones(n)] + [X for t, X in terms.items() if t != skip])
    rss_full, rank_full = _rss(design(), y)
    df_res = n - rank_full
    if df_res < 1:                                   # saturated: drop the interactions
        terms = {t: X for t, X in terms.items() if t in blocks or t == "__groups__"}
        rss_full, rank_full = _rss(design(), y)
        df_res = n - rank_full
    ms_res = rss_full / df_res if df_res > 0 else np.nan
    rows = []
    for t in terms:
        if t == "__groups__":
            continue
        rss_t, rank_t = _rss(design(skip=t), y)
        dft = rank_full - rank_t
        ss = max(rss_t - rss_full, 0.0)
        F = (ss / dft) / ms_res if dft > 0 and ms_res > 0 else np.nan
        p = float(_st.f.sf(F, dft, df_res)) if np.isfinite(F) else np.nan
        rows.append({"outcome": outcome, "term": t, "df": dft, "SS": ss, "F": F, "p": p,
                     "partial_eta2": ss / (ss + rss_full) if (ss + rss_full) > 0 else np.nan})
    rows.append({"outcome": outcome, "term": "residual", "df": df_res, "SS": rss_full, "F": np.nan, "p": np.nan,
                 "partial_eta2": np.nan})
    out = pd.DataFrame(rows)
    out["n_runs"] = n
    return out


MIN_GROUPS = 5        # fewer trials than this: trial as a fixed block, not a random intercept


def mixed_model(df, outcome, factors, groups):
    """Random intercept per ``groups`` (a column: participant, trial ...), settings as categorical fixed effects.
    -> (statsmodels result, tidy DataFrame of the fixed effects). Needs statsmodels."""
    try:
        import statsmodels.formula.api as smf
    except ImportError as e:                                     # not a bioscout dependency (yet)
        raise ImportError("mixed_model needs statsmodels: pip install statsmodels") from e
    import pandas as pd
    d = df[df[outcome].notna()].copy()
    if d[groups].nunique() < 2:
        raise ValueError(f"mixed_model: one {groups!r} only -- no random effect to fit; use effects_model")
    fac = [f for f in factors if d[f].astype(str).nunique() > 1]
    for f in fac:
        d[f] = d[f].astype(str)
    form = f"Q('{outcome}') ~ " + " + ".join(f"C(Q('{f}'), Sum)" for f in fac)
    res = smf.mixedlm(form, d, groups=d[groups]).fit(reml=True)
    tab = pd.DataFrame({"estimate": res.fe_params, "se": res.bse_fe, "p": res.pvalues[res.fe_params.index]})
    tab["outcome"] = outcome
    return res, tab.reset_index().rename(columns={"index": "term"})


def _lvl(v):
    return "none" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)


def contrasts(df, outcome, factors, base, groups=None):
    """Each setting's other values against its BASELINE value (``base``: {factor: value}).
    Full grid (runs left over for a residual): treatment-coded main-effects model, the baseline combination as the
    reference -> estimate, 95 % CI and p of each contrast, change in % of the model's baseline prediction.
    One-at-a-time design: the run with that one value changed minus the baseline run (no CI, no p: nothing to test
    against -- the simulations are deterministic). -> DataFrame: outcome, factor, level, ref, estimate, lo, hi,
    pct, pct_lo, pct_hi, p."""
    import pandas as pd
    from scipy import stats as _st
    d = df[df[outcome].notna()].copy()
    fac = [f for f in factors if f in d and d[f].map(_lvl).nunique() > 1 and f in base]
    nz = lambda f, v: "none (unbounded)" if f == "max_reserve" and _num(_lvl(v)) == 0 else _lvl(v)   # 0 = no cap
    for f in fac:
        d[f] = d[f].map(lambda v, f=f: nz(f, v))
    ref = {f: nz(f, base[f]) for f in fac}
    y = d[outcome].to_numpy(float)
    cols, names = [np.ones(len(d))], [("", "", "")]
    for f in fac:
        for lv in sorted(set(d[f]) - {ref[f]}, key=lambda s: (_num(s) is None, _num(s) if _num(s) is not None else s)):
            cols.append((d[f] == lv).to_numpy(float)); names.append((f, lv, ref[f]))
    G = None
    if groups and groups in d and d[groups].nunique() > 1:          # one intercept per trial (block)
        gl = sorted(d[groups].astype(str).unique())
        G = np.column_stack([(d[groups].astype(str) == g).to_numpy(float) for g in gl[1:]])
    X = np.column_stack(cols + ([G] if G is not None else []))
    rows = []
    df_res = len(y) - np.linalg.matrix_rank(X)
    # a random intercept needs enough groups to estimate its variance: with fewer than MIN_GROUPS trials MixedLM
    # ends on the boundary (variance 0, singular covariance, no convergence) -- the trials go in as fixed blocks
    if G is not None and df_res >= 2 and d[groups].nunique() >= MIN_GROUPS:
        try:                                                      # random intercept per trial (statsmodels)
            import statsmodels.api as sm
            Xf = np.column_stack(cols)
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")              # boundary / convergence notes: the fit is checked below
                res = sm.MixedLM(y, Xf, groups=d[groups].astype(str).to_numpy()).fit(reml=True)
            if not getattr(res, "converged", True):
                raise RuntimeError("MixedLM did not converge")
            b, se_all, pv = np.asarray(res.fe_params), np.asarray(res.bse_fe), np.asarray(res.pvalues[:Xf.shape[1]])
            b0 = float(np.mean(y))
            for k, (f, lv, rf) in enumerate(names):
                if not f:
                    continue
                est, se = float(b[k]), float(se_all[k])
                rows.append(dict(factor=f, level=lv, ref=rf, estimate=est, lo=est - 1.96 * se, hi=est + 1.96 * se,
                                 p=float(pv[k]), base_value=b0, model="mixed (random intercept per trial)"))
        except Exception:                                         # noqa: BLE001 -- no statsmodels / did not converge
            rows = []
    if rows:
        pass
    elif df_res >= 2:                                                     # a grid, or trials as blocks: model with a residual
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        r = y - X @ beta
        s2 = float(r @ r) / df_res
        cov = s2 * np.linalg.pinv(X.T @ X)
        b0 = float(np.mean(y))          # % of the outcome's mean over the runs (the intercept can be near 0)
        tq = _st.t.ppf(0.975, df_res)
        for k, (f, lv, rf) in enumerate(names):
            if not f:
                continue
            se = float(np.sqrt(max(cov[k, k], 0)))
            est = float(beta[k]); t = est / se if se > 0 else np.nan
            rows.append(dict(factor=f, level=lv, ref=rf, estimate=est, lo=est - tq * se, hi=est + tq * se,
                             p=float(2 * _st.t.sf(abs(t), df_res)) if np.isfinite(t) else np.nan, base_value=b0,
                             model="linear" + (" + trial as fixed block" if G is not None else "")))
    else:                                                                 # one at a time: differences to the baseline run
        isb = np.ones(len(d), bool)
        for f in fac:
            isb = isb & (d[f] == ref[f]).to_numpy()
        if not isb.any():
            return pd.DataFrame()
        b0 = float(y[isb][0])
        for (f, lv, rf) in names[1:]:
            m = (d[f] == lv).to_numpy().copy()
            for g in fac:
                if g != f and not (f == "tendon_stiffness" and g == "tendon"):   # stiffness runs are compliant
                    m = m & (d[g] == ref[g]).to_numpy()
            if m.any():
                est = float(y[m][0]) - b0
                rows.append(dict(factor=f, level=lv, ref=rf, estimate=est, lo=np.nan, hi=np.nan, p=np.nan, base_value=b0))
    out = pd.DataFrame(rows)
    if len(out):
        out.insert(0, "outcome", outcome)
        for a, b in (("pct", "estimate"), ("pct_lo", "lo"), ("pct_hi", "hi")):
            out[a] = 100 * out[b] / out["base_value"] if True else np.nan
    return out


def _unit(o):
    return "BW" if o.endswith("_BW") else ("N·m" if o.endswith("_Nm") else ("%" if o.endswith("_pct") else ""))


#: which per-metric figure (figures/<step>/<n>_*.png) a column sums up
_FIG = {"moment_rmse_Nm": "1 moments", "id_rmse_Nm": "1 moments", "peak_reserve_pct": "2 reserves", "emg_rmse": "3 activations",
        "force_rank_rho": "4 forces", "invivo_rmse_BW": "5 JCF", "invivo_peak_error_BW": "5 JCF", "peak_change_pct": "5 JCF"}


def _nice(o):
    f = _FIG.get(o) or ("5 JCF" if o.endswith("_peak_BW") else None)
    return (f"[{f}] " if f else "") + _nice0(o)


def _nice0(o):
    u = _unit(o)
    if o == "peak_reserve_pct":
        return "peak reserve (% of the DoF's ID range)"
    if o == "moment_rmse_Nm":
        return "muscle moments vs ID, RMSE (N·m)"
    if o == "emg_rmse":
        return "activation vs EMG, RMSE"
    if o == "force_rank_rho":
        return "muscle force rank vs baseline (Spearman ρ)"
    if o == "peak_change_pct":
        return "peak contact force vs baseline (%)"
    if o.endswith("_peak_BW"):
        return f"peak {o[:-len('_peak_BW')].replace('_', ' ')} contact force (BW)"
    return o[: -len("_BW") if o.endswith("_BW") else (-len("_Nm") if o.endswith("_Nm") else (-len("_pct") if o.endswith("_pct") else None))].replace("_", " ") + (f" ({u})" if u else "")


def _absolute_column(ax, df, o, base, ypos, groups, reference):
    """Absolute values of outcome ``o`` per contrast row (see effects_report ``absolute``)."""
    from scipy import stats as _st
    nz = lambda f, v: "none (unbounded)" if f == "max_reserve" and _num(_lvl(v)) == 0 else _lvl(v)
    facs = sorted({f for f, _ in ypos})
    d = df.copy()
    for f in facs:
        if f in d:
            d[f] = d[f].map(lambda v, f=f: nz(f, v))
    ref = {f: nz(f, base[f]) for f in facs if f in base}
    isb = np.ones(len(d), bool)
    for f in facs:
        if f in d and f in ref:
            isb &= (d[f] == ref[f]).to_numpy()
    if "kind" in d and (d["kind"] == "baseline").any():
        isb = (d["kind"] == "baseline").to_numpy()
    if reference is not None and len(reference):
        r = np.asarray(reference, float)
        ax.axvspan(r.min(), r.max(), color="#bbbbbb", alpha=0.45, lw=0, label="in vivo (range)")
        ax.axvline(r.mean(), color="k", ls="--", lw=1.2, label="in vivo (mean)")
    bv = d.loc[isb, o].to_numpy(float)
    if len(bv) and np.isfinite(bv).any():
        ax.axvline(np.nanmean(bv), color="#1f4fbf", ls=":", lw=1.2, label="baseline")

    def draw(vals, y0, col):
        vals = vals[np.isfinite(vals)]
        if not len(vals):
            return
        ax.plot(vals, np.full(len(vals), y0), "o", ms=3, color=col, alpha=0.35)
        m = vals.mean()
        if len(vals) > 1:
            h = _st.t.ppf(0.975, len(vals) - 1) * vals.std(ddof=1) / np.sqrt(len(vals))
            ax.plot([m - h, m + h], [y0, y0], color=col, lw=1.6)
        ax.plot([m], [y0], "o", ms=5.5, color=col)

    for (f, lv), y0 in ypos.items():
        if f in ref and str(lv) == str(ref[f]):                  # the baseline row: the baseline run(s) only
            draw(d.loc[isb, o].to_numpy(float), y0, "#1f4fbf"); continue
        m = (d[f].astype(str) == str(lv)).to_numpy().copy()
        for g in facs:
            if g != f and g in ref and not (f == "tendon_stiffness" and g == "tendon"):
                m &= (d[g] == ref[g]).to_numpy()
        draw(d.loc[m, o].to_numpy(float), y0, "#1f4fbf")
    ax.set_title("absolute: " + _nice(o), fontsize=10, color="#1f4fbf")
    ax.set_xlabel(f"absolute value ({_unit(o) or '%'}; mean, 95 % CI)", color="#1f4fbf")
    ax.tick_params(axis="x", labelsize=8)
    if reference is not None and len(reference) or len(bv):
        ax.legend(fontsize=6.5, frameon=False, loc="lower right")


def effects_report(df, outcomes, factors, out_dir, name="sensitivity_model", interactions=True, title="", csv_dir=None,
                   base=None, groups=None, absolute=None, reference=None, units=False):
    """For each outcome: the ANOVA table (effects_model) and each setting's change against its baseline value
    (contrasts) -> <name>.csv (+ <name>_contrasts.csv) and <name>.png, in the style of a main-effects forest plot:
    one row per contrast, change in %, 95 % CI on a grid, red = p < 0.05; per setting its p and partial eta^2.
    ``base``: {setting: baseline value} (default: the row with kind == "baseline").
    ``absolute``: an outcome (or a list of them) drawn as first column(s) of absolute values (each row's run: mean over ``groups``, 95 % CI,
    each group a small dot; the baseline value dotted). ``reference``: values (one per group) drawn in that column as
    their mean (line) and range (grey band), e.g. the in vivo peak. ``units``: the change columns in the outcome's own
    units instead of % of its mean. -> the files written."""
    import pandas as pd
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if base is None and "kind" in df and (df["kind"] == "baseline").any():
        base = df[df["kind"] == "baseline"].iloc[0].to_dict()
    tabs, cons = [], []
    for o in outcomes:
        if o not in df or df[o].notna().sum() <= 3:
            continue
        try:
            tabs.append(effects_model(df, o, factors, interactions, groups=groups))
        except Exception:                                        # noqa: BLE001 -- an outcome the design cannot fit
            pass
        if base is not None:
            try:
                c = contrasts(df, o, factors, base, groups=groups)
                if len(c):
                    cons.append(c)
            except Exception:                                    # noqa: BLE001
                pass
    if not tabs and not cons:
        return []
    written = []
    cdir = csv_dir or out_dir
    os.makedirs(cdir, exist_ok=True); os.makedirs(out_dir, exist_ok=True)
    T = pd.concat(tabs, ignore_index=True) if tabs else pd.DataFrame()
    if len(T):
        p_csv = os.path.join(cdir, name + ".csv"); T.to_csv(p_csv, index=False); written.append(p_csv)
    if not cons:
        return written
    C = pd.concat(cons, ignore_index=True)
    p_c = os.path.join(cdir, name + "_contrasts.csv"); C.to_csv(p_c, index=False); written.append(p_c)
    outs = list(dict.fromkeys(C["outcome"]))
    facs = list(dict.fromkeys(C["factor"]))
    labels, ypos, heads, yy = [], {}, [], 0.0                     # rows top to bottom: a header per setting, its contrasts
    srt = lambda v: (_num(v) is None, _num(v) if _num(v) is not None else str(v))                  # noqa: E731
    for f in facs:                                               # every value of the setting, the baseline among them
        heads.append((yy, f)); yy += 1
        rf = str(C[C.factor == f]["ref"].iloc[0])
        for lv in sorted(set(C[C.factor == f]["level"].astype(str)) | {rf}, key=srt):
            ypos[(f, lv)] = yy; labels.append((yy, f"{lv} (baseline)" if lv == rf else lv)); yy += 1
        yy += 0.4
    grid = C["p"].notna().any()
    absol = [a for a in ([absolute] if isinstance(absolute, str) else list(absolute or []))
             if a in df and df[a].notna().any()] if base is not None else []
    ncol = len(outs) + len(absol)
    fig, axs = plt.subplots(1, ncol, figsize=((4.4 if grid else 3.1) * ncol + 2.6, 0.27 * yy + 1.4), sharey=True,
                            squeeze=False, gridspec_kw={"wspace": 0.55 if grid else 0.15})
    for k, a in enumerate(absol):                                # reference (in vivo) only on the contact force
        _absolute_column(axs[0][k], df, a, base, ypos, groups, reference if (a.endswith("_peak_BW") and not a.startswith(("knee", "ankle"))) else None)
    for ax, o in zip(axs[0][len(absol):], outs):
        c = C[C.outcome == o]
        for r in c.itertuples():
            y0 = ypos[(r.factor, r.level)]
            sig = np.isfinite(r.p) and r.p < 0.05
            col = "#c8102e" if (sig or not grid) else "#888888"
            v, vlo, vhi = (r.estimate, r.lo, r.hi) if units else (r.pct, r.pct_lo, r.pct_hi)
            if np.isfinite(vlo):
                ax.plot([vlo, vhi], [y0, y0], color=col, lw=1.6)
            ax.plot([v], [y0], "o", color=col, ms=5)
            if np.isfinite(r.p):
                ax.text(1.03, y0, f"p {'< 0.001' if r.p < 0.001 else '= ' + format(r.p, '.3f')}", transform=ax.get_yaxis_transform(),
                        ha="left", va="center", fontsize=6.5, color=col, clip_on=False)
        for y0, f in heads:
            eta = T[(T.outcome == o) & (T.term == f)]["partial_eta2"] if len(T) else pd.Series(dtype=float)
            pf = T[(T.outcome == o) & (T.term == f)]["p"] if len(T) else pd.Series(dtype=float)
            txt = ""
            if grid and len(eta) and np.isfinite(eta.iloc[0]):       # one at a time: the model is saturated, no eta
                txt = f"η² {eta.iloc[0]:.2f}" + (f", p {'< 0.001' if pf.iloc[0] < 0.001 else '= ' + format(pf.iloc[0], '.3f')}" if np.isfinite(pf.iloc[0]) else "")
            ax.text(1.03, y0, txt, transform=ax.get_yaxis_transform(), ha="left", va="center", fontsize=6.5, color="#444",
                    clip_on=False)
        for (f, lv), y0 in ypos.items():                         # the baseline row: no change by definition
            if not len(c[(c.factor == f) & (c.level.astype(str) == lv)]):
                ax.plot([0], [y0], "o", mfc="none", mec="#c8102e", ms=5)
        ax.axvline(0, color="#999", lw=0.8)
        ax.set_title("change: " + _nice(o), fontsize=10, color="#c8102e")
        ax.set_xlabel(f"change vs baseline ({_unit(o)})" if units else "change vs baseline (% of the mean)", color="#c8102e")
        ax.tick_params(axis="x", labelsize=8)
    ax0 = axs[0][0]
    ax0.set_yticks([y for y, _ in labels] + [y for y, _ in heads])
    ax0.set_yticklabels([l for _, l in labels] + [f for _, f in heads], fontsize=7.5)
    for tl, (y0, _) in zip(ax0.get_yticklabels()[len(labels):], heads):
        tl.set_fontweight("bold"); tl.set_fontsize(8.5)
    ax0.set_ylim(yy, -1)
    mdl = str(C["model"].iloc[0]) if "model" in C and C["model"].notna().any() else ""
    note = (f"{mdl}, {df[groups].nunique()} trials: change of each value against the baseline value, 95 % CI, "
            + ("in the outcome's units;" if units else "in % of the outcome's mean;") + " red = p < 0.05; per setting partial η² and its F-test p" if groups and grid and groups in df else None) or ("full grid: change of each value against the baseline value (main-effects model, 95 % CI) in % of the "
            "outcome's mean over the runs; red = p < 0.05; per setting partial η² and its F-test p" if grid else
            "one at a time: change of the run with that one value changed against the baseline run (deterministic "
            "simulations: no CI, no p)")
    fig.suptitle((title + " -- " if title else "") + f"{int(len(df))} runs\n{note}", fontsize=8.5)
    fig.subplots_adjust(left=0.13, right=0.9 if grid else 0.97, top=1 - 1.1 / fig.get_size_inches()[1], bottom=0.6 / fig.get_size_inches()[1])
    p_png = os.path.join(out_dir, name + ".png"); fig.savefig(p_png, dpi=150); plt.close(fig); written.append(p_png)
    return written
