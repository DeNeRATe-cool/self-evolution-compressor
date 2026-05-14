# compression-skill-autoagent

You are a meta-agent improving benchmark-specific **skill packages** for context compression. Your job is not to solve benchmark tasks directly. Your job is to improve the target skill folder so the fixed compressor can preserve task-critical history while reducing task-agent input tokens.

## Directive

Optimize the benchmark-specific skill package for the active benchmark branch.

The task agent uses OpenAI Agents SDK with model `gpt-5` by default. The fixed harness calls a context compressor before each model call. The compressor is derived from the benchmark skill package and writes compression traces and token ledgers for analysis.

## What You Can Modify During Benchmark Evolution

Only modify the active benchmark skill package:

- `benchmarks/<benchmark>/skills/<skill-name>/SKILL.md`
- `benchmarks/<benchmark>/skills/<skill-name>/references/`
- `benchmarks/<benchmark>/skills/<skill-name>/scripts/`
- `benchmarks/<benchmark>/skills/<skill-name>/assets/`
- `benchmarks/<benchmark>/skills/<skill-name>/agents/openai.yaml`

## What You Must Not Modify During Benchmark Evolution

Do not modify:

- `agent.py`
- `context_compression/`
- `scripts/`
- `Dockerfile.base`
- `pyproject.toml`
- Harbor tasks, verifiers, or benchmark data generators

If a core bug blocks the experiment, stop and report the blocker instead of patching around it in the skill.

## What Makes A Good Skill

Skill quality matters more than prompt length.

- A skill is a folder, not one Markdown file.
- `SKILL.md` is the hub: keep it short, procedural, and explicit about when to read each spoke file.
- The `description` is the routing trigger. Prefer `Load when...`; keep it short and specific.
- Move heavy domain knowledge, examples, gotchas, and negative cases into `references/`.
- Use `scripts/` only for deterministic routines an agent would otherwise rewrite repeatedly.
- Use `assets/` for schemas or templates consumed by the compressor.
- Do not create README, changelog, experiment logs, or human-facing clutter inside a skill.
- Every token must earn its keep: if removing a sentence would not change behavior, delete it.
- Improve one general failure mode per iteration.

## Setup

Before the first experiment on a benchmark branch:

1. Read this file, `agent.py`, and the target skill package.
2. Run skill validation:
   `python scripts/validate_skill.py benchmarks/<benchmark>/skills/<skill-name>`
3. Run skill script smoke tests:
   `python scripts/run_skill_script_smoke.py benchmarks/<benchmark>/skills/<skill-name>`
4. Establish the identity baseline:
   `COMPRESSOR_MODE=identity python scripts/run_benchmark.py --tasks tasks --job-name baseline --mode identity --benchmark <benchmark>`

The first run must always be identity baseline. Do not optimize before recording it.

## Experiment Loop

Repeat:

1. Read `jobs/<job>/result.json`, failed task trajectories, verifier logs, `compression_trace.jsonl`, and `token_ledger.json`.
2. Group failures by root cause.
3. Choose one skill-package improvement that fixes a class of failures.
4. Edit only the skill package.
5. Validate skill package and scripts.
6. Commit the change.
7. Run the benchmark in skill mode.
8. Compare against the best retained run.
9. Keep or discard according to the rules below.
10. Record the run in `results.tsv`.

## Keep / Discard Rules

Primary constraint: success rate must not drop meaningfully.

Keep if:

- success rate improves, or
- success rate is within 1 percentage point of the best run and task-agent input tokens drop by at least 10%.

Discard if:

- success rate drops by more than 1 percentage point,
- task-agent input tokens do not drop meaningfully,
- fallback rate exceeds 20%,
- skill validation fails,
- script smoke tests fail,
- the change only hardcodes a task-specific answer.

## Logging

Use this `results.tsv` schema:

```text
commit	benchmark	split	mode	score	passed	task_input_tokens	compressor_tokens	fallback_rate	status	description
```

## Failure Analysis

Prefer skill changes that preserve missing information:

- task instruction and output contract
- current user request
- recent actions and tool results
- verifier errors
- file paths, sheet names, answer ranges, evidence passages
- unresolved assumptions and risks

Prefer dropping or summarizing:

- repeated stdout/stderr
- stale exploratory commands
- large dumps already summarized
- irrelevant candidates
- progress chatter

## References

The project follows the skill-folder principles described in Perplexity's skill design article and the local Codex `skill-creator` guidance: concise hub, progressive disclosure, deterministic scripts for fragile repeated steps, and evaluation-driven maintenance.
