import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from generate_synthetic_demand import generate_demand  # noqa: E402


class GenerateSyntheticDemandTest(unittest.TestCase):
    def test_generates_dense_nonnegative_reproducible_demand(self):
        first = generate_demand(weeks=3, seed=7)
        second = generate_demand(weeks=3, seed=7)
        self.assertEqual(len(first), 3 * 7 * 2 * 12)
        self.assertTrue((first["demand_units"] >= 0).all())
        self.assertFalse(first.duplicated(["location_id", "bucket_start"]).any())
        self.assertTrue(first.equals(second))
