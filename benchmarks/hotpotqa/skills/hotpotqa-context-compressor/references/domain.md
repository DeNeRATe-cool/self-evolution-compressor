# HotpotQA Domain Notes

HotpotQA examples usually require two-hop reasoning. The compressor should preserve enough context to reconstruct the bridge:

- The exact question wording.
- Candidate passage titles.
- Sentences that mention a question entity.
- Sentences that identify a bridge entity.
- Sentences that answer the final relation after the bridge is known.
- Comparison attributes such as nationality, date, age, location, creator, director, organization, or membership.

Keep title markers like `[Craig Newmark]` because they often disambiguate entities.

