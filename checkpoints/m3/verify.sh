#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Checkpoint M3 verifier: applies m3.patch and verifies M1-M3 tests and 0-cent drift SQL check.

set -euo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-ch17348}"
docker compose -p "${PROJECT}" up -d --wait db >/dev/null
docker compose -p "${PROJECT}" run --rm -T grader bash -c '
set -euo pipefail
WORK=/tmp/ckpt_m3
rm -rf "${WORK}" && mkdir -p "${WORK}"
cp -r /workspace/environment "${WORK}/environment"
cd "${WORK}"
patch -p1 --forward < /checkpoints/m3/m3.patch >/dev/null
export HARBOR_ENV_DIR="${WORK}/environment"
export PYTHONPATH="${WORK}/environment"
pytest -q -o cache_dir=/tmp/pytest_cache /tests/test_outputs.py -k "test_m1_ or test_m2_ or test_m3_"
python3 - <<PY
from pathlib import Path
from app.clock import VirtualClock
from app.db import get_connection
from app.stages.extract import run_extract_stage
from app.stages.splits import run_splits_stage
from seed_escrow import BATCH_WINDOWS, SEED_DEFAULT, seed_database

with get_connection() as conn:
    seed_database(conn, SEED_DEFAULT)
    clk = VirtualClock()
    for bid, _, _ in BATCH_WINDOWS:
        run_extract_stage(conn, bid, clk)
        run_splits_stage(conn, bid, clk)
    cur = conn.cursor()
    cur.execute(Path("/checkpoints/m3/verify_sql.sql").read_text(encoding="utf-8"))
    s_cnt, h_cnt, drift = (int(v) for v in cur.fetchone())
    cur.close()
    assert (s_cnt, h_cnt, drift) == (3600, 3600, 0), f"Unexpected M3 SQL counts: {(s_cnt, h_cnt, drift)}"
    print("M3 SQL zero-drift check OK:", (s_cnt, h_cnt, drift))
PY
'
