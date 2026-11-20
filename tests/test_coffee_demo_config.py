import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CoffeeShopDemoConfigTest(unittest.TestCase):
    def test_demo_config_has_runnable_mapping_and_backtest_settings(self) -> None:
        config = json.loads((ROOT / "configs" / "coffee_shop_demo.json").read_text(encoding="utf-8"))

        self.assertTrue((ROOT / "data" / "sample" / "coffee_shop_sales.xlsx").is_file())
        self.assertEqual(config["data_source"]["id"], "coffee_shop_sales")
        self.assertEqual(config["input_mapping"]["timestamp_column"], "transaction_date")
        self.assertEqual(config["input_mapping"]["time_column"], "transaction_time")
        self.assertEqual(config["input_mapping"]["location_column"], "store_location")
        self.assertEqual(config["input_mapping"]["quantity_column"], "transaction_qty")
        self.assertEqual(config["backtest_settings"]["evaluation_horizon_days"], 7)
        self.assertGreaterEqual(config["backtest_settings"]["training_days"], 7)

