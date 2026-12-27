#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Checkpoint M2 verifier: applies m2.patch and verifies M1+M2 tests and SQL conservation.

set -euo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-ch17348}"
docker compose -p "${PROJECT}" up -d --wait db >/dev/null
docker compose -p "${PROJECT}" run --rm -T grader bash -c '
set -euo pipefail
WORK=/tmp/ckpt_m2
rm -rf "${WORK}" && mkdir -p "${WORK}"
cp -r /workspace/environment "${WORK}/environment"
cd "${WORK}"
patch -p1 --forward < /checkpoints/m2/m2.patch >/dev/null
export HARBOR_ENV_DIR="${WORK}/environment"
export PYTHONPATH="${WORK}/environment"
pytest -q -o cache_dir=/tmp/pytest_cache /tests/test_outputs.py -k "test_m1_ or test_m2_"
python3 - <<PY
from pathlib import Path
from app.clock import VirtualClock
from app.db import get_connection
from app.stages.extract import run_extract_stage
from seed_escrow import BATCH_WINDOWS, SEED_DEFAULT, seed_database

with get_connection() as conn:
    seed_database(conn, SEED_DEFAULT)
    clk = VirtualClock()
    for bid, _, _ in BATCH_WINDOWS:
        run_extract_stage(conn, bid, clk)
    cur = conn.cursor()
    cur.execute(Path("/checkpoints/m2/verify_sql.sql").read_text(encoding="utf-8"))
    inp, val, dlq, wm = (int(v) for v in cur.fetchone())
    cur.close()
    assert (inp, val, dlq, wm) == (3660, 3600, 60, 4), f"Unexpected M2 SQL counts: {(inp, val, dlq, wm)}"
    print("M2 SQL conservation OK:", (inp, val, dlq, wm))
PY
'
