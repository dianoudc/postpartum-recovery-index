# Changes from the participant's review, 5 December 2026

1. **New signal: minutes awake after sleep onset (`waso`).**
   - `ppresilience/core.py`: one line added to `SIGNALS`.
   - `ppresilience/io.py`: column names recognised (`waso`, `awake_after_onset_min`, `minutes_awake`,
     `minute_awake`, `awake_time`).
   - `examples/participant/participant_nights.csv`: new `waso` column for all 553 nights
     (Oura as measured; Apple Watch nights rescaled to Oura on the 55 nights worn with both, r = 0.73).
2. **Score and position now use her usual range (25th to 75th percentile)** instead of the 10th to 90th.
   - `core.py`: `Reference` gains `q25`, `q75`, `usual_low`, `usual_high`; the score and position block uses them.
   - Nights that stand out still use the 10-90 half-width, so `flag_k` and the tuned thresholds are untouched.
   - `report.py`: the figure draws both bands.
   - Position labels now say "usual range".
3. **Participant example rerun** (`output_default/`, `output_two_month_normal/`), README and
   `validation/participant/RESULTS.md` updated.

4. **Hidden-gap count for minutes awake** added to `validation/participant/RESULTS.md`, with its definition.

## Merged on 6 December 2026

- "Score" renamed **recovery index** in the code docs, report table and figure.
- New headline: `overall_index` in `report.py`. It is the share of her total starting gap, across
  all measured signals, that she has closed, each gap counted in units of her own usual variation
  (width of her usual range / 1.349). A signal that never left her usual range adds nothing; one that
  started inside but is now outside on the worse side adds to the gap still open; signals that could
  not be measured are left out and listed. (Changed 6 December from "the slowest signal sets it";
  on the participant both rules give 84%, because one signal carries the whole gap.) The headline is in report.md,
  at the top of report.png and under `recovery_index` in results.json.
- Both example outputs rerun; walkthrough notebook re-executed with the three signals.
- `validation/participant/RESULTS.md`: the hidden-gap count is now set against the same count on her
  own nights before pregnancy (a quarter of reference nights sit above the usual range by construction).

Still open:
- Daily steps: not in this package (no `steps` column in the nights file and no `steps` entry in
  `SIGNALS`).
- All of Us was not rerun. Its hidden-gap measure still uses the 10-90 range and has no minutes awake.
- `fig_participant_timeline.png` in `validation/participant/` is unchanged.

- 6 December: daily steps added to the participant file (iPhone, 2024-01-09 to 2026-12-02) and both participant reports rerun. Headline 85% under the relaxed rules. The headline now says how many signals it covers when some could not be measured.
- 6 December: when fewer than half of the signals have a usable normal and starting point, the headline is not reported (the per-signal table still is). Under the standard rules this is the participant's case: only steps qualify.
