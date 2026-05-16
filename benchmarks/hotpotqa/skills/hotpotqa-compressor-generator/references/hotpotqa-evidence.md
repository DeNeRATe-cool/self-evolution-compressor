# HotpotQA Evidence Rules

HotpotQA tasks usually require two-hop reasoning. A generated compressor should preserve enough context for the task agent to reconstruct the chain.

Keep:

- The exact question wording and any answer-format constraints.
- Candidate passage titles such as `[Craig Newmark]`.
- Sentences that mention a question entity or identify a bridge entity.
- Sentences that answer the final relation once the bridge is known.
- Aliases, alternate titles, parenthetical qualifiers, dates, locations, organizations, creators, directors, founders, and membership facts.
- Both sides of a comparison until a sentence distinguishes them.

Summaries are acceptable for weak candidates only when the exact title and strongest relation sentence remain recoverable.
