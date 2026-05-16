from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .contracts import CompressionDecision
from .generated_compressor import GeneratedCompressorError, call_generated_compressor
from .token_counter import estimate_tokens
from .trace import TraceWriter


@dataclass
class RuntimeCompressionState:
    mode: str
    model: str
    token_budget: int
    benchmark: str
    generator_skill_root: str | None
    trace_writer: TraceWriter | None = None
    generated_path: str | None = None
    generated_timeout_sec: float = 5.0
    allow_identity_compressor: bool = False
    call_index: int = 0


def _item_id(index: int, item: Any) -> str:
    if isinstance(item, dict):
        for key in ("id", "call_id", "tool_call_id"):
            if item.get(key):
                return str(item[key])
        role = item.get("role") or item.get("type") or "item"
        return f"{index}:{role}"
    return f"{index}:{type(item).__name__}"


def _generated_fallback_decision(
    input_items: list[Any],
    *,
    call_index: int,
    original_tokens: int,
    rationale: str,
) -> CompressionDecision:
    return CompressionDecision(
        call_index=call_index,
        mode="generated",
        original_tokens=original_tokens,
        compressed_tokens=original_tokens,
        kept_item_ids=[_item_id(i, item) for i, item in enumerate(input_items)],
        fallback_used=True,
        risk_level="medium",
        rationale=rationale,
    )


def _compress_generated_input(
    input_items: list[Any],
    *,
    instructions: str | None,
    generated_path: str | None,
    benchmark: str,
    generator_skill_root: str | None,
    token_budget: int,
    model: str,
    call_index: int,
    timeout_sec: float,
    allow_identity: bool,
) -> tuple[list[Any], CompressionDecision]:
    original_tokens = estimate_tokens({"instructions": instructions, "input": input_items}, model=model)
    if original_tokens <= token_budget:
        return input_items, CompressionDecision(
            call_index=call_index,
            mode="generated",
            original_tokens=original_tokens,
            compressed_tokens=original_tokens,
            kept_item_ids=[_item_id(i, item) for i, item in enumerate(input_items)],
            rationale="Input is already within generated compressor budget; no compression applied.",
        )
    if not generated_path or not Path(generated_path).exists():
        return input_items, _generated_fallback_decision(
            input_items,
            call_index=call_index,
            original_tokens=original_tokens,
            rationale="Fallback to identity because generated compressor path is missing.",
        )

    payload = {
        "instructions": instructions,
        "input_items": input_items,
        "token_budget": token_budget,
        "model": model,
        "benchmark": benchmark,
        "generator_skill_root": generator_skill_root,
        "call_index": call_index,
    }
    try:
        result, runtime_ms = call_generated_compressor(generated_path, payload, timeout_sec=timeout_sec, allow_identity=allow_identity)
    except GeneratedCompressorError as exc:
        return input_items, _generated_fallback_decision(
            input_items,
            call_index=call_index,
            original_tokens=original_tokens,
            rationale=f"Fallback to identity because generated compressor failed: {exc}",
        )

    compressed_items = list(result["compressed_input_items"])
    compressed_tokens = estimate_tokens({"instructions": instructions, "input": compressed_items}, model=model)
    decision = CompressionDecision(
        call_index=call_index,
        mode="generated",
        original_tokens=original_tokens,
        compressed_tokens=compressed_tokens,
        compressor_runtime_ms=runtime_ms,
        kept_item_ids=[str(x) for x in result.get("kept_item_ids", [])],
        dropped_item_ids=[str(x) for x in result.get("dropped_item_ids", [])],
        summary_items=list(result.get("summary_items", [])),
        risk_level=result.get("risk_level", "medium"),
        rationale=result.get("rationale", "Generated compressor applied."),
    )
    return compressed_items, decision


def _model_input_data(instructions: str | None, input_items: list[Any]) -> Any:
    try:
        from agents.run_config import ModelInputData

        return ModelInputData(input=input_items, instructions=instructions)
    except Exception:
        return {"instructions": instructions, "input": input_items}


def build_call_model_input_filter(
    *,
    mode: str = "generated",
    model: str = "gpt-5",
    token_budget: int = 12000,
    trace_writer: TraceWriter | None = None,
    generated_path: str | None = None,
    benchmark: str = "unknown",
    generator_skill_root: str | None = None,
    generated_timeout_sec: float = 5.0,
    allow_identity_compressor: bool = False,
) -> Callable[[Any], Any]:
    state = RuntimeCompressionState(
        mode=mode,
        model=model,
        token_budget=token_budget,
        benchmark=benchmark,
        generator_skill_root=generator_skill_root,
        trace_writer=trace_writer,
        generated_path=generated_path,
        generated_timeout_sec=generated_timeout_sec,
        allow_identity_compressor=allow_identity_compressor,
    )

    async def filter_fn(data: Any) -> Any:
        state.call_index += 1
        model_data = getattr(data, "model_data", data)
        instructions = getattr(model_data, "instructions", None)
        input_items = list(getattr(model_data, "input", []) or [])
        original_tokens = estimate_tokens({"instructions": instructions, "input": input_items}, model=state.model)

        if state.mode == "identity":
            decision = CompressionDecision(
                call_index=state.call_index,
                mode="identity",
                original_tokens=original_tokens,
                compressed_tokens=original_tokens,
                kept_item_ids=[_item_id(i, item) for i, item in enumerate(input_items)],
                rationale="Identity compressor mode.",
            )
            if state.trace_writer:
                state.trace_writer.record(decision)
            return _model_input_data(instructions, input_items)

        compressed_items, decision = _compress_generated_input(
            input_items,
            instructions=instructions,
            generated_path=state.generated_path,
            benchmark=state.benchmark,
            generator_skill_root=state.generator_skill_root,
            token_budget=state.token_budget,
            model=state.model,
            call_index=state.call_index,
            timeout_sec=state.generated_timeout_sec,
            allow_identity=state.allow_identity_compressor,
        )
        decision.original_tokens = original_tokens
        decision.compressed_tokens = estimate_tokens(
            {"instructions": instructions, "input": compressed_items},
            model=state.model,
        )
        if state.trace_writer:
            state.trace_writer.record(decision)
        return _model_input_data(instructions, compressed_items)

    return filter_fn
