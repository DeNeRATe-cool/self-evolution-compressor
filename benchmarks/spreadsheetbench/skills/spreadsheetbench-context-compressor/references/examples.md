# SpreadsheetBench Compression Examples

## Keep

- `Answer position: 'Sheet1'!H2:J19`
- `/task/files/1_312-46_output.xlsx`
- `Value difference at H7`
- Table headers and first/last non-empty rows near the target range.

## Summarize

- Full `openpyxl` worksheet dumps.
- Repeated `ls /task/files` output after paths are known.
- Long DataFrame previews after key headers and dimensions are captured.

## Drop

- Package installation logs that do not affect workbook manipulation.
- Repeated successful save confirmations.
- Exploratory commands for sheets that were later proven irrelevant.

