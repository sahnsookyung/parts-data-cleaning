# border_group_processor_infer_start_and_end.py

# ======================================================================
# CONFIGURATION
# ======================================================================
FILE_PATH = '../251011 New Parts Price 1402npw_a-q.xlsx'
SHEET_NAME = 'ELBP'
HEADER_ROW_INDEX = 5
DATA_START_ROW = 7
TARGET_BORDER_COLUMNS_LETTERS = ['B', 'C', 'D', 'E', 'K']
PN_HEADER = 'PART NO.'
INCOMPATIBLE_FLAG = 'itsOwnGroup'
MAX_ROWS_FOR_TESTING = 4020

# ======================================================================
# IMPORTS
# ======================================================================
import pandas as pd
import openpyxl
from openpyxl import load_workbook
import sys

# ======================================================================
# UTILITIES
# ======================================================================
def load_data():
    wb = load_workbook(FILE_PATH, data_only=False)
    ws = wb[SHEET_NAME]
    data = ws.values
    cols = next(data)
    df = pd.DataFrame(data, columns=cols)
    return wb, ws, df

def find_partno_col(ws):
    for col in range(1, ws.max_column + 1):
        if ws.cell(row=HEADER_ROW_INDEX, column=col).value == PN_HEADER:
            return openpyxl.utils.get_column_letter(col)
    raise ValueError(f"'{PN_HEADER}' not found in header row")

def has_border(cell, side):
    b = getattr(cell.border, side)
    return b is not None and b.style is not None

def get_border_style(ws, col, row):
    cell = ws[f"{col}{row}"]
    for side in ('top', 'bottom', 'left', 'right'):
        b = getattr(cell.border, side)
        if b and b.style:
            return b.style
    return None

# ======================================================================
# PHASE 1: BORDER GROUPING LOGIC (with inferred START and END)
# ======================================================================
def analyze_border_groups(ws, pn_col):
    max_r = ws.max_row
    if MAX_ROWS_FOR_TESTING and MAX_ROWS_FOR_TESTING > 0:
        max_r = min(max_r, DATA_START_ROW + MAX_ROWS_FOR_TESTING - 1)
    stacks = {c: [] for c in TARGET_BORDER_COLUMNS_LETTERS}
    analysis = []
    prev_row_closed = set()

    for r in range(DATA_START_ROW, max_r + 1):
        # detect interleaving per column
        interleaved = {c: len(stacks[c]) > 1 for c in TARGET_BORDER_COLUMNS_LETTERS}

        rec = {
            'Excel Row': r,
            'Original PN': ws[f"{pn_col}{r}"].value,
            'Border Column': '',
            'Border Type': '',
            'Group ID': '',
            'Has Side Borders': False,
            'Error Notes': '',
            'Border Style': None,
            'Take-a-Look': ''
        }

        # Detect borders
        valid, errs = {}, {}
        for col in TARGET_BORDER_COLUMNS_LETTERS:
            cell = ws[f"{col}{r}"]
            top = has_border(cell, 'top')
            bot = has_border(cell, 'bottom')
            left = has_border(cell, 'left')
            right = has_border(cell, 'right')
            if not (top or bot):
                continue
            if top and not (left and right):
                errs[col] = 'lone_top_border'
                continue
            if bot and not (left and right):
                errs[col] = 'lone_bottom_border'
                continue
            valid[col] = {'top': top, 'bottom': bot, 'sides': left and right}

        # Handle errors
        if errs:
            rec['Border Type'] = 'ERROR'
            rec['Error Notes'] = ';'.join(f"{c}:{e}" for c, e in errs.items())
            rec['Take-a-Look'] = True
            if rec['Border Column']:
                style = get_border_style(ws, rec['Border Column'], r)
                rec['Border Style'] = style
            analysis.append(rec)
            prev_row_closed.clear()
            continue

        # Multi-column conflicts
        if len(valid) > 1:
            rec['Border Type'] = 'ERROR'
            rec['Error Notes'] = 'multi_column:' + ','.join(valid.keys())
            col = next(iter(valid))
            for col in valid:
                if stacks[col]:
                    grp = stacks[col].pop()
                    mark_group_members(analysis, ws, grp, r, col)
            rec['Border Column'] = col
            style = get_border_style(ws, col, r)
            rec['Border Style'] = style
            rec['Take-a-Look'] = True
            analysis.append(rec)
            prev_row_closed.clear()
            continue

        current_row_closed = set()

        # Single valid border column
        if valid:
            col = next(iter(valid))
            info = valid[col]
            rec['Border Column'] = col
            rec['Has Side Borders'] = info['sides']
            style = get_border_style(ws, col, r)
            rec['Border Style'] = style
            if style in ('dotted', 'dashed') and interleaved.get(col, False):
                rec['Take-a-Look'] = True

            # --- SINGLE CELL GROUP LOGIC ---
            if info['top'] and info['bottom'] and info['sides']:
                gid = f"{col}_{r}"
                stacks[col].append({'start_row': r, 'gid': gid, 'original_pn': rec['Original PN']})
                rec['Border Type'] = 'GROUP_START_END'
                rec['Group ID'] = gid
                stacks[col].pop()
                analysis.append(rec)
                prev_row_closed = {col}
                continue

            # Normal close
            if info['bottom']:
                if stacks[col]:
                    grp = stacks[col].pop()
                    rec['Border Type'] = 'GROUP_END'
                    rec['Group ID'] = grp['gid']
                    mark_group_members(analysis, ws, grp, r, col)
                    current_row_closed.add(col)
                else:
                    rec['Border Type'] = 'ERROR'
                    rec['Error Notes'] = f"closing_without_open_{col}"

            # Open second or start
            if info['top']:
                gid = f"{col}_{r}"
                stacks[col].append({'start_row': r, 'gid': gid, 'original_pn': rec['Original PN']})
                if rec['Border Type'] == 'GROUP_END':
                    rec['Border Type'] = 'GROUP_END_START'
                else:
                    rec['Border Type'] = 'GROUP_START'
                rec['Group ID'] = gid

            analysis.append(rec)
            prev_row_closed = current_row_closed
            continue

        # No explicit top/bottom borders detected: inferred logic
        inferred_start = None
        for col in TARGET_BORDER_COLUMNS_LETTERS:
            cell = ws[f"{col}{r}"]
            if has_border(cell, 'left') and has_border(cell, 'right') and col in prev_row_closed:
                inferred_start = col
                break
        if inferred_start:
            gid = f"{inferred_start}_{r}"
            stacks[inferred_start].append({'start_row': r, 'gid': gid, 'original_pn': rec['Original PN']})
            rec.update({
                'Border Column': inferred_start,
                'Border Type': 'GROUP_START',
                'Group ID': gid,
                'Has Side Borders': True,
                'Border Style': get_border_style(ws, inferred_start, r)
            })
            style = rec['Border Style']
            if style in ('dotted', 'dashed') and interleaved.get(inferred_start, False):
                rec['Take-a-Look'] = True
            analysis.append(rec)
            prev_row_closed.clear()
            continue

        inferred_end = None
        if r < max_r:
            for col in TARGET_BORDER_COLUMNS_LETTERS:
                cell = ws[f"{col}{r}"]
                if has_border(cell, 'left') and has_border(cell, 'right') and stacks[col]:
                    next_cell = ws[f"{col}{r+1}"]
                    if has_border(next_cell, 'top') and has_border(next_cell, 'left') and has_border(next_cell, 'right'):
                        inferred_end = col
                        break
        if inferred_end:
            grp = stacks[inferred_end].pop()
            style = get_border_style(ws, inferred_end, r)
            rec.update({
                'Border Column': inferred_end,
                'Border Type': 'GROUP_END',
                'Group ID': grp['gid'],
                'Has Side Borders': True,
                'Border Style': style
            })
            if style in ('dotted', 'dashed') and interleaved.get(inferred_end, False):
                rec['Take-a-Look'] = True
            mark_group_members(analysis, ws, grp, r, inferred_end)
            analysis.append(rec)
            prev_row_closed = {inferred_end}
            continue

        # Membership check
        mem = check_group_membership(ws, r, stacks)
        if mem:
            style = get_border_style(ws, mem['Border Column'], r)
            mem['Border Style'] = style
            if style in ('dotted', 'dashed') and interleaved.get(mem['Border Column'], False):
                mem['Take-a-Look'] = True
            rec.update(mem)
        else:
            rec['Border Type'] = 'NON_MEMBER'
        analysis.append(rec)
        prev_row_closed.clear()

    # Unclosed groups
    unclosed = []
    for col, stk in stacks.items():
        for g in stk:
            unclosed.append({
                'row': g['start_row'],
                'column': col,
                'Group ID': g['gid'],
                'Original PN': g['original_pn']
            })
    return pd.DataFrame(analysis), unclosed

def check_group_membership(ws, r, stacks):
    for col, stk in stacks.items():
        if stk and r > stk[-1]['start_row']:
            grp = stk[-1]
            cell = ws[f"{col}{r}"]
            L = has_border(cell, 'left')
            R = has_border(cell, 'right')
            return {
                'Border Column': col,
                'Border Type': 'GROUP_MEMBER' if (L and R) else 'NON_MEMBER',
                'Group ID': grp['gid'],
                'Has Side Borders': L and R
            }
    return None

def mark_group_members(analysis, ws, grp, end, col):
    for i, rec in enumerate(analysis):
        rr = rec['Excel Row']
        if grp['start_row'] < rr < end and rec['Border Type'] == '':
            cell = ws[f"{col}{rr}"]
            L = has_border(cell, 'left')
            R = has_border(cell, 'right')
            style = get_border_style(ws, col, rr)
            take = True if (style in ('dotted', 'dashed') and False) else ''
            # interleaving false for normal groups; take remains ''
            analysis[i].update({
                'Border Column': col,
                'Border Type': 'GROUP_MEMBER' if (L and R) else 'NON_MEMBER',
                'Group ID': grp['gid'],
                'Has Side Borders': L and R,
                'Border Style': style,
                'Take-a-Look': take
            })

# ======================================================================
# PHASE 2: PART NUMBER ASSIGNMENT
# ======================================================================
def assign_part_numbers(df):
    df2 = df.copy()
    df2['Assigned PN'] = ''
    for gid, grp in df2[df2['Group ID'] != ''].groupby('Group ID'):
        start = grp[grp['Border Type'].isin(['GROUP_START', 'GROUP_START_END'])]
        if start.empty:
            continue
        pn = start.iloc[0]['Original PN']
        for idx in grp.index:
            bt = grp.loc[idx, 'Border Type']
            if bt in ['GROUP_START', 'GROUP_END', 'GROUP_END_START', 'GROUP_MEMBER', 'GROUP_START_END']:
                df2.at[idx, 'Assigned PN'] = pn
            elif bt == 'NON_MEMBER':
                df2.at[idx, 'Assigned PN'] = INCOMPATIBLE_FLAG
    df2.loc[df2['Assigned PN'] == '', 'Assigned PN'] = INCOMPATIBLE_FLAG
    df2.loc[df2['Border Type'] == 'ERROR', 'Assigned PN'] = df2['Error Notes']
    return df2

# ======================================================================
# MAIN EXECUTION
# ======================================================================
if __name__ == '__main__':
    wb, ws, df = load_data()
    pcol = find_partno_col(ws)
    analysis_df, unclosed = analyze_border_groups(ws, pcol)
    result_df = assign_part_numbers(analysis_df)

    print(f"Processed {len(result_df)} rows.")
    debug_cols = [
        'Excel Row', 'Border Type', 'Group ID', 'Has Side Borders',
        'Border Column', 'Original PN', 'Assigned PN',
        'Border Style', 'Take-a-Look'
    ]
    print(result_df[debug_cols].to_string(index=False))

    if unclosed:
        print("\n!!! UNCLOSED GROUPS !!!")
        print(pd.DataFrame(unclosed).to_markdown(index=False))
    else:
        print("\nAll border groups closed successfully.")
