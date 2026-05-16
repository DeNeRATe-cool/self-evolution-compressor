#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import shutil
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
    parser.add_argument("--generator-skill-root", default=None)
    parser.add_argument("--benchmark", default=None)
    parser.add_argument("--compressor-impl", choices=["generated", "keyword"], default="generated")
    parser.add_argument("--generated-path", default=None)
    parser.add_argument("--skip-build-compressor", action="store_true")
    parser.add_argument("--template-compressor", action="store_true")
    args = parser.parse_args()

    env = os.environ.copy()
    uv_bin = os.environ.get("UV_BIN") or shutil.which("uv") or "/Users/denerate/.local/bin/uv"
    generator_skill_root = args.generator_skill_root or args.skill_root
    env["COMPRESSOR_MODE"] = args.mode
    if generator_skill_root:
        env["COMPRESSOR_SKILL_ROOT"] = generator_skill_root
    if args.benchmark:
        env["COMPRESSOR_BENCHMARK"] = args.benchmark
    if args.mode == "skill":
        env["COMPRESSOR_IMPL"] = args.compressor_impl
        if args.compressor_impl == "generated":
            if not generator_skill_root or not args.benchmark:
                raise SystemExit("--mode skill --compressor-impl generated requires --generator-skill-root and --benchmark")
            generated_path = args.generated_path
            if not generated_path and not args.skip_build_compressor:
                build_cmd = [
                    uv_bin,
                    "run",
                    "python",
                    "scripts/build_compressor.py",
                    "--benchmark",
                    args.benchmark,
                    "--generator-skill-root",
                    generator_skill_root,
                ]
                if args.template_compressor:
                    build_cmd.append("--template-only")
                build_result = subprocess.run(build_cmd, env=env, text=True, capture_output=True, check=False)
                if build_result.returncode != 0:
                    Path("run.log").write_text(build_result.stdout + build_result.stderr)
                    return build_result.returncode
                try:
                    payload = build_result.stdout[build_result.stdout.find("{") :]
                    data = json.loads(payload)
                    generated_path = data["latest"]
                except Exception:
                    generated_path = f".generated/compressors/{args.benchmark}/latest/compressor.py"
            if not generated_path:
                generated_path = f".generated/compressors/{args.benchmark}/latest/compressor.py"
            env["COMPRESSOR_GENERATED_PATH"] = generated_path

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
