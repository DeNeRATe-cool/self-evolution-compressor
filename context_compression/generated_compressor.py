from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from pathlib import Path
from types import ModuleType
from typing import Any

from .token_counter import estimate_tokens

REQUIRED_OUTPUT_KEYS = {
    "compressed_input_items",
    "kept_item_ids",
    "dropped_item_ids",
    "summary_items",
    "rationale",
    "risk_level",
}

ALLOWED_IMPORT_ROOTS = {
    "__future__",
    "collections",
    "dataclasses",
    "difflib",
    "functools",
    "itertools",
    "json",
    "math",
    "re",
    "statistics",
    "string",
    "typing",
}

FORBIDDEN_NAMES = {
    "__import__",
    "compile",
    "eval",
    "exec",
    "globals",
    "locals",
    "open",
    "input",
}

FORBIDDEN_ATTRS = {
    "system",
    "popen",
    "spawn",
    "fork",
    "execv",
    "execve",
    "remove",
    "unlink",
    "rmdir",
    "rename",
    "replace",
    "chmod",
    "chown",
}


class GeneratedCompressorError(RuntimeError):
    pass


def skill_hash(skill_root: str | Path) -> str:
    root = Path(skill_root)
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def generated_compressor_dir(benchmark: str, skill_root: str | Path, base_dir: str | Path = ".generated/compressors") -> Path:
    return Path(base_dir) / benchmark / skill_hash(skill_root)


def latest_compressor_link(benchmark: str, base_dir: str | Path = ".generated/compressors") -> Path:
    return Path(base_dir) / benchmark / "latest"


def validate_generated_source(path: str | Path) -> None:
    path = Path(path)
    if not path.exists():
        raise GeneratedCompressorError(f"Missing generated compressor: {path}")
    tree = ast.parse(path.read_text(), filename=str(path))
    has_compress = False
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for name in names:
                root = name.split(".", 1)[0]
                if root not in ALLOWED_IMPORT_ROOTS:
                    raise GeneratedCompressorError(f"Forbidden import in generated compressor: {name}")
        elif isinstance(node, ast.FunctionDef) and node.name == "compress":
            has_compress = True
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_NAMES:
                raise GeneratedCompressorError(f"Forbidden call in generated compressor: {node.func.id}")
            if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_ATTRS:
                raise GeneratedCompressorError(f"Forbidden attribute call in generated compressor: {node.func.attr}")
        elif isinstance(node, ast.Name) and node.id in {"subprocess", "socket", "requests", "urllib", "httpx", "openai", "os", "sys"}:
            raise GeneratedCompressorError(f"Forbidden name in generated compressor: {node.id}")
    if not has_compress:
        raise GeneratedCompressorError("Generated compressor must define compress(payload: dict) -> dict")


def load_generated_module(path: str | Path) -> ModuleType:
    path = Path(path)
    validate_generated_source(path)
    module_name = f"_generated_context_compressor_{hashlib.sha1(str(path).encode()).hexdigest()}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise GeneratedCompressorError(f"Could not load generated compressor: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "compress", None)):
        raise GeneratedCompressorError("Generated compressor compress attribute is not callable")
    return module


def _text_of(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


def _protected_needles(instructions: str | None, input_items: list[Any]) -> list[str]:
    needles: list[str] = []
    if instructions:
        needles.append(instructions[:160])
    if input_items:
        needles.append(_protected_item_text(input_items[0])[:160])
        needles.append(_protected_item_text(input_items[-1])[:160])
    for item in reversed(input_items):
        text = _text_of(item)
        lower = text.lower()
        if "verifier" in lower or "error" in lower or "failed" in lower:
            needles.append(text[:160])
            break
    return [needle for needle in needles if needle.strip()]


def _protected_item_text(item: Any) -> str:
    if isinstance(item, dict):
        for key in ("content", "output", "text"):
            value = item.get(key)
            if value:
                return _text_of(value)
    return _text_of(item)


def validate_compressor_output(result: Any, payload: dict[str, Any], *, allow_identity: bool = False) -> dict[str, Any]:
    if not isinstance(result, dict):
        raise GeneratedCompressorError("compress() must return a JSON-like object")
    missing = REQUIRED_OUTPUT_KEYS - set(result)
    if missing:
        raise GeneratedCompressorError(f"compress() output missing keys: {sorted(missing)}")
    compressed_items = result.get("compressed_input_items")
    if not isinstance(compressed_items, list) or not compressed_items:
        raise GeneratedCompressorError("compressed_input_items must be a non-empty list")
    for key in ("kept_item_ids", "dropped_item_ids", "summary_items"):
        if not isinstance(result.get(key), list):
            raise GeneratedCompressorError(f"{key} must be a list")
    if not isinstance(result.get("rationale"), str):
        raise GeneratedCompressorError("rationale must be a string")
    if result.get("risk_level") not in {"low", "medium", "high"}:
        raise GeneratedCompressorError("risk_level must be low, medium, or high")

    original_items = list(payload.get("input_items") or [])
    original_tokens = estimate_tokens(
        {"instructions": payload.get("instructions"), "input": original_items},
        model=str(payload.get("model") or "gpt-5"),
    )
    compressed_tokens = estimate_tokens(
        {"instructions": payload.get("instructions"), "input": compressed_items},
        model=str(payload.get("model") or "gpt-5"),
    )
    if compressed_tokens >= original_tokens and not allow_identity:
        raise GeneratedCompressorError("generated compressor did not reduce input tokens")
    if compressed_tokens >= original_tokens and compressed_items != original_items:
        raise GeneratedCompressorError("identity output is allowed only when all input items are returned unchanged")

    compressed_text = _text_of(compressed_items)
    for needle in _protected_needles(payload.get("instructions"), original_items):
        if needle not in compressed_text and needle not in str(payload.get("instructions") or ""):
            raise GeneratedCompressorError("generated compressor dropped protected current context")
    return result


def call_generated_compressor(
    path: str | Path,
    payload: dict[str, Any],
    timeout_sec: float = 5.0,
    *,
    allow_identity: bool = False,
) -> tuple[dict[str, Any], int]:
    module = load_generated_module(path)
    started = time.perf_counter()
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(module.compress, payload)
    try:
        raw = future.result(timeout=timeout_sec)
    except FutureTimeoutError as exc:
        executor.shutdown(wait=False, cancel_futures=True)
        raise GeneratedCompressorError(f"generated compressor timed out after {timeout_sec}s") from exc
    finally:
        if future.done():
            executor.shutdown(wait=False, cancel_futures=True)
    runtime_ms = int((time.perf_counter() - started) * 1000)
    return validate_compressor_output(raw, payload, allow_identity=allow_identity), runtime_ms
