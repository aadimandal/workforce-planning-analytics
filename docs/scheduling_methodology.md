# Scheduling Methodology

## Role requirements

Forecast demand is converted into required headcount by explicit, configurable coverage rules. The first release supports:

- **Static:** a constant minimum while a location is open, such as one manager.
- **Ratio:** `ceil(demand units / units per worker)`, such as one trainer per four units.
- **Threshold:** a fixed headcount after demand reaches a specified level, such as two cashiers at 30 units.

When several rules apply to the same role and bucket, the highest required headcount is used. Worker eligibility is intentionally separate from coverage requirements.

## Two-stage optimization

The role-level optimizer enumerates eligible contiguous shifts inside the supplied planning buckets.

1. **Stage 1:** minimize weighted uncovered role headcount.
2. **Stage 2:** hold the best Stage 1 shortage result, then minimize estimated labor cost.

The output is a role-level capacity plan. It is not an approved employee roster unless a later worker-availability allocation layer assigns the shifts to eligible employees.

## Run

Provide a forecast CSV with `location_id`, `bucket_start`, and `prediction`:

```bash
python src/plan_staffing.py \
  --forecast path/to/future_forecast.csv \
  --config configs/sample_business.json \
  --out staffing_plan_output
```

The command writes role requirements, proposed role-level shifts, coverage by role/bucket, a plan summary, and `staffing_schedule.xlsx`. The workbook has one worksheet per week; within each worksheet, day/location grids use time rows and one column per scheduled worker slot. Required workers, scheduled workers, shortage, and raw forecast appear to the right of each grid. It does not assign shifts to named workers.
