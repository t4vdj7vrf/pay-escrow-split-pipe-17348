# SPDX-License-Identifier: MIT
"""Deterministic VirtualClock immune to wall-clock spoofing and backward rewinds."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

DEFAULT_CLOCK_ISO = "2026-04-01T00:00:00+00:00"


class VirtualClock:
    """Monotonic virtual clock driven strictly by explicit configuration or ticks."""

    def __init__(self, initial_iso: str | None = None) -> None:
        raw = initial_iso or os.environ.get("ESCROW_CLOCK_ISO") or DEFAULT_CLOCK_ISO
        self._current = self._parse_iso(raw)

    @staticmethod
    def _parse_iso(value: str) -> datetime:
        cleaned = value.strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)

    def now(self) -> datetime:
        return self._current

    def advance(self, *, seconds: int = 0, minutes: int = 0, days: int = 0) -> datetime:
        delta = timedelta(days=days, minutes=minutes, seconds=seconds)
        if delta.total_seconds() < 0:
            raise ValueError("VirtualClock cannot move backward")
        self._current = self._current + delta
        return self._current

    def set(self, target_iso: str) -> datetime:
        candidate = self._parse_iso(target_iso)
        if candidate < self._current:
            raise ValueError(
                f"VirtualClock rewind rejected: "
                f"{candidate.isoformat()} < {self._current.isoformat()}"
            )
        self._current = candidate
        return self._current
