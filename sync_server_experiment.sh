#!/usr/bin/env bash
# Mirror this checkout to the experiment server and create a clean run workspace.
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
Usage:
  sync_server_experiment.sh [exp_id] [options]

Options:
  --benchmark <name>      Benchmark name (default: spreadsheetbench).
  --host <ssh-host>       SSH host alias (default: AgentLabAliCloud).
  --remote-root <path>    Remote root directory (default: ~/yjyx).
  --project-name <name>   Remote source directory name (default: compressor).
  --pypi-index <url>      PyPI index used for remote Docker/uv operations.
  --pypi-file-host <url>  Optional package file mirror for uv.lock URL rewriting.
  --smoke                Also run remote compressor import and one-task Harbor smoke checks.
  --skip-build           Skip the remote Docker base image build.
  --no-env               Do not upload local .env to the remote source repo.
  --force                Replace an existing experiment destination.
  -h, --help             Show this help.

If exp_id is omitted, a numeric timestamp is used.
EOF
}

SSH_HOST="AgentLabAliCloud"
REMOTE_ROOT="~/yjyx"
PROJECT_NAME="compressor"
BENCHMARK="spreadsheetbench"
EXP_ID=""
PYPI_INDEX_URL="https://pypi.tuna.tsinghua.edu.cn/simple"
PYPI_FILE_HOST="${PYPI_FILE_HOST:-}"
RUN_SMOKE=0
SKIP_BUILD=0
UPLOAD_ENV=1
FORCE=0

while [[ "$#" -gt 0 ]]; do
  case "$1" in
    --benchmark)
      if [[ "$#" -lt 2 ]]; then
        echo "error: --benchmark requires a value." >&2
        usage
        exit 1
      fi
      BENCHMARK="$2"
      shift 2
      ;;
    --host)
      if [[ "$#" -lt 2 ]]; then
        echo "error: --host requires a value." >&2
        usage
        exit 1
      fi
      SSH_HOST="$2"
      shift 2
      ;;
    --remote-root)
      if [[ "$#" -lt 2 ]]; then
        echo "error: --remote-root requires a value." >&2
        usage
        exit 1
      fi
      REMOTE_ROOT="$2"
      shift 2
      ;;
    --project-name)
      if [[ "$#" -lt 2 ]]; then
        echo "error: --project-name requires a value." >&2
        usage
        exit 1
      fi
      PROJECT_NAME="$2"
      shift 2
      ;;
    --pypi-index)
      if [[ "$#" -lt 2 ]]; then
        echo "error: --pypi-index requires a value." >&2
        usage
        exit 1
      fi
      PYPI_INDEX_URL="$2"
      shift 2
      ;;
    --pypi-file-host)
      if [[ "$#" -lt 2 ]]; then
        echo "error: --pypi-file-host requires a value." >&2
        usage
        exit 1
      fi
      PYPI_FILE_HOST="$2"
      shift 2
      ;;
    --smoke)
      RUN_SMOKE=1
      shift
      ;;
    --skip-build)
      SKIP_BUILD=1
      shift
      ;;
    --no-env)
      UPLOAD_ENV=0
      shift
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

if [[ -z "${EXP_ID}" ]]; then
  EXP_ID="$(date +%Y%m%d%H%M%S)"
fi

if ! [[ "${BENCHMARK}" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]]; then
  echo "error: invalid benchmark name: ${BENCHMARK}" >&2
  exit 1
fi

if ! [[ "${PROJECT_NAME}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  echo "error: invalid project name: ${PROJECT_NAME}" >&2
  exit 1
fi

for required_bin in ssh rsync; do
  if ! command -v "${required_bin}" >/dev/null 2>&1; then
    echo "error: ${required_bin} is required." >&2
    exit 1
  fi
done

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}" && pwd -P)"

shell_quote() {
  printf "%q" "$1"
}

resolve_remote_root() {
  local remote_script
  remote_script='set -euo pipefail; root="${REMOTE_ROOT}"; case "${root}" in "~") root="${HOME}" ;; "~/"*) root="${HOME}/${root#~/}" ;; esac; mkdir -p "${root}"; cd "${root}"; pwd -P'
  ssh "${SSH_HOST}" "REMOTE_ROOT=$(shell_quote "${REMOTE_ROOT}") bash -lc $(shell_quote "${remote_script}")"
}

REMOTE_ROOT_ABS="$(resolve_remote_root)"
REMOTE_PROJECT="${REMOTE_ROOT_ABS%/}/${PROJECT_NAME}"
REMOTE_EXP_ROOT="${REMOTE_ROOT_ABS%/}/compression-evolve-lab"
REMOTE_EXP_DIR="${REMOTE_EXP_ROOT}/compression-skill-exp-${BENCHMARK}-${EXP_ID}"

echo "[local] syncing ${REPO_ROOT} -> ${SSH_HOST}:${REMOTE_PROJECT}"
ssh "${SSH_HOST}" "mkdir -p $(shell_quote "${REMOTE_PROJECT}") $(shell_quote "${REMOTE_EXP_ROOT}")"

rsync -az --delete \
  --exclude='.git/' \
  --exclude='.venv/' \
  --exclude='.uv-cache/' \
  --exclude='.claude/worktrees/' \
  --exclude='.env' \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  --exclude='*.pyo' \
  --exclude='.DS_Store' \
  --exclude='*.egg-info/' \
  --exclude='jobs/' \
  --exclude='run.log' \
  --exclude='results.tsv' \
  --exclude='generated/' \
  --exclude='.generated/' \
  --exclude='data/full/' \
  --exclude='data/external/' \
  "${REPO_ROOT}/" "${SSH_HOST}:${REMOTE_PROJECT}/"

if [[ "${UPLOAD_ENV}" -eq 1 ]]; then
  if [[ -f "${REPO_ROOT}/.env" ]]; then
    echo "[local] uploading .env"
    rsync -az "${REPO_ROOT}/.env" "${SSH_HOST}:${REMOTE_PROJECT}/.env"
    ssh "${SSH_HOST}" "chmod 600 $(shell_quote "${REMOTE_PROJECT}/.env")"
  else
    echo "[local] warning: local .env not found; remote credentials must already exist." >&2
  fi
fi

echo "[remote] preparing source, Docker image, and experiment workspace"
ssh "${SSH_HOST}" \
  "REMOTE_PROJECT=$(shell_quote "${REMOTE_PROJECT}") REMOTE_EXP_ROOT=$(shell_quote "${REMOTE_EXP_ROOT}") EXP_ID=$(shell_quote "${EXP_ID}") BENCHMARK=$(shell_quote "${BENCHMARK}") FORCE=$(shell_quote "${FORCE}") RUN_SMOKE=$(shell_quote "${RUN_SMOKE}") SKIP_BUILD=$(shell_quote "${SKIP_BUILD}") PYPI_INDEX_URL=$(shell_quote "${PYPI_INDEX_URL}") PYPI_FILE_HOST=$(shell_quote "${PYPI_FILE_HOST}") bash -s" <<'REMOTE_SCRIPT'
set -euo pipefail

cd "${REMOTE_PROJECT}"

if [[ ! -d .git ]]; then
  git init -b main >/dev/null 2>&1 || git init >/dev/null
fi

git add -A
if git -c user.name="compression-server-sync" -c user.email="compression-server-sync@example.invalid" \
  commit -m "server sync ${EXP_ID}" >/dev/null 2>&1; then
  echo "[remote] committed source snapshot: server sync ${EXP_ID}"
else
  echo "[remote] no source snapshot changes to commit"
fi

if [[ "${SKIP_BUILD}" -eq 0 ]]; then
  echo "[remote] ensuring python:3.12-slim-bookworm"
  if ! docker image inspect python:3.12-slim-bookworm >/dev/null 2>&1; then
    docker pull docker.1ms.run/library/python:3.12-slim-bookworm
    docker tag docker.1ms.run/library/python:3.12-slim-bookworm python:3.12-slim-bookworm
  fi

  echo "[remote] building compression-skill-base:latest"
  DOCKER_BUILDKIT=0 docker build --network=host \
    --build-arg "PIP_INDEX_URL=${PYPI_INDEX_URL}" \
    --build-arg PIP_DEFAULT_TIMEOUT=180 \
    --build-arg PIP_RETRIES=10 \
    -f Dockerfile.base \
    -t compression-skill-base:latest \
    .
else
  echo "[remote] skipping Docker build"
fi

bash -n create_compression_skill_exp.sh

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

PYPI_FILE_HOST="${PYPI_FILE_HOST:-}"
if [[ -z "${PYPI_FILE_HOST}" && "${PYPI_INDEX_URL%/}" == "https://pypi.tuna.tsinghua.edu.cn/simple" ]]; then
  PYPI_FILE_HOST="https://pypi.tuna.tsinghua.edu.cn"
fi

create_args=(./create_compression_skill_exp.sh "${EXP_ID}" --benchmark "${BENCHMARK}")
if [[ "${FORCE}" -eq 1 ]]; then
  create_args+=(--force)
fi

echo "[remote] creating experiment workspace under ${REMOTE_EXP_ROOT}"
PYPI_INDEX_URL="${PYPI_INDEX_URL}" \
PIP_INDEX_URL="${PYPI_INDEX_URL}" \
UV_DEFAULT_INDEX="${PYPI_INDEX_URL}" \
PIP_DEFAULT_TIMEOUT=180 \
PIP_RETRIES=10 \
UV_HTTP_TIMEOUT=180 \
PYPI_FILE_HOST="${PYPI_FILE_HOST}" \
COMPRESSOR_SRC="${REMOTE_PROJECT}" \
COMPRESSOR_EXP_ROOT="${REMOTE_EXP_ROOT}" \
bash "${create_args[@]}"

EXP_DIR="${REMOTE_EXP_ROOT}/compression-skill-exp-${BENCHMARK}-${EXP_ID}"
echo "[remote] experiment workspace: ${EXP_DIR}"

if [[ "${RUN_SMOKE}" -eq 1 ]]; then
  echo "[remote] running optional smoke checks"
  cd "${EXP_DIR}"
  export PYPI_INDEX_URL="${PYPI_INDEX_URL}"
  export PIP_INDEX_URL="${PYPI_INDEX_URL}"
  export UV_DEFAULT_INDEX="${PYPI_INDEX_URL}"
  export PIP_DEFAULT_TIMEOUT=180
  export PIP_RETRIES=10
  export UV_HTTP_TIMEOUT=180
  export PATH="${HOME}/.local/uv-bootstrap/bin:${HOME}/.local/bin:${PATH}"

  compressor_root="benchmarks/${BENCHMARK}/compressors/${BENCHMARK}-compressor"
  if [[ -d "${compressor_root}" ]]; then
    COMPRESSOR_ROOT="${compressor_root}" COMPRESSOR_BENCHMARK="${BENCHMARK}" \
      uv run --default-index "${PYPI_INDEX_URL}" --frozen python - <<'PY'
import importlib.util
import os
from pathlib import Path

root = Path(os.environ["COMPRESSOR_ROOT"])
entrypoint = root / "compressor.py"
spec = importlib.util.spec_from_file_location("remote_smoke_compressor", entrypoint)
if spec is None or spec.loader is None:
    raise SystemExit(f"cannot load {entrypoint}")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
payload = {
    "instructions": "remote compressor smoke",
    "input_items": [{"role": "user", "content": "hello"}],
    "model": "gpt-5",
    "benchmark": os.environ["COMPRESSOR_BENCHMARK"],
    "call_index": 1,
}
result = module.compress(payload)
if not isinstance(result, list):
    raise SystemExit("compress(payload) must return a list")
print(f"compressor smoke ok: {len(result)} items")
PY
  else
    echo "[remote] skip compressor smoke, missing ${compressor_root}"
  fi

  if [[ -d tasks/smoke ]]; then
    COMPRESSOR_ROOT="${compressor_root}" COMPRESSOR_BENCHMARK="${BENCHMARK}" \
      uv run --default-index "${PYPI_INDEX_URL}" --frozen harbor run \
      -p tasks/smoke \
      -n 1 \
      -l 1 \
      --max-retries 3 \
      --agent-import-path agent:AutoAgent \
      -o jobs \
      --job-name "server-smoke-${BENCHMARK}-${EXP_ID}"
  else
    echo "[remote] skip Harbor smoke, missing tasks/smoke"
  fi
fi

printf '[remote] ready: %s\n' "${EXP_DIR}"
REMOTE_SCRIPT

cat <<EOF
[local] ready
  remote source: ${REMOTE_PROJECT}
  experiment:    ${REMOTE_EXP_DIR}
EOF
