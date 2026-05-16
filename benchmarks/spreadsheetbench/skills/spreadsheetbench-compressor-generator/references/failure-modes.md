# Failure Modes

Avoid these compressor mistakes:

- Dropping the target answer range or output workbook path after the file is created.
- Losing verifier feedback, especially `Value difference at X`, expected/actual values, formula mismatches, formatting mismatches, or recalculation warnings.
- Summarizing formulas into natural language when the output workbook needs formulas.
- Dropping blank-cell requirements; blanks may be part of the expected answer.
- Keeping entire worksheet dumps when a compact summary with headers, dimensions, and boundary values is enough.
- Dropping sheet names or row/column labels that distinguish similar tables.
- Reporting low risk after dropping multiple relevant-looking worksheet ranges.
