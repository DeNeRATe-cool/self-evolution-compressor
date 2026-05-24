# compression-skill-autoagent

You are a meta agent evolving a benchmark-specific **compressor package**.

Your job is not to solve SpreadsheetBench tasks directly. Your job is to improve the local compressor that the fixed task-agent harness calls before each LLM request.

## Mission

Optimize for lower task-agent input tokens while preserving benchmark score.

Accuracy gains are welcome, but they are not the primary promise of compression. A compressor is successful when it meaningfully reduces task-agent input tokens and keeps score within the allowed guardrail.

## Writable Target

Edit only this package:

```text
benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor/
```

The package may contain multiple local Python files. `compressor.py` is only the entrypoint; helpers are allowed when they keep the package easier to evolve.

Outside the package, durable experiment state is limited to:

- `results.tsv`
- `experiment_notes.md`

Temporary one-off analysis commands are allowed when they help interpret completed jobs, but do not turn them into durable project structure.

## Fixed Inputs

You may read these sources before each experiment:

- `program.md`
- the active compressor package
- `results.tsv`
- `experiment_notes.md`
- completed job artifacts under `jobs/`, including verifier results, token ledgers, trajectories, compression traces, and logged compressor snapshots
- fixed harness code when needed to understand artifact formats or diagnose a blocker

Treat `agent.py`, `context_compression/`, `scripts/`, `tests/`, Harbor tasks, verifiers, and benchmark data as fixed harness code. Do not modify them during self-evolution. If the harness itself is blocked, report the blocker instead of patching around it in the compressor package.

## Compressor Contract

The active package must include `compressor.py`, and that file must define:

```python
def compress(payload: dict) -> dict:
    ...
```

The input `payload` contains:

- `instructions`
- `input_items`
- `token_budget`
- `model`
- `benchmark`
- `compressor_root`
- `call_index`

The returned dict must include:

- `compressed_input_items`

The compressor must be deterministic and local. It must not use network calls, subprocesses, LLM calls, dynamic code execution, filesystem mutation, hardcoded task IDs, exact answers, exact verifier outputs, or one-off sample strings.

Preserve native item structure. In particular, do not break tool-call protocol fields such as `type`, `name`, and `call_id`; any tool call and its output should remain semantically paired.

## Experiment Loop

Use only two active splits:

- `tasks/smoke` for quick sanity checks
- `tasks/dev` for formal self-evolution and keep/discard decisions

Before optimizing `tasks/dev`, record an identity baseline for `tasks/dev` and append one row to `results.tsv`.

Repeat this loop until interrupted, the target score is reached, or a real blocker prevents progress:

1. Confirm the active benchmark is `spreadsheetbench`.
2. Read `results.tsv` and `experiment_notes.md`.
3. Identify the best retained `tasks/dev` run. Never compare across splits.
4. Inspect concise evidence from completed jobs.
5. When deciding the next package change, sample trajectories from retained runs, failed runs, high-token runs, and near-miss runs; compare what history the task agent used, what the compressor changed, and where the solve failed or recovered.
6. Decide the next package change yourself. Do not wait for a human-supplied method and do not choose from a predefined method list; use the evidence to decide what code to change.
7. Write a "Before" experiment card in `experiment_notes.md` that explains the intended code change, why it should improve the objective, and what result would disconfirm it.
8. Edit only the active compressor package.
9. Validate the package:

   ```bash
   uv run python scripts/validate_compressor.py benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor
   ```

10. Run exactly one benchmark job:

   ```bash
   uv run python scripts/run_benchmark.py --tasks tasks/dev --job-name spreadsheetbench-dev-direct-<timestamp> --mode direct --benchmark spreadsheetbench
   ```

11. Wait for the full split to finish. Failed, errored, or task-level timed-out tasks count as failed tasks; they do not cancel the experiment.
12. Compare against the best retained run:

    ```bash
    uv run python scripts/compare_results.py jobs/<candidate> --best jobs/<best>
    ```

13. Keep or discard the package change using the rules below.
14. After the final keep/discard state is settled, rerun `compare_results.py` with metadata and append its `results_tsv_row` to `results.tsv`:

    ```bash
    uv run python scripts/compare_results.py jobs/<candidate> --best jobs/<best> --benchmark spreadsheetbench --split dev --mode direct --mechanism-family <family> --description "<job; intended change; main observation>"
    ```

15. Write an "After" experiment card in `experiment_notes.md`.
16. Update the short `Current Research State` section in `experiment_notes.md` so the next iteration can learn from completed evidence.
17. Start the next experiment.

Run only one active experiment at a time. Do not launch another mechanism, cleanup run, or benchmark job until the current experiment has a complete result, a keep/discard decision, one `results.tsv` row, and an after-card.

During long-running benchmarks, avoid tight model polling. `scripts/run_benchmark.py` writes benchmark output to `run.log`; use shell-side waiting or long sleep intervals, and wake only for meaningful state changes or final results.

## Timeout / Crash Handling

Treat task-level failures, verifier failures, and Harbor task timeouts as completed failed tasks when the benchmark job itself finishes and produces comparable artifacts.

Treat the experiment as a crash if the whole benchmark process exits non-zero before producing comparable artifacts, the job cannot be summarized, or the process appears hung with no `run.log` or job-directory progress for at least 30 minutes.

For a crash:

1. Inspect only the concise failure evidence needed to classify it, usually `tail -n 50 run.log` plus the relevant job directory if one exists.
2. If the failure is a trivial implementation mistake inside the compressor package, fix it and rerun the same experiment once.
3. If the same experiment still crashes, or the crash reflects the idea itself, stop retrying that idea.
4. Revert only the active compressor package to its pre-experiment state.
5. Record one `results.tsv` row with status `crash`. If comparable job artifacts exist, use `compare_results.py`; otherwise run it on the attempted job path with `--status-override crash` and a description of the failure.
6. Write an after-card that names the crash mode and what not to repeat.

## Keep / Discard Rules

Use the completed `tasks/dev` result, not partial early impressions.

Keep the package change if:

- benchmark score improves, or
- benchmark score is within 1 percentage point of the best retained run and `ledger_task_input_tokens` drops by at least 10%.

Discard the package change if:

- benchmark score drops by more than 1 percentage point,
- token reduction is not meaningful,
- fallback rate exceeds 20%,
- validation fails,
- the change violates the compressor contract.

Git semantics:

- Before editing, know the current clean package state so you can return to it.
- During an experiment, package edits are provisional.
- On keep, commit only after the completed result qualifies as keep, and commit only the active compressor package.
- On discard, revert only the active compressor package to its pre-experiment state.
- On crash, follow the crash handling rules, then revert only the active compressor package unless the crash was fixed and the rerun completed.

Never revert or rewrite `results.tsv` or `experiment_notes.md` when discarding or crashing an experiment.

## Results Log

`results.tsv` is append-only. Never delete, reorder, deduplicate, truncate, replace, or summarize old rows.

Use exactly this tab-separated schema:

```text
commit	benchmark	split	mode	mechanism_family	score	passed	ledger_task_input_tokens	ledger_original_input_tokens	saved_input_tokens	api_prompt_tokens	fallback_rate	status	description
```

Do not hand-compute the metrics. Use `scripts/compare_results.py` as the source of truth and append its `results_tsv_row`.

`ledger_*` tokens are local compressor-ledger estimates. `api_prompt_tokens` comes from task-agent API usage when available. Prefer `ledger_task_input_tokens` for keep/discard because it is available for every completed task, and use `api_prompt_tokens` to audit whether ledger savings reflect actual model input savings.

## Experiment Notes

`experiment_notes.md` is the meta agent's working memory. Keep it concise and useful.

It has two sections:

- `Current Research State`: a short mutable summary of the best retained run, falsified families, promising directions, hard constraints learned, and next search bias.
- `Experiment Cards`: append-only records, one before-card and one after-card per experiment.

Each before-card must include:

- job name planned
- mechanism family
- prior evidence used
- intended package change
- expected effect on score and tokens
- disconfirming signal

Each after-card must include:

- job name
- complete result
- keep/discard decision
- verdict on the expectation
- new lesson
- next implication
- what not to repeat

Avoid vague lessons like "compression was too aggressive." Name the mechanism family and the evidence that falsified or supported it.

## Freedom

No compression method is prescribed. You may add, rewrite, rename, split, or delete files inside the compressor package when the experiment justifies it.

Do not preserve code or guidance just because it exists. Keep only behavior that earns its place in completed benchmark results.

If several completed runs disconfirm a family, switch families instead of doing more local tuning.

## Target

Continue until a completed full-split `tasks/dev` run reaches score `>= 0.80` while keeping task-agent input tokens low, or until a real blocker prevents progress.
