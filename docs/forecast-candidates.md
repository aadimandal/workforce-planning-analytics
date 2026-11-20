# Forecast candidates

## Architecture

The original engine already shared chronological folds, MAE and WAPE, deterministic selection, and future operating calendars. Confidence adjustment already accepted direct quantile columns or historical residuals. The original function dictionary lacked configuration, eligibility and discovery metadata. React maintained a second list of model IDs, and quantile dispatch and evaluation named one particular model.

The static `MODELS` dictionary in `src/forecast_candidates.py` now binds stable configuration IDs to `Candidate` objects. Direct Python, the CLI, Streamlit and FastAPI use this registry. The React controls read its metadata through FastAPI. Adding a candidate requires an implementation and one dictionary entry. There is no package discovery, network lookup or environment-dependent registration.

## Add a candidate

1. Write a fit function accepting a training DataFrame and validated options. Return a predictor that accepts a future calendar. The training frame contains `location_id`, `bucket_start` and `demand_units`. The predictor receives only the first two columns. An existing function that fits and predicts in one call can use `adapt(function)` to bind the training partition.
2. Add a stable key and a `Candidate` entry to `MODELS`. Supply a label and optional description, numeric parameters, default-enabled flag, training eligibility callback or direct quantile flag. The eligibility callback receives training data and returns either a user-readable reason or `None`. Keep the ID stable when changing display text.
3. Return a DataFrame with one row for each requested location/time key and a finite, nonnegative `prediction`. The registry validates keys, uniqueness and values. Direct quantile candidates also return `prediction_q80` and `prediction_q90`, ordered above the central q50 prediction. To report fit details, attach a flat dictionary of JSON scalar values to `result.attrs["diagnostics"]`.
4. Exercise the candidate on a chronological fold and on a future operating calendar. Test fallback or ineligibility on data near its limits. The existing browser fixture in `tests/registry_test_server.py` demonstrates adding a parameterized candidate in a test-only API process.

For example, this implementation learns a single level from the training partition. The registration line belongs in the existing dictionary.

```python
def fit_mean(training, options):
    level = float(training["demand_units"].mean())
    return lambda calendar: calendar.assign(prediction=level)

# Within MODELS
"training_mean": Candidate("Historical mean", fit_mean),
```

## API and configuration

`GET /api/forecast/models` returns the catalog. With `?dataset_id=<id>`, each entry also reports eligibility for that dataset. Before a dataset is supplied, `eligible` is null. Each model is checked again on the actual training partition at execution. Some models support sparse history by using a fallback for individual slots.

| Field | Meaning |
|---|---|
| id, label, description | Saved identifier and manager-facing text |
| default_enabled | Membership in the automatic default set |
| parameters | Object keyed by parameter name. Numeric controls carry a label, default, inclusive minimum and inclusive maximum. Both the API and Python fit path validate values. |
| direct_quantiles | Whether the candidate supplies q50, q80 and q90 |
| eligible, reason | Dataset-level eligibility and an explanation when unavailable |

`backtest_settings.models` stores the explicit candidate set. `model_parameters` stores optional per-model overrides in the same settings object. Imported explicit selections take precedence over registry defaults. The demo configuration supplies its own starting selection. Both it and new automatic selections include `holt_winters_damped`. Older explicit configurations continue to run their original models.

```json
{
  "models": ["seasonal_ewma", "holt_winters_damped"],
  "model_parameters": {"seasonal_ewma": {"alpha": 0.45}}
}
```

Rolling evaluation fits each candidate on data strictly before the first date of that fold. Any tuning must split that training partition again. All candidates are evaluated against the same outer dates. The shared scorecard selects the lowest requested MAE or WAPE and breaks ties by stable ID. Job results include `forecast_diagnostics` by model and fold. The selected model is fitted on all available history with the same options for forecasting and scenario comparison.

## Smoothing options

| ID | Behavior |
|---|---|
| holt_winters | Existing additive weekly seasonality, no trend, with seasonal-median fallback |
| holt_winters_damped | Additive weekly seasonality and a damped additive trend. Enabled for new automatic configurations. |
| seasonal_ewma_tuned | Tests weights 0.35, 0.15 and 0.60 using MAE on the last seven observed dates of each training partition. With fewer than 14 dates it uses 0.35. Ties prefer 0.35, then 0.15. It refits on the full partition. |
| holt_slot_damped | Fits a damped trend across successive weeks for each location, weekday and clock time. Uses the most recent consecutive run and falls back to the seasonal median if fewer than four observations remain. |
| holt_winters_multiplicative | Fits proportional weekly seasonality for strictly positive demand. Any zero makes this option ineligible. |

Weekly Holt-Winters models require a contiguous daily training series of at least 14 observations per location and clock time for a seasonal fit. The fit diagnostics count requested buckets served by a fit or by the median fallback, and report optimizer convergence warnings as a count of unconverged fits. The tuned EWMA reports its chosen alpha and inner evaluation length. Users can inspect these in Results under forecast diagnostics.

`forecast_confidence.apply_confidence` continues to apply P50, P80 and P90 using direct model quantiles when present and residual calibration otherwise. The four smoothing variants produce point forecasts. Coverage rules and the staffing optimizer consume the same protected forecast as before.
