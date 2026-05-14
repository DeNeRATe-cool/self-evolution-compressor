from __future__ import annotations

import json
from typing import Any

try:
    import tiktoken
except Exception:  # pragma: no cover - exercised when tiktoken is unavailable
    tiktoken = None


def estimate_tokens(value: Any, model: str = "gpt-5") -> int:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if not text:
        return 0
    if tiktoken is None:
        return max(1, len(text) // 4)
    try:
        enc = tiktoken.encoding_for_model(model)
    except Exception:
        enc = tiktoken.get_encoding("cl100k_base")
    return len(enc.encode(text))

