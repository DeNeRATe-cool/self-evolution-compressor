#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Harbor benchmark for a split.")
    parser.add_argument("--tasks", default="tasks", help="Harbor tasks root")
    parser.add_argument("--job-name", default="latest")
    parser.add_argument("--concurrency", "-n", default="20")
    parser.add_argument("--limit", "-l", default=None)
    parser.add_argument("--mode", choices=["identity", "skill"], default="skill")
    parser.add_argument("--skill-root", default=None)
    parser.add_argument("--benchmark", default=None)
    args = parser.parse_args()

    env = os.environ.copy()
    env["COMPRESSOR_MODE"] = args.mode
    if args.skill_root:
        env["COMPRESSOR_SKILL_ROOT"] = args.skill_root
    if args.benchmark:
        env["COMPRESSOR_BENCHMARK"] = args.benchmark

    cmd = [
        os.environ.get("UV_BIN", "uv"),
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

