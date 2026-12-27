# SPDX-License-Identifier: MIT
"""Baseline FastAPI entrypoint delegating to legacy_escrow (to be refactored)."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException

from app.clock import VirtualClock
from app.db import get_connection
from app.legacy_escrow import run_legacy_batch
from app.models import AdjustBatchRequest, BatchSummary

app = FastAPI(title="Marketplace Escrow Settlement Service", version="0.1.0-legacy")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/batches/{batch_id}/run", response_model=BatchSummary)
def run_batch_endpoint(batch_id: str) -> BatchSummary:
    with get_connection() as conn:
        try:
            return run_legacy_batch(conn, batch_id, VirtualClock())
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/v1/batches/{batch_id}")
def get_batch_endpoint(batch_id: str) -> dict[str, Any]:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT batch_id, window_id, status, input_rows, valid_rows, dlq_rows, "
            "refunds_processed, total_gross_cents, total_payout_cents, batch_sha256 "
            "FROM payout_batches WHERE batch_id = %s",
            (batch_id,),
        )
        row = cur.fetchone()
        cur.close()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Batch not found: {batch_id}")
        return {
            "batch_id": row[0],
            "window_id": row[1],
            "status": row[2],
            "input_rows": int(row[3]),
            "valid_rows": int(row[4]),
            "dlq_rows": int(row[5]),
            "refunds_processed": int(row[6]),
            "total_gross_cents": int(row[7]),
            "total_payout_cents": int(row[8]),
            "batch_sha256": row[9] or "",
            "merchant_payouts": [],
            "watermarks": {},
        }


@app.get("/api/v1/batches/{batch_id}/dlq")
def get_batch_dlq_endpoint(batch_id: str) -> dict[str, Any]:
    return {"batch_id": batch_id, "count": 0, "items": []}


@app.post("/api/v1/batches/{batch_id}/adjust")
def adjust_batch_endpoint(batch_id: str, req: AdjustBatchRequest) -> dict[str, Any]:
    # Legacy flaw: mutates closed batch directly without immutability guard.
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE merchant_payouts SET net_payout_cents = net_payout_cents + %s "
            "WHERE batch_id = %s AND merchant_id = %s",
            (req.delta_cents, batch_id, req.merchant_id),
        )
        cur.close()
        conn.commit()
    return {"batch_id": batch_id, "merchant_id": req.merchant_id, "adjusted": True}


@app.get("/api/v1/merchants/{merchant_id}/ledger")
def get_merchant_ledger_endpoint(merchant_id: str) -> dict[str, Any]:
    raise HTTPException(status_code=501, detail="Not implemented in legacy baseline")
