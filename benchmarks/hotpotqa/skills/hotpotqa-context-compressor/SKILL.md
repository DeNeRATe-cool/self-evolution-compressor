---
name: hotpotqa-context-compressor
description: "Load when compressing HotpotQA multi-hop QA agent history to preserve question constraints, entity chains, supporting evidence, and answer-format obligations while dropping irrelevant candidate passages and repeated logs."
---

# HotpotQA Context Compressor

## Workflow

1. Pin the exact question, required output path, and answer-format constraint.
2. Preserve entity-chain evidence: bridge entities, comparison targets, dates, locations, titles, aliases, and relation words.
3. Preserve any passage sentence that directly links two question entities or narrows a candidate answer.
4. Summarize candidate passages that are only weakly related to the current reasoning chain.
5. Drop repeated logs, failed exploratory branches already contradicted by evidence, and generic progress text.

## Progressive Loading

- Read `references/domain.md` when deciding what counts as multi-hop evidence.
- Read `references/gotchas.md` after any wrong answer, verifier failure, or ambiguous entity match.
- Read `references/examples.md` when tuning retention or summary behavior.
- Use `scripts/select_evidence.py` for deterministic keyword-overlap preselection from candidate passage snippets.
- Use `assets/output_schema.json` as the expected compression-decision shape.

## Safety Rules

- Never drop the current question.
- Never drop the final answer file path.
- Never drop verifier feedback.
- Prefer keeping exact evidence sentences over summaries.
- If evidence is insufficient, keep more passages instead of guessing.

