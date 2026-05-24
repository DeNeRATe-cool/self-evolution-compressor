from __future__ import annotations


def compress(payload: dict) -> list[dict]:
    input_items = list(payload.get("input_items") or [])
    return input_items
