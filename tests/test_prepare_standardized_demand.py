import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from prepare_standardized_demand import prepare  # noqa: E402


class PrepareStandardizedDemandTest(unittest.TestCase):
    def test_builds_dense_open_calendar_and_filters_non_demand_activity(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "out"
            result = prepare(
                ROOT / "data" / "sample" / "session_detail_source.csv",
                ROOT / "configs" / "sample_business.json",
                out,
            )

            demand = result["demand"]
            first_day = demand[demand["bucket_start"].astype(str).str.startswith("2026-08-03")]
            self.assertEqual(len(first_day), 12)  # Monday 14:00-20:00 in 30-minute buckets
            self.assertEqual(first_day.loc[first_day["bucket_start"].astype(str) == "2026-08-03 14:00:00", "demand_units"].iloc[0], 2)
            self.assertEqual(first_day.loc[first_day["bucket_start"].astype(str) == "2026-08-03 14:30:00", "demand_units"].iloc[0], 3)
            self.assertEqual(first_day.loc[first_day["bucket_start"].astype(str) == "2026-08-03 15:00:00", "demand_units"].iloc[0], 1)
            self.assertEqual(len(result["operating_calendar"]), len(demand))
            self.assertTrue((out / "run_manifest.json").exists())

    def test_rejects_observed_demand_outside_operating_hours(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.csv"
            source.write_text(
                "location_id,session_id,session_start,session_end,registration_id,attendance_status,event_type\n"
                "site_a,s1,2026-08-03 08:00:00,2026-08-03 08:30:00,r1,Checked In,Training\n",
                encoding="utf-8",
            )
            config = json.loads((ROOT / "configs" / "sample_business.json").read_text(encoding="utf-8"))
            config_path = root / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "outside the configured operating calendar"):
                prepare(source, config_path, root / "out")

    def test_paid_shift_buffers_do_not_create_demand_before_opening(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.csv"
            source.write_text(
                "location_id,session_id,session_start,session_end,registration_id,attendance_status,event_type\n"
                "site_a,s1,2026-08-03 14:00:00,2026-08-03 14:30:00,r1,Checked In,Training\n",
                encoding="utf-8",
            )
            config = json.loads((ROOT / "configs" / "sample_business.json").read_text(encoding="utf-8"))
            config["shift_constraints"]["pre_shift_buffer_minutes"] = 30
            config_path = root / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            result = prepare(source, config_path, root / "out")
            self.assertNotIn(pd.Timestamp("2026-08-03 13:30:00"), set(result["demand"]["bucket_start"]))


if __name__ == "__main__":
    unittest.main()
