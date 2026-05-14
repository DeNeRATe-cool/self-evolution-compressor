from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from context_compression.contracts import CompiledCompressionPolicy
from context_compression.runtime_filter import build_call_model_input_filter
from context_compression.skill_loader import load_skill_package
from context_compression.trace import TraceWriter


class CompressionContractTests(unittest.TestCase):
    def test_identity_filter_preserves_input(self) -> None:
        data = SimpleNamespace(instructions="system", input=[{"role": "user", "content": "hello"}])
        filter_fn = build_call_model_input_filter(None, mode="identity")
        result = asyncio.run(filter_fn(data))
        output = result["input"] if isinstance(result, dict) else result.input
        self.assertEqual(output, data.input)

    def test_identity_filter_reads_call_model_data_payload(self) -> None:
        model_data = SimpleNamespace(instructions="system", input=[{"role": "user", "content": "hello"}])
        data = SimpleNamespace(model_data=model_data, agent=None, context=None)
        filter_fn = build_call_model_input_filter(None, mode="identity")
        result = asyncio.run(filter_fn(data))
        output = result["input"] if isinstance(result, dict) else result.input
        self.assertEqual(output, model_data.input)

    def test_skill_filter_writes_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            writer = TraceWriter(tmp)
            policy = CompiledCompressionPolicy(
                benchmark_name="fake",
                skill_name="fake-skill",
                description="Load when testing compression.",
                token_budget=10,
                keep_recent_items=2,
            )
            items = [{"role": "user", "content": f"old stdout duplicate log {i}" * 20} for i in range(10)]
            data = SimpleNamespace(instructions="system", input=items)
            filter_fn = build_call_model_input_filter(policy, mode="skill", trace_writer=writer)
            asyncio.run(filter_fn(data))
            self.assertTrue((Path(tmp) / "compression_trace.jsonl").exists())
            self.assertTrue((Path(tmp) / "token_ledger.json").exists())

    def test_skill_loader_rejects_clutter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo-skill"
            root.mkdir()
            (root / "SKILL.md").write_text(
                '---\nname: demo-skill\ndescription: "Load when testing skill validation."\n---\n\n# Demo\n'
            )
            (root / "README.md").write_text("nope")
            with self.assertRaises(ValueError):
                load_skill_package(root)


if __name__ == "__main__":
    unittest.main()
