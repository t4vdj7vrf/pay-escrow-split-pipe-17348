#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""AC2d negative controls: float_math, drop_dlq, and mutate_batch MUST fail test_outputs.py."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class NegativeControl:
    control_id: str
    rel_path: str
    old_snippet: str
    new_snippet: str
    pytest_expr: str
    description: str


CONTROLS: tuple[NegativeControl, ...] = (
    NegativeControl(
        control_id="float_math",
        rel_path="app/stages/splits.py",
        old_snippet=(
            "    for idx in range(leftover):\n"
            "        _, target_rank = remainders[idx]\n"
            "        floors[target_rank] += 1"
        ),
        new_snippet=(
            "    floors = [int(round(float(gross_cents) * (b / 10000.0))) for b in bps_legs]\n"
            "    _ = leftover"
        ),
        pytest_expr="test_m3_penny_exact_four_leg_splits_3600_orders",
        description="Replace exact largest-remainder allocation with floating-point rounding",
    ),
    NegativeControl(
        control_id="drop_dlq",
        rel_path="app/stages/extract.py",
        old_snippet="                dlq_batch.append(",
        new_snippet="                if False: dlq_batch.append(",
        pytest_expr="test_m2_extract_dlq_conservation_and_watermarks",
        description="Silently drop malformed rows instead of quarantining them into split_dlq",
    ),
    NegativeControl(
        control_id="mutate_batch",
        rel_path="app/stages/integrity.py",
        old_snippet=(
            '    if row is not None and str(row[0]) == "CLOSED":\n'
            '        raise ClosedBatchImmutableError(f"Batch {batch_id} is CLOSED and immutable")'
        ),
        new_snippet=(
            '    if False and row is not None and str(row[0]) == "CLOSED":\n'
            '        raise ClosedBatchImmutableError(f"Batch {batch_id} is CLOSED and immutable")'
        ),
        pytest_expr="test_m4_closed_batch_immutability_and_tamper_detection",
        description="Disable closed-batch immutability guard so CLOSED batches accept mutations",
    ),
)


def _prepare_oracle(src_env: Path, patch_path: Path, dst_root: Path) -> Path:
    env_dst = dst_root / "environment"
    shutil.copytree(src_env, env_dst)
    proc = subprocess.run(
        ["patch", "-p1", "--forward"],
        input=patch_path.read_text(encoding="utf-8"),
        cwd=str(dst_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Failed applying reference.patch:\n{proc.stdout}\n{proc.stderr}")
    return env_dst


def main() -> int:
    src_env = Path("/workspace/environment").resolve()
    patch_path = Path("/solution/reference.patch").resolve()
    tests_path = Path("/tests/test_outputs.py").resolve()
    all_caught = True

    with tempfile.TemporaryDirectory(prefix="ch17348_neg_") as td:
        td_path = Path(td)
        oracle_root = td_path / "oracle"
        oracle_root.mkdir()
        oracle_env = _prepare_oracle(src_env, patch_path, oracle_root)

        for ctrl in CONTROLS:
            run_env = td_path / f"ctrl_{ctrl.control_id}"
            shutil.copytree(oracle_env, run_env)
            target = run_env / ctrl.rel_path
            original = target.read_text(encoding="utf-8")
            if ctrl.old_snippet not in original:
                raise RuntimeError(
                    f"Negative control {ctrl.control_id}: snippet missing in {ctrl.rel_path}"
                )
            mutated = original.replace(ctrl.old_snippet, ctrl.new_snippet, 1)
            target.write_text(mutated, encoding="utf-8")

            env = os.environ.copy()
            env["HARBOR_ENV_DIR"] = str(run_env)
            env["PYTHONPATH"] = str(run_env)
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-x",
                    "--tb=line",
                    "-o",
                    "cache_dir=/tmp/pytest_cache",
                    str(tests_path),
                    "-k",
                    ctrl.pytest_expr,
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            caught = proc.returncode != 0
            status = "CAUGHT (FAILS AS EXPECTED)" if caught else "ESCAPED (UNEXPECTED PASS)"
            print(f"[NEGATIVE_CONTROL] {ctrl.control_id}: {status} (rc={proc.returncode})")
            print(f"  desc: {ctrl.description}")
            lines = (proc.stdout + "\n" + proc.stderr).strip().splitlines()
            tail = next(
                (ln for ln in lines if ln.startswith("FAILED ") or "AssertionError" in ln),
                lines[-1] if lines else "",
            )
            print(f"  evidence: {tail[:200]}")
            if not caught:
                all_caught = False

    print(f"NEGATIVE_CONTROLS_SUMMARY: {'PASS (3/3 caught)' if all_caught else 'FAIL'}")
    return 0 if all_caught else 1


if __name__ == "__main__":
    raise SystemExit(main())
