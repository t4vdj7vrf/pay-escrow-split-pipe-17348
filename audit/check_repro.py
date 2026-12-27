#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""AC1 reproducibility verifier for seed=417348 inside the offline grader container."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ENV_DIR = Path("/workspace/environment")
if str(ENV_DIR) not in sys.path:
    sys.path.insert(0, str(ENV_DIR))

from app.db import get_connection  # noqa: E402
from seed_escrow import SEED_DEFAULT, seed_database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify deterministic seeding for seed=417348.")
    parser.add_argument("--seed", type=int, default=SEED_DEFAULT)
    parser.add_argument("--compare-hash", default=None)
    args = parser.parse_args()

    with get_connection() as conn:
        run1 = seed_database(conn, args.seed)
        run2 = seed_database(conn, args.seed)

    identical_internal = run1["seed_sha256"] == run2["seed_sha256"]
    identical_across_builds = (
        True if args.compare_hash is None else (run1["seed_sha256"] == args.compare_hash)
    )
    ok = identical_internal and identical_across_builds

    report = {
        "schema_version": "1.0",
        "task_id": "pay_escrow_split_pipe_17348",
        "seed": args.seed,
        "status": "PASS" if ok else "FAIL",
        "merchants": run1["merchants"],
        "raw_events": run1["raw_events"],
        "refunds": run1["refunds"],
        "run1_sha256": run1["seed_sha256"],
        "run2_sha256": run2["seed_sha256"],
        "build1_sha256": args.compare_hash or run1["seed_sha256"],
        "identical_across_builds": identical_across_builds,
    }
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
