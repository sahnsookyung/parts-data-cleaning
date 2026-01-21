# Part Number Inference Specification

## 1. Overview

This specification defines a formal system for parsing and normalizing automotive part number fields containing abbreviations, contractions, and shorthands. The system extracts all implied part numbers from a given input string and returns them in normalized, expanded form while preserving semantic annotations.

## 2. Part Number Format

### 2.1 Valid Part Number Structure
- **Length**: 8-13 alphanumeric characters
- **Format**: Typically includes hyphens as separators (e.g., `22410-23100`, `20920-26E01A`)
- **Character set**: Alphanumeric [0-9A-Z] with internal hyphens

### 2.2 Non-Part-Number Elements
The following elements are **not** considered part of the part number itself:
- **Prefixes**: `SS=`, `SK=`, `OTR-BRG=`, `INR-BRG=`, `Stud=`, etc.
- **Suffixes**: Single letters or short annotations immediately following part numbers (e.g., `M`, `Y`, `na`)
- **Annotations**: `(na)`, `by K`, `by P`, `in STK`
- **Brackets**: `< >`, `[ ]` (cosmetic only, content must be processed)

## 3. Core Parsing Rules

### 3.1 Hyphen Normalization
- **Preserve**: All hyphens that are internal to part numbers
  - Example: `22410-23100` remains `22410-23100`
- **Remove**: Hyphens connecting non-part-number suffixes to part numbers
  - Example: `52710-FD000-M` → `52710-FD000 M`
  - Example: `SS=52712-25000-M` → `SS=52712-25000 M`

### 3.2 Bracket Handling
- **Cosmetic brackets** (`< >`): Remove brackets, process contents
  - Example: `<SS=20920-26E01A>` → `SS=20920-26E01A`
- **Semantic brackets** (`[ ]`): Preserve brackets, expand contents if needed
  - Example: `[SS-2G000 Y]` → `[SS=52951-2G000 Y]` (with prefix expansion)

### 3.3 Prefix and Suffix Preservation
- All prefixes (e.g., `SS=`, `SK=`) must be preserved in output
- All suffixes (e.g., `M`, `Y`, `na`, and specifically `-KIT`) must be preserved in output
- Annotations must be preserved verbatim

## 4. Slash "/" Interpretation

The slash character has **context-dependent** meaning based on surrounding text length.

### 4.1 Contraction Mode (Expansion Required)
**Trigger condition**: Segments between slashes are shorter than 7 characters (sub-part-number length)

**Rule**: Expand each short segment by inheriting the prefix from the most recent full part number.

**Examples**:
- Input: `52950-17000/24000/H1000/M1000`
- Output: `52950-17000/52950-24000/52950-H1000/52950-M1000`

---

- Input: `21020-22954/60/26901/61/71`
- Output: `21020-22954/21020-22960/21020-26901/21020-26961/21020-26971`
  - Note: `60` replaces last 2 digits of `22954` → `22960`
  - Note: `26901` is full replacement (5 digits match 5 digits)
  - Note: Expansion switches to `26901` base after full replacement

### 4.2 Semantic Separation Mode (No Expansion)
**Trigger condition**: Segments on both sides of "/" are full part numbers (8-13 characters) or complete equivalence expressions

**Rule**: Treat "/" as a delimiter between distinct semantic groups. Do not perform contraction expansion.

**Example**:
- Input: `51703-45210= / 53522-11100[SS=43329-28050-Y](narrower)≒≠`
- Output: `51703-45210, DNE={53522-11100[SS=43329-28050 Y]}`
- Reasoning: Both `51703-45210` and `53522-11100` are complete part numbers

### 4.3 Mixed Context
When "/" appears in contexts with both full part numbers and contractions, evaluate each "/" independently based on immediately adjacent segments.

## 5. Digit Expansion Rules

When short digit sequences appear after a full part number (in contraction mode), apply suffix replacement based on digit count.

### 5.1 Single Digit (1 character)
**Rule**: Replace the last 1 digit of the previous part number

**Example**:
- Input: `21020-22954/5`
- Output: `21020-22954/21020-22955`

### 5.2 Two Digits (2 characters)
**Rule**: Replace the last 2 digits of the previous part number

**Example**:
- Input: `21020-22954/60`
- Output: `21020-22954/21020-22960`

### 5.3 Three or More Digits (3+ characters)
**Rule**: Treat as partial part number suffix; prepend the prefix from the previous part number

**Example**:
- Input: `21020-22954/960`
- Output: `21020-22954/21020-22960`

### 5.4 Full Replacement
**Rule**: When a contraction segment has the same number of digits as the suffix of the previous part number, replace the entire suffix

**Example**:
- Input: `21020-22954/26901` (both `22954` and `26901` are 5 digits)
- Output: `21020-22954/21020-26901`
- Subsequent contractions now use `26901` as the base

## 6. Special Symbols and Markers

### 6.1 Equality Marker (`=`)
Indicates equivalence between part numbers. Preserve in output to denote equivalence chains.

**Example**: `00603-26161=0B002-37160=0K9A2-37160`

### 6.2 Inequality Marker (`≠`, `≒≠`)
Indicates that a part number does **not** equal the reference part number.

**Rule**: Wrap the part number in `DNE={part_number}` (Does Not Equal)

**Example**:
- Input: `0K621-26161≠`
- Output: `DNE={0K621-26161}`

### 6.3 Uncertainty Marker (`=?`)
Indicates uncertainty about equivalence.

**Rule**: Preserve the marker

**Example**:
- Input: `21020-04912=?`
- Output: `21020-04912=?`

### 6.4 Approximately Equal (`≒`)
**Rule**: Preserve symbol, unless followed by the inequality sign, i.e. the combined markers `≒≠` occurs.

**Example**:
- Input: `53522-11100(narrower)≒≠`
- Output: `DNE={53522-11100}` (≒ is ignored, ≠ triggers DNE)

**Example**
- Input: `SS=0K9A2-20660 Y[SS=0K9A2-20660A na] / 35150-02600(smaller air inside hole)≒0K247-20660[SS=0K9A2-20660 Y[SS-20660A na]](bigger air inside hole) / SK=0K247-20660[SS=0K9A2-20660 Y[SS=0K9A2-20660A na]]/35150-02600/33000/33001/33010`
- Output: `SS=0K9A2-20660 Y[SS=0K9A2-20660A na], 35150-02600(smaller air inside hole)≒0K247-20660[SS=0K9A2-20660 Y[SS=0K9A2-20660A na]](bigger air inside hole) / SK=0K247-20660[SS=0K9A2-20660 Y[SS=0K9A2-20660A na]]/35150-02600/35150-33000/35150-33001/35150-33010`

## 7. Bracket Expansion with Context Inheritance

### 7.1 Shorthand in Brackets
When brackets contain prefixes (e.g., `SS`) but incomplete part numbers, expand using context.

**Rule**: Inherit the prefix portion from the immediately preceding part number in the same semantic group.

**Example**:
- Input: `52951-1G300[SS-2G000 Y]`
- Output: `52951-1G300[SS=52951-2G000 Y]`
- Reasoning: `SS-2G000` inherits prefix `52951-` from `52951-1G300`

### 7.2 Nested Brackets
Process brackets recursively from innermost to outermost.

**Example**:
- Input: `<SS=20910-4XA01<SS-4XA01A>>`
- Output: `SS=20910-4XA01,SS=20910-4XA01A`
- Reasoning: Inner bracket expands, outer cosmetic brackets removed

## 8. Output Format Requirements

### 8.1 Formatting Rules
- Replace contraction notation with explicit expanded part numbers
- Preserve all prefixes (e.g., `SS=`, `SK=`)
- Preserve all suffixes and annotations
- Use `=` to denote equivalence chains
- Use `/` to separate expanded contractions
- Use `DNE={}` for inequality

### 8.2 Response Format
- **Normal output**: Return only the inferred normalized string
- **Ambiguous cases**: Return `AMBIGUOUS: [reason]` with reason in fewer than 20 words

### 8.3 Ambiguity Criteria
Mark as ambiguous when:
- Contraction pattern is unclear (e.g., insufficient context for digit expansion)
- Multiple equally valid interpretations exist
- Part number format violates length constraints without clear resolution

## 9. Complete Examples

### Example 1: Simple Contraction
- **Input**: `SS=22410-23100 M / SK=22410-23100/23762/23800/23801`
- **Output**: `SS=22410-23100 M / SK=22410-23100/22410-23762/22410-23800/22410-23801`

### Example 2: Complex Multi-Segment
- **Input**: `21020-22954/60/26901/61/71`
- **Output**: `21020-22954/21020-22960/21020-26901/21020-26961/21020-26971`

### Example 3: Bracket with Expansion
- **Input**: `21020-22955[SS-26902 Y]`
- **Output**: `21020-22955[SS=21020-26902 Y]`

### Example 4: Inequality and Uncertainty
- **Input**: `21020-04911≠ / 21020-04912=?`
- **Output**: `DNE={21020-04911} / 21020-04912=?`

- **Input**: `cf. 0K551-10270(na) / 20910-4XA01B/C=?`
- **Output**: `cf. 0K551-10270(na) / {20910-4XA01B/20910-4XA01C}=?`

### Example 5: Stock Annotation
- **Input**: `21020-02591 in STK`
- **Output**: `21020-02591`

### Example 6: Cosmetic Brackets
- **Input**: `<SS=20920-26E01A>`
- **Output**: `SS=20920-26E01A`

### Example 7: Nested Expansion
- **Input**: `<SS=20910-4XA01<SS-4XA01A>> / 20910-4XA01C= by K`
- **Output**: `SS=20910-4XA01/SS=20910-4XA01A / 20910-4XA01C= by K`

### Example 8: Preserved Complex Structure
- **Input**: `P41432-03210(FR-OTR-BRG)= / 0K011-17933(na)=0K012-17933(na)= by P`
- **Output**: `P41432-03210(FR-OTR-BRG)= / 0K011-17933(na)=0K012-17933(na)= by P`

### Example 9: Multi-Component Assembly
- **Input**: `SS=52710-FD000-M / OTR-BRG=00317-33075[SS=52710-FD000-M] / INR-BRG=51720-11101=KKY01-33047=MB002-33047 / INR Seal=MG030-26154A, OTR Cap=0G030-26071`
- **Output**: `SS=52710-FD000 M / OTR-BRG=00317-33075[SS=52710-FD000 M] / INR-BRG=51720-11101=KKY01-33047=MB002-33047 / INR Seal=MG030-26154A, OTR Cap=0G030-26071`

### Example 10: Complex with DNE
- **Input**: `12345-67890=09876-54321=11234-12345A= / 52950-17000/24000/H1000/M1000= / 55951-3X300[SS-2G000 Y]= / 0K621-2X161≠ / Stud=00662-33042=0K993-33062B=01391-51161[SS=52712-25000-M] / Bolt=51752-07000[SS=52712-25000-M]=52755-2G000(shorter), -3A000,-3D000`
- **Output**: `12345-67890=09876-54321=11234-12345A= / 52950-17000/52950-24000/52950-H1000/52950-M1000= / 55951-3X300[SS=55951-2G000 Y]= / DNE={0K621-2X161} / Stud=00662-33042=0K993-33062B=01391-51161[SS=52712-25000 M] / Bolt=51752-07000[SS=52712-25000 M]=52755-2G000(shorter), 52755-3A000,52755-3D000`

### Example 11: Semantic Separation with DNE
- **Input**: `51703-45210= / 53522-11100[SS=43329-28050-Y](narrower)≒≠`
- **Output**: `51703-45210 / DNE={53522-11100[SS=43329-28050 Y](narrower)}`

### Example 12: Another complex one with DNE, ambiguity
- **Input**: `58215-291S0/58302-28A00/28A01/29A00/29A10/2CA00/2DA00/2DA10/2FA00/2FA01/2FA10≠ / 58302-[SS-29A10 M]=58302-2DA00[SS=58215-2D300 na]≠ / {58302-1CA00/10=1FE00=26A00/10/20/30/40=2EA00/30=2HA00=38A10/20/30/40=39A40=3AA00/20=3KA10/30/40/50/60}≠`
- **Output**: `DNE={58215-291S0/58302-28A00/58302-28A01/58302-29A00/58302-29A10/58302-2CA00/58302-2DA00/58302-2DA10/58302-2FA00/58302-2FA01/58302-2FA10} / DNE={[SS=58302-29A10 M]=58302-2DA00[SS=58215-2D300 na]} / DNE={58302-1CA00/58302-1CA10=58302-1FE00=58302-26A00/58302-26A10/58302-26A20/58302-26A30/58302-26A40=58302-2EA00/58302-2EA30=58302-2HA00=58302-38A10/58302-38A20/58302-38A30/58302-38A40=58302-39A40=58302-3AA00/58302-3AA20=58302-3KA10/58302-3KA30/58302-3KA40/58302-3KA50/58302-3KA60}`
- **Notes**: Note how this weird portion `58302-[SS-29A10 M]=58302-2DA00[SS=58215-2D300 na]≠` was rewritten to `DNE={[SS=58302-29A10 M]=58302-2DA00[SS=58215-2D300 na]}`. The problem-solving ideas behind this are 58302 cannot exist solely as a part number since it is a prefix. Therefore, the most likely application of the prefix is to the next suffix `29A10` in `[SS-29A10 M]`. The application of DNE here is actually ambiguous, because we cannot be sure that it truly applies to `58302-[SS-29A10 M]=58302-2DA00[SS=58215-2D300 na]` and not just `58302-2DA00[SS=58215-2D300 na]`. So we could have explained the reasoning and put `AMBIGUOUS` as a valid output as well.

### Example 13: Erroneous double slash `//`
- **Input**: `SP2033(134.4/77.3/17=04465-0K090/0K400/35250/35290/60270/YZZDB//4605A472/4605A481/MZ690355)`
- **Output**: `SP2033(134.4/77.3/17=04465-0K090/04465-0K400/04465-35250/04465-35290/04465-60270/04465-YZZDB/4605A472/4605A481/MZ690355)`
- **Notes**: Here the correct ignores the erroneous double slash `//` and performs expansion of part number suffixes. The 8 digit part numbers that follow `YZZDB` are valid part numbers, and we keep them as is (since they adhere to the definition that part numbers are 8-13 alphanumeric characters).

### Example 14: examples for dealing with `≒=` and `≒≠`
- **Input**: `28675-21010[SS-28020-Y]≒= / Flange Gasket=0K04R-13483≒≠ / 28764-36010[SS-28020-Y]≒≠`
- **Output**: `28675-21010[SS=28675-28020 Y]≒= / DNE={Flange Gasket=0K04R-13483} / DNE={28764-36010[SS=28764-28020 Y]}`

### Example 15:
- **Input**: `INR BRG=MB002-33047=KKY01-33047, OTR BRG=00317-33075[SS=52710-FD000-M], INR-Seal=MG030-26154A, OTR Cap=0G030-26071/MG003-26071`
- **Output**: `INR BRG=MB002-33047=KKY01-33047, OTR BRG=00317-33075[SS=52710-FD000 M], INR-Seal=MG030-26154A, OTR Cap=0G030-26071/MG003-26071`

### Example 16:
- **Input**: `0S093-41920-KIT(Piston seal size=23mm)≠`
- **Output**: `DNE={0S093-41920-KIT(Piston seal size=23mm)}`

### Example 17:

- **Input**: `SS=0K01S-55430E M`
- **Output**: `SS=0K01S-55430E M`

- **Input**: `0K01S-55430D`
- **Output**: `0K01S-55430D`

### Example 18: Seems that in many cases, if there are already 5 digit numbers followed by alphabet letters, then it is preferential to keep the 5 digits and then append the letters, as can be seen by the following input-output pairs.
- **Input**: `SS=0K03F-69120FXX Y / 0K00L-6912002=69120A02=69120B02= / 0K03F-691201B/5C/A1B/A5C/AB4/AC2/AL2/AUC/B1B/B4/B5C/BB4/BC2/BEB/BL2/BUC/C2/CXX/DXX/EXX/L2/UC [SS-69120FXX Y]= / 0K03F-69120AEB/ASQ/BSQ/EB/SQ=`
- **Output**: `"SS=0K03F-69120FXX Y / 0K00L-6912002=69120A02=69120B02= / 0K03F-691201B/0K03F-691205C/0K03F-69120A1B/0K03F-69120A5C/0K03F-69120AB4/0K03F-69120AC2/0K03F-69120AL2/0K03F-69120AUC/0K03F-69120B1B/0K03F-69120B4/0K03F-69120B5C/0K03F-69120BB4/0K03F-69120BC2/0K03F-69120BEB/0K03F-69120BL2/0K03F-69120BUC/0K03F-69120C2/0K03F-69120CXX/0K03F-69120DXX/0K03F-69120EXX/0K03F-69120L2/0K03F-69120UC [SS=0K03F-69120FXX Y]= / 0K03F-69120AEB/0K03F-69120ASQ/0K03F-69120BSQ/0K03F-69120EB/0K03F-69120SQ="`

- **Input**: `0K00L-6912002=69120A02=69120B02= / 0K03F-691201B/5C/A1B/A5C/AB4/AC2/AL2/AUC/B1B/B4/B5C/BB4/BC2/BEB/BL2/BUC/C2/CXX/DXX/EXX/L2/UC [SS-69120FXX Y]= / 0K03F-69120AEB/ASQ/BSQ/EB/SQ=`
- **Output**: `0K00L-6912002=0K00L-69120A02=0K00L-69120B02= / 0K03F-691201B/0K03F-691205C/0K03F-69120A1B/0K03F-69120A5C/0K03F-69120AB4/0K03F-69120AC2/0K03F-69120AL2/0K03F-69120AUC/0K03F-69120B1B/0K03F-69120B4/0K03F-69120B5C/0K03F-69120BB4/0K03F-69120BC2/0K03F-69120BEB/0K03F-69120BL2/0K03F-69120BUC/0K03F-69120C2/0K03F-69120CXX/0K03F-69120DXX/0K03F-69120EXX/0K03F-69120L2/0K03F-69120UC [SS=0K03F-69120FXX Y]= / 0K03F-69120AEB/0K03F-69120ASQ/0K03F-69120BSQ/0K03F-69120EB/0K03F-69120SQ=`

- **Input**: `0K03A-43400B = 0K011-43440(Master Cyl) + 0K03A-43550A(RSVR) / 0K03G-43400A/B = 0K011-43440(Master Cyl) + 0K03G-43550`
- **Output**: `0K03A-43400B = 0K011-43440(Master Cyl) + 0K03A-43550A(RSVR) / 0K03G-43400A/0K03G-43400B = 0K011-43440(Master Cyl) + 0K03G-43550/0K03G-43550A(RSVR)`

- **Input**: `0K077-72020/A / 0K018-72020/A[SS=0K01F-72020A Y]=0K077-72020/A[SS=0K07A-72020A Y]=`
- **Output**: `0K077-72020/0K077-72020A / 0K018-72020/0K018-72020A[SS=0K01F-72020A Y]=0K077-72020/0K077-72020A[SS=0K07A-72020A Y]=`

- **Input**: `0K552-59560/A`
- **Output**: `0K552-59560/0K552-59560A`

[//]: # (End of Example 18)

## 10. Implementation Guidelines

### 10.1 Processing Pipeline
1. **Tokenization**: Identify semantic segments separated by `/` based on length heuristics
2. **Bracket processing**: Handle cosmetic and semantic brackets
3. **Symbol interpretation**: Process `≠`, `=?`, `≒` markers
4. **Contraction expansion**: Apply digit expansion rules where applicable
5. **Normalization**: Apply hyphen rules for prefixes/suffixes
6. **Output construction**: Format according to specification

### 10.2 Confidence and Ambiguity
- Expand only when rules clearly apply
- When multiple interpretations are equally valid, mark as `AMBIGUOUS`
- Prioritize preserving original structure when expansion rules are unclear

### 10.3 Error Handling
- Invalid part number formats (not 10-12 characters) should be preserved as-is if context is unclear
- Malformed input should be marked `AMBIGUOUS` with brief explanation

## 11. Incorrect Inference Examples

### 11.1 Overview  
This section documents common inference errors resulting from violations of format rules, context inheritance boundaries, or improper proximity analysis. These serve as counterexamples for implementers when evaluating ambiguous or malformed sequences.

### 11.2 Example: Excessive Hyphenation and Cross-Prefix Expansion  

**Input:**  
52710-4F400[SS=52701-4FA40-Y]= / 53521-4H000= / SK=00647-26175/52701-4FA40/52703-44500/44520/44530/52710-4F400/P66198-03602 / INR-BRG=K9960-32011, INR-Seal=K99585-65903, OTR-Seal=0K672-26157 / 00603-27210≠  

**Incorrect Inference:**  
52710-4F400[SS=52701-4FA40 Y]= / 53521-4H000= / SK=00647-26175=00647-52701-4FA40=00647-52703-44500=00647-44520=00647-44530=00647-52710-4F400=P66198-03602 / INR-BRG=K9960-32011, INR-Seal=K99585-65903, OTR-Seal=0K672-26157 / DNE={00603-27210}

**Errors Identified:**
- Generated part numbers such as 00647-52701-4FA40 are invalid because part numbers may contain at most one hyphen and no more than 12 characters.  
- Context inheritance extended incorrectly across unrelated prefix domains (e.g., using 00647- for expansions related to 52703-44500).  
- Long-range inheritance violated proximity rules: expansions must be based on the nearest complete prefix (here, 52703-44500) instead of distant codes such as 00647-26175.  

**Correct Inference:**  
52710-4F400[SS=52701-4FA40 Y]= / 53521-4H000= / SK=00647-26175=52701-4FA40=52703-44500=52703-44520=52703-44530=52710-4F400=P66198-03602 / INR-BRG=K9960-32011, INR-Seal=K99585-65903, OTR-Seal=0K672-26157 / DNE={00603-27210}  

### 11.3 Rule Reminders  
- A valid part number contains a single hyphen and is 8–13 alphanumeric characters in total.  
- Prefix inheritance must not span different semantic clusters (e.g., from SK= to unrelated 52703- domains).  
- Proximity prioritization: use the spatially nearest complete part number to infer partial terms.  
- When ambiguity arises between multiple inheritance sources, mark the case **AMBIGUOUS** rather than overexpanding.

---

**End of Specification**