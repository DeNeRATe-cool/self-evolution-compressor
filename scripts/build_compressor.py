#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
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

Generate one Python module implementing benchmark-specific context compression from the provided compressor generator skill package.
The skill package is guidance for producing a compressor; it is not runtime code and it must not be imported or read by the generated module.

Hard requirements:
- Return only Python source code.
- Define exactly this public entrypoint: compress(payload: dict) -> dict.
- Do not read files, open network connections, import unsafe modules, use subprocess, or call LLMs.
- Use only Python standard-library imports from: json, re, math, statistics, collections, dataclasses, functools, itertools, string, typing.
- Do not call attributes or methods named: system, popen, spawn, fork, execv, execve, remove, unlink, rmdir, rename, replace, chmod, chown.
- Avoid string .replace(); use re.sub(...) for text cleanup instead.
- Preserve current task instructions, current user request, output path requirements, verifier feedback, and recent tool results.
- Preserve the first 160 characters of the first and last input item as contiguous substrings in compressed_input_items whenever those items exist.
- For dict input items, that protected prefix is from content/output/text, not role/type/name metadata or serialized JSON.
- Support intra-item compression: if one item is very long, compress inside that item by keeping relevant sentences/passages.
- The output dict must include: compressed_input_items, kept_item_ids, dropped_item_ids, summary_items, rationale, risk_level.
- Output types are strict: compressed_input_items/list, kept_item_ids/list[str], dropped_item_ids/list[str], summary_items/list[dict], rationale/string, risk_level one of low/medium/high.
- rationale must be one concise string, never a dict or list.
- Do not hardcode benchmark answers, task ids, verifier outputs, or sample-specific strings.
"""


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
    return {{
        "compressed_input_items": input_items,
        "kept_item_ids": [_item_id(index, item) for index, item in enumerate(input_items)],
        "dropped_item_ids": [],
        "summary_items": [],
        "rationale": "Identity template returned the full input history unchanged.",
        "risk_level": "low",
    }}
'''


def _package_text(skill_root: Path) -> str:
    package = load_skill_package(skill_root)
    blocks = [f"name: {package.name}", f"description: {package.description}", package.skill_md]
    for file in package.files:
        if file.path == "SKILL.md" or file.text is None:
            continue
        blocks.append(f"--- {file.path} ---\n{file.text}")
    return "\n\n".join(blocks)


def _extract_python_source(output: str) -> str:
    text = output.strip()
    fenced = re.search(r"```(?:python)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    if "def compress(" not in text:
        raise RuntimeError("builder output did not contain def compress(payload: dict) -> dict")
    return text + "\n"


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


async def _generate_with_agent(benchmark: str, package_text: str, model: str) -> tuple[str, dict[str, int]]:
    from openai import AsyncOpenAI
    from agents import Agent, Runner, set_default_openai_client, set_tracing_disabled

    load_dotenv()
    kwargs: dict[str, str] = {}
    if os.environ.get("OPENAI_API_KEY"):
        kwargs["api_key"] = os.environ["OPENAI_API_KEY"]
    if os.environ.get("OPENAI_BASE_URL"):
        kwargs["base_url"] = os.environ["OPENAI_BASE_URL"]
    if kwargs:
        set_default_openai_client(AsyncOpenAI(**kwargs), use_for_tracing=False)
    set_tracing_disabled(os.environ.get("OPENAI_AGENTS_DISABLE_TRACING", "1") != "0")

    agent = Agent(name="skill_compressor_builder", instructions=BUILDER_PROMPT, model=model)
    prompt = (
        f"Benchmark: {benchmark}\n\n"
        "Skill package content follows. Generate the compressor module now.\n\n"
        f"{package_text}"
    )
    result = await Runner.run(agent, input=prompt, max_turns=1)
    source = _extract_python_source(str(result.final_output))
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
            source, usage = asyncio.run(_generate_with_agent(args.benchmark, package_text, args.model))
            manifest = {
                "benchmark": args.benchmark,
                "skill_kind": "generator",
                "generator_skill_root": str(generator_skill_root),
                "skill_hash": digest,
                "builder": builder,
                "builder_model": args.model,
                "builder_input_tokens": usage["input_tokens"],
                "builder_output_tokens": usage["output_tokens"],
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
