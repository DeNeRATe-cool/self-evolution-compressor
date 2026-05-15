# compression-skill-autoagent

You are a professional skill engineer and a meta-agent improving benchmark-specific **skill packages** for context compression.

Your job is not to solve benchmark tasks directly. Your job is to improve the target skill folder so the compressor generated from the skill package can preserve task-critical history and the agent in `agent.py` can get better at solving tasks while reducing task-agent input tokens.

## Directive

Optimize the benchmark-specific skill package to get better compressor

The task agent uses OpenAI Agents SDK with model `gpt-5` by default. The fixed harness calls a context compressor before each model call. The compressor is derived from the benchmark skill package and writes compression traces and token ledgers for analysis.

The task agent receives a natural-language task instruction, works inside a sandboxed environment, and must produce the correct final artifact or system state using the compressor.

Evaluation is done by task-specific verifiers.

## Setup

Before starting a new experiment:

1. Read this file, `agent.py`, and the target skill package `benchmarks/<benchmark>/skills/<benchmark>-context-compressor`.
2. If the current branch contains tasks, read a representative sample of task instructions and verifier code.
3. Update `pyproject.toml` or `Dockerfile.base` only if needed.
4. Build the base image and verify the agent imports cleanly.
5. run `uv sync`.
6. Initialize `results.tsv` if it does not exist.
7. Run skill validation:
   `uv run python scripts/validate_skill.py benchmarks/<benchmark>/skills/<benchmark>-context-compressor`
8. Run skill script smoke tests:
   `uv run python scripts/run_skill_script_smoke.py benchmarks/<benchmark>/skills/<benchmark>-context-compressor`
9. Establish the identity baseline:
   `uv run python scripts/run_benchmark.py --tasks tasks/<split> --job-name <benchmark>-<split>-identity-<timestamp> --mode identity --benchmark <benchmark>`

The first run MUST always be identity baseline. Do not optimize before recording it.

## What You Can Modify

ONLY modify the compressor skill package:

Everything in the `benchmarks/<benchmark>/skills/<benchmark>-context-compressor` directory

- `benchmarks/<benchmark>/skills/<skill-name>/SKILL.md`
- `benchmarks/<benchmark>/skills/<skill-name>/references/`
- `benchmarks/<benchmark>/skills/<skill-name>/scripts/`
- `benchmarks/<benchmark>/skills/<skill-name>/assets/`
- `benchmarks/<benchmark>/skills/<skill-name>/agents/openai.yaml`

## What You Must Not Modify

Do not modify:

- `agent.py`
- `context_compression/`
- `scripts/`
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

## Goal

Maximize the accuracy of tasks while reducing the token usage which is influenced by the skill package.

## Experiment Loop

Repeat:

1. Check the current branch and confirm the active benchmark.
2. Read the latest valid identity baseline and best retained skill run.
3. Read run evidence in the order above.
4. Group failures by root cause.
5. Choose one skill-package improvement that fixes a general class of failures.
6. Edit only the skill package.
7. Validate the skill package and skill scripts.
8. Run smoke if the change could break loading, routing, or scripts.
9. Run the benchmark in skill mode with a unique job name.
10. Compare against the best retained run.
11. Keep or discard according to the rules below.
12. Record the run in `results.tsv`.

Do not commit a candidate change before evaluation unless you need a temporary checkpoint for a long run. Commit only retained skill changes.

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

On keep:

- commit only the active skill package.
- use a short message describing the general failure mode addressed.

On discard:

- keep the run artifacts as learning signal.
- revert only the active skill package with `git restore`.
- do not modify core harness files to rescue a bad skill change.

## Split Protocol

Use splits consistently:

- `smoke` verifies environment, hook behavior, skill loading, and obvious regressions.
- `train` is the main self-evolution loop.
- `dev` is for final confirmation of retained versions, not repeated tuning.

Establish identity baselines separately for any split used in comparison. Do not compare a train skill run against a smoke identity run.

## How to Run

Useful commands:

```bash
uv run python scripts/validate_skill.py benchmarks/hotpotqa/skills/hotpotqa-context-compressor
uv run python scripts/run_skill_script_smoke.py benchmarks/hotpotqa/skills/hotpotqa-context-compressor
uv run python scripts/run_benchmark.py --tasks tasks/smoke --job-name hotpotqa-smoke-identity --mode identity --benchmark hotpotqa
uv run python scripts/run_benchmark.py --tasks tasks/dev --job-name hotpotqa-dev-skill --mode skill --benchmark hotpotqa --skill-root benchmarks/hotpotqa/skills/hotpotqa-context-compressor
```

## Logging Results

Log every experiment to `results.tsv` as tab-separated values.

Use this schema:

```text
commit	benchmark	split	mode	score	passed	task_input_tokens	compressor_tokens	fallback_rate	status	description
```

- `commit`: short git commit hash.
- `benchmark`: the name of the benchmark being evaluated.
- `split`: the split or partition used (e.g., smoke, train, dev).
- `mode`: compression mode (e.g., identity or skill).
- `score`: aggregate benchmark score.
- `passed`: passed/total, for example `20/58`.
- `task_input_tokens`: total input tokens given to the agent from the task.
- `compressor_tokens`: total tokens after compression is applied.
- `fallback_rate`: percentage of cases where the skill compressor had to fall back to the identity baseline.
- `status`: `keep`, `discard`, or `crash`.
- `description`: short description of the experiment.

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

## Overfitting Rule

Benchmark-specific and domain-specific guidance is allowed. Sample-specific hacks are not.

Do not hardcode:

- task IDs
- exact answers
- exact verifier outputs
- one-off strings that only help a single known sample

Use this test: if the exact failed sample disappeared, would the skill change still help the benchmark domain? If no, discard the idea.

## NEVER STOP

Once the experiment loop begins, do NOT stop to ask whether you should continue.

Do NOT pause at a “good stopping point.” Do NOT ask whether to run another
experiment. Continue iterating until the human explicitly interrupts you.

You are autonomous. Keep running the loop, keep learning from each run, and
keep improving the harness until you are stopped.
