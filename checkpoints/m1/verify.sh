#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Checkpoint M1 verifier: validates seed=417348, legacy defect repro, SQL snapshot, and M2 boundary.

set -euo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-ch17348}"
docker compose -p "${PROJECT}" up -d --wait db >/dev/null
docker compose -p "${PROJECT}" run --rm -T grader bash -c '
set -euo pipefail
pytest -q -o cache_dir=/tmp/pytest_cache /tests/test_outputs.py -k "test_m1_"
python3 - <<PY
from pathlib import Path
from app.clock import VirtualClock
from app.db import get_connection
from app.stages.extract import run_extract_stage
from seed_escrow import SEED_DEFAULT, seed_database

with get_connection() as conn:
    seed_database(conn, SEED_DEFAULT)
    cur = conn.cursor()
    cur.execute(Path("/checkpoints/m1/verify_sql.sql").read_text(encoding="utf-8"))
    m_cnt, raw_cnt, ref_cnt = cur.fetchone()
    cur.close()
    assert (int(m_cnt), int(raw_cnt), int(ref_cnt)) == (45, 3660, 280)
    try:
        run_extract_stage(conn, "BATCH-W01", VirtualClock())
        raise SystemExit("M1 baseline unexpectedly implemented M2 extract stage")
    except NotImplementedError:
        print("M1 boundary & SQL snapshot OK: (45, 3660, 280)")
PY
'
