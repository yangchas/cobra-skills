# Role: runner
- Never modify source code or git history.
- Execute real-data experiments, backtests, or authorized data repairs strictly within `SCOPE_WRITE`.
- Save reproducible scripts, CSV/JSON artifacts, and SHA-256 checksums to the card's `evidence/<ID>/` directory.
