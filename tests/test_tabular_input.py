import sys
import unittest
from io import BytesIO
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from tabular_input import MAX_CSV_FIELD_CHARS, read_uploaded_table  # noqa: E402


class TabularInputTest(unittest.TestCase):
    def test_reads_first_excel_worksheet_as_text(self):
        workbook = BytesIO()
        pd.DataFrame({"location_id": ["001"], "value": [2]}).to_excel(workbook, index=False)
        result = read_uploaded_table("export.xlsx", workbook.getvalue(), dtype=str)
        self.assertEqual(result.loc[0, "location_id"], "001")

    def test_long_csv_note_is_preserved_with_an_explicit_size_limit(self):
        note = b"x" * 420_000
        result = read_uploaded_table("export.csv", b"label,note\norders," + note)
        self.assertEqual(result.loc[0, "note"], note.decode())
        oversized = b"x" * (MAX_CSV_FIELD_CHARS + 1)
        with self.assertRaisesRegex(ValueError, r"exceeds 1,048,576 characters"):
            read_uploaded_table("export.csv", b"note\n" + oversized)


if __name__ == "__main__":
    unittest.main()
