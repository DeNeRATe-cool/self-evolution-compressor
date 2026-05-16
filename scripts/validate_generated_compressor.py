#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from context_compression.generated_compressor import GeneratedCompressorError, call_generated_compressor, validate_generated_source


def _smoke_payload() -> dict:
    long_passage = (
        "Question: Which founder approved the film 24 Hours on Craigslist? "
        "Output path: /task/answer.txt. "
        "[24 Hours on Craigslist] The film was made with the approval of Craigslist founder Craig Newmark. "
        "[Craig Newmark] Craig Alexander Newmark is an American internet entrepreneur. "
        + "irrelevant candidate passage about unrelated sports standings. " * 240
    )
    return {
        "instructions": "Solve the task and preserve output path requirements.",
        "input_items": [{"role": "user", "content": long_passage}],
        "token_budget": 500,
        "model": "gpt-5",
        "benchmark": "smoke",
        "generator_skill_root": "",
        "call_index": 1,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a generated compressor module.")
    parser.add_argument("compressor", type=Path)
    parser.add_argument("--timeout-sec", type=float, default=5.0)
    parser.add_argument("--allow-identity", action="store_true", help="Allow a compressor that returns all input items unchanged.")
    args = parser.parse_args()
    try:
        validate_generated_source(args.compressor)
        result, runtime_ms = call_generated_compressor(
            args.compressor,
            _smoke_payload(),
            timeout_sec=args.timeout_sec,
            allow_identity=args.allow_identity,
        )
    except GeneratedCompressorError as exc:
        print(f"invalid: {exc}")
        return 1
    print(
        json.dumps(
            {
                "status": "ok",
                "compressor": str(args.compressor),
                "runtime_ms": runtime_ms,
                "kept": len(result.get("kept_item_ids", [])),
                "dropped": len(result.get("dropped_item_ids", [])),
                "summaries": len(result.get("summary_items", [])),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
