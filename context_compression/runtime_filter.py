from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .contracts import CompiledCompressionPolicy, CompressionDecision
from .generated_compressor import GeneratedCompressorError, call_generated_compressor
from .token_counter import estimate_tokens
from .trace import TraceWriter


@dataclass
class RuntimeCompressionState:
    policy: CompiledCompressionPolicy | None
    mode: str
    model: str
    trace_writer: TraceWriter | None = None
    compressor_impl: str = "keyword"
    generated_path: str | None = None
    generated_timeout_sec: float = 5.0
    call_index: int = 0


def _as_text(item: Any) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return json.dumps(item, ensure_ascii=False, default=str)
    return str(item)


def _item_id(index: int, item: Any) -> str:
    if isinstance(item, dict):
        for key in ("id", "call_id", "tool_call_id"):
            if item.get(key):
                return str(item[key])
        role = item.get("role") or item.get("type") or "item"
        return f"{index}:{role}"
    return f"{index}:{type(item).__name__}"


def _make_summary_item(items: list[Any], policy: CompiledCompressionPolicy) -> dict[str, Any]:
    chunks: list[str] = []
    budget = max(500, policy.max_summary_chars)
    for item in items:
        text = _as_text(item).strip()
        if not text:
            continue
        chunks.append(text[:500])
        if sum(len(chunk) for chunk in chunks) >= budget:
            break
    return {
        "role": "user",
        "content": (
            "Compressed prior conversation. Retain this as lossy context only; "
            "newer exact messages and pinned evidence override it.\n\n"
            + "\n\n---\n\n".join(chunks)
        )[:budget],
    }


def _score_item(text: str, keywords: list[str]) -> int:
    lower = text.lower()
    return sum(1 for keyword in keywords if keyword.lower() in lower)


def _compress_input(
    input_items: list[Any],
    policy: CompiledCompressionPolicy,
    model: str,
    call_index: int,
) -> tuple[list[Any], CompressionDecision]:
    original_tokens = estimate_tokens(input_items, model=model)
    if len(input_items) <= policy.keep_recent_items + 2 or original_tokens <= policy.token_budget:
        decision = CompressionDecision(
            call_index=call_index,
            mode="skill",
            original_tokens=original_tokens,
            compressed_tokens=original_tokens,
            kept_item_ids=[_item_id(i, item) for i, item in enumerate(input_items)],
            rationale="Input is already within budget; no compression applied.",
        )
        return input_items, decision

    first = input_items[:1]
    recent = input_items[-policy.keep_recent_items :]
    middle = input_items[1 : -policy.keep_recent_items]
    kept_middle: list[tuple[int, Any]] = []
    dropped_middle: list[tuple[int, Any]] = []

    for offset, item in enumerate(middle, start=1):
        text = _as_text(item)
        pin_score = _score_item(text, policy.pin_keywords)
        drop_score = _score_item(text, policy.drop_keywords)
        if pin_score > drop_score and pin_score > 0:
            kept_middle.append((offset, item))
        else:
            dropped_middle.append((offset, item))

    summary_item = _make_summary_item([item for _, item in dropped_middle], policy) if dropped_middle else None
    compressed: list[Any] = []
    compressed.extend(first)
    if summary_item:
        compressed.append(summary_item)
    compressed.extend(item for _, item in kept_middle)
    compressed.extend(recent)

    compressed_tokens = estimate_tokens(compressed, model=model)
    fallback = False
    rationale = "Pinned first/current items, kept keyword-matched evidence, summarized older low-signal items."
    if not first or not recent or compressed_tokens >= original_tokens:
        compressed = input_items
        compressed_tokens = original_tokens
        fallback = True
        rationale = "Fallback to identity because compression did not reduce tokens or lacked protected items."

    decision = CompressionDecision(
        call_index=call_index,
        mode="skill",
        original_tokens=original_tokens,
        compressed_tokens=compressed_tokens,
        kept_item_ids=[_item_id(i, item) for i, item in enumerate(compressed)],
        dropped_item_ids=[_item_id(i, item) for i, item in dropped_middle],
        summary_items=[summary_item] if summary_item else [],
        risk_level="medium" if fallback else "low",
        fallback_used=fallback,
        rationale=rationale,
    )
    return compressed, decision


def _generated_fallback_decision(
    input_items: list[Any],
    *,
    call_index: int,
    original_tokens: int,
    rationale: str,
) -> CompressionDecision:
    return CompressionDecision(
        call_index=call_index,
        mode="skill",
        original_tokens=original_tokens,
        compressed_tokens=original_tokens,
        compressor_impl="generated",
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
    skill_root: str | None,
    token_budget: int,
    model: str,
    call_index: int,
    timeout_sec: float,
) -> tuple[list[Any], CompressionDecision]:
    original_tokens = estimate_tokens({"instructions": instructions, "input": input_items}, model=model)
    if original_tokens <= token_budget:
        return input_items, CompressionDecision(
            call_index=call_index,
            mode="skill",
            original_tokens=original_tokens,
            compressed_tokens=original_tokens,
            compressor_impl="generated",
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
        "skill_root": skill_root,
        "call_index": call_index,
    }
    try:
        result, runtime_ms = call_generated_compressor(generated_path, payload, timeout_sec=timeout_sec)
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
        mode="skill",
        original_tokens=original_tokens,
        compressed_tokens=compressed_tokens,
        compressor_impl="generated",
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
    policy: CompiledCompressionPolicy | None,
    *,
    mode: str = "skill",
    model: str = "gpt-5",
    trace_writer: TraceWriter | None = None,
    compressor_impl: str = "keyword",
    generated_path: str | None = None,
    benchmark: str = "unknown",
    skill_root: str | None = None,
    generated_timeout_sec: float = 5.0,
) -> Callable[[Any], Any]:
    state = RuntimeCompressionState(
        policy=policy,
        mode=mode,
        model=model,
        trace_writer=trace_writer,
        compressor_impl=compressor_impl,
        generated_path=generated_path,
        generated_timeout_sec=generated_timeout_sec,
    )

    async def filter_fn(data: Any) -> Any:
        state.call_index += 1
        model_data = getattr(data, "model_data", data)
        instructions = getattr(model_data, "instructions", None)
        input_items = list(getattr(model_data, "input", []) or [])
        original_tokens = estimate_tokens({"instructions": instructions, "input": input_items}, model=state.model)

        if state.mode == "identity" or state.policy is None:
            decision = CompressionDecision(
                call_index=state.call_index,
                mode="identity",
                original_tokens=original_tokens,
                compressed_tokens=original_tokens,
                compressor_impl="identity",
                kept_item_ids=[_item_id(i, item) for i, item in enumerate(input_items)],
                rationale="Identity compressor mode.",
            )
            if state.trace_writer:
                state.trace_writer.record(decision)
            return _model_input_data(instructions, input_items)

        if state.compressor_impl == "generated":
            token_budget = state.policy.token_budget if state.policy else 12000
            compressed_items, decision = _compress_generated_input(
                input_items,
                instructions=instructions,
                generated_path=state.generated_path,
                benchmark=benchmark,
                skill_root=skill_root,
                token_budget=token_budget,
                model=state.model,
                call_index=state.call_index,
                timeout_sec=state.generated_timeout_sec,
            )
        else:
            compressed_items, decision = _compress_input(input_items, state.policy, state.model, state.call_index)
            decision.compressor_impl = "keyword"
        decision.original_tokens = original_tokens
        decision.compressed_tokens = estimate_tokens(
            {"instructions": instructions, "input": compressed_items},
            model=state.model,
        )
        if state.trace_writer:
            state.trace_writer.record(decision)
        return _model_input_data(instructions, compressed_items)

    return filter_fn
