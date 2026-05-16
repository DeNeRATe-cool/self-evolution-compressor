---
name: hotpotqa-compressor-generator
description: "Load when generating a HotpotQA context compressor that preserves multi-hop evidence, task instructions, output paths, verifier feedback, and recent tool results while reducing noisy agent history."
---

# HotpotQA Compressor Generator

## Mission

Generate a single safe Python module with `compress(payload: dict) -> dict`.
The generated module runs inside the fixed harness and must decide which task-agent history items to keep, compress inside, summarize, or drop.

## Generation Procedure

1. Preserve exact current instructions, current user request, final answer path, verifier feedback, and recent tool results.
2. Preserve the first 160 characters of the first and last input item's `content`, `output`, or `text` field as contiguous text so harness validation can prove current context survived.
3. Score history items for HotpotQA evidence value: question terms, title markers, bridge entities, relation words, dates, locations, aliases, and comparison targets.
4. Compress long relevant items inside the item by keeping title markers plus the strongest evidence sentences.
5. Summarize weakly relevant candidate passages instead of deleting them when they may still affect the answer.
6. Drop repeated logs, stale exploratory commands, duplicate dumps, and progress chatter after their useful facts have been preserved.

## Progressive Loading

- Read `references/hotpotqa-evidence.md` for what the generated compressor must protect.
- Read `references/compressor-design.md` for implementation rules and scoring guidance.
- Read `references/failure-modes.md` before changing retention or drop behavior.
- Use `assets/output_schema.json` as the exact generated compressor output contract.

## Hard Rules

- Generate runtime code only; do not generate code that reads files, imports this skill, calls LLMs, uses network, or shells out.
- Never hardcode task IDs, exact benchmark answers, verifier outputs, or sample-specific strings.
- Prefer a higher token count over dropping the current task, output path, verifier feedback, or a plausible two-hop evidence chain.
