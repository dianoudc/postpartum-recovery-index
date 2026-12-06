"""Literature claims extracted by Claude, the checks run on them, and the stage lookup.

claims.json  : structured claims, each with a verbatim supporting passage ("quote")
sources.json : the PubMed text each claim was extracted from (abstract or the cited
               full-text paragraph, with "[...]" marking omitted sentences)

Automated checks (run_checks):
  1. quote_found   - the quote occurs verbatim in the stored source text
  2. numbers_match - every number in the structured claim appears in the quote
                     (after unit conversion where the claim states source_values)
A human reviewer then confirms that the claim says what the passage says
(literature/claims_review.csv). Both results are reported.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

LIT_DIR = Path(__file__).resolve().parent.parent / "literature"

_IGNORE_NUMERIC_KEYS = {"stabilises_week", "n", "p"}


def load_claims(lit_dir: Path = LIT_DIR):
    claims = json.loads((lit_dir / "claims.json").read_text())
    sources = json.loads((lit_dir / "sources.json").read_text())
    return claims, sources


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKC", t)
    t = t.replace("−", "-").replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", t).strip()


def _numbers(t: str):
    return {float(x) for x in re.findall(r"\d+(?:\.\d+)?", _norm(t))}


def run_checks(lit_dir: Path = LIT_DIR):
    claims, sources = load_claims(lit_dir)
    rows = []
    for c in claims:
        src = sources[c["source"]]
        quote_found = _norm(c["quote"]) in _norm(src["text"])
        st = c.get("structured", {})
        if "source_values" in st:
            vals = [abs(v) for v in st["source_values"]]
        else:
            vals = [abs(v) for k, v in st.items()
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and k not in _IGNORE_NUMERIC_KEYS]
        qn = _numbers(c["quote"])
        missing = [v for v in vals if float(v) not in qn]
        rows.append({"id": c["id"], "source": c["source"], "pmid": src["pmid"], "doi": src["doi"],
                     "quote_found": quote_found, "numbers_checked": len(vals),
                     "numbers_missing": missing, "numbers_match": len(missing) == 0})
    return rows


# --------------------------------------------------------------------- stage
def _stage_claims():
    claims, sources = load_claims()
    return [c for c in claims if c.get("use") == "stage"], sources


def stage_for(signal: str, week: float, deviation: float, ref):
    """Place her current deviation from her reference against published cohort ranges.

    deviation = current level - her reference median, in the signal's unit.
    Returns a dict with the stage label and the claim(s) it rests on.
    """
    from .core import SIGNALS
    worse = SIGNALS[signal]["worse"]
    claims, sources = _stage_claims()
    hits = [c for c in claims if c["signal"] == signal and c["window_weeks"][0] <= week <= c["window_weeks"][1]]
    quant = [c for c in hits if "q1" in c["structured"]]
    if quant:
        c = quant[0]
        q1, q3, med = c["structured"]["q1"], c["structured"]["q3"], c["structured"]["median"]
        lo, hi = min(q1, q3), max(q1, q3)
        if lo <= deviation <= hi:
            label = "typical for this stage"
        elif (deviation > hi and worse == "higher") or (deviation < lo and worse == "lower"):
            label = "behind most women at this stage"
        else:
            label = "ahead of most women at this stage"
        return {"label": label, "expected_median": med, "expected_iqr": [lo, hi], "unit": c["structured"]["unit"],
                "her_deviation": float(deviation), "claim_id": c["id"], "claim": c["claim"],
                "citation": sources[c["source"]]["citation"], "doi": sources[c["source"]]["doi"],
                "caveat": "Cohort range from a different device and population; compares her change from her own "
                          "reference with the cohort's change from theirs."}
    direction = [c for c in hits if c["structured"].get("quantity") == "direction"]
    if direction:
        c = direction[0]
        exp_below = "below" in c["structured"].get("direction", "")
        consistent = (deviation <= 0) if exp_below else None
        label = ("consistent with the published direction" if consistent else
                 "not yet at the published direction") if consistent is not None else "direction only"
        return {"label": label, "expected_median": None, "expected_iqr": None, "unit": SIGNALS[signal]["unit"],
                "her_deviation": float(deviation), "claim_id": c["id"], "claim": c["claim"],
                "citation": sources[c["source"]]["citation"], "doi": sources[c["source"]]["doi"],
                "caveat": "Only the direction of change is published for this week."}
    return {"label": "no published range for this week", "expected_median": None, "expected_iqr": None,
            "unit": SIGNALS[signal]["unit"], "her_deviation": float(deviation), "claim_id": None,
            "claim": None, "citation": None, "doi": None,
            "caveat": "None of the extracted papers reports this signal at this postpartum week."}


if __name__ == "__main__":
    rows = run_checks()
    ok_q = sum(r["quote_found"] for r in rows)
    ok_n = sum(r["numbers_match"] for r in rows)
    print(f"{len(rows)} claims; quote found verbatim: {ok_q}/{len(rows)}; numbers match quote: {ok_n}/{len(rows)}")
    for r in rows:
        if not (r["quote_found"] and r["numbers_match"]):
            print("  FAIL", r)
