---
name: spreadsheetbench-compressor-generator
description: "Load when generating a benchmark context compressor from an evolving minimal seed skill."
---

# Minimal Compressor Generator Seed

## Mission

Generate one Python module with:

```python
def compress(payload: dict) -> dict:
    ...
```

The input `payload` contains `instructions`, `input_items`, `token_budget`,
`model`, `benchmark`, `generator_skill_root`, and `call_index`.

Return a dict with `compressed_input_items`, `kept_item_ids`,
`dropped_item_ids`, `summary_items`, `rationale`, and `risk_level`.

The initial compressor may be deliberately simple. Returning the full `input_items`
unchanged is a valid starting point.

## Evolution Space

This skill intentionally does not prescribe a compression algorithm. Future
meta-agent iterations may rewrite it, add package files, remove package files,
and discover benchmark-specific compression strategies from experiment results.
