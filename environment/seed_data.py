# SPDX-License-Identifier: MIT
"""Synthetic dataset generator (seed=417348) for pay_escrow_split_pipe_17348."""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

SEED_DEFAULT = 417348
BATCH_WINDOWS: tuple[tuple[str, str, int], ...] = (
    ("BATCH-W01", "WIN-01", 0),
    ("BATCH-W02", "WIN-02", 7),
    ("BATCH-W03", "WIN-03", 14),
    ("BATCH-W04", "WIN-04", 21),
)
BASE_TS = datetime(2026, 3, 1, 0, 0, 0, tzinfo=UTC)

PLATFORM_BPS_POOL = (277, 313, 337, 389, 419, 463, 521, 577)
AFFILIATE_BPS_POOL = (113, 137, 179, 211, 233, 271, 311)
RESERVE_BPS_POOL = (525, 650, 775, 925, 1050, 1175)
HOLD_DAYS_POOL = (14, 21, 30)


def _malformed_window_rows(
    batch_id: str,
    window_id: str,
    w_idx: int,
    day_offset: int,
    first_valid_evt: str,
) -> list[tuple[Any, ...]]:
    p = f"{w_idx}"
    specs = [
        (None, f"ORD-BAD-{p}-01", "MCH-01", "USD", "10500", "MISSING_EVENT_ID"),
        ("", f"ORD-BAD-{p}-02", "MCH-02", "USD", "20500", "MISSING_EVENT_ID"),
        (f"EVT-BAD-{p}-03", None, "MCH-03", "USD", "30500", "MISSING_ORDER_ID"),
        (f"EVT-BAD-{p}-04", "  ", "MCH-04", "USD", "40500", "MISSING_ORDER_ID"),
        (f"EVT-BAD-{p}-05", f"ORD-BAD-{p}-05", "MCH-99", "USD", "50500", "UNKNOWN_MERCHANT"),
        (f"EVT-BAD-{p}-06", f"ORD-BAD-{p}-06", None, "USD", "60500", "UNKNOWN_MERCHANT"),
        (f"EVT-BAD-{p}-07", f"ORD-BAD-{p}-07", "MCH-05", "EUR", "70500", "UNSUPPORTED_CURRENCY"),
        (f"EVT-BAD-{p}-08", f"ORD-BAD-{p}-08", "MCH-06", "BTC", "80500", "UNSUPPORTED_CURRENCY"),
        (f"EVT-BAD-{p}-09", f"ORD-BAD-{p}-09", "MCH-07", "USD", "49.99", "INVALID_GROSS_CENTS"),
        (f"EVT-BAD-{p}-10", f"ORD-BAD-{p}-10", "MCH-08", "USD", "NaN", "INVALID_GROSS_CENTS"),
        (f"EVT-BAD-{p}-11", f"ORD-BAD-{p}-11", "MCH-09", "USD", None, "INVALID_GROSS_CENTS"),
        (f"EVT-BAD-{p}-12", f"ORD-BAD-{p}-12", "MCH-10", "USD", "0", "NON_POSITIVE_GROSS"),
        (f"EVT-BAD-{p}-13", f"ORD-BAD-{p}-13", "MCH-11", "USD", "-2500", "NON_POSITIVE_GROSS"),
        (f"EVT-BAD-{p}-14", f"ORD-BAD-{p}-14", "MCH-12", "USD", "9900", "MISSING_EVENT_TS"),
        (first_valid_evt, f"ORD-BAD-{p}-15", "MCH-13", "USD", "15000", "DUPLICATE_EVENT_ID"),
    ]
    rows: list[tuple[Any, ...]] = []
    for idx, (e_id, o_id, m_id, cur, g_str, kind) in enumerate(specs, start=1):
        e_ts = (
            None
            if kind == "MISSING_EVENT_TS"
            else BASE_TS + timedelta(days=day_offset, hours=idx)
        )
        payload = {
            "event_id": e_id,
            "order_id": o_id,
            "merchant_id": m_id,
            "currency": cur,
            "gross_cents": g_str,
            "schema_note": kind,
        }
        rows.append(
            (
                batch_id,
                window_id,
                e_id,
                o_id,
                m_id,
                cur,
                g_str,
                None,
                e_ts,
                json.dumps(payload, sort_keys=True),
            )
        )
    return rows


def _generate_refunds(
    rng: random.Random,
    seed: int,
    valid_by_batch: dict[str, list[dict[str, Any]]],
) -> list[tuple[Any, ...]]:
    refunds: list[tuple[Any, ...]] = []
    used_orders: set[str] = set()
    refund_seq = 0
    w1 = valid_by_batch["BATCH-W01"]
    w2 = valid_by_batch["BATCH-W02"]
    w3 = valid_by_batch["BATCH-W03"]
    stress_merchants = {"MCH-01", "MCH-02", "MCH-03", "MCH-04"}

    def _pick(pool: list[dict[str, Any]], m_filter: set[str] | None = None) -> dict[str, Any]:
        for item in pool:
            if item["order_id"] in used_orders:
                continue
            if m_filter is not None and item["merchant_id"] not in m_filter:
                continue
            used_orders.add(item["order_id"])
            return item
        raise RuntimeError("Insufficient unused orders in synthetic refund pool")

    schedule = (
        ("BATCH-W02", "WIN-02", 7, 90, w1, 24),
        ("BATCH-W03", "WIN-03", 14, 100, w1 + w2, 24),
        ("BATCH-W04", "WIN-04", 21, 90, w2 + w3, 0),
    )
    for batch_id, window_id, day_offset, count, pool, stress_count in schedule:
        for k in range(count):
            refund_seq += 1
            if k < stress_count:
                order = _pick(pool, m_filter=stress_merchants)
                pct = rng.randint(75, 95)
            elif k < stress_count + 30:
                order = _pick(pool)
                pct = rng.randint(12, 35)
            else:
                order = _pick(pool)
                pct = rng.randint(2, 8)
            refund_cents = max(100, (order["gross_cents"] * pct) // 100)
            refund_ts = BASE_TS + timedelta(days=day_offset + 1, minutes=(k * 17) % (5 * 1440))
            refunds.append(
                (
                    batch_id,
                    window_id,
                    f"REF-{seed}-{refund_seq:04d}",
                    f"REVT-{seed}-{refund_seq:04d}",
                    order["order_id"],
                    order["merchant_id"],
                    refund_cents,
                    refund_ts,
                )
            )
    return refunds


@lru_cache(maxsize=4)
def _build_cached(
    seed: int,
) -> tuple[tuple[tuple[Any, ...], ...], tuple[tuple[Any, ...], ...], tuple[tuple[Any, ...], ...]]:
    """Deterministically generate and cache immutable synthetic rows for seed."""
    rng = random.Random(seed)
    merchants: list[tuple[Any, ...]] = []
    merchant_ids: list[str] = []

    for i in range(1, 46):
        mid = f"MCH-{i:02d}"
        merchant_ids.append(mid)
        merchants.append(
            (
                mid,
                f"Synthetic SubMerchant {i:02d}",
                rng.choice(PLATFORM_BPS_POOL),
                rng.choice(AFFILIATE_BPS_POOL),
                rng.choice(RESERVE_BPS_POOL),
                HOLD_DAYS_POOL[(i - 1) % len(HOLD_DAYS_POOL)],
                "ACTIVE",
                BASE_TS - timedelta(days=30),
            )
        )

    raw_events: list[tuple[Any, ...]] = []
    valid_by_batch: dict[str, list[dict[str, Any]]] = {b: [] for b, _, _ in BATCH_WINDOWS}
    order_seq = 0
    raw_seq = 0

    for w_idx, (batch_id, window_id, day_offset) in enumerate(BATCH_WINDOWS):
        for j in range(900):
            order_seq += 1
            raw_seq += 1
            if w_idx in (1, 2) and j < 8:
                mid = merchant_ids[j % 4]
                gross = rng.randint(25_000, 55_000) + rng.choice((1, 3, 7, 11, 13, 17))
            elif w_idx in (1, 2):
                mid = merchant_ids[4 + ((j - 8) % 41)]
                gross = rng.randint(12_000, 185_000) + rng.choice((1, 3, 7, 11, 17, 23, 29))
            else:
                mid = merchant_ids[j % 45]
                gross = rng.randint(18_000, 195_000) + rng.choice((1, 3, 7, 11, 17, 23, 29))

            evt_id = f"EVT-{seed}-{raw_seq:04d}"
            ord_id = f"ORD-{seed}-{order_seq:04d}"
            aff_id = f"AFF-{(order_seq % 12) + 1:02d}" if (order_seq % 10) < 7 else None
            evt_ts = BASE_TS + timedelta(days=day_offset, minutes=(j * 11) % (7 * 1440))
            payload = {
                "event_id": evt_id,
                "order_id": ord_id,
                "merchant_id": mid,
                "currency": "USD",
                "gross_cents": str(gross),
                "affiliate_id": aff_id,
            }
            raw_events.append(
                (
                    batch_id,
                    window_id,
                    evt_id,
                    ord_id,
                    mid,
                    "USD",
                    str(gross),
                    aff_id,
                    evt_ts,
                    json.dumps(payload, sort_keys=True),
                )
            )
            valid_by_batch[batch_id].append(
                {"order_id": ord_id, "merchant_id": mid, "gross_cents": gross, "event_ts": evt_ts}
            )

        first_valid_evt = f"EVT-{seed}-{raw_seq - 899:04d}"
        bad_rows = _malformed_window_rows(batch_id, window_id, w_idx, day_offset, first_valid_evt)
        raw_seq += len(bad_rows)
        raw_events.extend(bad_rows)

    refunds = _generate_refunds(rng, seed, valid_by_batch)
    return tuple(merchants), tuple(raw_events), tuple(refunds)


def build_synthetic_dataset(seed: int = SEED_DEFAULT) -> dict[str, list[tuple[Any, ...]]]:
    """Generate 45 sub-merchants, 3,600 valid + 60 malformed events, and 280 refunds."""
    merchants, raw_events, refunds = _build_cached(seed)
    return {
        "merchants": list(merchants),
        "raw_events": list(raw_events),
        "refunds": list(refunds),
    }
