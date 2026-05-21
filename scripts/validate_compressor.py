#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from context_compression.direct_compressor import (
    DirectCompressorError,
    call_direct_compressor,
    compressor_entrypoint,
    compressor_package_hash,
    validate_compressor_package,
)


def _smoke_payload(compressor_root: Path) -> dict:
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
        "compressor_root": str(compressor_root),
        "call_index": 1,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a direct compressor package.")
    parser.add_argument("compressor_root", type=Path)
    parser.add_argument("--timeout-sec", type=float, default=5.0)
    args = parser.parse_args()
    try:
        entrypoint = validate_compressor_package(args.compressor_root)
        result, runtime_ms = call_direct_compressor(
            args.compressor_root,
            _smoke_payload(args.compressor_root),
            timeout_sec=args.timeout_sec,
        )
    except DirectCompressorError as exc:
        print(f"invalid: {exc}")
        return 1
    print(
        json.dumps(
            {
                "status": "ok",
                "compressor_root": str(args.compressor_root),
                "entrypoint": str(entrypoint),
                "package_hash": compressor_package_hash(args.compressor_root),
                "runtime_ms": runtime_ms,
                "compressed_items": len(result["compressed_input_items"]),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
