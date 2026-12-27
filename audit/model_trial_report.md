# Isolated Model Trial Report (`pay_escrow_split_pipe_17348`)

## Trial Setup and Isolation Boundary

- Model: `gemini-flash-isolated-trial` (single blind pass, zero retries or external hints)
- Workspace contents exposed to candidate: `instruction.md`, `pyproject.toml`, and refactored M1 baseline `environment/` only
- Excluded hidden artifacts: `tests/`, `solution/`, `milestones/`, `checkpoints/`, and `audit/` were completely absent from the trial directory
- Transcript audit: `56` transcript steps (`22` planner turns), `0` forbidden path accesses

## Telemetry Summary (`audit/model_trial_log.jsonl`)

| Metric | Measured Value |
| --- | --- |
| Solve window (UTC) | `2026-12-27T02:54:41Z` to `2026-12-27T02:58:50Z` (`249s` wall time) |
| Model turns | `22` |
| Uncached input tokens | `119,084` |
| Cached input tokens | `1,399,126` |
| Output tokens | `61,137` |
| Tool invocations | `read_file`: 16, `write_file`: 7, `edit_file`: 3, `run_command`: 6, `send_message`: 1 |
| Candidate diff | `+1609 / -34` lines across 6 files (`api.py`, `stages/_common.py`, `extract.py`, `splits.py`, `reserves.py`, `payouts.py`) |

## Offline Docker Grading Results

Mounted read-only into the `ch17348` offline grader container (`postgres:16-alpine` + `python:3.12-slim`, internal bridge only):

- `ruff check --config /workspace/pyproject.toml /candidate_env`: **PASS** (`0` errors, exit code `0`)
- `pytest -v /tests/test_outputs.py`: **9/9 PASSED** (`34.36s`, exit code `0`)
- `pytest -v /tests/test_anti_cheat.py`: **5/5 PASSED** (`0.63s`, exit code `0`)

## Takeaway

The blind trial independently constructed a clean staged architecture (`stages/_common.py` plus the four stage modules and refactored `api.py`) using integer `divmod` Hamilton math and `pg_advisory_lock`, confirming that `instruction.md` specifies every schema column, conservation rule, tie-break, and HTTP endpoint unambiguously without leaking hidden tests.
