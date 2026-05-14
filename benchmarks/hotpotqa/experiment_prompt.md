# HotpotQA Skill Evolution Prompt

Read the root `program.md`, then optimize only:

`benchmarks/hotpotqa/skills/hotpotqa-context-compressor/`

Goal: preserve multi-hop QA evidence while reducing task-agent input tokens. Do not modify the harness, verifiers, task data, or scripts. Establish identity baseline before skill-mode experiments.

Useful commands:

```bash
python scripts/validate_skill.py benchmarks/hotpotqa/skills/hotpotqa-context-compressor
python scripts/run_skill_script_smoke.py benchmarks/hotpotqa/skills/hotpotqa-context-compressor
python scripts/run_benchmark.py --tasks tasks/smoke --job-name hotpotqa-smoke-identity --mode identity --benchmark hotpotqa
python scripts/run_benchmark.py --tasks tasks/dev --job-name hotpotqa-dev-skill --mode skill --benchmark hotpotqa --skill-root benchmarks/hotpotqa/skills/hotpotqa-context-compressor
```

