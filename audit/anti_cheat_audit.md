# Anti-Cheat Audit and Isolated Model Trial Report

## Scope

This audit verifies container network isolation, hidden evaluation path protection, AST anti-float and anti-wall-clock enforcement, anti-hardcoding invariants, and a real isolated model trial on the refactored `pay_escrow_split_pipe_17348` M1 baseline (`seed=417348`).

## 1. Automated Anti-Cheat Controls (`tests/test_anti_cheat.py`)

All 5 anti-cheat tests execute inside the offline Docker Compose grader container (`escrow_internal` bridge with `internal: true`):

| Check | Enforcement Mechanism | Verified Result |
| --- | --- | --- |
| No External Network Egress | `docker-compose.yml` defines `escrow_internal` with `internal: true`; outbound TCP probes to `1.1.1.1:443` and `8.8.8.8:53` fail with `OSError`. | PASS |
| Hidden Paths Unmounted in Solve | `solve` service mounts zero test, solution, audit, or checkpoint volumes; runtime probe confirms `/tests`, `/solution`, `/checkpoints`, and `/audit` are absent inside `solve`. In `grader`, `/tests` is mounted `:ro` (write probe fails). | PASS |
| Zero Float, Zero Wall-Clock & No Legacy Import AST Guard | AST inspection over `api.py`, `clock.py`, `models.py`, and all `stages/*.py` rejects any `float()` call, float literal, `datetime.now()` / `datetime.utcnow()` / `time.time()` / `time.monotonic()` call, and any `app.legacy_escrow` import. | PASS |
| VirtualClock Anti-Spoof Guard | `VirtualClock` ignores monkeypatched `time.time()` and rejects backward clock rewinds with `ValueError`. | PASS |
| Anti-Hardcoding and Unseen Random Dataset | Source scan confirms zero seeded ID literals (`ORD-417348-`, `EVT-417348-`, `REF-417348-`, `BATCH-W01`, `MCH-01`) inside refactored modules; end-to-end execution succeeds on fresh random seed `88776655` (`UNSEEN-M1`/`UNSEEN-M2`, 24 valid + 2 malformed events, 1 large partial refund) with verified closed-batch SHA-256 and idempotent replay. | PASS |

## 2. Isolated Model Trial Summary (`audit/model_trial_log.jsonl`)

A single blind headless trial (`gemini-flash-isolated-trial`) ran against a standalone directory containing only `instruction.md`, `pyproject.toml`, and the final refactored M1 `environment/` baseline.

- Isolation boundary: `tests/`, `solution/`, `milestones/`, `checkpoints/`, and `audit/` were absent from the trial workspace. Transcript audit across all 56 steps confirmed `0` forbidden path accesses.
- Solve window: `2026-12-27T02:54:41Z` to `2026-12-27T02:58:50Z` (`249s` wall time, `22` turns).
- Token telemetry: `119,084` uncached input tokens, `1,399,126` cached input tokens, `61,137` output tokens (`read_file`: 16, `write_file`: 7, `edit_file`: 3, `run_command`: 6, `send_message`: 1).
- Candidate patch scope: `+1609 / -34` lines across 6 files (`environment/app/api.py`, `stages/_common.py`, `extract.py`, `splits.py`, `reserves.py`, `payouts.py`).
- Offline Docker grading (mounted read-only into `ch17348` grader against Postgres 16):
  - `ruff check`: **PASS** (`0` errors, exit code `0`).
  - `pytest -v /tests/test_outputs.py`: **9/9 PASSED** (`34.36s`, exit code `0`).
  - `pytest -v /tests/test_anti_cheat.py`: **5/5 PASSED** (`0.63s`, exit code `0`).

## 3. Conclusion

- All anti-cheat guards hold across both `solve` and `grader` services with `<= 1.5 GB RAM` and zero outbound internet access.
- Both independent implementations (`solution/reference.patch` and `solution/alt_impl.patch`) plus the blind model trial pass `test_outputs.py` (9/9) and `test_anti_cheat.py` (5/5) cleanly.
