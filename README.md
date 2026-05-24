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
/goal Follow program.md as the binding specification. Evolve only the SpreadsheetBench compressor package. Own the smoke checks, benchmark runs, result comparison, append-only results.tsv logging, and any lightweight memory files you find useful; before each new change, inspect prior results.tsv rows, job artifacts, trajectories, verifier outputs, compression traces, and your own notes to record failure modes and reusable lessons. Keep the repository minimal, run one full tasks/dev experiment at a time, preserve benchmark score first, reduce task-agent input size second, and continue until score >= 0.80 or a real blocker prevents progress.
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
uv run harbor run -p tasks/dev -n 20 --agent-import-path agent:AutoAgent -o jobs --job-name spreadsheetbench-dev-001
```
