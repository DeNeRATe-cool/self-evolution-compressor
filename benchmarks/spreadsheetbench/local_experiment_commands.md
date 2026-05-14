# SpreadSheetBench Local Experiment Commands

| Command | 释义 |
| --- | --- |
| `git checkout benchmark/spreadsheetbench` | 切换到 SpreadSheetBench benchmark 分支。 |
| `uv sync` | 安装/同步本地 Python 依赖。 |
| `set -a; source .env; set +a` | 加载 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL` 等环境变量。 |
| `export UV_BIN="$(command -v uv)"` | 让 `scripts/run_benchmark.py` 内部调用同一个 `uv`。 |
| `docker build -f Dockerfile.base -t compression-skill-base .` | 构建 Harbor task 环境依赖的基础镜像。 |
| `uv run python -m unittest discover -s tests` | 运行核心 compression hook 和 skill loader 单元测试。 |
| `uv run python -m compileall agent.py context_compression scripts tests` | 检查核心 Python 文件语法。 |
| `uv run python scripts/validate_skill.py benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor` | 校验 SpreadSheetBench skill package 结构。 |
| `uv run python scripts/run_skill_script_smoke.py benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor` | 校验 SpreadSheetBench skill package 内脚本的 JSON stdin/stdout 接口。 |
| `uv run python -c 'import os; from openai import OpenAI; client=OpenAI(api_key=os.environ["OPENAI_API_KEY"], base_url=os.environ["OPENAI_BASE_URL"]); resp=client.responses.create(model=os.environ.get("OPENAI_MODEL","gpt-5"), input="Reply with exactly: ok", max_output_tokens=16); print(resp.id)'` | 直接测试 `.env` 中的 OpenAI API 配置是否可用。 |
| `rm -rf jobs/spreadsheetbench-smoke-identity` | 复用旧 job 名前先删除旧 Harbor 结果目录。 |
| `export MAX_TURNS=8` | 限制 task agent 轮数，降低 smoke 阶段长循环风险。 |
| `export JOB=spreadsheetbench-smoke-identity-$(date +%Y%m%d-%H%M%S)` | 生成唯一 identity job 名，避免 Harbor 复用旧 `jobs/<job>` 结果。 |
| `uv run python scripts/run_benchmark.py --tasks tasks/smoke --job-name "$JOB" --mode identity --benchmark spreadsheetbench --concurrency 1 --limit 1` | 跑 1 个 SpreadSheetBench identity 端到端 smoke。 |
| `uv run python scripts/compare_results.py "jobs/$JOB"` | 汇总该 identity smoke 的成功率和 token。 |
| `export BASE_JOB=spreadsheetbench-smoke-identity-$(date +%Y%m%d-%H%M%S)` | 生成唯一 smoke identity baseline job 名。 |
| `uv run python scripts/run_benchmark.py --tasks tasks/smoke --job-name "$BASE_JOB" --mode identity --benchmark spreadsheetbench --concurrency 2` | 跑完整 5 样本 SpreadSheetBench smoke identity baseline。 |
| `export SKILL_JOB=spreadsheetbench-smoke-skill-$(date +%Y%m%d-%H%M%S)` | 生成唯一 smoke skill job 名。 |
| `uv run python scripts/run_benchmark.py --tasks tasks/smoke --job-name "$SKILL_JOB" --mode skill --benchmark spreadsheetbench --skill-root benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor --concurrency 2` | 跑完整 5 样本 SpreadSheetBench skill 压缩 smoke。 |
| `uv run python scripts/compare_results.py "jobs/$SKILL_JOB" --best "jobs/$BASE_JOB"` | 比较 smoke skill 与 identity baseline。 |
| `export TRAIN_BASE=spreadsheetbench-train-identity-$(date +%Y%m%d-%H%M%S)` | 生成唯一 train identity baseline job 名。 |
| `uv run python scripts/run_benchmark.py --tasks tasks/train --job-name "$TRAIN_BASE" --mode identity --benchmark spreadsheetbench --concurrency 4` | 跑 SpreadSheetBench train split identity baseline。 |
| `export TRAIN_SKILL=spreadsheetbench-train-skill-$(date +%Y%m%d-%H%M%S)` | 生成唯一 train skill job 名。 |
| `uv run python scripts/run_benchmark.py --tasks tasks/train --job-name "$TRAIN_SKILL" --mode skill --benchmark spreadsheetbench --skill-root benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor --concurrency 4` | 跑 SpreadSheetBench train split skill 压缩实验。 |
| `uv run python scripts/compare_results.py "jobs/$TRAIN_SKILL" --best "jobs/$TRAIN_BASE"` | 对 train skill 实验做 keep/discard 判断。 |
| `git status --short` | 检查 meta-agent 是否只改了 skill package。 |
| `git diff -- benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor` | 查看本轮 skill package 变更。 |
| `git diff --name-only | grep -v '^benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor/'` | 检查是否有越界修改。 |
| `uv run python scripts/validate_skill.py benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor && uv run python scripts/run_skill_script_smoke.py benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor` | 每轮自进化修改后的固定校验。 |
| `git add benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor && git commit -m "evolve spreadsheetbench compression skill"` | keep 时提交本轮 SpreadSheetBench skill 变更。 |
| `git restore benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor` | discard 时丢弃未提交的 SpreadSheetBench skill 变更。 |
| `export DEV_SKILL=spreadsheetbench-dev-skill-$(date +%Y%m%d-%H%M%S)` | 生成唯一 dev skill job 名。 |
| `uv run python scripts/run_benchmark.py --tasks tasks/dev --job-name "$DEV_SKILL" --mode skill --benchmark spreadsheetbench --skill-root benchmarks/spreadsheetbench/skills/spreadsheetbench-context-compressor --concurrency 4` | 对保留版本跑 SpreadSheetBench dev split 最终确认。 |
