"""Write immutable run metadata and exact analytical tables to a schedule workbook."""

from io import BytesIO
import json

from openpyxl import load_workbook


def append_table(book, name, rows):
    sheet = book.create_sheet(name)
    if not rows:
        sheet.append(["No records"])
        return
    columns = list(dict.fromkeys(key for row in rows for key in row))
    sheet.append(columns)
    for row_number, row in enumerate(rows, start=2):
        sheet.append([cell_value(row.get(key)) for key in columns])
        for cell in sheet[row_number]:
            if cell.data_type == "f":
                cell.data_type = "s"
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def cell_value(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (list, tuple, dict)) else value


def with_run_metadata(content, manifest, summary, tables=None):
    book = load_workbook(BytesIO(content))
    metadata = book.create_sheet("Planning run")
    metadata.append(["Run ID", manifest["id"]])
    for key, value in manifest.items():
        if key != "id":
            encoded = cell_value(value)
            if isinstance(encoded, str) and len(encoded) > 30_000:
                for start in range(0, len(encoded), 30_000):
                    metadata.append([key if start == 0 else f"{key} (continued)", encoded[start:start + 30_000]])
                    metadata.cell(metadata.max_row, 2).data_type = "s"
            else:
                metadata.append([key, encoded])
                if isinstance(encoded, str):
                    metadata.cell(metadata.max_row, 2).data_type = "s"
    metadata.column_dimensions["A"].width = 28
    metadata.column_dimensions["B"].width = 90
    sheet = book.create_sheet("Summary")
    for key, value in summary.items():
        sheet.append([key, cell_value(value)])
    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 24
    for name, rows in (tables or {}).items():
        append_table(book, name, rows)
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()
