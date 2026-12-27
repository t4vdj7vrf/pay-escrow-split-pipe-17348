# SPDX-License-Identifier: MIT
"""Stage 1: Resumable extraction and schema-drift DLQ quarantine (to be implemented)."""

from __future__ import annotations

from typing import Any

from app.clock import VirtualClock
from app.models import ExtractStats


def run_extract_stage(
    conn: Any,
    batch_id: str,
    clock: VirtualClock,
    chunk_size: int = 150,
    fail_after_chunks: int | None = None,
) -> ExtractStats:
    """Validate raw_escrow_events into staged_orders and split_dlq with batch_watermarks."""
    raise NotImplementedError("M2 extract stage not implemented in legacy baseline")
