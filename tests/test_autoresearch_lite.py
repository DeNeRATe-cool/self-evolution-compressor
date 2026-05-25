from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import agent


REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_HEADER = "commit\tjob\tsplit\tscore\tpassed\ttotal\tapi_prompt_tokens\tstatus\tdescription"


class AutoresearchLiteTests(unittest.TestCase):
    def test_identity_filter_preserves_items_without_compressor_root(self) -> None:
        data = SimpleNamespace(instructions="system", input=[{"role": "user", "content": "hello"}])
        filter_fn = agent.build_call_model_input_filter(mode="identity")

        result = asyncio.run(filter_fn(data))

        output = result["input"] if isinstance(result, dict) else result.input
        self.assertEqual(output, data.input)

    def test_direct_filter_calls_compressor_and_writes_minimal_trace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            compressor_root = tmp_path / "demo-compressor"
            compressor_root.mkdir()
            (compressor_root / "compressor.py").write_text(
                """
def compress(payload: dict) -> list[dict]:
    item = dict(payload["input_items"][0])
    item["content"] = item["content"][:12]
    return [item]
"""
            )
            data = SimpleNamespace(
                instructions="system",
                input=[{"role": "user", "content": "hello world, trim this"}],
            )
            filter_fn = agent.build_call_model_input_filter(
                mode="direct",
                benchmark="demo",
                compressor_root=str(compressor_root),
                logs_dir=tmp_path / "logs",
            )

            result = asyncio.run(filter_fn(data))

            output = result["input"] if isinstance(result, dict) else result.input
            self.assertEqual(output, [{"role": "user", "content": "hello world,"}])
            trace = json.loads((tmp_path / "logs" / "compression_trace.jsonl").read_text().splitlines()[0])
            self.assertEqual(trace["call_index"], 1)
            self.assertEqual(trace["benchmark"], "demo")
            self.assertEqual(trace["compressor_root"], str(compressor_root))
            self.assertEqual(trace["original_item_count"], 1)
            self.assertEqual(trace["compressed_item_count"], 1)
            self.assertGreater(trace["original_chars"], trace["compressed_chars"])
            self.assertIn("runtime_ms", trace)

    def test_active_compressor_contract_returns_items_directly(self) -> None:
        compressor_root = (
            REPO_ROOT
            / "benchmarks"
            / "spreadsheetbench"
            / "compressors"
            / "spreadsheetbench-compressor"
        )
        compress = agent.load_compressor(compressor_root)
        payload = {
            "instructions": "preserve this",
            "input_items": [{"role": "user", "content": "demo"}],
            "model": "gpt-5",
            "benchmark": "spreadsheetbench",
            "call_index": 1,
        }

        result = compress(payload)

        self.assertIsInstance(result, list)
        self.assertEqual(result, payload["input_items"])

    def test_experiment_workspace_is_minimal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fake_bin = tmp_path / "bin"
            fake_bin.mkdir()
            codex_init = fake_bin / "codex-lab-init"
            codex_init.write_text(
                """#!/usr/bin/env bash
set -euo pipefail
dst="$1"
model="$2"
api_base="$3"
mkdir -p "${dst}/.codex-isolated"
git -C "${dst}" init -q
cat >"${dst}/.codex-isolated/.env" <<EOF
export OPENAI_BASE_URL='${api_base}'
export CODEX_MODEL='${model}'
export REAL_HOME_FOR_CODEX='${HOME}'
EOF
cat >/dev/null
"""
            )
            codex_init.chmod(0o755)

            src = tmp_path / "source"
            (src / ".git").mkdir(parents=True)
            compressor_dir = src / "benchmarks" / "demo" / "compressors" / "demo-compressor"
            compressor_dir.mkdir(parents=True)
            (compressor_dir / "compressor.py").write_text(
                "def compress(payload):\n    return list(payload.get('input_items') or [])\n"
            )
            task_dir = src / "tasks" / "smoke" / "one"
            task_dir.mkdir(parents=True)
            (task_dir / "task.toml").write_text("id = 'one'\n")
            for file_name in [
                ".dockerignore",
                ".gitignore",
                "agent.py",
                "Dockerfile.base",
                "program.md",
                "pyproject.toml",
                "uv.lock",
                "README.md",
            ]:
                (src / file_name).write_text(f"{file_name}\n")

            env = os.environ.copy()
            env.update(
                {
                    "PATH": f"{fake_bin}{os.pathsep}{env['PATH']}",
                    "CODEX_API_KEY": "test-key",
                    "COMPRESSOR_SRC": str(src),
                    "COMPRESSOR_EXP_ROOT": str(tmp_path / "experiments"),
                }
            )

            result = subprocess.run(
                ["bash", str(REPO_ROOT / "create_compression_skill_exp.sh"), "9", "--benchmark", "demo"],
                text=True,
                capture_output=True,
                check=False,
                env=env,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            exp_dir = tmp_path / "experiments" / "compression-skill-exp-demo-9"
            self.assertFalse((exp_dir / "scripts").exists())
            self.assertFalse((exp_dir / ("context_" + "compression")).exists())
            self.assertFalse((exp_dir / ("experiment_" + "notes.md")).exists())
            self.assertTrue((exp_dir / "README.md").exists())
            self.assertTrue((exp_dir / "program.md").exists())
            self.assertTrue((exp_dir / "agent.py").exists())
            self.assertTrue((exp_dir / "benchmarks" / "demo" / "compressors" / "demo-compressor" / "compressor.py").exists())
            self.assertTrue((exp_dir / "memory").is_dir())
            self.assertTrue((exp_dir / "tasks" / "smoke" / "one" / "task.toml").exists())
            self.assertEqual((exp_dir / "results.tsv").read_text().strip(), RESULTS_HEADER)

    def test_shell_scripts_have_valid_syntax(self) -> None:
        for script_name in ("create_compression_skill_exp.sh", "sync_server_experiment.sh"):
            with self.subTest(script_name=script_name):
                result = subprocess.run(
                    ["bash", "-n", script_name],
                    cwd=REPO_ROOT,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_sync_server_smoke_uses_raw_commands(self) -> None:
        text = (REPO_ROOT / "sync_server_experiment.sh").read_text()
        self.assertIn("--agent-import-path agent:AutoAgent", text)
        self.assertIn("--max-retries 3", text)
        self.assertIn("COMPRESSOR_ROOT", text)
        self.assertIn("module.compress(payload)", text)
        self.assertNotIn("scripts/validate_" + "compressor.py", text)
        self.assertNotIn("scripts/run_" + "benchmark.py", text)
        self.assertNotIn("python -m unittest discover -s tests", text)

    def test_sync_server_invokes_create_script_with_bash(self) -> None:
        text = (REPO_ROOT / "sync_server_experiment.sh").read_text()
        self.assertIn('bash "${create_args[@]}"', text)
        self.assertNotIn('"${create_args[@]}"', text.replace('bash "${create_args[@]}"', ""))

    def test_docs_and_operational_files_do_not_reference_old_harness(self) -> None:
        forbidden = [
            "context_" + "compression",
            "scripts/validate_" + "compressor.py",
            "scripts/run_" + "benchmark.py",
            "scripts/compare_" + "results.py",
            "experiment_" + "notes.md",
            "compressed_" + "input_items",
        ]
        files = [
            "README.md",
            "program.md",
            "create_compression_skill_exp.sh",
            "sync_server_experiment.sh",
            "Dockerfile.base",
            "pyproject.toml",
        ]
        for file_name in files:
            text = (REPO_ROOT / file_name).read_text()
            for phrase in forbidden:
                with self.subTest(file_name=file_name, phrase=phrase):
                    self.assertNotIn(phrase, text)

    def test_program_keeps_agent_memory_policy_lightweight(self) -> None:
        text = (REPO_ROOT / "program.md").read_text()
        self.assertIn("Use the workspace-root `memory/` directory for durable experiment memory", text)
        self.assertIn("Do not wait for a prescribed experiment-note schema", text)
        self.assertIn("Do not store experiment memory under `.codex-isolated/`", text)
        self.assertIn("## IMPORTANT", text)
        self.assertIn("run and log the identity baseline", text)
        self.assertIn("append exactly one row to `results.tsv`", text)
        self.assertIn("missing `verifier/reward.txt` files count as reward `0`", text)
        self.assertIn("--max-retries 3", text)
        self.assertIn("If `n_errored_trials` or missing rewards still exceed `5%`", text)
        self.assertIn("rerun the same commit before comparing", text)
        self.assertIn("commit the result row and any `memory/` updates", text)

    def test_readme_prompt_requires_historical_reflection(self) -> None:
        text = (REPO_ROOT / "README.md").read_text()
        self.assertIn("IMPORTANT:", text)
        self.assertIn("Use workspace-root memory/ for durable experiment memory", text)
        self.assertIn("do not store experiment memory under .codex-isolated/", text)
        self.assertIn("inspect prior results.tsv rows, job artifacts, trajectories", text)
        self.assertIn("record failure modes and reusable lessons", text)
        self.assertIn("run and log the identity baseline", text)
        self.assertIn("--max-retries 3", text)
        self.assertIn("If n_errored_trials or missing rewards still exceed 5% of total", text)
        self.assertIn("rerun the same commit before comparing", text)
        self.assertIn("Commit candidate compressor changes before a full dev run", text)
        self.assertIn("Do not start the next compressor change while results.tsv, memory/", text)


if __name__ == "__main__":
    unittest.main()
