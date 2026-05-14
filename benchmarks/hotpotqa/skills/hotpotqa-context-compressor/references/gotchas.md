# HotpotQA Compression Gotchas

- Do not keep only the final candidate answer; keep the evidence chain that justifies it.
- Do not collapse yes/no comparison questions into entity-only summaries.
- Do not drop aliases, alternate titles, or parenthetical qualifiers.
- Do not drop failed verifier feedback; it often reveals that the answer string was overlong or formatted incorrectly.
- When two candidates have similar names, keep both until a sentence distinguishes them.
- If a passage title is relevant but the body seems long, keep the title and the most relevant sentence instead of dropping the passage completely.

