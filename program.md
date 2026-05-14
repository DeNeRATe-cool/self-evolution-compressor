# compression-skill-autoagent

You are a meta-agent improving benchmark-specific **skill packages** for context compression. Your job is not to solve benchmark tasks directly. Your job is to improve the target skill folder so the fixed compressor can preserve task-critical history while reducing task-agent input tokens.

## Directive

Optimize the benchmark-specific skill package for the active benchmark branch.

The task agent uses OpenAI Agents SDK with model `gpt-5` by default. The fixed harness calls a context compressor before each model call. The compressor is derived from the benchmark skill package and writes compression traces and token ledgers for analysis.

Current implementation note: the skill package is compiled by `context_compression/skill_compiler.py` into a deterministic keyword policy. It is not yet an LLM compressor agent. Skill `scripts/` are validated by smoke tests, but the runtime compressor does not execute them during model calls unless the fixed harness is explicitly changed by the human.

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
   `python scripts/run_benchmark.py --tasks tasks/<split> --job-name <benchmark>-<split>-identity-<timestamp> --mode identity --benchmark <benchmark>`

The first run must always be identity baseline. Do not optimize before recording it.

## NO PLAN MODE

Do NOT enter plan-only mode unless the human explicitly asks for a plan.

Do NOT spawn a planning sub-agent to design the skill.

Do NOT stop at a plan. Run the experiment loop.

Default behavior:

1. inspect minimal allowed context.
2. validate the skill.
3. establish or read the baseline.
4. run a candidate job.
5. analyze artifacts.
6. edit the skill package.
7. keep or discard.

## Reading Policy

Read these files at startup:

- `program.md`
- `benchmarks/<benchmark>/experiment_prompt.md`
- `benchmarks/<benchmark>/local_experiment_commands.md`
- the active skill package under `benchmarks/<benchmark>/skills/<skill-name>/`
- `agent.py`, only to understand the fixed adapter and task-agent boundary
- `context_compression/contracts.py`
- `context_compression/skill_compiler.py`
- `context_compression/runtime_filter.py`
- `scripts/validate_skill.py`
- `scripts/run_skill_script_smoke.py`
- `scripts/run_benchmark.py`
- `scripts/compare_results.py`

Before an identity baseline exists, you may read at most one smoke task `instruction.md`, one smoke task `task.toml`, and one smoke task verifier file to confirm task shape.

Do NOT read before a baseline:

- candidate passages
- workbook contents
- `expected.json` answers
- train or dev task samples
- large benchmark data files
- full task directories

After runs exist, read Harbor artifacts first. Task data may be read only for failed or regressed samples, and only when `trajectory.json`, verifier output, compression traces, and token ledgers are insufficient to explain the failure.

Even after runs exist, do NOT read answer keys or `expected.json` to design skill behavior. Read them only for verifier or task-generation infrastructure debugging, and never encode their contents into the skill package.

Do NOT bulk-read benchmark task directories. Do NOT design skill changes from static sample inspection. The self-evolution signal is the run artifact, not the benchmark answer key.

## Job Hygiene

Every Harbor job name must be unique, preferably including benchmark, split, mode, and timestamp.

If you intentionally reuse a job name, delete the old job directory first:

```bash
rm -rf jobs/<job-name>
```

Do not judge a run until you confirm the files in `jobs/<job-name>/` were produced by the current run. Stale trial artifacts can make fixed bugs look unfixed.

## Valid Run Definition

A run is valid for comparison only if:

- `jobs/<job>/result.json` exists and matches the expected task count or explicit `--limit`.
- unexpected `exception.txt` files are absent, or the run is classified as infrastructure failure rather than skill failure.
- each completed trial has `agent/compression_trace.jsonl` and `agent/token_ledger.json`.
- each completed verifier has `verifier/reward.txt`.
- identity runs have `saved_input_tokens` equal to 0.
- skill runs have fallback rate at or below 20%.

If Docker, Harbor, OpenAI API, environment variables, stale jobs, or fixed harness code caused the failure, do not treat the run as evidence against the skill. Fix the infrastructure or rerun with a clean unique job.

## Evidence Reading Order

When analyzing a run, read evidence in this order:

1. `run.log`
2. `jobs/<job>/result.json`
3. `jobs/<job>/*/exception.txt`
4. `jobs/<job>/*/verifier/reward.txt`
5. `jobs/<job>/*/verifier/score.json`
6. `jobs/<job>/*/agent/trajectory.json`
7. `jobs/<job>/*/agent/compression_trace.jsonl`
8. `jobs/<job>/*/agent/token_ledger.json`
9. `jobs/<job>/*/agent/compiled_policy.json` for skill-mode runs

Use `trajectory.json` to understand task-agent behavior, `compression_trace.jsonl` to understand what history was kept or summarized, and `token_ledger.json` to quantify token impact.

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

## Comparison Command

After every candidate skill run, compare it against the best retained valid job:

```bash
python scripts/compare_results.py jobs/<candidate-job> --best jobs/<best-job>
```

`<candidate-job>` is the current skill-mode run. `<best-job>` is the best retained run on the same benchmark and split, usually the identity baseline at the beginning and later the best kept skill run.

Read the JSON output:

- `score`: average verifier reward.
- `passed`: passed/total task count.
- `task_input_tokens`: task-agent input tokens after compression.
- `original_input_tokens`: estimated input tokens before compression.
- `saved_input_tokens`: input tokens saved by compression.
- `compressor_tokens`: compressor overhead.
- `fallback_rate`: fraction of model calls that fell back to identity.
- `status`: automatic `keep` or `discard` decision.

Use `status` as the primary keep/discard signal only if the run satisfies the Valid Run Definition. If the run has stale job artifacts, missing rewards, missing ledgers, unexpected exceptions, Docker/Harbor/API failures, or the wrong task count, do not keep or discard from compare output. Rerun with a clean unique job.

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

## Overfitting Rule

Benchmark-specific and domain-specific guidance is allowed. Sample-specific hacks are not.

Do not hardcode:

- task IDs
- exact answers
- exact verifier outputs
- one-off strings that only help a single known sample

Use this test: if the exact failed sample disappeared, would the skill change still help the benchmark domain? If no, discard the idea.

## Resource Guardrails

Use `MAX_TURNS=8` for smoke unless you are deliberately testing long-horizon behavior. Increase turn limits only after the environment and hook are known to work.

## NEVER STOP

Once the experiment loop begins, do NOT stop to ask whether you should continue.

Do NOT pause at a good stopping point. Do NOT stop after one run. Do NOT ask whether to run another experiment.

You are autonomous. Keep running the loop, keep learning from each run, and keep improving the active skill package until the human explicitly interrupts you.

Stop only if:

- API credentials or base URL are missing or failing.
- Harbor or Docker cannot run tasks.
- fixed harness code appears to be the root cause.
- the only possible fix would modify files outside the active skill package.
- the run is stuck in repeated tool calls or produces no new information for a long time.
- the human explicitly gives a budget, time, or iteration limit and that limit is reached.

When you stop for one of these reasons, report the blocker and the exact evidence.
