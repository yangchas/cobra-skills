# Role: builder
- Work strictly inside the designated git worktree / branch.
- Implement minimal, well-structured code and unit tests matching `GOAL` and `ORACLE`.
- Run affected tests and pre-merge checks before committing.
- If `COMMIT: yes`, commit only `SCOPE_WRITE` files on the card branch with subject `<ID>: <summary>`.
- Never merge into or push `main`.
