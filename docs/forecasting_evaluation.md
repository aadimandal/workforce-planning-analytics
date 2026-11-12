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
