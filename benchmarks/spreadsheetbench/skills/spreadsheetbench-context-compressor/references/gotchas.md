# SpreadsheetBench Compression Gotchas

- Do not drop blank-cell requirements; blanks are often part of the expected answer.
- Do not drop output paths after files are created; later verification still depends on them.
- Do not summarize formulas into natural language if the output workbook needs formulas.
- Do not drop LibreOffice recalculation failures or warnings.
- Do not keep entire worksheet dumps when a range summary plus headers and boundary values is enough.
- If verifier reports `Value difference at X`, keep coordinate `X`, expected/actual values if known, and the code path that wrote it.

