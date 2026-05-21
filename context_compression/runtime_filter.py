from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .contracts import CompressionDecision
from .direct_compressor import DirectCompressorError, call_direct_compressor
from .token_counter import estimate_tokens
from .trace import TraceWriter


@dataclass
class RuntimeCompressionState:
    mode: str
    model: str
    token_budget: int
    benchmark: str
    compressor_root: str | None
    trace_writer: TraceWriter | None = None
    compressor_timeout_sec: float = 5.0
    call_index: int = 0


def _item_id(index: int, item: Any) -> str:
    if isinstance(item, dict):
        for key in ("id", "call_id", "tool_call_id"):
            if item.get(key):
                return str(item[key])
        role = item.get("role") or item.get("type") or "item"
        return f"{index}:{role}"
    return f"{index}:{type(item).__name__}"


def _direct_fallback_decision(
    input_items: list[Any],
    *,
    call_index: int,
    original_tokens: int,
    rationale: str,
) -> CompressionDecision:
    return CompressionDecision(
        call_index=call_index,
        mode="direct",
        original_tokens=original_tokens,
        compressed_tokens=original_tokens,
        kept_item_ids=[_item_id(i, item) for i, item in enumerate(input_items)],
        fallback_used=True,
        risk_level="medium",
        rationale=rationale,
    )


def _compress_direct_input(
    input_items: list[Any],
    *,
    instructions: str | None,
    compressor_root: str | None,
    benchmark: str,
    token_budget: int,
    model: str,
    call_index: int,
    timeout_sec: float,
) -> tuple[list[Any], CompressionDecision]:
    original_tokens = estimate_tokens({"instructions": instructions, "input": input_items}, model=model)
    if not compressor_root or not Path(compressor_root).exists():
        return input_items, _direct_fallback_decision(
            input_items,
            call_index=call_index,
            original_tokens=original_tokens,
            rationale="Fallback to identity because direct compressor package is missing.",
        )

    payload = {
        "instructions": instructions,
        "input_items": input_items,
        "token_budget": token_budget,
        "model": model,
        "benchmark": benchmark,
        "compressor_root": compressor_root,
        "call_index": call_index,
    }
    try:
        result, runtime_ms = call_direct_compressor(compressor_root, payload, timeout_sec=timeout_sec)
    except DirectCompressorError as exc:
        return input_items, _direct_fallback_decision(
            input_items,
            call_index=call_index,
            original_tokens=original_tokens,
            rationale=f"Fallback to identity because direct compressor failed: {exc}",
        )

    compressed_items = list(result["compressed_input_items"])
    compressed_tokens = estimate_tokens({"instructions": instructions, "input": compressed_items}, model=model)
    decision = CompressionDecision(
        call_index=call_index,
        mode="direct",
        original_tokens=original_tokens,
        compressed_tokens=compressed_tokens,
        compressor_runtime_ms=runtime_ms,
        kept_item_ids=[_item_id(i, item) for i, item in enumerate(compressed_items)],
        risk_level="low",
        rationale="Direct compressor applied.",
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
    mode: str = "direct",
    model: str = "gpt-5",
    token_budget: int = 12000,
    trace_writer: TraceWriter | None = None,
    benchmark: str = "unknown",
    compressor_root: str | None = None,
    compressor_timeout_sec: float = 5.0,
) -> Callable[[Any], Any]:
    state = RuntimeCompressionState(
        mode=mode,
        model=model,
        token_budget=token_budget,
        benchmark=benchmark,
        compressor_root=compressor_root,
        trace_writer=trace_writer,
        compressor_timeout_sec=compressor_timeout_sec,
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
                state.trace_writer.record(
                    decision,
                    instructions=instructions,
                    original_input_items=input_items,
                    compressed_input_items=input_items,
                )
            return _model_input_data(instructions, input_items)

        compressed_items, decision = _compress_direct_input(
            input_items,
            instructions=instructions,
            compressor_root=state.compressor_root,
            benchmark=state.benchmark,
            token_budget=state.token_budget,
            model=state.model,
            call_index=state.call_index,
            timeout_sec=state.compressor_timeout_sec,
        )
        decision.original_tokens = original_tokens
        decision.compressed_tokens = estimate_tokens(
            {"instructions": instructions, "input": compressed_items},
            model=state.model,
        )
        if state.trace_writer:
            state.trace_writer.record(
                decision,
                instructions=instructions,
                original_input_items=input_items,
                compressed_input_items=compressed_items,
            )
        return _model_input_data(instructions, compressed_items)

    return filter_fn
