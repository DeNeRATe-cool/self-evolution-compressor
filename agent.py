"""Minimal Harbor agent harness with an inline compressor hook."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from datetime import datetime, timezone
from hashlib import sha1
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

from dotenv import load_dotenv

try:
    from openai import AsyncOpenAI
    from agents import Agent, RunConfig, Runner, function_tool, set_default_openai_client, set_tracing_disabled
    from agents.items import (
        ItemHelpers,
        MessageOutputItem,
        ReasoningItem,
        ToolCallItem,
        ToolCallOutputItem,
    )
    from agents.tool import FunctionTool
    from agents.usage import Usage
    from harbor.agents.base import BaseAgent
    from harbor.environments.base import BaseEnvironment
    from harbor.models.agent.context import AgentContext
except Exception:  # pragma: no cover - lets static checks import local modules before deps install
    AsyncOpenAI = Any
    Agent = Any
    RunConfig = Any
    Runner = Any
    FunctionTool = Any
    BaseAgent = object
    BaseEnvironment = Any
    AgentContext = Any
    Usage = Any
    MessageOutputItem = ReasoningItem = ToolCallItem = ToolCallOutputItem = object
    ItemHelpers = Any

    def function_tool(fn):  # type: ignore
        return fn

    def set_default_openai_client(*args, **kwargs):  # type: ignore
        return None

    def set_tracing_disabled(*args, **kwargs):  # type: ignore
        return None


SYSTEM_PROMPT = """You are a benchmark task agent. Solve the task, use tools when useful, and write the required output artifact exactly where the instruction asks.

The conversation history may be filtered by a benchmark-specific compressor. Treat compression as lossy. Prefer exact current instructions, file paths, verifier feedback, and recent tool results over older summaries.
"""
MODEL = os.environ.get("OPENAI_MODEL", "gpt-5")
MAX_TURNS = int(os.environ.get("MAX_TURNS", "30"))


def configure_openai() -> None:
    load_dotenv()
    set_tracing_disabled(os.environ.get("OPENAI_AGENTS_DISABLE_TRACING", "1") != "0")
    kwargs: dict[str, str] = {}
    if os.environ.get("OPENAI_API_KEY"):
        kwargs["api_key"] = os.environ["OPENAI_API_KEY"]
    if os.environ.get("OPENAI_BASE_URL"):
        kwargs["base_url"] = os.environ["OPENAI_BASE_URL"]
    if kwargs:
        set_default_openai_client(AsyncOpenAI(**kwargs), use_for_tracing=False)


def _local_import_roots(compressor_root: Path) -> set[str]:
    roots = {path.stem for path in compressor_root.glob("*.py") if path.is_file()}
    roots.update(path.name for path in compressor_root.iterdir() if (path / "__init__.py").is_file())
    return roots


def _load_module(entrypoint: Path, compressor_root: Path) -> ModuleType:
    module_name = f"_autoresearch_compressor_{sha1(str(compressor_root.resolve()).encode()).hexdigest()}"
    local_roots = _local_import_roots(compressor_root)
    previous_modules = {name: sys.modules.get(name) for name in local_roots}
    for name in local_roots:
        sys.modules.pop(name, None)
    sys.path.insert(0, str(compressor_root))
    try:
        spec = importlib.util.spec_from_file_location(module_name, entrypoint)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"could not load compressor module: {entrypoint}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        try:
            sys.path.remove(str(compressor_root))
        except ValueError:
            pass
        for name, previous in previous_modules.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous


def load_compressor(compressor_root: str | Path) -> Callable[[dict[str, Any]], list[Any]]:
    root = Path(compressor_root)
    entrypoint = root / "compressor.py"
    if not entrypoint.exists():
        raise FileNotFoundError(f"missing compressor entrypoint: {entrypoint}")
    module = _load_module(entrypoint, root)
    compress = getattr(module, "compress", None)
    if not callable(compress):
        raise TypeError(f"{entrypoint} must define callable compress(payload)")
    return compress


def _item_chars(items: list[Any]) -> int:
    total = 0
    for item in items:
        try:
            total += len(json.dumps(item, ensure_ascii=False, default=str))
        except TypeError:
            total += len(str(item))
    return total


def _model_input_data(instructions: str | None, input_items: list[Any]) -> Any:
    try:
        from agents.run_config import ModelInputData

        return ModelInputData(input=input_items, instructions=instructions)
    except Exception:
        return {"instructions": instructions, "input": input_items}


def build_call_model_input_filter(
    *,
    mode: str = "identity",
    benchmark: str = "unknown",
    compressor_root: str | Path | None = None,
    logs_dir: str | Path | None = None,
) -> Callable[[Any], Any]:
    call_index = 0
    logs_path = Path(logs_dir) if logs_dir else None
    if logs_path:
        logs_path.mkdir(parents=True, exist_ok=True)

    async def filter_fn(data: Any) -> Any:
        nonlocal call_index
        call_index += 1
        model_data = getattr(data, "model_data", data)
        instructions = getattr(model_data, "instructions", None)
        input_items = list(getattr(model_data, "input", []) or [])

        if mode == "identity":
            return _model_input_data(instructions, input_items)

        if not compressor_root:
            raise RuntimeError("COMPRESSOR_ROOT is required when COMPRESSOR_MODE=direct")

        payload = {
            "instructions": instructions,
            "input_items": input_items,
            "model": MODEL,
            "benchmark": benchmark,
            "call_index": call_index,
        }
        started = time.perf_counter()
        compress = load_compressor(compressor_root)
        compressed_items = compress(payload)
        runtime_ms = int((time.perf_counter() - started) * 1000)
        if not isinstance(compressed_items, list):
            raise TypeError("compress(payload) must return a list of input items")

        if logs_path:
            trace = {
                "call_index": call_index,
                "benchmark": benchmark,
                "compressor_root": str(compressor_root),
                "original_item_count": len(input_items),
                "compressed_item_count": len(compressed_items),
                "original_chars": _item_chars(input_items),
                "compressed_chars": _item_chars(compressed_items),
                "runtime_ms": runtime_ms,
            }
            with (logs_path / "compression_trace.jsonl").open("a") as f:
                f.write(json.dumps(trace, ensure_ascii=False, default=str) + "\n")

        return _model_input_data(instructions, compressed_items)

    return filter_fn


def create_tools(environment: BaseEnvironment) -> list[FunctionTool]:
    @function_tool
    async def run_shell(command: str) -> str:
        """Run a shell command in the task environment. Returns stdout and stderr."""
        try:
            result = await environment.exec(command=command, timeout_sec=120)
            out = ""
            if result.stdout:
                out += result.stdout
            if result.stderr:
                out += f"\nSTDERR:\n{result.stderr}" if out else f"STDERR:\n{result.stderr}"
            return out or "(no output)"
        except Exception as exc:
            return f"ERROR: {exc}"

    return [run_shell]


def create_agent(environment: BaseEnvironment) -> Agent:
    return Agent(
        name="compression_skill_task_agent",
        instructions=SYSTEM_PROMPT,
        tools=create_tools(environment),
        model=MODEL,
    )


def create_run_config(logs_dir: Path) -> RunConfig:
    compressor_root = os.environ.get("COMPRESSOR_ROOT")
    mode = os.environ.get("COMPRESSOR_MODE") or ("direct" if compressor_root else "identity")
    benchmark = os.environ.get("COMPRESSOR_BENCHMARK", "unknown")
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / "compression_config.json").write_text(
        json.dumps(
            {
                "mode": mode,
                "benchmark": benchmark,
                "compressor_root": compressor_root,
                "contract": "compress(payload: dict) -> list[dict]",
            },
            indent=2,
        )
    )
    return RunConfig(
        call_model_input_filter=build_call_model_input_filter(
            mode=mode,
            benchmark=benchmark,
            compressor_root=compressor_root,
            logs_dir=logs_dir,
        )
    )


async def run_task(environment: BaseEnvironment, instruction: str, logs_dir: Path) -> tuple[object, int]:
    configure_openai()
    agent = create_agent(environment)
    t0 = time.time()
    result = await Runner.run(
        agent,
        input=instruction,
        max_turns=MAX_TURNS,
        run_config=create_run_config(logs_dir),
    )
    duration_ms = int((time.time() - t0) * 1000)
    return result, duration_ms


def to_atif(result: object, model: str, duration_ms: int = 0) -> dict:
    steps: list[dict] = []
    step_id = 0
    now = datetime.now(timezone.utc).isoformat()

    def _step(source: str, message: str, **extra: object) -> dict:
        nonlocal step_id
        step_id += 1
        step = {"step_id": step_id, "timestamp": now, "source": source, "message": message}
        step.update({key: value for key, value in extra.items() if value is not None})
        return step

    pending_tool_call = None
    for item in getattr(result, "new_items", []):
        if isinstance(item, MessageOutputItem):
            text = ItemHelpers.text_message_output(item)
            if text:
                steps.append(_step("agent", text, model_name=model))
        elif isinstance(item, ReasoningItem):
            summaries = getattr(item.raw_item, "summary", None)
            reasoning = "\n".join(s.text for s in summaries if hasattr(s, "text")) if summaries else None
            if reasoning:
                steps.append(_step("agent", "(thinking)", reasoning_content=reasoning, model_name=model))
        elif isinstance(item, ToolCallItem):
            raw = item.raw_item
            if hasattr(raw, "name"):
                pending_tool_call = raw
        elif isinstance(item, ToolCallOutputItem) and pending_tool_call:
            arguments = (
                json.loads(pending_tool_call.arguments)
                if isinstance(pending_tool_call.arguments, str)
                else pending_tool_call.arguments
            )
            output_str = str(item.output) if item.output else ""
            steps.append(
                _step(
                    "agent",
                    f"Tool: {pending_tool_call.name}",
                    tool_calls=[
                        {
                            "tool_call_id": pending_tool_call.call_id,
                            "function_name": pending_tool_call.name,
                            "arguments": arguments,
                        }
                    ],
                    observation={"results": [{"source_call_id": pending_tool_call.call_id, "content": output_str}]},
                )
            )
            pending_tool_call = None

    if not steps:
        steps.append(_step("user", "(empty)"))

    usage = Usage()
    for response in getattr(result, "raw_responses", []):
        usage.add(response.usage)

    return {
        "schema_version": "ATIF-v1.6",
        "session_id": getattr(result, "last_response_id", None) or "unknown",
        "agent": {"name": "compression_skill_task_agent", "version": "0.1.0", "model_name": model},
        "steps": steps,
        "final_metrics": {
            "total_prompt_tokens": usage.input_tokens,
            "total_completion_tokens": usage.output_tokens,
            "total_cached_tokens": getattr(usage.input_tokens_details, "cached_tokens", 0) or 0,
            "total_cost_usd": None,
            "total_steps": len(steps),
            "extra": {"duration_ms": duration_ms, "num_turns": len(getattr(result, "raw_responses", []))},
        },
    }


class AutoAgent(BaseAgent):
    SUPPORTS_ATIF = True

    def __init__(self, *args, extra_env: dict[str, str] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._extra_env = dict(extra_env) if extra_env else {}

    @staticmethod
    def name() -> str:
        return "compression-skill-autoagent"

    def version(self) -> str | None:
        return "0.1.0"

    async def setup(self, environment: BaseEnvironment) -> None:
        pass

    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await environment.exec(command="mkdir -p /task")
        instr_file = self.logs_dir / "instruction.md"
        instr_file.write_text(instruction)
        await environment.upload_file(source_path=instr_file, target_path="/task/instruction.md")

        result, duration_ms = await run_task(environment, instruction, self.logs_dir)

        atif = to_atif(result, model=MODEL, duration_ms=duration_ms)
        traj_path = self.logs_dir / "trajectory.json"
        traj_path.write_text(json.dumps(atif, indent=2))

        final_metrics = atif.get("final_metrics", {})
        context.n_input_tokens = final_metrics.get("total_prompt_tokens", 0)
        context.n_output_tokens = final_metrics.get("total_completion_tokens", 0)
        context.n_cache_tokens = final_metrics.get("total_cached_tokens", 0)

        print(
            f"turns={len(getattr(result, 'raw_responses', []))} duration_ms={duration_ms} "
            f"input={context.n_input_tokens} output={context.n_output_tokens}"
        )


__all__ = ["AutoAgent", "build_call_model_input_filter", "load_compressor"]
