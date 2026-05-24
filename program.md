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
- You may add, rewrite, rename, or remove package files when experiments justify it.
- Do not preserve code or guidance just because it exists. Keep only behavior that earns its place in benchmark results.

The durable experiment state outside the package is limited to `results.tsv` and `experiment_notes.md`. Temporary one-off analysis commands or files are allowed when they help interpret completed jobs, but do not turn them into durable experiment artifacts.

## Read-Only Inputs

Use these as fixed context:

- `program.md`
- the active compressor package directory
- completed job summaries, token ledgers, compression traces, and verifier results under `jobs/`
- By consulting the task agent to resolve the historical records/tracks of each data is an important method to improve the compressor.

Treat `agent.py`, `context_compression/`, `scripts/`, `tests/`, Harbor tasks, verifiers, and benchmark data as fixed harness code. You may read harness files when needed to understand artifact formats or diagnose a blocker, but do not modify them during self-evolution. If the harness itself is blocked, report the blocker instead of patching around it in the compressor package.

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

The compressor must be deterministic, local Python and must return the fixed output format. It may use local helper modules and local compute libraries available in this repo. It must not hardcode task IDs, exact answers, exact verifier outputs, or one-off sample strings, and it must not use network calls, subprocesses, LLM calls, dynamic code execution, or filesystem mutation.

## Experiment Loop

Repeat this loop until the human interrupts:

Use only two active task splits:

- `tasks/smoke` for quick harness sanity checks.
- `tasks/dev` for formal self-evolution, comparison, keep/discard decisions, and `results.tsv` records.

1. Confirm the active benchmark is `spreadsheetbench`.
2. Read `results.tsv` and `experiment_notes.md` if present. Identify the best retained run for the same split without deleting, sorting, or rewriting any row.
3. Inspect concise evidence from completed jobs: verifier failures, token ledgers, sample solving history, compression traces, and logged compressor package snapshots.
4. Choose one falsifiable hypothesis. It may involve multiple coordinated package edits, but all edits should serve the same mechanism idea.
5. Append a concise "Before experiment" note to `experiment_notes.md` with the mechanism, prior evidence, hypothesis, and disconfirming signal.
6. Edit only `benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor/`.
7. Validate the compressor package:
   `uv run python scripts/validate_compressor.py benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor`
8. Run the benchmark in direct-compressor mode with a unique job name:
   `uv run python scripts/run_benchmark.py --tasks tasks/<split> --job-name spreadsheetbench-<split>-direct-<timestamp> --mode direct --benchmark spreadsheetbench`
9. Wait for the benchmark job to finish the full requested split. While the benchmark is running, avoid frequent model wakeups: prefer a shell-side wait/monitor or sleep for several minutes between checks, and only wake to inspect meaningful state changes or a terminal result. Failed, errored, or timed-out tasks count as failed tasks; they do not cancel the whole experiment.
10. Compute the complete result before any keep/discard decision: full `passed/total`, score, task input tokens, fallback rate, and job name.
11. Compare against the best retained run:
   `uv run python scripts/compare_results.py jobs/<candidate> --best jobs/<best>`
12. Decide keep or discard. On keep, commit only the active compressor package directory. On discard, revert only the active compressor package directory.
13. Append exactly one row to `results.tsv`, then append a concise "After experiment" note to `experiment_notes.md` with the job name, complete result, keep/discard decision, observed failure mode, experience/lesson, and next implication.
14. Repeat the loop.

### Loop Discipline

Run only one active experiment at a time. An experiment starts when you choose a hypothesis and edit the compressor package. It is not finished until the job has completed, full `passed/total` is known, `results.tsv` and `experiment_notes.md` are updated, and the package change has been kept or discarded.

Do not launch multiple benchmark jobs for different mechanisms at once. Do not abandon the current experiment because early results look weak. Do not start the next experiment, cleanup experiment, or alternative mechanism until the current experiment is fully closed.

If infrastructure prevents the benchmark job from finishing the requested split at all, do not switch to a new mechanism. Recover the environment and rerun the same experiment, or report the blocker if recovery is impossible.

During long-running benchmarks, do not spend model turns on tight polling. Use long wait intervals and compact status checks so request limits and context growth are reserved for analysis, final scoring, and the next hypothesis.

## Hypothesis Validation

Each experiment may test a small tweak or a broad mechanism, but it must name one hypothesis. A hypothesis is about the intended compression behavior, not about limiting the code diff to one line.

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

- benchmark score improves, or
- benchmark score is within 1 percentage point of the best retained run and task-agent input tokens drop by at least 10%.

Discard a compressor-package change if:

- benchmark score drops by more than 1 percentage point,
- token reduction is not meaningful,
- fallback rate exceeds 20%,
- compressor package validation fails,
- the change hardcodes task IDs, exact answers, exact verifier outputs, or one-off sample strings.

On keep, commit only the active compressor package directory. On discard, revert only the active compressor package directory and keep the run artifacts as learning signal.

Do not revert or rewrite `results.tsv` or `experiment_notes.md` when discarding a compressor change.

## Results Log

Log every experiment to `results.tsv` as an append-only tab-separated ledger which you can read too:

```text
commit	benchmark	split	mode	mechanism_family	score	passed	task_input_tokens	fallback_rate	status	description
```

Use `passed` as `passed/total`, where `passed` is the count of fully correct tasks and `total` is the total number of tasks in the completed benchmark job. Tasks that errored, timed out, or received zero reward count against the denominator instead of being omitted. Use `description` for the job name, concrete hypothesis, and the disconfirming signal if the run failed. Do not log private secrets or full task data.

Use `mechanism_family` for the broad direction under test. Never delete, reorder, deduplicate, truncate, replace, or summarize old rows.

## Experiment Notes

Keep `experiment_notes.md` as a concise append-only memory. Read it before choosing each new strategy. Write one "Before experiment" entry before editing and one "After experiment" entry after keep/discard. Prefer lessons from completed full-split jobs over live partial metrics. Do not log private secrets or full task data.

## Exploration Guidance

The initial compressor is not meant to be good. Treat it as a seed for self-evolution, not as a finished compression policy.

Use any academic, engineering, or cross-domain method that fits the fixed compressor contract. Useful idea sources include information retrieval, NLP, information theory, data mining, program analysis, database/query optimization, compiler pruning, heuristic search, bandits, cognitive task modeling, and spreadsheet-specific structure or formula reasoning. These are idea sources, not required categories.

Do not stay inside a familiar mechanism family when completed evidence suggests it is exhausted. Invent new families when justified by `results.tsv`, `experiment_notes.md`, task-agent trajectories, verifier failures, token ledgers, or compression traces.

Improve one general hypothesis per iteration. The hypothesis should be about reusable compression behavior, not about one exact task sample.

## NEVER STOP

After the experiment loop begins, keep running until the human interrupts, the target score is reached, or a real blocker prevents progress. If you run out of ideas, read `experiment_notes.md` and completed job evidence again, then form a new hypothesis instead of asking whether to continue.
