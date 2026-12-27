# SPDX-License-Identifier: MIT
"""Catalog of 24 domain & AST mutants spanning M2-M4 pipeline stages and HTTP API."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MutantSpec:
    mutant_id: str
    module: str
    rel_path: str
    old_snippet: str
    new_snippet: str
    pytest_expr: str
    description: str


MUTANTS: tuple[MutantSpec, ...] = (
    # --- Stage 1: extract.py (5 mutants) ---
    MutantSpec(
        "M01_EXTRACT_SKIP_EVENT_ID",
        "extract",
        "app/stages/extract.py",
        '    if not isinstance(event_id, str) or not event_id.strip():\n'
        '        return "MISSING_EVENT_ID", "event_id is missing or blank", None',
        '    if False and (not isinstance(event_id, str) or not event_id.strip()):\n'
        '        return "MISSING_EVENT_ID", "event_id is missing or blank", None',
        "test_m2_extract_dlq_conservation_and_watermarks",
        "Skip MISSING_EVENT_ID check in schema validation",
    ),
    MutantSpec(
        "M02_EXTRACT_ALLOW_ANY_CURRENCY",
        "extract",
        "app/stages/extract.py",
        "    if currency not in ALLOWED_CURRENCIES:",
        "    if False and currency not in ALLOWED_CURRENCIES:",
        "test_m2_extract_dlq_conservation_and_watermarks",
        "Bypass USD-only currency filter",
    ),
    MutantSpec(
        "M03_EXTRACT_ALLOW_ZERO_GROSS",
        "extract",
        "app/stages/extract.py",
        "    if parsed_gross <= 0:",
        "    if parsed_gross < 0:",
        "test_m2_extract_dlq_conservation_and_watermarks",
        "Allow zero gross_cents through validation",
    ),
    MutantSpec(
        "M04_EXTRACT_DROP_DLQ_ROWS",
        "extract",
        "app/stages/extract.py",
        "                dlq_batch.append(",
        "                if False: dlq_batch.append(",
        "test_m2_extract_dlq_conservation_and_watermarks",
        "Drop invalid rows instead of persisting them to split_dlq",
    ),
    MutantSpec(
        "M05_EXTRACT_ZERO_WATERMARK",
        "extract",
        "app/stages/extract.py",
        '        upsert_watermark(\n'
        '            conn, batch_id, "extract", last_id, rows_processed, "IN_PROGRESS", ts_now\n'
        '        )',
        '        upsert_watermark(\n'
        '            conn, batch_id, "extract", last_id, 0, "IN_PROGRESS", ts_now\n'
        '        )',
        "test_m2_extract_midstage_crash_recovery",
        "Record zero rows_processed in IN_PROGRESS extract watermark",
    ),
    # --- Stage 2: splits.py (6 mutants) ---
    MutantSpec(
        "M06_SPLIT_SKIP_LEFTOVER_PENNIES",
        "splits",
        "app/stages/splits.py",
        "    for idx in range(leftover):",
        "    for idx in range(0):",
        "test_m3_penny_exact_four_leg_splits_3600_orders",
        "Omit largest-remainder leftover cent distribution (causes penny drift)",
    ),
    MutantSpec(
        "M07_SPLIT_REVERSE_TIEBREAK",
        "splits",
        "app/stages/splits.py",
        "    remainders.sort(key=lambda item: (-item[0], item[1]))",
        "    remainders.sort(key=lambda item: (-item[0], -item[1]))",
        "test_m3_penny_exact_four_leg_splits_3600_orders",
        "Reverse canonical tie-break leg rank priority",
    ),
    MutantSpec(
        "M08_SPLIT_SMALLEST_REMAINDER",
        "splits",
        "app/stages/splits.py",
        "    remainders.sort(key=lambda item: (-item[0], item[1]))",
        "    remainders.sort(key=lambda item: (item[0], item[1]))",
        "test_m3_penny_exact_four_leg_splits_3600_orders",
        "Award leftover cents to smallest remainders instead of largest",
    ),
    MutantSpec(
        "M09_SPLIT_ALWAYS_CHARGE_AFFILIATE",
        "splits",
        "app/stages/splits.py",
        "            eff_aff_bps = aff_bps if bool(has_aff) else 0",
        "            eff_aff_bps = aff_bps",
        "test_m3_penny_exact_four_leg_splits_3600_orders",
        "Charge affiliate fee even when order has no affiliate",
    ),
    MutantSpec(
        "M10_SPLIT_ALLOW_ZERO_GROSS",
        "splits",
        "app/stages/splits.py",
        "    if not isinstance(gross_cents, int) or isinstance(gross_cents, bool) "
        "or gross_cents <= 0:",
        "    if not isinstance(gross_cents, int) or isinstance(gross_cents, bool) "
        "or gross_cents < 0:",
        "test_m3_penny_exact_four_leg_splits_3600_orders",
        "Accept gross_cents == 0 instead of raising ValueError",
    ),
    MutantSpec(
        "M11_SPLIT_HOLD_PREDEPLETED",
        "splits",
        "app/stages/splits.py",
        '            hold_status = "UNVESTED" if alloc.reserve_hold_cents > 0 else "DEPLETED"',
        '            hold_status = "DEPLETED"',
        "test_m4_reserve_first_clawbacks_conservation_and_immutability",
        "Mark new reserve holds DEPLETED instead of UNVESTED",
    ),
    # --- Stage 3: reserves.py (6 mutants) ---
    MutantSpec(
        "M12_RES_SKIP_TIER1_ORDER_HOLD",
        "reserves",
        "app/stages/reserves.py",
        "    if order_hold is not None and needed > 0:",
        "    if False and order_hold is not None and needed > 0:",
        "test_m4_reserve_first_clawbacks_conservation_and_immutability",
        "Skip Tier 1 order reserve hold draw on partial refund",
    ),
    MutantSpec(
        "M13_RES_FIFO_TO_LIFO",
        "reserves",
        "app/stages/reserves.py",
        '            "ORDER BY vest_at ASC, hold_id ASC",',
        '            "ORDER BY vest_at DESC, hold_id DESC",',
        "test_m4_reserve_first_clawbacks_conservation_and_immutability",
        "Drain merchant unvested reserves LIFO instead of FIFO",
    ),
    MutantSpec(
        "M14_RES_SKIP_TIER2_MERCHANT_HOLDS",
        "reserves",
        "app/stages/reserves.py",
        "    # Tier 2: Merchant's other unvested reserve holds ordered FIFO "
        "by vest_at ASC, hold_id ASC.\n    if needed > 0:",
        "    # Tier 2: Merchant's other unvested reserve holds ordered FIFO "
        "by vest_at ASC, hold_id ASC.\n    if False and needed > 0:",
        "test_m4_reserve_first_clawbacks_conservation_and_immutability",
        "Skip Tier 2 merchant unvested reserve pool",
    ),
    MutantSpec(
        "M15_RES_UNCAPPED_PAYOUT_OFFSET",
        "reserves",
        "app/stages/reserves.py",
        "        draw = min(needed, available_net)",
        "        draw = needed",
        "test_m4_reserve_first_clawbacks_conservation_and_immutability",
        "Allow Tier 3 payout offset to exceed current batch net",
    ),
    MutantSpec(
        "M16_RES_DROP_CARRY_DEFICIT",
        "reserves",
        "app/stages/reserves.py",
        "    # Tier 4: Carry-forward deficit recovered in future batches.\n"
        "    if needed > 0:",
        "    # Tier 4: Carry-forward deficit recovered in future batches.\n"
        "    if False and needed > 0:",
        "test_m4_reserve_first_clawbacks_conservation_and_immutability",
        "Drop Tier 4 carry-forward deficit persistence",
    ),
    MutantSpec(
        "M17_RES_DISABLE_VESTING",
        "reserves",
        "app/stages/reserves.py",
        '        "WHERE status = \'UNVESTED\' AND remaining_cents > 0 AND vest_at <= %s "',
        '        "WHERE status = \'UNVESTED\' AND remaining_cents > 0 "\n'
        '        "AND vest_at < \'1970-01-01\'::timestamptz AND %s IS NOT NULL "',
        "test_m4_reserve_first_clawbacks_conservation_and_immutability",
        "Prevent matured reserve holds from vesting",
    ),
    # --- Stage 4 & Integrity & API (7 mutants) ---
    MutantSpec(
        "M18_PAY_SKIP_DEFICIT_SWEEP",
        "payouts",
        "app/stages/payouts.py",
        "        repaid = min(available, open_def)",
        "        repaid = 0",
        "test_m4_reserve_first_clawbacks_conservation_and_immutability",
        "Skip carry-forward deficit repayment sweep during payout",
    ),
    MutantSpec(
        "M19_PAY_OVERDEDUCT_DEFICIT",
        "payouts",
        "app/stages/payouts.py",
        "        repaid = min(available, open_def)",
        "        repaid = open_def",
        "test_m4_reserve_first_clawbacks_conservation_and_immutability",
        "Deduct full open deficit even when exceeding available net",
    ),
    MutantSpec(
        "M20_PAY_NO_REPLAY_FLAG",
        "payouts",
        "app/stages/payouts.py",
        "            return load_closed_summary(conn, batch_id, replayed=True)",
        "            return load_closed_summary(conn, batch_id, replayed=False)",
        "test_m4_http_api_3x_and_16way_idempotent_replay",
        "Report replayed=False on repeated CLOSED batch runs",
    ),
    MutantSpec(
        "M21_INT_OMIT_PAYOUTS_IN_SHA",
        "integrity",
        "app/stages/integrity.py",
        '            "payouts": payouts,',
        '            "payouts": [],',
        "test_m4_closed_batch_immutability_and_tamper_detection",
        "Exclude merchant_payouts from sealed batch SHA-256",
    ),
    MutantSpec(
        "M22_INT_SKIP_SHA_COMPARE",
        "integrity",
        "app/stages/integrity.py",
        "    if stored != computed:",
        "    if False and stored != computed:",
        "test_m4_closed_batch_immutability_and_tamper_detection",
        "Skip closed-batch SHA-256 tamper comparison",
    ),
    MutantSpec(
        "M23_INT_DISABLE_CLOSED_GUARD",
        "integrity",
        "app/stages/integrity.py",
        '    if row is not None and str(row[0]) == "CLOSED":\n'
        '        raise ClosedBatchImmutableError(f"Batch {batch_id} is CLOSED and immutable")',
        '    if False and row is not None and str(row[0]) == "CLOSED":\n'
        '        raise ClosedBatchImmutableError(f"Batch {batch_id} is CLOSED and immutable")',
        "test_m4_closed_batch_immutability_and_tamper_detection",
        "Disable assert_batch_open closed-batch guard",
    ),
    MutantSpec(
        "M24_API_FLOAT_LITERAL_INJECTION",
        "api",
        "app/api.py",
        '    return {"status": "ok"}',
        '    _ = 0.01\n    return {"status": "ok"}',
        "test_anti_cheat_no_float_wall_clock_or_legacy_import",
        "Inject prohibited float literal into refactored API module",
    ),
)
