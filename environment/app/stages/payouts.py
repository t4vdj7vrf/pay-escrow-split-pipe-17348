# SPDX-License-Identifier: MIT
"""Stage 4: Immutable payout batch sealing and pipeline orchestration (to be implemented)."""

from __future__ import annotations

from typing import Any

from app.clock import VirtualClock
from app.models import BatchSummary


def compute_batch_sha256(conn: Any, batch_id: str) -> str:
    """Compute canonical SHA-256 across splits, clawbacks, and payouts for batch_id."""
    raise NotImplementedError("M4 payouts stage not implemented in legacy baseline")


def verify_batch_integrity(conn: Any, batch_id: str) -> str:
    """Recompute and verify stored closed-batch SHA-256 digest."""
    raise NotImplementedError("M4 payouts stage not implemented in legacy baseline")


def assert_batch_open(conn: Any, batch_id: str) -> None:
    """Raise ClosedBatchImmutableError if batch_id is already CLOSED."""
    raise NotImplementedError("M4 payouts stage not implemented in legacy baseline")


def run_payouts_stage(conn: Any, batch_id: str, clock: VirtualClock) -> BatchSummary:
    """Sweep open deficits, compute non-negative payouts, and seal closed batch."""
    raise NotImplementedError("M4 payouts stage not implemented in legacy baseline")


def run_pipeline_batch(
    conn: Any,
    batch_id: str,
    clock: VirtualClock | None = None,
    chunk_size: int = 150,
    fail_stage: str | None = None,
    fail_after_chunks: int | None = None,
) -> BatchSummary:
    """Execute extract -> splits -> reserves -> payouts under Postgres advisory lock."""
    raise NotImplementedError("M4 pipeline orchestrator not implemented in legacy baseline")
