---
name: spreadsheetbench-compressor-generator
description: "Load when generating a SpreadsheetBench context compressor that preserves workbook paths, sheet names, answer ranges, formulas, formatting constraints, verifier feedback, and critical cell samples while reducing large spreadsheet histories."
---

# SpreadsheetBench Compressor Generator

## Mission

Generate a single safe Python module with `compress(payload: dict) -> dict`.
The generated module runs inside the fixed harness and must decide which task-agent history items to keep, compress inside, summarize, or drop.

## Generation Procedure

1. Preserve exact current instructions, workbook input paths, output paths, answer ranges, verifier feedback, and recent tool results.
2. Preserve the first 160 characters of the first and last input item's `content`, `output`, or `text` field as contiguous text so harness validation can prove current context survived.
3. Score history items for SpreadsheetBench value: sheet names, cell/range coordinates, table headers, row/column labels, formulas, formats, blanks, dates, merged-cell clues, and verifier mismatch details.
4. Compress long relevant items inside the item by keeping workbook paths, target ranges, headers, boundary rows/columns, and the strongest coordinate/value/formula snippets.
5. Summarize weakly relevant worksheet dumps into sheet dimensions, occupied ranges, headers, representative rows, and known irrelevant sheets.
6. Drop repeated logs, package installation output, duplicate workbook inspections, and exploratory branches already ruled out.

## Progressive Loading

- Read `references/spreadsheet-evidence.md` for spreadsheet facts the generated compressor must protect.
- Read `references/compressor-design.md` for implementation rules and scoring guidance.
- Read `references/failure-modes.md` before changing retention or drop behavior.
- Use `assets/output_schema.json` as the exact generated compressor output contract.

## Hard Rules

- Generate runtime code only; do not generate code that reads files, imports this skill, calls LLMs, uses network, or shells out.
- Never hardcode task IDs, exact benchmark answers, verifier outputs, workbook filenames, or one-off sample strings.
- Prefer a higher token count over dropping workbook paths, answer ranges, formulas, verifier mismatches, or plausible target-region evidence.
