# Compressor Design Guidance

The generated compressor receives a payload with `instructions`, `input_items`, `token_budget`, `model`, `benchmark`, `generator_skill_root`, and `call_index`.

Implementation guidance:

- Treat `input_items` as the authoritative history list; preserve order for kept items.
- Preserve the first 160 characters of the first and last input item's `content`, `output`, or `text` value as contiguous substrings when compressing those protected items. Do not count role/type/name metadata toward this prefix.
- Build query terms from current instructions and the most recent history items.
- Mark items as protected when they contain task instructions, output paths, verifier feedback, recent tool results, traceback/error text, or final answer requirements.
- Score candidate evidence with query-term overlap, bracketed titles, entity-like spans, relation verbs, comparison terms, and verifier/error markers.
- For very long items, split into sentences or lines and keep the highest-scoring units plus any title marker or protected prefix.
- Return a concise `rationale` string and a conservative `risk_level`; use `medium` or `high` when dropping relevant-looking items.

Generated code should be deterministic, bounded, and pure Python using only the allowed standard-library imports.
