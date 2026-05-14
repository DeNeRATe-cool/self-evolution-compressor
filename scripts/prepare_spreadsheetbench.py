#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
import shutil
from pathlib import Path


def _select(tasks: list[Path], split: str, seed: int) -> list[Path]:
    rng = random.Random(seed)
    shuffled = list(tasks)
    rng.shuffle(shuffled)
    sizes = {"smoke": 5, "train": 40, "dev": 40}
    if split == "full":
        return shuffled
    start = 0 if split == "smoke" else 5 if split == "train" else 45
    return shuffled[start : start + sizes[split]]


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy a deterministic subset of SpreadsheetBench Harbor tasks.")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("tasks"))
    parser.add_argument("--split", choices=["smoke", "train", "dev", "full"], default="smoke")
    parser.add_argument("--seed", type=int, default=20260514)
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    task_dirs = sorted(path for path in args.source.iterdir() if path.is_dir() and (path / "task.toml").exists())
    selected = _select(task_dirs, args.split, args.seed)
    if args.clean and args.output.exists():
        shutil.rmtree(args.output)
    args.output.mkdir(parents=True, exist_ok=True)
    for path in selected:
        dest = args.output / path.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(path, dest)
        dockerfile = dest / "environment" / "Dockerfile"
        if dockerfile.exists():
            text = dockerfile.read_text().replace("FROM autoagent-base", "FROM compression-skill-base")
            dockerfile.write_text(text)
    print(json.dumps({"generated": len(selected), "output": str(args.output), "split": args.split}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

