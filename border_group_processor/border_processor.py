# border_processor.py

import pandas as pd
from general.config import DATA_START_ROW, TARGET_BORDER_COLUMNS_LETTERS, MAX_ROWS_FOR_TESTING, INCOMPATIBLE_FLAG
from utils import has_border, get_border_style, has_effective_left, has_effective_right


def analyze_border_groups(ws, pn_col):
    """Scan rows for border groups; infer start/end when missing."""
    max_row = ws.max_row
    if MAX_ROWS_FOR_TESTING > 0:
        max_row = min(max_row, DATA_START_ROW + MAX_ROWS_FOR_TESTING - 1)

    stacks = {col: [] for col in TARGET_BORDER_COLUMNS_LETTERS}
    analysis = []
    prev_row_closed = set()

    for r in range(DATA_START_ROW, max_row + 1):
        interleaved = {c: len(stacks[c]) > 1 for c in TARGET_BORDER_COLUMNS_LETTERS} # This calculation has become unnecessary
        rec = _init_record(ws, pn_col, r)

        valid, errs = _detect_borders(ws, r)
        if errs:
            _record_error(rec, errs, ws, r)
            analysis.append(rec)
            prev_row_closed.clear()
            continue

        if len(valid) > 1:
            _handle_multi_column(rec, valid, stacks, analysis, ws, r)
            prev_row_closed.clear()
            continue

        if valid:
            _process_single(rec, valid, stacks, analysis, ws, r, interleaved, prev_row_closed)
            continue

        # Inferred logic when no explicit top/bottom
        if _infer_start(rec, ws, stacks, prev_row_closed, analysis, r):
            prev_row_closed.clear()
            continue

        if _infer_end(rec, ws, stacks, analysis, r, max_row):
            prev_row_closed = {rec['Border Column']}
            continue

        _assign_membership_or_non(rec, ws, stacks, analysis, r)
        prev_row_closed.clear()

    unclosed = _find_unclosed_groups(stacks)
    return pd.DataFrame(analysis), unclosed

def assign_part_numbers(df):
    """Assign part numbers to each row based on group starts/ends."""
    df2 = df.copy()
    df2['Assigned PN'] = ''
    grouped = df2[df2['Group ID'] != ''].groupby('Group ID')
    for gid, grp in grouped:
        start = grp[grp['Border Type'].isin(['GROUP_START', 'GROUP_START_END'])]
        if start.empty:
            continue
        pn = start.iloc[0]['Original PN']
        for idx in grp.index:
            bt = df2.at[idx, 'Border Type']
            if bt in ['GROUP_START','GROUP_END','GROUP_END_START','GROUP_MEMBER','GROUP_START_END']:
                df2.at[idx, 'Assigned PN'] = pn
            elif bt == 'NON_MEMBER':
                df2.at[idx, 'Assigned PN'] = INCOMPATIBLE_FLAG

    # Default and error fill
    df2.loc[df2['Assigned PN'] == '', 'Assigned PN'] = INCOMPATIBLE_FLAG
    df2.loc[df2['Border Type'] == 'ERROR', 'Assigned PN'] = df2['Error Notes']
    return df2

# — Internal helper functions —

def _init_record(ws, pn_col, row):
    return {
        'Excel Row': row,
        'Original PN': ws[f"{pn_col}{row}"].value,
        'Border Column': '',
        'Border Type': '',
        'Group ID': '',
        'Has Side Borders': False,
        'Error Notes': '',
        'Border Style': None,
        'Take-a-Look': ''
    }

def _detect_borders(ws, row):
    valid, errs = {}, {}
    for col in TARGET_BORDER_COLUMNS_LETTERS:
        cell = ws[f"{col}{row}"]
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
    return valid, errs

def _record_error(rec, errs, ws, row):
    rec['Border Type'] = 'ERROR'
    rec['Error Notes'] = ';'.join(f"{c}:{e}" for c, e in errs.items())
    rec['Take-a-Look'] = True
    if rec['Border Column']:
        rec['Border Style'] = get_border_style(ws, rec['Border Column'], row)

def _handle_multi_column(rec, valid, stacks, analysis, ws, row):
    rec['Border Type'] = 'ERROR'
    rec['Error Notes'] = 'multi_column:' + ','.join(valid.keys())
    chosen = next(iter(valid))
    rec['Border Column'] = chosen
    rec['Border Style'] = get_border_style(ws, chosen, row)
    # Close any open stacks
    for col in valid:
        if stacks[col]:
            grp = stacks[col].pop()
            _mark_group_members(analysis, ws, grp, row, col)
    rec['Take-a-Look'] = True
    analysis.append(rec)

def _process_single(rec, valid, stacks, analysis, ws, row, interleaved, prev_closed):
    col, info = next(iter(valid.items()))
    rec['Border Column'] = col
    rec['Has Side Borders'] = info['sides']
    style = get_border_style(ws, col, row)
    rec['Border Style'] = style

    # if style in ('dotted', 'dashed') and interleaved.get(col, False):
    #     rec['Take-a-Look'] = True

    # — Look-ahead for single-row group on a top-border cell —
    if info['top'] and info['sides'] and not info['bottom']:
        nxt = ws[f"{col}{row+1}"]
        if has_border(nxt, 'top'):
            gid = f"{col}_{row}"
            rec.update({'Group ID': gid, 'Border Type': 'GROUP_START_END'})
            analysis.append(rec)
            prev_closed.add(col)
            return

    # — Look-behind for single-row group on a bottom-border cell —
    if info['bottom'] and info['sides'] and not info['top']:
        prv = ws[f"{col}{row-1}"]
        if has_border(prv, 'bottom'):
            gid = f"{col}_{row}"
            rec.update({'Group ID': gid, 'Border Type': 'GROUP_START_END'})
            analysis.append(rec)
            prev_closed.add(col)
            return

    # Full one-cell group
    if info['top'] and info['bottom'] and info['sides']:
        gid = f"{col}_{row}"
        rec.update({'Group ID': gid, 'Border Type': 'GROUP_START_END'})
        analysis.append(rec)
        prev_closed.add(col)
        return

    # Close
    if info['bottom']:
        if stacks[col]:
            grp = stacks[col].pop()
            rec.update({'Group ID': grp['gid'], 'Border Type': 'GROUP_END'})
            _mark_group_members(analysis, ws, grp, row, col)
            prev_closed.add(col)
        else:
            rec.update({'Border Type': 'ERROR',
                        'Error Notes': f"closing_without_open_{col}"})

    # Open
    if info['top']:
        gid = f"{col}_{row}"
        stacks[col].append({
            'start_row': row,
            'gid': gid,
            'original_pn': rec['Original PN']
        })
        rec['Group ID'] = gid
        if rec['Border Type'] == 'GROUP_END':
            rec['Border Type'] = 'GROUP_END_START'
            # Keep col in prev_closed (close then open)
        else:
            rec['Border Type'] = 'GROUP_START'
            prev_closed.discard(col)

    analysis.append(rec)

def _infer_start(rec, ws, stacks, prev_closed, analysis, row):
    for col in TARGET_BORDER_COLUMNS_LETTERS:
        if col in prev_closed:
            cell = ws[f"{col}{row}"]
            if has_border(cell,'left') and has_border(cell,'right'):
                gid = f"{col}_{row}"
                stacks[col].append({'start_row':row,'gid':gid,'original_pn':rec['Original PN']})
                rec.update({
                    'Border Column':col,
                    'Border Type':'GROUP_START',
                    'Group ID':gid,
                    'Has Side Borders':True,
                    'Border Style':get_border_style(ws,col,row)
                })
                analysis.append(rec)
                return True
    return False

def _infer_end(rec, ws, stacks, analysis, row, max_row):
    if row >= max_row:
        return False
    for col in TARGET_BORDER_COLUMNS_LETTERS:
        if stacks[col]:
            cell = ws[f"{col}{row}"]
            nxt = ws[f"{col}{row+1}"]
            if has_border(cell,'left') and has_border(cell,'right') \
               and has_border(nxt,'top') and has_border(nxt,'left') \
               and has_border(nxt,'right'):
                grp = stacks[col].pop()
                rec.update({
                    'Border Column':col,
                    'Border Type':'GROUP_END',
                    'Group ID':grp['gid'],
                    'Has Side Borders':True,
                    'Border Style':get_border_style(ws,col,row)
                })
                _mark_group_members(analysis, ws, grp, row, col)
                analysis.append(rec)
                return True
    return False

def _assign_membership_or_non(rec, ws, stacks, analysis, row):
    mem = _check_group_membership(ws, row, stacks)
    if mem:
        rec.update(mem)
    else:
        rec['Border Type'] = 'NON_MEMBER'
    analysis.append(rec)


def _check_group_membership(ws, row, stacks):
    """
    Check if the current row belongs to any open group.

    FIXED: Now checks for effective side borders (including adjacent cells)
    in the specific column of each open group, rather than returning the
    first open group regardless of actual borders.
    """
    for col, stk in stacks.items():
        if stk and row > stk[-1]['start_row']:
            # Use effective left/right checks from utils
            L = has_effective_left(ws, col, row)
            R = has_effective_right(ws, col, row)

            # Only return this group if both effective side borders exist
            if L and R:
                return {
                    'Border Column': col,
                    'Border Type': 'GROUP_MEMBER',
                    'Group ID': stk[-1]['gid'],
                    'Has Side Borders': True,
                    'Border Style': get_border_style(ws, col, row)
                }
            # Continue checking other columns if no effective borders here

    # No matching group with actual or effective borders found
    return None


def _mark_group_members(analysis, ws, grp, end_row, col):
    for rec in analysis:
        rr = rec['Excel Row']
        if grp['start_row'] < rr < end_row and rec['Border Type']=='':
            cell = ws[f"{col}{rr}"]
            L,R = has_border(cell,'left'), has_border(cell,'right')
            rec.update({
                'Border Column':col,
                'Border Type':'GROUP_MEMBER' if (L and R) else 'NON_MEMBER',
                'Group ID':grp['gid'],
                'Has Side Borders':L and R,
                'Border Style':get_border_style(ws,col,rr)
            })

def _find_unclosed_groups(stacks):
    unclosed = []
    for col, stk in stacks.items():
        for g in stk:
            unclosed.append({
                'row':g['start_row'],
                'column':col,
                'Group ID':g['gid'],
                'Original PN':g['original_pn']
            })
    return unclosed
