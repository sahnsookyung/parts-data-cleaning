import pandas as pd


def process_parts_data():
    # Hardcoded file names
    input_file = 'expanded_parts.csv'
    output_file_all = 'formatted_output_all.txt'
    output_file_differences = 'formatted_output_differences_only.txt'

    # Read the CSV file
    df = pd.read_csv(input_file)

    # Filter out rows with null values in both M and Expanded Result columns
    filtered_df = df.dropna(subset=['M (Additional Part Numbers)', 'Expanded Result'])

    # Prepare the output content for both files
    output_lines_all = []
    output_lines_differences = []

    for _, row in filtered_df.iterrows():
        excel_row = int(row['Excel Row Number'])
        main_part = row['P (Main Part Number)']
        m_value = row['M (Additional Part Numbers)']
        expanded_value = row['Expanded Result']

        # Check if M and Expanded Result are identical
        is_identical = str(m_value) == str(expanded_value)

        if is_identical:
            status = " [identical]"
        else:
            status = ""

        # Create the formatted output
        line1 = f"{excel_row}, mainPartNumber: {main_part}{status}"
        line2 = str(m_value)
        line3 = str(expanded_value)

        # Add to "all" output
        output_lines_all.append(line1)
        output_lines_all.append(line2)
        output_lines_all.append(line3)
        output_lines_all.append("")  # Empty line for separation

        # Add to "differences only" output if not identical
        if not is_identical:
            output_lines_differences.append(line1)
            output_lines_differences.append(line2)
            output_lines_differences.append(line3)
            output_lines_differences.append("")  # Empty line for separation

    # Write to both output files
    with open(output_file_all, 'w', encoding='utf-8') as f:
        f.write('\n'.join(output_lines_all))

    with open(output_file_differences, 'w', encoding='utf-8') as f:
        f.write('\n'.join(output_lines_differences))

    identical_count = len(filtered_df) - (len(output_lines_differences) // 4)
    differences_count = len(output_lines_differences) // 4

    print(f"Total rows processed: {len(filtered_df)}")
    print(f"Identical rows: {identical_count}")
    print(f"Rows with differences: {differences_count}")
    print(f"\nCreated two files:")
    print(f"  - {output_file_all} (all rows)")
    print(f"  - {output_file_differences} (differences only)")


if __name__ == "__main__":
    process_parts_data()
