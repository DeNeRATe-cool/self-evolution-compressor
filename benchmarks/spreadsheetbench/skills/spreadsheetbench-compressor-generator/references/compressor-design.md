# Compressor Design Guidance

The generated compressor receives a payload with `instructions`, `input_items`, `token_budget`, `model`, `benchmark`, `generator_skill_root`, and `call_index`.

Implementation guidance:

- Treat `input_items` as the authoritative history list; preserve order for kept items.
- Preserve the first 160 characters of the first and last input item's `content`, `output`, or `text` value as contiguous substrings when compressing those protected items. Do not count role/type/name metadata toward this prefix.
- Build query terms from current instructions and the most recent history items.
- Mark items as protected when they contain task instructions, workbook paths, output paths, answer ranges, verifier feedback, recent tool results, traceback/error text, or save requirements.
- Score spreadsheet evidence with coordinate/range patterns, sheet names, path-like strings, formulas, headers, row/column labels, formatting words, date/number clues, and verifier/error markers.
- For very long worksheet dumps, split into lines or rows and keep the highest-scoring units plus any protected prefix and target-region headers.
- Return a concise `rationale` string and a conservative `risk_level`; use `medium` or `high` when dropping relevant-looking worksheet data.

Generated code should be deterministic, bounded, and pure Python using only the allowed standard-library imports.
