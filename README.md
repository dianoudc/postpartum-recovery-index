# ppresilience: measuring recovery after birth against a woman's own normal

A research tool. It takes a woman's nightly wearable data (resting heart rate, total sleep, minutes
awake after sleep onset, daily steps, and HRV where the device records it nightly) and her birth date, and reports how far and how fast she returns to
**her own normal from before pregnancy**. Wearables today use a rolling average of the last few weeks
instead.

The tool describes change. It does not diagnose, screen for, or predict any condition.

Women's Health Research Acceleration Challenge, December 2026. The writeup is
`Postpartum_Resilience_Writeup.docx`.

---

## What it does, per signal

1. **Her normal.** The 10th to 90th percentile of her own nights in the 6 to 12 months before
   pregnancy, with at least 6 months required. Inside it, her **usual range** is the middle half of
   those nights (25th to 75th percentile).
   - If she has less, the tool uses **matched peers**: the 25 women in the same dataset who do have
     6 months and who most resemble her. Similarity is judged on age, body mass index, daily steps
     before pregnancy and whether it is her first birth, plus exercise and working from home where
     recorded.
   - If no peers are available either, it falls back to the end of her own record, labelled
     provisional.
2. **Her recovery curve and half-time.** A robust return-to-normal curve fitted to her nightly values
   after birth. The half-time is the number of weeks to close half the gap, with a 95% range.
3. **Her recovery index and position.** Per signal, the share of the gap she has closed (0% at the
   start, 100% once back inside her usual range), and whether she is now inside that range. The
   report opens with one headline index: the share of her total starting gap, across all measured
   signals, that she has closed. Each gap is counted in units of her own usual variation, and a
   signal that never left her usual range adds nothing (`overall_index` in `report.py`). The usual range is used here because a few very bad nights before pregnancy can
   stretch the 10th to 90th percentile range until almost any night counts as normal.
4. **Her stage.** Her change compared with published groups at the same week after birth (24 facts
   from 12 papers, in `literature/`).
5. **Nights that stand out.** Nights that stand out from her own curve. Each comes with an evidence
   pack and, with `--claude`, a plain explanation that never names a medical condition.

When the data cannot support a number, the report leaves it out and says why. This happens when her
first weeks after birth are missing or her normal is too short.

---

## Install (Python 3.10+)

```bash
unzip ppresilience_mvp.zip && cd ppresilience
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .                    # core: numpy, scipy, pandas, matplotlib
pip install -e ".[notebooks]"       # optional: to open the walkthrough notebook
pip install -e ".[claude]"          # optional: Claude explanations of flagged nights
```

## Run it (about 10 seconds)

```bash
# Standard rules
python -m ppresilience.report --input examples/participant/participant_nights.csv \
    --birth 2025-10-16 --pregnancy-start 2025-01-09 --out out/standard

# Relaxed rules, to see the full output: a 2-month normal, starting point searched to week 8
python -m ppresilience.report --input examples/participant/participant_nights.csv \
    --birth 2025-10-16 --pregnancy-start 2025-01-09 --out out/relaxed \
    --min-reference-months 2 --start-search-weeks 8
```

Each run writes four files:
- `report.png`: one panel per signal.
- `report.md`: a table and notes.
- `results.json`: every number.
- `flagged_nights.csv`: nights that stand out, with their evidence.

Other options:
- `--as-of DATE`: read out at a date during the year.
- `--profile p.json --peers peers.csv`: matched peers.
- `--claude`: explanations. This needs `ANTHROPIC_API_KEY` and falls back to a plain summary
  without it.

## Example input

`examples/participant/participant_nights.csv` holds the postpartum participant's smart ring data,
shared with her consent, with no name. There are 553 nights recorded by her Oura ring (450) or Apple
Watch (103).

| date | rhr | sleep | device | waso | steps |
|---|---|---|---|---|---|
| 2024-11-02 | 50.0 | 441.5 | oura | 4.0 | 11312.0 |
| ... | | | | | |

Daily steps come from her phone and go back 12 months before pregnancy. Rows marked
`iphone_steps_only` are days with steps and no recorded night.

- **Required columns:** `date`, plus any of `rhr` (bpm), `sleep` (minutes asleep), `waso` (minutes
  awake after sleep onset), `steps` (steps per day) and `hrv` (ms).
- **Optional column:** `annotation` (for example "illness" or "wake-ups").
- **Other export names:** Oura and Fitbit field names are also recognised (`ppresilience/io.py`).
- **Monthly HRV:** her Oura monthly HRV averages are in `participant_hrv_monthly.csv`.

**Her time ranges**
- Normal: November 2, 2024 to January 8, 2025 (66 nights).
- Pregnancy: January 9 to October 15, 2025.
- Birth: October 16, 2025.
- Recovery: through December 2, 2026.
- Her first 17 nights after birth were not recorded.

## Example output (already in the package)

| folder | rules | what the report says |
|---|---|---|
| `examples/participant/output_default/` | standard | **No half-time for her ring signals and no headline index.** Her ring's normal from before pregnancy is too short (2 months), and there are no usable nights in weeks 0-4. It uses the end of her record as a provisional normal and labels it. Daily steps (phone, 12-month normal) are the only signal measured: half-time 34.5 weeks (15.0 to 141.8). |
| `examples/participant/output_two_month_normal/` | 2-month normal, start searched to week 8 (noted on every output) | **Heart rate:** no gap to recover; she started at about 50 bpm against a normal of 54 and drifted back toward 54. **Total sleep:** inside her usual range throughout, with no clear return to her median within the year. **Minutes awake:** 81 min at week 5 against 12 before pregnancy; half-time 6.1 weeks (95% range 2.4 to 13.6); 84% of the gap closed; her curve settles at 33.5 min, still outside her usual range (8.6 to 25.6) at week 52. **Daily steps:** 9,974 a day before pregnancy, about 5,000 at the start, half-time 34.5 weeks (17.6 to 121.5), back inside her usual range at week 52. **Recovery index:** 85% (share of her total gap closed). **Flags:** 2 nights stand out. |

## Inspect it

- **`notebooks/01_walkthrough.ipynb`** (and `.html` to read without Python) walks through the
  input, both runs, how to read the figure, her monthly HRV, and the literature checks.
  - To open it: `jupyter notebook notebooks/01_walkthrough.ipynb`.
- **`literature/`** holds `claims.json` (24 facts with verbatim passages), `sources.json`
  (12 papers) and `claims_review.csv`.
  - To re-run the checks: `python -c "from ppresilience.literature import run_checks; print(run_checks())"`.
    All 24 quotes are found verbatim and all 24 sets of numbers match.

## Results on the three datasets (`validation/`)

| folder | dataset | what is there |
|---|---|---|
| `all_of_us/` | All of Us Research Program | The group summaries that left the Workbench (counts rounded down to multiples of 20, groups under 20 hidden), a figure, and a README with how births were defined |
| `stanford/` | Open Stanford pregnancy dataset (Zenodo 7689724, CC BY 4.0) | Scripts that turn the raw recordings into nightly sleep, the nightly table, results and a figure |
| `participant/` | The postpartum participant's smart ring data | Results and timeline figure |

## Running it on All of Us

All of Us data must stay inside the Researcher Workbench. Step-by-step instructions are in
`scripts/AOU_README.md`, the notebook is `notebooks/02_all_of_us_workbench.ipynb`, and the code is
`scripts/aou_pipeline.py`. Only group summaries of at least 20 people are written out for export.

## Package layout

```
ppresilience/   core.py (method), peers.py (matched peers), baseline.py (rolling average),
                literature.py (facts and checks), explain.py (flagged-night evidence and
                Claude explanations), report.py (command line), io.py (loading)
examples/       participant input and two example outputs
notebooks/      01_walkthrough (.ipynb, .html), 02_all_of_us_workbench
literature/     claims, sources, review
scripts/        aou_pipeline.py, AOU_README.md
validation/     all_of_us/, stanford/, participant/
```

## Privacy and responsibility

- All of Us participant data never left the Workbench, and Claude saw only code and group summaries.
- The participant consented to sharing her data, and her name is in no file.
- The tool describes; a researcher or clinician reads every result.

---

© 2026 Diane Derat-Carrière (Sepal Health) and Yujie Qiao, Team 18. Shared for evaluation in the Nucleate PNW x CDL Women's Health Research Acceleration Challenge. No license is granted for reuse.
