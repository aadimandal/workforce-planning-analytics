# Forecasting Evaluation

## First benchmark

The first forecasting module uses the median historical demand observed for the same location, weekday, and clock time. This intentionally simple seasonal baseline is the required benchmark for every later forecasting model. As the project grows, managers will be able to compare candidate models and select the standard evaluation metric used for selection.

## Rolling-origin backtest

The backtest holds out the most recent complete windows in sequence. Each fold trains only on demand that occurred before its holdout window. The default evaluation uses three seven-day holdouts after at least 28 observed training days.

The current scorecard reports:

- **MAE**: average absolute error in demand units per bucket.
- **WAPE**: total absolute error divided by total observed demand.

A future model is selected by comparing candidate models on the manager-selected primary metric over the same backtest windows. The first release reports MAE and WAPE; later releases can offer additional standard metrics. Quantile forecasts (q80/q90/q95) are a later addition and must additionally report pinball loss and observed exceedance rates.

## Run

After the preparation workflow produces a historical `demand.csv` with enough history:

```bash
python src/forecast_baseline.py \
  --input path/to/demand.csv \
  --config configs/sample_business.json \
  --out forecast_output
```

The module writes `backtest_predictions.csv` and `backtest_metrics.csv`. It does not create a future schedule forecast yet; the next module will use the selected benchmark/model and a supplied future operating calendar.

## Candidate-model comparison

`forecast_candidates.py` evaluates the same folds for every supplied model and
writes one combined prediction file and scorecard. The current registry is:

- `seasonal_median`: required, transparent benchmark.
- `seasonal_ewma`: same weekday/time slot, with newer observations weighted more heavily.
- `holt_winters`: weekly seasonal exponential smoothing per location and clock-time series; it falls back to the benchmark if a series is too sparse.
- `hist_gradient_boosting`: a Poisson histogram-gradient-boosting model using calendar and 1/7/14-day lag features. Future lag values are generated recursively, never read from the holdout period.

```bash
python src/forecast_candidates.py \
  --input prep_output/demand.csv \
  --config configs/sample_business.json \
  --out candidate_forecast_output \
  --models seasonal_median seasonal_ewma holt_winters hist_gradient_boosting
```

For a portable first release, choose the lowest **WAPE** unless the business
explicitly prioritizes per-bucket accuracy, in which case choose the lowest
**MAE**. Keep all candidate scores; do not select a model from one convenient
fold.

## Create a future forecast

After choosing a model, `score` mode trains it on all available history and
builds the next operating-hours calendar from the JSON configuration. It writes
`forecast.csv`, whose `location_id`, `bucket_start`, and `prediction` columns
are the input contract for the staffing-planning step.

```bash
python src/forecast_candidates.py \
  --mode score \
  --input data/sample/synthetic_demand_16_weeks.csv \
  --config configs/sample_business.json \
  --out forecast_output \
  --model seasonal_ewma \
  --days 7
```

To select the model reproducibly instead of naming it manually, add
`--select-best`, choose `--selection-metric mae` or `wape`, and list the
allowed candidates. The run writes `model_selection.json` and the scorecard
next to `forecast.csv`.

```bash
python src/forecast_candidates.py \
  --mode score \
  --input data/sample/synthetic_demand_16_weeks.csv \
  --config configs/sample_business.json \
  --out forecast_output \
  --select-best \
  --selection-metric wape \
  --models seasonal_median seasonal_ewma hist_gradient_boosting \
  --days 7
```

## Next candidates, after sufficient history

- **Poisson/Tweedie regression:** a regularized, interpretable count model for calendar, promotion, holiday, or weather features.
- **Quantile gradient boosting:** q80/q90/q95 forecasts for conservative staffing targets; evaluate with pinball loss and realised coverage, not MAE alone.
- **Intermittent-demand method (Croston/TSB):** use only for locations or services with many zero-demand buckets.
