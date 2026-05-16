"""Harbor agent harness with benchmark-specific context compression hooks."""

from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from context_compression import build_call_model_input_filter, compile_skill_package
from context_compression.trace import TraceWriter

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


# ============================================================================
# EDITABLE FOR NORMAL DEVELOPMENT, FIXED DURING BENCHMARK-SPECIFIC SKILL RUNS
# ============================================================================

SYSTEM_PROMPT = """You are a benchmark task agent. Solve the task, use tools when useful, and write the required output artifact exactly where the instruction asks.

The conversation history may be filtered by a benchmark-specific context compressor. Treat summaries as lossy context. Prefer exact current instructions, file paths, verifier feedback, and recent tool results over older summaries.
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
    mode = os.environ.get("COMPRESSOR_MODE", "identity")
    skill_root = os.environ.get("COMPRESSOR_SKILL_ROOT")
    benchmark = os.environ.get("COMPRESSOR_BENCHMARK", "unknown")
    token_budget = int(os.environ.get("COMPRESSOR_TOKEN_BUDGET", "12000"))
    generated_path = os.environ.get("COMPRESSOR_GENERATED_PATH")
    compressor_impl = os.environ.get("COMPRESSOR_IMPL") or ("generated" if generated_path else "keyword")
    generated_timeout_sec = float(os.environ.get("COMPRESSOR_GENERATED_TIMEOUT_SEC", "5"))
    trace_writer = TraceWriter(logs_dir)
    policy = None
    if mode == "skill" and skill_root:
        policy = compile_skill_package(skill_root, benchmark_name=benchmark, token_budget=token_budget)
        policy.save(logs_dir / "compiled_policy.json")
    if generated_path and Path(generated_path).exists():
        generated_source = Path(generated_path)
        shutil.copy2(generated_source, logs_dir / "generated_compressor.py")
        generated_manifest = generated_source.with_name("compressor_manifest.json")
        if generated_manifest.exists():
            shutil.copy2(generated_manifest, logs_dir / "compressor_manifest.json")
    trace_writer.write_extra(
        "compression_config.json",
        {
            "mode": mode,
            "skill_root": skill_root,
            "benchmark": benchmark,
            "compressor_impl": compressor_impl,
            "generated_path": generated_path,
            "token_budget": token_budget,
        },
    )
    return RunConfig(
        call_model_input_filter=build_call_model_input_filter(
            policy,
            mode=mode,
            model=MODEL,
            trace_writer=trace_writer,
            compressor_impl=compressor_impl,
            generated_path=generated_path,
            benchmark=benchmark,
            skill_root=skill_root,
            generated_timeout_sec=generated_timeout_sec,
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


# ============================================================================
# FIXED ADAPTER BOUNDARY: Harbor integration and trajectory serialization.
# ============================================================================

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

        ledger_path = self.logs_dir / "token_ledger.json"
        if ledger_path.exists():
            try:
                context.extra = {**getattr(context, "extra", {}), "compression": json.loads(ledger_path.read_text())}
            except Exception:
                pass

        print(
            f"turns={len(getattr(result, 'raw_responses', []))} duration_ms={duration_ms} "
            f"input={context.n_input_tokens} output={context.n_output_tokens}"
        )


__all__ = ["AutoAgent"]
