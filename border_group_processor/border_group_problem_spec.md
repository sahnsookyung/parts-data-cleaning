# Border-Based Group Assignment

## 1. Overview
Automate part-number assignment by interpreting Excel border boxes as logical row groups. Each contiguous rectangular border in a single column represents a group sharing the same part number.

## 2. Problem Statement
Given an Excel sheet where certain cells in designated columns have borders forming boxes:
- Identify where each group starts, where it ends, and which rows belong inside.
- Propagate the part number from the start row to all members of that group.
- Flag rows with invalid or conflicting border patterns for manual review.

## 3. Core Definitions
- **Group Start**: A row with a top border plus both side borders.
- **Group End**: A row with a bottom border plus both side borders.
- **Group Member**: A row with only side borders, lying between a start and end.
- **Non-Member**: A row without any valid border pattern.
- **Single-Row Group**: A row that both opens and closes a group on the same row.
- **Error**: A row with conflicting or invalid border cues (e.g., two columns showing borders simultaneously, or lone top/bottom without sides).

## 4. Key Assumptions
1. Boxes are always drawn in a single column.
2. Some rows may lack explicit top or bottom borders and must be handled via inference.
3. Multi-column border cues on one row constitute an irrecoverable conflict (Error).
4. All rows marked Error are flagged for manual review ("Take-a-Look").

## 5. Classification Logic
1. **Detect** per-row border booleans: top, bottom, sides (left & right).
2. **Multi-Column Conflict** → `Error` (close any open groups).
3. **Lone Border** (top or bottom without sides) → `Error`.
4. **Explicit Single-Row** (top+bottom+sides) → `Group Start/End`.
5. **Inferred End**: side-only row immediately before an explicit start → `Group End`.
6. **Inferred Start**: side-only row immediately after an explicit end → `Group Start`.
7. **Normal Close** (bottom+sides) → `Group End`.
8. **Normal Open** (top+sides) → `Group Start`.
9. **Member** (sides only within an open group) → `Group Member`.
10. **Non-Member** → `Non-Member`.

## 6. Stack Management
Maintain a stack of open group IDs per column:
- Push on `Group Start`.
- Pop on `Group End`, and retroactively mark rows between start and end as members.

## 7. Error Handling
- Any row classified as `Error` is also tagged `Take-a-Look` for manual checking.

---

## Appendix: Nuanced Scenarios

### A1. Implicit Single-Row Group
When a row has only side borders but is sandwiched between a close and the next open, treat as a one-row group.

### A2. Consecutive Close→Open
A row with both bottom+sides and top+sides closes one group and opens the next. Label as `Group End/Start`.

### A3. Missing Borders at Boundaries
If the intended boundary row lacks top or bottom, infer based on adjacent row’s correct border cues.

### A4. Multi-Column Conflict
If more than one column signals an open or close on the same row, immediately close all related groups and flag as `Error`.
