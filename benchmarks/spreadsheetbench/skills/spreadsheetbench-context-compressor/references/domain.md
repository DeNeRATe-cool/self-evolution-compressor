# SpreadsheetBench Domain Notes

SpreadsheetBench tasks often hinge on exact artifacts rather than prose reasoning. The compressor should preserve:

- input workbook paths under `/task/files/`
- required output workbook paths
- sheet names and answer ranges
- cell coordinates mentioned by the verifier
- table headers and row labels
- formulas, number formats, dates, blanks, and merged-cell clues
- whether the task asks for values, formulas, layout, or formatting

Summaries should describe table shape and meaningful samples, not only say "large table omitted."

