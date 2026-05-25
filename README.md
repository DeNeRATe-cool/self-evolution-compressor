# Autoresearch-Lite Compression Skill

This branch is a small self-evolution workspace for SpreadsheetBench context compression. It keeps the harness thin: `agent.py` loads the active compressor package directly, and the meta agent owns validation, comparison, memory, and summaries by following `program.md`.

## Quick Start

Install Codex CLI, then prepare local tasks if needed:

```bash
python data_download/prepare_spreadsheetbench.py --source hf --split dev --output tasks/dev --smoke-size 5 --dev-size 500 --clean
```

Build the base image:

```bash
docker build -f Dockerfile.base -t compression-skill-base .
```

Create an experiment workspace:

```bash
./create_compression_skill_exp.sh 1 --benchmark spreadsheetbench --api-key sk-xxx
```

Start Codex inside the created workspace:

```bash
cd ~/Agent-lab/compression-evolve-lab/compression-skill-exp-spreadsheetbench-1
./.codex-isolated/codex-clean-yolo
```

Suggested prompt:

```text
/goal Follow program.md as the binding specification. Evolve only the SpreadsheetBench compressor package.

Keep the repository minimal, preserve benchmark score first, reduce task-agent input size second, and continue until score >= 0.80 or a real blocker prevents progress.

IMPORTANT:
- If results.tsv has no identity row, run and log the identity baseline before any compressor change.
- Use workspace-root memory/ for durable experiment memory. Create it if missing; do not store experiment memory under .codex-isolated/ or inside the compressor package.
- Before every new experiment, inspect prior results.tsv rows, job artifacts, trajectories, verifier outputs, compression traces, and memory/; record failure modes and reusable lessons.
- Run one full tasks/dev experiment at a time. After every completed, failed, invalid, kept, or discarded dev job, append exactly one row to results.tsv.
- Compute score over the full benchmark trial count, normally 500; missing verifier/reward.txt counts as reward 0.
- Run full dev jobs with --max-retries 3. After retries finish, inspect result.json and reward files. If n_errored_trials or missing rewards still exceed 5% of total, mark the row invalid, summarize the error modes in memory/, and rerun the same commit before comparing or changing the compressor. If the same commit repeatedly exceeds this threshold, stop as a real blocker.
- Commit candidate compressor changes before a full dev run, use that exact commit in results.tsv, then commit the result row and any memory/ updates after the run.
- Use status identity, keep, discard, invalid, or failed. If discarded, record the result and lesson first, then revert only the compressor package and commit the revert.
- Do not start the next compressor change while results.tsv, memory/, or git status are inconsistent.
```

## Minimal Contract

The active compressor is:

```text
benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor/compressor.py
```

It defines:

```python
def compress(payload: dict) -> list[dict]:
    return list(payload.get("input_items") or [])
```

`agent.py` calls this function before every model request when `COMPRESSOR_ROOT` is set. Benchmark runs can be launched directly:

```bash
COMPRESSOR_ROOT=benchmarks/spreadsheetbench/compressors/spreadsheetbench-compressor \
COMPRESSOR_BENCHMARK=spreadsheetbench \
uv run harbor run -p tasks/dev -n 20 --max-retries 3 \
  --agent-import-path agent:AutoAgent -o jobs --job-name spreadsheetbench-dev-001
```
