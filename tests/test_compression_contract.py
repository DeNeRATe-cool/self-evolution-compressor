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

    def test_compare_results_uses_success_and_task_input_tokens_without_compressor_tokens(self) -> None:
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
        self.assertEqual(candidate["task_input_tokens"], 800)
        self.assertEqual(candidate["original_input_tokens"], 1000)
        self.assertEqual(candidate["saved_input_tokens"], 200)

    def test_experiment_workspace_script_copies_only_direct_compressor_scripts(self) -> None:
        text = (REPO_ROOT / "create_compression_skill_exp.sh").read_text()
        self.assertIn("validate_compressor.py", text)
        self.assertIn("compare_results.py", text)
        self.assertIn("run_benchmark.py", text)
        self.assertNotIn("build_compressor.py", text)
        self.assertNotIn("validate_skill.py", text)
        self.assertNotIn("validate_generated_compressor.py", text)
        self.assertIn(
            "commit\tbenchmark\tsplit\tmode\tmechanism_family\tscore\tpassed\ttask_input_tokens\tfallback_rate\tstatus\tdescription",
            text,
        )
        self.assertNotIn("task_input_tokens\tcompressor_tokens\tfallback_rate", text)

    def test_program_results_log_schema_omits_compressor_tokens(self) -> None:
        text = (REPO_ROOT / "program.md").read_text()
        self.assertIn(
            "commit\tbenchmark\tsplit\tmode\tmechanism_family\tscore\tpassed\ttask_input_tokens\tfallback_rate\tstatus\tdescription",
            text,
        )
        self.assertNotIn("task_input_tokens\tcompressor_tokens\tfallback_rate", text)

    @staticmethod
    def _write_direct_compressor(base: Path, source: str) -> Path:
        root = base / "demo-compressor"
        root.mkdir(parents=True)
        (root / "compressor.py").write_text(source)
        return root


if __name__ == "__main__":
    unittest.main()
