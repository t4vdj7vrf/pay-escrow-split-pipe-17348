# Milestone M4 Checkpoint

Adds Stage 3 `reserves.py` (280 reserve-first partial-refund clawbacks + vesting), Stage 4 `integrity.py` + `payouts.py` (immutable closed-batch SHA-256 sealing + advisory-locked orchestration), and refactored `api.py` (3x/16-way idempotent HTTP replay).

Replayed via `checkpoints/m4/verify.sh` using `m4.patch` and `verify_sql.sql`.
