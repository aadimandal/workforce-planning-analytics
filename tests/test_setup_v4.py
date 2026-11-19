"""Offline, synthetic regression checks for the Sogility Setup & Run upgrade.

No Sogility source data is needed or bundled. Run from the project root with:
PYTHONPATH=src:app .venv/bin/python -m unittest discover -s tests -p 'test_setup_v4.py'
"""
from __future__ import annotations
import sys
import types
# The pure data QA tests can run even when Streamlit is not installed on
# the review machine; the user's application uses its installed Streamlit.
try:
    import streamlit
except ModuleNotFoundError:
    sys.modules["streamlit"] = types.ModuleType("streamlit")
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd

from practicum.stage2_engine import Settings, build_forecast, read_and_validate_panel
from setup_run_component import input_fingerprint, assess_inputs


class DummyModel:
    def fit(self, X, y):
        return self

    def predict(self, X):
        return np.asarray(X["lag1_active_members"], dtype=float) / 100


def synthetic_history():
    times = pd.date_range("2026-06-01", "2026-10-25 23:30:00", freq="30min")
    frame = pd.DataFrame({
        "block_start_dt": times,
        "core_registrations_load": 1 + (times.hour % 4),
        "active_members": 200 + times.month * 10,
        "membership_change_1m": 0.02,
        "membership_change_3m": 0.06,
        "membership_change_6m": 0.12,
    })
    raw = frame.to_csv(index=False).encode()
    return read_and_validate_panel(raw)[0], raw


class SetupV4RegressionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame, cls.raw = synthetic_history()
        cls.settings = Settings(start="2026-11-16", stale_data_demo_override=True)

    def test_four_week_monthly_features_are_frozen_at_start(self):
        with patch("practicum.stage2_engine.build_quantile_model", side_effect=lambda _: DummyModel()):
            forecast, warnings = build_forecast(self.frame, self.settings)
        self.assertEqual(set(forecast["membership_feature_source_month"].dt.strftime("%Y-%m")), {"2026-10"})
        self.assertTrue(any("month boundary" in warning for warning in warnings))
        self.assertEqual(forecast["week_start"].nunique(), 4)

    def test_origin_or_later_membership_upload_is_rejected(self):
        future = pd.DataFrame({"month": [pd.Timestamp("2026-11-01")],
                               "active_members": [999],
                               "membership_change_1m": [np.nan],
                               "membership_change_3m": [np.nan],
                               "membership_change_6m": [np.nan]})
        with self.assertRaisesRegex(ValueError, "completed months"):
            build_forecast(self.frame, self.settings, future)

    def test_readiness_explains_stale_sources(self):
        assessment = assess_inputs(self.raw, None, None, "2026-11-16")
        self.assertEqual(assessment["history_rows"], len(self.frame))
        self.assertGreater(assessment["history_age"], 14)
        self.assertIsNone(assessment["availability_overlap"])
        self.assertTrue(any("Historical" in x for x in assessment["issues"]))

    def test_input_signature_changes_with_settings_or_files(self):
        a = input_fingerprint(self.settings, None, None, None)
        b = input_fingerprint(self.settings, b"a", None, None)
        c = input_fingerprint(Settings(start="2026-11-23", stale_data_demo_override=True), None, None, None)
        self.assertNotEqual(a, b)
        self.assertNotEqual(a, c)


if __name__ == "__main__":
    import unittest
    unittest.main()
