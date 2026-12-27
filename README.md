# pay_escrow_split_pipe_17348

Harbor B4 Ultra Long Horizon benchmark task for payment clearing and settlement data pipeline refactoring in Python 3.12 + FastAPI + Postgres 16.

## Overview

This repository starts from a monolithic escrow batch script (`environment/app/legacy_escrow.py`) that reproduces real payment-clearing defects (floating-point penny drift, silently dropped schema-drift rows, negative merchant payouts on partial refunds, mutable closed batches, non-resumable in-memory state, and duplicate payouts on replay) against a deterministic synthetic dataset (`seed=417348`: 45 sub-merchants, 3,600 valid orders + 60 malformed schema-drift rows across 4 settlement windows, and 280 partial refunds).

The engineering objective is to refactor the batch into a four-stage, crash-resumable, penny-exact pipeline under `environment/app/stages/` (`extract.py`, `splits.py`, `reserves.py`, `payouts.py`) and wire `environment/app/api.py` to execute it idempotently under concurrent requests.

## Quick Offline Verification

```bash
sha256sum -c audit/SHA256SUMS
bash audit/verify_all.sh
```

## Layout

- `task.yaml`, `task.toml`, `instruction.md`: task contract and technical specification
- `Dockerfile`, `docker-compose.yml`: offline 2-container stack (`python:3.12-slim` + `postgres:16-alpine`, `<= 1.5 GB RAM`, internal bridge only)
- `environment/`: Postgres 16 schema, `seed_escrow.py` (`seed=417348`), legacy monolith, stage stubs, and FastAPI entrypoint
- `solution/`: `solve.sh`, `reference.patch`, and `alt_impl.patch` (independent second valid implementation)
- `tests/`: decoupled verifier (`test_outputs.py`) and anti-cheat suite (`test_anti_cheat.py`)
- `milestones/` and `checkpoints/m1..m4/`: acyclic milestone DAG, execution trace JSONL, and live-replayable git + SQL checkpoints
- `audit/`: reproducibility, nop/oracle/alt_impl logs, negative controls, mutation report, model trial logs, anti-cheat audit, compliance scan, and SHA-256 manifest
