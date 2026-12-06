"""Matched-peer reference and recovery path, for women without 6 months of pre-pregnancy data.

A peer cohort is a table with one row per woman who DOES have >= 6 months of her own
pre-pregnancy data: her profile (age, BMI, exercise days per week, works from home,
first birth, ...) and, per signal, her own reference (median, half-width of the
10-90 range) and her fitted recovery half-time.

For a new woman without her own reference:
  reference  - the k nearest peers by profile (standardised distance). Their reference
               medians give a prior (median, spread). If she has some pre-pregnancy
               nights (< 6 months), they are combined with the prior by precision
               weighting. The band half-width is hers if she has >= 28 nights, else the
               peers' median half-width. The uncertainty of the median is reported.
  path       - the peers' half-times give the expected course of recovery for women
               like her; her own half-time is placed against their 25th-75th percentile.

The peer table holds one row per woman, so it is built and used inside the dataset it comes
from: in All of Us, inside the Researcher Workbench (scripts/aou_pipeline.py builds it from
women with >= 6 months of Fitbit data before pregnancy and tests it with each woman's own
data hidden). Only summaries of at least 20 women leave the Workbench.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .core import Reference

DEFAULT_FEATURES = ["age", "bmi", "exercise_days", "work_from_home", "first_birth"]


class PeerCohort:
    def __init__(self, table: pd.DataFrame, features=None):
        self.table = table.reset_index(drop=True)
        self.features = features or [f for f in DEFAULT_FEATURES if f in table.columns]
        X = self.table[self.features].astype(float)
        self.mu = X.mean()
        self.sd = X.std().replace(0, 1.0)
        self.Z = ((X - self.mu) / self.sd).values

    @classmethod
    def from_csv(cls, path: str | Path, features=None):
        return cls(pd.read_csv(path), features)

    def nearest(self, profile: dict, k: int = 25, signal: str | None = None):
        z = np.array([(float(profile[f]) - self.mu[f]) / self.sd[f] for f in self.features])
        d = np.sqrt(((self.Z - z) ** 2).sum(axis=1))
        tab = self.table.assign(_dist=d)
        if signal is not None:
            tab = tab[tab[f"{signal}_ref_median"].notna()]
        return tab.nsmallest(k, "_dist")

    def reference(self, signal: str, profile: dict, own_pre: pd.Series | None = None, k: int = 25):
        nb = self.nearest(profile, k, signal)
        if len(nb) < 5:
            return None
        m = nb[f"{signal}_ref_median"].values
        mu_p = float(np.median(m))
        tau = float(1.4826 * np.median(np.abs(m - mu_p))) or float(np.std(m)) or 1e-6
        hw_p = float(np.median(nb[f"{signal}_ref_halfwidth"]))
        n_own = int(len(own_pre)) if own_pre is not None else 0
        if n_own >= 14:
            m_o = float(own_pre.median())
            sd_o = float((own_pre.quantile(0.9) - own_pre.quantile(0.1)) / 2.563) or hw_p / 1.28
            var_o = sd_o ** 2 / max(n_own / 3.0, 1.0) + (0.35 * sd_o) ** 2  # autocorrelation + drift allowance
            w_p, w_o = 1 / tau ** 2, 1 / var_o
            med = (w_p * mu_p + w_o * m_o) / (w_p + w_o)
            se = float(np.sqrt(1 / (w_p + w_o)))
            hw = float((own_pre.quantile(0.9) - own_pre.quantile(0.1)) / 2) if n_own >= 28 else hw_p
            kind = f"matched peers (k={len(nb)}) + {n_own} own nights"
        else:
            med, se, hw = mu_p, tau, hw_p
            kind = f"matched peers (k={len(nb)})"
        return Reference(float(med), float(med - hw), float(med + hw), n_own, kind, median_se=se)

    def path(self, signal: str, profile: dict, her_T: float | None, k: int = 25):
        nb = self.nearest(profile, k, signal)
        T = nb[f"{signal}_T"].dropna().values
        if len(T) < 5:
            return None
        q25, q50, q75 = np.percentile(T, [25, 50, 75])
        if her_T is None:
            label = "no half-time for her"
        elif her_T > q75:
            label = "slower than most matched peers"
        elif her_T < q25:
            label = "faster than most matched peers"
        else:
            label = "typical of matched peers"
        return {"label": label, "peer_T_median": float(q50), "peer_T_iqr": [float(q25), float(q75)],
                "k": int(len(T)), "her_T": her_T}


def cohort_row(profile: dict, results: dict) -> dict:
    """One cohort row from a woman's profile and her analyze() results (own reference only)."""
    row = dict(profile)
    for sig, r in results.items():
        ok = r.reference is not None and r.reference["kind"].startswith("own")
        row[f"{sig}_ref_median"] = r.reference["median"] if ok else np.nan
        row[f"{sig}_ref_halfwidth"] = (r.reference["p90"] - r.reference["p10"]) / 2 if ok else np.nan
        row[f"{sig}_T"] = r.half_time_weeks if ok else np.nan
    return row
