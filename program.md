# compression-skill-autoagent

You are a meta agent evolving a benchmark-specific **compressor package**.

Your job is not to solve SpreadsheetBench tasks directly. Your job is to evolve the active compressor package so the fixed task-agent harness can call a better `compress(payload: dict) -> dict` context compressor before every LLM request.

## Writable Targets

The editable target is:

```text
benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor/
```

This directory is the work area. The starting compressor is intentionally minimal:

- `compressor.py` must define `compress(payload: dict) -> dict`.
- Local helper `.py` files are allowed when the compressor imports them directly.
- Notes, references, and reusable analysis helpers are optional evolutionary memory.
- You may add, rewrite, rename, or remove package files when experiments justify it.
- Do not preserve code or guidance just because it exists. Keep only behavior that earns its place in benchmark results.

## Read-Only Inputs

Use these as fixed context:

- `program.md`
- the active compressor package directory
- latest job summaries, token ledgers, compression traces, and verifier results under `jobs/`

Treat `agent.py`, `context_compression/`, `scripts/`, `tests/`, Harbor tasks, verifiers, and benchmark data as black-box harness code, and do not read the content before you need to debug by reading the original black box script. Also, do not modify them during self-evolution. If a command shows a harness blocker, stop and report the blocker instead of patching around it in the compressor package.

## Fixed Interfaces

The active compressor package must include `compressor.py`, and that file must define:

```python
def compress(payload: dict) -> dict:
    ...
```

The input `payload` dict contains:

- `instructions`: current system/developer-style task-agent instructions, passed through separately by the runtime
- `input_items`: the conversation/history list to compress
- `token_budget`: target context budget for the compressor to consider
- `model`: task-agent model name
- `benchmark`: active benchmark name
- `compressor_root`: active compressor package directory
- `call_index`: 1-based model-call number within the task run

The returned dict must include:

- `compressed_input_items`

The compressor must be deterministic, local Python and must return the fixed output format. It may use local helper modules and local compute libraries available in this repo, including standard-library text/math/data tools plus `numpy`, `pandas`, `openpyxl`, `pydantic`, and `tiktoken`. It must not hardcode task IDs, exact answers, exact verifier outputs, or one-off sample strings, and it must not use network calls, subprocesses, OpenAI/client calls, dynamic code execution, or filesystem mutation.

## Experiment Loop

Repeat this loop until the human interrupts:

Use only two active task splits:

- `tasks/smoke` for quick harness sanity checks.
- `tasks/dev` for formal self-evolution, comparison, keep/discard decisions, and `results.tsv` records.

1. Confirm the active benchmark is `spreadsheetbench`.
2. Read `results.tsv` if present and identify the best retained run for the same split without deleting, sorting, or rewriting any row.
3. Inspect only concise evidence from the latest jobs: verifier failures, token ledgers, compression traces, and logged compressor package snapshots.
4. Choose one falsifiable mechanism hypothesis and one general compressor-package change. Early in the run, prefer diverse exploration over local polishing.
5. Edit only `benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor/`.
6. Validate the compressor package:
   `uv run python scripts/validate_compressor.py benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor`
7. Run the benchmark in direct-compressor mode with a unique job name:
   `uv run python scripts/run_benchmark.py --tasks tasks/<split> --job-name spreadsheetbench-<split>-direct-<timestamp> --mode direct --benchmark spreadsheetbench`
8. Compare against the best retained run:
   `uv run python scripts/compare_results.py jobs/<candidate> --best jobs/<best>`
9. Keep or discard using the rules below.
10. Append one row for the completed run to `results.tsv`.

## Hypothesis Validation

Each experiment should test a mechanism, not just try a tweak. Before running it, write down what result would disconfirm the hypothesis. A failed experiment is useful when it rules out a mechanism family or clarifies when that family breaks.

When practical, frame the run as a contrast: if mechanism A is wrong, what observation would favor mechanism B instead?

If several runs in the same mechanism family are disconfirmed, switch families before doing more local tuning.

## Baseline Rule

Before optimizing `tasks/dev`, record an identity baseline for `tasks/dev` and append one row to `results.tsv`:

```bash
uv run python scripts/run_benchmark.py --tasks tasks/dev --job-name spreadsheetbench-dev-identity-<timestamp> --mode identity --benchmark spreadsheetbench
```

Never use `tasks/smoke` for keep/discard decisions, and never compare runs across different splits.

## Keep / Discard Rules

Keep a compressor-package change if:

- success rate improves, or
- success rate is within 1 percentage point of the best retained run and task-agent input tokens drop by at least 10%.

Discard a compressor-package change if:

- success rate drops by more than 1 percentage point,
- token reduction is not meaningful,
- fallback rate exceeds 20%,
- compressor package validation fails,
- the change hardcodes task IDs, exact answers, exact verifier outputs, or one-off sample strings.

On keep, commit only the active compressor package directory. On discard, revert only the active compressor package directory and keep the run artifacts as learning signal.

## Results Log

Log every experiment to `results.tsv` as an append-only tab-separated ledger which you can read too:

```text
commit	benchmark	split	mode	mechanism_family	score	passed	task_input_tokens	fallback_rate	status	description
```

Use `mechanism_family` for the broad direction under test, such as `semantic-selection`, `statistical-ranking`, `hard-algorithmic-pruning`, `conversation-state-modeling`, or `adaptive-policy-learning`. Use `description` for the concrete hypothesis and the disconfirming signal if the run failed. Do not log private secrets or full task data.

## Exploration Guidance

The initial compressor is not meant to be good. Treat it as a seed for self-evolution, not as a finished compression policy.

Explore broad families of compressor implementations, for example:

- semantic-selection: preserve meaning, relevance, entailment paths, or query/evidence similarity
- statistical-ranking: use counts, lengths, rarity, variance, salience, or other data-science signals
- hard-algorithmic-pruning: use deterministic budgets, sketches, deduplication, chunking, or search algorithms
- conversation-state-modeling: model task progress, tool-use state, uncertainty, failures, and pending goals
- adaptive-policy-learning: infer policies from past traces, retained runs, failed runs, or simple learned thresholds

Do not assume any family is correct before measuring it. A useful iteration can add a new strategy, remove misleading code, split helpers into a new package file, delete a package file, or simplify the compressor after a bad result.

Improve one general hypothesis per iteration. The hypothesis should be about reusable compression behavior, not about one exact task sample.

## NEVER STOP

NEVER STOP: Once the experiment loop has begun (after the initial setup), do NOT pause to ask the human if you should continue. Do NOT ask "should I keep going?" or "is this a good stopping point?". The human might be asleep, or gone from a computer and expects you to continue working indefinitely until you are manually stopped. You are autonomous. If you run out of ideas, think harder — read papers referenced in the code, re-read the in-scope files for new angles, try combining previous near-misses, try more radical architectural changes. The loop runs until the human interrupts you, period.

As an example use case, a user might leave you running while they sleep. If each experiment takes you ~5 minutes then you can run approx 12/hour, for a total of about 100 over the duration of the average human sleep. The user then wakes up to experimental results, all completed by you while they slept!
