---
name: spreadsheetbench-context-compressor
description: "Load when compressing SpreadsheetBench agent history to preserve workbook paths, sheet names, answer ranges, formulas, formatting constraints, verifier feedback, and critical cell samples while summarizing large spreadsheet dumps."
---

# SpreadsheetBench Context Compressor

## Workflow

1. Pin every input/output workbook path and the exact answer range.
2. Preserve sheet names, table headers, relevant row/column labels, formulas, and formatting requirements.
3. Preserve verifier errors, mismatched cell coordinates, and recalculation notes.
4. Summarize large workbook dumps into sheet dimensions, occupied ranges, headers, and representative rows.
5. Drop repeated stdout, redundant workbook inspections, installation logs, and exploratory branches already ruled out.

## Progressive Loading

- Read `references/domain.md` before compressing workbook inspection history.
- Read `references/gotchas.md` after verifier failure or formula/format mismatch.
- Read `references/examples.md` when tuning table-summary behavior.
- Use `scripts/summarize_range.py` for deterministic range/table summaries from JSON-like cell payloads.
- Use `assets/output_schema.json` as the expected compression-decision shape.

## Safety Rules

- Never drop the target answer range.
- Never drop output file path requirements.
- Never drop a verifier mismatch coordinate.
- Prefer exact cell values for boundary/header cells.
- Keep formulas verbatim when formulas, not values, are required.

