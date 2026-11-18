import sys
import unittest
from io import BytesIO
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from tabular_input import read_uploaded_table  # noqa: E402


class TabularInputTest(unittest.TestCase):
    def test_reads_first_excel_worksheet_as_text(self):
        workbook = BytesIO()
        pd.DataFrame({"location_id": ["001"], "value": [2]}).to_excel(workbook, index=False)
        result = read_uploaded_table("export.xlsx", workbook.getvalue(), dtype=str)
        self.assertEqual(result.loc[0, "location_id"], "001")


if __name__ == "__main__":
    unittest.main()
