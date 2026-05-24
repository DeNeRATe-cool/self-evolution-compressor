#!/usr/bin/env python3
from __future__ import annotations

import argparse
import glob
import json
import subprocess
from pathlib import Path

RESULTS_TSV_COLUMNS = (
    "commit",
    "benchmark",
    "split",
    "mode",
    "mechanism_family",
    "score",
    "passed",
    "ledger_task_input_tokens",
    "ledger_original_input_tokens",
    "saved_input_tokens",
    "api_prompt_tokens",
    "fallback_rate",
    "status",
    "description",
)


def _read_float(path: str) -> float:
    try:
        return float(Path(path).read_text().strip())
    except Exception:
        return 0.0


def _read_json(path: str) -> dict:
    try:
        data = json.loads(Path(path).read_text())
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _read_api_prompt_tokens(path: str) -> int:
    metrics = _read_json(path).get("final_metrics", {})
    if not isinstance(metrics, dict):
        return 0
    try:
        return int(metrics.get("total_prompt_tokens", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _git_short_head() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "unknown"


def summarize_job(job_dir: Path) -> dict:
    task_dirs = [path for path in job_dir.glob("*__*") if path.is_dir()]
    rewards = [_read_float(str(path / "verifier" / "reward.txt")) for path in task_dirs]
    ledgers = []
    for path in glob.glob(str(job_dir / "*__*" / "agent" / "token_ledger.json")):
        ledger = _read_json(path)
        if ledger:
            ledgers.append(ledger)
    passed = sum(1 for score in rewards if score >= 1.0)
    total = len(rewards)
    ledger_task_input = sum(int(x.get("task_input_tokens", 0)) for x in ledgers)
    ledger_original_input = sum(int(x.get("original_input_tokens", 0)) for x in ledgers)
    fallback_calls = sum(int(x.get("fallback_calls", 0)) for x in ledgers)
    calls = sum(int(x.get("calls", 0)) for x in ledgers)
    api_prompt_tokens = sum(
        _read_api_prompt_tokens(path)
        for path in glob.glob(str(job_dir / "*__*" / "agent" / "trajectory.json"))
    )
    return {
        "score": 0.0 if total == 0 else sum(rewards) / total,
        "passed": f"{passed}/{total}",
        "ledger_task_input_tokens": ledger_task_input,
        "ledger_original_input_tokens": ledger_original_input,
        "saved_input_tokens": ledger_original_input - ledger_task_input,
        "api_prompt_tokens": api_prompt_tokens,
        "fallback_rate": 0.0 if calls == 0 else fallback_calls / calls,
    }


def decide(candidate: dict, best: dict) -> str:
    cand_score = float(candidate["score"])
    best_score = float(best["score"])
    cand_tokens = int(candidate.get("ledger_task_input_tokens", 0))
    best_tokens = int(best.get("ledger_task_input_tokens", 0))
    fallback_rate = float(candidate.get("fallback_rate", 0.0))
    if fallback_rate > 0.20:
        return "discard"
    if cand_score > best_score:
        return "keep"
    if cand_score >= best_score - 0.01 and best_tokens and cand_tokens <= int(best_tokens * 0.90):
        return "keep"
    return "discard"


def format_results_row(summary: dict, metadata: dict) -> str:
    values = {
        "commit": metadata["commit"],
        "benchmark": metadata["benchmark"],
        "split": metadata["split"],
        "mode": metadata["mode"],
        "mechanism_family": metadata["mechanism_family"],
        "score": summary["score"],
        "passed": summary["passed"],
        "ledger_task_input_tokens": summary["ledger_task_input_tokens"],
        "ledger_original_input_tokens": summary["ledger_original_input_tokens"],
        "saved_input_tokens": summary["saved_input_tokens"],
        "api_prompt_tokens": summary["api_prompt_tokens"],
        "fallback_rate": summary["fallback_rate"],
        "status": summary["status"],
        "description": metadata["description"],
    }
    return "\t".join(str(values[column]).replace("\t", " ") for column in RESULTS_TSV_COLUMNS)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare Harbor jobs using success-first/token-second rules.")
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--best", type=Path)
    parser.add_argument("--commit", default=None)
    parser.add_argument("--benchmark", default="spreadsheetbench")
    parser.add_argument("--split", default="dev")
    parser.add_argument("--mode", default="direct")
    parser.add_argument("--mechanism-family", default="unknown")
    parser.add_argument("--description", default=None)
    parser.add_argument("--status-override", choices=["keep", "discard", "crash"], default=None)
    args = parser.parse_args()
    candidate = summarize_job(args.candidate)
    best = summarize_job(args.best) if args.best else candidate
    candidate["status"] = args.status_override or decide(candidate, best)
    metadata = {
        "commit": args.commit or _git_short_head(),
        "benchmark": args.benchmark,
        "split": args.split,
        "mode": args.mode,
        "mechanism_family": args.mechanism_family,
        "description": args.description or f"job={args.candidate.name}",
    }
    candidate["results_tsv_header"] = "\t".join(RESULTS_TSV_COLUMNS)
    candidate["results_tsv_row"] = format_results_row(candidate, metadata)
    print(json.dumps(candidate, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
