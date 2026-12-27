# SPDX-License-Identifier: MIT
"""Stage 2: Penny-exact largest-remainder 4-leg splits (to be implemented)."""

from __future__ import annotations

from typing import Any

from app.clock import VirtualClock
from app.models import SplitAllocation, SplitsStats


def compute_four_leg_split(
    gross_cents: int,
    platform_bps: int,
    affiliate_bps: int,
    reserve_bps: int,
) -> SplitAllocation:
    """Compute exact 4-leg largest-remainder split in integer cents."""
    raise NotImplementedError("M3 splits stage not implemented in legacy baseline")


def run_splits_stage(
    conn: Any,
    batch_id: str,
    clock: VirtualClock,
    chunk_size: int = 150,
    fail_after_chunks: int | None = None,
) -> SplitsStats:
    """Compute split_ledger and reserve_holds with ON CONFLICT (event_id, window_id)."""
    raise NotImplementedError("M3 splits stage not implemented in legacy baseline")
