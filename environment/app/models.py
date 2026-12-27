# SPDX-License-Identifier: MIT
"""Typed domain models and exceptions for the escrow split pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel


class StageInterruptedError(RuntimeError):
    """Raised on deterministic mid-stage crash simulation after chunk commit."""


class ClosedBatchImmutableError(RuntimeError):
    """Raised when attempting to modify a closed settlement batch."""


class BatchIntegrityError(RuntimeError):
    """Raised when recomputed closed-batch SHA-256 diverges from stored digest."""


@dataclass(frozen=True)
class ExtractStats:
    batch_id: str
    input_rows: int
    valid_rows: int
    dlq_rows: int
    last_processed_id: int


@dataclass(frozen=True)
class SplitAllocation:
    platform_fee_cents: int
    submerchant_net_cents: int
    affiliate_fee_cents: int
    reserve_hold_cents: int

    @property
    def total_cents(self) -> int:
        return (
            self.platform_fee_cents
            + self.submerchant_net_cents
            + self.affiliate_fee_cents
            + self.reserve_hold_cents
        )


@dataclass(frozen=True)
class SplitsStats:
    batch_id: str
    splits_written: int
    total_gross_cents: int
    last_processed_id: int


@dataclass(frozen=True)
class ReservesStats:
    batch_id: str
    refunds_processed: int
    vested_holds_count: int
    vested_cents: int
    last_processed_id: int


class BatchSummary(BaseModel):
    batch_id: str
    window_id: str
    status: str
    replayed: bool
    input_rows: int
    valid_rows: int
    dlq_rows: int
    refunds_processed: int
    total_gross_cents: int
    total_payout_cents: int
    batch_sha256: str
    watermarks: dict[str, dict[str, Any]]


class AdjustBatchRequest(BaseModel):
    merchant_id: str
    delta_cents: int
