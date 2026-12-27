# SPDX-License-Identifier: MIT
"""Legacy monolithic escrow batch processor (baseline with known clearing defects).

Known defects reproduced by this baseline:
1. Stateful in-memory dict accumulator without Postgres batch_watermarks checkpointing.
2. Floating-point commission rounding causing penny drift across orders.
3. Malformed rows silently dropped instead of quarantined in split_dlq.
4. Partial refunds deducted directly from merchant payout (producing negative payouts
   and mutating already-closed batches instead of reserve-first clawbacks).
5. Non-idempotent replay that duplicates/inflates payouts on repeat runs.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.clock import VirtualClock
from app.models import BatchSummary

# Anti-pattern 1: process-local mutable dict state instead of Postgres watermarks.
_LEGACY_IN_MEMORY_LEDGER: dict[str, dict[str, Any]] = {}


def reset_legacy_state() -> None:
    _LEGACY_IN_MEMORY_LEDGER.clear()


def run_legacy_batch(
    conn: Any,
    batch_id: str,
    clock: VirtualClock | None = None,
) -> BatchSummary:
    """Execute the flawed monolithic escrow batch against Postgres."""
    clk = clock or VirtualClock()
    cur = conn.cursor()

    cur.execute(
        "SELECT merchant_id, platform_fee_bps, affiliate_fee_bps, reserve_bps FROM sub_merchants"
    )
    merchants = {
        row[0]: {"platform": int(row[1]), "affiliate": int(row[2]), "reserve": int(row[3])}
        for row in cur.fetchall()
    }

    cur.execute(
        "SELECT raw_id, window_id, event_id, order_id, merchant_id, currency, "
        "gross_cents, affiliate_id FROM raw_escrow_events WHERE batch_id = %s ORDER BY raw_id ASC",
        (batch_id,),
    )
    raw_rows = cur.fetchall()
    if not raw_rows:
        cur.close()
        raise KeyError(f"Unknown batch_id: {batch_id}")

    window_id = str(raw_rows[0][1])
    state = _LEGACY_IN_MEMORY_LEDGER.setdefault(batch_id, {"runs": 0, "penny_drift_cents": 0})
    state["runs"] += 1

    merchant_totals: dict[str, dict[str, int]] = {}
    valid_count = 0
    total_gross = 0
    penny_drift = 0

    for row in raw_rows:
        _, _, event_id, order_id, merchant_id, currency, gross_raw, aff_id = row
        # Anti-pattern 3: silently skip bad rows instead of writing split_dlq.
        if not event_id or not order_id or merchant_id not in merchants or currency != "USD":
            continue
        try:
            gross = int(str(gross_raw))
        except (TypeError, ValueError):
            continue
        if gross <= 0:
            continue

        rates = merchants[merchant_id]
        aff_bps = rates["affiliate"] if aff_id else 0
        net_bps = 10000 - rates["platform"] - aff_bps - rates["reserve"]

        # Anti-pattern 2: float math + independent rounding causes penny drift.
        platform_fee = int(round(float(gross) * (rates["platform"] / 10000.0)))
        affiliate_fee = int(round(float(gross) * (aff_bps / 10000.0)))
        reserve_hold = int(round(float(gross) * (rates["reserve"] / 10000.0)))
        submerchant_net = int(round(float(gross) * (net_bps / 10000.0)))
        leg_sum = platform_fee + affiliate_fee + reserve_hold + submerchant_net
        penny_drift += abs(leg_sum - gross)

        bucket = merchant_totals.setdefault(
            merchant_id,
            {
                "gross": 0,
                "platform": 0,
                "affiliate": 0,
                "reserve": 0,
                "net": 0,
                "refund": 0,
            },
        )
        bucket["gross"] += gross
        bucket["platform"] += platform_fee
        bucket["affiliate"] += affiliate_fee
        bucket["reserve"] += reserve_hold
        bucket["net"] += submerchant_net
        valid_count += 1
        total_gross += gross

    # Anti-pattern 4: deduct refunds straight from payout without checking unvested reserves.
    cur.execute(
        "SELECT merchant_id, refund_cents FROM raw_refund_events WHERE batch_id = %s "
        "ORDER BY raw_refund_id ASC",
        (batch_id,),
    )
    refund_rows = cur.fetchall()
    for merchant_id, refund_cents in refund_rows:
        bucket = merchant_totals.setdefault(
            merchant_id,
            {"gross": 0, "platform": 0, "affiliate": 0, "reserve": 0, "net": 0, "refund": 0},
        )
        bucket["refund"] += int(refund_cents)

    state["penny_drift_cents"] = penny_drift

    # Anti-pattern 5: non-idempotent upsert doubles payouts on replay & mutates CLOSED batches.
    cur.execute(
        "INSERT INTO payout_batches (batch_id, window_id, status, input_rows, valid_rows, "
        "dlq_rows, refunds_processed, total_gross_cents, total_payout_cents, batch_sha256, "
        "closed_at) VALUES (%s, %s, 'CLOSED', %s, %s, 0, %s, %s, 0, '', %s) "
        "ON CONFLICT (batch_id) DO UPDATE SET "
        "total_gross_cents = payout_batches.total_gross_cents + EXCLUDED.total_gross_cents, "
        "closed_at = EXCLUDED.closed_at",
        (batch_id, window_id, len(raw_rows), valid_count, len(refund_rows), total_gross, clk.now()),
    )

    for merchant_id, b in sorted(merchant_totals.items()):
        payout = b["net"] - b["refund"]
        cur.execute(
            "INSERT INTO merchant_payouts (batch_id, window_id, merchant_id, gross_sales_cents, "
            "platform_fee_cents, affiliate_fee_cents, reserve_hold_cents, submerchant_net_cents, "
            "vested_reserve_cents, clawback_offset_cents, deficit_repaid_cents, net_payout_cents) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 0, %s, 0, %s) "
            "ON CONFLICT (batch_id, merchant_id) DO UPDATE SET "
            "net_payout_cents = merchant_payouts.net_payout_cents + EXCLUDED.net_payout_cents",
            (
                batch_id,
                window_id,
                merchant_id,
                b["gross"],
                b["platform"],
                b["affiliate"],
                b["reserve"],
                b["net"],
                b["refund"],
                payout,
            ),
        )

    cur.execute(
        "SELECT COALESCE(SUM(net_payout_cents), 0) FROM merchant_payouts WHERE batch_id = %s",
        (batch_id,),
    )
    total_payout = int(cur.fetchone()[0])
    digest = hashlib.sha256(
        json.dumps(
            {"batch_id": batch_id, "runs": state["runs"], "total_payout": total_payout},
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    cur.execute(
        "UPDATE payout_batches SET total_payout_cents = %s, batch_sha256 = %s WHERE batch_id = %s",
        (total_payout, digest, batch_id),
    )
    cur.close()
    conn.commit()

    return BatchSummary(
        batch_id=batch_id,
        window_id=window_id,
        status="CLOSED",
        replayed=False,
        input_rows=len(raw_rows),
        valid_rows=valid_count,
        dlq_rows=0,
        refunds_processed=len(refund_rows),
        total_gross_cents=total_gross,
        total_payout_cents=total_payout,
        batch_sha256=digest,
        watermarks={},
    )


def get_last_legacy_penny_drift(batch_id: str) -> int:
    return int(_LEGACY_IN_MEMORY_LEDGER.get(batch_id, {}).get("penny_drift_cents", 0))
