"""Core method: per-signal postpartum recovery against a woman's own reference.

Steps, for each signal (see README "Method"):
  1. Reference   - median and 10th-90th percentile of her own nights before
                   pregnancy, same device: at least 6 months, up to 12 (more is
                   better). Without that: a matched-peer reference from women with a
                   similar profile (peers.py), combined with any partial nights she
                   has. Last resort: her level at the end of the record, "provisional".
  2. Start       - the day in weeks 0-4 after birth where her 7-night smoothed level
                   is furthest from the reference in the "worse" direction.
  3. Curve       - 7-night rolling median, then a return-to-reference curve
                       y(t) = A + G * exp(-ln2 * t / T)
                   with A fixed at the reference median (primary model) or free
                   (settles at a new level; chosen only if it fits clearly better).
                   T is the recovery half-time in weeks; 95% CI by moving-block
                   bootstrap of residuals.
  4. Recovery index - share of the starting gap closed, measured to the edge of her
                   usual range (25th-75th percentile): 0% at the start, 100% once back inside it.
  5. Stage       - her current distance from reference compared with published
                   cohort ranges for the same postpartum weeks (literature.py).
  6. Flags       - nights whose deviation from her own curve, in the worse
                   direction, exceeds k x the half-width of her normal range.

This is a research tool. It does not diagnose, screen or predict any condition.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

LN2 = np.log(2.0)

SIGNALS = {
    "rhr": {"label": "Resting heart rate", "unit": "bpm", "worse": "higher"},
    "hrv": {"label": "Heart rate variability (RMSSD)", "unit": "ms", "worse": "lower"},
    "sleep": {"label": "Total sleep time", "unit": "min", "worse": "lower"},
    "waso": {"label": "Minutes awake after sleep onset", "unit": "min", "worse": "higher"},
    "steps": {"label": "Daily steps", "unit": "steps", "worse": "lower"},
}

# Parameters fixed before any real data were analysed. Command-line options in report.py
# can relax the reference rule for demonstration; reports then say so.
PARAMS = {
    "min_reference_span_days": 182,   # at least 6 months of record before pregnancy ...
    "min_reference_nights": 110,      # ... with at least 110 valid nights (60%)
    "reference_window_days": 365,     # use up to 12 months before pregnancy (more is better)
    "peer_k": 25,                     # matched peers used when her own reference is missing
    "gestation_days": 280,            # pregnancy start = birth - 280 d if not given
    "smooth_nights": 7,
    "fit_on": "nightly",              # fit nightly values with robust loss (dev set: better than smoothed)
    "smooth_min_valid": 4,
    "start_search_days": 28,          # starting point searched in weeks 0-4
    "start_mode": "birth",              # "max": largest smoothed gap in weeks 0-4; "birth": first night
    "record_days": 365,
    "current_window_nights": 14,      # "current level" = median of last 14 valid nights
    "aic_margin": 10.0,               # free asymptote chosen only if AIC better by this
    "bootstrap_B": 200,
    "bootstrap_block_days": 21,
    "ci_log_inflation": 1.5,          # widen bootstrap CI on log scale; calibrated on dev set to ~92% coverage
    "flag_k": 3.0,                    # fixed before any real data were analysed
    "flag_rule": "sum",               # night score = sum over signals of worse-direction excess,
                                      # in half-widths of her normal range (dev set: beat "any signal")
}


@dataclass
class Reference:
    median: float
    p10: float
    p90: float
    n_nights: int
    kind: str  # "own pre-pregnancy (N months)", "matched peers ...", or "provisional (end of record)"
    median_se: float = 0.0  # uncertainty of the reference median (peer references only)
    q25: Optional[float] = None  # her usual range (middle half of her nights): used for score and position.
    q75: Optional[float] = None  # The wider 10-90 range still sets the scale for nights that stand out.

    @property
    def usual_low(self) -> float:
        return self.q25 if self.q25 is not None else self.median - 0.526 * (self.median - self.p10)

    @property
    def usual_high(self) -> float:
        return self.q75 if self.q75 is not None else self.median + 0.526 * (self.p90 - self.median)

    @property
    def halfwidth(self) -> float:
        return max((self.p90 - self.p10) / 2.0, 1e-6)

    @property
    def sigma(self) -> float:
        # 10-90 range of a normal distribution spans 2.563 SD
        return max((self.p90 - self.p10) / 2.563, 1e-6)


@dataclass
class SignalResult:
    signal: str
    label: str
    unit: str
    worse: str
    status: str
    reference: Optional[dict] = None
    start_day: Optional[int] = None
    start_level: Optional[float] = None
    model: Optional[str] = None
    asymptote: Optional[float] = None
    asymptote_ci: Optional[list] = None
    half_time_weeks: Optional[float] = None
    half_time_ci: Optional[list] = None
    current_level: Optional[float] = None
    current_week: Optional[float] = None
    score_pct: Optional[float] = None
    position: Optional[str] = None
    fit_quality: Optional[dict] = None
    stage: Optional[dict] = None
    peer_path: Optional[dict] = None
    flagged_days: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


# ---------------------------------------------------------------- helpers
def _worse_sign(worse: str) -> float:
    """+1 if higher values are worse, -1 if lower values are worse."""
    return 1.0 if worse == "higher" else -1.0


def postpartum_days(index: pd.DatetimeIndex, birth: pd.Timestamp) -> np.ndarray:
    return (index - birth).days.values


def own_prepregnancy_nights(s: pd.Series, birth: pd.Timestamp,
                            pregnancy_start: Optional[pd.Timestamp] = None, params: dict = PARAMS):
    pstart = pregnancy_start if pregnancy_start is not None else birth - pd.Timedelta(days=params["gestation_days"])
    lo = pstart - pd.Timedelta(days=params["reference_window_days"])
    return s[(s.index < pstart) & (s.index >= lo)].dropna(), pstart


def compute_reference(s: pd.Series, birth: pd.Timestamp,
                      pregnancy_start: Optional[pd.Timestamp] = None,
                      params: dict = PARAMS, peer_fn=None) -> Optional[Reference]:
    """Her reference, in order of preference:

    1. her own pre-pregnancy nights: at least 6 months of record before pregnancy
       (first to last night >= 182 days) with >= 110 valid nights; all nights up to
       12 months before pregnancy are used (more is better);
    2. a matched-peer reference from women with a similar profile (peer_fn), combined
       with any partial pre-pregnancy nights she has;
    3. her stable level at the end of the record, labelled provisional.
    """
    pre, pstart = own_prepregnancy_nights(s, birth, pregnancy_start, params)
    span = (pre.index.max() - pre.index.min()).days + 1 if len(pre) else 0
    if span >= params["min_reference_span_days"] and len(pre) >= params["min_reference_nights"]:
        return Reference(float(pre.median()), float(pre.quantile(0.10)), float(pre.quantile(0.90)),
                         int(len(pre)), f"own pre-pregnancy ({span // 30} months)",
                         q25=float(pre.quantile(0.25)), q75=float(pre.quantile(0.75)))
    if peer_fn is not None:
        ref = peer_fn(pre)
        if ref is not None:
            return ref
    # provisional: last 8 weeks of the record, only if the record reaches >= 36 weeks postpartum
    d = postpartum_days(s.index, birth)
    post = s[(d >= 0) & (d < params["record_days"])].dropna()
    if len(post) == 0:
        return None
    last_day = (post.index.max() - birth).days
    if last_day < 36 * 7:
        return None
    tail = post[post.index > post.index.max() - pd.Timedelta(days=56)]
    if len(tail) < 28:
        return None
    return Reference(float(tail.median()), float(tail.quantile(0.10)), float(tail.quantile(0.90)),
                     int(len(tail)), "provisional (end of record)",
                     q25=float(tail.quantile(0.25)), q75=float(tail.quantile(0.75)))


def smooth(s: pd.Series, params: dict = PARAMS) -> pd.Series:
    """Centered 7-night rolling median on a complete daily index (robust to single bad nights)."""
    full = s.asfreq("D")
    return full.rolling(params["smooth_nights"], center=True,
                        min_periods=params["smooth_min_valid"]).median()


def _curve(tau_w, A, G, T):
    return A + G * np.exp(-LN2 * tau_w / T)


def _fit(tau_w, y, A_fixed=None, x0=None, f_scale=None):
    """Least-squares fit of the return curve. tau_w in weeks since the starting point."""
    if A_fixed is not None:
        def resid(p):
            return _curve(tau_w, A_fixed, p[0], np.exp(p[1])) - y
        g0 = (y[:7].mean() - A_fixed) if x0 is None else x0[0]
        p0 = [g0, np.log(6.0)] if x0 is None else x0
        r = least_squares(resid, p0, bounds=([-np.inf, np.log(0.1)], [np.inf, np.log(260.0)]),
                          loss="soft_l1", f_scale=(f_scale if f_scale else np.std(y) * 0.5 + 1e-6))
        A, G, T = A_fixed, r.x[0], float(np.exp(r.x[1]))
        k = 2
    else:
        def resid(p):
            return _curve(tau_w, p[0], p[1], np.exp(p[2])) - y
        A0 = np.median(y[-28:])
        p0 = [A0, y[:7].mean() - A0, np.log(6.0)] if x0 is None else x0
        r = least_squares(resid, p0, bounds=([-np.inf, -np.inf, np.log(0.1)], [np.inf, np.inf, np.log(260.0)]),
                          loss="soft_l1", f_scale=(f_scale if f_scale else np.std(y) * 0.5 + 1e-6))
        A, G, T = r.x[0], r.x[1], float(np.exp(r.x[2]))
        k = 3
    res = _curve(tau_w, A, G, T) - y
    n = len(y)
    rss = float(np.sum(res ** 2))
    aic = n * np.log(rss / n + 1e-12) + 2 * k
    return {"A": float(A), "G": float(G), "T": T, "resid": res, "aic": aic, "x": r.x}


def _block_bootstrap_T(tau_w, fitted, resid, A_fixed, x0, B, block, rng, f_scale=None, A_se=0.0):
    n = len(resid)
    nb = int(np.ceil(n / block))
    Ts, As = [], []
    for _ in range(B):
        starts = rng.integers(0, max(n - block, 1), size=nb)
        idx = np.concatenate([np.arange(s0, s0 + block) for s0 in starts])[:n]
        idx = np.clip(idx, 0, n - 1)
        yb = fitted + resid[idx]
        Ab = A_fixed if (A_fixed is None or not A_se) else A_fixed + rng.normal(0, A_se)
        f = _fit(tau_w, yb, A_fixed=Ab, x0=x0, f_scale=f_scale)
        Ts.append(f["T"])
        As.append(f["A"])
    return np.array(Ts), np.array(As)


# ---------------------------------------------------------------- main per-signal analysis
def analyze_signal(s: pd.Series, birth: pd.Timestamp, signal: str,
                   pregnancy_start: Optional[pd.Timestamp] = None,
                   params: dict = PARAMS, rng: Optional[np.random.Generator] = None,
                   bootstrap: bool = True, stage_fn=None, peers=None, profile=None) -> SignalResult:
    meta = SIGNALS[signal]
    out = SignalResult(signal=signal, label=meta["label"], unit=meta["unit"], worse=meta["worse"], status="ok")
    rng = rng if rng is not None else np.random.default_rng(0)
    w = _worse_sign(meta["worse"])

    s = s.sort_index()
    s = s[~s.index.duplicated()]
    peer_fn = None
    if peers is not None and profile is not None:
        peer_fn = lambda pre: peers.reference(signal, profile, pre, k=params["peer_k"])  # noqa: E731
    ref = compute_reference(s, birth, pregnancy_start, params, peer_fn)
    if ref is None:
        out.status = "no reference"
        out.notes.append("Less than 6 months of pre-pregnancy data, no matched-peer cohort, and the record is "
                         "too short for a provisional reference. No curve fitted.")
        return out
    out.reference = asdict(ref) | {"sigma": ref.sigma, "usual_low": ref.usual_low, "usual_high": ref.usual_high}
    if ref.kind.startswith("matched peers"):
        out.notes.append(f"She has less than 6 months of data before pregnancy, so her reference comes from "
                         f"{params['peer_k']} women with a similar profile ({ref.kind}). The reference median "
                         f"is uncertain by about +/-{1.96 * ref.median_se:.1f} {meta['unit']}; scores near "
                         f"the edge of her range should be read with that in mind.")
    if ref.kind.startswith("provisional"):
        out.notes.append("Reference is provisional: taken from the last 8 weeks of the record, not "
                         "from before pregnancy. If she has not recovered by then, the recovery index will "
                         "overstate her recovery.")

    sm = smooth(s, params)
    d = postpartum_days(sm.index, birth)
    win = (d >= 0) & (d < params["record_days"])
    sm_pp = sm[win]
    if sm_pp.notna().sum() < 42:
        out.status = "too little postpartum data"
        out.notes.append("Fewer than 6 weeks of usable postpartum nights.")
        return out

    # 2. starting point: max smoothed deviation in the worse direction, weeks 0-4
    dd = (sm_pp.index - birth).days.values
    early = sm_pp[(dd < params["start_search_days"])].dropna()
    if len(early) == 0:
        out.status = "no early postpartum data"
        out.notes.append("No usable nights in the first 4 weeks after birth; starting point unknown.")
        return out
    dev_early = w * (early - ref.median)
    if params.get("start_mode", "max") == "max":
        start_date = dev_early.idxmax()
    else:  # first usable postpartum night: avoids picking a noise peak as the start
        start_date = early.index.min()
    start_day = int((start_date - birth).days)
    out.start_day = start_day

    if params.get("fit_on", "smoothed") == "nightly":
        dr = postpartum_days(s.index, birth)
        seg = s[(s.index >= start_date) & (dr < params["record_days"])].dropna()
        fs = ref.sigma
    else:
        seg = sm_pp[sm_pp.index >= start_date].dropna()
        fs = ref.sigma / np.sqrt(params["smooth_nights"])
    tau_w = ((seg.index - start_date).days.values) / 7.0
    y = seg.values.astype(float)

    # 3. fit fixed-reference and free-asymptote models
    fixed = _fit(tau_w, y, A_fixed=ref.median, f_scale=fs)
    chosen, model_name = fixed, "returns to pre-pregnancy reference"
    if ref.kind.startswith("own"):
        free = _fit(tau_w, y, A_fixed=None, f_scale=fs)
        if free["aic"] < fixed["aic"] - params["aic_margin"] and free["T"] < 104:
            chosen, model_name = free, "settles at a new level"
    out.model = model_name
    A, G, T = chosen["A"], chosen["G"], chosen["T"]
    out.asymptote = A
    out.half_time_weeks = T
    out.start_level = float(A + G)

    fitted = _curve(tau_w, A, G, T)
    resid = y - fitted
    if bootstrap:
        A_fixed = ref.median if model_name.startswith("returns") else None
        Ts, As = _block_bootstrap_T(tau_w, fitted, resid, A_fixed, chosen["x"],
                                    params["bootstrap_B"], params["bootstrap_block_days"], rng, f_scale=fs,
                                    A_se=ref.median_se)
        lo, hi = np.log(np.percentile(Ts, 2.5)), np.log(np.percentile(Ts, 97.5))
        f, lT = params["ci_log_inflation"], np.log(T)
        out.half_time_ci = [float(np.exp(lT - f * (lT - lo))), float(np.exp(lT + f * (hi - lT)))]
        out.asymptote_ci = [float(np.percentile(As, 2.5)), float(np.percentile(As, 97.5))]

    # fit quality: residual SD of the smoothed series vs the SD expected from her reference
    expected = ref.sigma if params.get("fit_on", "smoothed") == "nightly" else ref.sigma / np.sqrt(params["smooth_nights"]) * 1.25
    rsd = float(np.std(resid))
    out.fit_quality = {"residual_sd": rsd, "expected_sd": float(expected),
                       "ratio": float(rsd / expected), "n_days": int(len(y))}
    if rsd / expected > 3.0:
        out.notes.append("Curve fits poorly (residuals are more than 3x the noise expected from her "
                         "reference). Her recovery may not follow a single smooth return, for example "
                         "a second dip. Read the half-time with caution.")
    if G * w <= 0:
        out.notes.append("She started within or better than her reference on this signal; "
                         "there is no gap to recover.")
    if T > 52:
        out.notes.append("Half-time longer than a year: the record does not show a clear return yet.")

    # 4. score and position, from observed data (not the model)
    raw_pp = s[(postpartum_days(s.index, birth) >= 0) &
               (postpartum_days(s.index, birth) < params["record_days"])].dropna()
    tail = raw_pp.iloc[-params["current_window_nights"]:]
    cur = float(tail.median())
    out.current_level = cur
    out.current_week = float((tail.index.max() - birth).days / 7.0)
    # her usual range = middle half of her reference nights (25th-75th percentile). The 10-90
    # range is too wide for skewed signals: a few very bad nights before pregnancy stretch it.
    edge_worse = ref.usual_high if w > 0 else ref.usual_low
    edge_better = ref.usual_low if w > 0 else ref.usual_high
    start_gap = w * (out.start_level - edge_worse)
    if start_gap <= 0:
        out.score_pct = None
        out.position = "started inside her usual range"
    else:
        closed = w * (out.start_level - cur)
        out.score_pct = float(np.clip(closed / start_gap, 0, 1) * 100)
        if w * (cur - edge_worse) <= 0:
            out.score_pct = 100.0
    if w * (cur - edge_worse) > 0:
        out.position = "outside her usual range (worse side)"
    elif w * (cur - edge_better) < 0:
        out.position = "beyond her usual range on the better side"
    else:
        out.position = "inside her usual range"

    # 5. stage
    if stage_fn is not None:
        out.stage = stage_fn(signal, out.current_week, cur - ref.median, ref)

    # 5b. matched-peer recovery path: her half-time against peers' half-times
    if peers is not None and profile is not None:
        out.peer_path = peers.path(signal, profile, T, k=params["peer_k"])

    # 6. flagged nights: deviation from her own curve, worse direction
    raw_after = raw_pp[raw_pp.index >= start_date]
    tau_raw = ((raw_after.index - start_date).days.values) / 7.0
    curve_raw = _curve(tau_raw, A, G, T)
    exc = w * (raw_after.values - curve_raw) / ref.halfwidth
    out._night_excess = pd.Series(exc, index=raw_after.index)  # used by flag combiner
    return out


def analyze(df: pd.DataFrame, birth, pregnancy_start=None, signals=None,
            params: dict = PARAMS, bootstrap: bool = True, seed: int = 0, stage_fn="default",
            peers=None, profile=None):
    """Run the full method on a nightly DataFrame indexed by date.

    Returns (results: dict signal -> SignalResult, nights: DataFrame of night-level flags).
    """
    birth = pd.Timestamp(birth)
    pregnancy_start = pd.Timestamp(pregnancy_start) if pregnancy_start is not None else None
    if stage_fn == "default":
        from .literature import stage_for
        stage_fn = stage_for
    signals = signals or [c for c in SIGNALS if c in df.columns]
    rng = np.random.default_rng(seed)
    results = {}
    excess = {}
    for sig in signals:
        r = analyze_signal(df[sig].astype(float), birth, sig, pregnancy_start, params, rng, bootstrap, stage_fn,
                           peers, profile)
        results[sig] = r
        if hasattr(r, "_night_excess"):
            excess[sig] = r._night_excess
    nights = pd.DataFrame(excess)
    if len(nights):
        sigs = list(excess)
        nights["max_excess"] = nights[sigs].clip(lower=0).sum(axis=1, min_count=1)  # night score (sum rule)
        nights["flag"] = nights["max_excess"] > params["flag_k"]
        nights["signals_flagged"] = nights[sigs].gt(1.0).apply(
            lambda r: ",".join([c for c, v in r.items() if v]), axis=1)
        for sig in sigs:
            fl = nights.index[nights["flag"] & (nights[sig] > 1.0)]
            results[sig].flagged_days = [str(ix.date()) for ix in fl]
    return results, nights
