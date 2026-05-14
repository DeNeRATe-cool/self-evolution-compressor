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
        self.ledger_path = self.logs_dir / "token_ledger.json"
        self.ledger = TokenLedger()

    def record(self, decision: CompressionDecision) -> None:
        self.ledger.record(decision)
        with self.trace_path.open("a") as f:
            f.write(decision.model_dump_json() + "\n")
        self.ledger_path.write_text(json.dumps(self.ledger.as_metrics(), indent=2))

    def write_extra(self, name: str, payload: Any) -> None:
        (self.logs_dir / name).write_text(json.dumps(payload, indent=2, default=str))

