from __future__ import annotations

import asyncio
import io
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

from context_compression.direct_compressor import (
    FORBIDDEN_ATTRS,
    DirectCompressorError,
    call_direct_compressor,
)
from context_compression.contracts import CompressionDecision
from context_compression.runtime_filter import build_call_model_input_filter
from context_compression.trace import TraceWriter
from data_download import prepare_hotpotqa, prepare_spreadsheetbench
from scripts import compare_results, run_benchmark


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

    def test_direct_filter_writes_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            writer = TraceWriter(tmp)
            items = [{"role": "user", "content": f"old stdout duplicate log {i}" * 20} for i in range(10)]
            data = SimpleNamespace(instructions="system", input=items)
            filter_fn = build_call_model_input_filter(
                mode="direct",
                token_budget=10,
                trace_writer=writer,
                compressor_root=str(Path(tmp) / "missing-package"),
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

    def test_direct_filter_compresses_single_large_item(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                """
def compress(payload: dict) -> dict:
    items = list(payload["input_items"])
    item = dict(items[0])
    item["content"] = item["content"][:400]
    return {"compressed_input_items": [item]}
""",
            )
            writer = TraceWriter(tmp)
            content = "Question: keep this.\n\nOutput path: /task/answer.txt.\n" + ("irrelevant text. " * 400)
            data = SimpleNamespace(instructions="system", input=[{"role": "user", "content": content}])
            filter_fn = build_call_model_input_filter(
                mode="direct",
                token_budget=100,
                trace_writer=writer,
                compressor_root=str(root),
            )
            result = asyncio.run(filter_fn(data))
            output = result["input"] if isinstance(result, dict) else result.input
            self.assertLess(len(output[0]["content"]), len(content))
            self.assertIn("Output path", output[0]["content"])

    def test_direct_filter_invokes_compressor_below_token_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                """
def compress(payload: dict) -> dict:
    items = list(payload["input_items"])
    item = dict(items[0])
    item["content"] = item["content"][:220]
    return {"compressed_input_items": [item]}
""",
            )
            content = "Question: keep this. Output path: /task/answer.txt. " + ("compressible text. " * 100)
            data = SimpleNamespace(instructions="system", input=[{"role": "user", "content": content}])
            filter_fn = build_call_model_input_filter(
                mode="direct",
                token_budget=999999,
                compressor_root=str(root),
            )
            result = asyncio.run(filter_fn(data))
            output = result["input"] if isinstance(result, dict) else result.input
            self.assertLess(len(output[0]["content"]), len(content))
            self.assertIn("Output path", output[0]["content"])

    def test_direct_filter_falls_back_on_invalid_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                "def compress(payload: dict) -> dict:\n    return {'bad': True}\n",
            )
            writer = TraceWriter(tmp)
            items = [{"role": "user", "content": "Question: keep this. " + ("noise " * 500)}]
            data = SimpleNamespace(instructions="system", input=items)
            filter_fn = build_call_model_input_filter(
                mode="direct",
                token_budget=100,
                trace_writer=writer,
                compressor_root=str(root),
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

    def test_direct_filter_falls_back_on_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                """
import time

def compress(payload: dict) -> dict:
    time.sleep(0.2)
    return {"compressed_input_items": []}
""",
            )
            writer = TraceWriter(tmp)
            items = [{"role": "user", "content": "Question: keep this. " + ("noise " * 500)}]
            data = SimpleNamespace(instructions="system", input=items)
            filter_fn = build_call_model_input_filter(
                mode="direct",
                token_budget=100,
                trace_writer=writer,
                compressor_root=str(root),
                compressor_timeout_sec=0.01,
            )
            result = asyncio.run(filter_fn(data))
            output = result["input"] if isinstance(result, dict) else result.input
            self.assertEqual(output, items)
            ledger = (Path(tmp) / "token_ledger.json").read_text()
            self.assertIn('"fallback_calls": 1', ledger)

    def test_direct_validation_accepts_only_new_minimal_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                """
def compress(payload: dict) -> dict:
    items = list(payload["input_items"])
    return {"compressed_input_items": items}
""",
            )
            payload = {
                "instructions": "Use the simplest valid compressor.",
                "input_items": [{"role": "user", "content": "Question: keep this. " + ("context " * 100)}],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "compressor_root": str(root),
                "call_index": 1,
            }
            compressed, _ = call_direct_compressor(root, payload)
            self.assertEqual(compressed["compressed_input_items"], payload["input_items"])

    def test_direct_validation_allows_local_helper_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                """
from helper_rules import keep_first

def compress(payload: dict) -> dict:
    return {"compressed_input_items": keep_first(payload["input_items"])}
""",
            )
            (root / "helper_rules.py").write_text(
                """
def keep_first(items):
    return list(items)[:1]
"""
            )
            payload = {
                "instructions": "Use a local helper.",
                "input_items": [{"role": "user", "content": "first"}, {"role": "assistant", "content": "second"}],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "compressor_root": str(root),
                "call_index": 1,
            }
            compressed, _ = call_direct_compressor(root, payload)
            self.assertEqual(compressed["compressed_input_items"], [payload["input_items"][0]])

    def test_direct_validation_allows_local_compute_libraries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                """
import numpy as np
import openpyxl
import pandas as pd
import tiktoken
from textwrap import shorten

def compress(payload: dict) -> dict:
    rows = pd.DataFrame(
        [
            {"index": index, "content": item["content"], "length": len(item["content"])}
            for index, item in enumerate(payload["input_items"])
        ]
    )
    encoding = tiktoken.get_encoding("cl100k_base")
    order = np.argsort(rows["length"].to_numpy()).tolist()
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = "local compute smoke"
    kept = []
    for row_index in order[:1]:
        item = dict(payload["input_items"][int(row_index)])
        item["content"] = shorten(item["content"], width=len(encoding.encode(item["content"])) + 40)
        kept.append(item)
    return {"compressed_input_items": kept}
""",
            )
            payload = {
                "instructions": "Use richer local compute libraries.",
                "input_items": [
                    {"role": "user", "content": "long " * 100},
                    {"role": "user", "content": "short important"},
                ],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "compressor_root": str(root),
                "call_index": 1,
            }
            compressed, _ = call_direct_compressor(root, payload)
            self.assertEqual(compressed["compressed_input_items"][0]["content"], "short important")

    def test_direct_validation_allows_normal_text_transform_attributes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                """
def compress(payload: dict) -> dict:
    item = dict(payload["input_items"][0])
    item["content"] = item["content"].replace("noise", "").strip()
    return {"compressed_input_items": [item]}
""",
            )
            payload = {
                "instructions": "Use ordinary text transforms.",
                "input_items": [{"role": "user", "content": "important noise noise"}],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "compressor_root": str(root),
                "call_index": 1,
            }
            compressed, _ = call_direct_compressor(root, payload)
            self.assertEqual(compressed["compressed_input_items"][0]["content"], "important")

    def test_compression_decision_has_only_current_direct_fields(self) -> None:
        self.assertEqual(
            set(CompressionDecision.model_fields),
            {
                "call_index",
                "mode",
                "original_tokens",
                "compressed_tokens",
                "compressor_runtime_ms",
                "kept_item_ids",
                "fallback_used",
                "rationale",
            },
        )

    def test_direct_validation_rejects_legacy_schema_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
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
""",
            )
            payload = {
                "instructions": "Use the strict new compressor schema.",
                "input_items": [{"role": "user", "content": "Question: keep this."}],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "compressor_root": str(root),
                "call_index": 1,
            }
            with self.assertRaisesRegex(DirectCompressorError, "unexpected keys"):
                call_direct_compressor(root, payload)

    def test_direct_validation_rejects_empty_compressed_items_for_nonempty_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                "def compress(payload: dict) -> dict:\n    return {'compressed_input_items': []}\n",
            )
            payload = {
                "instructions": "Use the strict new compressor schema.",
                "input_items": [{"role": "user", "content": "Question: keep this."}],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "compressor_root": str(root),
                "call_index": 1,
            }
            with self.assertRaisesRegex(DirectCompressorError, "non-empty"):
                call_direct_compressor(root, payload)

    def test_direct_validation_allows_empty_output_for_empty_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                "def compress(payload: dict) -> dict:\n    return {'compressed_input_items': []}\n",
            )
            payload = {
                "instructions": "Use the strict new compressor schema.",
                "input_items": [],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "compressor_root": str(root),
                "call_index": 1,
            }
            compressed, _ = call_direct_compressor(root, payload)
            self.assertEqual(compressed["compressed_input_items"], [])

    def test_direct_validation_allows_strategy_to_drop_current_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                """
def compress(payload: dict) -> dict:
    items = list(payload["input_items"])
    kept = [items[-1]]
    return {"compressed_input_items": kept}
""",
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
                "compressor_root": str(root),
                "call_index": 1,
            }
            compressed, _ = call_direct_compressor(root, payload)
            self.assertEqual(compressed["compressed_input_items"], [payload["input_items"][-1]])

    def test_direct_validation_rejects_forbidden_import_in_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_direct_compressor(
                Path(tmp),
                """
import helper_rules

def compress(payload: dict) -> dict:
    return helper_rules.keep(payload["input_items"])
""",
            )
            (root / "helper_rules.py").write_text("import os\n\ndef keep(items):\n    return list(items)\n")
            payload = {
                "instructions": "Reject unsafe helper.",
                "input_items": [{"role": "user", "content": "Question: keep this."}],
                "token_budget": 10,
                "model": "gpt-5",
                "benchmark": "demo",
                "compressor_root": str(root),
                "call_index": 1,
            }
            with self.assertRaisesRegex(DirectCompressorError, "Forbidden import"):
                call_direct_compressor(root, payload)

    def test_direct_validation_rejects_network_and_llm_imports(self) -> None:
        for import_name in ("requests", "urllib.request", "httpx", "socket", "openai"):
            with self.subTest(import_name=import_name), tempfile.TemporaryDirectory() as tmp:
                root = self._write_direct_compressor(
                    Path(tmp),
                    f"""
import {import_name}

def compress(payload: dict) -> dict:
    return {{"compressed_input_items": list(payload["input_items"])}}
""",
                )
                payload = {
                    "instructions": "Reject external calls.",
                    "input_items": [{"role": "user", "content": "Question: keep this."}],
                    "token_budget": 10,
                    "model": "gpt-5",
                    "benchmark": "demo",
                    "compressor_root": str(root),
                    "call_index": 1,
                }
                with self.assertRaisesRegex(DirectCompressorError, "Forbidden import"):
                    call_direct_compressor(root, payload)

    def test_direct_validation_rejects_forbidden_attribute_names(self) -> None:
        for attr in sorted(FORBIDDEN_ATTRS):
            with self.subTest(attr=attr), tempfile.TemporaryDirectory() as tmp:
                root = self._write_direct_compressor(
                    Path(tmp),
                    f"""
class Bad:
    def {attr}(self):
        return None

def compress(payload: dict) -> dict:
    Bad().{attr}()
    return {{"compressed_input_items": list(payload["input_items"])}}
""",
                )
                payload = {
                    "instructions": "Reject unsafe attr.",
                    "input_items": [{"role": "user", "content": "Question: keep this."}],
                    "token_budget": 10,
                    "model": "gpt-5",
                    "benchmark": "demo",
                    "compressor_root": str(root),
                    "call_index": 1,
                }
                with self.assertRaisesRegex(DirectCompressorError, "Forbidden attribute"):
                    call_direct_compressor(root, payload)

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
            dockerfile = (task_dir / "environment" / "Dockerfile").read_text()
            self.assertIn("mirrors.tuna.tsinghua.edu.cn/debian", dockerfile)
            self.assertIn("libreoffice-calc", dockerfile)

    def test_spreadsheet_local_source_copy_adds_output_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "source" / "demo"
            (source / "environment").mkdir(parents=True)
            (source / "tests").mkdir()
            (source / "task.toml").write_text('[metadata]\nname = "demo"\n')
            (source / "environment" / "Dockerfile").write_text(
                "FROM autoagent-base\n\n"
                "RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-calc && rm -rf /var/lib/apt/lists/*\n"
            )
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
            dockerfile = (output / "demo" / "environment" / "Dockerfile").read_text()
            self.assertIn("FROM compression-skill-base", dockerfile)
            self.assertIn("mirrors.tuna.tsinghua.edu.cn/debian", dockerfile)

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

    def test_run_benchmark_finds_uv_bootstrap_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            uv = home / ".local" / "uv-bootstrap" / "bin" / "uv"
            uv.parent.mkdir(parents=True)
            uv.write_text("#!/bin/sh\n")
            with mock.patch.dict(os.environ, {"HOME": str(home)}, clear=True), mock.patch.object(
                run_benchmark.shutil, "which", return_value=None
            ):
                self.assertEqual(run_benchmark._resolve_uv_bin(), str(uv))

    def test_run_benchmark_direct_mode_sets_compressor_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                root = Path(tmp) / "benchmarks" / "demo" / "compressors" / "demo-compressor"
                root.mkdir(parents=True)
                (root / "compressor.py").write_text(
                    "def compress(payload):\n    return {'compressed_input_items': list(payload.get('input_items') or [])}\n"
                )
                argv = [
                    "run_benchmark.py",
                    "--tasks",
                    "tasks/dev",
                    "--mode",
                    "direct",
                    "--benchmark",
                    "demo",
                    "--job-name",
                    "demo",
                ]
                with mock.patch.object(sys, "argv", argv), mock.patch.object(run_benchmark.subprocess, "call", return_value=0) as call:
                    self.assertEqual(run_benchmark.main(), 0)
            finally:
                os.chdir(old_cwd)

        env = call.call_args.kwargs["env"]
        self.assertEqual(env["COMPRESSOR_MODE"], "direct")
        self.assertEqual(env["COMPRESSOR_BENCHMARK"], "demo")
        self.assertEqual(env["COMPRESSOR_ROOT"], "benchmarks/demo/compressors/demo-compressor")
        self.assertNotIn("COMPRESSOR_GENERATOR_SKILL_ROOT", env)
        self.assertNotIn("COMPRESSOR_GENERATED_PATH", env)

    def test_compare_results_uses_score_and_ledger_tokens_without_compressor_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate_task = root / "candidate" / "task__1"
            best_task = root / "best" / "task__1"
            (candidate_task / "verifier").mkdir(parents=True)
            (candidate_task / "agent").mkdir()
            (best_task / "verifier").mkdir(parents=True)
            (best_task / "agent").mkdir()
            (candidate_task / "verifier" / "reward.txt").write_text("1.0")
            (best_task / "verifier" / "reward.txt").write_text("1.0")
            (candidate_task / "agent" / "token_ledger.json").write_text(
                json.dumps(
                    {
                        "calls": 1,
                        "original_input_tokens": 1000,
                        "task_input_tokens": 800,
                        "fallback_calls": 0,
                        "compressor_tokens": 999,
                    }
                )
            )
            (best_task / "agent" / "token_ledger.json").write_text(
                json.dumps(
                    {
                        "calls": 1,
                        "original_input_tokens": 1000,
                        "task_input_tokens": 1000,
                        "fallback_calls": 0,
                        "compressor_tokens": 999,
                    }
                )
            )

            candidate = compare_results.summarize_job(root / "candidate")
            best = compare_results.summarize_job(root / "best")

        self.assertNotIn("compressor_tokens", candidate)
        self.assertEqual(candidate["status"] if "status" in candidate else compare_results.decide(candidate, best), "keep")
        self.assertEqual(candidate["ledger_task_input_tokens"], 800)
        self.assertEqual(candidate["ledger_original_input_tokens"], 1000)
        self.assertEqual(candidate["saved_input_tokens"], 200)

    def test_compare_results_reports_api_prompt_tokens_and_tsv_row(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate_task = root / "candidate" / "task__1"
            (candidate_task / "verifier").mkdir(parents=True)
            (candidate_task / "agent").mkdir()
            (candidate_task / "verifier" / "reward.txt").write_text("1.0")
            (candidate_task / "agent" / "token_ledger.json").write_text(
                json.dumps(
                    {
                        "calls": 1,
                        "original_input_tokens": 1000,
                        "task_input_tokens": 800,
                        "fallback_calls": 0,
                    }
                )
            )
            (candidate_task / "agent" / "trajectory.json").write_text(
                json.dumps({"final_metrics": {"total_prompt_tokens": 777}})
            )

            summary = compare_results.summarize_job(root / "candidate")
            summary["status"] = "keep"
            row = compare_results.format_results_row(
                summary,
                {
                    "commit": "abc1234",
                    "benchmark": "spreadsheetbench",
                    "split": "dev",
                    "mode": "direct",
                    "mechanism_family": "probe",
                    "description": "job=probe\twith tab",
                },
            )

        self.assertEqual(summary["api_prompt_tokens"], 777)
        self.assertEqual(
            row,
            "abc1234\tspreadsheetbench\tdev\tdirect\tprobe\t1.0\t1/1\t800\t1000\t200\t777\t0.0\tkeep\tjob=probe with tab",
        )

    def test_compare_results_can_emit_crash_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp) / "missing-job"
            argv = [
                "compare_results.py",
                str(candidate),
                "--status-override",
                "crash",
                "--description",
                "job failed before comparable artifacts",
            ]
            with mock.patch.object(sys, "argv", argv), mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(compare_results.main(), 0)

        result = json.loads(stdout.getvalue())
        self.assertEqual(result["status"], "crash")
        self.assertIn("\tcrash\tjob failed before comparable artifacts", result["results_tsv_row"])

    def test_compare_results_counts_missing_rewards_as_failed_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            passed_task = root / "candidate" / "task__passed"
            errored_task = root / "candidate" / "task__errored"
            (passed_task / "verifier").mkdir(parents=True)
            (passed_task / "agent").mkdir()
            (errored_task / "agent").mkdir(parents=True)
            (passed_task / "verifier" / "reward.txt").write_text("1.0")
            (passed_task / "agent" / "token_ledger.json").write_text(
                json.dumps(
                    {
                        "calls": 1,
                        "original_input_tokens": 100,
                        "task_input_tokens": 80,
                        "fallback_calls": 0,
                    }
                )
            )

            candidate = compare_results.summarize_job(root / "candidate")

        self.assertEqual(candidate["passed"], "1/2")
        self.assertEqual(candidate["score"], 0.5)

    def test_compare_results_decision_matches_program_rules(self) -> None:
        best = {
            "score": 0.50,
            "ledger_task_input_tokens": 1000,
            "fallback_rate": 0.0,
        }

        self.assertEqual(
            compare_results.decide(
                {"score": 0.51, "ledger_task_input_tokens": 1100, "fallback_rate": 0.0},
                best,
            ),
            "keep",
        )
        self.assertEqual(
            compare_results.decide(
                {"score": 0.49, "ledger_task_input_tokens": 900, "fallback_rate": 0.0},
                best,
            ),
            "keep",
        )
        self.assertEqual(
            compare_results.decide(
                {"score": 0.48, "ledger_task_input_tokens": 900, "fallback_rate": 0.0},
                best,
            ),
            "discard",
        )
        self.assertEqual(
            compare_results.decide(
                {"score": 0.60, "ledger_task_input_tokens": 800, "fallback_rate": 0.21},
                best,
            ),
            "discard",
        )

    def test_experiment_workspace_script_copies_only_direct_compressor_scripts(self) -> None:
        text = (REPO_ROOT / "create_compression_skill_exp.sh").read_text()
        self.assertIn("validate_compressor.py", text)
        self.assertIn("compare_results.py", text)
        self.assertIn("run_benchmark.py", text)
        self.assertNotIn("build_compressor.py", text)
        self.assertNotIn("validate_skill.py", text)
        self.assertNotIn("validate_generated_compressor.py", text)
        self.assertIn(
            "commit\tbenchmark\tsplit\tmode\tmechanism_family\tscore\tpassed\tledger_task_input_tokens\tledger_original_input_tokens\tsaved_input_tokens\tapi_prompt_tokens\tfallback_rate\tstatus\tdescription",
            text,
        )
        self.assertNotIn("compressor_tokens", text)
        self.assertIn("## Current Research State", text)
        self.assertIn("## Experiment Cards", text)

    def test_experiment_workspace_script_supports_server_path_overrides(self) -> None:
        text = (REPO_ROOT / "create_compression_skill_exp.sh").read_text()
        self.assertIn('SRC="${COMPRESSOR_SRC:-${AGENT_LAB}/compression-skill}"', text)
        self.assertIn('EXP_ROOT="${COMPRESSOR_EXP_ROOT:-${AGENT_LAB}/compression-evolve-lab}"', text)
        self.assertIn('DST="${EXP_ROOT}/compression-skill-exp-${BENCHMARK}-${EXP_ID}"', text)

    def test_experiment_workspace_script_persists_package_index_for_codex_env(self) -> None:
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
            git_dir = src / ".git"
            git_dir.mkdir(parents=True)
            for directory in [
                src / "benchmarks" / "demo",
                src / "context_compression",
                src / "scripts",
                src / "tasks" / "smoke" / "one",
            ]:
                directory.mkdir(parents=True)
            (src / "benchmarks" / "demo" / "__init__.py").write_text("")
            (src / "context_compression" / "__init__.py").write_text("")
            (src / "tasks" / "smoke" / "one" / "task.toml").write_text("id = 'one'\n")
            for script_name in ["compare_results.py", "run_benchmark.py", "validate_compressor.py"]:
                (src / "scripts" / script_name).write_text("")
            for file_name in ["agent.py", "Dockerfile.base", "program.md", "pyproject.toml", "uv.lock"]:
                (src / file_name).write_text("")
            (src / "uv.lock").write_text(
                'source = { registry = "https://pypi.org/simple" }\n'
                'sdist = { url = "https://files.pythonhosted.org/packages/demo.tar.gz" }\n'
            )

            env = os.environ.copy()
            env.update(
                {
                    "PATH": f"{fake_bin}{os.pathsep}{env['PATH']}",
                    "CODEX_API_KEY": "test-key",
                    "COMPRESSOR_SRC": str(src),
                    "COMPRESSOR_EXP_ROOT": str(tmp_path / "experiments"),
                    "PYPI_INDEX_URL": "https://pypi.example/simple",
                    "PIP_DEFAULT_TIMEOUT": "321",
                    "PIP_RETRIES": "7",
                    "UV_HTTP_TIMEOUT": "654",
                    "PYPI_FILE_HOST": "https://packages.example",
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

            isolated_env = (
                tmp_path
                / "experiments"
                / "compression-skill-exp-demo-9"
                / ".codex-isolated"
                / ".env"
            ).read_text()
            self.assertIn("export PYPI_INDEX_URL='https://pypi.example/simple'", isolated_env)
            self.assertIn("export PIP_INDEX_URL='https://pypi.example/simple'", isolated_env)
            self.assertIn("export UV_DEFAULT_INDEX='https://pypi.example/simple'", isolated_env)
            self.assertIn("export PIP_DEFAULT_TIMEOUT='321'", isolated_env)
            self.assertIn("export PIP_RETRIES='7'", isolated_env)
            self.assertIn("export UV_HTTP_TIMEOUT='654'", isolated_env)
            self.assertIn("export PYPI_FILE_HOST='https://packages.example'", isolated_env)
            self.assertIn('REAL_HOME_FOR_CODEX/.local/uv-bootstrap/bin', isolated_env)

            copied_lock = (
                tmp_path / "experiments" / "compression-skill-exp-demo-9" / "uv.lock"
            ).read_text()
            self.assertIn('source = { registry = "https://pypi.example/simple" }', copied_lock)
            self.assertIn("https://packages.example/packages/demo.tar.gz", copied_lock)
            self.assertNotIn("https://pypi.org/simple", copied_lock)
            self.assertNotIn("https://files.pythonhosted.org", copied_lock)

    def test_server_sync_script_documents_safe_server_flow(self) -> None:
        script_path = REPO_ROOT / "sync_server_experiment.sh"
        text = script_path.read_text()
        self.assertIn("sync_server_experiment.sh [exp_id] [options]", text)
        self.assertIn('SSH_HOST="AgentLabAliCloud"', text)
        self.assertIn('REMOTE_ROOT="~/yjyx"', text)
        self.assertIn('PROJECT_NAME="compressor"', text)
        self.assertIn('REPO_ROOT="$(cd -- "${SCRIPT_DIR}" && pwd -P)"', text)
        self.assertIn("rsync -az --delete", text)
        self.assertIn("--exclude='.env'", text)
        self.assertIn("--exclude='jobs/'", text)
        self.assertIn("--exclude='results.tsv'", text)
        self.assertIn('docker image inspect python:3.12-slim-bookworm', text)
        self.assertIn("docker.1ms.run/library/python:3.12-slim-bookworm", text)
        self.assertIn("PIP_INDEX_URL", text)
        self.assertIn("--pypi-file-host", text)
        self.assertIn('PYPI_FILE_HOST=$(shell_quote "${PYPI_FILE_HOST}")', text)
        self.assertIn('PYPI_INDEX_URL="${PYPI_INDEX_URL}"', text)
        self.assertIn('PIP_INDEX_URL="${PYPI_INDEX_URL}"', text)
        self.assertIn('UV_DEFAULT_INDEX="${PYPI_INDEX_URL}"', text)
        self.assertIn("UV_HTTP_TIMEOUT=180", text)
        self.assertIn('PYPI_FILE_HOST="${PYPI_FILE_HOST}"', text)
        self.assertIn('COMPRESSOR_SRC="${REMOTE_PROJECT}"', text)
        self.assertIn('COMPRESSOR_EXP_ROOT="${REMOTE_EXP_ROOT}"', text)
        self.assertIn('cd "${EXP_DIR}"', text)
        self.assertIn('export PATH="${HOME}/.local/uv-bootstrap/bin:${HOME}/.local/bin:${PATH}"', text)
        self.assertIn("--smoke", text)
        self.assertNotIn("systemctl restart docker", text)
        self.assertNotIn("service docker restart", text)
        self.assertNotIn("docker system prune", text)
        self.assertNotIn("docker stop", text)

    def test_server_sync_script_has_valid_bash_syntax(self) -> None:
        result = subprocess.run(
            ["bash", "-n", "sync_server_experiment.sh"],
            cwd=REPO_ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_program_results_log_schema_omits_compressor_tokens(self) -> None:
        text = (REPO_ROOT / "program.md").read_text()
        self.assertIn(
            "commit\tbenchmark\tsplit\tmode\tmechanism_family\tscore\tpassed\tledger_task_input_tokens\tledger_original_input_tokens\tsaved_input_tokens\tapi_prompt_tokens\tfallback_rate\tstatus\tdescription",
            text,
        )
        self.assertNotIn("compressor_tokens", text)

    def test_program_leaves_code_evolution_choice_to_meta_agent(self) -> None:
        text = (REPO_ROOT / "program.md").read_text()
        self.assertIn("Decide the next package change yourself", text)
        self.assertIn("Do not wait for a human-supplied method", text)
        self.assertNotIn("Choose one falsifiable mechanism hypothesis", text)

    def test_program_guides_meta_agent_to_sample_historical_trajectories(self) -> None:
        text = (REPO_ROOT / "program.md").read_text()
        self.assertIn("sample trajectories from retained runs, failed runs, high-token runs, and near-miss runs", text)
        self.assertIn("what history the task agent used", text)
        self.assertIn("where the solve failed or recovered", text)
        script = (REPO_ROOT / "create_compression_skill_exp.sh").read_text()
        self.assertIn("trajectory evidence used", script)

    def test_program_documents_timeout_crash_and_git_semantics(self) -> None:
        text = (REPO_ROOT / "program.md").read_text()
        self.assertIn("## Timeout / Crash Handling", text)
        self.assertIn("run.log", text)
        self.assertIn("status `crash`", text)
        self.assertIn("commit only after the completed result qualifies as keep", text)
        self.assertIn("On discard, revert only the active compressor package", text)

    @staticmethod
    def _write_direct_compressor(base: Path, source: str) -> Path:
        root = base / "demo-compressor"
        root.mkdir(parents=True)
        (root / "compressor.py").write_text(source)
        return root


if __name__ == "__main__":
    unittest.main()
