from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


class SkillFile(BaseModel):
    path: str
    kind: Literal["skill", "reference", "script", "asset", "agent_metadata"]
    text: str | None = None


class SkillPackage(BaseModel):
    name: str
    description: str
    root: str
    skill_md: str
    files: list[SkillFile] = Field(default_factory=list)


class SkillCompilerInput(BaseModel):
    benchmark_name: str
    skill_package: SkillPackage
    benchmark_profile: dict[str, Any] = Field(default_factory=dict)
    token_budget: int = 12000
    task_examples_digest: str = ""


class CompiledCompressionPolicy(BaseModel):
    benchmark_name: str
    skill_name: str
    description: str
    pin_keywords: list[str] = Field(default_factory=list)
    drop_keywords: list[str] = Field(default_factory=list)
    summary_keywords: list[str] = Field(default_factory=list)
    keep_recent_items: int = 6
    max_summary_chars: int = 4000
    token_budget: int = 12000
    source_files: list[str] = Field(default_factory=list)
    compiled_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2))


class CompressionDecision(BaseModel):
    call_index: int
    mode: Literal["identity", "skill"]
    original_tokens: int
    compressed_tokens: int
    compressor_tokens: int = 0
    compressor_runtime_ms: int = 0
    compressor_impl: str = ""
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
