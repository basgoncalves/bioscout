"""Activation-dependent titin ("three-filament" model), kept linear in activation.

Basis: Tiessen et al., PNAS 2026 -- in residual force enhancement titin's PEVK
segment is longer than in isometric controls at the same sarcomere length, and a
modified worm-like-chain (WLC) model attributes up to ~62 % of the extra force to
titin. Their interpretation: activation makes titin bind actin (near N2A), so only
the PEVK segment stays free and any FURTHER stretch strains a much shorter spring.

Model used here (simple, per muscle):

    on activation (a crosses ``a_bind``) remember the fibre length  l_bind
    while active and l_m > l_bind:
        x        = (l_m - l_bind) / (L_pevk * l_opt)          (0 .. x_max)
        f_titin  = c * [ 1/(4(1-x)^2) - 1/4 + x ]              (WLC, /F_max)
        F_titin  = a * F_max * f_titin * cos(pennation)
    released when a drops below ``a_release``.

F_titin multiplies activation, so it is added to the muscle's force GAIN and the
frame problem stays a bounded linear least squares. Isometric or shortening
fibres get exactly zero.

Default parameters are a CALIBRATION, not measured values: with L_pevk = 0.5 and
c = 0.2 a 10 % l_opt stretch after binding adds ~7 % F_max -- about half of the
classic 10-15 % RFE, consistent with titin's <= 62 % share. Myofibril evidence;
in-vivo magnitude is unproven, so treat on/off runs as a sensitivity analysis.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class TitinModel:
    c: float = 0.2            # WLC force scale (fraction of F_max)
    L_pevk: float = 0.5       # free PEVK contour length after binding (l_opt)
    a_bind: float = 0.10      # activation at which titin binds actin
    a_release: float = 0.05   # activation below which it lets go
    x_max: float = 0.9        # WLC strain cap (keeps the singularity away)

    def wlc(self, x):
        x = np.clip(np.asarray(x, float), 0.0, self.x_max)
        return self.c * (0.25 / (1.0 - x) ** 2 - 0.25 + x)

    def update_binding(self, l_bind, a_prev, l_m_prev):
        """Bind newly active muscles at their current fibre length; release relaxed ones."""
        l_bind = l_bind.copy()
        if l_m_prev is None:
            return l_bind
        newly = np.isnan(l_bind) & (a_prev >= self.a_bind)
        l_bind[newly] = l_m_prev[newly]
        l_bind[a_prev < self.a_release] = np.nan
        return l_bind

    def gain(self, l_m, l_bind, l_opt, f_max, cos_pen):
        """N of titin force per unit activation at this frame (0 where unbound)."""
        bound = ~np.isnan(l_bind)
        stretch = np.where(bound, l_m - np.nan_to_num(l_bind), 0.0)
        x = np.maximum(stretch, 0.0) / (self.L_pevk * l_opt)
        return np.where(bound, f_max * self.wlc(x) * cos_pen, 0.0)


def as_titin(titin):
    """``False/None`` -> None, ``True``/"wlc" -> defaults, dict -> overrides."""
    if titin is None or titin is False:
        return None
    if isinstance(titin, TitinModel):
        return titin
    if isinstance(titin, dict):
        return TitinModel(**titin)
    if titin is True or str(titin).lower() in ("wlc", "on", "true", "1"):
        return TitinModel()
    raise ValueError(f"titin={titin!r}: use False, True/'wlc', or a dict of TitinModel fields")
