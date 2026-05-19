#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from context_compression.generated_compressor import (
    GeneratedCompressorError,
    call_generated_compressor,
    generated_compressor_dir,
    latest_compressor_link,
    skill_hash,
    validate_generated_source,
)
from context_compression.skill_loader import load_skill_package

BUILDER_PROMPT = """You are a compressor-builder agent.

Generate one Python module from the provided compressor generator skill package.
The skill package is the only source of algorithmic guidance. Do not add hidden benchmark heuristics beyond it.
Use the provided tools to inspect the skill package and write the generated compressor.
The generated module runs in a fixed harness; it must be valid standalone runtime code and must not import or read the skill package.

Correctness requirements:
- Write the complete Python source to compressor.py with the write_file tool.
- Run the validation tool before your final answer.
- Define exactly this public entrypoint: compress(payload: dict) -> dict.
- The payload dict contains: instructions, input_items, token_budget, model, benchmark, generator_skill_root, call_index.
- Do not open network connections, import unsafe modules, use subprocess, or call LLMs.
- Do not call attributes or methods named: system, popen, spawn, fork, execv, execve, remove, unlink, rmdir, rename, replace, chmod, chown.
- The output dict must include exactly one key: compressed_input_items.
- compressed_input_items must be non-empty when input_items is non-empty; it may be empty only when input_items is empty.
- Do not hardcode benchmark answers, task ids, verifier outputs, or sample-specific strings.
If the skill package does not specify a compression strategy, an identity compressor that returns all input_items unchanged is acceptable.
"""


class BuilderToolSandbox:
    """Restricted file tools for the build-time compressor agent."""

    def __init__(
        self,
        *,
        skill_root: str | Path,
        workspace: str | Path,
        validator: Callable[[Path], str] | None = None,
    ) -> None:
        self.skill_root = Path(skill_root).resolve()
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self._validator = validator

    def _resolve_skill_path(self, path: str) -> Path:
        candidate = (self.skill_root / path).resolve()
        try:
            candidate.relative_to(self.skill_root)
        except ValueError as exc:
            raise PermissionError(f"read outside skill package is not allowed: {path}") from exc
        if not candidate.is_file():
            raise FileNotFoundError(f"skill package file not found: {path}")
        return candidate

    def _resolve_workspace_path(self, path: str) -> Path:
        candidate = (self.workspace / path).resolve()
        try:
            candidate.relative_to(self.workspace)
        except ValueError as exc:
            raise PermissionError(f"write outside builder workspace is not allowed: {path}") from exc
        return candidate

    def list_files(self) -> list[str]:
        files: list[str] = []
        for path in sorted(self.skill_root.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                files.append(path.relative_to(self.skill_root).as_posix())
        return files

    def read_file(self, path: str) -> str:
        return self._resolve_skill_path(path).read_text(errors="replace")

    def write_file(self, path: str, content: str) -> str:
        target = self._resolve_workspace_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        return target.relative_to(self.workspace).as_posix()

    def run_validation(self) -> str:
        compressor = self.workspace / "compressor.py"
        if self._validator is not None:
            return self._validator(compressor)
        validate_generated_source(compressor)
        result, runtime_ms = call_generated_compressor(compressor, _smoke_payload())
        return json.dumps(
            {
                "status": "ok",
                "runtime_ms": runtime_ms,
                "compressed_items": len(result["compressed_input_items"]),
            },
            indent=2,
        )


def _template_source(benchmark: str, package_text: str) -> str:
    escaped_benchmark = json.dumps(benchmark)
    escaped_skill = json.dumps(package_text[:1000])
    return f'''from __future__ import annotations

from typing import Any

BENCHMARK = {escaped_benchmark}
SKILL_DIGEST = {escaped_skill}


def _item_id(index: int, item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("id") or item.get("call_id") or item.get("tool_call_id") or f"{{index}}:{{item.get('role') or item.get('type') or 'item'}}")
    return f"{{index}}:{{type(item).__name__}}"


def compress(payload: dict) -> dict:
    input_items = list(payload.get("input_items") or [])
    return {{"compressed_input_items": input_items}}
'''


def _package_text(skill_root: Path) -> str:
    package = load_skill_package(skill_root)
    blocks = [f"name: {package.name}", f"description: {package.description}", package.skill_md]
    for file in package.files:
        if file.path == "SKILL.md":
            continue
        blocks.append(f"--- {file.path} ---\n{file.text or ''}")
    return "\n\n".join(blocks)


def _smoke_payload() -> dict[str, Any]:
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


async def _generate_with_agent(
    benchmark: str,
    *,
    skill_root: Path,
    workspace: Path,
    model: str,
) -> tuple[str, dict[str, int]]:
    from openai import AsyncOpenAI
    from agents import Agent, Runner, function_tool, set_default_openai_client, set_tracing_disabled

    load_dotenv()
    kwargs: dict[str, str] = {}
    if os.environ.get("OPENAI_API_KEY"):
        kwargs["api_key"] = os.environ["OPENAI_API_KEY"]
    if os.environ.get("OPENAI_BASE_URL"):
        kwargs["base_url"] = os.environ["OPENAI_BASE_URL"]
    if kwargs:
        set_default_openai_client(AsyncOpenAI(**kwargs), use_for_tracing=False)
    set_tracing_disabled(os.environ.get("OPENAI_AGENTS_DISABLE_TRACING", "1") != "0")

    sandbox = BuilderToolSandbox(skill_root=skill_root, workspace=workspace)

    def _call_tool(fn, *args: str) -> str:
        try:
            result = fn(*args)
            if isinstance(result, str):
                return result
            return json.dumps(result, indent=2)
        except Exception as exc:
            return f"ERROR: {type(exc).__name__}: {exc}"

    @function_tool
    def list_files() -> str:
        """List files in the active compressor generator skill package."""
        return _call_tool(sandbox.list_files)

    @function_tool
    def read_file(path: str) -> str:
        """Read one file from the active compressor generator skill package."""
        return _call_tool(sandbox.read_file, path)

    @function_tool
    def write_file(path: str, content: str) -> str:
        """Write one file inside the builder workspace. Use compressor.py for the final module."""
        return _call_tool(sandbox.write_file, path, content)

    @function_tool
    def run_validation() -> str:
        """Validate builder_workspace/compressor.py against the strict runtime contract."""
        return _call_tool(sandbox.run_validation)

    package = load_skill_package(skill_root)
    agent = Agent(
        name="skill_compressor_builder",
        instructions=BUILDER_PROMPT,
        tools=[list_files, read_file, write_file, run_validation],
        model=model,
    )
    prompt = (
        f"Benchmark: {benchmark}\n\n"
        f"Skill name: {package.name}\n"
        f"Skill description: {package.description}\n\n"
        "SKILL.md body follows. Use tools to inspect any referenced package files before writing compressor.py.\n\n"
        f"{package.skill_md}\n\n"
        "Available package files:\n"
        f"{json.dumps(sandbox.list_files(), indent=2)}\n"
    )
    result = await Runner.run(agent, input=prompt, max_turns=12)
    compressor_path = workspace / "compressor.py"
    if not compressor_path.exists():
        raise RuntimeError("builder did not write compressor.py with the write_file tool")
    source = compressor_path.read_text()
    usage = {"input_tokens": 0, "output_tokens": 0}
    for response in getattr(result, "raw_responses", []):
        raw_usage = getattr(response, "usage", None)
        usage["input_tokens"] += int(getattr(raw_usage, "input_tokens", 0) or 0)
        usage["output_tokens"] += int(getattr(raw_usage, "output_tokens", 0) or 0)
    return source, usage


def _write_outputs(out_dir: Path, latest_dir: Path, source: str, manifest: dict[str, Any], *, allow_identity: bool = False) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    latest_dir.mkdir(parents=True, exist_ok=True)
    compressor_path = out_dir / "compressor.py"
    compressor_path.write_text(source)
    validate_generated_source(compressor_path)
    call_generated_compressor(compressor_path, _smoke_payload(), allow_identity=allow_identity)
    (out_dir / "compressor_manifest.json").write_text(json.dumps(manifest, indent=2))
    shutil.copy2(compressor_path, latest_dir / "compressor.py")
    shutil.copy2(out_dir / "compressor_manifest.json", latest_dir / "compressor_manifest.json")
    return compressor_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a generated compressor from a benchmark generator skill package.")
    parser.add_argument("--benchmark", required=True)
    parser.add_argument("--generator-skill-root", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--base-dir", type=Path, default=Path(".generated/compressors"))
    parser.add_argument("--model", default=os.environ.get("OPENAI_MODEL", "gpt-5"))
    parser.add_argument("--template-only", action="store_true", help="Generate a zero-cost identity compressor without an LLM call.")
    args = parser.parse_args()
    generator_skill_root = args.generator_skill_root
    if generator_skill_root is None:
        parser.error("--generator-skill-root is required")

    package_text = _package_text(generator_skill_root)
    digest = skill_hash(generator_skill_root)
    out_dir = args.out_dir or generated_compressor_dir(args.benchmark, generator_skill_root, args.base_dir)
    latest_dir = latest_compressor_link(args.benchmark, args.base_dir)
    usage = {"input_tokens": 0, "output_tokens": 0}
    if args.template_only:
        source = _template_source(args.benchmark, package_text)
        builder = "identity-template"
    else:
        builder = "openai-agents-sdk"
        source = ""
        last_error: Exception | None = None
        for attempt in range(1, 4):
            builder_workspace = out_dir / "builder_workspace"
            source, usage = asyncio.run(
                _generate_with_agent(
                    args.benchmark,
                    skill_root=generator_skill_root,
                    workspace=builder_workspace,
                    model=args.model,
                )
            )
            manifest = {
                "benchmark": args.benchmark,
                "skill_kind": "generator",
                "generator_skill_root": str(generator_skill_root),
                "skill_hash": digest,
                "builder": builder,
                "builder_model": args.model,
                "builder_input_tokens": usage["input_tokens"],
                "builder_output_tokens": usage["output_tokens"],
                "builder_workspace": str(builder_workspace),
                "allow_identity": False,
                "builder_attempt": attempt,
            }
            try:
                compressor_path = _write_outputs(out_dir, latest_dir, source, manifest)
            except GeneratedCompressorError as exc:
                last_error = exc
                continue
            print(json.dumps({"status": "ok", "compressor_path": str(compressor_path), "latest": str(latest_dir / "compressor.py"), **manifest}, indent=2))
            return 0
        raise SystemExit(f"generated compressor failed smoke validation after 3 attempts: {last_error}")

    manifest = {
        "benchmark": args.benchmark,
        "skill_kind": "generator",
        "generator_skill_root": str(generator_skill_root),
        "skill_hash": digest,
        "builder": builder,
        "builder_model": args.model,
        "builder_input_tokens": usage["input_tokens"],
        "builder_output_tokens": usage["output_tokens"],
        "allow_identity": args.template_only,
    }
    compressor_path = _write_outputs(out_dir, latest_dir, source, manifest, allow_identity=args.template_only)
    print(json.dumps({"status": "ok", "compressor_path": str(compressor_path), "latest": str(latest_dir / "compressor.py"), **manifest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
