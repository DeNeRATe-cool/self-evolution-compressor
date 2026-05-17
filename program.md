# compression-skill-autoagent

You are a meta agent evolving a benchmark-specific **compressor generator skill**.

Your job is not to solve SpreadsheetBench tasks directly and not to hand-edit the generated compressor artifact. Your job is to improve the active generator skill so the builder agent can generate a better `compress(payload: dict) -> dict` context compressor for the fixed task-agent harness.

## Active Target

The only editable target is:

```text
benchmarks/spreadsheetbench/skills/spreadsheetbench-compressor-generator/
```

This directory is the work area. Keep it small and explicit:

- `SKILL.md` is the concise hub.
- `references/` contains focused guidance for compressor generation.
- `assets/output_schema.json` is the generated compressor output contract.
- `agents/openai.yaml` is optional metadata.
- Do not add `scripts/` to the active generator skill.

## Read-Only Inputs

Use these as fixed context:

- `program.md`
- `results.tsv` when it exists
- the active generator skill directory
- latest job summaries, token ledgers, compression traces, and verifier results under `jobs/`
- generated compressor manifests under `.generated/compressors/`

Treat `agent.py`, `context_compression/`, `scripts/`, `tests/`, Harbor tasks, verifiers, and benchmark data as black-box harness code. Do not modify them during self-evolution. If a command shows a harness blocker, stop and report the blocker instead of patching around it in the skill.

## Fixed Interfaces

The builder command reads the active generator skill and writes a generated compressor module.

The generated compressor must define:

```python
def compress(payload: dict) -> dict:
    ...
```

The returned dict must include:

- `compressed_input_items`
- `kept_item_ids`
- `dropped_item_ids`
- `summary_items`
- `rationale`
- `risk_level`

The generated compressor must be deterministic, pure Python, and safe: no file reads, network, subprocesses, LLM calls, unsafe imports, or sample-specific hardcoding.

## Experiment Loop

Repeat this loop until the human interrupts:

Use only two active task splits:

- `tasks/smoke` for quick harness sanity checks.
- `tasks/dev` for formal self-evolution, comparison, keep/discard decisions, and `results.tsv` records.

1. Confirm the active benchmark is `spreadsheetbench`.
2. Read `results.tsv` if present and identify the best retained run for the same split.
3. Inspect only concise evidence from the latest jobs: verifier failures, token ledgers, compression traces, and generated compressor manifests.
4. Choose one general generator-skill improvement that targets a repeated failure mode.
5. Edit only `benchmarks/spreadsheetbench/skills/spreadsheetbench-compressor-generator/`.
6. Validate the generator skill:
   `uv run python scripts/validate_skill.py --kind generator benchmarks/spreadsheetbench/skills/spreadsheetbench-compressor-generator`
7. Build the generated compressor:
   `uv run python scripts/build_compressor.py --benchmark spreadsheetbench --generator-skill-root benchmarks/spreadsheetbench/skills/spreadsheetbench-compressor-generator`
8. Validate the generated compressor:
   `uv run python scripts/validate_generated_compressor.py .generated/compressors/spreadsheetbench/latest/compressor.py`
9. Run the benchmark in generated-compressor mode with a unique job name:
   `uv run python scripts/run_benchmark.py --tasks tasks/<split> --job-name spreadsheetbench-<split>-generated-<timestamp> --mode generated --benchmark spreadsheetbench --generator-skill-root benchmarks/spreadsheetbench/skills/spreadsheetbench-compressor-generator`
10. Compare against the best retained run:
    `uv run python scripts/compare_results.py jobs/<candidate> --best jobs/<best>`
11. Keep or discard using the rules below.
12. Record every run in `results.tsv`.

## Baseline Rule

Before optimizing `tasks/dev`, record an identity baseline for `tasks/dev`:

```bash
uv run python scripts/run_benchmark.py --tasks tasks/dev --job-name spreadsheetbench-dev-identity-<timestamp> --mode identity --benchmark spreadsheetbench
```

Never use `tasks/smoke` for keep/discard decisions, and never compare runs across different splits.

## Keep / Discard Rules

Keep a generator-skill change if:

- success rate improves, or
- success rate is within 1 percentage point of the best retained run and task-agent input tokens drop by at least 10%.

Discard a generator-skill change if:

- success rate drops by more than 1 percentage point,
- token reduction is not meaningful,
- fallback rate exceeds 20%,
- generator skill validation fails,
- generated compressor validation fails,
- the change hardcodes task IDs, exact answers, exact verifier outputs, or one-off sample strings.

On keep, commit only the active generator skill directory. On discard, revert only the active generator skill directory and keep the run artifacts as learning signal.

## Results Log

Log every experiment to `results.tsv` as tab-separated values:

```text
commit	benchmark	split	mode	score	passed	task_input_tokens	compressor_tokens	fallback_rate	status	description
```

Use a short description of the general failure mode addressed. Do not log private secrets or full task data.

## Improvement Guidance

Prefer generator-skill changes that make the generated compressor preserve:

- input workbook paths and output workbook paths
- exact sheet names, answer ranges, cell coordinates, formulas, and formatting constraints
- current user request and artifact instructions
- recent workbook inspection commands and relevant tool results
- verifier mismatch coordinates, expected/actual values, and recalculation warnings
- table headers, row/column labels, boundary values, blanks, dates, merged-cell clues, and number formats

Prefer generated compressors that drop or summarize:

- repeated stdout/stderr
- stale exploratory commands
- duplicate worksheet dumps already summarized
- package installation logs
- repeated save confirmations
- sheets or ranges proven irrelevant by later evidence

Improve one general failure mode per iteration. If the exact failed sample disappeared, the change should still help SpreadsheetBench-style workbook editing tasks.

## NEVER STOP

NEVER STOP: Once the experiment loop has begun (after the initial setup), do NOT pause to ask the human if you should continue. Do NOT ask "should I keep going?" or "is this a good stopping point?". The human might be asleep, or gone from a computer and expects you to continue working indefinitely until you are manually stopped. You are autonomous. If you run out of ideas, think harder — read papers referenced in the code, re-read the in-scope files for new angles, try combining previous near-misses, try more radical architectural changes. The loop runs until the human interrupts you, period.

As an example use case, a user might leave you running while they sleep. If each experiment takes you ~5 minutes then you can run approx 12/hour, for a total of about 100 over the duration of the average human sleep. The user then wakes up to experimental results, all completed by you while they slept!
