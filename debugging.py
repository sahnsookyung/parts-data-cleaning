from openpyxl import load_workbook

wb = load_workbook("251011 New Parts Price 1402npw_a-q.xlsx", data_only=False)
ws = wb["ELBP"]
cell = ws["E39"]
print(
    "top:",    cell.border.top.style,
    "bottom:", cell.border.bottom.style,
    "left:",   cell.border.left.style,
    "right:",  cell.border.right.style,
)


ws = wb["ELBP"]
cellE40 = ws["E40"]
print(
    "top:",    cellE40.border.top.style,
    "bottom:", cellE40.border.bottom.style,
    "left:",   cellE40.border.left.style,
    "right:",  cellE40.border.right.style,
)