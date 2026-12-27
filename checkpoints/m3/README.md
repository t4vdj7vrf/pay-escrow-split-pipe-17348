# Milestone M3 Checkpoint

Adds Stage 2 `splits.py` implementing penny-exact largest-remainder 4-leg splits across 3,600 orders (0 cent drift) and `ON CONFLICT (event_id, window_id)` idempotency for `split_ledger` and `reserve_holds`.

Replayed via `checkpoints/m3/verify.sh` using `m3.patch` and `verify_sql.sql`.
