# All of Us Research Program: group results

The team ran `scripts/aou_pipeline.py` inside the All of Us Researcher Workbench. The only output
that left the Workbench is `aou_aggregates_2026-12-05.csv`. In that file every count is rounded down to a multiple of 20 (so "20" means 20-39), and
groups under 20 are hidden, as the program requires. `fig_aou_vs_published.png` is drawn from that file.

**Births.** Built from delivery diagnosis and procedure codes (ICD-10-CM O80-O82 and Z37, ICD-9-CM 650
and V27, CPT 59400-59622). Records less than 180 days apart count as one birth. Pregnancy start was
set to the birth date minus 280 days, because gestational age was not available.

**Her normal.** Her own Fitbit nights in the 6 to 12 months before the estimated start of pregnancy,
with at least 6 months required. Recovery covers the first year after birth.

**Caveats**
- 20-39 women were analysed out of 560 births.
- The assumed pregnancy length can shift the reference window by weeks.
- The CPT range in this run included 59425, 59426 and 59430 (antepartum-only or postpartum-only
  care), which can date a birth early or late. The script now excludes them by default.
