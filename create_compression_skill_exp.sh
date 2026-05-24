#!/usr/bin/env bash
# Create a small autoresearch-style compressor evolution workspace.
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
Usage:
  create_compression_skill_exp.sh --benchmark <name> --api-key <key> <exp_id>
  create_compression_skill_exp.sh <exp_id> --benchmark <name> --api-key <key>

Options:
  --benchmark <name>  Benchmark directory to copy, for example spreadsheetbench.
  --api-key  <key>    API key for codex-lab-init (or set CODEX_API_KEY/OPENAI_API_KEY).
  --model    <model>  Model name passed to codex-lab-init (default: gpt-5.4-mini).
  --api-base <url>    API base URL passed to codex-lab-init (default: https://api.tu-zi.com/v1).
  --force             Remove an existing destination before initializing.

Environment:
  COMPRESSOR_SRC       Source repo path (default: ~/Agent-lab/compression-skill).
  COMPRESSOR_EXP_ROOT  Experiment root path (default: ~/Agent-lab/compression-evolve-lab).
  PYPI_INDEX_URL       Package index for uv/pip inside the experiment.
  PYPI_FILE_HOST       Optional package file mirror for uv.lock URL rewriting.
EOF
}

BENCHMARK=""
EXP_ID=""
API_KEY="${CODEX_API_KEY:-${OPENAI_API_KEY:-}}"
MODEL="gpt-5.4-mini"
API_BASE="https://api.tu-zi.com/v1"
FORCE=0
PYPI_INDEX_URL="${PYPI_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
PIP_INDEX_URL="${PIP_INDEX_URL:-${PYPI_INDEX_URL}}"
UV_DEFAULT_INDEX="${UV_DEFAULT_INDEX:-${PYPI_INDEX_URL}}"
PIP_DEFAULT_TIMEOUT="${PIP_DEFAULT_TIMEOUT:-180}"
PIP_RETRIES="${PIP_RETRIES:-10}"
UV_HTTP_TIMEOUT="${UV_HTTP_TIMEOUT:-180}"
PYPI_FILE_HOST="${PYPI_FILE_HOST:-}"
RESULTS_HEADER="commit	job	split	score	passed	total	api_prompt_tokens	status	description"

if [[ -z "${PYPI_FILE_HOST}" && "${PYPI_INDEX_URL%/}" == "https://pypi.tuna.tsinghua.edu.cn/simple" ]]; then
  PYPI_FILE_HOST="https://pypi.tuna.tsinghua.edu.cn"
fi

while [[ "$#" -gt 0 ]]; do
  case "$1" in
    --benchmark)
      [[ "$#" -ge 2 ]] || { echo "error: --benchmark requires a value." >&2; usage; exit 1; }
      BENCHMARK="$2"
      shift 2
      ;;
    --api-key)
      [[ "$#" -ge 2 ]] || { echo "error: --api-key requires a value." >&2; usage; exit 1; }
      API_KEY="$2"
      shift 2
      ;;
    --model)
      [[ "$#" -ge 2 ]] || { echo "error: --model requires a value." >&2; usage; exit 1; }
      MODEL="$2"
      shift 2
      ;;
    --api-base)
      [[ "$#" -ge 2 ]] || { echo "error: --api-base requires a value." >&2; usage; exit 1; }
      API_BASE="$2"
      shift 2
      ;;
    --force)
      FORCE=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo "error: unknown option: $1" >&2
      usage
      exit 1
      ;;
    *)
      if [[ -n "${EXP_ID}" ]]; then
        echo "error: extra argument: $1" >&2
        usage
        exit 1
      fi
      if [[ "$1" =~ ^[0-9]+$ ]]; then
        EXP_ID="$1"
        shift
      else
        echo "error: exp_id must be a non-negative integer, got: $1" >&2
        usage
        exit 1
      fi
      ;;
  esac
done

if [[ -z "${BENCHMARK}" || -z "${EXP_ID}" ]]; then
  echo "error: both --benchmark and exp_id are required." >&2
  usage
  exit 1
fi

if [[ -z "${API_KEY}" ]]; then
  echo "error: --api-key is required (or set CODEX_API_KEY/OPENAI_API_KEY)." >&2
  usage
  exit 1
fi

if ! [[ "${BENCHMARK}" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]]; then
  echo "error: invalid benchmark name: ${BENCHMARK}" >&2
  exit 1
fi

readonly AGENT_LAB="${HOME}/Agent-lab"
readonly SRC="${COMPRESSOR_SRC:-${AGENT_LAB}/compression-skill}"
readonly EXP_ROOT="${COMPRESSOR_EXP_ROOT:-${AGENT_LAB}/compression-evolve-lab}"
readonly DST="${EXP_ROOT}/compression-skill-exp-${BENCHMARK}-${EXP_ID}"

if [[ ! -d "${SRC}/.git" ]]; then
  echo "error: source repository not found: ${SRC}" >&2
  exit 1
fi

if [[ ! -d "${SRC}/benchmarks/${BENCHMARK}" ]]; then
  echo "error: benchmark does not exist in source repository: ${BENCHMARK}" >&2
  exit 1
fi

if ! command -v rsync >/dev/null 2>&1; then
  echo "error: rsync is required." >&2
  exit 1
fi

CODEX_LAB_INIT_BIN="$(command -v codex-lab-init || true)"
if [[ -z "${CODEX_LAB_INIT_BIN}" && -x "${HOME}/.local/bin/codex-lab-init" ]]; then
  CODEX_LAB_INIT_BIN="${HOME}/.local/bin/codex-lab-init"
fi

if [[ -z "${CODEX_LAB_INIT_BIN}" ]]; then
  echo "error: codex-lab-init is required." >&2
  exit 1
fi

if [[ -e "${DST}" ]]; then
  if [[ "${FORCE}" -ne 1 ]]; then
    echo "error: destination already exists: ${DST}" >&2
    echo "       rerun with --force to replace it." >&2
    exit 1
  fi
  rm -rf "${DST}"
fi

printf '%s\n' "${API_KEY}" | "${CODEX_LAB_INIT_BIN}" "${DST}" "${MODEL}" "${API_BASE}"

append_isolated_env_line() {
  local env_file="$1"
  local line="$2"
  grep -qxF "${line}" "${env_file}" 2>/dev/null || printf '%s\n' "${line}" >>"${env_file}"
}

append_isolated_env_export() {
  local env_file="$1"
  local name="$2"
  local value="$3"
  append_isolated_env_line "${env_file}" "export ${name}='${value}'"
}

configure_isolated_package_env() {
  local env_file="${DST}/.codex-isolated/.env"
  if [[ ! -f "${env_file}" ]]; then
    echo "warning: isolated Codex env not found, skipped package-index configuration." >&2
    return
  fi

  append_isolated_env_line "${env_file}" "# Package index defaults for repeatable server experiments."
  append_isolated_env_export "${env_file}" "PYPI_INDEX_URL" "${PYPI_INDEX_URL}"
  append_isolated_env_export "${env_file}" "PIP_INDEX_URL" "${PIP_INDEX_URL}"
  append_isolated_env_export "${env_file}" "UV_DEFAULT_INDEX" "${UV_DEFAULT_INDEX}"
  append_isolated_env_export "${env_file}" "PIP_DEFAULT_TIMEOUT" "${PIP_DEFAULT_TIMEOUT}"
  append_isolated_env_export "${env_file}" "PIP_RETRIES" "${PIP_RETRIES}"
  append_isolated_env_export "${env_file}" "UV_HTTP_TIMEOUT" "${UV_HTTP_TIMEOUT}"
  if [[ -n "${PYPI_FILE_HOST}" ]]; then
    append_isolated_env_export "${env_file}" "PYPI_FILE_HOST" "${PYPI_FILE_HOST}"
  fi
  append_isolated_env_line "${env_file}" 'export PATH="$REAL_HOME_FOR_CODEX/.local/uv-bootstrap/bin:$REAL_HOME_FOR_CODEX/.local/bin:$PATH"'
}

rewrite_uv_lock_package_urls() {
  [[ -f "${DST}/uv.lock" ]] || return
  local tmp_file="${DST}/uv.lock.tmp"
  if [[ -n "${PYPI_FILE_HOST}" ]]; then
    sed \
      -e "s|https://pypi.org/simple|${PYPI_INDEX_URL%/}|g" \
      -e "s|https://files.pythonhosted.org|${PYPI_FILE_HOST%/}|g" \
      "${DST}/uv.lock" >"${tmp_file}"
  else
    sed "s|https://pypi.org/simple|${PYPI_INDEX_URL%/}|g" "${DST}/uv.lock" >"${tmp_file}"
  fi
  mv "${tmp_file}" "${DST}/uv.lock"
}

copy_dir() {
  local from="$1"
  local to="$2"
  rsync -a \
    --exclude '.git/' \
    --exclude '.venv/' \
    --exclude '.claude/worktrees/' \
    --exclude '__pycache__/' \
    --exclude '*.pyc' \
    --exclude '*.pyo' \
    --exclude '.DS_Store' \
    --exclude '*.egg-info/' \
    --exclude '.generated/' \
    --exclude 'generated/' \
    --exclude 'jobs/' \
    --exclude 'run.log' \
    --exclude 'results.tsv' \
    "${from}" "${to}"
}

configure_isolated_package_env

mkdir -p "${DST}/benchmarks"
copy_dir "${SRC}/benchmarks/${BENCHMARK}/" "${DST}/benchmarks/${BENCHMARK}/"

mkdir -p "${DST}/tasks"
for split_name in smoke dev; do
  split_dir="${SRC}/tasks/${split_name}"
  [[ -d "${split_dir}" ]] || continue
  mkdir -p "${DST}/tasks/${split_name}"
  found=0
  for task_dir in "${split_dir}"/*; do
    [[ -d "${task_dir}" && -f "${task_dir}/task.toml" ]] || continue
    found=1
    copy_dir "${task_dir}/" "${DST}/tasks/${split_name}/$(basename "${task_dir}")/"
  done
  if [[ "${found}" -eq 0 ]]; then
    rmdir "${DST}/tasks/${split_name}"
  fi
done

for name in .dockerignore .gitignore README.md agent.py Dockerfile.base program.md pyproject.toml uv.lock; do
  if [[ ! -f "${SRC}/${name}" ]]; then
    echo "warning: optional source file missing, skipped: ${name}" >&2
    continue
  fi

  if [[ "${name}" == ".gitignore" && -f "${DST}/${name}" ]]; then
    while IFS= read -r line || [[ -n "${line}" ]]; do
      grep -qxF "${line}" "${DST}/${name}" 2>/dev/null || printf '%s\n' "${line}" >> "${DST}/${name}"
    done < "${SRC}/${name}"
  else
    cp -p "${SRC}/${name}" "${DST}/${name}"
  fi
done

rewrite_uv_lock_package_urls

if [[ -f "${DST}/.gitignore" ]]; then
  awk '$0 != "results.tsv" { print }' "${DST}/.gitignore" >"${DST}/.gitignore.tmp"
  if ! grep -qxF '.claude/' "${DST}/.gitignore.tmp" 2>/dev/null; then
    echo '.claude/' >> "${DST}/.gitignore.tmp"
  fi
  mv "${DST}/.gitignore.tmp" "${DST}/.gitignore"
fi

if [[ -f "${SRC}/.env" ]]; then
  cp -p "${SRC}/.env" "${DST}/.env"
else
  echo "warning: ${SRC}/.env not found; OpenAI credentials must be provided separately." >&2
fi

printf '%s\n' "${RESULTS_HEADER}" >"${DST}/results.tsv"
mkdir -p "${DST}/memory"

git -C "${DST}" add -A
git -C "${DST}" -c user.name="compression-skill-exp" -c user.email="compression-skill-exp@example.invalid" \
  commit -m "initialize autoresearch-lite compression workspace"

echo "Created autoresearch-lite workspace: ${DST}"
echo "Model: ${MODEL} | API base: ${API_BASE}"
