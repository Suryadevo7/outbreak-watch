# outbreak-watch

A data pipeline that turns messy, delayed emergency-room (ER) feeds from many
hospitals into clean, privacy-safe daily counts, and flags unusual spikes in
illness early.

> **All data in this project is synthetic.** It is produced by a seeded
> generator (`src/generate.py`). No real patients, hospitals or outbreaks are
> involved.

## The problem

Health departments often detect outbreaks late. ER visit data arrives from
many hospitals in different formats, with duplicates, missing fields and
records that show up days after the visit. Before anyone can look for a
spike, the data has to be cleaned, de-duplicated and stripped of patient
identifiers. outbreak-watch automates that path and runs a simple statistical
detector on the result, then scores the detector against outbreaks with known
start dates.

## Architecture

```mermaid
flowchart LR
    G["src/generate.py<br/>seeded synthetic feeds<br/>8 hospitals, 3 formats"] --> L[("data/landing<br/>.csv / .psv / .jsonl")]
    G --> GT[("ground_truth.csv<br/>3 injected outbreaks")]

    subgraph intake
        I["src/intake.py"] --> P[("Parquet<br/>ingest_date=YYYY-MM-DD/")]
        P --> R["intake.er_visits_raw<br/>(view, values as received)"]
    end
    L --> I

    subgraph triage ["triage (dbt)"]
        V["visits_validated<br/>standardize + validate + dedupe"]
        V --> C["visits_clean<br/>hashed patient_key, zip3, age_group"]
        V --> Q["quarantine<br/>raw row + reason"]
    end
    R --> V

    subgraph ward ["ward (dbt + Python)"]
        D["visits_deidentified"] --> DC["daily_counts<br/>region x category"]
        DC --> B["baseline<br/>7-day & 28-day rolling"]
        B --> A["alerts<br/>src/detect.py"]
        A --> E["detection_report<br/>detection_outbreaks<br/>src/evaluate.py"]
    end
    C --> D
    GT --> E
    E --> S["Streamlit dashboard"]
    A --> S
    DC --> S
```

| Layer | What lives there | Built by |
|---|---|---|
| **intake** | Raw Parquet partitioned by `ingest_date`, values exactly as received (all strings) plus lineage columns | `src/intake.py`, view `intake.er_visits_raw` |
| **triage** | `visits_validated` (every intake row + `validation_reason`), `visits_clean`, `quarantine` | dbt |
| **ward** | `visits_deidentified`, `daily_counts`, `baseline`, `alerts`, `ground_truth`, `detection_outbreaks`, `detection_report` | dbt + `src/detect.py` + `src/evaluate.py` |

Everything is stored in one DuckDB file, `data/outbreak.duckdb`.

## Quick start

```bash
make all        # setup + generate + run + test
make dashboard  # http://localhost:8501
```

| Target | What it does |
|---|---|
| `make setup` | create `.venv`, install pinned `requirements.txt` |
| `make generate` | write synthetic feeds and `ground_truth.csv` to `data/` (`SEED=42` by default) |
| `make run` | intake, then `dbt build` (triage + ward models and dbt tests), then detection, then evaluation |
| `make test` | `dbt test` and `pytest` (pytest builds its own copy of the pipeline in a temp directory) |
| `make dashboard` | Streamlit app |
| `make all` | `setup generate run test` |

Requires Python 3.11+ (developed on 3.13).

## What the generator produces

One year (2024-12-01 to 2025-11-30) of ER visits for 8 hospitals in 5
regions. Fields: visit_id, patient_id, hospital, zip, age, visit_date and a
chief-complaint category (respiratory, gastrointestinal, fever, injury,
other).

- **Seasonality.** Respiratory visits peak in mid-January. Injuries are
  higher in summer and at weekends. Overall volume is higher on Mondays.
- **Noise.** Each hospital-day gets a gamma multiplier (overdispersion) and
  counts are Poisson.
- **Three reporting formats:**

  | Format | Hospitals | File | Example row |
  |---|---|---|---|
  | a | H01, H03, H06 | CSV `,` | `H01-V0003348,MRN01000333,H01,10146,54,2025-01-05,respiratory` |
  | b | H02, H05, H08 | CSV `\|` | `H02-V0003233\|02009518\|HOSP-02\|10052-1349\|22\|01/11/2025\|INJ` |
  | c | H04, H07 | JSON lines | `{"VisitID": "H07-V0002402", ..., "PatientAge": "54 yrs", "VisitDate": "06-Jan-2025", "Complaint": "Other"}` |

- **Bad data.** The generator injects the following and records the counts
  in `data/generation_manifest.json`:

  ```json
  "true_visits": 215580, "late_arrival": 10707, "missing_date": 2084,
  "bad_date": 423, "invalid_age": 665, "unknown_complaint": 641,
  "missing_patient_id": 432, "exact_duplicate": 3218, "resubmission": 2086,
  "rows_written": 220884, "landing_files": 2983, "seed": 42
  ```

- **Three injected outbreaks** with known dates (`data/ground_truth.csv`):

  | outbreak_id | region | category | start | peak | end | peak extra cases/day |
  |---|---|---|---|---|---|---|
  | OB1 | region_4 | respiratory | 2025-01-14 | 2025-01-20 | 2025-01-29 | 60 |
  | OB2 | region_2 | gastrointestinal | 2025-06-09 | 2025-06-14 | 2025-06-20 | 30 |
  | OB3 | region_5 | fever | 2025-09-08 | 2025-09-14 | 2025-09-21 | 22 |

The year starts in December so the January outbreak has a full 28-day
baseline before it.

## triage: cleaning and quarantine

`visits_validated` maps the three formats onto one schema:

- hospital aliases and complaint codes are standardized through dbt seeds
- the date format is chosen per source
- `"54 yrs"` becomes 54
- ZIP+4 is cut to 5 digits

Each row is then checked in order and gets the first failing reason, or none:

`missing_visit_id`, `missing_visit_date`, `unparseable_visit_date`,
`visit_date_after_ingest`, `visit_date_out_of_period`, `unknown_hospital`,
`missing_patient_id`, `unknown_complaint`, `invalid_age`, `invalid_zip`

Among valid rows, the first received copy of each `visit_id` is kept. Later
copies are quarantined as `duplicate_exact` (same ingest date) or
`duplicate_resubmitted` (a later feed).

Every intake row lands in exactly one of `triage.visits_clean` or
`triage.quarantine`. A dbt test and a pytest test both check this. Output
from the real run:

```
┌────────┬────────┬────────────┐
│ intake │ clean  │ quarantine │
├────────┼────────┼────────────┤
│ 220884 │ 211360 │       9524 │
└────────┴────────┴────────────┘
┌────────────────────────┬───────┐
│         reason         │   n   │
├────────────────────────┼───────┤
│ duplicate_exact        │  3151 │
│ missing_visit_date     │  2146 │
│ duplicate_resubmitted  │  2038 │
│ invalid_age            │   676 │
│ unknown_complaint      │   635 │
│ missing_patient_id     │   443 │
│ unparseable_visit_date │   435 │
└────────────────────────┴───────┘
```

Quarantine counts differ slightly from the injected counts for two reasons:

- A duplicated copy of an already-bad row is quarantined for the original
  fault, not as a duplicate.
- A row with several faults is labelled with only its first reason.

Late-arriving records (10,707 visits ingested 2 to 10 days after the visit)
are kept, and their delay is recorded in `reporting_delay_days`.

## Privacy

Applied in `triage.visits_clean` before anything reaches ward:

| Raw field | Leaves triage as |
|---|---|
| patient_id | `patient_key` = SHA-256(salt \| patient_id); salt from `OUTBREAK_SALT` |
| zip (5 or 9 digits) | `zip3` (first 3 digits) |
| age | `age_group`: 00-04, 05-17, 18-44, 45-64, 65+ |
| visit_id, intake_row_id | dropped (not carried into ward) |

Tests check that no direct identifiers reach ward:

- The dbt test `assert_no_direct_identifiers_in_ward` checks column names.
- `tests/test_privacy.py` checks values too. It scans every text column of
  every ward table for any raw patient ID from intake and for any 5-digit
  ZIP. To confirm the value scans work, a `ward.leaky` table with renamed
  columns was planted in a copy of the database. The value scans failed on
  it, as they should.

## Detection

`src/detect.py` reads `ward.baseline` and writes `ward.alerts`.

- A day **exceeds** when `count > mean_28d + 3 × max(sd_28d, 1)`. The 28 days
  used are the ones *before* that day, and a day is only judged once it has
  28 days of history.
- An **alert** is raised when a day exceeds and the previous day also
  exceeded (2 days in a row).
- Back-to-back alert days in one region and category form one **episode**.

## Evaluation

`src/evaluate.py` compares alert episodes with `ground_truth.csv`. An episode
is a true positive when its first alert day falls inside an outbreak window
(start to end) for the same region and category. Any other episode is a false
alarm.

- `days_to_detect` = first alert − outbreak start
- `lead_time_days` = outbreak peak − first alert (positive means the alert came before the peak)

## Detection results (seed 42, real run)

`ward.alerts`:

```
          alert_id episode_id alert_date   region         category  visit_count  avg_28d  std_28d  threshold  z_score  exceed_streak
AL-4-resp-20250119      EP001 2025-01-19 region_4      respiratory           98    53.79    12.63      91.67     3.50              2
AL-2-inju-20250511      EP002 2025-05-11 region_2           injury           58    30.54     7.26      52.31     3.78              2
AL-2-gast-20250612      EP003 2025-06-12 region_2 gastrointestinal           35    14.82     4.30      27.71     4.70              2
AL-5-feve-20250915      EP004 2025-09-15 region_5            fever           34    10.61     6.03      28.71     3.88              2
```

`ward.detection_outbreaks`:

```
outbreak_id   region         category start_date  peak_date   end_date  detected first_alert_date  days_to_detect  lead_time_days  alert_days
        OB1 region_4      respiratory 2025-01-14 2025-01-20 2025-01-29      True       2025-01-19               5               1           1
        OB2 region_2 gastrointestinal 2025-06-09 2025-06-14 2025-06-20      True       2025-06-12               3               2           1
        OB3 region_5            fever 2025-09-08 2025-09-14 2025-09-21      True       2025-09-15               7              -1           1
```

`ward.detection_report`:

| metric | value |
|---|---|
| evaluated period | 2024-12-29 to 2025-11-30 (11.07 months) |
| outbreaks detected | 3 of 3 (**recall 1.00**) |
| alert episodes | 4 (3 true, 1 false) |
| **precision** | **0.75** |
| **false alarms per month** | **0.09** |
| mean days to detect | 5.0 days after outbreak start |
| **mean lead time** | **+0.67 days** before peak (+1, +2, −1) |

How to read this:

- All three outbreaks were flagged. Two (OB1, OB2) were flagged 1 to 2 days
  before their peak.
- The fever outbreak in region 5 (OB3) was flagged one day *after* its peak.
  It sits on a single small hospital, and its first days inflated the 28-day
  standard deviation before the rule fired.
- The one false alarm is a Sunday injury surge in region 2 (2025-05-11).
- The full `make all` from a fresh clone finished in about 55 seconds:
  38 dbt nodes passed during `dbt build`, 28 dbt tests passed, and
  23 pytest tests passed.

## Dashboard

`make dashboard` shows:

- the metric tiles from `ward.detection_report`
- a trend chart per region for the chosen complaint category, with the
  alert threshold, alert markers (red triangles) and the injected outbreak
  windows (grey bands)
- the alerts table, the per-outbreak detection table, the summary, and the
  data-quality breakdown

![dashboard](docs/img/dashboard.png)

*Screenshot of the real dashboard on the seed-42 run, captured with headless
Chromium. Region 4 shows the January respiratory outbreak with its alert.*

## Tests

| Where | Test |
|---|---|
| dbt | unique/not_null keys, accepted values for categories, age groups and quarantine reasons, hospital relationship to the seed, 3-digit ZIP, unique `(date, region, category)` grid, `daily_counts` total = de-identified visits, **intake = triage + quarantine** (each row exactly once), **no identifier columns in ward** |
| `tests/test_generator.py` | same seed gives byte-identical files; different seed gives different files; 3 outbreaks; 3 file formats |
| `tests/test_reconciliation.py` | intake = clean + quarantine, every row lands exactly once, every quarantined row has a reason, each injected problem type is caught, late arrivals are kept |
| `tests/test_privacy.py` | no identifier columns; no raw patient-ID values and no 5-digit ZIPs anywhere in ward; patient_key is SHA-256 hex; ZIP3 and age-group domains |
| `tests/test_detection.py` | a 1-day spike does not alert; a 2-day spike alerts on day 2; no alerts without history; **all 3 injected outbreaks are detected inside their windows** |

## Project layout

```
src/            config.py, generate.py, intake.py, detect.py, evaluate.py
dbt/            dbt-duckdb project: models/{intake,triage,ward}, seeds, macros, tests
dashboard/      app.py (Streamlit)
tests/          pytest suite
docs/img/       dashboard screenshot
data/           generated at runtime (git-ignored)
```

## Limitations

- **Synthetic data.** Real ER data has more complex seasonality, holidays,
  reporting outages, coding drift and free-text complaints that need NLP
  classification. Results here say nothing about performance on real data.
- **Three outbreaks is a tiny sample.** Recall of 1.00 and precision of 0.75
  have very wide uncertainty. One more false alarm would move precision to
  0.60.
- **The baseline absorbs the outbreak.** The 28-day window includes the
  outbreak's own early days, so the standard deviation grows quickly. Each
  outbreak produced only one alert day, and the slower fever outbreak was
  caught after its peak. A guard band (excluding the last few days from the
  baseline) or methods like EARS C2/C3, CUSUM or a seasonal regression would
  probably do better.
- **No day-of-week adjustment.** The one false alarm is a weekend injury
  surge. A weekday-aware baseline would reduce this.
- **The evaluation is retrospective.** Detection runs on the final, complete
  data. In real time, the most recent days are under-counted because about
  5% of records arrive 2 to 10 days late. That would delay or suppress
  alerts. The pipeline records `reporting_delay_days` but does not yet
  simulate as-of snapshots or nowcasting.
- **Privacy is pseudonymisation, not anonymisation.**
  - A salted hash can be reversed by anyone who has the salt and the ID space.
  - ZIP3 areas with small populations should be suppressed (HIPAA Safe Harbor
    uses `000` for areas under 20,000 people).
  - Small cell counts in `daily_counts` are not suppressed.
  - `triage.quarantine` and `triage.visits_validated` hold raw values by
    design, so access to them needs restricting.
- **Intake is a full rebuild.** Every run re-reads all landing files rather
  than appending new ingest dates incrementally.
- **DuckDB allows a single writer.** Close the dashboard before `make run`.

## License

MIT, see [LICENSE](LICENSE).
