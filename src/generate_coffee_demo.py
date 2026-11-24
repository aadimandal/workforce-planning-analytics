"""Generate the bundled synthetic retail transactions from a fixed calendar."""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook


DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data/sample/coffee_shop_sales.xlsx"


def transaction_rows() -> Iterator[tuple]:
    """Yield invented baskets for 18 complete weeks across two fictional stores."""
    yield ("transaction_date", "transaction_time", "store_location", "transaction_qty")
    first_day = date(2026, 1, 5)
    for offset in range(18 * 7):
        day = first_day + timedelta(days=offset)
        for store_index, store in enumerate(("North", "South")):
            for hour in (7, 8, 12, 15, 18):
                # Morning and weekend traffic differ by store. Each basket is 1–5 items.
                baskets = 2 + store_index + (4 if hour == 8 else 0) + int(day.weekday() >= 5)
                for basket in range(baskets):
                    minute = 2 + 3 * basket
                    quantity = 1 + (offset + hour + 3 * basket + store_index) % 5
                    yield (day.isoformat(), f"{hour:02d}:{minute:02d}:00", store, quantity)


def write_workbook(path: Path) -> None:
    book = Workbook(write_only=True)
    sales = book.create_sheet("Synthetic sales")
    for row in transaction_rows():
        sales.append(row)
    book.save(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    write_workbook(parser.parse_args().out)
