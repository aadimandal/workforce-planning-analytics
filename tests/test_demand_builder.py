import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from demand_builder import build_demand, detect_datetime_format, parse_datetime  # noqa: E402


class DemandBuilderTest(unittest.TestCase):
    def test_counts_rows_and_fills_open_zero_buckets(self):
        source = pd.DataFrame({"when": ["2026-01-05 14:05", "2026-01-05 14:20"], "store": ["a", "a"]})
        config = {"operating_hours": {str(day): "14:00-15:00" for day in range(7)}}
        result = build_demand(source, "when", 30, config, "store")
        self.assertTrue(result["issues"].empty)
        self.assertEqual(result["demand"]["demand_units"].tolist(), [2.0, 0.0])

    def test_sums_selected_quantity(self):
        source = pd.DataFrame({"when": ["2026-01-05 14:05", "2026-01-05 14:20"], "units": [2, 3]})
        config = {"operating_hours": {str(day): "14:00-15:00" for day in range(7)}}
        result = build_demand(source, "when", 30, config, quantity_column="units")
        self.assertEqual(result["demand"].loc[0, "demand_units"], 5.0)

    def test_uses_separate_time_when_excel_date_cells_include_midnight(self):
        source = pd.DataFrame({
            "date": pd.to_datetime(["2026-01-05", "2026-01-05"]),
            "time": ["14:05:00", "14:20:00"],
            "units": [2, 3],
        })
        config = {"operating_hours": {str(day): "14:00-15:00" for day in range(7)}}
        result = build_demand(
            source, "date", 30, config, quantity_column="units", time_column="time",
            datetime_format="Year-month-day with seconds",
        )
        self.assertTrue(result["issues"].empty)
        self.assertEqual(result["demand"]["demand_units"].tolist(), [5.0, 0.0])

    def test_detects_iso_and_requires_confirmation_for_ambiguous_slash_dates(self):
        self.assertEqual(detect_datetime_format(pd.Series(["2026-01-05 14:00"]))[0], "ISO 8601 (recommended)")
        _, ambiguous = detect_datetime_format(pd.Series(["03/04/2026 14:00"]))
        self.assertTrue(ambiguous)
        self.assertEqual(parse_datetime(pd.Series(["03/04/2026 14:00"]), "Day/month/year (13/11/2026 14:30)").iloc[0], pd.Timestamp("2026-04-03 14:00"))


if __name__ == "__main__":
    unittest.main()
