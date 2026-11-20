import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from forecast_confidence import apply_confidence  # noqa: E402


class ForecastConfidenceTest(unittest.TestCase):
    def test_cautious_uses_backtest_residual_quantile(self):
        forecast = pd.DataFrame({"prediction": [10.0, 20.0]})
        backtest = pd.DataFrame({"model_name": ["chosen"] * 5, "actual": [8, 10, 12, 14, 16], "prediction": [10] * 5})
        result = apply_confidence(forecast, backtest, "chosen", "Cautious")
        self.assertEqual(result["point_prediction"].tolist(), [10.0, 20.0])
        self.assertEqual(result["confidence_label"].iloc[0], "Cautious")
        self.assertGreater(result["prediction"].iloc[0], 10.0)

    def test_prefers_direct_model_quantile_when_present(self):
        forecast = pd.DataFrame({"prediction": [10.0, 20.0], "prediction_q80": [14.0, 25.0],
                                 "prediction_q90": [16.0, 30.0]})
        result = apply_confidence(forecast, pd.DataFrame(), "quantile_hist_gradient_boosting", "Cautious")
        self.assertEqual(result["prediction"].tolist(), [14.0, 25.0])
        self.assertEqual(result["point_prediction"].tolist(), [10.0, 20.0])
        self.assertEqual(result["confidence_source"].iloc[0], "direct_model_quantile")


if __name__ == "__main__":
    unittest.main()
