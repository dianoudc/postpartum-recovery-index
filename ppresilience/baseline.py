"""Comparator: the rolling personal average that consumer wearables use today.

Each night is compared with the mean and SD of the previous 28 nights (minimum 14).
Same inputs, same nights as our method. Two outputs are derived from it so that
the comparison is like for like:

* flags: nights deviating from the rolling mean, in the worse direction,
  summed over signals, by more than k rolling SDs (k tuned on the same development set);
* an implied recovery read-out: the deviation of her 7-night smoothed level
  from the rolling mean. Its "half-time" is the time from the starting point
  until that deviation first falls to half its starting value, and its
  "remaining gap" at week w is the deviation at week w.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .core import SIGNALS, PARAMS, smooth, _worse_sign

ROLL = {"window": 28, "min_periods": 14, "flag_k": 3.75}  # same sum rule as ours; k tuned on dev set


def rolling_stats(s: pd.Series, roll: dict = ROLL):
    full = s.asfreq("D")
    prev = full.shift(1)
    m = prev.rolling(roll["window"], min_periods=roll["min_periods"]).mean()
    sd = prev.rolling(roll["window"], min_periods=roll["min_periods"]).std()
    return full, m, sd


def rolling_flags(df: pd.DataFrame, birth, signals=None, roll: dict = ROLL):
    birth = pd.Timestamp(birth)
    signals = signals or [c for c in SIGNALS if c in df.columns]
    z = {}
    for sig in signals:
        full, m, sd = rolling_stats(df[sig].astype(float), roll)
        w = _worse_sign(SIGNALS[sig]["worse"])
        zz = w * (full - m) / sd.clip(lower=1e-6)
        d = (zz.index - birth).days
        z[sig] = zz[(d >= 0) & (d < PARAMS["record_days"])].dropna()
    nights = pd.DataFrame(z)
    nights["max_z"] = nights[signals].clip(lower=0).sum(axis=1, min_count=1)  # same sum rule as ours
    nights["flag"] = nights["max_z"] > roll["flag_k"]
    return nights


def rolling_recovery(s: pd.Series, birth, signal: str, start_day: int | None = None,
                     roll: dict = ROLL, params: dict = PARAMS):
    """Implied recovery read-out of the rolling average for one signal."""
    birth = pd.Timestamp(birth)
    w = _worse_sign(SIGNALS[signal]["worse"])
    full, m, _ = rolling_stats(s.astype(float), roll)
    sm = smooth(s.astype(float), params)
    dev = (w * (sm - m)).dropna()
    d = (dev.index - birth).days
    dev = dev[(d >= 0) & (d < params["record_days"])]
    if len(dev) == 0:
        return {"half_time_weeks": None, "deviation": dev}
    if start_day is None:
        early = dev[(dev.index - birth).days < params["start_search_days"]]
        start = early.idxmax() if len(early) else dev.index[0]
    else:
        start = birth + pd.Timedelta(days=start_day)
        if start not in dev.index:
            later = dev[dev.index >= start]
            start = later.index[0] if len(later) else dev.index[0]
    d0 = dev.loc[start]
    after = dev[dev.index > start]
    ht = None
    if d0 > 0:
        crossed = after[after <= d0 / 2]
        if len(crossed):
            ht = (crossed.index[0] - start).days / 7.0
    return {"half_time_weeks": ht, "start": start, "start_dev": float(d0), "deviation": dev}
