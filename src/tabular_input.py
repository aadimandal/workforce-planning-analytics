"""Read the CSV and Excel files accepted by the local planning app."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pandas as pd


def read_uploaded_table(name: str, content: bytes, dtype: object | None = None) -> pd.DataFrame:
    """Read a CSV or the first worksheet of an .xlsx workbook."""
    if Path(name).suffix.lower() == ".xlsx":
        return pd.read_excel(BytesIO(content), dtype=dtype)
    if Path(name).suffix.lower() == ".csv":
        return pd.read_csv(BytesIO(content), dtype=dtype)
    raise ValueError("Upload a CSV or .xlsx file.")
