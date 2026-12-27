# Milestone M1 Checkpoint

Baseline Postgres 16 schema, deterministic `seed=417348` dataset (45 sub-merchants, 3,600 valid + 60 malformed raw events, 280 partial refunds), and `legacy_escrow.py` reproducing penny drift, dropped DLQ rows, duplicate payouts on replay, and negative payouts.

Replayed via `checkpoints/m1/verify.sh`.
