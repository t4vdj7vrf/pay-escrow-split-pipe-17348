#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""AC3 fast domain & AST mutation runner executing 24 mutants (<2 min, >=90% kill rate)."""

from __future__ import annotations

import argparse
import difflib
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse, urlunparse

SCRIPT_DIR = Path(__file__).resolve().parent
ENV_DIR = Path("/workspace/environment")
for _p in (str(SCRIPT_DIR), str(ENV_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.db import DEFAULT_DATABASE_URL, open_connection  # noqa: E402
from mutant_catalog import MUTANTS, MutantSpec  # noqa: E402


def _db_url_for(base_url: str, db_name: str) -> str:
    parsed = urlparse(base_url)
    return urlunparse(parsed._replace(path=f"/{db_name}"))


def _manage_worker_dbs(base_url: str, names: list[str], *, create: bool) -> None:
    conn = open_connection(base_url)
    conn.autocommit = True
    cur = conn.cursor()
    try:
        for name in names:
            cur.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (name,),
            )
            cur.execute(f"DROP DATABASE IF EXISTS {name}")
            if create:
                cur.execute(f"CREATE DATABASE {name}")
    finally:
        cur.close()
        conn.close()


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


def _run_pytest(
    env_dir: Path,
    tests_dir: Path,
    db_url: str,
    expr: str | None = None,
) -> tuple[int, str]:
    env = os.environ.copy()
    env["HARBOR_ENV_DIR"] = str(env_dir)
    env["PYTHONPATH"] = str(env_dir)
    env["DATABASE_URL"] = db_url
    targets = [str(tests_dir / "test_outputs.py")]
    if expr and "anti_cheat" in expr:
        targets = [str(tests_dir / "test_anti_cheat.py")]
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-x",
        "--tb=line",
        "-o",
        "cache_dir=/tmp/pytest_cache",
        *targets,
    ]
    if expr:
        cmd.extend(["-k", expr])
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()


def _eval_mutant(
    spec: MutantSpec,
    oracle_env: Path,
    td_path: Path,
    tests_dir: Path,
    db_queue: queue.Queue[str],
) -> dict[str, object]:
    db_url = db_queue.get()
    try:
        m_start = time.monotonic()
        run_env = td_path / f"run_{spec.mutant_id}"
        shutil.copytree(oracle_env, run_env)
        target_file = run_env / spec.rel_path
        original = target_file.read_text(encoding="utf-8")

        if spec.old_snippet not in original:
            raise RuntimeError(f"Mutant {spec.mutant_id}: snippet missing in {spec.rel_path}")
        mutated = original.replace(spec.old_snippet, spec.new_snippet, 1)
        if mutated == original:
            raise RuntimeError(f"Mutant {spec.mutant_id}: no-op mutation")
        target_file.write_text(mutated, encoding="utf-8")

        diff_lines = list(
            difflib.unified_diff(
                original.splitlines(),
                mutated.splitlines(),
                fromfile=f"a/{spec.rel_path}",
                tofile=f"b/{spec.rel_path}",
                lineterm="",
                n=1,
            )
        )
        rc, out = _run_pytest(run_env, tests_dir, db_url, expr=spec.pytest_expr)
        dur_ms = round((time.monotonic() - m_start) * 1000.0, 2)
        status = "KILLED" if rc != 0 else "SURVIVED"
        evidence = next(
            (
                ln
                for ln in out.splitlines()
                if ln.startswith("FAILED ") or "AssertionError" in ln or "Error:" in ln
            ),
            out.splitlines()[-1] if out.splitlines() else "",
        )
        shutil.rmtree(run_env, ignore_errors=True)
        return {
            "mutant_id": spec.mutant_id,
            "module": spec.module,
            "file": spec.rel_path,
            "description": spec.description,
            "status": status,
            "exit_code": rc,
            "duration_ms": dur_ms,
            "evidence_line": evidence[:240],
            "diff": "\n".join(diff_lines),
        }
    finally:
        db_queue.put(db_url)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 24-mutant domain & AST audit (<2 min).")
    parser.add_argument("--env-dir", default="/workspace/environment")
    parser.add_argument("--patch", default="/solution/reference.patch")
    parser.add_argument("--tests-dir", default="/tests")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--min-kill-rate", type=float, default=0.90)
    parser.add_argument("--budget-seconds", type=float, default=120.0)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    t_start = time.monotonic()
    src_env = Path(args.env_dir).resolve()
    patch_path = Path(args.patch).resolve()
    tests_dir = Path(args.tests_dir).resolve()
    base_url = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    worker_dbs = [f"escrow_mut_{i}" for i in range(max(1, args.workers))]

    with tempfile.TemporaryDirectory(prefix="ch17348_mut_") as td:
        td_path = Path(td)
        oracle_root = td_path / "oracle"
        oracle_root.mkdir()
        oracle_env = _prepare_oracle(src_env, patch_path, oracle_root)

        base_rc, base_out = _run_pytest(
            oracle_env, tests_dir, base_url, expr="test_m4_reserve_first"
        )
        if base_rc != 0:
            sys.stderr.write(f"ERROR: unmutated oracle failed baseline check:\n{base_out}\n")
            return 1

        _manage_worker_dbs(base_url, worker_dbs, create=True)
        db_queue: queue.Queue[str] = queue.Queue()
        for name in worker_dbs:
            db_queue.put(_db_url_for(base_url, name))
        try:
            with ThreadPoolExecutor(max_workers=len(worker_dbs)) as pool:
                futures = [
                    pool.submit(_eval_mutant, spec, oracle_env, td_path, tests_dir, db_queue)
                    for spec in MUTANTS
                ]
                results = [fut.result() for fut in futures]
        finally:
            _manage_worker_dbs(base_url, worker_dbs, create=False)

    killed = sum(1 for r in results if r["status"] == "KILLED")
    survived = len(results) - killed
    elapsed_s = round(time.monotonic() - t_start, 2)
    total = len(results)
    kill_rate = round(killed / total, 4) if total else 0.0
    passed = total >= 20 and kill_rate >= args.min_kill_rate and elapsed_s < args.budget_seconds

    report = {
        "schema_version": "1.0",
        "task_id": "pay_escrow_split_pipe_17348",
        "status": "PASS" if passed else "FAIL",
        "summary": {
            "total_mutants": total,
            "killed": killed,
            "survived": survived,
            "kill_rate": kill_rate,
            "min_kill_rate": args.min_kill_rate,
            "elapsed_seconds": elapsed_s,
            "budget_seconds": args.budget_seconds,
        },
        "mutants": results,
    }
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
