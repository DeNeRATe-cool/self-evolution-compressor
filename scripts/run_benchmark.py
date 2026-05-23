#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path


def _resolve_uv_bin() -> str:
    env_uv = os.environ.get("UV_BIN")
    if env_uv:
        return env_uv
    path_uv = shutil.which("uv")
    if path_uv:
        return path_uv

    home = Path.home()
    for candidate in (
        home / ".local" / "uv-bootstrap" / "bin" / "uv",
        home / ".local" / "bin" / "uv",
    ):
        if candidate.exists():
            return str(candidate)
    return "uv"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Harbor benchmark for a split.")
    parser.add_argument("--tasks", default="tasks", help="Harbor tasks root")
    parser.add_argument("--job-name", default="latest")
    parser.add_argument("--concurrency", "-n", default="20")
    parser.add_argument("--limit", "-l", default=None)
    parser.add_argument("--mode", choices=["identity", "direct"], default="direct")
    parser.add_argument("--benchmark", default=None)
    parser.add_argument("--compressor-root", default=None)
    args = parser.parse_args()

    env = os.environ.copy()
    env.setdefault("DOCKER_BUILDKIT", "0")
    uv_bin = _resolve_uv_bin()
    env["COMPRESSOR_MODE"] = args.mode
    if args.benchmark:
        env["COMPRESSOR_BENCHMARK"] = args.benchmark
    if args.mode == "direct":
        if not args.benchmark and not args.compressor_root:
            raise SystemExit("--mode direct requires --benchmark or --compressor-root")
        compressor_root = args.compressor_root
        if not compressor_root:
            compressor_root = f"benchmarks/{args.benchmark}/compressors/{args.benchmark}-compressor"
        env["COMPRESSOR_ROOT"] = str(Path(compressor_root))

    cmd = [
        uv_bin,
        "run",
        "harbor",
        "run",
        "-p",
        args.tasks,
        "-n",
        str(args.concurrency),
        "--agent-import-path",
        "agent:AutoAgent",
        "-o",
        "jobs",
        "--job-name",
        args.job_name,
    ]
    if args.limit:
        cmd.extend(["-l", str(args.limit)])

    Path("jobs").mkdir(exist_ok=True)
    with open("run.log", "w") as log:
        return subprocess.call(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)


if __name__ == "__main__":
    raise SystemExit(main())
