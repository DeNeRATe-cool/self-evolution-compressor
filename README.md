## Quick Start

> 默认使用 Tuzi API，GPT-5.4 mini
>
> 目前包含 HotpotQA / SpreadSheetBench 分支实验

- 安装 [Codex CLI](https://developers.openai.com/codex/cli)

- 配置 Codex 实验隔离环境，隔开用户全局设置

  - `vim ~/.local/bin/codex-lab-init`，文件内容附末尾

  - `chmod +x ~/.local/bin/codex-lab-init`

  - 初始化：`codex-lab-init ./exp-hotpotqa gpt-5 https://api.tu-zi.com/v1`

  - 启动：

    ```
    cd ./exp-hotpotqa
    ./.codex-isolated/codex-clean
    ```

  - 长程自动实验：`./.codex-isolated/codex-clean-yolo`

- 下载 benchmark 数据

  ```
  python data_download/prepare_spreadsheetbench.py --source hf --split dev --output tasks/dev --smoke-size 5 --dev-size 500 --clean
  ```

- 创建初始镜像

  ```
  docker build -f Dockerfile.base -t compression-skill-base .
  ```

- 创建实验环境

  ```
  ./create_compression_skill_exp.sh <exp_id> --benchmark <benchmark_name> --api-key [sk-xxx]
  ```

- 开始实验：切换到实验目录，然后进行长程自动实验并给出 prompt

  ```
  Hi have a look at program.md and let's kick off a new experiment! # Claude Code
  /goal Follow program.md as the full specification. Run the eval-driven experiment loop until the benchmark score reaches at least 80%, while optimizing for token efficiency throughout. # Codex CLI
  /goal Follow program.md as the binding specification. Continuously evolve the SpreadsheetBench compressor until a completed full-split tasks/dev benchmark reaches at least 80% correctness while keeping task-agent input tokens low. Run exactly one experiment at a time. Before choosing each new compressor strategy, read results.tsv, experiment_notes.md, and concise evidence from completed jobs, then append a Before experiment note with the mechanism, prior evidence, hypothesis, and disconfirming signal. Modify only the active compressor package, validate it, run exactly one benchmark job, wait for the full requested split to finish, compute the complete score and passed/total, compare against the best retained run, decide keep or discard, commit only kept compressor-package changes or revert only discarded compressor-package changes, append exactly one complete row to results.tsv, and append an After experiment note with the job name, complete result, keep/discard decision, observed failure mode, experience/lesson, and next implication. Do not start another experiment, cleanup run, alternative mechanism, or new benchmark job until the current experiment has fully finished and both results.tsv and experiment_notes.md have been updated. Failed tasks count as failed items in passed/total; they do not cancel the whole experiment. Continue indefinitely until interrupted or until a completed full-split score is >= 0.80. # Codex Advice
  ```

## Appendix

```
# ~/.local/bin/codex-lab-init

#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   codex-lab-init <project_dir> [model] [base_url]
#
# Example:
#   codex-lab-init ./exp-hotpotqa gpt-5 https://api.tu-zi.com/v1

PROJECT_DIR="${1:-.}"
MODEL="${2:-gpt-5}"
BASE_URL="${3:-}"

if ! command -v codex >/dev/null 2>&1; then
  echo "ERROR: codex command not found. Please install Codex CLI first." >&2
  exit 1
fi

mkdir -p "$PROJECT_DIR"
cd "$PROJECT_DIR"

ROOT="$(pwd -P)"
REAL_HOME="${HOME}"

ISO_DIR="$ROOT/.codex-isolated"
CODEX_HOME_DIR="$ISO_DIR/codex-home"
FAKE_HOME_DIR="$ISO_DIR/fake-home"

mkdir -p "$CODEX_HOME_DIR" "$FAKE_HOME_DIR" "$FAKE_HOME_DIR/.agents/skills"

if [[ -z "$BASE_URL" ]]; then
  read -r -p "OPENAI_BASE_URL, e.g. https://api.tu-zi.com/v1: " BASE_URL
fi

read -r -s -p "OPENAI_API_KEY: " OPENAI_API_KEY
echo

if [[ -z "$OPENAI_API_KEY" ]]; then
  echo "ERROR: OPENAI_API_KEY is empty." >&2
  exit 1
fi

if [[ -z "$BASE_URL" ]]; then
  echo "ERROR: OPENAI_BASE_URL is empty." >&2
  exit 1
fi

if [[ ! -d "$ROOT/.git" ]]; then
  git init -q
fi

# 防止隔离环境进入 git
touch "$ROOT/.gitignore"
grep -qxF ".codex-isolated/" "$ROOT/.gitignore" || cat >> "$ROOT/.gitignore" <<'EOF'

# isolated Codex runtime
.codex-isolated/
EOF

cat > "$ISO_DIR/.env" <<EOF
export OPENAI_API_KEY='$OPENAI_API_KEY'
export OPENAI_BASE_URL='$BASE_URL'
export CODEX_MODEL='$MODEL'
export REAL_HOME_FOR_CODEX='$REAL_HOME'
EOF

chmod 600 "$ISO_DIR/.env"

cat > "$CODEX_HOME_DIR/config.toml" <<EOF
model = "$MODEL"
model_provider = "tuzi"

forced_login_method = "api"

model_reasoning_effort = "xhigh"

# 尽量避免从父目录/项目文档注入指令
project_root_markers = []
project_doc_fallback_filenames = []
project_doc_max_bytes = 0

approval_policy = "on-request"
sandbox_mode = "workspace-write"

[model_providers.tuzi]
name = "Tuzi"
base_url = "$BASE_URL"
env_key = "OPENAI_API_KEY"
wire_api = "responses"

[features]
hooks = false
plugin_hooks = false
memories = false
skill_mcp_dependency_install = false
goals = true

[memories]
use_memories = false
generate_memories = false

[sandbox_workspace_write]
network_access = true
writable_roots = [
  "$REAL_HOME/.cache",
  "$REAL_HOME/.config",
  "$REAL_HOME/.local",
  "$REAL_HOME/.npm",
  "$REAL_HOME/.pnpm-store",
  "$REAL_HOME/.yarn",
  "$REAL_HOME/.cargo",
  "$REAL_HOME/.rustup",
  "$REAL_HOME/.uv",
  "$REAL_HOME/go",
  "$REAL_HOME/Library/Caches",
  "$REAL_HOME/Library/Application Support/pnpm"
]

[shell_environment_policy]
inherit = "all"

[shell_environment_policy.set]
HOME = "$REAL_HOME"
EOF

cat > "$ISO_DIR/codex-clean" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

ISO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT="$(cd "$ISO_DIR/.." && pwd -P)"
CODEX_HOME_DIR="$ISO_DIR/codex-home"
FAKE_HOME_DIR="$ISO_DIR/fake-home"

if [[ ! -f "$ISO_DIR/.env" ]]; then
  echo "ERROR: missing $ISO_DIR/.env. Please run codex-lab-init again." >&2
  exit 1
fi

# shellcheck disable=SC1091
source "$ISO_DIR/.env"

export CODEX_HOME="$CODEX_HOME_DIR"
export HOME="$FAKE_HOME_DIR"
export OPENAI_API_KEY
export OPENAI_BASE_URL

mkdir -p "$CODEX_HOME" "$HOME/.agents/skills"

# 如果项目根目录自己存在这些东西，说明它们可能影响实验隔离，直接拒绝启动。
if [[ -d "$ROOT/.agents/skills" ]]; then
  echo "ERROR: $ROOT/.agents/skills exists and may be loaded as repo skills." >&2
  echo "Rename/remove it before running isolated Codex." >&2
  exit 2
fi

if [[ -f "$ROOT/AGENTS.md" || -f "$ROOT/AGENTS.override.md" ]]; then
  echo "ERROR: AGENTS.md or AGENTS.override.md exists in this project." >&2
  echo "Rename/remove it before running isolated Codex." >&2
  exit 3
fi

printf '%s' "$OPENAI_API_KEY" | codex login --with-api-key >/dev/null

cd "$ROOT"
exec codex "$@"
EOF

chmod +x "$ISO_DIR/codex-clean"

cat > "$ISO_DIR/codex-clean-yolo" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

ISO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT="$(cd "$ISO_DIR/.." && pwd -P)"
CODEX_HOME_DIR="$ISO_DIR/codex-home"
FAKE_HOME_DIR="$ISO_DIR/fake-home"

if [[ ! -f "$ISO_DIR/.env" ]]; then
  echo "ERROR: missing $ISO_DIR/.env. Please run codex-lab-init again." >&2
  exit 1
fi

# shellcheck disable=SC1091
source "$ISO_DIR/.env"

export CODEX_HOME="$CODEX_HOME_DIR"
export HOME="$FAKE_HOME_DIR"
export OPENAI_API_KEY
export OPENAI_BASE_URL

mkdir -p "$CODEX_HOME" "$HOME/.agents/skills"

if [[ -d "$ROOT/.agents/skills" ]]; then
  echo "ERROR: $ROOT/.agents/skills exists and may be loaded as repo skills." >&2
  exit 2
fi

if [[ -f "$ROOT/AGENTS.md" || -f "$ROOT/AGENTS.override.md" ]]; then
  echo "ERROR: AGENTS.md or AGENTS.override.md exists in this project." >&2
  exit 3
fi

printf '%s' "$OPENAI_API_KEY" | codex login --with-api-key >/dev/null

cd "$ROOT"

exec codex \
  -c 'approval_policy="never"' \
  -c 'sandbox_mode="danger-full-access"' \
  "$@"
EOF

chmod +x "$ISO_DIR/codex-clean-yolo"

cat <<EOF

Done.

Project: $ROOT
Model:   $MODEL
Base:    $BASE_URL

Start safe isolated Codex:

  cd "$ROOT"
  ./.codex-isolated/codex-clean

Start YOLO mode:

  cd "$ROOT"
  ./.codex-isolated/codex-clean-yolo

EOF
```

