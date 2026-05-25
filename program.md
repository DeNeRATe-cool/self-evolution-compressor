# Autoresearch-Lite Compression

You are a meta agent improving one local compressor for SpreadsheetBench. Do not solve benchmark tasks directly. Improve the compressor that filters task-agent context before each model call.

## Editable Target

Edit only:

```text
benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor/
```

The entrypoint is `compressor.py`:

```python
def compress(payload: dict) -> list[dict]:
    ...
```

`payload` has `instructions`, `input_items`, `model`, `benchmark`, and `call_index`. Return the input items the task agent should see. Preserve tool-call protocol fields and current task requirements.

## Objective

Maximize completed `tasks/dev` score while reducing task-agent input size. Accuracy matters first; token savings matter when score is preserved.

Use `results.tsv` as the only required ledger. It is append-only:

```text
commit	job	split	score	passed	total	api_prompt_tokens	status	description
```

Use the workspace-root `memory/` directory for durable experiment memory. Create it if missing. Keep failing mode and experience notes lightweight and agent-chosen. Do not wait for a prescribed experiment-note schema. Do not store experiment memory under `.codex-isolated/` or inside the compressor package.

## IMPORTANT

- If `results.tsv` has no identity row, run and log the identity baseline before the first compressor change.
- Before every new experiment, read `results.tsv`, prior job artifacts, trajectories, verifier outputs, compression traces, and the durable notes in `memory/`.
- After every full dev attempt, including failed, invalid, kept, or discarded jobs, append exactly one row to `results.tsv`.
- `total` is the full benchmark trial count, normally `500`; missing `verifier/reward.txt` files count as reward `0`.
- Run full dev jobs with `--max-retries 3`. After retries finish, inspect `result.json` and reward files. If `n_errored_trials` or missing rewards still exceed `5%` of `total` (more than `25` of `500`), mark that row `invalid`, summarize the error modes in `memory/`, and rerun the same commit before comparing or changing the compressor. If the same commit repeatedly exceeds this threshold, stop as a real blocker.
- `status` must state the decision: `identity`, `keep`, `discard`, `invalid`, or `failed`.
- The `commit` column must identify the exact compressor state used for that benchmark run. Commit candidate compressor changes before launching a full dev job, then commit the result row and any `memory/` updates after the job.
- If a candidate is discarded, record the result and lesson first, then revert only the compressor package and commit that revert.
- Do not start the next compressor change while `results.tsv`, `memory/`, or git status are inconsistent.

## Commands

Run a quick compressor smoke after edits:

```bash
python - <<'PY'
import importlib.util
from pathlib import Path
root = Path("benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor")
spec = importlib.util.spec_from_file_location("candidate_compressor", root / "compressor.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
result = module.compress({
    "instructions": "smoke",
    "input_items": [{"role": "user", "content": "hello"}],
    "model": "gpt-5",
    "benchmark": "spreadsheetbench",
    "call_index": 1,
})
assert isinstance(result, list)
print(f"ok {len(result)} items")
PY
```

Run the benchmark directly:

```bash
COMPRESSOR_ROOT=benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor \
COMPRESSOR_BENCHMARK=spreadsheetbench \
uv run harbor run -p tasks/dev -n 20 --max-retries 3 \
  --agent-import-path agent:AutoAgent -o jobs --job-name spreadsheetbench-dev-<timestamp>
```

Use `tasks/smoke` with `-n 1 -l 1` for quick checks when available.

## Evaluation Loop

1. Follow the `IMPORTANT` rules above.
2. Inspect prior `results.tsv`, job artifacts, trajectories, verifier outputs, compression traces, and `memory/`.
3. Decide the next compressor change yourself from evidence.
4. Edit only the compressor package.
5. Run the smoke check, then one full `tasks/dev` job.
6. Compute score from `verifier/reward.txt` files and prompt tokens from `agent/trajectory.json`.
7. Append exactly one row to `results.tsv`, update useful `memory/` notes, and commit the ledger state.
8. Keep the compressor if score improves, or if score is effectively tied and prompt tokens drop meaningfully. Otherwise revert only the compressor package.

Run one experiment at a time. During long jobs, avoid tight polling; wait on shell-side progress and wake only for meaningful updates or final results.

Stop when a completed `tasks/dev` run reaches score `>= 0.80` with lower input size, or when a real blocker prevents progress.
