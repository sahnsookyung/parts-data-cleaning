# utils.py

import openpyxl
import pandas as pd
from openpyxl import load_workbook

from general.config import FILE_PATH, SHEET_NAME, HEADER_ROW_INDEX, PN_HEADER


def load_data():
    """Load workbook, worksheet, and return a DataFrame of raw values."""
    wb = load_workbook(FILE_PATH, data_only=False)
    ws = wb[SHEET_NAME]
    data_iter = ws.values
    headers = next(data_iter)
    df = pd.DataFrame(data_iter, columns=headers)
    return wb, ws, df


def find_partno_col(ws):
    """Locate the column letter for the PART NO. header."""
    for col_idx in range(1, ws.max_column + 1):
        cell_value = ws.cell(row=HEADER_ROW_INDEX, column=col_idx).value
        if cell_value == PN_HEADER:
            return openpyxl.utils.get_column_letter(col_idx)
    raise ValueError(f"'{PN_HEADER}' not found in header row")


def has_border(cell, side):
    """Return True if the given side border exists and has a style."""
    border_side = getattr(cell.border, side)
    return border_side is not None and border_side.style is not None


def get_border_style(ws, col, row):
    """Return the first detected border style on any side of the cell."""
    cell = ws[f"{col}{row}"]
    for side in ('top', 'bottom', 'left', 'right'):
        b = getattr(cell.border, side)
        if b and b.style:
            return b.style
    return None


def has_effective_left(ws, col, row):
    cell = ws[f"{col}{row}"]
    if has_border(cell, 'left'):
        return True
    # look at the cell to the left
    left_col = chr(ord(col) - 1)
    left_cell = ws[f"{left_col}{row}"]
    return has_border(left_cell, 'right')


def has_effective_right(ws, col, row):
    cell = ws[f"{col}{row}"]
    if has_border(cell, 'right'):
        return True
    # look at the cell to the right
    right_col = chr(ord(col) + 1)
    right_cell = ws[f"{right_col}{row}"]
    return has_border(right_cell, 'left')
