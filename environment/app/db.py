# SPDX-License-Identifier: MIT
"""Pure-Python pg8000 Postgres connection and schema utilities."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pg8000.dbapi

DEFAULT_DATABASE_URL = "postgresql://escrow:escrow_offline_dev@db:5432/escrow_pipe"
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "db" / "schema.sql"


def parse_database_url(url: str | None = None) -> dict[str, Any]:
    raw = url or os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    parsed = urlparse(raw)
    return {
        "host": parsed.hostname or "db",
        "port": parsed.port or 5432,
        "user": parsed.username or "escrow",
        "password": parsed.password or "escrow_offline_dev",
        "database": (parsed.path or "/escrow_pipe").lstrip("/") or "escrow_pipe",
    }


def open_connection(url: str | None = None) -> Any:
    cfg = parse_database_url(url)
    conn = pg8000.dbapi.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=cfg["database"],
    )
    conn.autocommit = False
    return conn


@contextmanager
def get_connection(url: str | None = None) -> Iterator[Any]:
    conn = open_connection(url)
    try:
        yield conn
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _split_sql_statements(sql_text: str) -> list[str]:
    statements: list[str] = []
    buf: list[str] = []
    for line in sql_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buf.append(line)
        if stripped.endswith(";"):
            stmt = "\n".join(buf).strip().rstrip(";")
            if stmt:
                statements.append(stmt)
            buf = []
    tail = "\n".join(buf).strip().rstrip(";")
    if tail:
        statements.append(tail)
    return statements


def apply_schema(conn: Any, schema_path: Path | None = None) -> None:
    path = schema_path or SCHEMA_PATH
    sql_text = path.read_text(encoding="utf-8")
    cur = conn.cursor()
    for stmt in _split_sql_statements(sql_text):
        cur.execute(stmt)
    cur.close()
    conn.commit()


def reset_database(conn: Any) -> None:
    cur = conn.cursor()
    cur.execute("DROP SCHEMA IF EXISTS public CASCADE")
    cur.execute("CREATE SCHEMA public")
    cur.close()
    conn.commit()


def bulk_insert(
    conn: Any,
    table: str,
    columns: tuple[str, ...],
    rows: list[tuple[Any, ...]],
    chunk_size: int = 300,
) -> None:
    if not rows:
        return
    col_sql = ", ".join(columns)
    placeholders_one = "(" + ", ".join(["%s"] * len(columns)) + ")"
    cur = conn.cursor()
    for start in range(0, len(rows), chunk_size):
        batch = rows[start : start + chunk_size]
        values_sql = ", ".join([placeholders_one] * len(batch))
        flat_params: list[Any] = []
        for row in batch:
            flat_params.extend(row)
        cur.execute(f"INSERT INTO {table} ({col_sql}) VALUES {values_sql}", flat_params)
    cur.close()
