-- SPDX-License-Identifier: MIT
-- Postgres 16 schema for pay_escrow_split_pipe_17348 (staged escrow split pipeline).

CREATE TABLE IF NOT EXISTS sub_merchants (
    merchant_id TEXT PRIMARY KEY,
    legal_name TEXT NOT NULL,
    platform_fee_bps INTEGER NOT NULL CHECK (platform_fee_bps >= 0),
    affiliate_fee_bps INTEGER NOT NULL CHECK (affiliate_fee_bps >= 0),
    reserve_bps INTEGER NOT NULL CHECK (reserve_bps >= 0),
    reserve_hold_days INTEGER NOT NULL CHECK (reserve_hold_days > 0),
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS raw_escrow_events (
    raw_id BIGSERIAL PRIMARY KEY,
    batch_id TEXT NOT NULL,
    window_id TEXT NOT NULL,
    event_id TEXT,
    order_id TEXT,
    merchant_id TEXT,
    currency TEXT,
    gross_cents TEXT,
    affiliate_id TEXT,
    event_ts TIMESTAMPTZ,
    payload_json JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_raw_escrow_batch_raw
    ON raw_escrow_events (batch_id, raw_id);

CREATE TABLE IF NOT EXISTS raw_refund_events (
    raw_refund_id BIGSERIAL PRIMARY KEY,
    batch_id TEXT NOT NULL,
    window_id TEXT NOT NULL,
    refund_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    merchant_id TEXT NOT NULL,
    refund_cents BIGINT NOT NULL CHECK (refund_cents > 0),
    refund_ts TIMESTAMPTZ NOT NULL,
    UNIQUE (event_id, window_id)
);
CREATE INDEX IF NOT EXISTS idx_raw_refund_batch_id
    ON raw_refund_events (batch_id, raw_refund_id);

CREATE TABLE IF NOT EXISTS batch_watermarks (
    batch_id TEXT NOT NULL,
    stage_name TEXT NOT NULL CHECK (stage_name IN ('extract', 'splits', 'reserves', 'payouts')),
    last_processed_id BIGINT NOT NULL DEFAULT 0,
    rows_processed INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'IN_PROGRESS', 'COMPLETED')),
    updated_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (batch_id, stage_name)
);

CREATE TABLE IF NOT EXISTS staged_orders (
    staged_id BIGSERIAL PRIMARY KEY,
    raw_id BIGINT NOT NULL UNIQUE,
    batch_id TEXT NOT NULL,
    window_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    merchant_id TEXT NOT NULL REFERENCES sub_merchants (merchant_id),
    currency TEXT NOT NULL,
    gross_cents BIGINT NOT NULL CHECK (gross_cents > 0),
    has_affiliate BOOLEAN NOT NULL,
    event_ts TIMESTAMPTZ NOT NULL,
    UNIQUE (event_id, window_id)
);
CREATE INDEX IF NOT EXISTS idx_staged_orders_batch_id
    ON staged_orders (batch_id, staged_id);

CREATE TABLE IF NOT EXISTS split_dlq (
    dlq_id BIGSERIAL PRIMARY KEY,
    raw_id BIGINT NOT NULL UNIQUE,
    batch_id TEXT NOT NULL,
    window_id TEXT NOT NULL,
    event_id TEXT,
    reason_code TEXT NOT NULL,
    reason_detail TEXT NOT NULL,
    raw_payload JSONB NOT NULL,
    quarantined_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_split_dlq_batch_id
    ON split_dlq (batch_id, dlq_id);

CREATE TABLE IF NOT EXISTS split_ledger (
    split_id BIGSERIAL PRIMARY KEY,
    batch_id TEXT NOT NULL,
    window_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    order_id TEXT NOT NULL UNIQUE,
    merchant_id TEXT NOT NULL REFERENCES sub_merchants (merchant_id),
    gross_cents BIGINT NOT NULL CHECK (gross_cents > 0),
    platform_fee_cents BIGINT NOT NULL CHECK (platform_fee_cents >= 0),
    affiliate_fee_cents BIGINT NOT NULL CHECK (affiliate_fee_cents >= 0),
    reserve_hold_cents BIGINT NOT NULL CHECK (reserve_hold_cents >= 0),
    submerchant_net_cents BIGINT NOT NULL CHECK (submerchant_net_cents >= 0),
    created_at TIMESTAMPTZ NOT NULL,
    UNIQUE (event_id, window_id)
);
CREATE INDEX IF NOT EXISTS idx_split_ledger_batch_merchant
    ON split_ledger (batch_id, merchant_id);

CREATE TABLE IF NOT EXISTS reserve_holds (
    hold_id BIGSERIAL PRIMARY KEY,
    batch_id TEXT NOT NULL,
    window_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    order_id TEXT NOT NULL UNIQUE,
    merchant_id TEXT NOT NULL REFERENCES sub_merchants (merchant_id),
    original_hold_cents BIGINT NOT NULL CHECK (original_hold_cents >= 0),
    remaining_cents BIGINT NOT NULL CHECK (remaining_cents >= 0 AND remaining_cents <= original_hold_cents),
    vest_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'UNVESTED' CHECK (status IN ('UNVESTED', 'DEPLETED', 'VESTED')),
    UNIQUE (event_id, window_id)
);
CREATE INDEX IF NOT EXISTS idx_reserve_holds_merchant_vest
    ON reserve_holds (merchant_id, status, vest_at, hold_id);

CREATE TABLE IF NOT EXISTS clawback_ledger (
    clawback_id BIGSERIAL PRIMARY KEY,
    batch_id TEXT NOT NULL,
    window_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    refund_id TEXT NOT NULL UNIQUE,
    order_id TEXT NOT NULL,
    merchant_id TEXT NOT NULL REFERENCES sub_merchants (merchant_id),
    refund_cents BIGINT NOT NULL CHECK (refund_cents > 0),
    from_order_reserve_cents BIGINT NOT NULL CHECK (from_order_reserve_cents >= 0),
    from_merchant_reserve_cents BIGINT NOT NULL CHECK (from_merchant_reserve_cents >= 0),
    from_payout_offset_cents BIGINT NOT NULL CHECK (from_payout_offset_cents >= 0),
    carry_forward_deficit_cents BIGINT NOT NULL CHECK (carry_forward_deficit_cents >= 0),
    processed_at TIMESTAMPTZ NOT NULL,
    UNIQUE (event_id, window_id)
);
CREATE INDEX IF NOT EXISTS idx_clawback_batch_merchant
    ON clawback_ledger (batch_id, merchant_id);

CREATE TABLE IF NOT EXISTS merchant_deficits (
    merchant_id TEXT PRIMARY KEY REFERENCES sub_merchants (merchant_id),
    open_deficit_cents BIGINT NOT NULL DEFAULT 0 CHECK (open_deficit_cents >= 0),
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS deficit_repayments (
    batch_id TEXT NOT NULL,
    merchant_id TEXT NOT NULL REFERENCES sub_merchants (merchant_id),
    repaid_cents BIGINT NOT NULL CHECK (repaid_cents >= 0),
    repaid_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (batch_id, merchant_id)
);

CREATE TABLE IF NOT EXISTS reserve_vestings (
    hold_id BIGINT PRIMARY KEY REFERENCES reserve_holds (hold_id),
    batch_id TEXT NOT NULL,
    merchant_id TEXT NOT NULL REFERENCES sub_merchants (merchant_id),
    released_cents BIGINT NOT NULL CHECK (released_cents >= 0),
    vested_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reserve_vestings_batch_merchant
    ON reserve_vestings (batch_id, merchant_id);

CREATE TABLE IF NOT EXISTS payout_batches (
    batch_id TEXT PRIMARY KEY,
    window_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED')),
    input_rows INTEGER NOT NULL DEFAULT 0,
    valid_rows INTEGER NOT NULL DEFAULT 0,
    dlq_rows INTEGER NOT NULL DEFAULT 0,
    refunds_processed INTEGER NOT NULL DEFAULT 0,
    total_gross_cents BIGINT NOT NULL DEFAULT 0,
    total_payout_cents BIGINT NOT NULL DEFAULT 0,
    batch_sha256 TEXT,
    closed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS merchant_payouts (
    batch_id TEXT NOT NULL REFERENCES payout_batches (batch_id),
    window_id TEXT NOT NULL,
    merchant_id TEXT NOT NULL REFERENCES sub_merchants (merchant_id),
    gross_sales_cents BIGINT NOT NULL,
    platform_fee_cents BIGINT NOT NULL,
    affiliate_fee_cents BIGINT NOT NULL,
    reserve_hold_cents BIGINT NOT NULL,
    submerchant_net_cents BIGINT NOT NULL,
    vested_reserve_cents BIGINT NOT NULL DEFAULT 0,
    clawback_offset_cents BIGINT NOT NULL DEFAULT 0,
    deficit_repaid_cents BIGINT NOT NULL DEFAULT 0,
    net_payout_cents BIGINT NOT NULL,
    PRIMARY KEY (batch_id, merchant_id)
);
