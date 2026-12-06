# Open Stanford pregnancy dataset: how sleep behaves night to night and across pregnancy

**Data.** Ravindra et al., Zenodo record 7689724 (CC BY 4.0), file `Ravindra_s2sGAclock_raw_public.zip`.
It holds 2,721 wrist-activity recordings (MotionWare, 1-minute counts) from 1,273 women, made between
2017 and 2020 at weeks 3-38 of pregnancy. There are no recordings from before pregnancy or after
birth, and no heart rate.

**Method.** `parse_mtn.py` scores each minute as sleep or wake with an Actiware-style weighting. A minute
counts as wake if its weighted count is above 10. The main sleep is the longest sleep block in each
noon-to-noon window, after merging wake gaps of 15 minutes or less. A night is kept only if the watch
was clearly worn the afternoon before and the afternoon after. This gives 31,284 nights from 1,124
women (median 6.1 h asleep). `analyse.py` and `figure_real.py` produce the numbers and the figure.

**Results**

| | Result |
|---|---|
| Night-to-night swing in sleep (SD within a recording, 1,633 recordings with 7+ nights) | median 78 min (middle half 62-96) |
| Consecutive nights (25,361 pairs) | r = -0.11: a short night tends to be followed by a longer one |
| Change across pregnancy, within each woman (722 women with recordings in 2+ trimesters) | second vs first trimester -0.2 min (95% CI -2.9 to 2.5); third vs first -20.0 min (-23.0 to -16.9) |

**Robustness.** Changing the wake threshold (5, 10 or 20) and the gap length (15 or 30 minutes)
moves the median sleep time (5.4-6.9 h). The swing (71-80 min), the correlation (-0.10 to -0.11)
and the third-trimester drop (-16 to -22 min) barely move.

**What it means for the tool.** A single night says little. The tool therefore compares weeks, fits
nightly values with a robust curve, and needs months of nights to define her normal.

Re-run: `python parse_mtn.py <unzipped folder> stanford`, then `python analyse.py` and
`python figure_real.py`.
