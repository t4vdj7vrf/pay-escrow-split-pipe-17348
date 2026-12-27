# SPDX-License-Identifier: MIT
"""Pytest fixtures and workspace path resolution for pay_escrow_split_pipe_17348."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

DEFAULT_ENV = Path("/workspace/environment")
ENV_DIR = Path(os.environ.get("HARBOR_ENV_DIR", str(DEFAULT_ENV))).resolve()
if str(ENV_DIR) not in sys.path:
    sys.path.insert(0, str(ENV_DIR))

from app.clock import VirtualClock  # noqa: E402
from app.db import apply_schema, get_connection, reset_database  # noqa: E402
from seed_escrow import SEED_DEFAULT, seed_database  # noqa: E402


@pytest.fixture()
def clock() -> VirtualClock:
    return VirtualClock("2026-04-01T00:00:00+00:00")


@pytest.fixture()
def seeded_db() -> Iterator[Any]:
    """Provide a fresh Postgres connection seeded deterministically with seed=417348."""
    with get_connection() as conn:
        seed_database(conn, SEED_DEFAULT, include_hash=False)
        yield conn


@pytest.fixture()
def empty_db() -> Iterator[Any]:
    """Provide a clean empty schema Postgres connection for unseen synthetic scenarios."""
    with get_connection() as conn:
        reset_database(conn)
        apply_schema(conn)
        yield conn
