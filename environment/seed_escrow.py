# SPDX-License-Identifier: MIT
"""Database seeder entrypoint and SHA-256 fingerprint verifier (seed=417348)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.db import apply_schema, get_connection, reset_database
from seed_data import BATCH_WINDOWS, SEED_DEFAULT, build_synthetic_dataset

__all__ = [
    "BATCH_WINDOWS",
    "SEED_DEFAULT",
    "build_synthetic_dataset",
    "seed_database",
    "compute_seed_sha256",
]


def _unnest_load_seed(conn: Any, data: dict[str, list[tuple[Any, ...]]]) -> None:
    """Fast typed Postgres UNNEST load for merchants, raw events, and refunds."""
    cur = conn.cursor()
    m_cols = [list(c) for c in zip(*data["merchants"], strict=True)]
    cur.execute(
        "INSERT INTO sub_merchants "
        "(merchant_id, legal_name, platform_fee_bps, affiliate_fee_bps, "
        "reserve_bps, reserve_hold_days, status, created_at) "
        "SELECT * FROM unnest("
        "%s::text[], %s::text[], %s::integer[], %s::integer[], "
        "%s::integer[], %s::integer[], %s::text[], %s::timestamptz[])",
        m_cols,
    )

    e_cols = [list(c) for c in zip(*data["raw_events"], strict=True)]
    cur.execute(
        "INSERT INTO raw_escrow_events "
        "(batch_id, window_id, event_id, order_id, merchant_id, "
        "currency, gross_cents, affiliate_id, event_ts, payload_json) "
        "SELECT u.b, u.w, u.e, u.o, u.m, u.c, u.g, u.a, u.ts, u.pj::jsonb "
        "FROM unnest("
        "%s::text[], %s::text[], %s::text[], %s::text[], %s::text[], "
        "%s::text[], %s::text[], %s::text[], %s::timestamptz[], %s::text[]) "
        "AS u(b, w, e, o, m, c, g, a, ts, pj)",
        e_cols,
    )

    r_cols = [list(c) for c in zip(*data["refunds"], strict=True)]
    cur.execute(
        "INSERT INTO raw_refund_events "
        "(batch_id, window_id, refund_id, event_id, order_id, "
        "merchant_id, refund_cents, refund_ts) "
        "SELECT * FROM unnest("
        "%s::text[], %s::text[], %s::text[], %s::text[], %s::text[], "
        "%s::text[], %s::bigint[], %s::timestamptz[])",
        r_cols,
    )
    cur.close()


def seed_database(
    conn: Any,
    seed: int = SEED_DEFAULT,
    *,
    include_hash: bool = True,
) -> dict[str, Any]:
    """Reset schema and load the deterministic dataset into Postgres."""
    reset_database(conn)
    apply_schema(conn)
    data = build_synthetic_dataset(seed)
    _unnest_load_seed(conn, data)
    conn.commit()
    return {
        "seed": seed,
        "merchants": len(data["merchants"]),
        "raw_events": len(data["raw_events"]),
        "refunds": len(data["refunds"]),
        "seed_sha256": compute_seed_sha256(conn) if include_hash else "",
    }


def compute_seed_sha256(conn: Any) -> str:
    """Compute a deterministic SHA-256 fingerprint over all seeded Postgres rows."""
    cur = conn.cursor()
    cur.execute(
        "SELECT merchant_id, platform_fee_bps, affiliate_fee_bps, reserve_bps, reserve_hold_days "
        "FROM sub_merchants ORDER BY merchant_id ASC"
    )
    merchants = [list(r) for r in cur.fetchall()]
    cur.execute(
        "SELECT batch_id, window_id, event_id, order_id, merchant_id, currency, "
        "gross_cents, affiliate_id, event_ts::text FROM raw_escrow_events ORDER BY raw_id ASC"
    )
    raw_events = [list(r) for r in cur.fetchall()]
    cur.execute(
        "SELECT batch_id, window_id, refund_id, event_id, order_id, merchant_id, "
        "refund_cents, refund_ts::text FROM raw_refund_events ORDER BY raw_refund_id ASC"
    )
    refunds = [list(r) for r in cur.fetchall()]
    cur.close()
    canonical = json.dumps(
        {"merchants": merchants, "raw_events": raw_events, "refunds": refunds},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


if __name__ == "__main__":
    with get_connection() as connection:
        summary = seed_database(connection, SEED_DEFAULT)
    print(json.dumps(summary, indent=2, sort_keys=True))
