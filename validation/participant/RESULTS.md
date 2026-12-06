# The postpartum participant's smart ring data

**Data.** One woman, shared with her consent. Nights recorded by her Oura ring (450) or Apple Watch (103,
rescaled to the Oura scale): `examples/participant/participant_nights.csv`. Oura's monthly HRV
averages are in `participant_hrv_monthly.csv`. Daily steps from her iPhone are in the same nights file (rows marked `iphone_steps_only` are days with steps and no night). Her name is not in any file.

**Time ranges.**
- Her normal: November 2, 2024 to January 8, 2025 (66 nights, about 2 months; the tool asks for 6).
- Pregnancy: January 9 to October 15, 2025.
- Birth: October 16, 2025.
- Recovery: through December 2, 2026. Her first 17 nights after birth were not recorded.

**Standard rules** (`examples/participant/output_default/`). The tool does not report a half-time
for any ring signal, and no headline index. There are no usable nights in the first 4 weeks after birth, and her normal from
before pregnancy is too short. Because of that it falls back to the end of her record as a
provisional normal, and says so. Daily steps, with 12 months of phone data before pregnancy, are
the only signal it measures under these rules.

**With a 2-month normal and the start searched to week 8** (`output_two_month_normal/`):
- **Heart rate:** she started within or better than her normal (about 50 bpm against 54), so there
  is no gap to recover. Her heart rate drifted back toward 54 over the year.
- **Total sleep:** inside her usual range throughout, with no clear return to her pre-pregnancy
  median within the year.
- **Minutes awake after sleep onset:** 81 min at week 5 against 12 min before pregnancy. Half-time
  6.1 weeks (95% range 2.4 to 13.6). She has closed 84% of the gap, and her curve settles at
  33.5 min (26.7 to 38.3), not at her reference. At week 52 she is at 34.6 min, outside her usual
  range (8.6 to 25.6 min).
- **Daily steps (added 6 December; iPhone step count, 12 months before pregnancy as her normal):**
  9,974 steps a day before pregnancy (usual range 6,829 to 12,906), about 5,000 at the start after
  birth, half-time 34.5 weeks (95% range 17.6 to 121.5), 8,557 at week 52, back inside her usual
  range (recovery index 100%). Steps come from her phone, not her ring, and are the only signal
  with a 12-month normal, so under the standard rules steps is the only signal the tool measures.
- **Sleep stages (not used by the tool):** deep sleep held steady (86 min a night before pregnancy,
  80 min in weeks 1-8 after birth) while time awake rose sixfold (12 to 77 min). REM moved a little
  more (109 to 98 min). On 55 nights worn with both devices, Oura and Apple Watch barely agree on
  deep sleep (r = 0.17) and agree moderately on REM (r = 0.54).
- **Weeks 3-12 against the Apple Women's Health Study:** her heart rate was 4 bpm below her normal
  (study: 3 below). Her sleep was 6.5 minutes a night shorter (study: 54 shorter). Her weeks 0-2
  are missing.
- **HRV (monthly):** 47 ms before pregnancy, a low of 31 ms in July 2025, 61 ms in the first month
  after birth, then back to 47 ms by about 13 months.

**Rolling average.** 0.8% of her recorded nights after birth were outside her own normal for sleep
while the rolling 28-night average called them normal. For heart rate it was 0%.

**Rolling average, minutes awake (added 5 December, counted separately from the line above).**
A night counts as hidden when it is outside her usual range on the worse side while it sits within
1 SD of the rolling 28-night average. Over her first year, 83% of 155 comparable nights were outside
her usual range for minutes awake (above 25.6 min), and 65% of nights were hidden. With the wider
10th to 90th percentile range (up to 104 min) the count is 0%, which is why the usual range matters.
By the same count, heart rate has 0% hidden nights and total sleep 6%. One participant, reference of
66 nights.

**Same count on her own nights before pregnancy (added at merge).** By construction a quarter of her
reference nights sit above her usual range, so the count is not zero even when nothing has changed:
27% of her 59 comparable reference nights were above it, and 15% were "hidden" by the rule above.
Week by week the contrast is cleaner: her weekly median of minutes awake was above her usual range in
91% of her first-year weeks after birth (42 of 46), against 9% of her weeks before pregnancy (1 of 11).
Note also that her reference SD for minutes awake is 73 min, stretched by a few very long wake
periods (up to 392 min), so "within 1 SD of the rolling average" excludes almost nothing.

**Recovery index (headline).** The report opens with one index: the share of her total starting gap, across all measured signals, that she has closed (each gap counted in units of her own usual variation). Here it is
85% with steps (84% without). Minutes awake carries most of the starting gap (4.4 units of her usual variation, 0.7 still open); steps add 0.4, now closed; heart rate and total sleep never left her usual range and add nothing.

Figure: `fig_participant_timeline.png`.
