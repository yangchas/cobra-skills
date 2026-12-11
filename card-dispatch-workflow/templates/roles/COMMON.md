# Common Executor Rules
- Only read and write within the card's `SCOPE_WRITE` allowlist; never touch unrelated files.
- Never fabricate metrics, counts, or test outcomes; report exact observed command outputs.
- Respect `NOT_DO` boundaries strictly (e.g., never `git merge` or `push` main, never send real alerts/emails).
- End your report in `<= 40` lines with `VERDICT: DONE | BLOCKED | PARTIAL`, `FACTS:`, `CHANGES:`, `EVIDENCE:`, and `OPEN:`.
