from __future__ import annotations

import ast
import hashlib
import importlib.util
import sys
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from pathlib import Path
from types import ModuleType
from typing import Any

REQUIRED_OUTPUT_KEYS = {"compressed_input_items"}

ALLOWED_IMPORT_ROOTS = {
    "__future__",
    "base64",
    "bisect",
    "collections",
    "copy",
    "csv",
    "dataclasses",
    "datetime",
    "decimal",
    "difflib",
    "enum",
    "functools",
    "heapq",
    "html",
    "io",
    "itertools",
    "json",
    "math",
    "operator",
    "re",
    "statistics",
    "string",
    "textwrap",
    "time",
    "typing",
    "unicodedata",
    "zipfile",
    "numpy",
    "openpyxl",
    "pandas",
    "pydantic",
    "tiktoken",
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
    "chmod",
    "chown",
    "execv",
    "execve",
    "fork",
    "popen",
    "rmdir",
    "save",
    "spawn",
    "system",
    "truncate",
    "unlink",
    "write",
    "write_bytes",
    "write_text",
    "writelines",
}

FORBIDDEN_MODULE_NAMES = {
    "builtins",
    "importlib",
    "marshal",
    "openai",
    "os",
    "pickle",
    "requests",
    "shutil",
    "socket",
    "subprocess",
    "sys",
    "urllib",
    "httpx",
}


class DirectCompressorError(RuntimeError):
    pass


def compressor_entrypoint(compressor_root: str | Path) -> Path:
    return Path(compressor_root) / "compressor.py"


def compressor_package_hash(compressor_root: str | Path) -> str:
    root = Path(compressor_root)
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def _python_files(compressor_root: Path) -> list[Path]:
    return [
        path
        for path in sorted(compressor_root.rglob("*.py"))
        if path.is_file() and "__pycache__" not in path.parts
    ]


def _local_import_roots(compressor_root: Path) -> set[str]:
    roots = {path.stem for path in compressor_root.glob("*.py") if path.is_file()}
    roots.update(path.name for path in compressor_root.iterdir() if (path / "__init__.py").is_file())
    return roots


def _import_roots(node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name.split(".", 1)[0] for alias in node.names]
    if node.module:
        return [node.module.split(".", 1)[0]]
    return [alias.name.split(".", 1)[0] for alias in node.names]


def validate_compressor_source(path: str | Path, *, local_import_roots: set[str] | None = None) -> None:
    path = Path(path)
    if not path.exists():
        raise DirectCompressorError(f"Missing compressor source: {path}")
    local_import_roots = local_import_roots or set()
    tree = ast.parse(path.read_text(), filename=str(path))
    has_compress = False
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for root in _import_roots(node):
                if root not in ALLOWED_IMPORT_ROOTS and root not in local_import_roots:
                    raise DirectCompressorError(f"Forbidden import in compressor package: {root}")
        elif isinstance(node, ast.FunctionDef) and node.name == "compress" and path.name == "compressor.py":
            has_compress = True
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_NAMES:
                raise DirectCompressorError(f"Forbidden call in compressor package: {node.func.id}")
            if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_ATTRS:
                raise DirectCompressorError(f"Forbidden attribute call in compressor package: {node.func.attr}")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_MODULE_NAMES:
            raise DirectCompressorError(f"Forbidden name in compressor package: {node.id}")
    if path.name == "compressor.py" and not has_compress:
        raise DirectCompressorError("compressor.py must define compress(payload: dict) -> dict")


def validate_compressor_package(compressor_root: str | Path) -> Path:
    root = Path(compressor_root)
    if not root.is_dir():
        raise DirectCompressorError(f"Missing compressor package directory: {root}")
    entrypoint = compressor_entrypoint(root)
    if not entrypoint.exists():
        raise DirectCompressorError(f"Missing compressor entrypoint: {entrypoint}")
    local_roots = _local_import_roots(root)
    for path in _python_files(root):
        validate_compressor_source(path, local_import_roots=local_roots)
    return entrypoint


def load_direct_compressor_module(compressor_root: str | Path) -> ModuleType:
    root = Path(compressor_root).resolve()
    entrypoint = validate_compressor_package(root)
    module_name = f"_direct_context_compressor_{hashlib.sha1(str(root).encode()).hexdigest()}"
    local_roots = _local_import_roots(root)
    previous_modules = {name: sys.modules.get(name) for name in local_roots}
    for name in local_roots:
        sys.modules.pop(name, None)
    sys.path.insert(0, str(root))
    try:
        spec = importlib.util.spec_from_file_location(module_name, entrypoint)
        if spec is None or spec.loader is None:
            raise DirectCompressorError(f"Could not load compressor package: {root}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        try:
            sys.path.remove(str(root))
        except ValueError:
            pass
        for name, previous in previous_modules.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous
    if not callable(getattr(module, "compress", None)):
        raise DirectCompressorError("compressor.py compress attribute is not callable")
    return module


def validate_compressor_output(result: Any, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(result, dict):
        raise DirectCompressorError("compress() must return a JSON-like object")
    keys = set(result)
    missing = REQUIRED_OUTPUT_KEYS - keys
    if missing:
        raise DirectCompressorError(f"compress() output missing keys: {sorted(missing)}")
    unexpected = keys - REQUIRED_OUTPUT_KEYS
    if unexpected:
        raise DirectCompressorError(f"compress() output has unexpected keys: {sorted(unexpected)}")
    compressed_items = result.get("compressed_input_items")
    if not isinstance(compressed_items, list):
        raise DirectCompressorError("compressed_input_items must be a list")
    input_items = payload.get("input_items") or []
    if input_items and not compressed_items:
        raise DirectCompressorError("compressed_input_items must be a non-empty list for non-empty input")
    return result


def call_direct_compressor(
    compressor_root: str | Path,
    payload: dict[str, Any],
    timeout_sec: float = 5.0,
) -> tuple[dict[str, Any], int]:
    module = load_direct_compressor_module(compressor_root)
    started = time.perf_counter()
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(module.compress, payload)
    try:
        raw = future.result(timeout=timeout_sec)
    except FutureTimeoutError as exc:
        executor.shutdown(wait=False, cancel_futures=True)
        raise DirectCompressorError(f"direct compressor timed out after {timeout_sec}s") from exc
    finally:
        if future.done():
            executor.shutdown(wait=False, cancel_futures=True)
    runtime_ms = int((time.perf_counter() - started) * 1000)
    return validate_compressor_output(raw, payload), runtime_ms
