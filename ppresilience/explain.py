"""Evidence for and against each flagged night, and an optional Claude-written explanation.

For every flagged night we assemble an evidence pack from her own data only:
  - which signals moved, how far from her curve (in half-widths of her normal range)
  - whether neighbouring nights also moved (a run of nights suggests illness; one
    night with only sleep moving suggests a disrupted night)
  - any annotation she logged within +/-1 night
  - whether data around it are missing
The pack is deterministic. With --claude, Claude (claude-opus-5-5) turns each pack into
a two-sentence explanation that states the evidence for and against a likely cause
and never names a diagnosis. Without an API key the deterministic summary is used.
"""
from __future__ import annotations

import json

import pandas as pd

from .core import SIGNALS

SYSTEM_PROMPT = (
    "You explain why one night in a postpartum woman's wearable record stands out from her own "
    "expected recovery curve. You receive an evidence pack computed from her data. Write two short "
    "sentences for her and her researcher: first the evidence for the most likely everyday cause "
    "(for example a disrupted night, a run of nights consistent with a short illness, or a measurement "
    "gap), then the evidence against it or what is uncertain. Use only the numbers in the pack. "
    "Never name a disease or mental health condition, never give medical advice, and say "
    "'no logged reason' when there is no annotation."
)


def evidence_pack(night, nights: pd.DataFrame, df: pd.DataFrame, k: float) -> dict:
    night = pd.Timestamp(night)
    sigs = [s for s in SIGNALS if s in nights.columns]
    row = nights.loc[night]
    moved = {s: round(float(row[s]), 2) for s in sigs if pd.notna(row[s]) and row[s] > 1.0}
    win = nights.loc[night - pd.Timedelta(days=3): night + pd.Timedelta(days=3)]
    run = int((win["max_excess"] > k).sum())
    ann = None
    if "annotation" in df.columns:
        near = df.loc[night - pd.Timedelta(days=1): night + pd.Timedelta(days=1), "annotation"].dropna()
        ann = "; ".join(map(str, near.unique())) if len(near) else None
    missing = int(df.reindex(pd.date_range(night - pd.Timedelta(days=3), night + pd.Timedelta(days=3)))
                  [sigs].isna().all(axis=1).sum())
    if run >= 2 and {"rhr", "hrv"} & set(moved):
        pattern = "several flagged nights in a row with heart signals moving: consistent with a short illness"
    elif set(moved) == {"sleep"}:
        pattern = "only sleep moved on a single night: consistent with a disrupted night"
    else:
        pattern = "mixed pattern"
    return {"date": str(night.date()), "night_score": round(float(row["max_excess"]), 2), "threshold": k,
            "signals_moved_halfwidths": moved, "flagged_nights_within_3_days": run,
            "logged_annotation": ann or "no logged reason", "missing_nights_within_3_days": missing,
            "pattern": pattern}


def deterministic_text(p: dict) -> str:
    sig = ", ".join(f"{SIGNALS[s]['label'].lower()} ({v} x her normal range)" for s, v in
                    p["signals_moved_halfwidths"].items()) or "several signals moderately"
    return (f"{p['date']}: {sig} moved away from her expected curve; {p['pattern']}. "
            f"Logged: {p['logged_annotation']}; {p['flagged_nights_within_3_days']} flagged night(s) within 3 days.")


def claude_texts(packs: list[dict], model: str = "claude-opus-5-5") -> list[str]:
    import anthropic  # optional dependency
    client = anthropic.Anthropic()
    out = []
    for p in packs:
        resp = client.messages.create(
            model=model, max_tokens=400, system=SYSTEM_PROMPT,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": json.dumps(p)}],
        )
        if resp.stop_reason == "refusal":
            out.append(deterministic_text(p))
            continue
        out.append(" ".join(b.text for b in resp.content if b.type == "text").strip())
    return out
