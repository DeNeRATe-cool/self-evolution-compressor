from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .contracts import CompiledCompressionPolicy, SkillCompilerInput, SkillPackage
from .skill_loader import load_skill_package

DEFAULT_PIN_KEYWORDS = [
    "must",
    "required",
    "answer",
    "output",
    "save",
    "error",
    "failed",
    "verifier",
    "file",
    "path",
    "sheet",
    "range",
    "evidence",
    "supporting",
]

DEFAULT_DROP_KEYWORDS = [
    "stdout",
    "stderr",
    "cache",
    "progress",
    "download",
    "irrelevant",
    "unrelated",
    "duplicate",
]

DEFAULT_SUMMARY_KEYWORDS = [
    "summarize",
    "compress",
    "truncate",
    "large",
    "table",
    "candidate",
    "workbook",
    "log",
]


def _extract_keywords(text: str, seeds: list[str], limit: int) -> list[str]:
    tokens = [
        token.lower()
        for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text)
        if len(token) <= 32
    ]
    counts = Counter(tokens)
    selected = list(dict.fromkeys(seeds))
    for word, _ in counts.most_common():
        if word not in selected and word not in {"the", "and", "with", "that", "this", "when"}:
            selected.append(word)
        if len(selected) >= limit:
            break
    return selected[:limit]


def compile_skill_package(
    skill_root: str | Path,
    benchmark_name: str,
    token_budget: int = 12000,
    benchmark_profile: dict | None = None,
    task_examples_digest: str = "",
) -> CompiledCompressionPolicy:
    package: SkillPackage = load_skill_package(skill_root)
    compiler_input = SkillCompilerInput(
        benchmark_name=benchmark_name,
        skill_package=package,
        benchmark_profile=benchmark_profile or {},
        token_budget=token_budget,
        task_examples_digest=task_examples_digest,
    )
    combined = "\n\n".join(f.text or "" for f in compiler_input.skill_package.files)
    source_files = [f.path for f in compiler_input.skill_package.files]
    return CompiledCompressionPolicy(
        benchmark_name=benchmark_name,
        skill_name=package.name,
        description=package.description,
        pin_keywords=_extract_keywords(combined, DEFAULT_PIN_KEYWORDS, 48),
        drop_keywords=_extract_keywords(combined, DEFAULT_DROP_KEYWORDS, 32),
        summary_keywords=_extract_keywords(combined, DEFAULT_SUMMARY_KEYWORDS, 32),
        keep_recent_items=int(compiler_input.benchmark_profile.get("keep_recent_items", 6)),
        max_summary_chars=int(compiler_input.benchmark_profile.get("max_summary_chars", 4000)),
        token_budget=token_budget,
        source_files=source_files,
    )

