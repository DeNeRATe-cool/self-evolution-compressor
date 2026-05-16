from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SkillFile(BaseModel):
    path: str
    kind: Literal["skill", "reference", "asset", "agent_metadata"]
    text: str | None = None


class SkillPackage(BaseModel):
    name: str
    description: str
    root: str
    skill_md: str
    files: list[SkillFile] = Field(default_factory=list)


class CompressionDecision(BaseModel):
    call_index: int
    mode: Literal["identity", "generated"]
    original_tokens: int
    compressed_tokens: int
    compressor_tokens: int = 0
    compressor_runtime_ms: int = 0
    kept_item_ids: list[str] = Field(default_factory=list)
    dropped_item_ids: list[str] = Field(default_factory=list)
    summary_items: list[dict[str, Any]] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"
    fallback_used: bool = False
    rationale: str = ""


class TokenLedger(BaseModel):
    calls: int = 0
    original_input_tokens: int = 0
    compressed_input_tokens: int = 0
    compressor_tokens: int = 0
    compressor_runtime_ms: int = 0
    fallback_calls: int = 0

    @property
    def fallback_rate(self) -> float:
        return 0.0 if self.calls == 0 else self.fallback_calls / self.calls

    def record(self, decision: CompressionDecision) -> None:
        self.calls += 1
        self.original_input_tokens += decision.original_tokens
        self.compressed_input_tokens += decision.compressed_tokens
        self.compressor_tokens += decision.compressor_tokens
        self.compressor_runtime_ms += decision.compressor_runtime_ms
        if decision.fallback_used:
            self.fallback_calls += 1

    def as_metrics(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "original_input_tokens": self.original_input_tokens,
            "compressed_input_tokens": self.compressed_input_tokens,
            "task_input_tokens": self.compressed_input_tokens,
            "compressor_tokens": self.compressor_tokens,
            "compressor_runtime_ms": self.compressor_runtime_ms,
            "fallback_calls": self.fallback_calls,
            "fallback_rate": self.fallback_rate,
            "saved_input_tokens": self.original_input_tokens - self.compressed_input_tokens,
        }
