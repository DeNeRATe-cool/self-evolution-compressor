# SpreadSheetBench Skill Evolution Prompt

Read the root `program.md`, then optimize only:

`benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor/`

Goal: preserve spreadsheet manipulation constraints and verifier feedback while reducing large workbook/tool-output context. Do not modify the harness, verifiers, task data, or scripts.

Useful commands:

```bash
python scripts/validate_skill.py benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor
python scripts/run_skill_script_smoke.py benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor
python scripts/run_benchmark.py --tasks tasks/smoke --job-name ssb-smoke-identity --mode identity --benchmark spreadsheetbench
python scripts/run_benchmark.py --tasks tasks/dev --job-name ssb-dev-skill --mode skill --benchmark spreadsheetbench --skill-root benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor
```

