"""Loading nightly data.

The method needs one row per night with a date and any of: rhr (bpm), hrv (ms RMSSD),
sleep (minutes). Optional: annotation (free text, e.g. "illness", "wake-ups").

load_csv() accepts the generic format and, via COLUMN_ALIASES, common export names,
including the Oura API v2 sleep fields (lowest_heart_rate, average_hrv,
total_sleep_duration in seconds) and All of Us Fitbit-derived daily columns after
they have been exported to this format inside the Researcher Workbench.
The Oura mapping follows Oura's published API field names; it has not yet been run
on a real Oura export.
"""
from __future__ import annotations

import pandas as pd

COLUMN_ALIASES = {
    "date": ["date", "day", "night", "summary_date", "calendar_date"],
    "rhr": ["rhr", "resting_hr", "resting_heart_rate", "lowest_heart_rate", "hr_lowest"],
    "hrv": ["hrv", "rmssd", "average_hrv", "hrv_rmssd"],
    "sleep": ["sleep", "sleep_minutes", "total_sleep_minutes", "minute_asleep", "minutes_asleep"],
    "waso": ["waso", "awake_after_onset_min", "minutes_awake", "minute_awake", "awake_time"],
    "steps": ["steps", "step_count", "daily_steps"],
    "sleep_seconds": ["total_sleep_duration", "total_sleep_seconds"],
    "annotation": ["annotation", "label", "note", "tag"],
}


def load_csv(path) -> pd.DataFrame:
    raw = pd.read_csv(path)
    cols = {c.lower(): c for c in raw.columns}
    out = {}
    for target, names in COLUMN_ALIASES.items():
        for n in names:
            if n in cols:
                out[target] = raw[cols[n]]
                break
    if "date" not in out:
        raise ValueError("No date column found (expected one of %s)" % COLUMN_ALIASES["date"])
    df = pd.DataFrame(out)
    if "sleep" not in df and "sleep_seconds" in df:
        df["sleep"] = df["sleep_seconds"] / 60.0
    df = df.drop(columns=[c for c in ["sleep_seconds"] if c in df])
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df = df.groupby("date").agg({c: ("first" if c == "annotation" else "median") for c in df if c != "date"})
    return df.sort_index()
