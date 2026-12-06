# All of Us, step by step: from a new workspace to the one file you bring back

**What you get at the end.** One summary file, `aou_aggregates.csv`. It shows how quickly
resting heart rate and sleep recover after birth, measured against each woman's own
6-month pre-pregnancy record. That file is the only thing that leaves the Workbench.

**Rules (All of Us Data and Statistics Dissemination Policy).**
- Participant-level data stays in the Workbench. Do not paste it, screenshot it, or give it
  to Claude or any other outside AI service. That covers the births table, the nightly
  data and the `table` the script returns.
- In the aggregates file, every participant count is at least 20 and is rounded down to a
  multiple of 20, so no smaller count can be worked out by subtraction. Rates whose cells
  would fall under 20 are suppressed. No minimum, maximum or single-person value is written.
- You review the file before exporting it. You are accountable for what leaves.

The Workbench moved to **Researcher Workbench 2.0** (built on Verily) in 2026, and some
button names below may differ slightly on your screen. The steps follow the All of Us
support article "Creating a Workspace".

---

## Part 1. Access (one time)

1. **Register** at researchallofus.org with an institution that has a Data Use and
   Registration Agreement. Sign in with your `@researchallofus.org` account.
2. **Finish the Controlled Tier training** in your profile. You need the Controlled Tier,
   because minute-level Fitbit heart rate and the full health-record dates are there.
   Registered Tier training comes first.
3. Wait until your profile shows **Controlled Tier access**.

## Part 2. Create the workspace

4. On the Researcher Workbench 2.0 landing page, click **+ New Workspace** (also under the
   **Workspaces** tab).
5. **Details:** give it a name, such as "Postpartum recovery from wearables". Under
   **Billing (pod)**, keep the default All of Us initial-credits pod (`user-pod-<you>-…`).
   The pod cannot be changed later.
6. **Policies:** leave "No, don't apply policy". The data policy is applied automatically
   in step 9.
7. **Region:** us-central1 (Iowa).
8. **Description:** this text is public in the Research Project Directory. A suggestion:
   "Measure how resting heart rate and sleep return to each woman's own pre-pregnancy
   level after birth, using Fitbit data. Research only; no clinical use." Then click
   **Create workspace**. This takes a few minutes.
9. **Add the data:** open the **Resources** tab, click **Data from catalog**, and choose
   **All of Us Controlled Tier**. Pick the newest CDR version (v9 at the time of the first run), answer the
   **Researcher Use Statement**, accept the policies, save the collection in your
   workspace folder, and click **Add to your workspace**.
10. Open the data collection's details and **copy its BigQuery dataset name**, which looks
    like `project-id.dataset_name`. This is your `CDR` below.

## Part 3. Start Jupyter and load the code

11. In the workspace, create an app or environment of type **JupyterLab** (Python). The
    default size (4 CPUs, 15 GB) is enough for a few hundred births. Open it.
12. Upload `ppresilience_mvp.zip` with the JupyterLab file browser (the upload arrow),
    open a **Terminal** and run:
    ```
    unzip ppresilience_mvp.zip
    pip install -r ppresilience/requirements.txt
    ```
13. Open `ppresilience/notebooks/02_all_of_us_workbench.ipynb`. In the first cell, set
    `CDR = "project-id.dataset_name"` from step 10.

## Part 4. Check the table names (5 minutes)

14. In the **Data Dictionary** for your CDR, confirm these Fitbit tables and columns. The
    minute-level heart-rate table is `heart_rate_intraday` in CDR v9 (C2025Q4R6, the version used
    for the first run) and `heart_rate_minute_level` in v8; set `HR_TABLE` at the top of
    `scripts/aou_pipeline.py`. If another name differs, edit the matching function.

    | function | table | columns used |
    |---|---|---|
    | `sql_sleep` | `sleep_daily_summary` | `person_id`, `sleep_date`, `is_main_sleep`, `minute_asleep` |
    | `sql_rhr` | `HR_TABLE` (v9: `heart_rate_intraday`) | `person_id`, `datetime`, `heart_rate_value` |
    | `sql_steps` | `activity_summary` | `person_id`, `date`, `steps` |
    | `sql_profile` | `person`, `measurement` | `year_of_birth`; BMI concept 3038553 |

## Part 5. Build the births table

The script needs `births.csv` with `person_id`, `birth_date` and `pregnancy_start`, and
optionally `first_birth` and `employed`. There are two ways to build it.

- **A. Pregnancy episodes (better).** Smith, Wang and Keefe-Oates (JAMIA 2024,
  doi:10.1093/jamia/ocae195) built 18,970 pregnancy episodes in All of Us. Look in
  **Featured Workspaces** for a pregnancy-episode workspace, or ask the support desk for the
  code. Keep live births that have an outcome date and gestational age, and set
  `pregnancy_start = outcome date - gestational age`.
- **B. Delivery codes (used for the first run).** No concept lookup needed:
  ```python
  from aou_pipeline import sql_delivery_dates_source, births_from_delivery_dates
  from google.cloud import bigquery
  q = lambda s: bigquery.Client().query(s).to_dataframe()
  births = births_from_delivery_dates(q(sql_delivery_dates_source(CDR)))
  births.to_csv("births.csv", index=False)
  ```
  Codes: ICD-10-CM O80-O82 and Z37, ICD-9-CM 650 and V27, CPT 59400-59622. CPT 59425/59426
  (antepartum care only) and 59430 (postpartum care only) are excluded by default, because they
  can date a birth weeks early or late; the first run included them
  (`sql_delivery_dates_source(CDR, exclude_care_only=False)` reproduces it).
- **C. Your own concept list.** In the **Cohort Builder**, search "delivery",
  "livebirth" and "cesarean", and note the standard concept ids of the delivery codes.
  Then run:
  ```python
  from aou_pipeline import sql_delivery_dates, births_from_delivery_dates
  from google.cloud import bigquery
  q = lambda s: bigquery.Client().query(s).to_dataframe()
  births = births_from_delivery_dates(q(sql_delivery_dates(CDR, [<your concept ids>])))
  births.to_csv("births.csv", index=False)
  ```
  Records less than 180 days apart are merged into one birth. Pregnancy start is assumed
  to be 280 days before birth, and this is flagged. Keep only people with Fitbit data, as
  the query does.

## Part 6. Run

15. Run the notebook, or in a cell:
    ```python
    import sys; sys.path.insert(0, "ppresilience/scripts")
    from aou_pipeline import run
    agg, table = run("births.csv", cdr=CDR)
    agg
    ```
    The analysis takes well under a second per birth. The minute-level
    heart-rate query is the slowest part, and BigQuery costs come out of your initial
    credits.
16. The last notebook cell checks that every count is "<20 (suppressed)" or a multiple of 20.

## Part 7. Review and bring back

17. Open `aou_aggregates.csv` and read it by eye. It should contain only counts, medians,
    quartiles and percentages.
18. Download **only that file** with the file browser, then send it to Claude in the project.
    Leave `births.csv` and everything else inside the workspace.

## Re-run with minutes awake and steps (December 2026)

The script now also analyses minutes awake (`sleep_daily_summary.minute_awake`) and daily
steps (`activity_summary.steps`; days under 100 steps count as not worn). Who is analysed is
still decided on heart rate and sleep, so the counts match the first run's rules. The births
table now leaves out the care-only CPT codes 59425, 59426 and 59430.

1. Upload two files from the new package into the same folders of your existing copy,
   replacing the old ones: `ppresilience/scripts/aou_pipeline.py` and
   `ppresilience/ppresilience/core.py`.
2. Restart the kernel (Kernel > Restart Kernel), so Python loads the new files.
3. Rebuild the births table:
   ```python
   import sys; sys.path[:0] = ["ppresilience", "ppresilience/scripts"]
   CDR = "your-project.your_dataset"   # the same value as in your first run
   from aou_pipeline import sql_delivery_dates_source, births_from_delivery_dates, run
   from google.cloud import bigquery
   q = lambda s: bigquery.Client().query(s).to_dataframe()
   births = births_from_delivery_dates(q(sql_delivery_dates_source(CDR, exclude_care_only=True)))
   births.to_csv("births.csv", index=False)
   ```
4. Run, and check the suppression:
   ```python
   agg, table = run("births.csv", cdr=CDR)
   import pandas as pd
   n = pd.to_numeric(agg["n"], errors="coerce")
   own = n[~agg.measure.str.contains("published")].dropna()
   assert (own >= 20).all() and (own % 20 == 0).all()
   agg
   ```
   It takes about twice as long as the first run (four signals instead of two).
5. Read `aou_aggregates.csv` by eye, download only that file, and send it back. Leave
   `births.csv` and `table` in the workspace.

## What the file answers

| code | measure | question answered |
|---|---|---|
| counts | births in table; with 12 weeks of postpartum Fitbit; with 6 months pre-pregnancy; analysed | How many women the own-reference method covers |
| B | half-time (weeks); "settles at a new level" rate; distance from own reference at weeks 12 and 26 | The real recovery shape |
| C | half-time change when 20% of weeks are dropped | Is the fit stable with real gaps? |
| D | change from own reference in weeks 0-12, next to the Apple Women's Health Study range (claims C01, C03) | Do we reproduce the published cohort? |
| E | share still outside her own range while the rolling average says "normal" | The hidden-gap claim, on real data |
| F | matched-peer reference error vs provisional reference, with her own data hidden | Does the peer fallback work? |

All of Us Fitbit data has no HRV, so only resting heart rate and sleep are tested.
