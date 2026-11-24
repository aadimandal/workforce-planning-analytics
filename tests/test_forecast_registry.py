import unittest
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

from backend.main import app
from forecast_candidates import MODELS, default_models, rolling_backtest_models
from forecast_registry import Candidate
from forecast_confidence import apply_confidence
from test_forecast_candidates import sample_demand


class RegistryTest(unittest.TestCase):
    def test_default_opt_ins_and_dataset_eligibility(self):
        client = TestClient(app)
        demo = client.get('/api/config/default').json()['backtest_settings']['models']
        self.assertIn('holt_winters_damped', demo)
        self.assertIn('holt_winters_damped', default_models())
        self.assertFalse({'seasonal_ewma_tuned','holt_slot_damped','holt_winters_multiplicative'} & set(default_models()))
        history = sample_demand()
        history.loc[0, 'demand_units'] = 0
        workspace = client.post('/api/workspaces').json()['id']
        uploaded = client.post('/api/datasets', params={'workspace_id':workspace},
                               files={'file': ('history.csv', history.to_csv(index=False), 'text/csv')})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        metadata = client.get('/api/forecast/models', params={'dataset_id':uploaded.json()['id']}).json()
        catalog = {item['id']:item for item in metadata}
        self.assertNotIn('test_constant', catalog)
        self.assertFalse(catalog['holt_winters_multiplicative']['eligible'])
        self.assertIn('positive', catalog['holt_winters_multiplicative']['reason'])
        with self.assertRaisesRegex(ValueError, 'positive'):
            MODELS['holt_winters_multiplicative'].forecast(history, history.iloc[:1], {})

    def test_tuned_weight_and_predictions_ignore_outer_holdout(self):
        history = sample_demand(35)
        # Rising weekly volume makes the fastest weight the inner MAE winner.
        history['demand_units'] = (history.bucket_start - history.bucket_start.min()).dt.days // 7 + 1
        changed = history.copy()
        changed.loc[changed.bucket_start >= history.bucket_start.min() + pd.Timedelta(days=28), 'demand_units'] = 999
        def backtest(data):
            return rolling_backtest_models(data, ['seasonal_ewma_tuned'], 7, 1, 14)
        first, scores = backtest(history)
        second, altered = backtest(changed)
        self.assertEqual(scores.attrs['diagnostics'][0]['alpha'], .60)
        self.assertEqual(altered.attrs['diagnostics'], scores.attrs['diagnostics'])
        pd.testing.assert_series_equal(first.prediction, second.prediction)

    def test_closed_weekday_slots_can_fit_and_weekly_models_report_fallbacks(self):
        history = sample_demand(42)
        weekdays = history[history.bucket_start.dt.weekday < 5]
        future = weekdays.iloc[:2][['location_id','bucket_start']].copy()
        future.bucket_start += pd.Timedelta(weeks=6)
        slot = MODELS['holt_slot_damped'].forecast(weekdays, future, {})
        self.assertEqual(slot.attrs['diagnostics']['fitted_buckets'], 2)
        for key in ('holt_winters_damped', 'holt_winters_multiplicative'):
            with self.subTest(model=key):
                self.assertEqual(MODELS[key].forecast(weekdays, future, {}).attrs['diagnostics']['fallback_buckets'], 2)
                self.assertEqual(MODELS[key].forecast(history, future, {}).attrs['diagnostics']['fitted_buckets'], 2)

    def test_new_direct_quantile_candidate_scored_without_name_checks(self):
        def fit(training, parameters):
            def predict(calendar):
                self.assertEqual(list(calendar.columns), ['location_id','bucket_start'])
                self.assertLess(training.bucket_start.max(), calendar.bucket_start.min())
                return calendar.assign(prediction=3., prediction_q80=6., prediction_q90=9.)
            return predict
        with patch.dict(MODELS, {'fixture':Candidate('Test quantiles', fit, direct_quantiles=True)}):
            history = sample_demand()
            predictions, scores = rolling_backtest_models(history, ['fixture'], 7, 2, 14)
            self.assertTrue(pd.notna(scores.loc[0, 'pinball_q90']))
            protected = apply_confidence(predictions, predictions, 'fixture', 'Conservative')
            self.assertTrue(protected.prediction.eq(9).all())

    def test_invalid_outputs_and_parameters_are_rejected(self):
        data = sample_demand()
        calendar = data.iloc[:2][['location_id','bucket_start']]
        bad = Candidate('Incomplete', lambda train, options: lambda dates: dates.iloc[:1].assign(prediction=0))
        with self.assertRaisesRegex(ValueError, 'every requested bucket'):
            bad.forecast(data, calendar, {})
        with self.assertRaisesRegex(ValueError, 'Recent observation weight'):
            MODELS['seasonal_ewma'].forecast(data, calendar, {'alpha':2})
