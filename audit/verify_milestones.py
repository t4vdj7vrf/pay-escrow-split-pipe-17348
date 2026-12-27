#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Standalone Harbor milestone DAG, checkpoint replay, and trace.jsonl validator."""

from __future__ import annotations

import argparse
import heapq
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

REQUIRED_TRACE_FIELDS = ("timestamp", "wait_ms", "input_tokens", "output_tokens", "milestone_id")


def _kahns_sort(milestones: dict[str, dict[str, Any]]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    indeg: dict[str, int] = {m: 0 for m in milestones}
    adj: dict[str, list[str]] = {m: [] for m in milestones}
    for mid, info in milestones.items():
        for dep in info["depends_on"]:
            if dep == mid:
                errors.append(f"self-cycle on {mid}")
            elif dep not in milestones:
                errors.append(f"{mid} depends on unknown {dep}")
            else:
                adj[dep].append(mid)
                indeg[mid] += 1
    if errors:
        return [], errors
    heap = [m for m, d in indeg.items() if d == 0]
    heapq.heapify(heap)
    order: list[str] = []
    while heap:
        cur = heapq.heappop(heap)
        order.append(cur)
        for nxt in sorted(adj[cur]):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                heapq.heappush(heap, nxt)
    if len(order) != len(milestones):
        errors.append(f"cycle detected involving {sorted(m for m, d in indeg.items() if d > 0)}")
        return [], errors
    return order, []


def _validate_trace(
    trace_path: Path,
    valid_ids: set[str],
    require_all: bool,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    total_wait = 0.0
    in_tok = 0
    out_tok = 0
    counts: dict[str, int] = {}
    prev_ts: float | None = None

    if not trace_path.is_file():
        return {
            "path": str(trace_path),
            "valid": False,
            "errors": ["trace.jsonl missing"],
            "warnings": [],
        }

    for lineno, raw in enumerate(trace_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        obj = json.loads(raw)
        missing = [f for f in REQUIRED_TRACE_FIELDS if f not in obj]
        if missing:
            errors.append(f"line {lineno}: missing {missing}")
            continue
        ts_str = str(obj["timestamp"]).strip()
        iso_ts = ts_str[:-1] + "+00:00" if ts_str.endswith("Z") else ts_str
        ts_val = datetime.fromisoformat(iso_ts).timestamp()
        if prev_ts is not None and ts_val < prev_ts:
            warnings.append(f"line {lineno}: non-monotonic timestamp")
        prev_ts = ts_val

        wait_ms = obj["wait_ms"]
        bad_wait = (
            isinstance(wait_ms, bool)
            or not isinstance(wait_ms, int | float)
            or math.isnan(wait_ms)
            or wait_ms < 0
        )
        if bad_wait:
            errors.append(f"line {lineno}: invalid wait_ms")
        else:
            total_wait += float(wait_ms)

        for key in ("input_tokens", "output_tokens"):
            val = obj[key]
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                errors.append(f"line {lineno}: invalid {key}")
        in_tok += int(obj["input_tokens"])
        out_tok += int(obj["output_tokens"])

        mid = str(obj["milestone_id"]).strip()
        if mid not in valid_ids:
            errors.append(f"line {lineno}: unknown milestone_id {mid}")
        else:
            counts[mid] = counts.get(mid, 0) + 1

    uncovered = sorted(valid_ids - set(counts))
    if uncovered and require_all:
        errors.append(f"uncovered milestones in trace.jsonl: {uncovered}")

    return {
        "path": str(trace_path),
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "event_count": sum(counts.values()),
            "total_wait_ms": round(total_wait, 2),
            "total_input_tokens": in_tok,
            "total_output_tokens": out_tok,
            "per_milestone_events": dict(sorted(counts.items())),
            "milestones_covered": sorted(counts),
            "milestones_uncovered": uncovered,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate DAG.json, replay checkpoints, and verify trace.jsonl."
    )
    parser.add_argument("repo_root", nargs="?", default=".")
    parser.add_argument("--dag", default="milestones/DAG.json")
    parser.add_argument("--trace", default="milestones/trace.jsonl")
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--require-replay-scripts", action="store_true")
    parser.add_argument("--require-all-milestones-traced", action="store_true")
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--report-out", default=None)
    args = parser.parse_args()

    root = Path(args.repo_root).resolve()
    dag_data = json.loads((root / args.dag).read_text(encoding="utf-8"))
    milestones = {
        str(item["id"]): {
            "id": str(item["id"]),
            "depends_on": list(item.get("depends_on", [])),
            "checkpoint_dir": str(item["checkpoint_dir"]),
            "checkpoint_script": str(item.get("checkpoint_script", "verify.sh")),
        }
        for item in dag_data["milestones"]
    }

    topo_order, errors = _kahns_sort(milestones)
    replay_results: dict[str, Any] = {}

    for mid in topo_order:
        info = milestones[mid]
        cp_dir = (root / info["checkpoint_dir"]).resolve()
        script = cp_dir / info["checkpoint_script"]
        if not cp_dir.is_dir():
            errors.append(f"{mid}: checkpoint dir missing ({cp_dir})")
            continue
        if args.require_replay_scripts and not script.is_file():
            errors.append(f"{mid}: replay script missing ({script})")
            continue
        if args.replay and script.is_file():
            t0 = time.monotonic()
            cmd = [str(script)] if os.access(script, os.X_OK) else ["bash", str(script)]
            proc = subprocess.run(
                cmd,
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=args.timeout,
                check=False,
            )
            dur_ms = round((time.monotonic() - t0) * 1000.0, 2)
            passed = proc.returncode == 0
            if not passed:
                errors.append(f"{mid}: checkpoint replay failed (rc={proc.returncode})")
            replay_results[mid] = {
                "script": str(script),
                "exit_code": proc.returncode,
                "passed": passed,
                "duration_ms": dur_ms,
                "stdout_tail": proc.stdout[-600:],
                "stderr_tail": proc.stderr[-600:],
            }

    trace_res = _validate_trace(
        root / args.trace, set(milestones), args.require_all_milestones_traced
    )
    if not trace_res["valid"]:
        errors.extend(trace_res["errors"])

    report = {
        "schema_version": "1.0",
        "task_id": dag_data.get("task_id", "pay_escrow_split_pipe_17348"),
        "status": "PASS" if not errors else "FAIL",
        "dag_valid": len(topo_order) == len(milestones),
        "topological_order": topo_order,
        "replay": replay_results,
        "trace": trace_res,
        "errors": errors,
    }
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.report_out:
        out_p = Path(args.report_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
