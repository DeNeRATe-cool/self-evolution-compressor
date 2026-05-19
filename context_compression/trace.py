from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .contracts import CompressionDecision, TokenLedger


class TraceWriter:
    def __init__(self, logs_dir: str | Path):
        self.logs_dir = Path(logs_dir)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.trace_path = self.logs_dir / "compression_trace.jsonl"
        self.history_path = self.logs_dir / "compression_history.jsonl"
        self.ledger_path = self.logs_dir / "token_ledger.json"
        self.ledger = TokenLedger()

    def record(
        self,
        decision: CompressionDecision,
        *,
        instructions: str | None = None,
        original_input_items: list[Any] | None = None,
        compressed_input_items: list[Any] | None = None,
    ) -> None:
        self.ledger.record(decision)
        with self.trace_path.open("a") as f:
            f.write(decision.model_dump_json() + "\n")
        if original_input_items is not None and compressed_input_items is not None:
            payload = {
                "call_index": decision.call_index,
                "mode": decision.mode,
                "instructions": instructions,
                "original_input_items": original_input_items,
                "compressed_input_items": compressed_input_items,
                "original_tokens": decision.original_tokens,
                "compressed_tokens": decision.compressed_tokens,
                "compressor_runtime_ms": decision.compressor_runtime_ms,
                "fallback_used": decision.fallback_used,
            }
            with self.history_path.open("a") as f:
                f.write(json.dumps(payload, default=str) + "\n")
        self.ledger_path.write_text(json.dumps(self.ledger.as_metrics(), indent=2))

    def write_extra(self, name: str, payload: Any) -> None:
        (self.logs_dir / name).write_text(json.dumps(payload, indent=2, default=str))
