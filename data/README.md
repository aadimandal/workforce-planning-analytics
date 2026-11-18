# Data

Real partner data is **never** committed to this repository.

`sample/` holds a small synthetic dataset, generated with a fixed random seed,
that has the same column structure as the real exports but contains no real
records. It exists so a visitor can run the pipeline end to end:

```bash
python src/baseline_pipeline.py --data-dir data/sample --location-name "Site A" \
    --window-start 2026-08-03 --window-end 2026-08-16
```

| File | Grain | Key columns |
|---|---|---|
| `shifts_tasked_sample.csv` | one row per shift | site, staff id, task, date, start/end, duration, hourly rate, amount earned |
| `shifts_sample.csv` | one row per shift, no task column | as above, minus `Task` |
| `payroll_monthly_sample.csv` | one row per staff member per month | hourly, session and total amounts earned |
| `revenue_sample.csv` | one row per transaction | date, amount (negative = refund), product type |
| `attendance_sample.csv` | one row per registration | session date, attendance status, athlete id, staff id |

Numbers produced from this sample are meaningless. They demonstrate that the
pipeline runs and that its QA checks fire, nothing more.

## Canonical planning-data example

`session_detail_source.csv` is a synthetic joined session/registration extract.
Run the generic preparation step to turn it into canonical `demand.csv` and
`operating_calendar.csv` files:

```bash
python src/prepare_standardized_demand.py --input data/sample/session_detail_source.csv --config configs/sample_business.json --out prep_output
```

## Longer forecasting example

`synthetic_demand_16_weeks.csv` is a canonical, two-location demand file with
16 weeks of 30-minute open-hour observations. It is entirely generated from a
fixed seed and is suitable for demonstration backtests. Recreate it with:

```bash
python src/generate_synthetic_demand.py --out data/sample/synthetic_demand_16_weeks.csv
```
