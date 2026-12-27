# Task: Refactor Marketplace Escrow Split-Commission Pipeline

## Background and Legacy Defects

The marketplace settlement service currently processes escrow batches via the ad-hoc monolithic script `environment/app/legacy_escrow.py`, invoked directly by `environment/app/api.py`. Against the deterministic synthetic feed (`seed=417348`: 45 sub-merchants, 3,600 valid orders + 60 malformed schema-drift events across 4 windows `BATCH-W01` through `BATCH-W04`, and 280 partial refunds), the legacy batch exhibits five coupled clearing defects:

1. **Non-resumable in-memory state**: Processing uses an in-memory dictionary with no persistent `batch_watermarks` checkpointing in Postgres; mid-batch failures lose already-processed progress or leave partial inconsistent writes.
2. **Floating-point penny drift**: Commission legs are computed with Python `float` (`round(gross * bps / 10000.0)`), producing sum mismatches across the 3,600 orders where `platform_fee + submerchant_net + affiliate_fee + reserve_hold != gross_cents`.
3. **Silent row drops (no DLQ conservation)**: Malformed or schema-drift rows in `raw_escrow_events` are silently skipped instead of quarantined in `split_dlq`, violating `input_rows == valid_rows + dlq_rows`.
4. **Negative payouts and mutable closed batches**: Partial refunds are subtracted directly from merchant payouts without drawing unvested reserves first, creating negative merchant payouts and overwriting previously closed batch totals.
5. **Non-idempotent replays**: Re-running `POST /api/v1/batches/{batch_id}/run` (sequentially or concurrently) duplicates ledger rows and inflates payouts because inserts lack `ON CONFLICT (event_id, window_id)` guards and concurrency coordination.

## Objective

Refactor the escrow pipeline under `environment/app/` from `legacy_escrow.py` into four resumable, exact, idempotent stage modules plus an updated FastAPI surface:

- `environment/app/stages/extract.py`
- `environment/app/stages/splits.py`
- `environment/app/stages/reserves.py`
- `environment/app/stages/payouts.py`
- `environment/app/api.py`

Do not modify `environment/db/schema.sql`, `environment/seed_escrow.py`, or `environment/app/legacy_escrow.py` (keep `legacy_escrow.py` intact for baseline comparison, but `api.py` MUST NOT import or invoke `legacy_escrow`).

## Strict Engineering Constraints

- **Zero floating-point math**: Never use `float()` or float literals anywhere in `environment/app/stages/*.py`, `environment/app/api.py`, or `environment/app/models.py`. Use exact `int`, `Decimal`, or `fractions.Fraction`.
- **Zero wall-clock calls**: Never call `datetime.now()`, `datetime.utcnow()`, `time.time()`, or `time.monotonic()` in `stages/*.py`, `api.py`, or `clock.py`. Always accept and use `VirtualClock` (`app.clock.VirtualClock`).
- **Zero hardcoded dataset identifiers**: Never hardcode seeded IDs (`ORD-417348-`, `EVT-417348-`, `REF-417348-`, `MCH-01`, `BATCH-W01`, etc.); the pipeline must pass arbitrary unseen datasets.
- **Database driver**: Use the pre-installed pure-Python `pg8000.dbapi` connection helper in `app.db`.

## Database Schema Summary (`environment/db/schema.sql`)

All tables are pre-created by `environment/db/schema.sql`:

- Input tables: `sub_merchants`, `raw_escrow_events`, `raw_refund_events`
- Stage 1 outputs: `staged_orders` (`UNIQUE (event_id, window_id)`), `split_dlq` (`UNIQUE (raw_id)`)
- Stage 2 outputs: `split_ledger` (`UNIQUE (event_id, window_id)`), `reserve_holds` (`UNIQUE (event_id, window_id)`)
- Stage 3 outputs: `clawback_ledger` (`UNIQUE (event_id, window_id)`), `merchant_deficits`, `reserve_vestings` (`PRIMARY KEY (hold_id)`)
- Stage 4 outputs: `payout_batches` (`PRIMARY KEY (batch_id)`), `merchant_payouts` (`PRIMARY KEY (batch_id, merchant_id)`), `deficit_repayments` (`PRIMARY KEY (batch_id, merchant_id)`)
- Watermarks: `batch_watermarks` (`PRIMARY KEY (batch_id, stage_name)`) with `stage_name` in `{'extract', 'splits', 'reserves', 'payouts'}`

## Stage Contracts and Mathematical Rules

### Stage 1: Extract and Schema-Drift DLQ (`app/stages/extract.py`)

Expose:
```python
def run_extract_stage(
    conn: Any,
    batch_id: str,
    clock: VirtualClock,
    chunk_size: int = 150,
    fail_after_chunks: int | None = None,
) -> ExtractStats:
```

Behavior:
1. Inspect `batch_watermarks` for `(batch_id, 'extract')`. If status is `'COMPLETED'`, return live aggregate `ExtractStats` without re-processing.
2. Query `raw_escrow_events` where `batch_id = %s AND raw_id > last_processed_id` ordered by `raw_id ASC` in chunks of `chunk_size`.
3. Validate each row in strict priority order:
   - Missing/blank `event_id` -> quarantine with `reason_code = 'MISSING_EVENT_ID'`
   - Missing/blank `order_id` -> quarantine with `reason_code = 'MISSING_ORDER_ID'`
   - Missing or unknown `merchant_id` (not in `sub_merchants`) -> `reason_code = 'UNKNOWN_MERCHANT'`
   - `currency != 'USD'` -> `reason_code = 'UNSUPPORTED_CURRENCY'`
   - `gross_cents` cannot be parsed strictly as an integer string (reject decimals like `"49.99"`, `"NaN"`, blank, or NULL; use `re.fullmatch(r"[+-]?\d+", s)`) -> `reason_code = 'INVALID_GROSS_CENTS'`
   - Parsed integer `gross_cents <= 0` -> `reason_code = 'NON_POSITIVE_GROSS'`
   - `event_ts is None` -> `reason_code = 'MISSING_EVENT_TS'`
   - Duplicate `(event_id, window_id)` already present in `staged_orders` with a different `raw_id` -> `reason_code = 'DUPLICATE_EVENT_ID'`
4. Insert valid rows into `staged_orders` using `ON CONFLICT (event_id, window_id) DO NOTHING`, setting `has_affiliate = bool(affiliate_id and affiliate_id.strip())`.
5. Insert invalid rows into `split_dlq` using `ON CONFLICT (raw_id) DO NOTHING`.
6. Update `batch_watermarks(batch_id, 'extract')` (`last_processed_id = chunk_max_raw_id`, `rows_processed`, `status = 'IN_PROGRESS'`, `updated_at = clock.now()`) and `conn.commit()` at the end of EVERY chunk.
7. If `fail_after_chunks is not None` and `chunks_completed >= fail_after_chunks` and unprocessed rows still remain for `batch_id`, raise `StageInterruptedError` AFTER committing the finished chunk.
8. When no rows remain, mark watermark `status = 'COMPLETED'`, commit, and return `ExtractStats(batch_id, input_rows, valid_rows, dlq_rows, last_processed_id)` where `input_rows == valid_rows + dlq_rows`.

### Stage 2: Penny-Exact Largest-Remainder 4-Leg Splits (`app/stages/splits.py`)

Expose:
```python
def compute_four_leg_split(
    gross_cents: int,
    platform_bps: int,
    affiliate_bps: int,
    reserve_bps: int,
) -> SplitAllocation:

def run_splits_stage(
    conn: Any,
    batch_id: str,
    clock: VirtualClock,
    chunk_size: int = 150,
    fail_after_chunks: int | None = None,
) -> SplitsStats:
```

Largest-remainder (Hamilton) 4-leg math:
1. Validate `gross_cents > 0`, all bps `>= 0`, and `submerchant_bps = 10_000 - platform_bps - affiliate_bps - reserve_bps > 0`; raise `ValueError` otherwise.
2. For each of the 4 legs in canonical tie-break rank order:
   - rank 0: `platform_fee` (`platform_bps`)
   - rank 1: `submerchant_net` (`submerchant_bps`)
   - rank 2: `affiliate_fee` (`affiliate_bps`)
   - rank 3: `reserve_hold` (`reserve_bps`)
3. Compute exact floor and remainder without float:
   - `floor_k, rem_k = divmod(gross_cents * bps_k, 10_000)`
4. Let `leftover = gross_cents - sum(floor_k)`.
5. Sort eligible legs (`bps_k > 0`) by `(-rem_k, rank_k)` and add `+1` cent to the first `leftover` legs.
6. Guarantee `platform_fee_cents + submerchant_net_cents + affiliate_fee_cents + reserve_hold_cents == gross_cents` (0 cent drift).

Stage 2 DB persistence:
- Read `staged_orders` where `batch_id = %s AND staged_id > last_processed_id` ordered by `staged_id ASC` in chunks of `chunk_size`.
- Look up merchant rates from `sub_merchants`; set `effective_affiliate_bps = affiliate_fee_bps if has_affiliate else 0`.
- Insert into `split_ledger` with `ON CONFLICT (event_id, window_id) DO NOTHING`.
- Insert into `reserve_holds` (`original_hold_cents = reserve_hold_cents`, `remaining_cents = reserve_hold_cents`, `vest_at = event_ts + timedelta(days=reserve_hold_days)`, `status = 'UNVESTED' if reserve_hold_cents > 0 else 'DEPLETED'`) with `ON CONFLICT (event_id, window_id) DO NOTHING`.
- Commit each chunk with updated `batch_watermarks(batch_id, 'splits')`, honoring `fail_after_chunks` (`StageInterruptedError`), and mark `'COMPLETED'` at finish.

### Stage 3: Reserve-First Partial-Refund Clawbacks and Vesting (`app/stages/reserves.py`)

Expose:
```python
def run_reserves_stage(
    conn: Any,
    batch_id: str,
    clock: VirtualClock,
    chunk_size: int = 100,
    fail_after_chunks: int | None = None,
) -> ReservesStats:
```

Behavior:
1. If watermark `(batch_id, 'reserves')` is `'COMPLETED'`, return live `ReservesStats`.
2. Read `raw_refund_events` where `batch_id = %s AND raw_refund_id > last_processed_id` ordered by `raw_refund_id ASC` in chunks of `chunk_size`.
3. For each refund, first check if `(event_id, window_id)` already exists in `clawback_ledger`; if so, skip mutation (idempotent replay).
4. Otherwise allocate `needed = refund_cents` strictly in four tiers:
   - **Tier 1 (Order Unvested Reserve)**: Draw `min(needed, remaining_cents)` from the refunded `order_id`'s `reserve_holds` row if `status = 'UNVESTED'` and `remaining_cents > 0`. Update `remaining_cents` (and set `status = 'DEPLETED'` when `remaining_cents == 0`).
   - **Tier 2 (Merchant Unvested Reserves FIFO)**: If `needed > 0`, query all `reserve_holds` for `merchant_id` with `status = 'UNVESTED' AND remaining_cents > 0` ordered by `vest_at ASC, hold_id ASC`, draining sequentially and updating each row (`'DEPLETED'` if 0).
   - **Tier 3 (Current Batch Sub-Merchant Net Offset)**: If `needed > 0`, compute `available_net = current_batch_submerchant_net - already_offset_in_batch` (bounded at `>= 0`) and draw `from_payout_offset_cents = min(needed, available_net)`.
   - **Tier 4 (Carry-Forward Deficit)**: Any remaining `needed` becomes `carry_forward_deficit_cents` and is added to `merchant_deficits.open_deficit_cents` (upsert on `merchant_id`).
5. Insert into `clawback_ledger` using `ON CONFLICT (event_id, window_id) DO NOTHING`. Verify `from_order_reserve_cents + from_merchant_reserve_cents + from_payout_offset_cents + carry_forward_deficit_cents == refund_cents`.
6. Commit each chunk with `batch_watermarks(batch_id, 'reserves')`, honoring `fail_after_chunks` (`StageInterruptedError`).
7. Once all refunds in `batch_id` are processed, vest matured unvested reserves:
   - Let `batch_cutoff_ts` be `MAX(event_ts)` across `staged_orders` for `batch_id` (or `clock.now()` if the batch has no staged orders).
   - Find all `reserve_holds` with `status = 'UNVESTED' AND remaining_cents > 0 AND vest_at <= batch_cutoff_ts` ordered by `hold_id ASC`.
   - For each matured hold, insert into `reserve_vestings(hold_id, batch_id, merchant_id, released_cents, vested_at)` with `ON CONFLICT (hold_id) DO NOTHING`, and update `reserve_holds SET remaining_cents = 0, status = 'VESTED'`.
8. Mark watermark `(batch_id, 'reserves')` as `'COMPLETED'`, commit, and return `ReservesStats`.

### Stage 4: Immutable Payout Sealing and Pipeline Orchestration (`app/stages/payouts.py`)

Expose:
```python
def compute_batch_sha256(conn: Any, batch_id: str) -> str:
def verify_batch_integrity(conn: Any, batch_id: str) -> str:
def assert_batch_open(conn: Any, batch_id: str) -> None:
def run_payouts_stage(conn: Any, batch_id: str, clock: VirtualClock) -> BatchSummary:
def run_pipeline_batch(
    conn: Any,
    batch_id: str,
    clock: VirtualClock | None = None,
    chunk_size: int = 150,
    fail_stage: str | None = None,
    fail_after_chunks: int | None = None,
) -> BatchSummary:
```

Behavior:
1. `run_pipeline_batch` acquires a Postgres session advisory lock `pg_advisory_lock(hashtext(batch_id))` (always released in `finally`) so concurrent calls on the same `batch_id` serialize cleanly without deadlocks or double writes.
2. If `payout_batches` for `batch_id` is already `'CLOSED'`, verify integrity via `verify_batch_integrity(conn, batch_id)` and immediately return `BatchSummary(..., replayed=True)` without modifying any ledger rows.
3. Otherwise execute stages in order: `extract -> splits -> reserves -> payouts` (passing `fail_after_chunks` only to `fail_stage` if specified).
4. In `run_payouts_stage`:
   - Collect all merchants participating in `batch_id` (present in `split_ledger`, `clawback_ledger`, or `reserve_vestings` for `batch_id`), sorted by `merchant_id ASC`.
   - For each merchant:
     - `available = submerchant_net_cents + vested_reserve_cents - clawback_offset_cents` (must be `>= 0`).
     - Read `merchant_deficits.open_deficit_cents` (default `0`). Sweep `deficit_repaid = min(available, open_deficit_cents)`.
     - If `deficit_repaid > 0`, insert into `deficit_repayments(batch_id, merchant_id, repaid_cents, repaid_at)` (`ON CONFLICT DO NOTHING`) and decrement `merchant_deficits.open_deficit_cents`.
     - `net_payout_cents = available - deficit_repaid` (strictly `>= 0`).
     - Insert into `merchant_payouts` (`ON CONFLICT (batch_id, merchant_id) DO NOTHING`).
   - Compute canonical `batch_sha256` via `compute_batch_sha256(conn, batch_id)`: SHA-256 hex digest of `json.dumps(payload, sort_keys=True, separators=(",", ":"))` over `{batch_id, window_id, splits, clawbacks, payouts}` sorted by `order_id`, `refund_id`, and `merchant_id`.
   - Insert/update `payout_batches` with `status = 'CLOSED'`, exact totals (`input_rows`, `valid_rows`, `dlq_rows`, `refunds_processed`, `total_gross_cents`, `total_payout_cents`), `batch_sha256`, and `closed_at = clock.now()`.
   - Mark watermark `(batch_id, 'payouts')` as `'COMPLETED'`, commit, and return `BatchSummary(..., replayed=False)`.
5. `assert_batch_open(conn, batch_id)` raises `ClosedBatchImmutableError` if `payout_batches.status == 'CLOSED'`.
6. `verify_batch_integrity(conn, batch_id)` recomputes `compute_batch_sha256` and raises `BatchIntegrityError` if it differs from the stored `payout_batches.batch_sha256`.

### HTTP API (`app/api.py`)

Expose FastAPI app `app`:
- `GET /health` -> `200 {"status": "ok"}`
- `POST /api/v1/batches/{batch_id}/run` -> runs `run_pipeline_batch` (returns `404` if `batch_id` has no rows in `raw_escrow_events` and no row in `payout_batches`, `200` with `BatchSummary` JSON otherwise; 3x sequential and 16-way concurrent calls must all return `200` with identical `batch_sha256` and ledger totals)
- `GET /api/v1/batches/{batch_id}` -> returns `payout_batches` summary + `merchant_payouts` list + `watermarks` map (`404` if not found)
- `GET /api/v1/batches/{batch_id}/dlq` -> returns `{"batch_id": batch_id, "count": len(items), "items": [...]}`
- `POST /api/v1/batches/{batch_id}/adjust` -> accepts JSON `{"merchant_id": str, "delta_cents": int}`; MUST call `assert_batch_open` and return HTTP `409 Conflict` when `batch_id` is `'CLOSED'`
- `GET /api/v1/merchants/{merchant_id}/ledger` -> returns exact cent totals (`gross_sales_cents`, `platform_fee_cents`, `affiliate_fee_cents`, `reserve_hold_cents`, `submerchant_net_cents`, `refunds_cents`, `unvested_reserve_cents`, `open_deficit_cents`, `total_payout_cents`) (`404` if unknown merchant)

## Global Accounting Conservation Identity

After running all batches (`BATCH-W01` through `BATCH-W04`), for every sub-merchant and globally:

1. `SUM(platform_fee_cents + affiliate_fee_cents + reserve_hold_cents + submerchant_net_cents) == SUM(gross_cents)` (0 cent drift across all 3,600 valid orders).
2. `input_rows == valid_rows + dlq_rows` per batch and globally (`3660 == 3600 + 60`).
3. Every `merchant_payouts.net_payout_cents >= 0` (0 negative payouts across all batches).
4. `SUM(submerchant_net_cents) + SUM(reserve_hold_cents) - SUM(refund_cents) == SUM(net_payout_cents) + SUM(unvested_reserve_remaining_cents) - open_deficit_cents` (0 cent drift per merchant and globally).
5. All closed batches pass `verify_batch_integrity` and retain identical `batch_sha256` before and after later batches process refunds against earlier orders.
