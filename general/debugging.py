from typing import List, Dict

from openpyxl import load_workbook


def get_border_styles(workbook_path: str, sheet_name: str, cell_addresses: List[str]) -> Dict[str, Dict[str, str]]:
    wb = load_workbook(workbook_path, data_only=False)
    ws = wb[sheet_name]
    results = {}
    for addr in cell_addresses:
        cell = ws[addr]
        border = cell.border
        results[addr] = {
            "top": border.top.style or "None",
            "bottom": border.bottom.style or "None",
            "left": border.left.style or "None",
            "right": border.right.style or "None",
        }
    return results


if __name__ == "__main__":
    # Example usage:
    workbook = "251019 New Parts Price 1717 a-q.xlsx"
    sheet = "ELBP"
    cells_to_check = [
        "C3826", "C3827"
    ]

    border_info = get_border_styles(workbook, sheet, cells_to_check)
    for cell_addr, styles in border_info.items():
        print(f"Cell {cell_addr}: top={styles['top']}, bottom={styles['bottom']}, "
              f"left={styles['left']}, right={styles['right']}")
