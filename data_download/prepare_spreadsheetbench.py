#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
import shutil
from pathlib import Path


DEFAULT_SMOKE_SIZE = 5
DEFAULT_DEV_SIZE = 40


def _select(
    tasks: list[Path],
    split: str,
    seed: int,
    smoke_size: int = DEFAULT_SMOKE_SIZE,
    dev_size: int = DEFAULT_DEV_SIZE,
) -> list[Path]:
    if smoke_size < 0 or dev_size < 0:
        raise ValueError("smoke_size and dev_size must be non-negative")
    rng = random.Random(seed)
    shuffled = list(tasks)
    rng.shuffle(shuffled)
    if split == "full":
        return shuffled
    if split == "smoke":
        return shuffled[:smoke_size]
    if split == "dev":
        return shuffled[smoke_size : smoke_size + dev_size]
    raise ValueError(f"unknown split: {split}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy a deterministic subset of SpreadsheetBench Harbor tasks.")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("tasks"))
    parser.add_argument("--split", choices=["smoke", "dev", "full"], default="smoke")
    parser.add_argument("--smoke-size", type=int, default=DEFAULT_SMOKE_SIZE)
    parser.add_argument("--dev-size", type=int, default=DEFAULT_DEV_SIZE)
    parser.add_argument("--seed", type=int, default=20260514)
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    if args.smoke_size < 0 or args.dev_size < 0:
        parser.error("--smoke-size and --dev-size must be non-negative")
    task_dirs = sorted(path for path in args.source.iterdir() if path.is_dir() and (path / "task.toml").exists())
    selected = _select(task_dirs, args.split, args.seed, args.smoke_size, args.dev_size)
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
    print(
        json.dumps(
            {
                "generated": len(selected),
                "output": str(args.output),
                "split": args.split,
                "smoke_size": args.smoke_size,
                "dev_size": args.dev_size,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
