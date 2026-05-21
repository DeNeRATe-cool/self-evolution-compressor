from __future__ import annotations


def compress(payload: dict) -> dict:
    input_items = list(payload.get("input_items") or [])
    return {"compressed_input_items": input_items}
