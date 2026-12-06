"""Command-line report: one woman's recovery, per signal, readable in a minute.

  python -m ppresilience.report --input examples/participant/participant_nights.csv \
      --birth 2025-10-16 --pregnancy-start 2025-01-09 --out out/participant \
      [--min-reference-months 6] [--start-search-weeks 4] [--profile p.json --peers peers.csv] [--claude]

Writes: report.png, report.md, results.json, flagged_nights.csv
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .core import analyze, smooth, _curve, PARAMS, SIGNALS  # noqa: E402
from .baseline import rolling_stats  # noqa: E402
from .explain import evidence_pack, deterministic_text, claude_texts  # noqa: E402
from .io import load_csv  # noqa: E402
from .peers import PeerCohort  # noqa: E402

BLUE, ORANGE, GREY, INK, INK2 = "#257de0", "#f47230", "#9a9a9a", "#191919", "#666666"


def fmt(x, nd=1):
    return "n/a" if x is None else f"{x:.{nd}f}"


def plot(df, birth, results, nights, path, note=None):
    sigs = list(results)
    fig, axes = plt.subplots(len(sigs), 1, figsize=(9, 2.6 * len(sigs) + 0.6), sharex=True)
    axes = np.atleast_1d(axes)
    birth = pd.Timestamp(birth)
    for ax, sig in zip(axes, sigs):
        r = results[sig]
        s = df[sig].astype(float)
        wk = (s.index - birth).days / 7.0
        end_wk = min(52.2, (df.index.max() - birth).days / 7.0 + 0.2)
        keep = (wk >= -10) & (wk < end_wk)
        ax.scatter(wk[keep], s[keep], s=4, color=BLUE, alpha=0.25, linewidth=0, label="nightly value")
        sm = smooth(s)
        wsm = (sm.index - birth).days / 7.0
        k2 = (wsm >= -10) & (wsm < end_wk)
        ax.plot(wsm[k2], sm[k2], color=BLUE, lw=1.2, label="7-night median")
        _, m, _ = rolling_stats(s)
        wm = (m.index - birth).days / 7.0
        k3 = (wm >= 0) & (wm < end_wk)
        ax.plot(wm[k3], m[k3], color=ORANGE, lw=1.4, ls="--", label="rolling 28-night average (today's wearables)")
        if r.reference:
            ref = r.reference
            ax.axhspan(ref["p10"], ref["p90"], color=GREY, alpha=0.10, lw=0, label="her normal range (10th-90th percentile)")
            if ref.get("usual_low") is not None:
                ax.axhspan(ref["usual_low"], ref["usual_high"], color=GREY, alpha=0.22, lw=0,
                           label="her usual range (middle half of her nights)")
            ax.axhline(ref["median"], color=GREY, lw=1)
        if r.half_time_weeks is not None:
            tw = np.linspace(r.start_day / 7.0, end_wk, 300)
            ax.plot(tw, _curve(tw - r.start_day / 7.0, r.asymptote, r.start_level - r.asymptote, r.half_time_weeks),
                    color=INK, lw=2, label="her recovery curve")
        fl = nights.index[nights["flag"]] if len(nights) else []
        fl = [d for d in fl if sig in str(nights.loc[d, "signals_flagged"])]
        if len(fl):
            ax.scatter((pd.DatetimeIndex(fl) - birth).days / 7.0, s.reindex(fl), marker="v", s=28,
                       color=ORANGE, edgecolor=INK, linewidth=0.5, zorder=5, label="night that stands out")
        ax.axvline(0, color=INK2, lw=0.8)
        ttl = f"{r.label} ({r.unit})"
        if any("no gap to recover" in n for n in r.notes):
            ttl += "   no gap to recover: she started within or better than her normal"
        elif r.half_time_weeks is not None and r.half_time_weeks >= 52:
            ttl += "   half-time over a year: no clear return yet"
        elif r.half_time_weeks is not None:
            ci = r.half_time_ci or [None, None]
            ttl += (f"   recovery index {fmt(r.score_pct, 0)}{'%' if r.score_pct is not None else ''}   half-time {fmt(r.half_time_weeks)} wk "
                    f"[{fmt(ci[0])}-{fmt(ci[1])}]")
        elif r.notes:
            ttl += "   not measured: " + r.notes[-1].split(";")[0].rstrip(".").lower()
        ax.set_title(ttl, loc="left", fontsize=10, color=INK)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=8, colors=INK2)
        ax.grid(axis="y", color="#e6e6e6", lw=0.6)
    axes[-1].set_xlabel("weeks from birth", fontsize=9, color=INK2)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=3, fontsize=7.5, frameon=False)
    fig.text(0.01, 0.995, headline(overall_index(results)), ha="left", va="top", fontsize=10, color=INK, weight="bold")
    if note:
        fig.text(0.01, 0.975, note, ha="left", va="top", fontsize=8, color=ORANGE, weight="bold")
    fig.tight_layout(rect=(0, 0.07, 1, 0.955 if note else 0.975))
    fig.savefig(path, dpi=160)
    plt.close(fig)


def overall_index(results):
    """Headline recovery index: the share of her total starting gap that she has closed.

    Per signal, the gap is her distance outside her usual range on the worse side, counted in
    units of her own usual variation (width of her usual range / 1.349), so that signals in
    different units can be added. The headline is 100 * (1 - sum of gaps now / sum of gaps at
    the start), between 0 and 100. A signal that never left her usual range adds nothing. A
    signal that started inside and is now outside on the worse side adds to the gap that is
    still open. Signals that could not be measured (no reference, or no usable start) are left
    out and listed. `signal` is the signal with the largest gap still open; `parts` keeps each
    signal's own index.
    """
    parts, left_out, g0, g1 = {}, [], {}, {}
    for k, r in results.items():
        ref = r.reference or {}
        lo, hi = ref.get("usual_low"), ref.get("usual_high")
        if not ref or r.position is None or lo is None or hi is None or r.current_level is None:
            left_out.append(r.label)
            continue
        w = 1.0 if r.worse == "higher" else -1.0
        edge = hi if w > 0 else lo
        scale = max((hi - lo) / 1.349, 1e-9)
        start = r.start_level if r.start_level is not None else edge
        g0[k] = max(w * (start - edge), 0.0) / scale
        g1[k] = max(w * (r.current_level - edge), 0.0) / scale
        if r.score_pct is not None:
            parts[k] = r.score_pct
        elif (r.position or "").startswith("outside"):
            parts[k] = 0.0
        else:
            parts[k] = 100.0
    if not parts:
        return {"value": None, "signal": None, "parts": {}, "left_out": left_out}
    t0, t1 = sum(g0.values()), sum(g1.values())
    if t0 <= 0:
        value = 100.0 if t1 <= 0 else 0.0
    else:
        value = float(min(max(100.0 * (1.0 - t1 / t0), 0.0), 100.0))
    k = max(g1, key=g1.get) if t1 > 0 else None
    return {"value": value, "signal": results[k].label if k else None, "parts": parts,
            "left_out": left_out, "gap_start": g0, "gap_now": g1}


def headline(ov):
    if ov["value"] is None:
        return "Recovery index: not measured (see notes)."
    n_ok, n_all = len(ov["parts"]), len(ov["parts"]) + len(ov["left_out"])
    if 2 * n_ok < n_all:
        return (f"Recovery index: not reported. Under these rules only {n_ok} of {n_all} signals has a usable "
                "normal and starting point (see notes).")
    t = f"Recovery index {ov['value']:.0f}%: share of her total gap closed."
    if ov.get("signal"):
        t += f" Largest gap left: {ov['signal'].lower()}."
    if ov["left_out"]:
        t = t.replace("%:", f"% on {len(ov['parts'])} of {len(ov['parts']) + len(ov['left_out'])} signals:", 1)
        t += " Not measured: " + ", ".join(ov["left_out"]).lower() + "."
    return t


def markdown(results, packs_text, birth, note=None):
    L = ["# Postpartum recovery report", "",
         f"Birth date: {pd.Timestamp(birth).date()}." + (f"  **{note}**" if note else ""),
         "", f"**{headline(overall_index(results))}**",
         "", "Research tool. It describes change against her own reference. It does not diagnose, "
         "screen for, or predict any condition.", "",
         "| Signal | Reference | Recovery index | Half-time (95% CI) | Where she is now | Stage (published cohorts) | Peers like her |",
         "|---|---|---|---|---|---|---|"]
    for r in results.values():
        ref = r.reference or {}
        ci = r.half_time_ci or [None, None]
        stage = (r.stage or {}).get("label", "n/a")
        if r.stage and r.stage.get("claim_id"):
            stage += f" ({r.stage['claim_id']})"
        peer = (r.peer_path or {}).get("label", "n/a")
        if any("no gap to recover" in n for n in r.notes):
            ht = "no gap to recover"
        elif r.half_time_weeks is None:
            ht = "not measured (see notes)"
        elif r.half_time_weeks >= 52:
            ht = "over a year (no clear return yet)"
        else:
            ht = f"{fmt(r.half_time_weeks)} wk ({fmt(ci[0])}-{fmt(ci[1])})"
        L.append(f"| {r.label} | {fmt(ref.get('median'))} {r.unit}, {ref.get('kind', 'none')} | {fmt(r.score_pct, 0) + ('%' if r.score_pct is not None else '')} | "
                 f"{ht} | {r.position or 'n/a'}, week "
                 f"{fmt(r.current_week, 0)} | {stage} | {peer} |")
    L += ["", "## Notes"]
    for r in results.values():
        for n in r.notes:
            L.append(f"- **{r.label}:** {n}")
        if r.model and r.model.startswith("settles"):
            L.append(f"- **{r.label}:** her curve settles at {fmt(r.asymptote)} {r.unit}, not at her reference "
                     f"{fmt((r.reference or {}).get('median'))} {r.unit}.")
    L += ["", "## Nights that stand out", ""]
    L += [f"- {t}" for t in packs_text] or ["- none"]
    stage_refs = {r.stage["claim_id"]: r.stage for r in results.values() if r.stage and r.stage.get("claim_id")}
    if stage_refs:
        L += ["", "## Sources for stage", ""]
        for cid, st in stage_refs.items():
            L.append(f"- {cid}: {st['claim']} {st['citation']} https://doi.org/{st['doi']}")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True)
    ap.add_argument("--birth", required=True)
    ap.add_argument("--pregnancy-start", default=None)
    ap.add_argument("--profile", default=None, help="JSON with age, bmi, exercise_days, work_from_home, first_birth")
    ap.add_argument("--peers", default=None, help="peer cohort CSV (see peers.py)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--claude", action="store_true", help="explain flagged nights with Claude (needs API access)")
    ap.add_argument("--min-reference-months", type=float, default=6,
                    help="months of pre-pregnancy record required for her own normal (default 6; lower only to demonstrate)")
    ap.add_argument("--start-search-weeks", type=float, default=4,
                    help="weeks after birth searched for her starting point (default 4)")
    ap.add_argument("--as-of", default=None, help="use only nights up to this date (read-out during the year)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df = load_csv(a.input)
    if a.as_of:
        df = df[df.index <= pd.Timestamp(a.as_of)]
    profile = json.loads(Path(a.profile).read_text()) if a.profile else None
    peers = PeerCohort.from_csv(a.peers) if a.peers else None
    params = dict(PARAMS)
    note = None
    if a.min_reference_months != 6 or a.start_search_weeks != 4:
        span = int(round(a.min_reference_months * 30.4))
        params.update(min_reference_span_days=span, min_reference_nights=int(0.6 * span) if a.min_reference_months != 6 else PARAMS["min_reference_nights"],
                      start_search_days=int(round(a.start_search_weeks * 7)))
        note = (f"Relaxed rules: her normal needs {a.min_reference_months:g} months before pregnancy "
                f"(standard: 6); starting point searched to week {a.start_search_weeks:g} (standard: 4).")
    results, nights = analyze(df, a.birth, a.pregnancy_start, params=params, peers=peers, profile=profile)
    flagged = list(nights.index[nights["flag"]]) if len(nights) else []
    packs = [evidence_pack(d, nights, df, PARAMS["flag_k"]) for d in flagged]
    texts = None
    if a.claude and packs:
        try:
            texts = claude_texts(packs)
        except Exception as e:  # no key, no network: fall back, and say so
            print("Claude explanation unavailable, using deterministic summary:", type(e).__name__)
    texts = texts or [deterministic_text(p) for p in packs]
    plot(df, a.birth, results, nights, out / "report.png", note)
    (out / "report.md").write_text(markdown(results, texts, a.birth, note))
    (out / "results.json").write_text(json.dumps({k: v.to_dict() for k, v in results.items()} | {"recovery_index": overall_index(results)}, indent=1, default=str))
    pd.DataFrame([p | {"explanation": t} for p, t in zip(packs, texts)]).to_csv(out / "flagged_nights.csv", index=False)
    print(f"wrote {out}/report.png, report.md, results.json, flagged_nights.csv ({len(packs)} flagged nights)")


if __name__ == "__main__":
    main()
