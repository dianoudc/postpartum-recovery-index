"""All of Us Researcher Workbench pipeline: test 3 on real Fitbit data, aggregates only.

Run INSIDE a Controlled Tier workspace (Jupyter, Python). See scripts/AOU_README.md.
Participant-level data never leaves the Workbench. The only file meant for export is
aou_aggregates.csv, in which every reported number rests on >= 20 participants
(rows with fewer are suppressed), every participant count is rounded down to a multiple
of 20 (so no small count can be derived by subtraction), percentages are whole numbers,
and no minima, maxima or single-person values appear.

Signals available in All of Us Fitbit data: sleep minutes (main sleep) and a resting
heart-rate proxy (lowest 30-minute mean heart rate between 00:00 and 06:00). No HRV.

Steps
  1. load births (person_id, birth_date, pregnancy_start) from the pregnancy-episode table
  2. load nightly Fitbit signals and profile variables with BigQuery
  3. keep births with >= 6 months of Fitbit record before pregnancy (own reference)
  4. analyse each birth (no bootstrap, to save time; CI from a 20% subsample if wanted)
  5. aggregates:
       A counts at each filter step
       B half-time, score at weeks 12/26, "settles at a new level" rate, per signal
       C stability: refit with 20% of postpartum weeks dropped (10 repeats)
       D change from own reference in weeks 0-12 vs published cohort range (claims C01, C03)
       E hidden gap: weeks where the rolling average says "back to normal" but she is
         still outside her own normal range
       F matched-peer reference test: hide each woman's own pre-pregnancy data, rebuild
         her reference from the other women (leave-one-out), report error in her SD units
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ppresilience.core import analyze, compute_reference, own_prepregnancy_nights, PARAMS, SIGNALS  # noqa: E402
from ppresilience.baseline import rolling_recovery  # noqa: E402
from ppresilience.peers import PeerCohort  # noqa: E402

MIN_CELL = 20
# Minute-level heart-rate table: "heart_rate_intraday" in CDR v9 (C2025Q4R6), "heart_rate_minute_level" in v8.
HR_TABLE = "heart_rate_intraday"


def _n(v: int):
    """Participant counts are rounded DOWN to a multiple of 20, so no count of 1-19 can be
    read directly or derived by subtracting two reported counts."""
    v = int(v)
    return f"<{MIN_CELL} (suppressed)" if v < MIN_CELL else (v // MIN_CELL) * MIN_CELL
SIGS = ["rhr", "sleep", "waso", "steps"]
INCLUSION_SIGS = ["rhr", "sleep"]   # who is analysed is decided on these two, as in the first run
MIN_WORN_STEPS = 100                # days with fewer Fitbit steps are treated as not worn
PROFILE = ["age", "bmi", "pre_steps", "employed", "first_birth"]

# ----------------------------------------------------------------------------- SQL
def sql_sleep(cdr, ids):
    return f"""SELECT person_id, sleep_date AS date, SUM(minute_asleep) AS sleep, SUM(minute_awake) AS waso
      FROM `{cdr}.sleep_daily_summary`
      WHERE CAST(is_main_sleep AS STRING) IN ('true','TRUE','1') AND person_id IN ({ids})
      GROUP BY person_id, sleep_date"""


def sql_rhr(cdr, ids):
    return f"""WITH m AS (
        SELECT person_id, DATE(datetime) AS date, datetime, heart_rate_value AS hr
        FROM `{cdr}.{HR_TABLE}`
        WHERE EXTRACT(HOUR FROM datetime) < 6 AND person_id IN ({ids})),
      r AS (SELECT person_id, date, COUNT(*) OVER w AS n,
                   AVG(hr) OVER w AS hr30
            FROM m WINDOW w AS (PARTITION BY person_id, date ORDER BY datetime
                                ROWS BETWEEN 29 PRECEDING AND CURRENT ROW))
      SELECT person_id, date, MIN(hr30) AS rhr FROM r WHERE n = 30 GROUP BY person_id, date"""


def sql_steps(cdr, ids):
    return f"""SELECT person_id, date, steps FROM `{cdr}.activity_summary` WHERE person_id IN ({ids})"""


def sql_profile(cdr, ids):
    # BMI: OMOP concept 3038553 (Body mass index). Employment from The Basics survey is
    # optional; fill `employed` yourself if you have it, else it is dropped from matching.
    return f"""SELECT p.person_id, p.year_of_birth,
        (SELECT AVG(value_as_number) FROM `{cdr}.measurement` m
          WHERE m.person_id = p.person_id AND m.measurement_concept_id = 3038553
            AND value_as_number BETWEEN 12 AND 80) AS bmi
      FROM `{cdr}.person` p WHERE p.person_id IN ({ids})"""


def sql_delivery_dates(cdr, concept_ids):
    """Dates of delivery records for the concept ids you picked in the Cohort Builder
    (search e.g. "delivery", "livebirth", "cesarean"; use standard concept ids). Only people with Fitbit."""
    ids = ",".join(str(int(c)) for c in concept_ids)
    return f"""SELECT DISTINCT person_id, d AS date FROM (
        SELECT person_id, condition_start_date AS d FROM `{cdr}.condition_occurrence` WHERE condition_concept_id IN ({ids})
        UNION ALL SELECT person_id, procedure_date FROM `{cdr}.procedure_occurrence` WHERE procedure_concept_id IN ({ids})
        UNION ALL SELECT person_id, observation_date FROM `{cdr}.observation` WHERE observation_concept_id IN ({ids}))
      WHERE person_id IN (SELECT DISTINCT person_id FROM `{cdr}.activity_summary`)"""


# Delivery codes used for the first All of Us run (Dec 2026): ICD-10-CM O80-O82 and Z37, ICD-9-CM 650 and V27,
# CPT 59400-59622. CPT 59425/59426 (antepartum care only) and 59430 (postpartum care only) are not deliveries
# and can date a birth weeks early or late; they are excluded by default (exclude_care_only=False reproduces the
# first run).
CARE_ONLY_CPT = ("59425", "59426", "59430")


def sql_delivery_dates_source(cdr, exclude_care_only=True):
    """Delivery dates from source codes (no concept-id lookup needed). Only people with Fitbit data."""
    excl = ",".join(f"'{c}'" for c in CARE_ONLY_CPT) if exclude_care_only else "''"
    codes = f"""SELECT concept_id FROM `{cdr}.concept` WHERE
          (vocabulary_id = 'ICD10CM' AND (REGEXP_CONTAINS(concept_code, r'^O8[0-2]') OR STARTS_WITH(concept_code, 'Z37')))
       OR (vocabulary_id = 'ICD9CM' AND (STARTS_WITH(concept_code, '650') OR STARTS_WITH(concept_code, 'V27')))
       OR (vocabulary_id = 'CPT4' AND SAFE_CAST(concept_code AS INT64) BETWEEN 59400 AND 59622
           AND concept_code NOT IN ({excl}))"""
    return f"""WITH codes AS ({codes})
      SELECT DISTINCT person_id, d AS date FROM (
        SELECT person_id, condition_start_date AS d FROM `{cdr}.condition_occurrence` WHERE condition_source_concept_id IN (SELECT concept_id FROM codes)
        UNION ALL SELECT person_id, procedure_date FROM `{cdr}.procedure_occurrence` WHERE procedure_source_concept_id IN (SELECT concept_id FROM codes)
        UNION ALL SELECT person_id, observation_date FROM `{cdr}.observation` WHERE observation_source_concept_id IN (SELECT concept_id FROM codes))
      WHERE person_id IN (SELECT DISTINCT person_id FROM `{cdr}.activity_summary`)"""


def births_from_delivery_dates(dates: pd.DataFrame, min_gap_days=180) -> pd.DataFrame:
    """Fallback births table when no pregnancy-episode table is available: delivery records of one
    person less than `min_gap_days` apart are one birth, dated by the earliest record. Gestational age
    is unknown, so pregnancy_start = birth_date - 280 days (flagged in ga_assumed)."""
    d = dates.assign(date=pd.to_datetime(dates["date"])).sort_values(["person_id", "date"])
    new = d.groupby("person_id")["date"].diff().dt.days.fillna(min_gap_days + 1) > min_gap_days
    d["episode"] = new.groupby(d["person_id"]).cumsum()
    b = d.groupby(["person_id", "episode"], as_index=False)["date"].min().rename(columns={"date": "birth_date"})
    b["pregnancy_start"] = b["birth_date"] - pd.Timedelta(days=280)
    b["first_birth"] = (b["episode"] == 1).astype(int)   # first in the record, not necessarily first ever
    b["ga_assumed"] = True
    return b.drop(columns="episode")


# ----------------------------------------------------------------------------- load
def load_births(path_or_df) -> pd.DataFrame:
    """Births table: person_id, birth_date, pregnancy_start; optional first_birth (0/1)."""
    b = path_or_df if isinstance(path_or_df, pd.DataFrame) else pd.read_csv(path_or_df)
    b["birth_date"] = pd.to_datetime(b["birth_date"])
    b["pregnancy_start"] = pd.to_datetime(b["pregnancy_start"])
    return b


def load_fitbit(query_fn, cdr, person_ids):
    ids = ",".join(str(int(i)) for i in person_ids)
    sleep = query_fn(sql_sleep(cdr, ids))
    rhr = query_fn(sql_rhr(cdr, ids))
    steps = query_fn(sql_steps(cdr, ids))
    prof = query_fn(sql_profile(cdr, ids))
    night = sleep.merge(rhr, on=["person_id", "date"], how="outer")
    night["date"] = pd.to_datetime(night["date"])
    steps["date"] = pd.to_datetime(steps["date"])
    st = steps.assign(steps=steps["steps"].where(steps["steps"] >= MIN_WORN_STEPS))
    night = night.merge(st[["person_id", "date", "steps"]], on=["person_id", "date"], how="outer")
    return night, steps, prof


# ----------------------------------------------------------------------------- per-birth analysis
def analyse_births(births, night, steps, prof, n_stability=10, seed=0):
    rng = np.random.default_rng(seed)
    rows, nights_by = [], {}
    counts = {"births_in_table": int(len(births))}
    g = dict(tuple(night.groupby("person_id")))
    st = dict(tuple(steps.groupby("person_id")))
    pr = prof.set_index("person_id")
    has_fitbit = has_pre6 = analysed = 0
    for _, b in births.iterrows():
        pid = b["person_id"]
        if pid not in g:
            continue
        df = g[pid].set_index("date").reindex(columns=SIGS).sort_index()
        birth, pstart = b["birth_date"], b["pregnancy_start"]
        d = (df.index - birth).days
        if df[INCLUSION_SIGS][(d >= 0) & (d < 365)].dropna(how="all").shape[0] < 84:  # >= 12 weeks of postpartum nights
            continue
        has_fitbit += 1
        refs = {s: compute_reference(df[s].dropna(), birth, pstart, PARAMS) for s in SIGS}
        own = {s: (r is not None and r.kind.startswith("own")) for s, r in refs.items()}
        if not any(own[s] for s in INCLUSION_SIGS):
            continue
        has_pre6 += 1
        res, _ = analyze(df, birth, pstart, signals=SIGS, bootstrap=False, stage_fn="default")
        analysed += 1
        s_pid = st.get(pid)
        pre_steps = np.nan
        if s_pid is not None:
            pre_s = s_pid[(s_pid.date < pstart) & (s_pid.date >= pstart - pd.Timedelta(days=365))]
            pre_steps = float(pre_s.steps.median()) if len(pre_s) else np.nan
        row = {"person_id": pid, "age": birth.year - pr.loc[pid, "year_of_birth"] if pid in pr.index else np.nan,
               "bmi": pr.loc[pid, "bmi"] if pid in pr.index else np.nan, "pre_steps": pre_steps,
               "employed": b.get("employed", np.nan), "first_birth": b.get("first_birth", np.nan)}
        for s in SIGS:
            r = res[s]
            ok = own[s] and r.half_time_weeks is not None
            ref = r.reference or {}
            sd = (ref.get("p90", np.nan) - ref.get("p10", np.nan)) / 2.563 if ref else np.nan
            row[f"{s}_out_usual_w12"] = np.nan
            row[f"{s}_out_usual_w26"] = np.nan
            row.update({f"{s}_own": ok, f"{s}_ref_median": ref.get("median") if ok else np.nan,
                        f"{s}_ref_halfwidth": (ref["p90"] - ref["p10"]) / 2 if ok else np.nan,
                        f"{s}_sd": sd if ok else np.nan, f"{s}_T": r.half_time_weeks if ok else np.nan,
                        f"{s}_new_level": (r.model or "").startswith("settles") if ok else np.nan})
            if not ok:
                continue
            # B: score at weeks 12 and 26 (observed 14-night medians), change from reference in weeks 0-12
            w = 1 if SIGNALS[s]["worse"] == "higher" else -1
            ser = df[s].dropna()
            dd = (ser.index - birth).days
            for wk in (12, 26):
                win = ser[(dd > wk * 7 - 14) & (dd <= wk * 7)]
                row[f"{s}_dev_sd_w{wk}"] = (win.median() - ref["median"]) * w / sd if len(win) >= 7 else np.nan
                edge = ref.get("usual_high") if w > 0 else ref.get("usual_low")
                row[f"{s}_out_usual_w{wk}"] = (w * (win.median() - edge) > 0) if len(win) >= 7 and edge is not None else np.nan
                rr = rolling_recovery(df[s], birth, s)["deviation"]
                rw = rr[((rr.index - birth).days > wk * 7 - 14) & ((rr.index - birth).days <= wk * 7)]
                row[f"{s}_rolldev_sd_w{wk}"] = rw.mean() / sd if len(rw) else np.nan
            early = ser[(dd >= 0) & (dd < 84)]
            row[f"{s}_dev_w0_12"] = float(early.median() - ref["median"]) if len(early) >= 28 else np.nan
            # C: stability
            weeks = dd // 7
            pp_weeks = np.unique(weeks[(weeks >= 0) & (weeks < 52)])
            ch = []
            for _ in range(n_stability):
                drop = rng.choice(pp_weeks, max(1, int(0.2 * len(pp_weeks))), replace=False)
                keep = ~np.isin(((df.index - birth).days // 7), drop)
                r2, _ = analyze(df[keep], birth, pstart, signals=[s], bootstrap=False, stage_fn=None)
                if r2[s].half_time_weeks:
                    ch.append(abs(r2[s].half_time_weeks / r.half_time_weeks - 1))
            row[f"{s}_stability_abs_change"] = float(np.median(ch)) if ch else np.nan
        rows.append(row)
        nights_by[pid] = (df, birth, pstart)
    counts.update({"births_with_12wk_postpartum_fitbit": has_fitbit,
                   "births_with_6mo_prepregnancy_fitbit": has_pre6, "births_analysed": analysed})
    return pd.DataFrame(rows), nights_by, counts


def peer_test(table, nights_by, k=25):
    """F: leave-one-out matched-peer reference vs her own reference (error in her SDs)."""
    feats = [f for f in PROFILE if f in table and table[f].notna().mean() > 0.8]
    out = []
    for s in SIGS:
        base = table[table[f"{s}_own"] == True].dropna(subset=feats)  # noqa: E712
        for _, row in base.iterrows():
            cohort = PeerCohort(base[base.person_id != row.person_id], feats)
            df, birth, pstart = nights_by[row.person_id]
            ref = cohort.reference(s, {f: row[f] for f in feats}, own_pre=None, k=k)
            prov = compute_reference(df[s].dropna()[df[s].dropna().index >= pstart], birth, pstart, PARAMS)
            out.append({"signal": s,
                        "peer_err_sd": abs(ref.median - row[f"{s}_ref_median"]) / row[f"{s}_sd"] if ref else np.nan,
                        "prov_err_sd": (abs(prov.median - row[f"{s}_ref_median"]) / row[f"{s}_sd"]
                                        if prov is not None and prov.kind.startswith("provisional") else np.nan)})
    return pd.DataFrame(out), feats


# ----------------------------------------------------------------------------- aggregates
def _summ(x: pd.Series, name, signal, unit=""):
    x = pd.Series(x).dropna()
    n = int(len(x))
    if n < MIN_CELL:
        return {"measure": name, "signal": signal, "n": f"<{MIN_CELL} (suppressed)", "median": "", "q25": "", "q75": "", "unit": unit}
    return {"measure": name, "signal": signal, "n": _n(n), "median": round(float(x.median()), 3),
            "q25": round(float(x.quantile(.25)), 3), "q75": round(float(x.quantile(.75)), 3), "unit": unit}


def _rate(mask: pd.Series, name, signal):
    m = pd.Series(mask).dropna().astype(bool)
    n, k = int(len(m)), int(m.sum())
    if n < MIN_CELL or k < MIN_CELL and k != 0 or (n - k) < MIN_CELL and k != n:
        return {"measure": name, "signal": signal, "n": f"<{MIN_CELL} or cell <{MIN_CELL} (suppressed)", "median": "", "q25": "", "q75": "", "unit": "%"}
    return {"measure": name, "signal": signal, "n": _n(n), "median": round(100 * k / n), "q25": "", "q75": "", "unit": "%"}


def aggregates(table, counts, peer=None):
    rows = []
    for k, v in counts.items():
        rows.append({"measure": f"count: {k}", "signal": "", "n": _n(v),
                     "median": "", "q25": "", "q75": "", "unit": "births"})
    # Apple Women's Health Study, postpartum (weeks 0-12) minus pre-pregnancy: claims C01, C03; steps from its Table 3.
    pub = {"rhr": (-3.0, -6.0, 0.0), "sleep": (-54.0, -90.0, -24.0), "steps": (-1365.0, -2707.0, -112.0)}
    for s in SIGS:
        t = table[table[f"{s}_own"] == True]  # noqa: E712
        rows.append(_summ(t[f"{s}_T"], "B half-time (weeks)", s, "weeks"))
        rows.append(_rate(t[f"{s}_new_level"], "B settles at a new level", s))
        for wk in (12, 26):
            rows.append(_summ(t[f"{s}_dev_sd_w{wk}"], f"B distance from own reference at week {wk}", s, "SD, + = worse"))
            hidden = (t[f"{s}_dev_sd_w{wk}"] > 1.28) & (t[f"{s}_rolldev_sd_w{wk}"].abs() < 0.5)
            rows.append(_rate(hidden.where(t[f"{s}_dev_sd_w{wk}"].notna()),
                              f"E hidden gap at week {wk}: outside own range, rolling average says normal", s))
            rows.append(_rate(t[f"{s}_out_usual_w{wk}"],
                              f"E outside her usual range (middle half of her nights) at week {wk}", s))
        rows.append(_summ(t[f"{s}_stability_abs_change"], "C half-time change when 20% of weeks dropped", s, "fraction"))
        dev = t[f"{s}_dev_w0_12"]
        rows.append(_summ(dev, "D change from own reference, weeks 0-12", s, SIGNALS[s]["unit"]))
        if s in pub:
            m, lo, hi = pub[s]
            rows.append({"measure": "D published cohort (Apple Women's Health Study) weeks 0-12", "signal": s,
                     "n": 757, "median": m, "q25": lo, "q75": hi, "unit": SIGNALS[s]["unit"]})
        if peer is not None and len(peer):
            p = peer[peer.signal == s]
            rows.append(_summ(p.peer_err_sd, "F matched-peer reference error (own reference hidden)", s, "SD"))
            rows.append(_summ(p.prov_err_sd, "F provisional end-of-record reference error", s, "SD"))
    return pd.DataFrame(rows)


def run(births_csv, cdr=None, out="aou_aggregates.csv", query_fn=None):
    cdr = cdr or os.environ.get("WORKSPACE_CDR")
    if not cdr:
        raise SystemExit("Pass cdr='<project>.<dataset>' (the BigQuery dataset of the All of Us data "
                         "collection you added to the workspace; it is shown in the collection's details).")
    if query_fn is None:
        from google.cloud import bigquery
        client = bigquery.Client()
        query_fn = lambda q: client.query(q).to_dataframe()  # noqa: E731
    births = load_births(births_csv)
    night, steps, prof = load_fitbit(query_fn, cdr, births.person_id.unique())
    table, nights_by, counts = analyse_births(births, night, steps, prof)
    peer, feats = peer_test(table, nights_by) if len(table) >= MIN_CELL + 1 else (None, [])
    agg = aggregates(table, counts, peer)
    agg.attrs["peer_features"] = feats
    agg.to_csv(out, index=False)
    print(f"wrote {out}: {len(agg)} rows. Peer features used: {feats}. Review it before export.")
    return agg, table  # `table` is participant-level: keep it inside the Workbench
