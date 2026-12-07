"""bioscout.stats -- statistics on bioscout results (2026-12-03).

    effects_model(df, outcome, factors)          linear model, settings as categorical factors: ANOVA table with
                                                 partial eta^2 per main effect and two-way interaction (numpy/scipy)
    mixed_model(df, outcome, factors, groups)    the same with a random intercept per group (participant, trial):
                                                 needs statsmodels (``pip install statsmodels``)
    effects_report(df, outcomes, factors, out_dir, name)   both tables for several outcomes + one figure

Used by ``simulate/mew/sensitivity.py`` (sensitivity_model.csv / .png). The older curve statistics (SPM, RMSE,
r^2) stay in ``bioscout.utils.stats``.
"""
from .models import effects_model, mixed_model, effects_report

__all__ = ["effects_model", "mixed_model", "effects_report"]
