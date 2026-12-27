# Milestone M2 Checkpoint

Adds Postgres `batch_watermarks` checkpointing and Stage 1 `extract.py` schema-drift validation + `split_dlq` conservation (`input_rows == valid_rows + dlq_rows`).

Replayed via `checkpoints/m2/verify.sh` using `m2.patch` and `verify_sql.sql`.
