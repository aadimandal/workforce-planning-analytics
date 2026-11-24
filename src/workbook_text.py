"""Write computed values and imported labels as literal cells in plan workbooks."""
from openpyxl.cell import WriteOnlyCell


def append_values(sheet, values):
    cells = []
    for value in values:
        cell = WriteOnlyCell(sheet, value=value)
        if isinstance(value, str):
            cell.data_type = 's'
        cells.append(cell)
    sheet.append(cells)
