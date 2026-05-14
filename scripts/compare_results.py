#!/usr/bin/env python3
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path


def _read_float(path: str) -> float:
    try:
        return float(Path(path).read_text().strip())
    except Exception:
        return 0.0


def summarize_job(job_dir: Path) -> dict:
    rewards = [_read_float(path) for path in glob.glob(str(job_dir / "*__*" / "verifier" / "reward.txt"))]
    ledgers = []
    for path in glob.glob(str(job_dir / "*__*" / "agent" / "token_ledger.json")):
        try:
            ledgers.append(json.loads(Path(path).read_text()))
        except Exception:
            pass
    passed = sum(1 for score in rewards if score >= 1.0)
    total = len(rewards)
    task_input = sum(int(x.get("task_input_tokens", 0)) for x in ledgers)
    original_input = sum(int(x.get("original_input_tokens", 0)) for x in ledgers)
    compressor_tokens = sum(int(x.get("compressor_tokens", 0)) for x in ledgers)
    fallback_calls = sum(int(x.get("fallback_calls", 0)) for x in ledgers)
    calls = sum(int(x.get("calls", 0)) for x in ledgers)
    return {
        "score": 0.0 if total == 0 else sum(rewards) / total,
        "passed": f"{passed}/{total}",
        "task_input_tokens": task_input,
        "original_input_tokens": original_input,
        "saved_input_tokens": original_input - task_input,
        "compressor_tokens": compressor_tokens,
        "fallback_rate": 0.0 if calls == 0 else fallback_calls / calls,
    }


def decide(candidate: dict, best: dict) -> str:
    cand_score = float(candidate["score"])
    best_score = float(best["score"])
    cand_tokens = int(candidate.get("task_input_tokens", 0))
    best_tokens = int(best.get("task_input_tokens", 0))
    fallback_rate = float(candidate.get("fallback_rate", 0.0))
    if fallback_rate > 0.20:
        return "discard"
    if cand_score > best_score:
        return "keep"
    if cand_score >= best_score - 0.01 and best_tokens and cand_tokens <= int(best_tokens * 0.90):
        return "keep"
    return "discard"


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare Harbor jobs using success-first/token-second rules.")
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--best", type=Path)
    args = parser.parse_args()
    candidate = summarize_job(args.candidate)
    best = summarize_job(args.best) if args.best else candidate
    candidate["status"] = decide(candidate, best)
    print(json.dumps(candidate, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

