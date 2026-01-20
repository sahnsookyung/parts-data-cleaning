import pandas as pd
from utils import load_data, find_partno_col
from border_processor import analyze_border_groups, assign_part_numbers

def print_summary(result_df, debug_cols, unclosed):
    print(f"Processed {len(result_df)} rows.")
    print(result_df[debug_cols].to_string(index=False))
    if unclosed:
        print("\n!!! UNCLOSED GROUPS !!!")
        print(pd.DataFrame(unclosed).to_markdown(index=False))
    else:
        print("\nAll border groups closed successfully.")

def write_full_report(result_df, debug_cols, as_csv=True, as_excel=False, as_md=False):
    if as_csv:
        result_df.to_csv('parts_analysis_full.csv', index=False)
    if as_excel:
        result_df.to_excel('parts_analysis_full.xlsx', index=False)
    if as_md:
        with open("parts_analysis_full.md", "w") as f:
            f.write(result_df[debug_cols].to_markdown(index=False))

def write_take_a_look_cells(analysis_df, out_csv=True):
    take_a_look_df = analysis_df[analysis_df['Take-a-Look'] == True]
    if out_csv:
        take_a_look_df[['Excel Row', 'Border Column']].to_csv('take_a_look_cells.csv', index=False)
    return take_a_look_df

def write_unclosed_groups(unclosed, out_csv=True):
    if unclosed and out_csv:
        pd.DataFrame(unclosed).to_csv('unclosed_groups.csv', index=False)

def main(
    write_full_csv=True,
    write_full_excel=False,
    write_markdown=False,
    write_take_a_look_csv=True,
    write_unclosed_csv=True
):
    wb, ws, df = load_data()
    pcol = find_partno_col(ws)
    analysis_df, unclosed = analyze_border_groups(ws, pcol)
    result_df = assign_part_numbers(analysis_df)
    debug_cols = [
        'Excel Row', 'Border Type', 'Group ID', 'Has Side Borders',
        'Border Column', 'Original PN', 'Assigned PN',
        'Border Style', 'Take-a-Look'
    ]

    print_summary(result_df, debug_cols, unclosed)
    write_full_report(result_df, debug_cols,
                     as_csv=write_full_csv,
                     as_excel=write_full_excel,
                     as_md=write_markdown)
    take_a_look_df = write_take_a_look_cells(analysis_df, out_csv=write_take_a_look_csv)
    write_unclosed_groups(unclosed, out_csv=write_unclosed_csv)

    # Print summary of take-a-look cells regardless of output file toggle
    for idx, row in take_a_look_df.iterrows():
        print(f"Row: {row['Excel Row']}, Column: {row['Border Column']}")

if __name__ == '__main__':
    main(
        write_full_csv=True,
        write_full_excel=False,
        write_markdown=False,
        write_take_a_look_csv=True,
        write_unclosed_csv=True
    )
