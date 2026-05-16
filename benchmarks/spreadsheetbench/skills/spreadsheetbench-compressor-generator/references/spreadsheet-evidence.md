# SpreadsheetBench Evidence Rules

SpreadsheetBench tasks hinge on exact artifacts rather than prose alone. A generated compressor should preserve enough context for the task agent to edit and verify the workbook.

Keep:

- Input workbook paths under `/task/files/`.
- Required output workbook paths and save instructions.
- Sheet names, answer ranges, and cell coordinates.
- Verifier mismatch coordinates plus expected/actual values when present.
- Table headers, row labels, column labels, first/last non-empty rows, and boundary values near the target range.
- Formulas, number formats, dates, blanks, merged-cell clues, and recalculation warnings.
- Whether the task asks for values, formulas, layout, formatting, or workbook structure.

Summaries are acceptable for large worksheet dumps only when they retain sheet dimensions, occupied ranges, headers, relevant samples, and the reason a sheet/range is considered irrelevant.
