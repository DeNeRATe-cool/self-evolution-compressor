from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from context_compression.generated_compressor import (
    FORBIDDEN_ATTRS,
    GeneratedCompressorError,
    call_generated_compressor,
)
from context_compression.runtime_filter import build_call_model_input_filter
from context_compression.skill_loader import load_skill_package
from context_compression.trace import TraceWriter
from data_download import prepare_hotpotqa, prepare_spreadsheetbench
from scripts.build_compressor import BUILDER_PROMPT, BuilderToolSandbox
from scripts import run_benchmark


REPO_ROOT = Path(__file__).resolve().parents[1]


class CompressionContractTests(unittest.TestCase):
    def test_identity_filter_preserves_input(self) -> None:
        data = SimpleNamespace(instructions="system", input=[{"role": "user", "content": "hello"}])
        filter_fn = build_call_model_input_filter(mode="identity")
        result = asyncio.run(filter_fn(data))
        output = result["input"] if isinstance(result, dict) else result.input
        self.assertEqual(output, data.input)

    def test_identity_filter_reads_call_model_data_payload(self) -> None:
        model_data = SimpleNamespace(instructions="system", input=[{"role": "user", "content": "hello"}])
        data = SimpleNamespace(model_data=model_data, agent=None, context=None)
        filter_fn = build_call_model_input_filter(mode="identity")
        result = asyncio.run(filter_fn(data))
        output = result["input"] if isinstance(result, dict) else result.input
        self.assertEqual(output, model_data.input)

    def test_generated_filter_writes_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            writer = TraceWriter(tmp)
            items = [{"role": "user", "content": f"old stdout duplicate log {i}" * 20} for i in range(10)]
            data = SimpleNamespace(instructions="system", input=items)
            filter_fn = build_call_model_input_filter(
                mode="generated",
                token_budget=10,
                trace_writer=writer,
                generated_path=str(Path(tmp) / "missing.py"),
            )
            asyncio.run(filter_fn(data))
            self.assertTrue((Path(tmp) / "compression_trace.jsonl").exists())
            self.assertTrue((Path(tmp) / "token_ledger.json").exists())
            history = (Path(tmp) / "compression_history.jsonl").read_text().splitlines()
            self.assertEqual(len(history), 1)
            payload = json.loads(history[0])
            self.assertEqual(payload["call_index"], 1)
            self.assertEqual(payload["original_input_items"], items)
            self.assertEqual(payload["compressed_input_items"], items)
            self.assertTrue(payload["fallback_used"])

    def test_generated_filter_compresses_single_large_item(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            compressor = Path(tmp) / "compressor.py"
            compressor.write_text(
                """
def compress(payload: dict) -> dict:
    items = list(payload["input_items"])
    item = dict(items[0])
    item["content"] = item["content"][:400]
    return {"compressed_input_items": [item]}
"""
            )
            writer = TraceWriter(tmp)
            content = "Question: keep this.\n\nOutput path: /task/answer.txt.\n" + ("irrelevant text. " * 400)
            data = SimpleNamespace(instructions="system", input=[{"role": "user", "content": content}])
            filter_fn = build_call_model_input_filter(
                mode="generated",
                token_budget=100,
                trace_writer=writer,
                generated_path=str(compressor),
            )
            result = asyncio.run(filter_fn(data))
            output = result["input"] if isinstance(result, dict) else result.input
            self.assertLess(len(output[0]["content"]), len(content))
            self.assertIn("Output path", output[0]["content"])

    def test_generated_filter_invokes_compressor_below_token_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            compressor = Path(tmp) / "compressor.py"
            compressor.write_text(
                """
def compress(payload: dict) -> dict:
    items = list(payload["input_items"])
    item = dict(items[0])
    item["content"] = item["content"][:220]
    return {"compressed_input_items": [item]}
"""
            )
            content = "Question: keep this. Output path: /task/answer.txt. " + ("compressible text. " * 100)
            data = SimpleNamespace(instructions="system", input=[{"role": "user", "content": content}])
            filter_fn = build_call_model_input_filter(
                mode="generated",
                token_budget=999999,
                generated_path=str(compressor),
            )
            result = asyncio.run(filter_fn(data))
            output = result["input"] if isinstance(result, dict) else result.input
            self.assertLess(len(output[0]["content"]), len(content))
            self.assertIn("Output path", output[0]["content"])

    def test_generated_filter_falls_back_on_invalid_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            compressor = Path(tmp) / "compressor.py"
            compressor.write_text("def compress(payload: dict) -> dict:\n    return {'bad': True}\n")
            writer = TraceWriter(tmp)
            items = [{"role": "user", "content": "Question: keep this. " + ("noise " * 500)}]
            data = SimpleNamespace(instructions="system", input=items)
            filter_fn = build_call_model_input_filter(
                mode="generated",
                token_budget=100,
                trace_writer=writer,
                generated_path=str(compressor),
            )
            result = asyncio.run(filter_fn(data))
            output = result["input"] if isinstance(result, dict) else result.input
            self.assertEqual(output, items)
            ledger = (Path(tmp) / "token_ledger.json").read_text()
            self.assertIn('"fallback_calls": 1', ledger)
            history = json.loads((Path(tmp) / "compression_history.jsonl").read_text().splitlines()[0])
            self.assertEqual(history["original_input_items"], items)
            self.assertEqual(history["compressed_input_items"], items)
            self.assertTrue(history["fallback_used"])

    def test_skill_loader_loads_all_package_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo-skill"
            root.mkdir()
            (root / "SKILL.md").write_text(
                '---\nname: demo-skill\ndescription: "Load when testing skill validation."\n---\n\n# Demo\n'
            )
            (root / "README.md").write_text("free-form notes")
            package = load_skill_package(root)
            loaded = {file.path: file.text for file in package.files}
            self.assertEqual(loaded["README.md"], "free-form notes")

    def test_generator_skill_validation_accepts_small_scriptless_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_generator_skill(Path(tmp))
            result = subprocess.run(
                [sys.executable, "scripts/validate_skill.py", "--kind", "generator", str(root)],
                cwd=REPO_ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('"kind": "generator"', result.stdout)

    def test_generator_skill_validation_allows_extra_package_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_generator_skill(Path(tmp))
            scripts_dir = root / "scripts"
            scripts_dir.mkdir()
            (scripts_dir / "helper.py").write_text("# notes loaded as package text\n")
            result = subprocess.run(
                [sys.executable, "scripts/validate_skill.py", "--kind", "generator", str(root)],
                cwd=REPO_ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_build_compressor_accepts_generator_skill_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root = self._write_generator_skill(tmp_path)
            base_dir = tmp_path / "generated"
            result = subprocess.run(
                [
                    sys.executable,
                    "scripts/build_compressor.py",
                    "--benchmark",
                    "demo",
                    "--generator-skill-root",
                    str(root),
                    "--base-dir",
                    str(base_dir),
                    "--template-only",
                ],
                cwd=REPO_ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout[result.stdout.find("{") :])
            self.assertEqual(payload["skill_kind"], "generator")
            self.assertTrue((base_dir / "demo" / "latest" / "compressor.py").exists())

    def test_template_only_builds_identity_compressor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root = self._write_generator_skill(tmp_path)
            base_dir = tmp_path / "generated"
            result = subprocess.run(
                [
                    sys.executable,
                    "scripts/build_compressor.py",
                    "--benchmark",
                    "demo",
                    "--generator-skill-root",
                    str(root),
                    "--base-dir",
                    str(base_dir),
                    "--template-only",
                ],
                cwd=REPO_ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = {
                "instructions": "Keep all context for a baseline run.",
                "input_items": [
                    {"role": "user", "content": "first " + ("alpha " * 300)},
                    {"role": "assistant", "content": "middle " + ("beta " * 300)},
                    {"role": "user", "content": "last " + ("gamma " * 300)},
                ],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "generator_skill_root": str(root),
                "call_index": 1,
            }
            compressor = base_dir / "demo" / "latest" / "compressor.py"
            compressed, _ = call_generated_compressor(compressor, payload)
            self.assertEqual(compressed["compressed_input_items"], payload["input_items"])

    def test_generated_validation_accepts_only_new_minimal_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            compressor = Path(tmp) / "compressor.py"
            compressor.write_text(
                """
def compress(payload: dict) -> dict:
    items = list(payload["input_items"])
    return {"compressed_input_items": items}
"""
            )
            payload = {
                "instructions": "Use the simplest valid compressor.",
                "input_items": [{"role": "user", "content": "Question: keep this. " + ("context " * 100)}],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "generator_skill_root": "",
                "call_index": 1,
            }
            compressed, _ = call_generated_compressor(compressor, payload)
            self.assertEqual(compressed["compressed_input_items"], payload["input_items"])

    def test_generated_validation_rejects_legacy_schema_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            compressor = Path(tmp) / "compressor.py"
            compressor.write_text(
                """
def compress(payload: dict) -> dict:
    return {
        "compressed_input_items": list(payload["input_items"]),
        "kept_item_ids": ["0:user"],
        "dropped_item_ids": [],
        "summary_items": [],
        "rationale": "legacy metadata",
        "risk_level": "low",
    }
"""
            )
            payload = {
                "instructions": "Use the strict new compressor schema.",
                "input_items": [{"role": "user", "content": "Question: keep this."}],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "generator_skill_root": "",
                "call_index": 1,
            }
            with self.assertRaisesRegex(GeneratedCompressorError, "unexpected keys"):
                call_generated_compressor(compressor, payload)

    def test_generated_validation_rejects_empty_compressed_items_for_nonempty_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            compressor = Path(tmp) / "compressor.py"
            compressor.write_text("def compress(payload: dict) -> dict:\n    return {'compressed_input_items': []}\n")
            payload = {
                "instructions": "Use the strict new compressor schema.",
                "input_items": [{"role": "user", "content": "Question: keep this."}],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "generator_skill_root": "",
                "call_index": 1,
            }
            with self.assertRaisesRegex(GeneratedCompressorError, "non-empty"):
                call_generated_compressor(compressor, payload)

    def test_generated_validation_allows_empty_output_for_empty_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            compressor = Path(tmp) / "compressor.py"
            compressor.write_text("def compress(payload: dict) -> dict:\n    return {'compressed_input_items': []}\n")
            payload = {
                "instructions": "Use the strict new compressor schema.",
                "input_items": [],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "generator_skill_root": "",
                "call_index": 1,
            }
            compressed, _ = call_generated_compressor(compressor, payload)
            self.assertEqual(compressed["compressed_input_items"], [])

    def test_generated_validation_allows_strategy_to_drop_current_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            compressor = Path(tmp) / "compressor.py"
            compressor.write_text(
                """
def compress(payload: dict) -> dict:
    items = list(payload["input_items"])
    kept = [items[-1]]
    return {"compressed_input_items": kept}
"""
            )
            content = (
                "Answer the HotpotQA question.\n\n"
                "Question: Which founder approved the film 24 Hours on Craigslist?\n"
                "Output path: /task/answer.txt\n"
                + ("context " * 100)
            )
            payload = {
                "instructions": "Use the simplest valid compressor.",
                "input_items": [
                    {"role": "user", "content": content},
                    {"role": "assistant", "content": "Recent answer draft."},
                ],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "generator_skill_root": "",
                "call_index": 1,
            }
            compressed, _ = call_generated_compressor(compressor, payload)
            self.assertEqual(compressed["compressed_input_items"], [payload["input_items"][-1]])

    def test_builder_tool_sandbox_limits_reads_and_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root = self._write_generator_skill(tmp_path)
            (root / "references").mkdir()
            (root / "references" / "domain.md").write_text("domain notes")
            (root / "scripts").mkdir()
            (root / "scripts" / "helper.py").write_text("print('helper')\n")
            workspace = tmp_path / "builder-workspace"
            sandbox = BuilderToolSandbox(skill_root=root, workspace=workspace)

            self.assertIn("references/domain.md", sandbox.list_files())
            self.assertEqual(sandbox.read_file("references/domain.md"), "domain notes")
            sandbox.write_file(
                "compressor.py",
                "def compress(payload):\n    return {'compressed_input_items': list(payload.get('input_items') or [])}\n",
            )
            self.assertTrue((workspace / "compressor.py").exists())
            self.assertIn('"status": "ok"', sandbox.run_validation())
            with self.assertRaises(PermissionError):
                sandbox.read_file("../secret.txt")
            with self.assertRaises(PermissionError):
                sandbox.write_file("../escape.py", "bad")

    def test_builder_prompt_is_format_focused(self) -> None:
        for attr in sorted(FORBIDDEN_ATTRS):
            self.assertIn(attr, BUILDER_PROMPT)
        self.assertIn("only source of algorithmic guidance", BUILDER_PROMPT)
        self.assertIn("identity compressor", BUILDER_PROMPT)
        self.assertIn("input_items", BUILDER_PROMPT)
        self.assertIn("call_index", BUILDER_PROMPT)
        self.assertNotIn("first 160", BUILDER_PROMPT)
        self.assertNotIn("intra-item", BUILDER_PROMPT)

    def test_data_download_selects_smoke_then_configurable_dev_without_train(self) -> None:
        samples = [{"id": str(i)} for i in range(30)]
        full = prepare_hotpotqa._select(samples, "full", seed=1234, smoke_size=5, dev_size=12)
        smoke = prepare_hotpotqa._select(samples, "smoke", seed=1234, smoke_size=5, dev_size=12)
        dev = prepare_hotpotqa._select(samples, "dev", seed=1234, smoke_size=5, dev_size=12)
        self.assertEqual(smoke, full[:5])
        self.assertEqual(dev, full[5:17])
        self.assertEqual(set(item["id"] for item in smoke) & set(item["id"] for item in dev), set())

        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [
                    sys.executable,
                    "data_download/prepare_spreadsheetbench.py",
                    "--source",
                    tmp,
                    "--split",
                    "train",
                ],
                cwd=REPO_ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid choice", result.stderr)

    def test_spreadsheet_download_uses_same_configurable_split_boundaries(self) -> None:
        tasks = [Path(f"task-{i}") for i in range(30)]
        full = prepare_spreadsheetbench._select(tasks, "full", seed=5678, smoke_size=3, dev_size=7)
        smoke = prepare_spreadsheetbench._select(tasks, "smoke", seed=5678, smoke_size=3, dev_size=7)
        dev = prepare_spreadsheetbench._select(tasks, "dev", seed=5678, smoke_size=3, dev_size=7)
        self.assertEqual(smoke, full[:3])
        self.assertEqual(dev, full[3:10])
        self.assertEqual(set(smoke) & set(dev), set())

    def test_spreadsheet_hf_source_generates_harbor_tasks_from_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            raw_root = tmp_path / "raw" / "all_data_912"
            sheet_dir = raw_root / "spreadsheet" / "demo-1"
            sheet_dir.mkdir(parents=True)
            for index in range(1, 3):
                (sheet_dir / f"{index}_demo-1_input.xlsx").write_bytes(b"input")
                (sheet_dir / f"{index}_demo-1_answer.xlsx").write_bytes(b"answer")
            (raw_root / "metadata.jsonl").write_text(
                json.dumps(
                    {
                        "id": "demo-1",
                        "instruction": "Fill the answer cell.",
                        "spreadsheet_path": "spreadsheet/demo-1",
                        "instruction_type": "Cell-Level Manipulation",
                        "answer_position": "Sheet1!A1",
                    }
                )
                + "\n"
            )
            archive = tmp_path / "all_data_912.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                tar.add(raw_root, arcname="all_data_912")

            output = tmp_path / "tasks"
            argv = [
                "prepare_spreadsheetbench.py",
                "--source",
                "hf",
                "--split",
                "smoke",
                "--output",
                str(output),
                "--smoke-size",
                "1",
                "--dev-size",
                "0",
                "--cache-dir",
                str(tmp_path / "cache"),
                "--clean",
            ]
            with mock.patch.object(sys, "argv", argv), mock.patch.object(
                prepare_spreadsheetbench, "_download_hf_archive", return_value=archive, create=True
            ):
                self.assertEqual(prepare_spreadsheetbench.main(), 0)

            task_dir = output / "demo-1"
            self.assertTrue((task_dir / "task.toml").exists())
            self.assertTrue((task_dir / "environment" / "files" / "1_demo-1_input.xlsx").exists())
            self.assertTrue((task_dir / "environment" / "files" / "2_demo-1_answer.xlsx").exists())
            self.assertIn("Fill the answer cell.", (task_dir / "instruction.md").read_text())
            task_toml = (task_dir / "task.toml").read_text()
            self.assertIn('source = "/task/files/1_demo-1_output.xlsx"', task_toml)
            self.assertIn('destination = "1_demo-1_output.xlsx"', task_toml)
            self.assertIn('source = "/task/files/2_demo-1_output.xlsx"', task_toml)
            self.assertIn('destination = "2_demo-1_output.xlsx"', task_toml)

    def test_spreadsheet_local_source_copy_adds_output_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "source" / "demo"
            (source / "environment").mkdir(parents=True)
            (source / "tests").mkdir()
            (source / "task.toml").write_text('[metadata]\nname = "demo"\n')
            (source / "instruction.md").write_text(
                "You must save your output to:\n"
                "- /task/files/1_demo_output.xlsx\n"
                "- /task/files/2_demo_output.xlsx\n"
            )
            output = tmp_path / "tasks"

            prepare_spreadsheetbench._copy_local_task(source, output)

            task_toml = (output / "demo" / "task.toml").read_text()
            self.assertIn('source = "/task/files/1_demo_output.xlsx"', task_toml)
            self.assertIn('destination = "1_demo_output.xlsx"', task_toml)
            self.assertIn('source = "/task/files/2_demo_output.xlsx"', task_toml)
            self.assertIn('destination = "2_demo_output.xlsx"', task_toml)

    def test_run_benchmark_defaults_to_twenty_concurrent_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                argv = ["run_benchmark.py", "--tasks", "tasks/dev", "--mode", "identity", "--job-name", "demo"]
                with mock.patch.object(sys, "argv", argv), mock.patch.object(run_benchmark.subprocess, "call", return_value=0) as call:
                    self.assertEqual(run_benchmark.main(), 0)
            finally:
                os.chdir(old_cwd)

        cmd = call.call_args.args[0]
        self.assertEqual(cmd[cmd.index("-n") + 1], "20")

    @staticmethod
    def _write_generator_skill(base: Path) -> Path:
        root = base / "demo-compressor-generator"
        (root / "assets").mkdir(parents=True)
        (root / "SKILL.md").write_text(
            '---\n'
            'name: demo-compressor-generator\n'
            'description: "Load when generating a benchmark context compressor for tests."\n'
            '---\n\n'
            '# Demo Generator\n\n'
            'Generate a valid compressor. Identity compression is acceptable as a seed.\n'
        )
        (root / "assets" / "output_schema.json").write_text(
            json.dumps(
                {
                    "type": "object",
                    "required": [
                        "compressed_input_items",
                    ],
                }
            )
        )
        (root / "notes.md").write_text("Extra package files are loaded as builder context.\n")
        return root


if __name__ == "__main__":
    unittest.main()
