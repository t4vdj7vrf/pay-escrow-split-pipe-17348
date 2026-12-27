#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Checkpoint M4 verifier: applies m4.patch and verifies full M1-M4 test suite and SQL invariants.

set -euo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-ch17348}"
docker compose -p "${PROJECT}" up -d --wait db >/dev/null
docker compose -p "${PROJECT}" run --rm -T grader bash -c '
set -euo pipefail
WORK=/tmp/ckpt_m4
rm -rf "${WORK}" && mkdir -p "${WORK}"
cp -r /workspace/environment "${WORK}/environment"
cd "${WORK}"
patch -p1 --forward < /checkpoints/m4/m4.patch >/dev/null
export HARBOR_ENV_DIR="${WORK}/environment"
export PYTHONPATH="${WORK}/environment"
pytest -q -o cache_dir=/tmp/pytest_cache /tests/test_outputs.py
python3 - <<PY
from pathlib import Path
from app.clock import VirtualClock
from app.db import get_connection
from app.stages.payouts import run_pipeline_batch
from seed_escrow import BATCH_WINDOWS, SEED_DEFAULT, seed_database

with get_connection() as conn:
    seed_database(conn, SEED_DEFAULT)
    clk = VirtualClock()
    for bid, _, _ in BATCH_WINDOWS:
        run_pipeline_batch(conn, bid, clk)
    cur = conn.cursor()
    cur.execute(Path("/checkpoints/m4/verify_sql.sql").read_text(encoding="utf-8"))
    cb_cnt, sealed, negs = (int(v) for v in cur.fetchone())
    cur.close()
    assert (cb_cnt, sealed, negs) == (280, 4, 0), f"Unexpected M4 SQL counts: {(cb_cnt, sealed, negs)}"
    print("M4 SQL settlement check OK:", (cb_cnt, sealed, negs))
PY
'
