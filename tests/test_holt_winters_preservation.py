import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from forecast_baseline import seasonal_median_forecast
from forecast_candidates import holt_winters_forecast


def history(days):
    dates = pd.date_range('2026-01-05 14:00', periods=days, freq='D')
    return pd.DataFrame({'location_id': 'site_a', 'bucket_start': dates,
                         'demand_units': np.arange(days, dtype=float) % 7})


class HoltWintersPreservationTest(unittest.TestCase):
    def test_short_or_gapped_history_uses_existing_median_fallback(self):
        future = pd.DataFrame({'location_id': ['site_a'], 'bucket_start': [pd.Timestamp('2026-02-02 14:00')]})
        for train in (history(13), history(21).drop(index=8)):
            with self.subTest(rows=len(train)):
                pd.testing.assert_frame_equal(holt_winters_forecast(train, future), seasonal_median_forecast(train, future))

    def test_existing_weekly_additive_fit_parameters(self):
        train = history(21)
        future = pd.DataFrame({'location_id': ['site_a'], 'bucket_start': [pd.Timestamp('2026-01-26 14:00')]})
        with patch('statsmodels.tsa.holtwinters.ExponentialSmoothing') as model:
            model.return_value.fit.return_value.forecast.return_value = pd.Series([2.5])
            result = holt_winters_forecast(train, future)
        self.assertEqual(model.call_args.kwargs, {'trend': None, 'seasonal': 'add', 'seasonal_periods': 7})
        model.return_value.fit.assert_called_once_with(optimized=True)
        self.assertEqual(result['prediction'].iloc[0], 2.5)


if __name__ == '__main__':
    unittest.main()
