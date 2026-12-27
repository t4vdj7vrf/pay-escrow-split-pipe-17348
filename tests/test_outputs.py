# SPDX-License-Identifier: MIT
"""Decoupled M1-M4 verifier for pay_escrow_split_pipe_17348."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app.api import app as fastapi_app
from app.clock import VirtualClock
from app.legacy_escrow import get_last_legacy_penny_drift, reset_legacy_state, run_legacy_batch
from app.models import BatchIntegrityError, ClosedBatchImmutableError, StageInterruptedError
from app.stages.extract import run_extract_stage
from app.stages.payouts import (
    assert_batch_open,
    compute_batch_sha256,
    run_pipeline_batch,
    verify_batch_integrity,
)
from app.stages.splits import compute_four_leg_split, run_splits_stage
from assertions import (
    assert_all_splits_exact_and_within_one_cent,
    assert_clawback_waterfall_and_fifo,
    assert_per_merchant_conservation,
)
from helpers import http_json, live_api_server
from seed_escrow import BATCH_WINDOWS, SEED_DEFAULT, compute_seed_sha256, seed_database

ALL_BATCHES = [b for b, _, _ in BATCH_WINDOWS]


def test_m1_seed_determinism_and_counts(seeded_db: Any) -> None:
    """M1: seed=417348 creates 45 merchants, 3660 raw events, and 280 refunds deterministically."""
    h1 = compute_seed_sha256(seeded_db)
    cur = seeded_db.cursor()
    cur.execute("SELECT COUNT(*) FROM sub_merchants")
    assert int(cur.fetchone()[0]) == 45
    cur.execute("SELECT COUNT(*) FROM raw_escrow_events")
    assert int(cur.fetchone()[0]) == 3660
    cur.execute("SELECT COUNT(*) FROM raw_refund_events")
    assert int(cur.fetchone()[0]) == 280
    cur.close()

    res2 = seed_database(seeded_db, SEED_DEFAULT)
    assert res2["seed_sha256"] == h1


def test_m1_legacy_reproduces_clearing_defects(seeded_db: Any, clock: VirtualClock) -> None:
    """M1: legacy_escrow reproduces penny drift, dropped DLQ rows, dup payouts, and neg payout."""
    reset_legacy_state()
    s1 = run_legacy_batch(seeded_db, "BATCH-W01", clock)
    assert get_last_legacy_penny_drift("BATCH-W01") > 0
    assert s1.dlq_rows == 0 and s1.input_rows > s1.valid_rows

    s1_dup = run_legacy_batch(seeded_db, "BATCH-W01", clock)
    assert s1_dup.total_payout_cents == s1.total_payout_cents * 2

    run_legacy_batch(seeded_db, "BATCH-W02", clock)
    cur = seeded_db.cursor()
    cur.execute("SELECT MIN(net_payout_cents) FROM merchant_payouts WHERE batch_id = 'BATCH-W02'")
    assert int(cur.fetchone()[0]) < 0
    cur.execute("SELECT COUNT(*) FROM batch_watermarks")
    assert int(cur.fetchone()[0]) == 0
    cur.close()


def test_m2_extract_dlq_conservation_and_watermarks(seeded_db: Any, clock: VirtualClock) -> None:
    """M2: extract enforces input_rows == valid_rows + dlq_rows across all 4 batches."""
    totals = {"in": 0, "valid": 0, "dlq": 0}
    for bid in ALL_BATCHES:
        st = run_extract_stage(seeded_db, bid, clock, chunk_size=150)
        assert st.input_rows == 915
        assert st.valid_rows == 900
        assert st.dlq_rows == 15
        assert st.input_rows == st.valid_rows + st.dlq_rows
        totals["in"] += st.input_rows
        totals["valid"] += st.valid_rows
        totals["dlq"] += st.dlq_rows

        st_again = run_extract_stage(seeded_db, bid, clock, chunk_size=150)
        assert st_again == st

    assert totals == {"in": 3660, "valid": 3600, "dlq": 60}
    cur = seeded_db.cursor()
    cur.execute("SELECT DISTINCT reason_code FROM split_dlq")
    codes = {str(r[0]) for r in cur.fetchall()}
    assert codes == {
        "MISSING_EVENT_ID",
        "MISSING_ORDER_ID",
        "UNKNOWN_MERCHANT",
        "UNSUPPORTED_CURRENCY",
        "INVALID_GROSS_CENTS",
        "NON_POSITIVE_GROSS",
        "MISSING_EVENT_TS",
        "DUPLICATE_EVENT_ID",
    }
    cur.execute(
        "SELECT COUNT(*) FROM batch_watermarks "
        "WHERE stage_name = 'extract' AND status = 'COMPLETED'"
    )
    assert int(cur.fetchone()[0]) == 4
    cur.close()


def test_m2_extract_midstage_crash_recovery(seeded_db: Any, clock: VirtualClock) -> None:
    """M2: mid-stage extract interruption persists watermark and resumes with 0 lost rows."""
    with pytest.raises(StageInterruptedError):
        run_extract_stage(seeded_db, "BATCH-W01", clock, chunk_size=120, fail_after_chunks=2)

    cur = seeded_db.cursor()
    cur.execute(
        "SELECT status, rows_processed FROM batch_watermarks "
        "WHERE batch_id = 'BATCH-W01' AND stage_name = 'extract'"
    )
    status, rows_done = cur.fetchone()
    cur.close()
    assert status == "IN_PROGRESS" and int(rows_done) == 240

    resumed = run_extract_stage(seeded_db, "BATCH-W01", clock, chunk_size=120)
    assert resumed.input_rows == 915 and resumed.valid_rows == 900 and resumed.dlq_rows == 15


def test_m3_penny_exact_four_leg_splits_3600_orders(seeded_db: Any, clock: VirtualClock) -> None:
    """M3: largest-remainder 4-leg math has 0 cent drift across 3,600 orders & crash-recovers."""
    a1 = compute_four_leg_split(1, 2500, 2500, 2500)
    assert (
        a1.platform_fee_cents,
        a1.submerchant_net_cents,
        a1.affiliate_fee_cents,
        a1.reserve_hold_cents,
    ) == (1, 0, 0, 0)
    a2 = compute_four_leg_split(2, 2500, 2500, 2500)
    assert (
        a2.platform_fee_cents,
        a2.submerchant_net_cents,
        a2.affiliate_fee_cents,
        a2.reserve_hold_cents,
    ) == (1, 1, 0, 0)
    a_no_aff = compute_four_leg_split(10_003, 333, 0, 777)
    assert a_no_aff.affiliate_fee_cents == 0 and a_no_aff.total_cents == 10_003
    with pytest.raises(ValueError):
        compute_four_leg_split(0, 300, 100, 500)

    run_extract_stage(seeded_db, "BATCH-W01", clock)
    with pytest.raises(StageInterruptedError):
        run_splits_stage(seeded_db, "BATCH-W01", clock, chunk_size=150, fail_after_chunks=2)
    run_splits_stage(seeded_db, "BATCH-W01", clock, chunk_size=150)

    for bid in ALL_BATCHES[1:]:
        run_extract_stage(seeded_db, bid, clock)
        run_splits_stage(seeded_db, bid, clock, chunk_size=150)

    assert_all_splits_exact_and_within_one_cent(seeded_db, expected_count=3600)


def test_m4_reserve_first_clawbacks_conservation_and_immutability(
    seeded_db: Any, clock: VirtualClock
) -> None:
    """M4: 280 clawbacks yield 0 negative payouts, exact conservation, and immutable SHA-256."""
    sealed_hashes: dict[str, str] = {}
    for bid in ALL_BATCHES:
        summary = run_pipeline_batch(seeded_db, bid, clock)
        assert summary.status == "CLOSED" and not summary.replayed
        assert len(summary.batch_sha256) == 64
        sealed_hashes[bid] = summary.batch_sha256

    for bid, expected_sha in sealed_hashes.items():
        assert verify_batch_integrity(seeded_db, bid) == expected_sha
        assert compute_batch_sha256(seeded_db, bid) == expected_sha

    assert_clawback_waterfall_and_fifo(seeded_db, expected_refunds=280)
    assert_per_merchant_conservation(seeded_db)


def test_m4_reserves_crash_recovery_identical_sha256(seeded_db: Any, clock: VirtualClock) -> None:
    """M4: mid-stage crash during reserves resumes to bit-for-bit identical closed batch SHA-256."""
    run_pipeline_batch(seeded_db, "BATCH-W01", clock)
    clean_w2 = run_pipeline_batch(seeded_db, "BATCH-W02", clock)

    seed_database(seeded_db, SEED_DEFAULT)
    run_pipeline_batch(seeded_db, "BATCH-W01", clock)
    with pytest.raises(StageInterruptedError):
        run_pipeline_batch(
            seeded_db, "BATCH-W02", clock, chunk_size=35, fail_stage="reserves", fail_after_chunks=1
        )
    resumed_w2 = run_pipeline_batch(seeded_db, "BATCH-W02", clock, chunk_size=35)
    assert resumed_w2.batch_sha256 == clean_w2.batch_sha256
    assert resumed_w2.total_payout_cents == clean_w2.total_payout_cents


def test_m4_closed_batch_immutability_and_tamper_detection(
    seeded_db: Any, clock: VirtualClock
) -> None:
    """M4: closed batch rejects adjustment mutations and detects direct DB tampering."""
    run_pipeline_batch(seeded_db, "BATCH-W01", clock)
    with pytest.raises(ClosedBatchImmutableError):
        assert_batch_open(seeded_db, "BATCH-W01")

    with live_api_server(fastapi_app) as port:
        body = {"merchant_id": "MCH-01", "delta_cents": 100}
        st, _ = http_json(port, "POST", "/api/v1/batches/BATCH-W01/adjust", body)
        assert st == 409

    cur = seeded_db.cursor()
    cur.execute(
        "UPDATE merchant_payouts SET net_payout_cents = net_payout_cents + 1 "
        "WHERE batch_id = 'BATCH-W01' AND merchant_id = 'MCH-01'"
    )
    cur.close()
    seeded_db.commit()
    with pytest.raises(BatchIntegrityError):
        verify_batch_integrity(seeded_db, "BATCH-W01")


def test_m4_http_api_3x_and_16way_idempotent_replay(seeded_db: Any) -> None:
    """M4: 3x sequential and 16-way concurrent POST /batches/{id}/run yield identical ledgers."""
    with live_api_server(fastapi_app) as port:
        st_nf, _ = http_json(port, "POST", "/api/v1/batches/BATCH-UNKNOWN/run")
        assert st_nf == 404

        seq_results = [http_json(port, "POST", "/api/v1/batches/BATCH-W01/run") for _ in range(3)]
        assert all(st == 200 for st, _ in seq_results)
        assert seq_results[0][1]["replayed"] is False
        assert seq_results[1][1]["replayed"] is True and seq_results[2][1]["replayed"] is True
        assert len({body["batch_sha256"] for _, body in seq_results}) == 1

        barrier = threading.Barrier(16)

        def _hit_run(_: int) -> tuple[int, dict[str, Any]]:
            barrier.wait(timeout=10.0)
            return http_json(port, "POST", "/api/v1/batches/BATCH-W02/run", timeout=30.0)

        with ThreadPoolExecutor(max_workers=16) as pool:
            conc_results = list(pool.map(_hit_run, range(16)))

        assert all(st == 200 for st, _ in conc_results)
        assert len({body["batch_sha256"] for _, body in conc_results}) == 1
        sample_w2 = conc_results[0][1]
        assert sample_w2["valid_rows"] == 900 and sample_w2["dlq_rows"] == 15
        assert sample_w2["refunds_processed"] == 90
        w2_pay = sample_w2["total_payout_cents"]
        assert all(b["total_payout_cents"] == w2_pay for _, b in conc_results)

        st_dlq, dlq_body = http_json(port, "GET", "/api/v1/batches/BATCH-W02/dlq")
        assert st_dlq == 200 and dlq_body["count"] == 15
        st_led, led = http_json(port, "GET", "/api/v1/merchants/MCH-01/ledger")
        assert st_led == 200
        lhs = led["submerchant_net_cents"] + led["reserve_hold_cents"] - led["refunds_cents"]
        rhs = led["total_payout_cents"] + led["unvested_reserve_cents"] - led["open_deficit_cents"]
        assert lhs == rhs
