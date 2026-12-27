# SPDX-License-Identifier: MIT
"""Stage 3: Reserve-first partial-refund clawbacks and vesting (to be implemented)."""

from __future__ import annotations

from typing import Any

from app.clock import VirtualClock
from app.models import ReservesStats


def run_reserves_stage(
    conn: Any,
    batch_id: str,
    clock: VirtualClock,
    chunk_size: int = 100,
    fail_after_chunks: int | None = None,
) -> ReservesStats:
    """Apply reserve-first clawback waterfall and mature reserve vestings."""
    raise NotImplementedError("M4 reserves stage not implemented in legacy baseline")
