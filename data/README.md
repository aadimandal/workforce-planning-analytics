# Data

Real partner data is **never** committed to this repository.

`sample/` holds synthetic data with generic column names. The Coffee Shop
workbook contains 18 weeks of invented baskets at stores North and South.
Recreate its transaction rows with `python src/generate_coffee_demo.py`.
Run the historical staffing pipeline with the sample CSV files.

```bash
python src/baseline_pipeline.py --data-dir data/sample --location-name "Site A" \
    --window-start 2026-08-03 --window-end 2026-08-16
```

| File | Grain | Key columns |
|---|---|---|
| `shifts_tasked_sample.csv` | one row per shift | `site_id`, `staff_id`, `task`, `date`, `start_time`, `end_time`, `duration_hours`, `hourly_rate`, `amount_earned` |
| `shifts_sample.csv` | one row per shift, no task column | as above, with `shift_start` and `shift_end` and no `task` |
| `payroll_monthly_sample.csv` | one row per staff member per month | `month`, `hourly_pay`, `session_pay`, `total_pay` |
| `revenue_sample.csv` | one row per transaction | `date`, `amount` (negative = refund), `product_type` |
| `attendance_sample.csv` | one row per registration | `session_date`, `attendance_status`, `athlete_id`, `staff_id` |
| `coffee_shop_sales.xlsx` | one row per retail transaction | transaction date/time, store location, transaction quantity |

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
