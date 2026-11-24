import json
from pathlib import Path
import sys
import unittest

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from demand_builder import build_demand
from tabular_input import read_uploaded_table

WORKBOOK = ROOT / "data" / "sample" / "coffee_shop_sales.xlsx"


class CoffeeShopDemoConfigTest(unittest.TestCase):
    def test_demo_config_has_runnable_mapping_and_backtest_settings(self) -> None:
        config = json.loads((ROOT / "configs" / "coffee_shop_demo.json").read_text(encoding="utf-8"))

        self.assertTrue(WORKBOOK.is_file())
        self.assertEqual(config["data_source"]["id"], "coffee_shop_sales")
        self.assertEqual(config["input_mapping"]["timestamp_column"], "transaction_date")
        self.assertEqual(config["input_mapping"]["time_column"], "transaction_time")
        self.assertEqual(config["input_mapping"]["location_column"], "store_location")
        self.assertEqual(config["input_mapping"]["quantity_column"], "transaction_qty")
        self.assertEqual(config["backtest_settings"]["evaluation_horizon_days"], 7)
        self.assertGreaterEqual(config["backtest_settings"]["training_days"], 7)

    def test_bundled_transactions_reproduce_and_fit_saved_planning_configuration(self):
        from generate_coffee_demo import transaction_rows

        workbook = load_workbook(WORKBOOK, read_only=True)
        try:
            self.assertEqual(list(workbook.active.values), list(transaction_rows()))
        finally:
            workbook.close()

        config = json.loads((ROOT / "configs/coffee_shop_demo.json").read_text())
        settings = config["backtest_settings"]
        mapping = config["input_mapping"]
        source = read_uploaded_table(WORKBOOK.name, WORKBOOK.read_bytes(), dtype=str)
        result = build_demand(
            source, mapping["timestamp_column"], config["bucket_minutes"], config,
            location_column=mapping["location_column"], time_column=mapping["time_column"],
            quantity_column=mapping["quantity_column"], datetime_format=mapping["datetime_format"],
        )
        self.assertTrue(result["issues"].empty)
        self.assertEqual(result["invalid_rows"], 0)
        demand = result["demand"]
        self.assertSetEqual(set(demand.location_id), {"North", "South"})
        self.assertEqual(demand.demand_units.sum(), source.transaction_qty.astype(int).sum())
        required_days = settings["training_days"] + settings["folds"] * settings["evaluation_horizon_days"]
        for _, location in demand.groupby("location_id"):
            self.assertGreaterEqual(location.bucket_start.dt.normalize().nunique(), required_days)

